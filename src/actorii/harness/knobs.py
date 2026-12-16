"""Unified Harness Hyperparameter & Profile Registry (`actorii.harness.knobs`).

Centralizes the outer neuro-symbolic policy vector `phi` across 5 decoupled tuning blocks:
- `A_gates`: Turn-completion gates, circuit-breaker strike limits, and step caps.
- `B_context`: Observation window truncation, action compaction, and history epoch budgets.
- `C_decoding`: Temperature, thinking-token budgets, and duplicate-retry sampling penalties.
- `D_memory`: Hybrid episode recall weights, salience/recency bonuses, and wake-sleep windows.
- `E_ux`: Telegram long-turn fresh-post thresholds and polling/debounce timings.

Resolution precedence (highest -> lowest):
1. Explicit in-process override (`set_harness_knob` / `temporary_knob_overrides`)
2. Environment variable (`ACTORII_KNOB_<NAME>`)
3. Active JSON profile (`ACTORII_KNOB_PROFILE` or `~/.actorii/active_knob_profile.json`, mtime-cached)
4. Built-in `HARNESS_KNOB_SPECS[name]["default"]`
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
from typing import Any, Dict, Iterator, Mapping, Optional, Union

KnobNumber = Union[int, float]

DEFAULT_PROFILES_DIR = Path.home() / ".actorii" / "knob_profiles"
DEFAULT_ACTIVE_PROFILE_PATH = Path.home() / ".actorii" / "active_knob_profile.json"

HARNESS_KNOB_SPECS: Dict[str, Dict[str, Any]] = {
    # --- Block A: Completion & Loop Gates ---
    "premature_promise_short_chars": {
        "default": 260,
        "bounds": (80, 800),
        "type": "int",
        "env": "ACTORII_KNOB_PREMATURE_PROMISE_SHORT_CHARS",
        "group": "A_gates",
        "tier0_replayable": True,
        "doc": "Below this character count, scan the entire reply for unexecuted action promises.",
    },
    "premature_promise_max_chars": {
        "default": 4500,
        "bounds": (650, 12000),
        "type": "int",
        "env": "ACTORII_KNOB_PREMATURE_PROMISE_MAX_CHARS",
        "group": "A_gates",
        "tier0_replayable": True,
        "doc": "Maximum reply length inspected for final-paragraph premature action promises.",
    },
    "premature_promise_tail_sentences": {
        "default": 2,
        "bounds": (1, 5),
        "type": "int",
        "env": "ACTORII_KNOB_PREMATURE_PROMISE_TAIL_SENTENCES",
        "group": "A_gates",
        "tier0_replayable": True,
        "doc": "Number of trailing sentences in the final paragraph inspected for immediate action commitments.",
    },
    "incomplete_thought_short_chars": {
        "default": 650,
        "bounds": (160, 2000),
        "type": "int",
        "env": "ACTORII_KNOB_INCOMPLETE_THOUGHT_SHORT_CHARS",
        "group": "A_gates",
        "tier0_replayable": True,
        "doc": "Maximum length for broad unprefixed thinking-out-loud prose detection (_INCOMPLETE_THOUGHT_RE).",
    },
    "strip_premature_combined_complete": {
        "default": 1,
        "bounds": (0, 1),
        "type": "int",
        "env": "ACTORII_KNOB_STRIP_PREMATURE_COMBINED_COMPLETE",
        "group": "A_gates",
        "tier0_replayable": True,
        "doc": "When 1, strip trailing COMPLETE: step-notes attached to unseen grammar/diagnostic lookups.",
    },
    "telegram_max_steps": {
        "default": 45,
        "bounds": (10, 120),
        "type": "int",
        "env": "ACTORII_KNOB_TELEGRAM_MAX_STEPS",
        "group": "A_gates",
        "tier0_replayable": True,
        "doc": "Default maximum VM steps per turn in Bilby Telegram gateway.",
    },
    "telegram_max_failures": {
        "default": 8,
        "bounds": (2, 15),
        "type": "int",
        "env": "ACTORII_KNOB_TELEGRAM_MAX_FAILURES",
        "group": "A_gates",
        "tier0_replayable": True,
        "doc": "Default maximum consecutive rollback strikes per turn in Bilby Telegram gateway (sized for multi-method Engram TRY-FAIL-LEARN loops).",
    },
    # --- Block B: Context & Observation Window Allocation ---
    "max_res_chars_default": {
        "default": 3500,
        "bounds": (1000, 12000),
        "type": "int",
        "env": "ACTORII_KNOB_MAX_RES_CHARS_DEFAULT",
        "group": "B_context",
        "tier0_replayable": True,
        "doc": "Per-step observation result character budget for standard VM actions.",
    },
    "max_res_chars_file": {
        "default": 9500,
        "bounds": (2000, 32000),
        "type": "int",
        "env": "ACTORII_KNOB_MAX_RES_CHARS_FILE",
        "group": "B_context",
        "tier0_replayable": True,
        "doc": "Per-step observation result character budget for readFile(...) actions.",
    },
    "step_action_compact_chars": {
        "default": 6000,
        "bounds": (1500, 20000),
        "type": "int",
        "env": "ACTORII_KNOB_STEP_ACTION_COMPACT_CHARS",
        "group": "B_context",
        "tier0_replayable": True,
        "doc": "Assistant action character threshold above which historical step actions are compacted.",
    },
    "compacted_ledger_limit": {
        "default": 3800,
        "bounds": (1200, 16000),
        "type": "int",
        "env": "ACTORII_KNOB_COMPACTED_LEDGER_LIMIT",
        "group": "B_context",
        "tier0_replayable": True,
        "doc": "Character budget for compacted multi-turn archived ledger summaries.",
    },
    "kv_epoch_max_turns": {
        "default": 14,
        "bounds": (4, 32),
        "type": "int",
        "env": "ACTORII_KNOB_KV_EPOCH_MAX_TURNS",
        "group": "B_context",
        "tier0_replayable": True,
        "doc": "Maximum append-only chat turns kept in a KV-cache epoch before rolling the anchor forward.",
    },
    # --- Block C: Decoding & Thinking Schedule ---
    "default_temperature": {
        "default": 0.2,
        "bounds": (0.0, 1.0),
        "type": "float",
        "env": "ACTORII_KNOB_DEFAULT_TEMPERATURE",
        "group": "C_decoding",
        "tier0_replayable": False,
        "doc": "Base sampling temperature for normal non-thinking harness steps.",
    },
    "thinking_temperature": {
        "default": 0.6,
        "bounds": (0.1, 1.2),
        "type": "float",
        "env": "ACTORII_KNOB_THINKING_TEMPERATURE",
        "group": "C_decoding",
        "tier0_replayable": False,
        "doc": "Sampling temperature when extended reasoning (<think>) is active.",
    },
    "dup_retry_min_temperature": {
        "default": 0.55,
        "bounds": (0.2, 1.2),
        "type": "float",
        "env": "ACTORII_KNOB_DUP_RETRY_MIN_TEMPERATURE",
        "group": "C_decoding",
        "tier0_replayable": True,
        "doc": "Minimum temperature boost applied when breaking out of a duplicate-step loop.",
    },
    "presence_penalty_dup": {
        "default": 0.5,
        "bounds": (0.0, 2.0),
        "type": "float",
        "env": "ACTORII_KNOB_PRESENCE_PENALTY_DUP",
        "group": "C_decoding",
        "tier0_replayable": True,
        "doc": "Presence penalty injected on duplicate-step retries to force trajectory exploration.",
    },
    "default_max_tokens": {
        "default": 1600,
        "bounds": (256, 8192),
        "type": "int",
        "env": "ACTORII_KNOB_DEFAULT_MAX_TOKENS",
        "group": "C_decoding",
        "tier0_replayable": False,
        "doc": "Default max_tokens completion cap for standard ValkyrieLLMClient calls.",
    },
    "thinking_budget_auto": {
        "default": 400,
        "bounds": (128, 2048),
        "type": "int",
        "env": "ACTORII_KNOB_THINKING_BUDGET_AUTO",
        "group": "C_decoding",
        "tier0_replayable": False,
        "doc": "Reasoning token cap when thinking_mode='auto' triggers on complex/recovery steps.",
    },
    "thinking_budget_medium": {
        "default": 768,
        "bounds": (256, 4096),
        "type": "int",
        "env": "ACTORII_KNOB_THINKING_BUDGET_MEDIUM",
        "group": "C_decoding",
        "tier0_replayable": False,
        "doc": "Reasoning token cap when thinking_mode='medium'.",
    },
    "thinking_budget_high": {
        "default": 1200,
        "bounds": (512, 8192),
        "type": "int",
        "env": "ACTORII_KNOB_THINKING_BUDGET_HIGH",
        "group": "C_decoding",
        "tier0_replayable": False,
        "doc": "Reasoning token cap when thinking_mode='high'.",
    },
    # --- Block D: Memory Graph & Wake-Sleep Dynamics ---
    "top_k_episode_recall": {
        "default": 5,
        "bounds": (1, 25),
        "type": "int",
        "env": "ACTORII_KNOB_TOP_K_EPISODE_RECALL",
        "group": "D_memory",
        "tier0_replayable": True,
        "doc": "Default top-K episode count returned by recallEpisodes(Actor[#Memory], query).",
    },
    "embedding_score_weight": {
        "default": 0.52,
        "bounds": (0.0, 1.0),
        "type": "float",
        "env": "ACTORII_KNOB_EMBEDDING_SCORE_WEIGHT",
        "group": "D_memory",
        "tier0_replayable": True,
        "doc": "Dense vector similarity weight in hybrid episode recall ranking.",
    },
    "lexical_score_weight": {
        "default": 0.47,
        "bounds": (0.0, 1.0),
        "type": "float",
        "env": "ACTORII_KNOB_LEXICAL_SCORE_WEIGHT",
        "group": "D_memory",
        "tier0_replayable": True,
        "doc": "Lexical token-overlap weight in hybrid episode recall ranking.",
    },
    "recency_bonus_weight": {
        "default": 0.045,
        "bounds": (0.0, 0.25),
        "type": "float",
        "env": "ACTORII_KNOB_RECENCY_BONUS_WEIGHT",
        "group": "D_memory",
        "tier0_replayable": True,
        "doc": "Chronological recency bonus multiplier in hybrid episode recall ranking.",
    },
    "salience_bonus_multiplier": {
        "default": 0.03,
        "bounds": (0.0, 0.25),
        "type": "float",
        "env": "ACTORII_KNOB_SALIENCE_BONUS_MULTIPLIER",
        "group": "D_memory",
        "tier0_replayable": True,
        "doc": "Salience bonus weight around neutral 0.5 salience in episode recall ranking.",
    },
    "max_episodes_consolidation": {
        "default": 20,
        "bounds": (5, 200),
        "type": "int",
        "env": "ACTORII_KNOB_MAX_EPISODES_CONSOLIDATION",
        "group": "D_memory",
        "tier0_replayable": False,
        "doc": "Default episode window inspected per wake-sleep consolidation pass.",
    },
    # --- Block E: Telegram & Surface UX ---
    "fresh_bottom_post_threshold_s": {
        "default": 12.0,
        "bounds": (3.0, 120.0),
        "type": "float",
        "env": "ACTORII_KNOB_FRESH_BOTTOM_POST_THRESHOLD_S",
        "group": "E_ux",
        "tier0_replayable": True,
        "doc": "Turn duration (seconds) above which Telegram deletes the status card and posts fresh at bottom.",
    },
    "telegram_poll_timeout_s": {
        "default": 20,
        "bounds": (5, 60),
        "type": "int",
        "env": "ACTORII_KNOB_TELEGRAM_POLL_TIMEOUT_S",
        "group": "E_ux",
        "tier0_replayable": False,
        "doc": "Long-poll timeout (seconds) for Telegram getUpdates.",
    },
    "telegram_max_queued_updates": {
        "default": 8,
        "bounds": (1, 32),
        "type": "int",
        "env": "ACTORII_KNOB_TELEGRAM_MAX_QUEUED_UPDATES",
        "group": "E_ux",
        "tier0_replayable": False,
        "doc": "Maximum inbound Telegram user messages queued FIFO while an active turn is executing.",
    },
}

_HARNESS_KNOB_OVERRIDES: Dict[str, KnobNumber] = {}
_PROFILE_CACHE: Dict[str, Any] = {"path": "", "mtime": -1.0, "knobs": {}, "meta": {}}


def _coerce_and_clamp(name: str, raw_val: Any) -> KnobNumber:
    spec = HARNESS_KNOB_SPECS[name]
    lo, hi = spec["bounds"]
    is_float = spec.get("type") == "float" or isinstance(spec["default"], float)
    if is_float:
        val_f = float(raw_val)
        return float(max(float(lo), min(float(hi), val_f)))
    val_i = int(round(float(raw_val))) if isinstance(raw_val, float) else int(raw_val)
    return int(max(int(lo), min(int(hi), val_i)))


def _resolve_active_profile_path() -> Optional[Path]:
    env_p = os.environ.get("ACTORII_KNOB_PROFILE", "").strip()
    if env_p:
        if env_p.lower() in ("none", "off", "0", "default"):
            return None
        return Path(env_p).expanduser()
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("ACTORII_ALLOW_PROFILE_IN_PYTEST") != "1":
        # Keep unit tests deterministic unless explicitly testing profile loading.
        return None
    if DEFAULT_ACTIVE_PROFILE_PATH.is_file():
        return DEFAULT_ACTIVE_PROFILE_PATH
    return None


def load_active_profile_knobs() -> Dict[str, KnobNumber]:
    """Load mtime-cached knob values from the active JSON profile if present."""
    p = _resolve_active_profile_path()
    if p is None or not p.is_file():
        _PROFILE_CACHE["path"] = ""
        _PROFILE_CACHE["mtime"] = -1.0
        _PROFILE_CACHE["knobs"] = {}
        _PROFILE_CACHE["meta"] = {}
        return {}
    try:
        st_mtime = p.stat().st_mtime
    except OSError:
        return {}
    p_str = str(p)
    if _PROFILE_CACHE["path"] == p_str and _PROFILE_CACHE["mtime"] == st_mtime:
        return dict(_PROFILE_CACHE["knobs"])
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        raw_knobs = raw.get("knobs", raw) if isinstance(raw, dict) else {}
        parsed: Dict[str, KnobNumber] = {}
        if isinstance(raw_knobs, dict):
            for k, v in raw_knobs.items():
                if k in HARNESS_KNOB_SPECS and v is not None:
                    try:
                        parsed[k] = _coerce_and_clamp(k, v)
                    except (TypeError, ValueError):
                        continue
        _PROFILE_CACHE["path"] = p_str
        _PROFILE_CACHE["mtime"] = st_mtime
        _PROFILE_CACHE["knobs"] = parsed
        _PROFILE_CACHE["meta"] = {
            k: v for k, v in (raw.items() if isinstance(raw, dict) else ()) if k != "knobs"
        }
        return dict(parsed)
    except Exception:
        return {}


def get_harness_knob(name: str) -> Any:
    """Resolve an active int/float harness hyperparameter with bounds clamping."""
    spec = HARNESS_KNOB_SPECS[name]
    if name in _HARNESS_KNOB_OVERRIDES and _HARNESS_KNOB_OVERRIDES[name] is not None:
        return _coerce_and_clamp(name, _HARNESS_KNOB_OVERRIDES[name])
    raw_env = os.environ.get(spec["env"], "").strip()
    if raw_env:
        try:
            return _coerce_and_clamp(name, raw_env)
        except (TypeError, ValueError):
            pass
    prof_knobs = load_active_profile_knobs()
    if name in prof_knobs:
        return _coerce_and_clamp(name, prof_knobs[name])
    return _coerce_and_clamp(name, spec["default"])


def set_harness_knob(name: str, value: Optional[KnobNumber]) -> None:
    """Set or reset (`value=None`) an explicit runtime override for a harness hyperparameter."""
    if name not in HARNESS_KNOB_SPECS:
        raise KeyError(f"Unknown harness knob: {name!r}")
    if value is None:
        _HARNESS_KNOB_OVERRIDES.pop(name, None)
    else:
        _HARNESS_KNOB_OVERRIDES[name] = _coerce_and_clamp(name, value)


def reset_harness_knobs() -> None:
    """Clear all in-process runtime overrides."""
    _HARNESS_KNOB_OVERRIDES.clear()


def get_all_effective_knobs() -> Dict[str, KnobNumber]:
    """Return a full `{name: effective_value}` dictionary for all registered knobs."""
    return {name: get_harness_knob(name) for name in HARNESS_KNOB_SPECS}


@contextmanager
def temporary_knob_overrides(overrides: Mapping[str, Optional[KnobNumber]]) -> Iterator[Dict[str, KnobNumber]]:
    """Temporarily apply a dictionary of knob overrides inside a `with` block."""
    prev_present = {k: (k in _HARNESS_KNOB_OVERRIDES) for k in overrides if k in HARNESS_KNOB_SPECS}
    prev_vals = {k: _HARNESS_KNOB_OVERRIDES.get(k) for k in prev_present}
    try:
        for k, v in overrides.items():
            set_harness_knob(k, v)
        yield get_all_effective_knobs()
    finally:
        for k, was_present in prev_present.items():
            if was_present:
                _HARNESS_KNOB_OVERRIDES[k] = prev_vals[k]  # type: ignore[assignment]
            else:
                _HARNESS_KNOB_OVERRIDES.pop(k, None)


class HarnessKnobProfile:
    """Versioned, JSON-serializable hyperparameter profile for a specific base LLM."""

    def __init__(
        self,
        model_slug: str = "default",
        knobs: Optional[Mapping[str, KnobNumber]] = None,
        profile_id: str = "baseline",
        score_summary: Optional[Dict[str, Any]] = None,
        updated_at: str = "",
    ) -> None:
        self.model_slug = str(model_slug or "default")
        self.profile_id = str(profile_id or "baseline")
        self.updated_at = str(updated_at or "")
        self.score_summary: Dict[str, Any] = dict(score_summary or {})
        self.knobs: Dict[str, KnobNumber] = {
            name: _coerce_and_clamp(name, spec["default"])
            for name, spec in HARNESS_KNOB_SPECS.items()
        }
        if knobs:
            for k, v in knobs.items():
                if k in HARNESS_KNOB_SPECS and v is not None:
                    self.knobs[k] = _coerce_and_clamp(k, v)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": 1,
            "profile_id": self.profile_id,
            "model_slug": self.model_slug,
            "updated_at": self.updated_at,
            "score_summary": self.score_summary,
            "knobs": dict(self.knobs),
        }

    def save(self, path: Union[str, Path]) -> Path:
        target = Path(path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=False) + "\n", encoding="utf-8")
        os.replace(str(tmp), str(target))
        return target

    @classmethod
    def load(cls, path: Union[str, Path]) -> "HarnessKnobProfile":
        target = Path(path).expanduser()
        data = json.loads(target.read_text(encoding="utf-8"))
        return cls(
            model_slug=str(data.get("model_slug") or "default"),
            knobs=data.get("knobs") if isinstance(data.get("knobs"), dict) else data,
            profile_id=str(data.get("profile_id") or target.stem),
            score_summary=data.get("score_summary") if isinstance(data.get("score_summary"), dict) else {},
            updated_at=str(data.get("updated_at") or ""),
        )
