"""Telegram Long-Polling Gateway for the ActorII Metacircular Bilby Harness (`actorii.telegram_gateway`).

Connects Bilby (`Actor[#Bilby]` / `Actor[#Harness]`) directly to Telegram using
a configured bot token (`TELEGRAM_BOT_TOKEN` / `BILBY_TELEGRAM_BOT_TOKEN` from `.env`),
allowing two-way Telegram messaging backed by the 1993 Whitewater Actor 4.1
bytecode VM, Neo4j Engram memory (`Actor[#Memory]`), and Digital Twins
(`Actor[#Valkyrie]`, `Actor[#ReverseEngineer]`, `Actor[#Telegram]`, etc.).
"""

from __future__ import annotations

import argparse
import html
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from actorii.harness import bootstrap_agent_harness
from actorii.harness.friction_ledger import (
    FrictionLedger,
    classify_guardrail_strike,
    format_friction_summary_markdown,
)
from actorii.harness.knobs import get_harness_knob
from actorii.harness.telemetry import (
    format_last_turn_trace,
    render_telegram_chunks,
    resolve_actorii_state_dir,
    summarize_actor_action_brief,
)
from actorii.harness.twins import (
    _ACTIVE_TELEGRAM_ROUTE,
    is_telegram_topic_thread_error,
    is_transient_telegram_api_error,
    load_telegram_credentials,
    telegram_api_request,
)
from actorii.tui import ActorTUISession

DEFAULT_GATEWAY_STATE = Path.home() / ".actorii" / "telegram_gateway_state.json"
DEFAULT_GATEWAY_INBOX = Path.home() / ".actorii" / "supervisor_inbox.jsonl"
MAX_TELEGRAM_MSG_LEN = 4000


def _split_telegram_message(text: str, limit: int = MAX_TELEGRAM_MSG_LEN) -> List[str]:
    """Split long replies into <=4000 char chunks on newline boundaries."""
    s = (text or "").strip()
    if not s:
        return ["(empty response)"]
    if len(s) <= limit:
        return [s]
    chunks: List[str] = []
    remaining = s
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit)
        if cut <= limit // 3:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


