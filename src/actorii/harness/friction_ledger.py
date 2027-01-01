"""Passive Production Friction & Latency Telemetry Ledger (`actorii.harness.friction_ledger`).

Captures operational friction and turn latency/cost denominators from live surfaces
(e.g. `BilbyTelegramGateway`) into `~/.actorii/logs/friction_ledger.jsonl` without
polluting Neo4j memory or relying on synthetic self-graded scoreboards:

- Schema-versioned (`{"v": 1, ...}`) JSONL records
- Emit-site secret redaction (`token`, `api_key`, `password`, `secret`, `authorization`)
  and bounded string truncation (`<= 400` chars)
- 50 MB automatic tail-preserving rotation cap
- Disentangles `model_fumble` (syntax/XML/duplicate-step retries) from
  `guardrail_policy` (lockdown/singleton/memory-preservation blocks)
- Captures `elapsed_ms` + `step_at_interrupt` on `/stop` user interrupts
- Summarizes p50/p95 turn latency, token/gas spend, and friction rates for
  human-in-the-loop weekly review.
"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from actorii.harness.telemetry import resolve_actorii_state_dir

SCHEMA_VERSION = 1
DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # 50 MB cap
DEFAULT_TRIM_BYTES = 40 * 1024 * 1024  # Retain newest 40 MB on rotation
MAX_STR_CHARS = 400

_SENSITIVE_KEY_RE = re.compile(
    r"(?:(?:^|[_-])token$|^token[_-]|api[_-]?key|password|passwd|secret|authorization|bearer|credential|cookie)",
    re.IGNORECASE,
)
_INLINE_SECRET_RE = re.compile(
    r"(?:"
    r"\b(?:ghp|gho|github_pat)_[A-Za-z0-9_]{20,}"
    r"|\bsk-[A-Za-z0-9_-]{20,}"
    r"|\bAIza[0-9A-Za-z_-]{30,}"
    r"|\b\d{8,11}:[A-Za-z0-9_-]{30,}"
    r"|(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{16,}"
    r")",
    re.IGNORECASE,
)

_POLICY_STRIKE_MARKERS = (
    "SYS_PROTECTED",
    "ProtectedClassError",
    "ProtectedSingletonError",
    "HOST_LOCKDOWN",
    "MEMORY_SELF_PRESERVATION",
    "MEMORY_NAMESPACE_ISOLATION",
    "NEO4J_CYPHER_SECURITY",
    "SSRF_URL_GUARD",
    "THREAD_SELF_PRESERVATION",
    "SKIPPY_PREFLIGHT",
    "ENGRAM_INTEGRITY_ERROR",
    "JETSON_GUARDRAIL_BLOCKED",
    "PermissionError",
)


def classify_guardrail_strike(error_text: str) -> str:
    """Separate model syntax/format fumbles (`model_fumble`) from containment blocks (`guardrail_policy`)."""
    txt = str(error_text or "")
    for marker in _POLICY_STRIKE_MARKERS:
        if marker.lower() in txt.lower():
            return "guardrail_policy"
    return "model_fumble"


def sanitize_friction_value(val: Any, *, max_chars: int = MAX_STR_CHARS) -> Any:
    """Redact sensitive keys/tokens at the emit site and truncate strings > `max_chars`."""
    if val is None or isinstance(val, (bool, int)):
        return val
    if isinstance(val, float):
        return round(val, 3) if math.isfinite(val) else None
    if isinstance(val, str):
        redacted = _INLINE_SECRET_RE.sub("[REDACTED]", val)
        if len(redacted) > max_chars:
            return redacted[:max_chars] + "...[truncated]"
        return redacted
    if isinstance(val, dict):
        clean_dict: Dict[str, Any] = {}
        for k, v in val.items():
            k_str = str(k)
            if _SENSITIVE_KEY_RE.search(k_str) and not isinstance(v, (bool, int, float)):
                clean_dict[k_str] = "[REDACTED]"
            else:
                clean_dict[k_str] = sanitize_friction_value(v, max_chars=max_chars)
        return clean_dict
    if isinstance(val, (list, tuple)):
        return [sanitize_friction_value(x, max_chars=max_chars) for x in list(val)[:25]]
    return sanitize_friction_value(repr(val), max_chars=max_chars)


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(float(sorted_vals[0]), 2)
    idx = (pct / 100.0) * (len(sorted_vals) - 1)
    lo = int(math.floor(idx))
    hi = min(len(sorted_vals) - 1, lo + 1)
    frac = idx - lo
    return round(float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac), 2)


class FrictionLedger:
    """Thread-safe, bounded, emit-redacted production friction & latency JSONL logger."""

    VALID_KINDS = frozenset(
        {
            "turn_ok",
            "turn_halt",
            "guardrail_strike",
            "stop_interrupt",
            "delivery_fail",
        }
    )

    def __init__(
        self,
        path: Optional[Path] = None,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        trim_bytes: int = DEFAULT_TRIM_BYTES,
    ) -> None:
        self._explicit_path = path
        self.max_bytes = max(4096, int(max_bytes))
        self.trim_bytes = max(2048, min(int(trim_bytes), self.max_bytes - 512))
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        if self._explicit_path is not None:
            return self._explicit_path
        return resolve_actorii_state_dir() / "logs" / "friction_ledger.jsonl"

    def record(self, kind: str, **fields: Any) -> Dict[str, Any]:
        """Sanitize and append a `v=1` friction/telemetry event to `friction_ledger.jsonl`."""
        if kind not in self.VALID_KINDS:
            raise ValueError(f"Unsupported friction event kind: {kind!r}")
        now_ep = time.time()
        clean_fields = sanitize_friction_value(fields)
        entry: Dict[str, Any] = {
            "v": SCHEMA_VERSION,
            "ts": round(now_ep, 3),
            "iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ep)),
            "kind": kind,
        }
        if isinstance(clean_fields, dict):
            for k, v in clean_fields.items():
                if k not in ("v", "ts", "iso", "kind"):
                    entry[k] = v

        line = json.dumps(entry, separators=(",", ":"), ensure_ascii=True) + "\n"
        target = self.path
        with self._lock:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("a", encoding="utf-8") as fh:
                    fh.write(line)
                self._rotate_if_needed_unlocked(target)
            except Exception:
                pass
        return entry

    def _rotate_if_needed_unlocked(self, target: Path) -> None:
        try:
            st = target.stat()
            if st.st_size <= self.max_bytes:
                return
            with target.open("rb") as fh:
                fh.seek(max(0, st.st_size - self.trim_bytes))
                tail = fh.read()
            nl_idx = tail.find(b"\n")
            if 0 <= nl_idx < len(tail) - 1:
                tail = tail[nl_idx + 1 :]
            tmp = target.with_name(f".{target.name}.{os.getpid()}.rot.tmp")
            tmp.write_bytes(tail)
            os.replace(str(tmp), str(target))
        except Exception:
            pass

    def read_recent(self, *, since_epoch: float = 0.0, limit: int = 5000) -> List[Dict[str, Any]]:
        """Read up to `limit` sanitized events newer than `since_epoch`."""
        target = self.path
        if not target.is_file():
            return []
        out: List[Dict[str, Any]] = []
        try:
            lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
            for ln in lines[-max(1, int(limit)) :]:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    obj = json.loads(ln)
                except Exception:
                    continue
                if isinstance(obj, dict) and float(obj.get("ts") or 0.0) >= since_epoch:
                    out.append(obj)
        except Exception:
            return []
        return out

    def summarize(self, *, days: float = 7.0) -> Dict[str, Any]:
        """Aggregate p50/p95 turn latency, token/gas spend, and categorized friction counts."""
        cutoff = time.time() - max(0.0, float(days)) * 86400.0
        events = self.read_recent(since_epoch=cutoff, limit=20000)
        counts: Dict[str, int] = {k: 0 for k in self.VALID_KINDS}
        strike_cats: Dict[str, int] = {"model_fumble": 0, "guardrail_policy": 0}
        turn_latencies_ms: List[float] = []
        stop_latencies_ms: List[float] = []
        total_steps = 0
        total_gas = 0
        total_est_tokens = 0

        for ev in events:
            k = str(ev.get("kind") or "")
            if k in counts:
                counts[k] += 1
            el = ev.get("elapsed_ms")
            if k in ("turn_ok", "turn_halt") and isinstance(el, (int, float)) and el >= 0:
                turn_latencies_ms.append(float(el))
                total_steps += int(ev.get("steps") or 0)
                total_gas += int(ev.get("gas_used") or 0)
                total_est_tokens += int(ev.get("est_tokens") or 0)
            elif k == "stop_interrupt" and isinstance(el, (int, float)) and el >= 0:
                stop_latencies_ms.append(float(el))
            elif k == "guardrail_strike":
                cat = str(ev.get("strike_category") or classify_guardrail_strike(str(ev.get("error") or "")))
                strike_cats[cat] = strike_cats.get(cat, 0) + 1

        turn_latencies_ms.sort()
        stop_latencies_ms.sort()
        total_turns = counts["turn_ok"] + counts["turn_halt"]
        halt_rate_pct = round((100.0 * counts["turn_halt"] / total_turns), 2) if total_turns else 0.0

        return {
            "window_days": days,
            "events_total": len(events),
            "turns_total": total_turns,
            "counts": counts,
            "halt_rate_pct": halt_rate_pct,
            "strike_categories": strike_cats,
            "latency_ms": {
                "p50": _percentile(turn_latencies_ms, 50.0),
                "p95": _percentile(turn_latencies_ms, 95.0),
                "count": len(turn_latencies_ms),
            },
            "stop_interrupt_elapsed_ms": {
                "p50": _percentile(stop_latencies_ms, 50.0),
                "count": len(stop_latencies_ms),
            },
            "cost_totals": {
                "steps": total_steps,
                "gas_used": total_gas,
                "est_tokens": total_est_tokens,
            },
        }


def format_friction_summary_markdown(summary: Dict[str, Any]) -> str:
    """Format `FrictionLedger.summarize()` output as a concise mobile-friendly report."""
    counts = summary.get("counts") or {}
    lat = summary.get("latency_ms") or {}
    stops = summary.get("stop_interrupt_elapsed_ms") or {}
    strikes = summary.get("strike_categories") or {}
    cost = summary.get("cost_totals") or {}
    days = summary.get("window_days", 7)
    turns = int(summary.get("turns_total") or 0)
    return (
        f"📊 **Bilby Friction & Latency Ledger (last {days:g}d)**\n"
        f"• Completed / Halted Turns: `{counts.get('turn_ok', 0)}` ok / `{counts.get('turn_halt', 0)}` halted "
        f"(`{summary.get('halt_rate_pct', 0.0)}%` halt rate across `{turns}` turns)\n"
        f"• Turn Latency: p50 `{lat.get('p50', 0.0):.0f} ms` · p95 `{lat.get('p95', 0.0):.0f} ms`\n"
        f"• Guardrail Strikes: `{counts.get('guardrail_strike', 0)}` "
        f"(`{strikes.get('model_fumble', 0)}` model fumbles vs `{strikes.get('guardrail_policy', 0)}` policy blocks)\n"
        f"• `/stop` Interrupts: `{counts.get('stop_interrupt', 0)}` "
        f"(median `{stops.get('p50', 0.0):.0f} ms` elapsed at interrupt)\n"
        f"• Delivery Failures: `{counts.get('delivery_fail', 0)}`\n"
        f"• Spend Totals: `{cost.get('steps', 0)}` steps · `{cost.get('gas_used', 0)}` VM ops · `~{cost.get('est_tokens', 0):,}` est. tokens"
    )
