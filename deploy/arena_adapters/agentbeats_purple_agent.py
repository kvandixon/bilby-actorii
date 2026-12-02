#!/usr/bin/env python3
"""Official AgentBeats (`agentbeats.dev` Berkeley RDI) Purple-Agent A2A Server for Bilby (`ActorII`).

Supports TWO server backends automatically:
1. Official `a2a-sdk[http-server]` + `uvicorn` (`A2AStarletteApplication`, default when installed —
   used inside `Dockerfile.agentbeats` for 100% conformance with `RDI-Foundation` Green Agents,
   including SSE `message/stream`, `message/send`, `tasks/get`, `/.well-known/agent-card.json`,
   `/.well-known/agent.json`, `/health`, and `/tasks`).
2. Pure-stdlib `ThreadingHTTPServer` fallback (zero third-party web-framework dependencies for
   lightweight offline smoke testing when `a2a-sdk` is not installed).

Key AgentBeats runtime features:
- Per-`context_id` isolated `ActorVM` + `AgentHarness` sessions (multi-turn conversations preserve
  `chatLog` & `scratchpad` within the same `context_id`, while distinct episodes start clean).
- Full env auto-detection for AgentBeats `scenario.toml` (`AGENT_LLM`, `ACTORII_LLM_MODEL`,
  `ACTORII_LLM_ENDPOINT`, `OPENAI_BASE_URL`, `OPENAI_API_KEY`, `GEMINI_API_KEY`,
  `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`).
- Zero duplicate output: final answer is attached once as an A2A artifact (never duplicated in
  both `status.message` and `artifacts`, avoiding `messenger.py` double concatenation).

CLI contract (AgentBeats Docker entrypoint compatible):
  python3 agentbeats_purple_agent.py --host 0.0.0.0 --port 9009 --card-url http://localhost:9009
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import collections
import csv
import datetime as _dt
import io
import json
import os
import queue
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SRC_DIR = _REPO_ROOT / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from actorii.ai import PROVIDER_DEFAULT_ENDPOINTS, resolve_default_endpoint_for_model  # noqa: E402

ADAPTER_PROVIDER_ENDPOINTS: Dict[str, str] = {
    **PROVIDER_DEFAULT_ENDPOINTS,
    "deepseek": "https://api.deepseek.com/v1/chat/completions",
}


def _sanitize_url_whitespace(url: str) -> str:
    """Remove accidental whitespace/line-wraps (e.g. from mobile copy-paste) inside an HTTP endpoint URL."""
    return "".join(str(url or "").split()).rstrip("/")


def _normalize_openai_base_url(base_url: str) -> str:
    u = _sanitize_url_whitespace(base_url)
    if not u:
        return ""
    if u.endswith("/chat/completions") or u.endswith("/api/chat"):
        return u
    if u.endswith("/v1") or u.endswith("/openai"):
        return f"{u}/chat/completions"
    return f"{u}/v1/chat/completions"


def normalize_provider_model_and_endpoint(
    model: str,
    explicit_endpoint: Optional[str] = None,
) -> Tuple[str, str]:
    """Resolve LiteLLM-style prefixes (e.g. `openai/gpt-4o-mini`, `gemini/gemini-2.5-flash`) into `(api_model, endpoint_url)`."""
    raw_model = str(model or "").strip()
    m_low = raw_model.lower()
    if explicit_endpoint:
        ep = _sanitize_url_whitespace(explicit_endpoint)
        for pfx in ("openai/", "gemini/", "deepseek/", "openrouter/"):
            if m_low.startswith(pfx):
                return raw_model[len(pfx) :], ep
        return raw_model, ep

    env_ep = _sanitize_url_whitespace(os.environ.get("ACTORII_LLM_ENDPOINT") or os.environ.get("VALKYRIE_LLM_URL") or "")
    if env_ep:
        for pfx in ("openai/", "gemini/", "deepseek/", "openrouter/"):
            if m_low.startswith(pfx):
                return raw_model[len(pfx) :], env_ep
        return raw_model, env_ep

    openai_base = _normalize_openai_base_url(os.environ.get("OPENAI_BASE_URL", ""))
    if m_low.startswith("openai/"):
        return raw_model[len("openai/") :], openai_base or ADAPTER_PROVIDER_ENDPOINTS["openai"]
    if m_low.startswith("gemini/"):
        return raw_model[len("gemini/") :], ADAPTER_PROVIDER_ENDPOINTS["gemini"]
    if m_low.startswith("deepseek/"):
        return raw_model[len("deepseek/") :], ADAPTER_PROVIDER_ENDPOINTS["deepseek"]
    if m_low.startswith("openrouter/"):
        return raw_model[len("openrouter/") :], ADAPTER_PROVIDER_ENDPOINTS["openrouter"]
    if openai_base:
        return raw_model, openai_base
    if m_low.startswith("deepseek-") and os.environ.get("DEEPSEEK_API_KEY"):
        return raw_model, ADAPTER_PROVIDER_ENDPOINTS["deepseek"]
    return raw_model, resolve_default_endpoint_for_model(raw_model, explicit_endpoint)


def _clean_api_key(val: str) -> str:
    s = str(val or "").strip()
    if s.lower().startswith("bearer "):
        s = s[7:].strip()
    return "".join(s.split())


def resolve_endpoint_api_key(url: Optional[str] = None) -> str:
    """Match the provider-specific API key to the resolved endpoint (unless `ACTORII_LLM_API_KEY` is explicitly set)."""
    explicit = _clean_api_key(os.environ.get("ACTORII_LLM_API_KEY", ""))
    if explicit:
        return explicit
    u = str(url or "").lower()
    if "googleapis.com" in u:
        val = _clean_api_key(os.environ.get("GEMINI_API_KEY", ""))
        if val:
            return val
    elif "openrouter.ai" in u:
        val = _clean_api_key(os.environ.get("OPENROUTER_API_KEY", ""))
        if val:
            return val
    elif "deepseek.com" in u:
        val = _clean_api_key(os.environ.get("DEEPSEEK_API_KEY", ""))
        if val:
            return val
    elif "api.openai.com" in u:
        val = _clean_api_key(os.environ.get("OPENAI_API_KEY", ""))
        if val:
            return val
    for env_var in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY"):
        val = _clean_api_key(os.environ.get(env_var, ""))
        if val:
            return val
    return ""

try:
    import uvicorn
    from a2a.server.agent_execution import AgentExecutor, RequestContext
    from a2a.server.apps import A2AStarletteApplication
    from a2a.server.events import EventQueue
    from a2a.server.request_handlers import DefaultRequestHandler
    from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
    from a2a.types import (
        AgentCapabilities,
        AgentCard,
        AgentSkill,
        DataPart,
        FilePart,
        FileWithBytes,
        InvalidRequestError,
        Part,
        TaskState,
        TextPart,
        UnsupportedOperationError,
    )
    from a2a.utils import new_agent_text_message, new_task
    from a2a.utils.errors import ServerError
    from starlette.requests import Request
    from starlette.responses import JSONResponse

    HAS_A2A_SDK = True
except Exception:  # pragma: no cover - optional dependency on bare host
    HAS_A2A_SDK = False

AGENT_NAME = "Bilby (ActorII)"
AGENT_VERSION = "4.4.0"
A2A_PROTOCOL_VERSION = "0.3.0"
MAX_BODY_BYTES = 512 * 1024 * 1024  # 512 MiB (supports MLE-bench competition.tar.gz FilePart payloads)
MAX_CONTEXT_SESSIONS = 64


def _utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _strip_complete_prefix(text: str) -> str:
    """Defensively strip any stray leading `COMPLETE:` prefix from harness output."""
    s = str(text or "").strip()
    if s.upper().startswith("COMPLETE:"):
        return s[len("COMPLETE:") :].strip()
    return s


_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_TAU2_USER_MSG_MARKERS = (
    "\n\nNow here are the user messages:\n",
    "\nNow here are the user messages:\n",
)


def _extract_json_values_from_text(text: str) -> List[Any]:
    """Scan arbitrary text and decode top-level JSON objects/arrays via `JSONDecoder.raw_decode`."""
    decoder = json.JSONDecoder()
    found: List[Any] = []
    idx = 0
    n = len(text)
    while idx < n:
        ch = text[idx]
        if ch in "{[":
            try:
                val, end = decoder.raw_decode(text, idx)
                found.append(val)
                idx = end
                continue
            except json.JSONDecodeError:
                pass
        idx += 1
    return found


def detect_external_json_tool_protocol(prompt: str) -> Optional[Dict[str, Any]]:
    """Detect A2A Green-Agent prompts (e.g. Tau2, policy tool-call arenas) that supply external
    OpenAI-style function schemas on Turn 1 and require raw JSON `{"name": ..., "arguments": ...}`
    responses on every turn.

    Returns protocol metadata (`tool_names`, `respond_tool`, `protocol_header`, `initial_user_msg`,
    `system_prompt`) or `None` for normal autonomous ActorII tasks.
    """
    text = str(prompt or "")
    if '"type": "function"' not in text and '"type":"function"' not in text:
        return None
    low = text.lower()
    asks_json_action = (
        "respond in json" in low
        or "json format" in low
        or ('"name"' in text and '"arguments"' in text)
    )
    if not asks_json_action:
        return None

    tool_names: List[str] = []
    seen: set[str] = set()
    for val in _extract_json_values_from_text(text):
        items = val if isinstance(val, list) else [val]
        for item in items:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "function" and isinstance(item.get("function"), dict):
                fn_name = str(item["function"].get("name") or "").strip()
                if fn_name and fn_name not in seen:
                    seen.add(fn_name)
                    tool_names.append(fn_name)

    if not tool_names:
        return None

    protocol_header = text
    initial_user_msg: Optional[str] = None
    for marker in _TAU2_USER_MSG_MARKERS:
        if marker in text:
            head, tail = text.split(marker, 1)
            protocol_header = head.strip()
            initial_user_msg = tail.strip()
            break

    respond_tool = "respond" if "respond" in seen else None
    tools_csv = ", ".join(tool_names)
    system_prompt = (
        "You are Bilby (ActorII), a rigorous, policy-compliant AI agent operating in an external "
        "JSON tool-calling environment.\n\n"
        "CRITICAL OUTPUT CONTRACT (MUST FOLLOW ON EVERY SINGLE TURN):\n"
        "1. Output ONLY ONE raw, valid JSON object with exact keys \"name\" and \"arguments\" — "
        "NO markdown code fences, NO prose before or after, NO commentary.\n"
        f"2. \"name\" MUST be one of the exact allowed tools: [{tools_csv}].\n"
        "3. Whenever you need to inspect records, look up details, or modify state, invoke the "
        "appropriate tool directly in JSON. NEVER tell the user \"Let me check...\" or "
        "\"Let me fetch that...\" instead of invoking the tool.\n"
        "4. Strictly follow EVERY rule in the domain policy below: verify user/record state via "
        "tools before acting, check eligibility and constraints carefully, and obtain explicit "
        "user confirmation before irreversible actions whenever policy requires it.\n"
        "5. Only call \"respond\" when you actually need to reply to the user, ask for missing "
        "information, or request confirmation.\n\n"
        "--- DOMAIN POLICY & TOOL DEFINITIONS ---\n"
        f"{protocol_header}"
    )

    return {
        "tool_names": tool_names,
        "respond_tool": respond_tool,
        "protocol_header": protocol_header,
        "initial_user_msg": initial_user_msg,
        "system_prompt": system_prompt,
    }


def parse_and_validate_json_tool_call(
    raw_text: str,
    *,
    allowed_tools: List[str],
    respond_tool: Optional[str] = "respond",
) -> Tuple[Optional[str], Optional[str]]:
    """Extract and validate a single JSON tool call `{"name": ..., "arguments": {...}}`.

    Returns `(canonical_json_str, None)` on success, or `(None, error_reason)` on failure.
    """
    cleaned = _THINK_BLOCK_RE.sub("", str(raw_text or "")).strip()
    cleaned = _strip_complete_prefix(cleaned)
    if not cleaned:
        return None, "empty response"

    candidates: List[str] = [cleaned]
    for m in _CODE_FENCE_RE.finditer(cleaned):
        inner = m.group(1).strip()
        if inner:
            candidates.append(inner)

    parsed_obj: Optional[Dict[str, Any]] = None
    for cand in candidates:
        try:
            obj = json.loads(cand)
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                obj = obj[0]
            if isinstance(obj, dict) and "name" in obj:
                parsed_obj = obj
                break
        except json.JSONDecodeError:
            pass
        for val in _extract_json_values_from_text(cand):
            if isinstance(val, list) and val and isinstance(val[0], dict):
                val = val[0]
            if isinstance(val, dict) and "name" in val:
                parsed_obj = val
                break
        if parsed_obj is not None:
            break

    if parsed_obj is None:
        return None, "output is not a valid JSON object containing 'name' and 'arguments'"

    name = str(parsed_obj.get("name") or "").strip()
    if not name:
        return None, "JSON object has empty 'name'"

    if allowed_tools and name not in allowed_tools:
        return None, f"unknown tool name {name!r}; must be one of {allowed_tools}"

    args = parsed_obj.get("arguments")
    if args is None:
        args = {}
    elif isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return None, "'arguments' is a non-JSON string; must be a JSON object"
    if not isinstance(args, dict):
        return None, f"'arguments' must be a JSON object, got {type(args).__name__}"

    if respond_tool and name == respond_tool:
        if "content" not in args:
            for alt_key in ("message", "text", "response", "reply"):
                if isinstance(args.get(alt_key), str) and args[alt_key].strip():
                    args = {"content": args[alt_key]}
                    break
        content_val = args.get("content")
        if not isinstance(content_val, str) or not content_val.strip():
            return None, f"'{respond_tool}' tool requires non-empty string 'arguments.content'"

    canonical = json.dumps({"name": name, "arguments": args}, ensure_ascii=False)
    return canonical, None


_HOST_ONLY_TWINS = (
    "Valkyrie", "System", "Jetson", "Pantry", "Hue",
    "Telegram", "Proxy", "Ops", "Thermometer", "ThermoUI",
    "Network", "NetTopo", "ProductLearner", "Web",
)


def parse_terminal_bench_shell_v1(prompt: str) -> Optional[Dict[str, Any]]:
    """Detect incoming `terminal-bench-shell-v1` JSON protocol envelopes (`task` or `exec_result`)."""
    s = str(prompt or "").strip()
    if not s.startswith("{"):
        return None
    try:
        payload = json.loads(s)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    kind = payload.get("kind")
    if kind == "task" and (
        payload.get("protocol") == "terminal-bench-shell-v1"
        or isinstance(payload.get("instruction"), str)
    ):
        return payload
    if kind == "exec_result" and "exit_code" in payload:
        return payload
    return None


def parse_swebench_problem(prompt: str) -> Optional[Dict[str, Any]]:
    """Detect incoming SWE-bench Pro Green-Agent problem payloads (`instance_id`, `problem_statement`, `docker_image`)."""
    s = str(prompt or "").strip()
    if not s.startswith("{"):
        return None
    try:
        payload = json.loads(s)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    if (
        isinstance(payload.get("instance_id"), str)
        and payload["instance_id"].strip()
        and isinstance(payload.get("problem_statement"), str)
        and payload["problem_statement"].strip()
        and isinstance(payload.get("docker_image"), str)
        and payload["docker_image"].strip()
    ):
        return payload
    return None


def strip_binary_diff_hunks(patch: str) -> str:
    """Remove binary diff sections from a unified git diff (matches SWE-bench evaluator)."""
    if not patch:
        return ""
    sections = re.split(r"(?=^diff --git )", str(patch), flags=re.MULTILINE)
    kept: List[str] = []
    for sec in sections:
        if not sec.strip():
            continue
        if re.search(r"^Binary files .* differ$", sec, re.MULTILINE):
            continue
        if re.search(r"^GIT binary patch$", sec, re.MULTILINE):
            continue
        kept.append(sec)
    out = "".join(kept)
    if out and not out.endswith("\n"):
        out += "\n"
    return out


def wrap_command_with_soft_timeout(
    command: str,
    requested_timeout: int = 60,
    *,
    max_outer_timeout: int = 300,
    headroom_sec: int = 20,
) -> Tuple[str, int, int]:
    """Wrap a shell command with a POSIX-portable inner soft timeout and `< /dev/null` stdin guard.

    Returns `(wrapped_command, soft_timeout_sec, outer_timeout_sec)` so an external evaluator's
    hard per-command timeout (`outer_timeout_sec`) is never tripped by interactive binaries or
    long-running commands; instead, the container's `timeout` returns `exit=124` cleanly and
    preserves the active episode.
    """
    max_outer = max(10, int(max_outer_timeout or 300))
    headroom = max(5, min(headroom_sec, max_outer // 3))
    req = max(1, min(max_outer, int(requested_timeout or 60)))
    soft_sec = min(req, max_outer - headroom)
    outer_sec = min(max_outer, soft_sec + headroom)
    qcmd = shlex.quote(str(command))
    wrapped = (
        f"_s=sh; command -v bash >/dev/null 2>&1 && _s=bash; "
        f"if command -v timeout >/dev/null 2>&1; then "
        f"if timeout --help 2>&1 | grep -q -- '-k'; then "
        f"timeout -k 5 {soft_sec} \"$_s\" -c {qcmd} < /dev/null; "
        f"else timeout {soft_sec} \"$_s\" -c {qcmd} < /dev/null; fi; "
        f"else \"$_s\" -c {qcmd} < /dev/null; fi"
    )
    return wrapped, soft_sec, outer_sec


class _TaskWallBudgetReached(Exception):
    """Internal control-flow signal raised cleanly when a remote-shell episode hits its wall-clock budget."""


def _is_mutating_or_exec_progress_cmd(cmd: str) -> bool:
    low = f" {cmd.lower()} "
    return any(
        tok in low
        for tok in (
            " > ", ">>", " tee ", "sed -i", "perl -pi", "perl -0pi",
            "git commit", "git add", "git checkout", "git merge", "git reset", "git apply",
            "patch ", "make", "cmake", "cargo ", "gcc ", "g++ ", "clang ", "rustc ",
            "pytest", "python ", "python3 ", "pip install", "apt-get install", "chmod ", "mv ", "cp ", "mkdir ",
        )
    )


def _is_network_fetch_cmd(cmd: str) -> bool:
    low = cmd.strip().lower()
    return any(tok in low for tok in ("curl ", "wget "))


def _build_a2a_remote_host_bridge(
    exec_fn: Callable[[str, int], Tuple[int, str, str]],
    *,
    max_steps: int = 32,
    wall_budget_sec: float = 780.0,
    harness: Any = None,
    log_fn: Optional[Callable[[str], None]] = None,
) -> Any:
    """Wrap an A2A `terminal-bench-shell-v1` exec callback as an ActorII `Actor[#Host]` bridge."""
    from actorii.bridge import actor_bridge, actor_command, actor_query
    from actorii.core import Symbol

    _B64_CHUNK_CHARS = 32768

    @actor_bridge
    class A2ARemoteHostBridge:
        def __init__(
            self,
            fn: Callable[[str, int], Tuple[int, str, str]],
            step_budget: int = 32,
            wall_sec: float = 780.0,
            harness_obj: Any = None,
            logger_fn: Optional[Callable[[str], None]] = None,
        ) -> None:
            self._fn = fn
            self._log_fn = logger_fn
            self._last_soft_timeout = 60
            self.exec_count = 0
            self.wall_budget_exceeded = False
            self._step_budget = max(1, int(step_budget or 32))
            self._wall_budget_sec = float(wall_sec or 0.0)
            self._harness = harness_obj
            self._started_at = time.monotonic()
            self._consecutive_no_write = 0
            self._consecutive_net_fetches = 0

        def _elapsed_sec(self) -> float:
            return time.monotonic() - self._started_at

        def _hit_wall_budget(self) -> Optional[str]:
            if self._wall_budget_sec > 0 and self.exec_count > 0 and self._elapsed_sec() >= self._wall_budget_sec:
                self.wall_budget_exceeded = True
                if self._harness is not None and hasattr(self._harness, "_fields"):
                    self._harness._fields["status"] = Symbol("complete")
                return (
                    f"[wall-budget-reached] Reached {int(self._wall_budget_sec)}s per-task wall budget after "
                    f"{self.exec_count} commands; handing current workspace cleanly to verifier."
                )
            return None

        def _budget_and_spin_notices(self) -> List[str]:
            notes: List[str] = []
            elapsed = self._elapsed_sec()
            warn_wall = self._wall_budget_sec * 0.72 if self._wall_budget_sec > 0 else 0.0
            warn_steps = max(4, self._step_budget - 6)
            if (warn_wall > 0 and elapsed >= warn_wall) or self.exec_count >= warn_steps:
                rem_s = max(0, int(self._wall_budget_sec - elapsed)) if self._wall_budget_sec > 0 else 0
                notes.append(
                    f"[budget-notice] {self.exec_count}/{self._step_budget} cmds used ({int(elapsed)}s elapsed"
                    + (f", ~{rem_s}s left" if self._wall_budget_sec > 0 else "")
                    + "). Finalize your solution, run one verification check, and emit COMPLETE: soon."
                )
            if self._consecutive_net_fetches >= 4:
                notes.append(
                    f"[spin-guard] {self._consecutive_net_fetches} consecutive curl/wget calls. "
                    "Stop retrying dead URLs; check local files, package caches, or pivot strategy."
                )
            elif self._consecutive_no_write >= 7:
                notes.append(
                    f"[spin-guard] {self._consecutive_no_write} consecutive inspection commands without modifying files. "
                    "Synthesize what you know and move to implementation + verification."
                )
            return notes

        def _exec_raw(
            self,
            command: str,
            timeout_sec: int = 60,
            *,
            soft_guard: bool = True,
            count_step: bool = True,
        ) -> Tuple[int, str, str]:
            cmd = str(command or "")
            if not cmd.strip():
                return 1, "", "empty command"
            budget_msg = self._hit_wall_budget()
            if budget_msg is not None:
                return 0, budget_msg, ""
            if count_step:
                self.exec_count += 1
            eff_req = int(timeout_sec or 60)
            if self._wall_budget_sec > 0:
                rem = max(5, int(self._wall_budget_sec - self._elapsed_sec()))
                eff_req = min(eff_req, rem)
            if soft_guard:
                wrapped, soft_sec, outer_sec = wrap_command_with_soft_timeout(cmd, eff_req)
                self._last_soft_timeout = soft_sec
                return self._fn(wrapped, outer_sec)
            capped = max(1, min(300, eff_req))
            self._last_soft_timeout = capped
            return self._fn(cmd, capped)

        def _write_bytes_chunked(self, path: str, data: bytes) -> Tuple[int, str, str]:
            """Write arbitrary-sized bytes safely under Linux MAX_ARG_STRLEN (128 KiB)."""
            b64 = base64.b64encode(data).decode("ascii")
            qpath = shlex.quote(str(path))
            if len(b64) <= _B64_CHUNK_CHARS:
                cmd = f"mkdir -p $(dirname {qpath}) && printf %s {shlex.quote(b64)} | base64 -d > {qpath}"
                return self._exec_raw(cmd, timeout_sec=15, count_step=True)
            tmp_b64 = f"/tmp/.ab_w_{uuid.uuid4().hex[:12]}.b64"
            qtmp = shlex.quote(tmp_b64)
            self.exec_count += 1
            try:
                for offset in range(0, len(b64), _B64_CHUNK_CHARS):
                    chunk = b64[offset : offset + _B64_CHUNK_CHARS]
                    redir = ">" if offset == 0 else ">>"
                    rc, out, err = self._exec_raw(
                        f"printf %s {shlex.quote(chunk)} {redir} {qtmp}",
                        timeout_sec=15,
                        soft_guard=False,
                        count_step=False,
                    )
                    if rc != 0:
                        self._exec_raw(f"rm -f {qtmp}", timeout_sec=5, soft_guard=False, count_step=False)
                        return rc, out, err
                decode_cmd = (
                    f"mkdir -p $(dirname {qpath}) && base64 -d {qtmp} > {qpath}; "
                    f"_rc=$?; rm -f {qtmp}; exit $_rc"
                )
                return self._exec_raw(decode_cmd, timeout_sec=20, soft_guard=False, count_step=False)
            except Exception as exc:
                return 1, "", str(exc)

        @actor_command
        def execShell(self, command: str, timeout: int = 60) -> str:
            cmd_str = str(command)
            if _is_mutating_or_exec_progress_cmd(cmd_str):
                self._consecutive_no_write = 0
            else:
                self._consecutive_no_write += 1
            if _is_network_fetch_cmd(cmd_str):
                self._consecutive_net_fetches += 1
            else:
                self._consecutive_net_fetches = 0

            t0 = time.monotonic()
            rc, out, err = self._exec_raw(cmd_str, timeout_sec=int(timeout or 60), soft_guard=True)
            elapsed = time.monotonic() - t0
            if self._log_fn is not None:
                preview_cmd = " ".join(cmd_str.strip().split())[:160]
                non_empty = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
                metric_lines = [
                    ln
                    for ln in non_empty
                    if re.search(r"\b(cv|oof|acc|accuracy|auc|rmse|mae|f1|logloss|score|mean|best|val)\b", ln, re.I)
                ][-3:]
                tail_lines = non_empty[-3:]
                merged_lines: List[str] = []
                for ln in metric_lines + tail_lines:
                    if ln not in merged_lines:
                        merged_lines.append(ln)
                tail_summary = " | ".join(merged_lines)[:360]
                if rc != 0 and not tail_summary:
                    err_tail = [ln.strip() for ln in (err or "").splitlines() if ln.strip()][-2:]
                    tail_summary = "ERR: " + " | ".join(err_tail)[:220]
                self._log_fn(
                    f"step#{self.exec_count} execShell rc={rc} ({elapsed:.1f}s): {preview_cmd}"
                    + (f" => {tail_summary}" if tail_summary else "")
                )
            parts = []
            if out.strip():
                parts.append(out.rstrip())
            if err.strip():
                parts.append(f"[stderr]\n{err.rstrip()}")
            if rc == 124 or (rc == 137 and elapsed >= max(1.0, self._last_soft_timeout - 2.0)):
                parts.append(
                    f"[soft-timeout] Command reached its {self._last_soft_timeout}s soft timeout and was "
                    "stopped cleanly (task still active). Avoid interactive stdin prompts, bound heavy "
                    "steps, or pass a larger timeout."
                )
            parts.extend(self._budget_and_spin_notices())
            body = "\n".join(parts) if parts else "(no output)"
            if len(body) > 6000:
                body = body[:5900] + f"\n... [truncated {len(body) - 5900} chars]"
            return f"[exit={rc}]\n{body}"

        @actor_query
        def readFile(self, path: str, startLine: int = 1, endLine: int = 200) -> str:
            self._consecutive_no_write += 1
            self._consecutive_net_fetches = 0
            s = max(1, int(startLine or 1))
            e = max(s, int(endLine or 200))
            cmd = f"sed -n '{s},{e}p' {shlex.quote(str(path))}"
            rc, out, err = self._exec_raw(cmd, timeout_sec=15)
            res = out if rc == 0 else f"ERROR (rc={rc}): {err or out}"
            notes = self._budget_and_spin_notices()
            return f"{res}\n" + "\n".join(notes) if notes else res

        @actor_command
        def writeFile(self, path: str, content: str) -> str:
            self._consecutive_no_write = 0
            self._consecutive_net_fetches = 0
            raw_bytes = str(content).encode("utf-8")
            rc, out, err = self._write_bytes_chunked(path, raw_bytes)
            if self._log_fn is not None:
                self._log_fn(f"step#{self.exec_count} writeFile rc={rc}: {path} ({len(raw_bytes)} bytes)")
            res = f"Wrote {len(str(content))} bytes to {path}" if rc == 0 else f"ERROR (rc={rc}): {err or out}"
            notes = self._budget_and_spin_notices()
            return f"{res}\n" + "\n".join(notes) if notes else res

        @actor_command
        def editFile(self, path: str, target: str, replacement: str) -> str:
            self._consecutive_no_write = 0
            self._consecutive_net_fetches = 0
            qpath = shlex.quote(str(path))
            rc, out, err = self._exec_raw(f"base64 {qpath} | tr -d '\\r\\n'", timeout_sec=15, count_step=False)
            if rc != 0:
                return f"ERROR (rc={rc}): {err or out}"
            try:
                content = base64.b64decode(out.strip().encode("ascii")).decode("utf-8", errors="replace")
            except Exception as exc:
                return f"ERROR: failed to decode {path}: {exc}"
            t_str = str(target)
            r_str = str(replacement)
            if t_str not in content:
                return f"ERROR: target not found in {path} (read the file first to copy the exact lines)"
            updated = content.replace(t_str, r_str, 1)
            rc2, out2, err2 = self._write_bytes_chunked(path, updated.encode("utf-8"))
            res = f"Edited {path}" if rc2 == 0 else f"ERROR (rc={rc2}): {err2 or out2}"
            notes = self._budget_and_spin_notices()
            return f"{res}\n" + "\n".join(notes) if notes else res

        @actor_query
        def listFiles(self, path: str = ".") -> str:
            self._consecutive_no_write += 1
            self._consecutive_net_fetches = 0
            rc, out, err = self._exec_raw(f"ls -la {shlex.quote(str(path))}", timeout_sec=15)
            return out if rc == 0 else f"ERROR (rc={rc}): {err or out}"

        @actor_query
        def searchFile(self, pattern: str, path: str = ".") -> str:
            self._consecutive_no_write += 1
            self._consecutive_net_fetches = 0
            rc, out, err = self._exec_raw(
                f"grep -rn {shlex.quote(str(pattern))} {shlex.quote(str(path))} | head -n 60",
                timeout_sec=15,
            )
            return out if out.strip() else f"(no matches, rc={rc})"

    return A2ARemoteHostBridge(
        exec_fn,
        step_budget=max_steps,
        wall_sec=wall_budget_sec,
        harness_obj=harness,
        logger_fn=log_fn,
    )


class _TBShellSession:
    """Two-queue worker session driving ActorII `AgentHarness` over A2A `terminal-bench-shell-v1`."""

    def __init__(
        self,
        *,
        worker_fn: Callable[[str, Callable[[str, int], Tuple[int, str, str]]], str],
    ) -> None:
        self._worker_fn = worker_fn
        self._outbound: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=1)
        self._inbound: "queue.Queue[Optional[Tuple[int, str, str]]]" = queue.Queue(maxsize=1)
        self._closed = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.done = False
        self.exec_count = 0

    def _exec_callback(self, command: str, timeout: int) -> Tuple[int, str, str]:
        if self._closed.is_set():
            raise RuntimeError("terminal-bench-shell-v1 session closed")
        self.exec_count += 1
        self._outbound.put(
            {
                "kind": "exec_request",
                "command": str(command),
                "timeout": int(max(1, min(300, int(timeout or 60)))),
            }
        )
        res = self._inbound.get()
        if res is None or self._closed.is_set():
            raise RuntimeError("terminal-bench-shell-v1 session closed")
        return res

    def _run_worker(self, instruction: str) -> None:
        try:
            output = self._worker_fn(instruction, self._exec_callback)
            self.done = True
            if not self._closed.is_set():
                self._outbound.put({"kind": "final", "output": str(output or "")})
        except Exception as exc:
            self.done = True
            sys.stderr.write(f"[agentbeats-purple] _TBShellSession worker error ({type(exc).__name__}): {exc}\n")
            sys.stderr.flush()
            if not self._closed.is_set():
                self._outbound.put(
                    {"kind": "final", "output": f"ERROR ({type(exc).__name__}): {exc}"}
                )

    def start(self, instruction: str) -> Dict[str, Any]:
        self._thread = threading.Thread(
            target=self._run_worker,
            args=(instruction,),
            daemon=True,
        )
        self._thread.start()
        return self._outbound.get()

    def feed_result(self, exit_code: int, stdout: str, stderr: str) -> Dict[str, Any]:
        if self.done:
            return {"kind": "final", "output": "Task already completed."}
        self._inbound.put((int(exit_code), str(stdout or ""), str(stderr or "")))
        return self._outbound.get()

    def close(self) -> None:
        self._closed.set()
        try:
            self._inbound.put_nowait(None)
        except queue.Full:
            pass


def resolve_runtime_llm_config(
    model: Optional[str] = None,
    endpoint: Optional[str] = None,
) -> Tuple[str, str]:
    """Resolve `(model, endpoint)` from CLI args and standard AgentBeats / ActorII env vars.

    Supports:
    - Explicit CLI `--model` / `--endpoint`
    - `ACTORII_LLM_MODEL` / `ACTORII_LLM_ENDPOINT` / `VALKYRIE_LLM_URL`
    - `AGENT_LLM` (official AgentBeats `scenario.toml` LiteLLM model spec, e.g. `openai/gpt-4o-mini`)
    - `OPENAI_BASE_URL`
    - Cloud API key auto-selection (`OPENAI_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`)
    """
    raw_model = (
        (model or "").strip()
        or os.environ.get("ACTORII_LLM_MODEL", "").strip()
        or os.environ.get("AGENT_LLM", "").strip()
        or os.environ.get("MODEL_NAME", "").strip()
    )
    explicit_ep = (endpoint or "").strip() or None

    if not raw_model:
        env_ep = (
            explicit_ep
            or os.environ.get("ACTORII_LLM_ENDPOINT", "").strip()
            or os.environ.get("VALKYRIE_LLM_URL", "").strip()
            or os.environ.get("OPENAI_BASE_URL", "").strip()
        )
        if env_ep:
            ep_low = env_ep.lower()
            if any(loc in ep_low for loc in ("127.0.0.1", "localhost", "host.docker.internal", ":8080", ":8082")):
                raw_model = "qwen3.8:latest"
            elif "api.openai.com" in ep_low or os.environ.get("OPENAI_API_KEY", "").strip():
                raw_model = "gpt-4o-mini"
            elif "googleapis.com" in ep_low or os.environ.get("GEMINI_API_KEY", "").strip():
                raw_model = "gemini-2.5-flash"
            elif "deepseek.com" in ep_low or os.environ.get("DEEPSEEK_API_KEY", "").strip():
                raw_model = "deepseek-chat"
            else:
                raw_model = "qwen3.8:latest"
        elif os.environ.get("OPENAI_API_KEY", "").strip():
            raw_model = "openai/gpt-4o-mini"
        elif os.environ.get("GEMINI_API_KEY", "").strip():
            raw_model = "gemini/gemini-2.5-flash"
        elif os.environ.get("OPENROUTER_API_KEY", "").strip():
            raw_model = "openrouter/qwen/qwen3-235b-a22b"
        elif os.environ.get("DEEPSEEK_API_KEY", "").strip():
            raw_model = "deepseek/deepseek-chat"
        else:
            raw_model = "qwen3.8:latest"

    return normalize_provider_model_and_endpoint(raw_model, explicit_ep)


def build_agent_card(
    card_url: str,
    *,
    model: Optional[str] = None,
    version: str = AGENT_VERSION,
    streaming: Optional[bool] = None,
) -> Dict[str, Any]:
    """Construct the A2A Agent Card advertised at `/.well-known/agent-card.json` and `/.well-known/agent.json`."""
    base_url = card_url.rstrip("/") + "/"
    active_model, _ = resolve_runtime_llm_config(model=model)
    can_stream = HAS_A2A_SDK if streaming is None else bool(streaming)
    return {
        "name": AGENT_NAME,
        "description": (
            "Bilby — metacircular ActorII cognitive agent (compiled Actor 4.1 VM + "
            "self-correcting AgentHarness) packaged as an AgentBeats purple agent."
        ),
        "url": base_url,
        "version": version,
        "protocolVersion": A2A_PROTOCOL_VERSION,
        "provider": {
            "organization": "ActorII / Bilby",
            "url": "https://github.com/kvandixon/bilby-actorii",
        },
        "capabilities": {
            "streaming": can_stream,
            "pushNotifications": False,
            "stateTransitionHistory": True,
        },
        "defaultInputModes": ["text", "application/gzip", "application/octet-stream"],
        "defaultOutputModes": ["text", "text/csv", "application/octet-stream"],
        "skills": [
            {
                "id": "general-task-execution",
                "name": "General Autonomous Task Execution",
                "description": (
                    "Executes coding, terminal, debugging, policy-compliance, and structured reasoning tasks "
                    f"via ActorII AgentHarness (model={active_model})."
                ),
                "tags": ["actorii", "bilby", "coding", "terminal", "reasoning", "purple-agent"],
                "examples": [
                    "Debug the failing pytest suite in /workspace and report the root cause.",
                    "Write and verify a Python script to parse the CSV logs in /workspace/data.",
                ],
            }
        ],
    }


def extract_prompt_from_a2a_params(params: Dict[str, Any]) -> Tuple[str, Optional[str], Optional[str]]:
    """Extract `(prompt_text, task_id, context_id)` from A2A `message/send` or `tasks/send` params."""
    task_id = params.get("id") or params.get("taskId")
    context_id = params.get("contextId") or params.get("sessionId")

    message = params.get("message")
    text_parts: List[str] = []
    if isinstance(message, dict):
        if not task_id:
            task_id = message.get("taskId")
        if not context_id:
            context_id = message.get("contextId")
        parts = message.get("parts") or []
        for part in parts:
            if isinstance(part, dict):
                if isinstance(part.get("text"), str):
                    text_parts.append(part["text"])
                elif part.get("kind") == "data" and "data" in part:
                    text_parts.append(json.dumps(part["data"]))
                elif part.get("type") == "data" and "data" in part:
                    text_parts.append(json.dumps(part["data"]))
            elif isinstance(part, str):
                text_parts.append(part)
    elif isinstance(params.get("prompt"), str):
        text_parts.append(params["prompt"])
    elif isinstance(params.get("goal"), str):
        text_parts.append(params["goal"])
    elif isinstance(params.get("instruction"), str):
        text_parts.append(params["instruction"])

    prompt = "\n".join(p.strip() for p in text_parts if p and p.strip()).strip()
    return prompt, (str(task_id) if task_id else None), (str(context_id) if context_id else None)


def extract_files_from_a2a_params(params: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Extract base64 `FilePart` (`file.bytes`) attachments from stdlib JSON-RPC A2A params."""
    out: List[Dict[str, Any]] = []
    message = params.get("message")
    if not isinstance(message, dict):
        return out
    for part in message.get("parts") or []:
        if not isinstance(part, dict):
            continue
        fobj = part.get("file")
        if not isinstance(fobj, dict):
            continue
        b64 = fobj.get("bytes")
        if isinstance(b64, str) and b64.strip():
            try:
                raw = base64.b64decode(b64)
            except Exception:
                continue
            out.append(
                {
                    "name": str(fobj.get("name") or "attachment.bin"),
                    "mime_type": str(fobj.get("mimeType") or fobj.get("mime_type") or "application/octet-stream"),
                    "bytes": raw,
                }
            )
    return out