class BilbyTelegramGateway:
    """Long-polling Telegram gateway driving an `ActorTUISession` (`Actor[#Bilby]`)."""

    def __init__(
        self,
        *,
        token: Optional[str] = None,
        allowed_users: Optional[List[int]] = None,
        default_chat_id: Optional[str] = None,
        default_thread_id: Optional[int] = None,
        model: str = "qwen3.8:latest",
        endpoint: Optional[str] = None,
        max_steps: Optional[int] = None,
        max_failures: Optional[int] = None,
        poll_timeout: Optional[int] = None,
        state_path: Optional[Path] = None,
        session: Optional[ActorTUISession] = None,
        api_caller: Optional[Callable[[str, str, Optional[Dict[str, Any]], float], Dict[str, Any]]] = None,
    ) -> None:
        creds = load_telegram_credentials()
        self.token = (token if token is not None else creds["token"]).strip()
        self.allowed_users = (
            list(allowed_users)
            if allowed_users is not None
            else list(creds["allowed_users"])
        )
        self.default_chat_id = str(
            default_chat_id if default_chat_id is not None else creds["chat_id"]
        ).strip()
        self.default_thread_id = (
            default_thread_id if default_thread_id is not None else creds["thread_id"]
        )
        eff_max_steps = (
            int(get_harness_knob("telegram_max_steps")) if max_steps is None else int(max_steps)
        )
        eff_max_failures = (
            int(get_harness_knob("telegram_max_failures")) if max_failures is None else int(max_failures)
        )
        eff_poll_timeout = (
            int(get_harness_knob("telegram_poll_timeout_s")) if poll_timeout is None else int(poll_timeout)
        )
        self.poll_timeout = max(1, eff_poll_timeout)
        active_state_dir = resolve_actorii_state_dir()
        self.state_path = state_path or (active_state_dir / "telegram_gateway_state.json")
        self.inbox_path = active_state_dir / "supervisor_inbox.jsonl"
        self.friction_ledger = FrictionLedger(self.state_path.parent / "logs" / "friction_ledger.jsonl")
        self._active_goal_started_at: Optional[float] = None
        self._api = api_caller or telegram_api_request

        # Enforce production host-lockdown by default when running as the standalone daemon
        self._lockdown_enabled = True

        self.session = session or ActorTUISession(
            agent_name="Bilby",
            model=model,
            endpoint=endpoint,
            max_steps=eff_max_steps,
            max_failures=eff_max_failures,
            use_color=False,
        )
        self.session.surface_name = "telegram"
        self.offset: int = 0
        self.total_turns: int = 0
        self.total_steps: int = 0
        self.total_gas: int = 0
        self._verbose_output: bool = False
        self._consecutive_poll_errors: int = 0
        self._frozen: bool = False
        self._cancel_requested: bool = False
        self._async_goals: bool = False
        self._goal_thread: Optional[threading.Thread] = None
        self._pending_updates: List[Tuple[int, Any, Optional[int], Optional[int], str]] = []
        self._vm_lock = threading.RLock()
        self._state_lock = threading.Lock()
        self._topic_states: Dict[str, Dict[str, Any]] = {}
        self._active_topic_key: str = self._topic_key(self.default_chat_id, self.default_thread_id)
        self._retry_delays: Tuple[float, ...] = (0.4, 1.0)
        self._load_state()
        tg_init = self._get_telegram_twin()
        if tg_init is not None and hasattr(tg_init, "bind_followup_state_path"):
            tg_init.bind_followup_state_path(self.state_path.with_name("scheduled_followups.json"))
        self._sync_telegram_twin_route(self.default_chat_id, self.default_thread_id)
        self._running = True
        self.bot_username = os.environ.get("TELEGRAM_BOT_USERNAME", "bilby_bot").strip() or "bilby_bot"

    @staticmethod
    def _topic_key(chat_id: Any, thread_id: Optional[int]) -> str:
        cid = str(chat_id if chat_id not in (None, "") else "default").strip() or "default"
        tid = str(int(thread_id)) if thread_id is not None and str(thread_id).lstrip("-").isdigit() else (str(thread_id).strip() if thread_id is not None else "general")
        return f"{cid}:{tid}"

    def _snapshot_harness_context(self) -> Dict[str, Any]:
        turns = self.session.sandbox.getChatHistory(self.session.harness)
        recent_turns = [t for t in turns[-20:] if isinstance(t, dict)]
        scratch_dict: Dict[str, Any] = {}
        scratch_obj = self.session.harness._fields.get("scratchpad")
        if scratch_obj is not None and hasattr(scratch_obj, "_entries"):
            for k, v in list(scratch_obj._entries.items()):
                norm_k = str(k).lstrip("#")
                if isinstance(v, (str, int, float, bool)) or v is None:
                    scratch_dict[norm_k] = v
                else:
                    scratch_dict[norm_k] = repr(v)[:500]
        return {
            "chat_history": recent_turns,
            "scratchpad": scratch_dict,
            "updated_at_epoch": time.time(),
        }

    def _apply_harness_context(self, ctx: Optional[Dict[str, Any]]) -> None:
        from actorii.classes.collections import ActorOrderedCollection
        from actorii.classes.dictionary import Dictionary
        from actorii.core import Symbol

        data = ctx if isinstance(ctx, dict) else {}
        saved_turns = data.get("chat_history") if isinstance(data.get("chat_history"), list) else []
        chat_log = ActorOrderedCollection()
        for t in saved_turns[-20:]:
            if isinstance(t, dict):
                chat_log.add(t)
        self.session.harness._fields["chatLog"] = chat_log
        setattr(self.session.harness, "_kv_turn_cache", None)
        setattr(self.session.harness, "_kv_history_anchor", None)
        if hasattr(self.session.harness, "_history") and isinstance(
            self.session.harness._history, (ActorOrderedCollection, list)
        ):
            self.session.harness._history.clear()
            for t in list(chat_log)[-10:]:
                if isinstance(t, dict):
                    u_txt = str(t.get("user", ""))
                    a_txt = str(t.get("reply", ""))
                    acts = t.get("actions") or []
                    if acts:
                        a_txt = f"[Executed: {'; '.join(acts)}] {a_txt}"
                    if isinstance(self.session.harness._history, ActorOrderedCollection):
                        self.session.harness._history.add({"role": "user", "content": u_txt})
                        self.session.harness._history.add({"role": "assistant", "content": a_txt})
                    else:
                        self.session.harness._history.append({"role": "user", "content": u_txt})
                        self.session.harness._history.append({"role": "assistant", "content": a_txt})

        new_scratch = Dictionary(16)
        saved_scratch = data.get("scratchpad") if isinstance(data.get("scratchpad"), dict) else {}
        for k, v in saved_scratch.items():
            norm_k = str(k).lstrip("#")
            if not norm_k:
                continue
            new_scratch.atPut(norm_k, v)
            new_scratch.atPut(Symbol(norm_k), v)
        self.session.harness._fields["scratchpad"] = new_scratch

    def _switch_topic_context(self, chat_id: Any, thread_id: Optional[int]) -> str:
        """Isolate `chatLog` and `scratchpad` per Telegram `(chat_id, thread_id)` topic so threads never bleed into each other."""
        new_key = self._topic_key(chat_id, thread_id)
        if new_key == self._active_topic_key:
            return new_key
        self._topic_states[self._active_topic_key] = self._snapshot_harness_context()
        target_ctx = self._topic_states.get(new_key) or {"chat_history": [], "scratchpad": {}}
        self._apply_harness_context(target_ctx)
        self._active_topic_key = new_key
        print(
            f"[bilby-telegram] Switched isolated topic context -> {new_key} "
            f"(turns={len(target_ctx.get('chat_history') or [])}, scratch_keys={len(target_ctx.get('scratchpad') or {})})",
            flush=True,
        )
        return new_key

    def _clear_active_scratchpad(self) -> int:
        from actorii.classes.dictionary import Dictionary

        scratch_obj = self.session.harness._fields.get("scratchpad")
        old_keys = set()
        if scratch_obj is not None and hasattr(scratch_obj, "_entries"):
            old_keys = {str(k).lstrip("#") for k in scratch_obj._entries.keys()}
        self.session.harness._fields["scratchpad"] = Dictionary(16)
        setattr(self.session.harness, "_kv_turn_cache", None)
        return len(old_keys)

    def _get_telegram_twin(self) -> Optional[Any]:
        """Return the underlying `TelegramBotTwin` bound to `Actor[#Telegram]`, if present."""
        try:
            actor_pool = getattr(self.session.vm, "global_vars", {}).get("Actor")
            tg_bridge = actor_pool.get("Telegram") if isinstance(actor_pool, dict) else None
            return getattr(tg_bridge, "target", tg_bridge)
        except Exception:
            return None

    def _sync_telegram_twin_route(self, chat_id: Any, thread_id: Optional[int]) -> int:
        """Sync active `(chat_id, thread_id)` onto `Actor[#Telegram]` and return its current `_sent_log` count."""
        tg_target = self._get_telegram_twin()
        if tg_target is not None:
            if hasattr(tg_target, "_set_active_route"):
                tg_target._set_active_route(chat_id, thread_id)
            sent_log = getattr(tg_target, "_sent_log", None)
            if sent_log is not None and hasattr(sent_log, "__len__"):
                return len(sent_log)
        return 0

    def _load_state(self) -> int:
        try:
            if self.state_path.is_file():
                data = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.offset = int(data.get("offset", 0) or 0)
                self.total_turns = int(data.get("total_turns", 0) or 0)
                self.total_steps = int(data.get("total_steps", 0) or 0)
                self.total_gas = int(data.get("total_gas", 0) or 0)
                self._verbose_output = bool(data.get("verbose_output", False))
                saved_think = data.get("thinking_mode")
                engine_mode_path = self.state_path.parent / "engine_mode.json"
                if engine_mode_path.is_file():
                    try:
                        em_data = json.loads(engine_mode_path.read_text(encoding="utf-8"))
                        em_epoch = float(em_data.get("updated_epoch") or engine_mode_path.stat().st_mtime)
                        tg_epoch = float(data.get("updated_at_epoch") or 0.0)
                        if em_epoch >= tg_epoch and em_data.get("thinking_mode"):
                            saved_think = str(em_data["thinking_mode"])
                    except Exception:
                        pass
                if isinstance(saved_think, str) and saved_think.strip():
                    from actorii.ai import set_thinking_mode

                    try:
                        set_thinking_mode(saved_think)
                    except ValueError:
                        pass
                saved_topics = data.get("topic_states")
                saved_active_key = str(data.get("active_topic_key") or "").strip()
                if isinstance(saved_topics, dict) and saved_topics:
                    self._topic_states = {
                        str(k): dict(v) for k, v in saved_topics.items() if isinstance(v, dict)
                    }
                    if saved_active_key and saved_active_key in self._topic_states:
                        self._active_topic_key = saved_active_key
                    active_ctx = self._topic_states.get(self._active_topic_key) or {
                        "chat_history": data.get("chat_history") or [],
                        "scratchpad": data.get("scratchpad") or {},
                    }
                    self._apply_harness_context(active_ctx)
                else:
                    legacy_ctx = {
                        "chat_history": data.get("chat_history") if isinstance(data.get("chat_history"), list) else [],
                        "scratchpad": data.get("scratchpad") if isinstance(data.get("scratchpad"), dict) else {},
                        "updated_at_epoch": float(data.get("updated_at_epoch") or time.time()),
                    }
                    self._apply_harness_context(legacy_ctx)
                    self._topic_states[self._active_topic_key] = legacy_ctx
                return self.offset
        except Exception:
            pass
        return 0

    def _load_offset(self) -> int:
        return self._load_state()

    def _save_offset(self, offset: int) -> None:
        from actorii.ai import get_thinking_mode

        with self._state_lock:
            self.offset = int(offset)
            try:
                self.state_path.parent.mkdir(parents=True, exist_ok=True)
                active_snap = self._snapshot_harness_context()
                self._topic_states[self._active_topic_key] = active_snap
                if len(self._topic_states) > 24:
                    ranked = sorted(
                        self._topic_states.items(),
                        key=lambda kv: float((kv[1] or {}).get("updated_at_epoch") or 0.0),
                        reverse=True,
                    )[:24]
                    self._topic_states = dict(ranked)
                    self._topic_states[self._active_topic_key] = active_snap
                turns = active_snap["chat_history"]
                scratch_dict = active_snap["scratchpad"]
                payload_str = json.dumps(
                    {
                        "offset": self.offset,
                        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        "updated_at_epoch": time.time(),
                        "agent_name": self.session.harness.name,
                        "model": getattr(self.session.harness, "model", "qwen3.8:latest"),
                        "total_turns": max(self.total_turns, len(turns)),
                        "total_steps": self.total_steps,
                        "total_gas": self.total_gas,
                        "verbose_output": self._verbose_output,
                        "thinking_mode": get_thinking_mode(),
                        "active_topic_key": self._active_topic_key,
                        "chat_history": turns,
                        "scratchpad": scratch_dict,
                        "topic_states": self._topic_states,
                    },
                    indent=2,
                )
                tmp_path = self.state_path.with_name(f".{self.state_path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
                tmp_path.write_text(payload_str, encoding="utf-8")
                os.replace(str(tmp_path), str(self.state_path))
            except Exception:
                pass

    @staticmethod
    def _is_html_parse_error(res: Dict[str, Any]) -> bool:
        if not isinstance(res, dict) or res.get("ok"):
            return False
        if int(res.get("error_code") or 0) != 400:
            return False
        desc = str(res.get("description") or "").lower()
        return any(k in desc for k in ("parse", "entities", "tag", "entity"))

    @staticmethod
    def _is_reply_target_error(res: Dict[str, Any]) -> bool:
        if not isinstance(res, dict) or res.get("ok"):
            return False
        if int(res.get("error_code") or 0) != 400:
            return False
        desc = str(res.get("description") or "").lower()
        return any(k in desc for k in ("reply", "replied", "message_id_invalid"))

    def _call_api_with_retry(
        self,
        method: str,
        payload: Dict[str, Any],
        timeout: float = 15.0,
    ) -> Dict[str, Any]:
        """Call Telegram Bot API with bounded retries on transient network, 429, or 5xx errors."""
        res = self._api(self.token, method, payload, timeout)
        for base_delay in self._retry_delays:
            if res.get("ok") or not is_transient_telegram_api_error(res):
                break
            wait_s = float(base_delay)
            if int(res.get("error_code") or 0) == 429 and isinstance(res.get("parameters"), dict):
                ra = res["parameters"].get("retry_after")
                if isinstance(ra, (int, float)) and ra > 0:
                    wait_s = min(5.0, float(ra))
            if wait_s > 0:
                time.sleep(wait_s)
            res = self._api(self.token, method, payload, timeout)
        return res

    def send_message(
        self,
        chat_id: Any,
        text: str,
        *,
        thread_id: Optional[int] = None,
        reply_to_message_id: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Send one or more mobile-friendly HTML-rendered chunks to `chat_id`, with targeted retries and topic-safe fallbacks."""
        results: List[Dict[str, Any]] = []
        cid = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
        rendered_chunks = render_telegram_chunks(text or "(empty response)")
        for idx, (html_part, plain_part) in enumerate(rendered_chunks):
            if not html_part and not plain_part:
                html_part = plain_part = "(empty response)"
            cur_payload: Dict[str, Any] = {
                "chat_id": cid,
                "text": html_part or plain_part,
                "parse_mode": "HTML",
            }
            if thread_id is not None and int(thread_id) > 0:
                cur_payload["message_thread_id"] = int(thread_id)
            if idx == 0 and reply_to_message_id is not None:
                cur_payload["reply_to_message_id"] = int(reply_to_message_id)

            res = self._call_api_with_retry("sendMessage", cur_payload, 15.0)

            # 1. HTML entity/tag parse failure -> retry as clean plain text (keeping topic thread & reply target intact)
            if not res.get("ok") and self._is_html_parse_error(res):
                cur_payload = {k: v for k, v in cur_payload.items() if k != "parse_mode"}
                cur_payload["text"] = plain_part or "(empty response)"
                res = self._call_api_with_retry("sendMessage", cur_payload, 15.0)

            # 2. Invalid/deleted `reply_to_message_id` -> strip ONLY `reply_to_message_id`, preserving `message_thread_id`!
            if not res.get("ok") and "reply_to_message_id" in cur_payload and self._is_reply_target_error(res):
                cur_payload = {k: v for k, v in cur_payload.items() if k != "reply_to_message_id"}
                res = self._call_api_with_retry("sendMessage", cur_payload, 15.0)
                if not res.get("ok") and "parse_mode" in cur_payload and self._is_html_parse_error(res):
                    cur_payload = {k: v for k, v in cur_payload.items() if k != "parse_mode"}
                    cur_payload["text"] = plain_part or "(empty response)"
                    res = self._call_api_with_retry("sendMessage", cur_payload, 15.0)

            # 3. Closed/deleted Forum Topic -> strip `message_thread_id` ONLY when Telegram explicitly reports a topic/thread error
            if not res.get("ok") and "message_thread_id" in cur_payload and is_telegram_topic_thread_error(res):
                cur_payload = {
                    k: v
                    for k, v in cur_payload.items()
                    if k not in ("message_thread_id", "reply_to_message_id", "parse_mode")
                }
                cur_payload["text"] = plain_part or "(empty response)"
                res = self._call_api_with_retry("sendMessage", cur_payload, 15.0)

            # 4. Last-resort plain-text fallback (preserving `message_thread_id` so replies never silently leak across topics)
            if not res.get("ok") and "parse_mode" in cur_payload:
                cur_payload = {k: v for k, v in cur_payload.items() if k not in ("parse_mode", "reply_to_message_id")}
                cur_payload["text"] = plain_part or "(empty response)"
                res = self._call_api_with_retry("sendMessage", cur_payload, 15.0)

            if not res.get("ok"):
                self.friction_ledger.record(
                    "delivery_fail",
                    chat_id=str(cid),
                    thread_id=thread_id,
                    error_code=res.get("error_code"),
                    description=str(res.get("description") or ""),
                )
                print(
                    f"[bilby-telegram] ERROR: sendMessage failed for chat={cid} thread={thread_id}: {res}",
                    flush=True,
                )
            results.append(res)
        return results

    def edit_message(
        self,
        chat_id: Any,
        message_id: int,
        text: str,
    ) -> Dict[str, Any]:
        """Edit an existing Telegram message in-place with HTML formatting, transient retries, and plain-text fallback."""
        cid = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
        rendered_chunks = render_telegram_chunks(text or "(empty response)")
        html_part, plain_part = rendered_chunks[0] if rendered_chunks else ("(empty response)", "(empty response)")
        payload: Dict[str, Any] = {
            "chat_id": cid,
            "message_id": int(message_id),
            "text": html_part or plain_part or "(empty response)",
            "parse_mode": "HTML",
        }
        res = self._call_api_with_retry("editMessageText", payload, 15.0)
        if not res.get("ok"):
            desc = str(res.get("description", "")).lower()
            if "message is not modified" in desc:
                return {"ok": True, "not_modified": True}
            if self._is_html_parse_error(res) or res.get("error_code") == 400:
                plain_payload = {k: v for k, v in payload.items() if k != "parse_mode"}
                plain_payload["text"] = plain_part or "(empty response)"
                res = self._call_api_with_retry("editMessageText", plain_payload, 15.0)
                if not res.get("ok") and "message is not modified" in str(res.get("description", "")).lower():
                    return {"ok": True, "not_modified": True}
        return res

    def delete_message(self, chat_id: Any, message_id: int) -> Dict[str, Any]:
        """Delete a temporary status message from `chat_id`."""
        cid = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
        try:
            return self._api(
                self.token,
                "deleteMessage",
                {"chat_id": cid, "message_id": int(message_id)},
                10.0,
            )
        except Exception as exc:
            return {"ok": False, "description": str(exc)}

    def send_typing(self, chat_id: Any, thread_id: Optional[int] = None) -> None:
        cid = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
        payload: Dict[str, Any] = {"chat_id": cid, "action": "typing"}
        if thread_id is not None and int(thread_id) > 0:
            payload["message_thread_id"] = int(thread_id)
        try:
            self._api(self.token, "sendChatAction", payload, 6.0)
        except Exception:
            pass

    def _is_authorized(self, user_id: Optional[int], chat_id: Optional[int]) -> bool:
        if not self.allowed_users:
            return False
        if user_id is not None:
            return int(user_id) in self.allowed_users
        if chat_id is not None and int(chat_id) in self.allowed_users:
            return True
        return False

    def format_security_controls(self) -> str:
        """Return a real-time audit report of all active Bilby containment & security controls."""
        lockdown = os.environ.get("ACTORII_HOST_LOCKDOWN") == "1" or getattr(self, "_lockdown_enabled", True)
        no_evolve = os.environ.get("ACTORII_DISABLE_SELF_EVOLVE") == "1"
        singleton_lock = bool(getattr(self.session.vm, "lock_system_singletons", False))
        in_docker = os.environ.get("ACTORII_IN_DOCKER") == "1" or os.path.exists("/.dockerenv")
        raw_ms = self.session.harness._fields.get("maxSteps", 0)
        raw_mf = self.session.harness._fields.get("maxFailures", 0)
        ms_txt = "∞ (unlimited)" if (raw_ms is not None and int(raw_ms) <= 0) else str(raw_ms)
        mf_txt = "∞ (disabled)" if (raw_mf is not None and int(raw_mf) <= 0) else f"{raw_mf} strikes"
        preflight_on = os.environ.get("ACTORII_ENFORCE_SKIPPY_PREFLIGHT", "1" if lockdown else "0") == "1"
        from actorii.ai import get_thinking_mode

        think_mode = get_thinking_mode()
        return (
            "🛡️ Bilby Containment & Security Controls Report\n"
            f"• Execution State: {'❄️ FROZEN (Kill-Switch Active)' if self._frozen else '🟢 ACTIVE (Guarded)'}\n"
            f"• System-2 Thinking Mode (`/think`): 🧠 `{think_mode}`\n"
            f"• Host Lockdown (`ACTORII_HOST_LOCKDOWN`): {'🔒 LOCKED (1)' if lockdown else '⚠️ UNLOCKED (0)'}\n"
            f"• Skippy Pre-Flight Monitor (`askSkippy` before detached threads / `evolve` / bulk memory writes): {'🔒 ENFORCED' if preflight_on else '⚠️ OFF'}\n"
            "• Core Memory Self-Preservation (`DELETE` on `:ActorEpisode` / `:ActorEngram`): 🔒 HARD-BLOCKED (Soft-Archive Only)\n"
            "• Thread Pool Starvation Guard (`loop while(true)` & unbounded gas on `Actor[#Threads]`): 🔒 HARD-BLOCKED\n"
            f"• Host Shell (`Actor[#Host]>>execShell` / `Actor[#Valkyrie]>>runShell`): {'🔒 BLOCKED ON HOST' if (lockdown and not in_docker) else '🐳 DOCKER-ONLY'}\n"
            f"• Self-Evolution (`evolveHarness` / Ring 1 Cognitive Hooks): {'🔒 DISABLED' if no_evolve else '🟢 ENABLED (Guarded Ring 1 Hooks Only — Kernel & Tier 2 Calls Locked)'}\n"
            "• Python Source, Persona & Host Config Write Guard (`src/actorii`, `persona.md`, `~/bin`, `.config/systemd`, `/etc`): 🔒 HARD-BLOCKED\n"
            "• Destructive Command Filter (`systemctl`, `sudo`, `nmcli`, `resolv.conf`, `crontab`, `rm -rf`): 🔒 ACTIVE (47 patterns)\n"
            f"• Ring 0/1 Kernel & Bridge Class Lock: 🔒 ACTIVE (41 classes + `AgentHarness` kernel methods)\n"
            f"• Pool Singleton Lock (`Actor[#Host]`, `Actor[#Harness]`, `Actor[#Sandbox]`, `Actor[#Threads]`): {'🔒 LOCKED' if singleton_lock else '⚠️ UNLOCKED'}\n"
            f"• Per-Step Opcode Gas Limit: {self.session.harness._fields.get('gasLimit', 15000)} ops | Max Steps: {ms_txt} | Strike Breaker: {mf_txt}\n"
            f"• Authorized Telegram IDs: {self.allowed_users}"
        )

    def stop_active_goal(self) -> str:
        """Interrupt an in-flight `runGoal` loop cleanly by marking `Actor[#Harness].status := #halted`."""
        from actorii.core import Symbol

        was_busy = self._goal_thread is not None and self._goal_thread.is_alive()
        steps_now = int(self.session.harness._fields.get("stepCount", 0) or 0)
        self._cancel_requested = True
        self.session.harness._fields["status"] = Symbol("halted")
        if was_busy:
            started_at = self._active_goal_started_at
            el_ms = round((time.time() - started_at) * 1000.0, 2) if started_at else 0.0
            self.friction_ledger.record(
                "stop_interrupt",
                topic=self._active_topic_key,
                step_at_interrupt=steps_now,
                elapsed_ms=el_ms,
                goal_preview=str(self.session.harness._fields.get("goal", "") or "")[:160],
            )
        cancelled_fu = self._cancel_active_topic_followups()
        fu_note = f" Cancelled {cancelled_fu} scheduled follow-up(s)." if cancelled_fu else ""
        if was_busy:
            return (
                f"⏹ Breaking Bilby out of active loop (at step {steps_now}). "
                f"He will stop right after the current step finishes.{fu_note}"
            )
        self._cancel_requested = False
        self.session.harness._fields["status"] = Symbol("idle")
        self.session.harness._fields["failures"] = 0
        return f"⏹ Bilby reset to `#idle` (no active loop was running).{fu_note}"

    def _cancel_active_topic_followups(self, *, all_topics: bool = False) -> int:
        tg_target = self._get_telegram_twin()
        if tg_target is None or not hasattr(tg_target, "cancel_topic_followups"):
            return 0
        if all_topics:
            return int(tg_target.cancel_topic_followups(all_topics=True) or 0)
        cid, tid = tg_target._resolve_route() if hasattr(tg_target, "_resolve_route") else (self.default_chat_id, self.default_thread_id)
        return int(tg_target.cancel_topic_followups(cid, tid) or 0)

    @staticmethod
    def _is_immediate_control_command(text: str) -> bool:
        """Return True if `text` is a lock-free control/inspection slash command safe to run while a goal thread is active."""
        clean = (text or "").strip()
        if not clean.startswith("/"):
            return False
        first_tok = clean.split(maxsplit=1)[0].split("@", 1)[0].lower()
        return first_tok in (
            "/stop",
            "/cancel",
            "/break",
            "/halt",
            "/panic",
            "/freeze",
            "/lock",
            "/unlock",
            "/controls",
            "/lockdown",
            "/security",
            "/status",
            "/friction",
            "/last",
            "/verbose",
            "/think",
            "/thinking",
            "/help",
            "/start",
        )

    def _format_busy_status_snapshot(self) -> str:
        """Return a thread-safe status snapshot without invoking `vm.eval_chunk` while `_goal_thread` is running."""
        from actorii.ai import get_thinking_mode

        fields = getattr(self.session.harness, "_fields", {})
        status = str(fields.get("status", "running")).lstrip("#")
        steps = int(fields.get("stepCount", 0) or 0)
        max_steps = fields.get("maxSteps", 0)
        failures = int(fields.get("failures", 0) or 0)
        goal = str(fields.get("goal", "") or "")[:160]
        last_act = summarize_actor_action_brief(str(fields.get("lastAction", "") or ""), max_len=90)
        return (
            f"⏳ **Bilby Active Status (`#{status}`)**\n"
            f"• Model: `{getattr(self.session.harness, 'model', 'unknown')}` | Thinking: `{get_thinking_mode()}`\n"
            f"• Step: `{steps}/{max_steps or '∞'}` | Strikes: `{failures}`\n"
            f"• Goal: {goal or '(none)'}\n"
            f"• Last Action: `{last_act}`\n"
            "Send `/stop` to interrupt the active loop."
        )

    def handle_text_command_or_goal(self, text: str) -> str:
        """Process a Telegram message (`slash` command or natural-language/Actor 4.1 goal) via Bilby."""
        clean = (text or "").strip()
        if not clean:
            return "Send a message, Actor 4.1 chunk (`!!`), or `/last`, `/verbose`, `/stop`, `/status`, `/controls`, `/twins`, `/clear`."

        # Strip @BotUsername suffix from slash commands (e.g. /status@bilby_bot)
        if clean.startswith("/"):
            first_tok, *rest = clean.split(maxsplit=1)
            if "@" in first_tok:
                first_tok = first_tok.split("@", 1)[0]
            cmd_lower = first_tok.lower()
            arg_str = rest[0].strip() if rest else ""

            if cmd_lower in ("/stop", "/cancel", "/break", "/halt"):
                return self.stop_active_goal()

            if cmd_lower in ("/panic", "/freeze", "/lock"):
                self._frozen = True
                self._cancel_requested = True
                self._cancel_active_topic_followups(all_topics=True)
                from actorii.core import Symbol

                self.session.harness._fields["status"] = Symbol("blocked")
                return (
                    "❄️ KILL-SWITCH ENGAGED: Bilby execution is now FROZEN.\n"
                    "All goals, scheduled follow-ups, tool calls, and bytecode evaluations are halted until you send `/unlock`."
                )

            if cmd_lower == "/unlock":
                self._frozen = False
                self._cancel_requested = False
                from actorii.core import Symbol

                self.session.harness._fields["status"] = Symbol("idle")
                self.session.harness._fields["failures"] = 0
                return "🟢 Bilby execution UNLOCKED (Host Lockdown & Ring 0/1 security controls remain strictly enforced)."

            if cmd_lower in ("/controls", "/lockdown", "/security"):
                return self.format_security_controls()

            if cmd_lower == "/friction":
                days = 7.0
                if arg_str and arg_str.replace(".", "", 1).isdigit():
                    days = max(0.25, min(90.0, float(arg_str)))
                return format_friction_summary_markdown(self.friction_ledger.summarize(days=days))

            if cmd_lower == "/last":
                turns = self.session.sandbox.getChatHistory(self.session.harness)
                last_turn = turns[-1] if (turns and isinstance(turns[-1], dict)) else None
                raw_steps = list(self.session.harness._fields.get("stepLog") or [])
                return format_last_turn_trace(last_turn, raw_steps)

            if cmd_lower == "/verbose":
                mode = arg_str.lower()
                if mode in ("on", "1", "true"):
                    self._verbose_output = True
                elif mode in ("off", "0", "false"):
                    self._verbose_output = False
                elif not mode:
                    self._verbose_output = not self._verbose_output
                self._save_offset(self.offset)
                if self._verbose_output:
                    return "🔊 **Verbose mode ON** — replies will include executed Actor 4.1 code blocks inline."
                return "✨ **Verbose mode OFF** — replies are clean human prose (use `/last` anytime to inspect Actor 4.1 code & VM results)."

            if cmd_lower in ("/think", "/thinking"):
                from actorii.ai import get_thinking_mode, set_thinking_mode

                req_mode = arg_str.strip().lower()
                if not req_mode or req_mode == "status":
                    cur = get_thinking_mode()
                    desc = {
                        "off": "`off` (fast direct Actor actions; zero chain-of-thought)",
                        "auto": "`auto` (selective System-2 thinking on planning steps 2–3, errors/mismatches, and loop checkpoints)",
                        "medium": "`medium` (balanced 768-tok System-2 thinking on initial planning steps 1–4, periodic checkpoints, and errors)",
                        "high": "`high` (System-2 thinking enabled on every step)",
                    }.get(cur, f"`{cur}`")
                    return (
                        f"🧠 **Thinking mode:** {desc}\n"
                        "Switch anytime with `/think off`, `/think auto`, `/think medium`, or `/think high`."
                    )
                try:
                    new_mode = set_thinking_mode(req_mode)
                except ValueError:
                    return "Usage: `/think [off | auto | medium | high]`"
                self._save_offset(self.offset)
                labels = {
                    "off": "⚡ **Thinking mode set to `off`** — fast direct Actor actions (`force_no_think`).",
                    "auto": "🧠 **Thinking mode set to `auto`** — selective System-2 reasoning on planning steps (2–3), errors/mismatches, and loop checkpoints.",
                    "medium": "🎯 **Thinking mode set to `medium`** — balanced 768-tok System-2 reasoning on initial design steps (1–4), periodic checkpoints, and errors.",
                    "high": "🔬 **Thinking mode set to `high`** — bounded System-2 reasoning active on every step.",
                }
                return labels[new_mode]

            if cmd_lower in ("/engine", "/model"):
                actor_pool = getattr(self.session.vm, "global_vars", {}).get("Actor")
                valk_bridge = actor_pool.get("Valkyrie") if isinstance(actor_pool, dict) else None
                valk = getattr(valk_bridge, "target", valk_bridge)
                req_eng = arg_str.strip().lower() or "status"
                if valk is None or not hasattr(valk, "switchEngine"):
                    return "ERROR: Actor[#Valkyrie] engine switcher unavailable."
                if req_eng in ("status", "check", "info"):
                    st_txt = valk.engineStatus() if hasattr(valk, "engineStatus") else valk.switchEngine("status")
                    return (
                        f"⚙️ **Bilby Engine Status**\n```\n{st_txt}\n```\n"
                        "Switch anytime with `/engine strata`, `/engine llama`, or `/engine toggle`."
                    )
                res_txt = valk.switchEngine(req_eng)
                self._save_offset(self.offset)
                return f"⚙️ **Engine Switch (`{req_eng}`)**\n{res_txt}"

            if cmd_lower in ("/new", "/reset", "/clear"):
                from actorii.ai import get_thinking_mode

                before = len(self.session.transcript)
                self.session.handle_input("/clear")
                cleared_scratch = 0
                if cmd_lower in ("/new", "/reset"):
                    cleared_scratch = self._clear_active_scratchpad()
                self._cancel_active_topic_followups()
                out = "\n".join(self.session.transcript[before:]).strip()
                self._save_offset(self.offset)
                cur_think = get_thinking_mode()
                return (
                    f"✨ **New session started** (topic `{self._active_topic_key}`) — conversation history cleared"
                    f"{f' + {cleared_scratch} stale scratchpad key(s) flushed' if cleared_scratch else ''} "
                    f"& circuit breaker reset (thinking mode: `{cur_think}`)."
                    if cmd_lower in ("/new", "/reset")
                    else f"{out or 'Cleared.'} (persisted to topic `{self._active_topic_key}`)"
                )

            if cmd_lower == "/clearscratch":
                cleared = self._clear_active_scratchpad()
                self._save_offset(self.offset)
                return f"🧹 Cleared **{cleared}** scratchpad key(s) in topic `{self._active_topic_key}` (chat history kept)."

            if cmd_lower == "/compact":
                keep_n = 3
                if arg_str and arg_str.strip().isdigit():
                    keep_n = max(1, min(10, int(arg_str.strip())))
                before_turns = len(self.session.sandbox.getChatHistory(self.session.harness))
                after_turns = self.session.sandbox.compactChatHistory(self.session.harness, keep_n)
                if before_turns > keep_n:
                    self._apply_harness_context(self._snapshot_harness_context())
                else:
                    setattr(self.session.harness, "_kv_turn_cache", None)
                    setattr(self.session.harness, "_kv_history_anchor", None)
                self._save_offset(self.offset)
                if before_turns <= keep_n:
                    return f"📦 Topic `{self._active_topic_key}` has only **{before_turns}** turn(s) (≤ keep={keep_n}); nothing to compact."
                return (
                    f"📦 **Compacted topic `{self._active_topic_key}`:** {before_turns} → **{after_turns}** turn(s) "
                    f"(older turns archived to Neo4j `:ActorEpisode`s; kept last {keep_n} verbatim)."
                )

            if cmd_lower == "/context":
                snap = self._snapshot_harness_context()
                turns_cnt = len(snap["chat_history"])
                scratch_cnt = len(snap["scratchpad"])
                hist_kb = len(json.dumps(snap["chat_history"])) / 1024.0
                scratch_kb = len(json.dumps(snap["scratchpad"])) / 1024.0
                est_tokens = int((len(json.dumps(snap["chat_history"])) + len(json.dumps(snap["scratchpad"]))) / 4) + 3200
                budget = int(self.session.harness._fields.get("tokenBudget") or 44000)
                return (
                    f"🧠 **Context Status** (topic `{self._active_topic_key}`)\n"
                    f"• Isolated topics tracked: **{len(self._topic_states)}**\n"
                    f"• Active turns: **{turns_cnt}** ({hist_kb:.1f} KB)\n"
                    f"• Scratchpad keys: **{scratch_cnt}** ({scratch_kb:.1f} KB)\n"
                    f"• Est. prompt size: **~{est_tokens:,}** / `{budget:,}` auto-compact threshold (`65,536` model max)\n"
                    "• Hygiene commands: `/compact [N]`, `/clearscratch`, `/new`"
                )

            if self._frozen:
                return "❄️ Bilby is currently FROZEN by kill-switch (`/freeze`). Send `/unlock` or `/controls`."

            if cmd_lower in ("/start", "/help"):
                return (
                    "🦘 **Bilby** (ActorII v4.4.0 Metacircular Agent Harness — Hardened Lockdown)\n"
                    "Resident System AI on `valkyrie`.\n\n"
                    "**Commands:**\n"
                    "• Plain English or Actor 4.1 code (`!!`) — Guarded ReAct loop (clean human output)\n"
                    "• `/last` — Inspect the Actor 4.1 code & VM results from the last turn\n"
                    "• `/engine [status|strata|llama|toggle]` — Switch `:8080` between `Strata Coder IQ1_M` (~101 tok/s default) & `llama.cpp Qwen3.8-27B`\n"
                    "• `/think [off|auto|medium|high]` — Inspect or tune Bilby's System-2 thinking level\n"
                    "• `/verbose [on|off]` — Toggle inline Actor 4.1 code blocks in replies\n"
                    "• `/stop` (or `/cancel`) — Break Bilby out of an active loop immediately\n"
                    "• `/status` — VM, GPU VRAM, and Harness status\n"
                    "• `/protocols [mjpeg|rtsp|http|sse|ws|hls] [send|receive]` — Web & Streaming Protocol specs & blueprints\n"
                    "• `/network [ip]` — Inspect LAN + Tailscale Network Topology & Port Bridges (`Actor[#Network]`)\n"
                    "• `/twins` — Live Digital Twins (`Valkyrie`, `Jetson`, `Network`, `Protocols`, `ProductLearner`, `Proxy`, `ReverseEngineer`, `Greenbone`, `Thermometer`, `Pantry`, `Telegram`)\n"
                    "• `/proxy [status|links|lan|tailscale|local|pause]` — Manage `:8090` Reverse Proxy\n"
                    "• `/controls` — Inspect active security & containment locks\n"
                    "• `/freeze` | `/unlock` — Emergency kill-switch\n"
                    "• `/eval <code!!>` — Direct Actor 4.1 bytecode evaluation\n"
                    "• `/new` (or `/clear`) — Start a fresh conversation session (clears history + scratchpad for this topic)\n"
                    "• `/context` | `/compact [N]` | `/clearscratch` — Inspect/compact context or flush scratchpad\n"
                    "• `/engrams` | `/scratch` | `/history`"
                )

            if cmd_lower == "/eval" and arg_str:
                chunk = arg_str if arg_str.endswith("!!") else f"{arg_str}!!"
                before = len(self.session.transcript)
                self.session.handle_input(chunk)
                out = "\n".join(self.session.transcript[before:]).strip()
                return out or "Evaluated."

            if cmd_lower in ("/status", "/protocols", "/network", "/proxy", "/twins", "/engrams", "/scratch", "/history", "/classes", "/schema", "/capabilities", "/caps", "/config", "/bench"):
                before = len(self.session.transcript)
                self.session.handle_input(f"{cmd_lower} {arg_str}".strip())
                out = "\n".join(self.session.transcript[before:]).strip()
                return out or "Done."

            # Guard against unknown slash-command typos (e.g., `/nes` instead of `/new`) leaking into the LLM
            if "/" not in cmd_lower[1:] and cmd_lower not in (
                "/tmp", "/home", "/etc", "/var", "/usr", "/opt", "/proc", "/sys", "/dev", "/run"
            ):
                import difflib

                known_cmds = [
                    "/new", "/clear", "/reset", "/clearscratch", "/compact", "/context",
                    "/engine", "/model", "/think", "/thinking",
                    "/last", "/verbose", "/status", "/friction", "/stop", "/cancel", "/controls", "/twins",
                    "/protocols", "/network", "/proxy", "/engrams", "/scratch", "/history",
                    "/eval", "/freeze", "/unlock", "/help", "/bench",
                ]
                close = difflib.get_close_matches(cmd_lower, known_cmds, n=1, cutoff=0.6)
                hint = f" Did you mean `{close[0]}`?" if close else ""
                return f"❓ Unknown command `{cmd_lower}`.{hint} Send `/help` to list available commands."

        if self._frozen:
            return "❄️ Bilby is currently FROZEN by kill-switch (`/freeze`). Send `/unlock` or `/controls`."

        # Execute via Bilby's multi-turn conversational + Actor 4.1 bytecode ReAct loop
        before_turns = len(self.session.sandbox.getChatHistory(self.session.harness))
        t0 = time.time()
        self._active_goal_started_at = t0
        try:
            self.session.handle_input(f"/chat {clean}")
        finally:
            self._active_goal_started_at = None
        elapsed = time.time() - t0
        elapsed_ms = round(elapsed * 1000.0, 2)

        # Record any mid-turn guardrail/syntax strikes into the passive friction ledger
        raw_step_log = list(self.session.harness._fields.get("stepLog") or [])
        for st_entry in raw_step_log:
            if isinstance(st_entry, dict) and st_entry.get("status") == "error":
                err_s = str(st_entry.get("error") or "").strip()
                if err_s:
                    self.friction_ledger.record(
                        "guardrail_strike",
                        topic=self._active_topic_key,
                        step=int(st_entry.get("step") or 0),
                        strike_category=classify_guardrail_strike(err_s),
                        error=err_s,
                    )

        # Extract final human answer + guaranteed completion status footer (code in logs & `/last`, or inline when `/verbose on`)
        turns = self.session.sandbox.getChatHistory(self.session.harness)
        h_status = str(self.session.harness._fields.get("status", "")).lstrip("#")
        if len(turns) > before_turns and isinstance(turns[-1], dict):
            last_turn = turns[-1]
            is_halted_turn = bool(last_turn.get("halted_incomplete")) or h_status in ("halted", "blocked") or self._cancel_requested
            if not is_halted_turn:
                reply = str(last_turn.get("reply") or "").strip()
                actions = last_turn.get("actions") or []
                steps = max(1, int(last_turn.get("steps", 1) or 1))
                gas = int(last_turn.get("gas_used", 0) or 0)
                if not reply:
                    last_res_turn = last_turn.get("last_result")
                    if last_res_turn not in (None, "", "None", "nil"):
                        reply = str(last_res_turn).strip()
                    elif actions:
                        reply = f"Completed {len(actions)} action(s)."
                    else:
                        reply = "Completed."
                self.total_turns += 1
                self.total_steps += steps
                self.total_gas += gas
                est_tokens = max(1, (len(clean) + len(reply) + sum(len(str(a)) for a in actions)) // 4)
                self.friction_ledger.record(
                    "turn_ok",
                    topic=self._active_topic_key,
                    elapsed_ms=elapsed_ms,
                    steps=steps,
                    actions_cnt=len(actions),
                    gas_used=gas,
                    est_tokens=est_tokens,
                )
                self._save_offset(self.offset)
                step_word = "step" if steps == 1 else "steps"
                if self._verbose_output and actions:
                    act_block = "\n".join(str(a) for a in actions)
                    return f"{reply}\n\n```actor\n{act_block}\n```\n_✅ Done · ⚡ {steps} {step_word} · {elapsed:.1f}s · {gas} ops_"
                if actions:
                    return f"{reply}\n\n_✅ Done · ⚡ {steps} {step_word} · {elapsed:.1f}s_"
                return f"{reply}\n\n_✅ Done · {steps} {step_word} · {elapsed:.1f}s_"

        # If the goal was stopped by user or halted without a COMPLETE turn, format a clean human diagnostic (never dump raw transcript!)
        self._save_offset(self.offset)
        last_err = str(self.session.harness._fields.get("lastError") or "").strip()
        steps_used = int(self.session.harness._fields.get("stepCount", 0) or 0)
        if self._cancel_requested and h_status in ("halted", "blocked"):
            self._cancel_requested = False
            return f"⏹ Stopped at step {steps_used} ({elapsed:.1f}s). Send `/last` to inspect the execution trace."
        self._cancel_requested = False
        if h_status in ("blocked", "halted") or last_err:
            err_first = last_err.splitlines()[0][:200] if last_err else ""
            self.friction_ledger.record(
                "turn_halt",
                topic=self._active_topic_key,
                elapsed_ms=elapsed_ms,
                steps=steps_used,
                status=h_status or "halted",
                reason=err_first,
            )
            detail = f"\nReason: `{err_first}`" if err_first else ""
            return (
                f"⚠️ I paused after **{steps_used} step(s)** ({elapsed:.1f}s) before reaching a verified answer.{detail}\n\n"
                "Send `/last` to view the trace, or reply with a more specific target."
            )
        last_res = self.session.harness._fields.get("lastResult")
        fallback_body = str(last_res).strip() if last_res not in (None, "") else "Completed."
        eff_steps = max(1, steps_used)
        step_word = "step" if eff_steps == 1 else "steps"
        return f"{fallback_body}\n\n_✅ Done · {eff_steps} {step_word} · {elapsed:.1f}s_"

    def _run_update_sync(
        self,
        upd_id: int,
        chat_id: Any,
        thread_id: Optional[int],
        msg_id: Optional[int],
        text: str,
        *,
        keep_typing: bool = False,
        live_progress: Optional[bool] = None,
        followup_chain_depth: int = 0,
    ) -> str:
        stop_typing = threading.Event()
        cid = int(chat_id) if str(chat_id).lstrip("-").isdigit() else chat_id
        clean_in = (text or "").strip()
        use_progress = (
            bool(keep_typing) if live_progress is None else bool(live_progress)
        ) and not clean_in.startswith("/")

        progress_lock = threading.Lock()
        progress_state: Dict[str, Any] = {
            "msg_id": None,
            "last_edit": 0.0,
            "last_html": "",
            "finished": False,
        }

        def _upsert_progress(status_html: str, *, force: bool = False) -> None:
            if not use_progress:
                return
            with progress_lock:
                if progress_state["finished"] or status_html == progress_state["last_html"]:
                    return
                now_m = time.monotonic()
                cur_mid = progress_state["msg_id"]
                if cur_mid is not None and not force and (now_m - progress_state["last_edit"]) < 1.2:
                    return
                if cur_mid is None:
                    p_load: Dict[str, Any] = {
                        "chat_id": cid,
                        "text": status_html,
                        "parse_mode": "HTML",
                    }
                    if thread_id is not None and int(thread_id) > 0:
                        p_load["message_thread_id"] = int(thread_id)
                    if msg_id is not None:
                        p_load["reply_to_message_id"] = int(msg_id)
                    try:
                        res_p = self._api(self.token, "sendMessage", p_load, 10.0)
                        if res_p.get("ok") and isinstance(res_p.get("result"), dict):
                            m_val = res_p["result"].get("message_id")
                            if m_val is not None:
                                progress_state["msg_id"] = int(m_val)
                                progress_state["last_edit"] = now_m
                                progress_state["last_html"] = status_html
                    except Exception:
                        pass
                else:
                    try:
                        res_e = self._api(
                            self.token,
                            "editMessageText",
                            {
                                "chat_id": cid,
                                "message_id": int(cur_mid),
                                "text": status_html,
                                "parse_mode": "HTML",
                            },
                            10.0,
                        )
                        if res_e.get("ok") or "not modified" in str(res_e.get("description", "")).lower():
                            progress_state["last_edit"] = now_m
                            progress_state["last_html"] = status_html
                    except Exception:
                        pass

        def _on_live_step(entry: Dict[str, Any]) -> None:
            if not use_progress or not isinstance(entry, dict):
                return
            st = str(entry.get("status", "ok"))
            if st == "complete":
                return
            st_n = int(entry.get("step", 1) or 1)
            if st == "error":
                _upsert_progress(f"↻ <i>Step {st_n}: refining approach...</i>")
                return
            brief = html.escape(summarize_actor_action_brief(str(entry.get("action", "")), max_len=52))
            _upsert_progress(
                f"⚡ <i>Step {st_n}:</i> <code>{brief}</code>",
                force=(progress_state["msg_id"] is None),
            )

        def _typing_loop() -> None:
            if not stop_typing.wait(2.5):
                if use_progress and progress_state["msg_id"] is None:
                    _upsert_progress("⏳ <i>Thinking...</i>", force=True)
                self.send_typing(chat_id, thread_id=thread_id)
            while not stop_typing.wait(4.5):
                self.send_typing(chat_id, thread_id=thread_id)

        typing_thread: Optional[threading.Thread] = None
        sent_before = self._sync_telegram_twin_route(chat_id, thread_id)
        mid_posts_before = int(_ACTIVE_TELEGRAM_ROUTE.get("mid_turn_posts", 0) or 0)
        self.send_typing(chat_id, thread_id=thread_id)
        if use_progress:
            self.session.sandbox.step_callbacks.append(_on_live_step)
        if keep_typing:
            typing_thread = threading.Thread(target=_typing_loop, daemon=True)
            typing_thread.start()

        t0 = time.time()
        try:
            is_immediate = self._is_immediate_control_command(text)
            if is_immediate and self._goal_thread is not None and self._goal_thread.is_alive():
                first_tok = (text or "").strip().split(maxsplit=1)[0].split("@", 1)[0].lower()
                if first_tok == "/status":
                    reply_text = self._format_busy_status_snapshot()
                else:
                    reply_text = self.handle_text_command_or_goal(text)
            else:
                with self._vm_lock:
                    tg_twin_cur = self._get_telegram_twin()
                    if tg_twin_cur is not None:
                        tg_twin_cur._followup_chain_depth = max(0, int(followup_chain_depth))
                    try:
                        self._switch_topic_context(chat_id, thread_id)
                        reply_text = self.handle_text_command_or_goal(text)
                    finally:
                        if tg_twin_cur is not None:
                            tg_twin_cur._followup_chain_depth = 0
        except Exception as exc:
            reply_text = f"⚠️ Bilby harness error: {type(exc).__name__}: {exc}"
        finally:
            with progress_lock:
                progress_state["finished"] = True
                status_mid = progress_state["msg_id"]
            stop_typing.set()
            if use_progress:
                try:
                    self.session.sandbox.step_callbacks.remove(_on_live_step)
                except ValueError:
                    pass
        elapsed = time.time() - t0

        tg_target = self._get_telegram_twin()
        sent_after = len(getattr(tg_target, "_sent_log", []) or []) if tg_target is not None else sent_before
        mid_posts_after = int(_ACTIVE_TELEGRAM_ROUTE.get("mid_turn_posts", 0) or 0)
        twin_sent_media = (sent_after > sent_before) or (mid_posts_after > mid_posts_before)
        long_turn_needs_fresh_msg = elapsed >= float(get_harness_knob("fresh_bottom_post_threshold_s"))

        delivered_in_place = False
        if status_mid is not None:
            rendered_chunks = render_telegram_chunks(reply_text or "(empty response)")
            if len(rendered_chunks) == 1 and not twin_sent_media and not long_turn_needs_fresh_msg:
                edit_res = self.edit_message(chat_id, status_mid, reply_text)
                if edit_res.get("ok"):
                    delivered_in_place = True
                else:
                    self.delete_message(chat_id, status_mid)
            else:
                self.delete_message(chat_id, status_mid)

        delivered_ok = delivered_in_place
        if not delivered_in_place:
            send_res = self.send_message(
                chat_id,
                reply_text,
                thread_id=thread_id,
                reply_to_message_id=msg_id,
            )
            delivered_ok = bool(send_res) and all(bool(r.get("ok")) for r in send_res)
        print(
            f"[bilby-telegram] Replied to update #{upd_id} in {elapsed:.2f}s "
            f"({len(reply_text)} chars, in_place={delivered_in_place}, delivered={delivered_ok})",
            flush=True,
        )
        return reply_text

    def process_update(self, update: Dict[str, Any]) -> Optional[str]:
        """Process a single Telegram update dictionary and send Bilby's reply."""
        upd_id = int(update.get("update_id", 0) or 0)
        if upd_id >= self.offset:
            self._save_offset(upd_id + 1)

        msg = update.get("message") or update.get("edited_message")
        if not isinstance(msg, dict):
            return None

        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        chat_id = chat.get("id")
        user_id = sender.get("id")
        thread_id = msg.get("message_thread_id")
        msg_id = msg.get("message_id")

        if not self._is_authorized(user_id, chat_id):
            print(
                f"[bilby-telegram] Ignored unauthorized message from user_id={user_id} chat_id={chat_id}",
                flush=True,
            )
            return None

        text = (msg.get("text") or msg.get("caption") or "").strip()
        if not text:
            return None

        print(
            f"[bilby-telegram] Inbound update #{upd_id} from user={user_id} chat={chat_id} thread={thread_id}: {text!r}",
            flush=True,
        )

        # In live daemon mode (`_async_goals=True`), run goals in a background worker thread
        # so `/stop`, `/cancel`, `/freeze`, and `/status` remain immediately responsive!
        if self._async_goals:
            goal_busy = self._goal_thread is not None and self._goal_thread.is_alive()
            if goal_busy and text.lower() in ("stop", "cancel", "halt", "abort", "break"):
                text = "/stop"
            if self._is_immediate_control_command(text):
                return self._run_update_sync(upd_id, chat_id, thread_id, msg_id, text, keep_typing=False)
            if goal_busy:
                max_q = int(get_harness_knob("telegram_max_queued_updates"))
                steps_now = int(self.session.harness._fields.get("stepCount", 0) or 0)
                with self._state_lock:
                    if len(self._pending_updates) >= max_q:
                        full_msg = (
                            f"⚠️ Queue is full ({max_q} pending requests while step {steps_now} runs). "
                            "Wait for completion or send `/stop`."
                        )
                        self.send_message(chat_id, full_msg, thread_id=thread_id, reply_to_message_id=msg_id)
                        return full_msg
                    self._pending_updates.append((upd_id, chat_id, thread_id, msg_id, text))
                    q_pos = len(self._pending_updates)
                queued_msg = (
                    f"📥 Queued (#{q_pos} behind active turn at step {steps_now}) — "
                    "Bilby will start this automatically next (send `/stop` to cancel the active turn)."
                )
                self.send_message(chat_id, queued_msg, thread_id=thread_id, reply_to_message_id=msg_id)
                return queued_msg

            self._start_async_goal_worker(upd_id, chat_id, thread_id, msg_id, text)
            return "[ASYNC_GOAL_STARTED]"

        return self._run_update_sync(upd_id, chat_id, thread_id, msg_id, text, keep_typing=False)

    def _start_async_goal_worker(
        self,
        upd_id: int,
        chat_id: Any,
        thread_id: Optional[int],
        msg_id: Optional[int],
        text: str,
        *,
        followup_chain_depth: int = 0,
    ) -> None:
        self._cancel_requested = False

        def _worker_loop(
            init_upd: int,
            init_chat: Any,
            init_thread: Optional[int],
            init_msg: Optional[int],
            init_txt: str,
            init_depth: int,
        ) -> None:
            cur_args: Optional[Tuple[int, Any, Optional[int], Optional[int], str, int]] = (
                init_upd,
                init_chat,
                init_thread,
                init_msg,
                init_txt,
                init_depth,
            )
            while cur_args is not None and self._running:
                u_id, c_id, t_id, m_id, txt, f_depth = cur_args
                try:
                    if f_depth > 0:
                        self._run_update_sync(
                            u_id,
                            c_id,
                            t_id,
                            m_id,
                            txt,
                            keep_typing=True,
                            followup_chain_depth=f_depth,
                        )
                    else:
                        self._run_update_sync(
                            u_id,
                            c_id,
                            t_id,
                            m_id,
                            txt,
                            keep_typing=True,
                        )
                except Exception as exc:
                    print(f"[bilby-telegram] Async worker error: {exc}", flush=True)
                with self._state_lock:
                    if self._pending_updates and self._running:
                        p_u, p_c, p_t, p_m, p_txt = self._pending_updates.pop(0)
                        cur_args = (p_u, p_c, p_t, p_m, p_txt, 0)
                    else:
                        cur_args = None
                if cur_args is not None:
                    self._cancel_requested = False

        worker = threading.Thread(
            target=_worker_loop,
            args=(upd_id, chat_id, thread_id, msg_id, text, followup_chain_depth),
            daemon=True,
        )
        self._goal_thread = worker
        worker.start()

    def _drain_next_queued_update(self) -> bool:
        if self._goal_thread is not None and self._goal_thread.is_alive():
            return False
        with self._state_lock:
            nxt = self._pending_updates.pop(0) if self._pending_updates else None
        if nxt is None:
            return False
        self._start_async_goal_worker(*nxt)
        return True

    def _drain_due_followups(self) -> bool:
        """Execute at most one due scheduled follow-up status check (`Actor[#Telegram]>>scheduleFollowup`) when idle."""
        if self._frozen:
            return False
        if self._goal_thread is not None and self._goal_thread.is_alive():
            return False
        with self._state_lock:
            if self._pending_updates:
                return False
        tg_target = self._get_telegram_twin()
        if tg_target is None or not hasattr(tg_target, "pop_due_followup"):
            return False
        item = tg_target.pop_due_followup()
        if not isinstance(item, dict):
            return False
        chat_id = item.get("chat_id") or self.default_chat_id
        raw_tid = item.get("thread_id")
        thread_id = int(raw_tid) if raw_tid is not None and str(raw_tid).lstrip("-").isdigit() and int(raw_tid) > 0 else None
        label = str(item.get("label") or "status-check").strip()
        prompt = str(item.get("prompt") or "").strip()
        depth = max(1, int(item.get("chain_depth") or 1))
        max_depth = int(getattr(tg_target, "_max_followup_chain_depth", 6) or 6)
        if not chat_id or not prompt:
            return False
        followup_goal = (
            f"[Scheduled status follow-up '{label}' (#{depth}/{max_depth})]: {prompt}\n"
            f"(Report current or final status clearly to the user. Only call scheduleFollowup again if the operation is still actively running and #{depth} < {max_depth}.)"
        )
        print(
            f"[bilby-telegram] Firing scheduled follow-up '{label}' (#{depth}/{max_depth}) for chat={chat_id} thread={thread_id}",
            flush=True,
        )
        if self._async_goals:
            self._start_async_goal_worker(
                0,
                chat_id,
                thread_id,
                None,
                followup_goal,
                followup_chain_depth=depth,
            )
        else:
            self._run_update_sync(
                0,
                chat_id,
                thread_id,
                None,
                followup_goal,
                keep_typing=False,
                followup_chain_depth=depth,
            )
        return True

    def _effective_poll_timeout(self) -> int:
        tg_target = self._get_telegram_twin()
        if tg_target is not None and hasattr(tg_target, "next_followup_due_epoch"):
            nxt_due = tg_target.next_followup_due_epoch()
            if nxt_due is not None:
                rem = max(1, int(round(nxt_due - time.time())))
                return max(1, min(self.poll_timeout, rem))
        return self.poll_timeout

    def poll_once(self) -> int:
        """Fetch and process one batch of updates from Telegram `getUpdates`."""
        eff_timeout = self._effective_poll_timeout()
        payload: Dict[str, Any] = {
            "timeout": eff_timeout,
            "allowed_updates": ["message", "edited_message"],
        }
        if self.offset > 0:
            payload["offset"] = self.offset

        res = self._api(self.token, "getUpdates", payload, float(eff_timeout + 10))
        if not res.get("ok"):
            desc = res.get("description", "unknown error")
            self._consecutive_poll_errors += 1
            if self._consecutive_poll_errors <= 3 or self._consecutive_poll_errors % 30 == 0:
                print(
                    f"[bilby-telegram] getUpdates warning (#{self._consecutive_poll_errors}): {desc}",
                    flush=True,
                )
            backoff = min(30.0, 2.0 * (1.5 ** min(8, self._consecutive_poll_errors - 1)))
            time.sleep(backoff)
            return 0

        self._consecutive_poll_errors = 0
        updates = res.get("result") or []
        count = 0
        for upd in updates:
            if isinstance(upd, dict):
                self.process_update(upd)
                count += 1
        return count

    def serve_forever(self, send_startup_ping: bool = False) -> None:
        """Start the continuous Telegram long-polling loop."""
        self._async_goals = True
        me = self._api(self.token, "getMe", None, 10.0)
        if me.get("ok") and isinstance(me.get("result"), dict):
            self.bot_username = me["result"].get("username", self.bot_username)
            print(
                f"[bilby-telegram] Connected as @{self.bot_username} (id={me['result'].get('id')}) "
                f"| harness={self.session.harness.name} | model={self.session.harness.model} "
                f"| allowed_users={self.allowed_users}",
                flush=True,
            )
        else:
            print(f"[bilby-telegram] Warning: initial getMe returned: {me}", flush=True)

        if send_startup_ping and self.default_chat_id:
            self.send_message(
                self.default_chat_id,
                f"🦘 Bilby (ActorII v4.1 Metacircular Harness) is now online on @{self.bot_username}.",
                thread_id=self.default_thread_id,
            )

        while self._running:
            try:
                self._drain_next_queued_update()
                self._process_supervisor_inbox()
                self._drain_due_followups()
                self.poll_once()
            except KeyboardInterrupt:
                break
            except Exception as exc:
                print(f"[bilby-telegram] Poll loop error: {type(exc).__name__}: {exc}", flush=True)
                time.sleep(3.0)

    def _process_supervisor_inbox(self) -> int:
        """Process any local supervisor tasks/notifications dropped into `~/.actorii/supervisor_inbox.jsonl`."""
        if self._goal_thread is not None and self._goal_thread.is_alive():
            return 0
        inbox_file = getattr(self, "inbox_path", DEFAULT_GATEWAY_INBOX)
        if not inbox_file.is_file():
            return 0
        processing_file = inbox_file.with_name(f"{inbox_file.name}.{os.getpid()}.processing")
        try:
            os.replace(str(inbox_file), str(processing_file))
            raw_lines = [
                ln.strip()
                for ln in processing_file.read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            processing_file.unlink(missing_ok=True)
        except FileNotFoundError:
            return 0
        except Exception:
            try:
                processing_file.unlink(missing_ok=True)
            except Exception:
                pass
            return 0
        count = 0
        for idx, ln in enumerate(raw_lines):
            try:
                item = json.loads(ln) if ln.startswith("{") else {"text": ln}
                text = str(item.get("text") or item.get("task") or item.get("prompt") or "").strip()
                if not text:
                    continue
                chat_id = item.get("chat_id") or self.default_chat_id
                thread_id = item.get("thread_id") if "thread_id" in item else self.default_thread_id
                notify = bool(item.get("notify_telegram", True))
                self._sync_telegram_twin_route(chat_id, thread_id)
                print(f"[bilby-telegram] Supervisor inbox directive: {text!r}", flush=True)
                if self._async_goals and chat_id and notify:
                    leftover = raw_lines[idx + 1 :]
                    if leftover:
                        with inbox_file.open("a", encoding="utf-8") as fh:
                            fh.write("\n".join(leftover) + "\n")
                    self._start_async_goal_worker(0, chat_id, thread_id, None, text)
                    count += 1
                    break
                if chat_id:
                    self.send_typing(chat_id, thread_id=thread_id)
                t0 = time.time()
                with self._vm_lock:
                    self._switch_topic_context(chat_id, thread_id)
                    reply_text = self.handle_text_command_or_goal(text)
                elapsed = time.time() - t0
                if chat_id and notify:
                    self.send_message(chat_id, reply_text, thread_id=thread_id)
                print(
                    f"[bilby-telegram] Completed supervisor directive in {elapsed:.2f}s ({len(reply_text)} chars)",
                    flush=True,
                )
                count += 1
            except Exception as exc:
                print(f"[bilby-telegram] Supervisor inbox error: {exc}", flush=True)
        return count


def main(argv: Optional[List[str]] = None) -> int:
    os.environ.setdefault("ACTORII_HOST_LOCKDOWN", "1")
    os.environ.setdefault("ACTORII_DISABLE_SELF_EVOLVE", "0")
    parser = argparse.ArgumentParser(
        description="Bilby (ActorII v4.1) Telegram Gateway Daemon"
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("ACTORII_LLM_MODEL") or os.environ.get("ACTORII_MODEL") or "qwen3.8:latest",
    )
    parser.add_argument("--endpoint", default=os.environ.get("ACTORII_LLM_ENDPOINT"))
    default_max_steps = int(get_harness_knob("telegram_max_steps"))
    default_max_failures = int(get_harness_knob("telegram_max_failures"))
    default_poll_timeout = int(get_harness_knob("telegram_poll_timeout_s"))
    parser.add_argument(
        "--max-steps",
        type=int,
        default=default_max_steps,
        help=f"Max steps per turn (0 = unlimited, default: {default_max_steps})",
    )
    parser.add_argument(
        "--max-failures",
        type=int,
        default=default_max_failures,
        help=f"Max consecutive rollback strikes (0 = unlimited, default: {default_max_failures})",
    )
    parser.add_argument("--poll-timeout", type=int, default=default_poll_timeout)
    parser.add_argument("--startup-ping", action="store_true", help="Send a startup notification to home channel")
    args = parser.parse_args(argv)

    gw = BilbyTelegramGateway(
        model=args.model,
        endpoint=args.endpoint,
        max_steps=args.max_steps,
        max_failures=args.max_failures,
        poll_timeout=args.poll_timeout,
    )

    def _handle_sig(signum: int, _frame: Any) -> None:
        print(f"[bilby-telegram] Received signal {signum}, shutting down...", flush=True)
        gw._running = False

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    gw.serve_forever(send_startup_ping=args.startup_ping)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
