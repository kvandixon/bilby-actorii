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
import collections
import datetime as _dt
import json
import os
import sys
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


def _normalize_openai_base_url(base_url: str) -> str:
    u = str(base_url or "").strip().rstrip("/")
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
        ep = str(explicit_endpoint).strip()
        for pfx in ("openai/", "gemini/", "deepseek/", "openrouter/"):
            if m_low.startswith(pfx):
                return raw_model[len(pfx) :], ep
        return raw_model, ep

    env_ep = (os.environ.get("ACTORII_LLM_ENDPOINT") or os.environ.get("VALKYRIE_LLM_URL") or "").strip()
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


def resolve_endpoint_api_key(url: Optional[str] = None) -> str:
    """Match the provider-specific API key to the resolved endpoint (unless `ACTORII_LLM_API_KEY` is explicitly set)."""
    explicit = os.environ.get("ACTORII_LLM_API_KEY", "").strip()
    if explicit:
        return explicit
    u = str(url or "").lower()
    if "googleapis.com" in u:
        val = os.environ.get("GEMINI_API_KEY", "").strip()
        if val:
            return val
    elif "openrouter.ai" in u:
        val = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if val:
            return val
    elif "deepseek.com" in u:
        val = os.environ.get("DEEPSEEK_API_KEY", "").strip()
        if val:
            return val
    elif "api.openai.com" in u:
        val = os.environ.get("OPENAI_API_KEY", "").strip()
        if val:
            return val
    for env_var in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "GEMINI_API_KEY", "DEEPSEEK_API_KEY"):
        val = os.environ.get(env_var, "").strip()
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
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB
MAX_CONTEXT_SESSIONS = 64


def _utc_now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _strip_complete_prefix(text: str) -> str:
    """Defensively strip any stray leading `COMPLETE:` prefix from harness output."""
    s = str(text or "").strip()
    if s.upper().startswith("COMPLETE:"):
        return s[len("COMPLETE:") :].strip()
    return s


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
        "defaultInputModes": ["text"],
        "defaultOutputModes": ["text"],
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


class _ContextSession:
    """Isolated per-`context_id` ActorII VM + AgentHarness session."""

    def __init__(self, context_id: str) -> None:
        self.context_id = context_id
        self.lock = threading.Lock()
        self.vm: Any = None
        self.harness: Any = None
        self.sandbox: Any = None
        self.turn_count: int = 0


class BilbyPurpleRuntime:
    """Lazy, thread-safe, context-isolated ActorII execution runtime backing the A2A purple agent."""

    def __init__(
        self,
        *,
        model: Optional[str] = None,
        endpoint: Optional[str] = None,
        max_steps: int = 20,
        gas_limit: int = 100000,
        enable_memory_graph: bool = False,
        enable_engrams: bool = False,
        max_contexts: int = MAX_CONTEXT_SESSIONS,
        runner: Optional[Callable[[str, int], Dict[str, Any]]] = None,
    ) -> None:
        resolved_model, resolved_endpoint = resolve_runtime_llm_config(model=model, endpoint=endpoint)
        self.model = resolved_model
        self.endpoint = resolved_endpoint
        self.max_steps = int(max_steps)
        self.gas_limit = int(gas_limit)
        self.enable_memory_graph = bool(enable_memory_graph)
        self.enable_engrams = bool(enable_engrams)
        self.max_contexts = max(1, int(max_contexts))
        self._custom_runner = runner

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
            return any(s.vm is not None and s.harness is not None for s in self._sessions.values())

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
                self._sessions.popitem(last=False)
            return sess

    def _ensure_session_bootstrapped_locked(self, sess: _ContextSession) -> Tuple[Any, Any, Any]:
        if sess.vm is None or sess.harness is None:
            os.environ.setdefault("ACTORII_HOST_LOCKDOWN", "0")
            os.environ.setdefault("ACTORII_BENCH_STRICT", "1")
            os.environ.setdefault("ACTORII_DISABLE_DEMO_TWINS", "1")
            os.environ["ACTORII_LLM_MODEL"] = self.model
            if self.endpoint:
                os.environ["ACTORII_LLM_ENDPOINT"] = self.endpoint
            matched_key = resolve_endpoint_api_key(self.endpoint)
            if matched_key and not os.environ.get("ACTORII_LLM_API_KEY", "").strip():
                os.environ["ACTORII_LLM_API_KEY"] = matched_key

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

    def execute_turn(
        self,
        prompt: str,
        *,
        context_id: str,
        task_id: Optional[str] = None,
        max_steps: Optional[int] = None,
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
            }

    def run_task(
        self,
        prompt: str,
        *,
        task_id: Optional[str] = None,
        context_id: Optional[str] = None,
        max_steps: Optional[int] = None,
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
            res = self.execute_turn(prompt, context_id=cid, task_id=tid, max_steps=max_steps)
            state = "completed"
            reply_text = res["reply"]
            status_obj: Dict[str, Any] = {
                "state": state,
                "timestamp": _utc_now_iso(),
            }
            artifacts = [
                {
                    "artifactId": f"art-{uuid.uuid4().hex[:10]}",
                    "name": "response",
                    "parts": [{"kind": "text", "text": reply_text}],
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
            if not prompt:
                await updater.failed(
                    new_agent_text_message(
                        "Empty message prompt.",
                        context_id=context_id,
                        task_id=task.id,
                    )
                )
                return

            try:
                res = await asyncio.to_thread(
                    self.runtime.execute_turn,
                    prompt,
                    context_id=context_id,
                    task_id=task.id,
                )
                reply_text = res["reply"]
                await updater.add_artifact(
                    parts=[Part(root=TextPart(text=reply_text))],
                    name="response",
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
                    if not prompt:
                        self._jsonrpc_error(req_id, -32602, "Invalid params: empty message/prompt")
                        return
                    task = runtime.run_task(prompt, task_id=tid, context_id=cid)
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


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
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
            f"http://{args.host}:{args.port} (card_url={card_url}, model={runtime.model}, endpoint={runtime.endpoint})",
            flush=True,
        )
        uvicorn.run(app, host=args.host, port=args.port)
        return 0

    server = create_server(host=args.host, port=args.port, card_url=card_url, runtime=runtime)
    print(
        f"[agentbeats-purple] Bilby (ActorII {AGENT_VERSION}) listening (stdlib) on "
        f"http://{args.host}:{args.port} (card_url={card_url}, model={runtime.model}, endpoint={runtime.endpoint})",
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