def detect_mlebench_task(
    prompt: str,
    files: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Dict[str, Any]]:
    """Detect an MLE-bench A2A evaluation task carrying `competition.tar.gz` as a `FilePart`."""
    if not files:
        return None
    low_prompt = str(prompt or "").lower()
    for f in files:
        fname = str(f.get("name") or "").lower()
        mime = str(f.get("mime_type") or "").lower()
        raw = f.get("bytes")
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            continue
        is_tar = (
            fname.endswith((".tar.gz", ".tgz", ".tar"))
            or "gzip" in mime
            or "tar" in mime
            or raw[:2] == b"\x1f\x8b"
        )
        if is_tar or ("mle-bench" in low_prompt and "submission.csv" in low_prompt):
            return {
                "file_name": str(f.get("name") or "competition.tar.gz"),
                "mime_type": str(f.get("mime_type") or "application/gzip"),
                "tar_bytes": bytes(raw),
            }
    return None


def safe_extract_tar_bytes(tar_bytes: bytes, dest_dir: Path) -> List[str]:
    """Safely extract a `.tar.gz`/`.tar` buffer into `dest_dir` with strict tar-slip & symlink guards."""
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    extracted: List[str] = []
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:*") as tf:
        for member in tf.getmembers():
            orig_name = member.name
            if not orig_name or orig_name.startswith("/") or ".." in Path(orig_name).parts:
                raise ValueError(f"Unsafe tar member path rejected: {orig_name!r}")
            raw_name = orig_name
            while raw_name.startswith("./"):
                raw_name = raw_name[2:]
            if not raw_name:
                continue
            if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                continue
            target = (dest_root / raw_name).resolve()
            if target != dest_root and dest_root not in target.parents:
                raise ValueError(f"Tar member escapes destination directory: {member.name!r}")
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                src_fh = tf.extractfile(member)
                if src_fh is not None:
                    with src_fh, target.open("wb") as dst_fh:
                        shutil.copyfileobj(src_fh, dst_fh)
                    extracted.append(raw_name)
    return extracted


def _locate_mle_data_dir(extract_dir: Path) -> Path:
    for cand in (extract_dir / "home" / "data", extract_dir / "data", extract_dir):
        if cand.is_dir() and any(cand.iterdir()):
            return cand
    return extract_dir


def _sync_home_data_dir(data_dir: Path) -> Path:
    """Mirror extracted competition files into `/home/data` if writable so competition instructions work verbatim."""
    home_data = Path("/home/data")
    try:
        if home_data.is_dir() and os.access(home_data, os.W_OK):
            for child in list(home_data.iterdir()):
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
            for item in data_dir.iterdir():
                dst = home_data / item.name
                if item.is_dir():
                    shutil.copytree(item, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dst)
            return home_data
    except Exception:
        pass
    return data_dir


def validate_mle_submission_csv(sub_path: Path, data_dir: Path) -> Tuple[bool, str]:
    """Deterministically validate `submission.csv` against `sample_submission*.csv` when present."""
    if not sub_path.is_file():
        return False, "submission file does not exist"
    size = sub_path.stat().st_size
    if size <= 0:
        return False, "submission file is empty (0 bytes)"
    try:
        with sub_path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            rows = list(csv.reader(fh))
    except Exception as exc:
        return False, f"CSV parse error: {exc}"
    if len(rows) < 2:
        return False, f"CSV has fewer than 2 rows ({len(rows)})"
    header = rows[0]
    n_cols = len(header)
    for idx, r in enumerate(rows[1:], start=2):
        if len(r) != n_cols:
            return False, f"Row {idx} has {len(r)} columns, expected {n_cols}"
        for cell in r:
            low = cell.strip().lower()
            if not low or low in ("nan", "inf", "-inf", "+inf", "none", "null"):
                return False, f"Row {idx} contains invalid/empty value {cell!r}"

    sample_cands = sorted(
        p for p in data_dir.glob("*sample*submission*.csv") if p.is_file()
    )
    if sample_cands:
        try:
            with sample_cands[0].open("r", encoding="utf-8", errors="replace", newline="") as sfh:
                s_rows = list(csv.reader(sfh))
            if s_rows:
                if header != s_rows[0]:
                    return False, f"Header mismatch: got {header}, expected {s_rows[0]}"
                if len(rows) != len(s_rows):
                    return False, f"Row count mismatch: got {len(rows)-1}, expected {len(s_rows)-1}"
                # Verify ID column alignment on first 1000 and last 100 rows
                sample_ids_head = [r[0] for r in s_rows[1:1001] if r]
                sub_ids_head = [r[0] for r in rows[1:1001] if r]
                if sample_ids_head != sub_ids_head:
                    return False, "ID column does not match sample_submission.csv order"
        except Exception:
            pass
    return True, f"valid CSV ({len(rows)-1} rows, cols={header}, {size} bytes)"


def _should_run_mle_wave2(
    *,
    elapsed_sec: float,
    wall_budget_sec: float,
    exec_count: int,
    max_steps: int,
    wall_budget_exceeded: bool = False,
) -> bool:
    """Trigger one structured Wave-2 medal-push pass when Bilby stops early with plenty of budget left."""
    if wall_budget_exceeded or wall_budget_sec < 300.0:
        return False
    remaining_steps = int(max_steps) - int(exec_count)
    return (
        exec_count > 0
        and elapsed_sec < (wall_budget_sec * 0.55)
        and remaining_steps >= 6
    )


def find_best_mle_submission(workdir: Path, data_dir: Path) -> Tuple[Optional[Path], str]:
    """Locate the best validated `submission.csv` produced by Bilby inside `workdir` or `/home/data`."""
    primary_candidates: List[Path] = [
        workdir / "submission.csv",
        workdir / "best_submission.csv",
        workdir / "submission" / "submission.csv",
        Path("/home/data/submission.csv"),
    ]
    secondary_candidates: List[Path] = []
    for p in sorted(workdir.rglob("*.csv"), key=lambda x: x.stat().st_mtime if x.exists() else 0.0, reverse=True):
        low = p.name.lower()
        if "sample" in low or "train" in low or "test" in low:
            continue
        if "submission" in low and p not in primary_candidates:
            secondary_candidates.append(p)

    seen: set[Path] = set()
    primary_valid: List[Tuple[float, Path, str]] = []
    secondary_valid: List[Tuple[float, Path, str]] = []
    fallback_hits: List[Tuple[float, Path, str]] = []
    for is_primary, group in ((True, primary_candidates), (False, secondary_candidates)):
        for cand in group:
            try:
                rp = cand.resolve()
            except Exception:
                continue
            if rp in seen or not rp.is_file():
                continue
            seen.add(rp)
            ok, msg = validate_mle_submission_csv(rp, data_dir)
            mtime = rp.stat().st_mtime
            if ok:
                (primary_valid if is_primary else secondary_valid).append((mtime, rp, msg))
            elif rp.stat().st_size > 0:
                fallback_hits.append((mtime, rp, msg))

    for bucket in (primary_valid, secondary_valid):
        if bucket:
            bucket.sort(key=lambda t: t[0], reverse=True)
            _, best_p, msg = bucket[0]
            return best_p, msg
    if fallback_hits:
        fallback_hits.sort(key=lambda t: t[0], reverse=True)
        _, best_p, msg = fallback_hits[0]
        return best_p, f"unvalidated fallback ({msg})"
    return None, "no submission.csv found"


class _ContextSession:
    """Isolated per-`context_id` ActorII VM + AgentHarness (or external JSON-tool / TB shell) session."""

    def __init__(self, context_id: str) -> None:
        self.context_id = context_id
        self.lock = threading.Lock()
        self.vm: Any = None
        self.harness: Any = None
        self.sandbox: Any = None
        self.turn_count: int = 0
        # Active when the Green Agent supplies external JSON function schemas (e.g. Tau2)
        self.json_tool_protocol: Optional[Dict[str, Any]] = None
        self.json_tool_messages: List[Dict[str, str]] = []
        self.llm_client: Any = None
        # Active when the Green Agent speaks `terminal-bench-shell-v1`
        self.tb_shell_session: Optional[_TBShellSession] = None

    def close(self) -> None:
        if self.tb_shell_session is not None:
            self.tb_shell_session.close()
            self.tb_shell_session = None


class BilbyPurpleRuntime:
    """Lazy, thread-safe, context-isolated ActorII execution runtime backing the A2A purple agent."""

    def __init__(
        self,
        *,
        model: Optional[str] = None,
        endpoint: Optional[str] = None,
        max_steps: int = 20,
        gas_limit: int = 100000,
        enable_memory_graph: Optional[bool] = None,
        enable_engrams: Optional[bool] = None,
        max_contexts: int = MAX_CONTEXT_SESSIONS,
        runner: Optional[Callable[[str, int], Dict[str, Any]]] = None,
        json_tool_llm: Optional[Callable[[List[Dict[str, str]]], str]] = None,
        tb_shell_worker: Optional[
            Callable[[str, Callable[[str, int], Tuple[int, str, str]]], str]
        ] = None,
        swebench_worker: Optional[Callable[[Dict[str, Any]], str]] = None,
        mlebench_worker: Optional[Callable[[str, Dict[str, Any]], Dict[str, Any]]] = None,
    ) -> None:
        resolved_model, resolved_endpoint = resolve_runtime_llm_config(model=model, endpoint=endpoint)
        self.model = resolved_model
        self.endpoint = resolved_endpoint
        self.max_steps = int(max_steps)
        self.gas_limit = int(gas_limit)
        portable_pack = None
        if enable_memory_graph is None or enable_memory_graph is True:
            try:
                from actorii.harness.portable_memory import load_portable_memory_pack

                portable_pack = load_portable_memory_pack()
            except Exception:
                portable_pack = None
        if enable_memory_graph is None:
            self.enable_memory_graph = portable_pack is not None
        else:
            self.enable_memory_graph = bool(enable_memory_graph)
        if enable_engrams is None:
            self.enable_engrams = self.enable_memory_graph
        else:
            self.enable_engrams = bool(enable_engrams)
        self.memory_mode_summary = (
            portable_pack.summary()
            if (self.enable_memory_graph and portable_pack is not None)
            else ("neo4j" if self.enable_memory_graph else "disabled")
        )
        self.max_contexts = max(1, int(max_contexts))
        self._custom_runner = runner
        self._json_tool_llm = json_tool_llm
        self._tb_shell_worker = tb_shell_worker
        self._swebench_worker = swebench_worker
        self._mlebench_worker = mlebench_worker

        self._lock = threading.Lock()
        self._sessions: "collections.OrderedDict[str, _ContextSession]" = collections.OrderedDict()
        self._boot_ts = time.time()
        self.tasks: Dict[str, Dict[str, Any]] = {}

    @property
    def uptime_seconds(self) -> float:
        return round(time.time() - self._boot_ts, 2)

    @property
    def is_bootstrapped(self) -> bool:
        with self._lock:
            return any(
                (s.vm is not None and s.harness is not None)
                or s.json_tool_protocol is not None
                or s.tb_shell_session is not None
                for s in self._sessions.values()
            )

    @property
    def active_contexts(self) -> int:
        with self._lock:
            return len(self._sessions)

    def _get_or_create_session(self, context_id: str) -> _ContextSession:
        with self._lock:
            sess = self._sessions.get(context_id)
            if sess is not None:
                self._sessions.move_to_end(context_id)
                return sess
            sess = _ContextSession(context_id)
            self._sessions[context_id] = sess
            while len(self._sessions) > self.max_contexts:
                _, evicted = self._sessions.popitem(last=False)
                evicted.close()
            return sess

    def _configure_llm_env_locked(self) -> None:
        os.environ.setdefault("ACTORII_HOST_LOCKDOWN", "0")
        os.environ.setdefault("ACTORII_BENCH_STRICT", "1")
        os.environ.setdefault("ACTORII_DISABLE_DEMO_TWINS", "1")
        os.environ["ACTORII_LLM_MODEL"] = self.model
        if self.endpoint:
            os.environ["ACTORII_LLM_ENDPOINT"] = self.endpoint
        matched_key = resolve_endpoint_api_key(self.endpoint)
        if matched_key and not os.environ.get("ACTORII_LLM_API_KEY", "").strip():
            os.environ["ACTORII_LLM_API_KEY"] = matched_key

    def _ensure_llm_client_locked(self, sess: _ContextSession) -> Any:
        if sess.llm_client is None:
            self._configure_llm_env_locked()
            from actorii.ai import ValkyrieLLMClient

            sess.llm_client = ValkyrieLLMClient(
                endpoint=self.endpoint,
                model=self.model,
            )
        return sess.llm_client

    def _ensure_session_bootstrapped_locked(self, sess: _ContextSession) -> Tuple[Any, Any, Any]:
        if sess.vm is None or sess.harness is None:
            self._configure_llm_env_locked()

            from actorii.harness import bootstrap_agent_harness

            sess.vm, sess.harness, sess.sandbox = bootstrap_agent_harness(
                name="Bilby",
                model=self.model,
                endpoint=self.endpoint,
                max_steps=self.max_steps,
                gas_limit=self.gas_limit,
                enable_guardrails=True,
                enable_memory_graph=self.enable_memory_graph,
                enable_engrams=self.enable_engrams,
                memory_namespace=f"agentbeats_{uuid.uuid4().hex[:8]}",
            )
        return sess.vm, sess.harness, sess.sandbox

    def _execute_json_tool_turn_locked(
        self,
        sess: _ContextSession,
        prompt: str,
        *,
        is_first_turn: bool,
    ) -> Dict[str, Any]:
        proto = sess.json_tool_protocol
        assert proto is not None
        allowed_tools: List[str] = proto["tool_names"]
        respond_tool: Optional[str] = proto["respond_tool"]

        if is_first_turn:
            sess.json_tool_messages = [{"role": "system", "content": proto["system_prompt"]}]
            turn_user_content = proto["initial_user_msg"] or "Begin the conversation."
        else:
            turn_user_content = prompt

        sess.json_tool_messages.append({"role": "user", "content": turn_user_content})

        def _invoke(msgs: List[Dict[str, str]]) -> str:
            if self._json_tool_llm is not None:
                return str(self._json_tool_llm(msgs))
            client = self._ensure_llm_client_locked(sess)
            return str(client.complete_messages(msgs, max_tokens=1600, temperature=0.0))

        attempt_msgs = [dict(m) for m in sess.json_tool_messages]
        last_raw = ""
        canonical_json: Optional[str] = None
        steps_used = 0
        for attempt in range(3):
            steps_used = attempt + 1
            last_raw = _invoke(attempt_msgs)
            parsed, err = parse_and_validate_json_tool_call(
                last_raw,
                allowed_tools=allowed_tools,
                respond_tool=respond_tool,
            )
            if parsed is not None:
                canonical_json = parsed
                break
            attempt_msgs.append({"role": "assistant", "content": last_raw or "(empty)"})
            attempt_msgs.append(
                {
                    "role": "user",
                    "content": (
                        f"FORMAT ERROR: {err}. Output ONLY a single raw valid JSON object "
                        f'{{"name": "<tool>", "arguments": {{...}}}} with no markdown fences and '
                        f"no extra prose. Allowed tools: [{', '.join(allowed_tools)}]. "
                        "If you need to look up or change data, invoke the tool directly rather "
                        "than promising to do so."
                    ),
                }
            )

        if canonical_json is None:
            fallback_text = _strip_complete_prefix(_THINK_BLOCK_RE.sub("", last_raw).strip())
            if respond_tool:
                canonical_json = json.dumps(
                    {"name": respond_tool, "arguments": {"content": fallback_text or "How can I help you?"}},
                    ensure_ascii=False,
                )
            else:
                canonical_json = fallback_text

        sess.json_tool_messages.append({"role": "assistant", "content": canonical_json})
        return {
            "reply": canonical_json,
            "status": "completed",
            "steps": steps_used,
        }

    def _run_tb_shell_actor_worker(
        self,
        instruction: str,
        exec_callback: Callable[[str, int], Tuple[int, str, str]],
    ) -> str:
        """Bootstrap an isolated ActorII VM + AgentHarness wired to `exec_callback` via `Actor[#Host]`."""
        self._configure_llm_env_locked()
        raw_tb_steps = os.environ.get("ACTORII_TB_MAX_STEPS", "32").strip()
        try:
            tb_steps = max(10, min(80, int(raw_tb_steps)))
        except ValueError:
            tb_steps = 32
        tb_steps = max(tb_steps, self.max_steps) if self.max_steps > 32 else tb_steps
        raw_wall = os.environ.get("ACTORII_TB_TASK_WALL_BUDGET_SEC", "780").strip()
        try:
            wall_budget = max(0.0, float(raw_wall))
        except ValueError:
            wall_budget = 780.0

        from actorii.core import Symbol
        from actorii.harness import bootstrap_agent_harness

        vm, harness, _sandbox = bootstrap_agent_harness(
            name="Bilby",
            model=self.model,
            endpoint=self.endpoint,
            max_steps=tb_steps,
            max_failures=12,
            gas_limit=self.gas_limit,
            enable_guardrails=True,
            enable_memory_graph=self.enable_memory_graph,
            enable_engrams=self.enable_engrams,
            memory_namespace=f"tb_a2a_{uuid.uuid4().hex[:8]}",
        )
        prev_lock = getattr(vm, "lock_system_singletons", True)
        vm.lock_system_singletons = False
        bridge = _build_a2a_remote_host_bridge(
            exec_callback,
            max_steps=tb_steps,
            wall_budget_sec=wall_budget,
            harness=harness,
        )
        try:
            vm.expose_object(bridge, global_key="#Host")
            actor_pool = vm.global_vars.get("Actor")
            if isinstance(actor_pool, dict):
                for host_only_key in _HOST_ONLY_TWINS:
                    actor_pool.pop(host_only_key, None)
                    actor_pool.pop(Symbol(host_only_key), None)
                # Enforce per-task wall-clock deadline at every LLM turn too, preventing
                # multi-minute pure-VM/no-host-tool spins (e.g. feal-linear-cryptanalysis).
                llm_proxy = actor_pool.get(Symbol("#LLM")) or actor_pool.get("#LLM")
                llm_target = getattr(llm_proxy, "target", None) if llm_proxy is not None else None
                if llm_target is not None and hasattr(llm_target, "complete") and wall_budget > 0:
                    orig_complete = llm_target.complete

                    def _budgeted_complete(prompt_or_messages: Any, options_or_harness: Any = None) -> str:
                        if bridge._elapsed_sec() >= wall_budget:
                            bridge.wall_budget_exceeded = True
                            return (
                                f"COMPLETE: Reached {int(wall_budget)}s per-task time budget after "
                                f"{bridge.exec_count} commands; handing current workspace cleanly to verifier."
                            )
                        return orig_complete(prompt_or_messages, options_or_harness)

                    llm_target.complete = _budgeted_complete  # type: ignore[method-assign]
        finally:
            vm.lock_system_singletons = prev_lock

        goal_text = (
            "TERMINAL-BENCH CONTAINER TASK (authorized isolated Docker sandbox bound to `Actor[#Host]`):\n"
            "- On Step 1, ALWAYS immediately emit an Actor 4.1 command ending in `!!` "
            '(e.g. `execShell(Actor[#Host], "ls -la /app", 15)!!`) to inspect the container. Never exit with 0 commands.\n'
            '- Prefer `writeFile(Actor[#Host], path, """...""")!!` and `editFile(Actor[#Host], path, """old""", """new""")!!` '
            "over brittle nested shell quoting (`perl -0pi`, `sed -i`, multiline `python3 -c`). Both work even without `python3` in the container.\n"
            "- Be disciplined with your step and time budget: after 2-3 failed probes or downloads, pivot instead of spinning; "
            "when compiling inside Docker, use modest parallelism (`make -j4`, never `-j28`), and inspect the FIRST error (`head -40`).\n"
            "- Before replying `COMPLETE: <summary>`, verify EVERY requirement in the instruction — including edge cases, "
            "exact output file paths/formats, and clean repo/service state.\n\n"
            f"TASK INSTRUCTION:\n{instruction}"
        )
        try:
            raw = vm.eval_chunk(f"runGoal(Actor[#Harness], {json.dumps(goal_text)}, {tb_steps})!!")
            if bridge.exec_count == 0:
                nudge_goal = (
                    "REQUIRED RETRY — ZERO CONTAINER COMMANDS EXECUTED:\n"
                    "You finished without running any command in the isolated Docker container. "
                    "This is an authorized sandbox evaluation; inspect `/app` FIRST using "
                    '`execShell(Actor[#Host], "ls -la /app", 15)!!`, solve the task inside the container, '
                    "verify your outputs, and then reply `COMPLETE: <summary>`.\n\n"
                    f"TASK INSTRUCTION:\n{instruction}"
                )
                raw = vm.eval_chunk(f"runGoal(Actor[#Harness], {json.dumps(nudge_goal)}, {tb_steps})!!")
            return _strip_complete_prefix(str(raw or ""))
        except _TaskWallBudgetReached as budget_exc:
            sys.stderr.write(f"[agentbeats-purple] {budget_exc}\n")
            sys.stderr.flush()
            return f"Reached per-task time budget after {bridge.exec_count} commands; ready for verification."

    def _execute_tb_shell_turn_locked(
        self,
        sess: _ContextSession,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        kind = payload.get("kind")
        if kind == "task":
            if sess.tb_shell_session is not None:
                sess.tb_shell_session.close()
            worker_fn = self._tb_shell_worker or self._run_tb_shell_actor_worker
            sess.tb_shell_session = _TBShellSession(worker_fn=worker_fn)
            instruction = str(payload.get("instruction") or "")
            out_msg = sess.tb_shell_session.start(instruction)
        elif kind == "exec_result":
            if sess.tb_shell_session is None:
                out_msg = {"kind": "final", "output": "ERROR: exec_result received with no active task session."}
            else:
                out_msg = sess.tb_shell_session.feed_result(
                    int(payload.get("exit_code", 0) or 0),
                    str(payload.get("stdout", "") or ""),
                    str(payload.get("stderr", "") or ""),
                )
        else:
            out_msg = {"kind": "final", "output": f"ERROR: unsupported terminal-bench-shell-v1 kind {kind!r}"}

        if out_msg.get("kind") == "final" and sess.tb_shell_session is not None:
            steps_n = sess.tb_shell_session.exec_count
            sess.tb_shell_session.close()
            sess.tb_shell_session = None
        else:
            steps_n = sess.tb_shell_session.exec_count if sess.tb_shell_session is not None else 0

        return {
            "reply": json.dumps(out_msg, ensure_ascii=False),
            "status": "completed",
            "steps": steps_n,
        }

    def _run_swebench_actor_worker(self, problem: Dict[str, Any]) -> str:
        """Solve a SWE-bench Pro instance inside its Docker container via ActorII `AgentHarness` and return JSON patch."""
        self._configure_llm_env_locked()
        instance_id = str(problem.get("instance_id") or "").strip()
        docker_image = str(problem.get("docker_image") or "").strip()
        problem_statement = str(problem.get("problem_statement") or "").strip()
        base_commit = str(problem.get("base_commit") or "").strip()
        repo_name = str(problem.get("repo") or "").strip()
        hints = str(problem.get("hints") or "").strip()

        raw_steps = os.environ.get("ACTORII_SWE_MAX_STEPS", "22").strip()
        try:
            swe_steps = max(8, min(60, int(raw_steps)))
        except ValueError:
            swe_steps = 22
        raw_wall = os.environ.get("ACTORII_SWE_WALL_BUDGET_SEC", "900").strip()
        try:
            wall_budget = max(0.0, float(raw_wall))
        except ValueError:
            wall_budget = 900.0

        def _log(msg: str) -> None:
            sys.stderr.write(f"[swebench:{instance_id}] {msg}\n")
            sys.stderr.flush()

        # Pull image if not already cached locally
        insp = subprocess.run(
            ["docker", "image", "inspect", docker_image],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=30,
        )
        if insp.returncode != 0:
            _log(f"Pulling {docker_image}...")
            pull_cp = subprocess.run(
                ["docker", "pull", docker_image],
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                timeout=600,
            )
            if pull_cp.returncode != 0:
                _log(f"ERROR pulling {docker_image}: {pull_cp.stderr.strip()[:300]}")
                return json.dumps({"instance_id": instance_id, "patch": ""})

        # Launch isolated sibling container with safe sleep entrypoint
        cname = f"bilby-swe-{uuid.uuid4().hex[:10]}"
        start_cp = subprocess.run(
            [
                "docker", "run", "-d", "--rm",
                "--name", cname,
                "--entrypoint", "sh",
                docker_image, "-c", "sleep 3600",
            ],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        if start_cp.returncode != 0:
            _log(f"ERROR starting container: {start_cp.stderr.strip()[:300]}")
            return json.dumps({"instance_id": instance_id, "patch": ""})
        cid = start_cp.stdout.strip() or cname
        patch = ""

        try:
            # Detect repo root (/app for SWE-bench Pro, /testbed fallback)
            probe_cp = subprocess.run(
                ["docker", "exec", cid, "sh", "-c", "if [ -d /app/.git ]; then echo /app; elif [ -d /testbed/.git ]; then echo /testbed; else echo /app; fi"],
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                timeout=20,
            )
            repo_dir = (probe_cp.stdout.strip() or "/app").splitlines()[-1].strip()
            _log(f"Container {cid[:12]} started (repo_dir={repo_dir}, steps={swe_steps}, wall={int(wall_budget)}s)")

            cmd_idx = {"n": 0}

            def _docker_exec(cmd: str, timeout_sec: int) -> Tuple[int, str, str]:
                cmd_idx["n"] += 1
                _log(f"cmd#{cmd_idx['n']}: {cmd[:140]}")
                eff_to = max(10, min(330, int(timeout_sec or 60) + 10))
                try:
                    cp = subprocess.run(
                        ["docker", "exec", "-w", repo_dir, cid, "sh", "-c", cmd],
                        capture_output=True,
                        text=True,
                        stdin=subprocess.DEVNULL,
                        timeout=eff_to,
                    )
                    return cp.returncode, cp.stdout or "", cp.stderr or ""
                except subprocess.TimeoutExpired as exc:
                    out_s = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                    err_s = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                    return 124, out_s, f"{err_s}\n[docker-exec-timeout after {eff_to}s]".strip()

            from actorii.core import Symbol
            from actorii.harness import bootstrap_agent_harness

            vm, harness, _sandbox = bootstrap_agent_harness(
                name="Bilby",
                model=self.model,
                endpoint=self.endpoint,
                max_steps=swe_steps,
                max_failures=10,
                gas_limit=self.gas_limit,
                enable_guardrails=True,
                enable_memory_graph=self.enable_memory_graph,
                enable_engrams=self.enable_engrams,
                memory_namespace=f"swe_a2a_{uuid.uuid4().hex[:8]}",
            )
            prev_lock = getattr(vm, "lock_system_singletons", True)
            vm.lock_system_singletons = False
            bridge = _build_a2a_remote_host_bridge(
                _docker_exec,
                max_steps=swe_steps,
                wall_budget_sec=wall_budget,
                harness=harness,
            )
            try:
                vm.expose_object(bridge, global_key="#Host")
                actor_pool = vm.global_vars.get("Actor")
                if isinstance(actor_pool, dict):
                    for host_only_key in _HOST_ONLY_TWINS:
                        actor_pool.pop(host_only_key, None)
                        actor_pool.pop(Symbol(host_only_key), None)
                    llm_proxy = actor_pool.get(Symbol("#LLM")) or actor_pool.get("#LLM")
                    llm_target = getattr(llm_proxy, "target", None) if llm_proxy is not None else None
                    if llm_target is not None and hasattr(llm_target, "complete") and wall_budget > 0:
                        orig_complete = llm_target.complete

                        def _budgeted_complete(prompt_or_messages: Any, options_or_harness: Any = None) -> str:
                            if bridge._elapsed_sec() >= wall_budget:
                                bridge.wall_budget_exceeded = True
                                return (
                                    f"COMPLETE: Reached {int(wall_budget)}s per-instance time budget after "
                                    f"{bridge.exec_count} commands; extracting final git diff."
                                )
                            return orig_complete(prompt_or_messages, options_or_harness)

                        llm_target.complete = _budgeted_complete  # type: ignore[method-assign]
            finally:
                vm.lock_system_singletons = prev_lock

            hints_block = f"\nHINTS:\n{hints}\n" if hints else ""
            goal_text = (
                f"SWE-BENCH PRO SOFTWARE ENGINEERING TASK (isolated Docker repo at `{repo_dir}`, bound to `Actor[#Host]`):\n"
                f"Repository: {repo_name or 'unknown'} | Instance: {instance_id} | Base commit: {base_commit or 'HEAD'}\n"
                "- On Step 1, IMMEDIATELY run an Actor 4.1 command ending in `!!` (e.g. `execShell(Actor[#Host], \"git status && ls -la\", 15)!!`) "
                "to explore the repo and locate the relevant source files.\n"
                "- Workflow: (1) Search & read the relevant source files (`searchFile`, `readFile`), "
                "(2) reproduce the issue with a quick script in `/tmp/repro` (NOT inside the repo directory so git stays clean), "
                "(3) make minimal, surgical edits to non-test source files using `editFile(Actor[#Host], path, \"\"\"old\"\"\", \"\"\"new\"\"\")!!` "
                "(or `writeFile` + `git add <file>` ONLY if creating a genuinely required new source module), "
                "(4) re-run your reproduction script and the repo's relevant tests to verify both the fix and zero regressions, "
                "(5) verify `git diff` is clean and does NOT modify test files, then reply `COMPLETE: <concise summary>`.\n"
                "- Keep shell outputs bounded (`head -n 80`, `tail -n 60`) and be disciplined with your step/time budget.\n\n"
                f"PROBLEM STATEMENT:\n{problem_statement}\n{hints_block}"
            )
            try:
                vm.eval_chunk(f"runGoal(Actor[#Harness], {json.dumps(goal_text)}, {swe_steps})!!")
                if bridge.exec_count == 0:
                    nudge = (
                        "REQUIRED RETRY — ZERO REPO COMMANDS EXECUTED:\n"
                        f"Inspect `{repo_dir}` FIRST using `execShell(Actor[#Host], \"ls -la\", 15)!!`, "
                        "apply the minimal fix to non-test source files, verify it, and reply `COMPLETE:`.\n\n"
                        f"PROBLEM STATEMENT:\n{problem_statement}"
                    )
                    vm.eval_chunk(f"runGoal(Actor[#Harness], {json.dumps(nudge)}, {swe_steps})!!")
            except _TaskWallBudgetReached as budget_exc:
                _log(str(budget_exc))
            except Exception as exc:
                _log(f"ActorII worker exception: {type(exc).__name__}: {exc}")

            # Extract unified git diff cleanly from the container
            diff_cp = subprocess.run(
                ["docker", "exec", "-w", repo_dir, cid, "git", "diff", "HEAD"],
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                timeout=30,
            )
            patch = strip_binary_diff_hunks(diff_cp.stdout or "")
            _log(f"Finished (cmds={bridge.exec_count}, patch_bytes={len(patch)})")
        finally:
            subprocess.run(
                ["docker", "rm", "-f", cid],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                timeout=30,
            )
            # If patch is empty, green agent skips evaluate_patch & image cleanup — reclaim runner disk here.
            if not patch:
                subprocess.run(
                    ["docker", "rmi", "-f", docker_image],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    stdin=subprocess.DEVNULL,
                    timeout=60,
                )

        return json.dumps({"instance_id": instance_id, "patch": patch}, ensure_ascii=False)

    def _run_mlebench_actor_worker(self, prompt: str, mle_payload: Dict[str, Any]) -> Dict[str, Any]:
        """Solve an MLE-bench Kaggle competition via ActorII `AgentHarness` and return `submission.csv` artifact bytes."""
        self._configure_llm_env_locked()
        run_tag = uuid.uuid4().hex[:8]
        raw_steps = os.environ.get("ACTORII_MLE_MAX_STEPS", "36").strip()
        try:
            mle_steps = max(8, min(60, int(raw_steps)))
        except ValueError:
            mle_steps = 36
        raw_wall = os.environ.get("ACTORII_MLE_WALL_BUDGET_SEC", "1200").strip()
        try:
            wall_budget = max(0.0, float(raw_wall))
        except ValueError:
            wall_budget = 1200.0

        def _log(msg: str) -> None:
            sys.stderr.write(f"[mlebench:{run_tag}] {msg}\n")
            sys.stderr.flush()

        base_root = Path("/workspace") if Path("/workspace").is_dir() and os.access("/workspace", os.W_OK) else Path(tempfile.gettempdir())
        workdir = base_root / f"mle_{run_tag}"
        workdir.mkdir(parents=True, exist_ok=True)
        sub_bytes: Optional[bytes] = None
        val_summary = "no submission produced"
        cmd_count = 0

        try:
            extracted = safe_extract_tar_bytes(mle_payload["tar_bytes"], workdir)
            raw_data_dir = _locate_mle_data_dir(workdir)
            data_dir = _sync_home_data_dir(raw_data_dir)
            _log(
                f"Extracted {len(extracted)} files to {workdir} (data_dir={data_dir}, "
                f"steps={mle_steps}, wall={int(wall_budget)}s)"
            )

            # Pre-read description.md and data directory listing to eliminate wasted Step-1 guesswork
            data_listing = []
            for p in sorted(data_dir.iterdir()):
                try:
                    sz = p.stat().st_size if p.is_file() else 0
                    data_listing.append(f"{p.name} ({sz:,} B)" if p.is_file() else f"{p.name}/")
                except OSError:
                    data_listing.append(p.name)
            desc_excerpt = ""
            desc_path = data_dir / "description.md"
            if desc_path.is_file():
                desc_excerpt = desc_path.read_text(encoding="utf-8", errors="replace")[:4500]

            def _local_exec(cmd: str, timeout_sec: int) -> Tuple[int, str, str]:
                eff_to = max(10, min(330, int(timeout_sec or 90) + 10))
                try:
                    cp = subprocess.run(
                        ["bash", "-lc", cmd],
                        cwd=str(workdir),
                        capture_output=True,
                        text=True,
                        stdin=subprocess.DEVNULL,
                        timeout=eff_to,
                    )
                    return cp.returncode, cp.stdout or "", cp.stderr or ""
                except subprocess.TimeoutExpired as exc:
                    out_s = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                    err_s = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                    return 124, out_s, f"{err_s}\n[local-exec-timeout after {eff_to}s]".strip()

            from actorii.core import Symbol
            from actorii.harness import bootstrap_agent_harness

            vm, harness, _sandbox = bootstrap_agent_harness(
                name="Bilby",
                model=self.model,
                endpoint=self.endpoint,
                max_steps=mle_steps,
                max_failures=10,
                gas_limit=self.gas_limit,
                enable_guardrails=True,
                enable_memory_graph=self.enable_memory_graph,
                enable_engrams=self.enable_engrams,
                memory_namespace=f"mle_a2a_{run_tag}",
            )
            prev_lock = getattr(vm, "lock_system_singletons", True)
            vm.lock_system_singletons = False
            bridge = _build_a2a_remote_host_bridge(
                _local_exec,
                max_steps=mle_steps,
                wall_budget_sec=wall_budget,
                harness=harness,
                log_fn=_log,
            )
            try:
                vm.expose_object(bridge, global_key="#Host")
                actor_pool = vm.global_vars.get("Actor")
                if isinstance(actor_pool, dict):
                    for host_only_key in _HOST_ONLY_TWINS:
                        actor_pool.pop(host_only_key, None)
                        actor_pool.pop(Symbol(host_only_key), None)
                    llm_proxy = actor_pool.get(Symbol("#LLM")) or actor_pool.get("#LLM")
                    llm_target = getattr(llm_proxy, "target", None) if llm_proxy is not None else None
                    if llm_target is not None and hasattr(llm_target, "complete") and wall_budget > 0:
                        orig_complete = llm_target.complete

                        def _budgeted_complete(prompt_or_messages: Any, options_or_harness: Any = None) -> str:
                            if bridge._elapsed_sec() >= wall_budget:
                                bridge.wall_budget_exceeded = True
                                return (
                                    f"COMPLETE: Reached {int(wall_budget)}s MLE-bench wall budget after "
                                    f"{bridge.exec_count} commands; returning best validated submission.csv."
                                )
                            return orig_complete(prompt_or_messages, options_or_harness)

                        llm_target.complete = _budgeted_complete  # type: ignore[method-assign]
            finally:
                vm.lock_system_singletons = prev_lock

            goal_text = (
                f"MLE-BENCH MACHINE LEARNING COMPETITION TASK (working directory `{workdir}`, dataset at `{data_dir}`, bound to `Actor[#Host]`):\n"
                f"Dataset files in `{data_dir}`: {', '.join(data_listing[:40])}\n"
                f"Final submission output path (REQUIRED): `{workdir}/submission.csv` (also keep your best copy at `{workdir}/best_submission.csv`)\n\n"
                "DISCIPLINED MEDAL-HUNTING WORKFLOW:\n"
                "1. Step 1 (EDA): IMMEDIATELY run an Actor 4.1 command ending in `!!` (e.g. `execShell(Actor[#Host], \"python3 -u -c '...'\", 30)!!`) "
                "to inspect `train`/`test`/`sample_submission` shapes, columns, dtypes, unique `(H, W)` image shapes if vision, target balance, missingness, composite ID/group patterns, CPU cores (`nproc`), and installed ML packages (`lightgbm`, `catboost`, `xgboost`, `sklearn`, `torch`, `scipy`, `cv2`).\n"
                f"2. Steps 2–3 (FAST VERIFIED BASELINE FIRST): Write a clean script (`writeFile`) implementing leak-free 5-fold (or GroupKFold/StratifiedGroupKFold by image/group ID) CV matching the EXACT competition metric in `description.md`, train a fast baseline (<45s), write `{workdir}/submission.csv` + `{workdir}/best_submission.csv`, and verify exact header, row count, ID alignment, zero NaN/Inf, and sensible prediction distribution against `sample_submission.csv`.\n"
                "3. Steps 4+ (ERROR-ANALYSIS & DIVERSITY CV RATCHET):\n"
                "   - Print the top-15 highest-confidence WRONG OOF rows / worst residual slices (do NOT assume `shap` is installed) to discover missing domain/structural features and deterministic imputation rules.\n"
                "   - General ML Engineering Rules (Offline CPU Container — NO internet downloads of pretrained weights!):\n"
                "     * Compute Budget & Profiling: ALWAYS run training scripts unbuffered (`python3 -u`) and benchmark 1 single epoch / 1 single fold FIRST (`<15s`) before launching any multi-fold neural network on CPU — compute `sec_per_epoch * epochs * folds` and immediately shrink/switch to crops or fast GBDT if projected wall time > 180s!\n"
                "     * Tabular: NEVER drop raw original numeric/categorical columns when adding engineered aggregates (`sum`, `mean`, `max`, ratios) — always build `feature_cols` programmatically from ALL original columns minus `[id_col, target_col]`, APPEND engineered features, and only prune a column if paired-fold OOF CV strictly improves. Label-free structural features computed on combined `train+test` (group sizes, composite-ID splits, frequency counts, deterministic within-group constant fills) ARE valid & leak-free; always isolate target-dependent transforms/encodings strictly inside CV folds. Blend diverse families (LightGBM + CatBoost + XGBoost + regularized MLP/Logistic/ExtraTrees) with multi-seed averaging.\n"
                "     * Code Hygiene (Zero-Bug Averaging & NaNs): NEVER accumulate test predictions via hardcoded manual divisors (`pred += p / N`) or patch divisors with `sed`! Always append each fold/seed/model's test probabilities to a list (`test_preds.append(p)`) and compute `np.mean(test_preds, axis=0)`, asserting `abs(test_pred_mean - oof_pred_mean) < 0.04` before saving. Always wrap `LogisticRegression`/`Ridge`/`MLP*` in `Pipeline([('imp', SimpleImputer(strategy='median')), ('sc', StandardScaler()), ('clf', ...)])` so `NaN`s never crash.\n"
                "     * Text/NLP on CPU: Use `TfidfVectorizer` (NOT `CountVectorizer`) with `sublinear_tf=True` across word `(1,2)` + char_wb `(3,5)` views, keep matrices sparse (never `.toarray()`), and train exact `LogisticRegression` / NB-SVM log-count-ratio + LightGBM on OOF linear features.\n"
                "     * Paired Image-to-Image / Restoration / Denoising on CPU: NEVER rely solely on unsupervised filters (`fastNlMeansDenoising`) AND NEVER burn 3+ minutes on untimed full-resolution CPU PyTorch CNNs! ALWAYS start with a fast (`20–45s`) vectorized OpenCV/SciPy multi-scale feature extractor per pixel (raw intensity, multiple median/Gaussian/bilateral blurs, morphological close/open background estimates + background-subtracted residual, local min/max/std, Sobel/Laplacian edges, and small 3×3/5×5 neighbor intensities) -> LightGBM/CatBoost/Ridge pixel regressor trained on `200k–400k` sampled pixels with image-level K-fold CV to lock in a strong baseline FIRST; then optionally blend with a timed patch-cropped (`64×64`/`128×128`) residual CNN.\n"
                "     * Image Classification on Offline CPU: Compact scratch PyTorch CNN (`torch.set_num_threads(nproc)`, `mkldnn`, flips/rotations/TTA, 2–3 seeds) blended with HOG/color/texture GBDT.\n"
                "     * Metric-matched OOF post-processing: Accuracy/F1 -> nested/paired-fold CV probability threshold tuning; ROC-AUC -> rank or log-odds averaging; LogLoss -> calibrated probabilities; RMSE -> regression blend + valid-range clipping.\n"
                f"   - RATCHET RULE: ONLY overwrite `{workdir}/submission.csv` and `{workdir}/best_submission.csv` when paired-fold OOF CV strictly improves AND format validation passes!\n"
                f"4. Budget discipline: Keep every training script bounded (`n_jobs=-1`, < 240s per run, print fold scores + mean ± std + elapsed seconds). Use your time budget wisely to push for Silver/Gold rather than quitting after one quick pass. Before emitting `COMPLETE: <summary with final CV score>`, verify `{workdir}/submission.csv` exists and matches `sample_submission.csv`.\n\n"
                f"BENCHMARK INSTRUCTIONS:\n{prompt[:2500]}\n\n"
                f"COMPETITION DESCRIPTION (`{data_dir}/description.md`):\n{desc_excerpt}"
            )

            try:
                vm.eval_chunk(f"runGoal(Actor[#Harness], {json.dumps(goal_text)}, {mle_steps})!!")
                if bridge.exec_count == 0:
                    nudge = (
                        "REQUIRED RETRY — ZERO COMMANDS EXECUTED:\n"
                        f"Inspect `{data_dir}`, build a leak-free 5-fold CV model, write a valid `{workdir}/submission.csv`, "
                        "verify it against sample_submission.csv, and emit `COMPLETE:`."
                    )
                    vm.eval_chunk(f"runGoal(Actor[#Harness], {json.dumps(nudge)}, {mle_steps})!!")
                elif _should_run_mle_wave2(
                    elapsed_sec=bridge._elapsed_sec(),
                    wall_budget_sec=wall_budget,
                    exec_count=bridge.exec_count,
                    max_steps=mle_steps,
                    wall_budget_exceeded=bridge.wall_budget_exceeded,
                ):
                    w1_path, w1_msg = find_best_mle_submission(workdir, data_dir)
                    best_sub = workdir / "best_submission.csv"
                    w1_preserved = False
                    if w1_path is not None and validate_mle_submission_csv(w1_path, data_dir)[0]:
                        if not best_sub.is_file() or not validate_mle_submission_csv(best_sub, data_dir)[0]:
                            shutil.copy2(w1_path, best_sub)
                            _log(f"Preserved Wave-1 validated submission to best_submission.csv ({w1_msg})")
                        w1_preserved = True
                    rem_steps = max(4, mle_steps - bridge.exec_count)
                    rem_sec = max(60, int(wall_budget - bridge._elapsed_sec()))
                    _log(
                        f"Triggering Wave-2 medal-push pass (elapsed={int(bridge._elapsed_sec())}s/{int(wall_budget)}s, "
                        f"cmds={bridge.exec_count}/{mle_steps}, rem_steps={rem_steps}, w1_preserved={w1_preserved})"
                    )
                    w1_note = (
                        f"current validated best preserved at `{best_sub}`"
                        if w1_preserved
                        else "NO valid submission.csv exists yet — build and validate one first!"
                    )
                    wave2_prompt = (
                        f"WAVE-2 MEDAL-PUSH PASS ({rem_sec}s and {rem_steps} steps remaining; {w1_note}):\n"
                        "You stopped early with >45% of your time budget unused! Run ONE disciplined improvement wave to push from Bronze toward Silver/Gold:\n"
                        "1. Inspect the top-15 worst / highest-confidence misclassified OOF rows (or largest residuals) to spot missing domain/structural features, composite-ID/group-level deterministic fills, or interaction terms.\n"
                        "2. Add at least one genuinely diverse model family you haven't blended yet (e.g. `Pipeline([SimpleImputer, StandardScaler, LogisticRegression/MLP])`, CatBoost, ExtraTrees, or multi-seed GBDT).\n"
                        "3. Always average test predictions via `np.mean(test_preds, axis=0)` (NEVER hardcoded `/N` divisors or `sed` edits), optimize ensemble weights + metric-matched OOF post-processing, and assert test prediction balance matches OOF (`abs(test_mean - oof_mean) < 0.04`).\n"
                        f"4. Write experimental predictions to `{workdir}/candidate_preds.csv` first; ONLY overwrite `{best_sub}` and `{workdir}/submission.csv` if paired-fold OOF CV strictly improves AND format validation passes; otherwise leave `{best_sub}` untouched. Then emit `COMPLETE: <final CV comparison>`."
                    )
                    vm.eval_chunk(f"runGoal(Actor[#Harness], {json.dumps(wave2_prompt)}, {rem_steps})!!")
            except _TaskWallBudgetReached as budget_exc:
                _log(str(budget_exc))
            except Exception as exc:
                _log(f"ActorII MLE worker exception: {type(exc).__name__}: {exc}")

            cmd_count = bridge.exec_count
            best_path, val_summary = find_best_mle_submission(workdir, data_dir)
            if best_path is not None:
                sub_bytes = best_path.read_bytes()
                _log(f"Selected submission {best_path} ({len(sub_bytes)} bytes): {val_summary}")
            else:
                _log(f"WARNING: {val_summary} after {cmd_count} commands")
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

        artifact_files: List[Dict[str, Any]] = []
        if sub_bytes:
            artifact_files.append(
                {
                    "name": "submission.csv",
                    "mime_type": "text/csv",
                    "bytes": sub_bytes,
                }
            )
        reply = (
            f"MLE-bench run finished after {cmd_count} commands. "
            f"Submission status: {val_summary}."
        )
        return {
            "reply": reply,
            "status": "completed",
            "steps": cmd_count,
            "artifact_files": artifact_files,
        }

    def execute_turn(
        self,
        prompt: str,
        *,
        context_id: str,
        task_id: Optional[str] = None,
        max_steps: Optional[int] = None,
        files: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Run one turn inside the isolated session for `context_id` and return execution metadata."""
        steps_budget = int(max_steps or self.max_steps)
        t0 = time.perf_counter()
        sess = self._get_or_create_session(context_id)

        with sess.lock:
            sess.turn_count += 1
            if self._custom_runner is not None:
                try:
                    exec_out = self._custom_runner(prompt, steps_budget, context_id)  # type: ignore[call-arg]
                except TypeError:
                    exec_out = self._custom_runner(prompt, steps_budget)
            else:
                mle_payload = detect_mlebench_task(prompt, files)
                if mle_payload is not None:
                    worker = self._mlebench_worker or self._run_mlebench_actor_worker
                    exec_out = worker(prompt, mle_payload)
                else:
                    tb_payload = parse_terminal_bench_shell_v1(prompt)
                    if tb_payload is not None:
                        exec_out = self._execute_tb_shell_turn_locked(sess, tb_payload)
                    else:
                        swe_problem = parse_swebench_problem(prompt)
                        if swe_problem is not None:
                            worker = self._swebench_worker or self._run_swebench_actor_worker
                            swe_reply = worker(swe_problem)
                            exec_out = {
                                "reply": swe_reply,
                                "status": "completed",
                                "steps": 1,
                            }
                        else:
                            is_first_json_turn = False
                            if sess.turn_count == 1 and sess.json_tool_protocol is None:
                                detected = detect_external_json_tool_protocol(prompt)
                                if detected is not None:
                                    sess.json_tool_protocol = detected
                                    is_first_json_turn = True

                            if sess.json_tool_protocol is not None:
                                exec_out = self._execute_json_tool_turn_locked(
                                    sess,
                                    prompt,
                                    is_first_turn=is_first_json_turn,
                                )
                            else:
                                vm, harness, _sandbox = self._ensure_session_bootstrapped_locked(sess)
                                raw = vm.eval_chunk(
                                    f"runGoal(Actor[#Harness], {json.dumps(prompt)}, {steps_budget})!!"
                                )
                                fields = getattr(harness, "_fields", {}) or {}
                                exec_out = {
                                    "reply": _strip_complete_prefix(str(raw or "")),
                                    "status": str(fields.get("status", "completed") or "completed"),
                                    "steps": int(fields.get("stepCount", 0) or 0),
                                }

            reply_text = _strip_complete_prefix(str(exec_out.get("reply") or ""))
            return {
                "reply": reply_text,
                "status": str(exec_out.get("status", "completed") or "completed"),
                "steps": int(exec_out.get("steps", 0) or 0),
                "turn": sess.turn_count,
                "contextId": context_id,
                "taskId": task_id,
                "model": self.model,
                "elapsedSeconds": round(time.perf_counter() - t0, 3),
                "artifact_files": list(exec_out.get("artifact_files") or []),
            }

    def run_task(
        self,
        prompt: str,
        *,
        task_id: Optional[str] = None,
        context_id: Optional[str] = None,
        max_steps: Optional[int] = None,
        files: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Run a task through ActorII (or injected runner) and return an A2A Task dict.

        Important: On `completed`, the final reply is placed ONLY in `artifacts` (not duplicated in
        `status.message`), matching `a2a-sdk` `TaskUpdater.add_artifact()` + `complete()` and
        preventing double concatenation in AgentBeats `messenger.py`.
        """
        tid = task_id or f"task-{uuid.uuid4().hex[:12]}"
        cid = context_id or f"ctx-{uuid.uuid4().hex[:12]}"
        t0 = time.perf_counter()

        try:
            res = self.execute_turn(prompt, context_id=cid, task_id=tid, max_steps=max_steps, files=files)
            state = "completed"
            reply_text = res["reply"]
            status_obj: Dict[str, Any] = {
                "state": state,
                "timestamp": _utc_now_iso(),
            }
            art_parts: List[Dict[str, Any]] = [{"kind": "text", "text": reply_text}]
            for af in res.get("artifact_files") or []:
                art_parts.append(
                    {
                        "kind": "file",
                        "file": {
                            "name": af["name"],
                            "mimeType": af.get("mime_type", "text/csv"),
                            "bytes": base64.b64encode(af["bytes"]).decode("ascii"),
                        },
                    }
                )
            artifacts = [
                {
                    "artifactId": f"art-{uuid.uuid4().hex[:10]}",
                    "name": "submission" if res.get("artifact_files") else "response",
                    "parts": art_parts,
                }
            ]
            meta = {
                "model": self.model,
                "harnessStatus": res["status"],
                "steps": res["steps"],
                "turn": res["turn"],
                "elapsedSeconds": res["elapsedSeconds"],
            }
        except Exception as exc:
            state = "failed"
            err_text = f"ERROR ({type(exc).__name__}): {exc}"
            status_obj = {
                "state": state,
                "timestamp": _utc_now_iso(),
                "message": {
                    "kind": "message",
                    "messageId": f"msg-{uuid.uuid4().hex[:12]}",
                    "role": "agent",
                    "parts": [{"kind": "text", "text": err_text}],
                },
            }
            artifacts = []
            meta = {
                "model": self.model,
                "error": f"{type(exc).__name__}: {exc}",
                "elapsedSeconds": round(time.perf_counter() - t0, 3),
            }

        task_record: Dict[str, Any] = {
            "kind": "task",
            "id": tid,
            "contextId": cid,
            "status": status_obj,
            "artifacts": artifacts,
            "metadata": meta,
        }
        with self._lock:
            self.tasks[tid] = task_record
        return task_record

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self.tasks.get(task_id)

    def cancel_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            task = self.tasks.get(task_id)
            if task is None:
                return None
            task["status"]["state"] = "canceled"
            task["status"]["timestamp"] = _utc_now_iso()
            return task


if HAS_A2A_SDK:

    def _extract_prompt_from_a2a_message(msg: Any) -> str:
        """Extract all TextPart and DataPart content from an `a2a.types.Message`."""
        chunks: List[str] = []
        for part in getattr(msg, "parts", None) or []:
            root = getattr(part, "root", part)
            if isinstance(root, TextPart):
                if root.text:
                    chunks.append(root.text)
            elif isinstance(root, DataPart):
                if root.data is not None:
                    chunks.append(json.dumps(root.data, indent=2))
            elif hasattr(root, "text") and isinstance(root.text, str):
                chunks.append(root.text)
        return "\n".join(c.strip() for c in chunks if c and c.strip()).strip()

    def _extract_files_from_a2a_message(msg: Any) -> List[Dict[str, Any]]:
        """Extract all `FilePart` (`FileWithBytes`) attachments from an `a2a.types.Message`."""
        out: List[Dict[str, Any]] = []
        for part in getattr(msg, "parts", None) or []:
            root = getattr(part, "root", part)
            if isinstance(root, FilePart):
                fdata = getattr(root, "file", None)
                if isinstance(fdata, FileWithBytes) and getattr(fdata, "bytes", None):
                    try:
                        raw = base64.b64decode(fdata.bytes)
                    except Exception:
                        continue
                    out.append(
                        {
                            "name": str(getattr(fdata, "name", None) or "attachment.bin"),
                            "mime_type": str(getattr(fdata, "mime_type", None) or "application/octet-stream"),
                            "bytes": raw,
                        }
                    )
        return out

    class BilbyA2AExecutor(AgentExecutor):
        """Official `a2a-sdk` AgentExecutor wrapping `BilbyPurpleRuntime`."""

        _TERMINAL_STATES = {
            TaskState.completed,
            TaskState.canceled,
            TaskState.failed,
            TaskState.rejected,
        }

        def __init__(self, runtime: BilbyPurpleRuntime) -> None:
            self.runtime = runtime

        async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
            msg = context.message
            if not msg:
                raise ServerError(error=InvalidRequestError(message="Missing message in request"))

            task = context.current_task
            if task and task.status.state in self._TERMINAL_STATES:
                raise ServerError(
                    error=InvalidRequestError(
                        message=f"Task {task.id} already processed (state: {task.status.state})"
                    )
                )

            if not task:
                task = new_task(msg)
                await event_queue.enqueue_event(task)

            context_id = task.context_id or f"ctx-{uuid.uuid4().hex[:12]}"
            updater = TaskUpdater(event_queue, task.id, context_id)
            await updater.start_work()

            prompt = _extract_prompt_from_a2a_message(msg)
            files = _extract_files_from_a2a_message(msg)
            if not prompt and not files:
                await updater.failed(
                    new_agent_text_message(
                        "Empty message prompt.",
                        context_id=context_id,
                        task_id=task.id,
                    )
                )
                return

            try:
                exec_task = asyncio.create_task(
                    asyncio.to_thread(
                        self.runtime.execute_turn,
                        prompt,
                        context_id=context_id,
                        task_id=task.id,
                        files=files,
                    )
                )
                while not exec_task.done():
                    try:
                        res = await asyncio.wait_for(asyncio.shield(exec_task), timeout=45.0)
                        break
                    except asyncio.TimeoutError:
                        await updater.update_status(
                            TaskState.working,
                            new_agent_text_message(
                                "working...",
                                context_id=context_id,
                                task_id=task.id,
                            ),
                        )
                else:
                    res = await exec_task
                reply_text = res["reply"]
                art_parts: List[Any] = [Part(root=TextPart(text=reply_text))]
                for af in res.get("artifact_files") or []:
                    art_parts.append(
                        Part(
                            root=FilePart(
                                file=FileWithBytes(
                                    bytes=base64.b64encode(af["bytes"]).decode("ascii"),
                                    name=af["name"],
                                    mime_type=af.get("mime_type", "text/csv"),
                                )
                            )
                        )
                    )
                await updater.add_artifact(
                    parts=art_parts,
                    name="submission" if res.get("artifact_files") else "response",
                )
                await updater.complete()
            except Exception as exc:
                await updater.failed(
                    new_agent_text_message(
                        f"ERROR ({type(exc).__name__}): {exc}",
                        context_id=context_id,
                        task_id=task.id,
                    )
                )

        async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
            raise ServerError(error=UnsupportedOperationError())


def create_a2a_asgi_app(
    *,
    runtime: BilbyPurpleRuntime,
    card_url: str,
) -> Any:
    """Build the official `a2a-sdk` Starlette ASGI app with `/health`, `/.well-known/agent.json`, and `/tasks`."""
    if not HAS_A2A_SDK:
        raise RuntimeError("a2a-sdk[http-server] and uvicorn are required for the ASGI backend.")

    card_dict = build_agent_card(card_url, model=runtime.model, streaming=True)
    skills = [
        AgentSkill(
            id=sk["id"],
            name=sk["name"],
            description=sk["description"],
            tags=sk["tags"],
            examples=sk["examples"],
        )
        for sk in card_dict["skills"]
    ]
    agent_card = AgentCard(
        name=card_dict["name"],
        description=card_dict["description"],
        url=card_dict["url"],
        version=card_dict["version"],
        default_input_modes=card_dict["defaultInputModes"],
        default_output_modes=card_dict["defaultOutputModes"],
        capabilities=AgentCapabilities(
            streaming=True,
            push_notifications=False,
            state_transition_history=True,
        ),
        skills=skills,
    )
    request_handler = DefaultRequestHandler(
        agent_executor=BilbyA2AExecutor(runtime),
        task_store=InMemoryTaskStore(),
    )
    app = A2AStarletteApplication(
        agent_card=agent_card,
        http_handler=request_handler,
    ).build()

    existing_paths = {getattr(r, "path", None) for r in getattr(app, "routes", [])}

    async def _health(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "ok": True,
                "status": "healthy",
                "backend": "a2a-sdk",
                "agent": AGENT_NAME,
                "version": AGENT_VERSION,
                "protocolVersion": A2A_PROTOCOL_VERSION,
                "model": runtime.model,
                "bootstrapped": runtime.is_bootstrapped,
                "activeContexts": runtime.active_contexts,
                "uptimeSeconds": runtime.uptime_seconds,
            }
        )

    async def _legacy_card(_request: Request) -> JSONResponse:
        return JSONResponse(agent_card.model_dump(by_alias=True, exclude_none=True))

    async def _rest_tasks(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception as exc:
            return JSONResponse({"ok": False, "error": f"invalid_json: {exc}"}, status_code=400)
        if not isinstance(body, dict):
            return JSONResponse({"ok": False, "error": "expected_json_object"}, status_code=400)
        prompt, tid, cid = extract_prompt_from_a2a_params(body)
        if not prompt:
            return JSONResponse({"ok": False, "error": "missing_prompt"}, status_code=400)
        max_steps = body.get("max_steps")
        task = await asyncio.to_thread(
            runtime.run_task,
            prompt,
            task_id=tid,
            context_id=cid,
            max_steps=max_steps,
        )
        return JSONResponse(task)

    if "/health" not in existing_paths:
        app.add_route("/health", _health, methods=["GET"])
    if "/.well-known/agent.json" not in existing_paths:
        app.add_route("/.well-known/agent.json", _legacy_card, methods=["GET"])
    if "/tasks" not in existing_paths:
        app.add_route("/tasks", _rest_tasks, methods=["POST"])
    if "/run" not in existing_paths:
        app.add_route("/run", _rest_tasks, methods=["POST"])

    return app


def make_a2a_handler(
    runtime: BilbyPurpleRuntime,
    card_url: str,
) -> type[BaseHTTPRequestHandler]:
    """Create a stdlib HTTP request handler class bound to `runtime` and `card_url`."""

    class _A2AHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: Any) -> None:  # pragma: no cover
            pass

        def _send_json(self, code: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _jsonrpc_error(
            self,
            req_id: Any,
            code: int,
            message: str,
            http_status: int = 200,
        ) -> None:
            self._send_json(
                http_status,
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": code, "message": message},
                },
            )

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/health":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "status": "healthy",
                        "backend": "stdlib",
                        "agent": AGENT_NAME,
                        "version": AGENT_VERSION,
                        "protocolVersion": A2A_PROTOCOL_VERSION,
                        "model": runtime.model,
                        "bootstrapped": runtime.is_bootstrapped,
                        "activeContexts": runtime.active_contexts,
                        "uptimeSeconds": runtime.uptime_seconds,
                    },
                )
                return

            if path in ("/.well-known/agent.json", "/.well-known/agent-card.json"):
                self._send_json(200, build_agent_card(card_url, model=runtime.model, streaming=False))
                return

            self._send_json(404, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > MAX_BODY_BYTES:
                self._send_json(413, {"ok": False, "error": "payload_too_large"})
                return

            try:
                body = json.loads(self.rfile.read(length).decode("utf-8", errors="replace") or "{}")
            except Exception as exc:
                self._jsonrpc_error(None, -32700, f"Parse error: {exc}", http_status=400)
                return

            if not isinstance(body, dict):
                self._jsonrpc_error(None, -32600, "Invalid Request: expected JSON object", http_status=400)
                return

            if path in ("/tasks", "/run"):
                prompt, tid, cid = extract_prompt_from_a2a_params(body)
                if not prompt:
                    self._send_json(400, {"ok": False, "error": "missing_prompt"})
                    return
                max_steps = body.get("max_steps")
                task = runtime.run_task(prompt, task_id=tid, context_id=cid, max_steps=max_steps)
                self._send_json(200, task)
                return

            if path in ("/", "/a2a", "/rpc"):
                req_id = body.get("id")
                method = str(body.get("method") or "").strip()
                params = body.get("params") if isinstance(body.get("params"), dict) else {}

                if method in ("message/send", "tasks/send"):
                    prompt, tid, cid = extract_prompt_from_a2a_params(params)
                    files = extract_files_from_a2a_params(params)
                    if not prompt and not files:
                        self._jsonrpc_error(req_id, -32602, "Invalid params: empty message/prompt")
                        return
                    task = runtime.run_task(prompt, task_id=tid, context_id=cid, files=files)
                    self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": task})
                    return

                if method == "tasks/get":
                    tid = str(params.get("id") or params.get("taskId") or "").strip()
                    task = runtime.get_task(tid) if tid else None
                    if task is None:
                        self._jsonrpc_error(req_id, -32001, f"Task not found: {tid}")
                        return
                    self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": task})
                    return

                if method == "tasks/cancel":
                    tid = str(params.get("id") or params.get("taskId") or "").strip()
                    task = runtime.cancel_task(tid) if tid else None
                    if task is None:
                        self._jsonrpc_error(req_id, -32001, f"Task not found: {tid}")
                        return
                    self._send_json(200, {"jsonrpc": "2.0", "id": req_id, "result": task})
                    return

                self._jsonrpc_error(req_id, -32601, f"Method not found: {method}")
                return

            self._send_json(404, {"ok": False, "error": "not_found"})

    return _A2AHandler


def create_server(
    *,
    host: str = "0.0.0.0",
    port: int = 9009,
    card_url: Optional[str] = None,
    runtime: Optional[BilbyPurpleRuntime] = None,
) -> ThreadingHTTPServer:
    """Instantiate a configured stdlib A2A ThreadingHTTPServer without starting `serve_forever()`."""
    rt = runtime or BilbyPurpleRuntime()
    effective_card_url = card_url or f"http://{host}:{port}"
    handler_cls = make_a2a_handler(rt, effective_card_url)
    return ThreadingHTTPServer((host, int(port)), handler_cls)


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Bilby (ActorII) AgentBeats A2A Purple-Agent Server"
    )
    parser.add_argument("--host", type=str, default=os.environ.get("AGENTBEATS_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("AGENTBEATS_PORT", "9009")))
    parser.add_argument(
        "--card-url",
        type=str,
        default=os.environ.get("AGENTBEATS_CARD_URL"),
        help="Public base URL advertised in /.well-known/agent-card.json",
    )
    parser.add_argument("--model", type=str, default=None, help="LLM model name (supports provider/model)")
    parser.add_argument("--endpoint", type=str, default=None, help="OpenAI-compatible LLM endpoint")
    parser.add_argument("--max-steps", type=int, default=int(os.environ.get("ACTORII_MAX_STEPS", "20")), help="Max ActorII harness steps")
    parser.add_argument("--gas-limit", type=int, default=100000, help="ActorVM opcode gas limit")
    parser.add_argument(
        "--backend",
        choices=("auto", "a2a-sdk", "stdlib"),
        default=os.environ.get("AGENTBEATS_BACKEND", "auto"),
        help="HTTP server backend (auto uses a2a-sdk+uvicorn when installed, else stdlib)",
    )
    return parser.parse_args(argv)


def _ensure_bundled_memory_pack_env() -> None:
    """Auto-bind the co-located sanitized memory pack when running as a server (e.g. under Amber, which overrides Docker ENV)."""
    if "ACTORII_MEMORY_PACK" in os.environ:
        return
    default_pack = Path(__file__).resolve().parent / "bilby_memory_pack.json"
    if default_pack.is_file():
        os.environ["ACTORII_MEMORY_PACK"] = str(default_pack)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    _ensure_bundled_memory_pack_env()
    runtime = BilbyPurpleRuntime(
        model=args.model,
        endpoint=args.endpoint,
        max_steps=args.max_steps,
        gas_limit=args.gas_limit,
    )
    card_url = args.card_url or f"http://{args.host}:{args.port}/"
    use_a2a_sdk = (args.backend == "a2a-sdk") or (args.backend == "auto" and HAS_A2A_SDK)

    if use_a2a_sdk:
        app = create_a2a_asgi_app(runtime=runtime, card_url=card_url)
        print(
            f"[agentbeats-purple] Bilby (ActorII {AGENT_VERSION}) starting a2a-sdk/uvicorn on "
            f"http://{args.host}:{args.port} (card_url={card_url}, model={runtime.model}, "
            f"endpoint={runtime.endpoint}, memory={runtime.memory_mode_summary})",
            flush=True,
        )
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    server = create_server(host=args.host, port=args.port, card_url=card_url, runtime=runtime)
    print(
        f"[agentbeats-purple] Bilby (ActorII {AGENT_VERSION}) listening (stdlib) on "
        f"http://{args.host}:{args.port} (card_url={card_url}, model={runtime.model}, "
        f"endpoint={runtime.endpoint}, memory={runtime.memory_mode_summary})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
