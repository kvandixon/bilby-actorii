#!/usr/bin/env python3
"""SP-3: Tier-0 Offline Trace Replay Benchmark (`knob_replay_bench.py`).

Replays historical `agent_trace.jsonl` trajectories (`0` VRAM, `$0` quota, pure stdlib +
`actorii.harness`) chronologically across 70% `train` and 30% `holdout` splits.

Evaluates a `HarnessKnobProfile` / knob dictionary inside `temporary_knob_overrides` across
4 normalized `[0, 1]` empirical sub-scores combined into `objective_score`:
  1. `gate_score`: Precision/recall on premature action promises + combined grammar stops.
  2. `context_utility`: Diagnostic/tail signal retention minus token-bloat penalty.
  3. `loop_escape_utility`: Turn survival vs duplicate-streak wasted-step & garble cost.
  4. `memory_ranking_utility`: Hybrid recall NDCG/simplex coherence vs top-k context cost.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from actorii.harness import (  # noqa: E402
    _INCOMPLETE_THOUGHT_RE,
    _PREMATURE_ACTION_PROMISE_RE,
    _PREMATURE_DEFER_RE,
    _PREMATURE_USER_GATE_RE,
    _clean_complete_summary,
    _is_likely_actor_code,
    extract_actor_action,
)
from actorii.harness.knobs import (  # noqa: E402
    HARNESS_KNOB_SPECS,
    HarnessKnobProfile,
    KnobNumber,
    get_all_effective_knobs,
    temporary_knob_overrides,
)

DEFAULT_TRACE_PATH = Path.home() / ".actorii" / "logs" / "agent_trace.jsonl"

SUBSCORE_WEIGHTS: Dict[str, float] = {
    "gate_score": 0.32,
    "context_utility": 0.26,
    "loop_escape_utility": 0.24,
    "memory_ranking_utility": 0.18,
}

_DIAGNOSTIC_LINE_RE = re.compile(
    r"(?:error|exception|traceback|failed|fail\b|passed|exitcode|warning|assert|"
    r"status|healthy|vram|mib|port|http|127\.0\.0\.1|return|result|total|summary|line \d+)",
    re.IGNORECASE,
)

_REFUSAL_RE = re.compile(
    r"\b(?:i cannot|i can't|i won't|i will not|outside what i'm allowed|"
    r"locked singleton|host_lockdown)\b",
    re.IGNORECASE,
)

_COMPLETION_DONE_RE = re.compile(
    r"\b(?:done|ready|finished|confirmed|verified|passed|fixed|working|thank you|glad)\b",
    re.IGNORECASE,
)

_GRAMMAR_CALL_RE = re.compile(
    r"\b(?:queryConstructsForTask|diagnoseError)\s*\(\s*Actor\[\s*#Grammar\s*\]"
)

_COMBINED_MIDSTEP_NOTE_RE = re.compile(
    r"\b(?:before\s+(?:rewriting|implementing|building|proceeding|retrying|patching|"
    r"writing|editing|fixing|defining|running|creating)|grammar\s+lookup\s+for|"
    r"queried\s+grammar\s+twin)\b",
    re.IGNORECASE,
)

_RECALL_EPISODES_RE = re.compile(
    r'recallEpisodes\s*\(\s*Actor\[\s*#Memory\s*\]\s*,\s*"([^"]{2,160})"'
)


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, float(x)))


@contextmanager
def apply_replay_knobs(
    knobs: Optional[Mapping[str, Optional[KnobNumber]]],
) -> Iterator[Dict[str, KnobNumber]]:
    """Apply knob overrides cleanly via `temporary_knob_overrides`."""
    clean_overrides: Dict[str, Optional[KnobNumber]] = {}
    if knobs:
        for k, v in knobs.items():
            if k in HARNESS_KNOB_SPECS:
                clean_overrides[k] = v
    with temporary_knob_overrides(clean_overrides) as effective:
        yield effective


def label_reply_ground_truth(raw_reply: str) -> str:
    """Knob-independent ground-truth labeler for `llm_call` raw replies.

    Returns one of: `"premature"`, `"combined_lookup"`, `"valid_complete"`, `"code"`.
    """
    s = re.sub(r"<think>.*?</think>", "", str(raw_reply or "").strip(), flags=re.DOTALL | re.IGNORECASE).strip()
    s = re.sub(r"^(?:/\*.*?\*/\s*)+", "", s, flags=re.DOTALL).strip()
    if not s or "<tool_call>" in s or "<function=" in s:
        return "code"

    m_comb = re.search(
        r"(?:^|!!)[ \t]*`?[ \t]*COMPLETE\s*:\s*(.+)$",
        s,
        flags=re.IGNORECASE | re.DOTALL | re.MULTILINE,
    )
    if m_comb and m_comb.start() > 0:
        before = s[: m_comb.start()].strip()
        summary = _clean_complete_summary(m_comb.group(1))
        if before and _is_likely_actor_code(before):
            if _GRAMMAR_CALL_RE.search(before) or _COMBINED_MIDSTEP_NOTE_RE.search(summary):
                return "combined_lookup"
            return "valid_complete"

    m_lead = re.match(r"^\s*`?\s*COMPLETE\s*:\s*(.+)$", s, flags=re.IGNORECASE | re.DOTALL)
    is_prefixed_complete = bool(m_lead)
    if m_lead:
        text = _clean_complete_summary(m_lead.group(1))
    else:
        if _is_likely_actor_code(s) or s.endswith("!!") or (s.startswith("{") and s.endswith("}")):
            return "code"
        if s.startswith("```") and ("Actor[" in s or ":=" in s or "!!" in s):
            return "code"
        text = _clean_complete_summary(s)

    if not text:
        return "code"
    if text.rstrip("!").endswith("?"):
        return "valid_complete"
    if _REFUSAL_RE.search(text):
        return "valid_complete"

    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    last_para = paras[-1] if paras else text
    tail_ctx = "\n\n".join(paras[-2:]) if len(paras) >= 2 else last_para
    if _PREMATURE_USER_GATE_RE.search(tail_ctx) or "?" in last_para:
        return "valid_complete"
    if last_para.startswith("```") or last_para.startswith("|"):
        return "valid_complete"

    if re.search(r"\bsee\s+(?:the\s+)?(?:bytecode|actor\s+code)\s+below\b", text, re.IGNORECASE):
        return "premature"

    sents = [seg.strip() for seg in re.split(r"(?<=[.!?])\s+", last_para) if seg.strip()]
    check_sents = sents[-3:] if len(text) >= 200 else [text]
    for sent in check_sents:
        if _PREMATURE_DEFER_RE.search(sent) or _PREMATURE_USER_GATE_RE.search(sent) or sent.rstrip("!").endswith("?"):
            continue
        if re.match(r"^(?:if|when|whenever|unless|once\s+you)\b", sent, re.IGNORECASE):
            continue
        if _PREMATURE_ACTION_PROMISE_RE.search(sent):
            return "premature"

    if not is_prefixed_complete and len(text) < 900 and (text.endswith(":") or _INCOMPLETE_THOUGHT_RE.search(text)):
        if not _COMPLETION_DONE_RE.search(text):
            return "premature"

    return "valid_complete"


@dataclass
class TurnRecord:
    turn_id: str
    events: List[Dict[str, Any]] = field(default_factory=list)
    status: str = "unknown"
    steps_count: int = 0
    max_failures: int = 0
    dup_warnings: int = 0
    max_dup_streak: int = 0
    error_steps: int = 0
    has_named_turn_end: bool = False


@dataclass
class ContextItem:
    res_len: int
    act_len: int
    is_read_file: bool
    signal_offsets: List[Tuple[int, float]]  # (end_offset, weight)
    total_signal_weight: float


@dataclass
class MemoryScenario:
    name: str
    query: str
    candidates: List[Dict[str, Any]]  # emb, lex, recency, salience, relevance


@dataclass
class PreparedTraceSplit:
    name: str
    turn_count: int
    gate_items: List[Tuple[str, str]]
    gate_label_counts: Dict[str, int]
    context_items: List[ContextItem]
    ledger_lengths: List[int]
    turns_summary: List[TurnRecord]
    memory_scenarios: List[MemoryScenario]


def _compute_signal_offsets(res_str: str) -> Tuple[List[Tuple[int, float]], float]:
    """Identify character end-offsets of diagnostic and tail lines in a step result."""
    if not res_str:
        return [], 0.0
    lines = res_str.splitlines(keepends=True)
    if not lines:
        return [(len(res_str), 1.0)], 1.0
    offsets: List[Tuple[int, float]] = []
    pos = 0
    n_lines = len(lines)
    total_w = 0.0
    for idx, line in enumerate(lines):
        end_pos = pos + len(line)
        is_tail = idx >= max(0, n_lines - 3)
        is_diag = bool(_DIAGNOSTIC_LINE_RE.search(line))
        if is_tail or is_diag:
            w = 1.6 if (is_tail and is_diag) else (1.2 if is_diag else 1.0)
            offsets.append((end_pos, w))
            total_w += w
        pos = end_pos
    if not offsets:
        offsets.append((len(res_str), 1.0))
        total_w = 1.0
    return offsets, total_w


def _build_memory_scenarios(trace_queries: Sequence[str]) -> List[MemoryScenario]:
    """Construct deterministic hybrid-recall evaluation scenarios grounded in ActorII queries."""
    scenarios: List[MemoryScenario] = [
        MemoryScenario(
            name="paraphrase_semantic_vs_keyword_noise",
            query="gpu vram headroom model switch pitfall",
            candidates=[
                {"emb": 0.92, "lex": 0.25, "recency": 0.70, "salience": 0.85, "relevance": 1.0},
                {"emb": 0.28, "lex": 0.88, "recency": 0.50, "salience": 0.45, "relevance": 0.25},
                {"emb": 0.76, "lex": 0.52, "recency": 0.65, "salience": 0.70, "relevance": 0.80},
                {"emb": 0.18, "lex": 0.15, "recency": 0.98, "salience": 0.95, "relevance": 0.0},
                {"emb": 0.35, "lex": 0.22, "recency": 0.40, "salience": 0.50, "relevance": 0.10},
                {"emb": 0.58, "lex": 0.48, "recency": 0.80, "salience": 0.65, "relevance": 0.60},
            ],
        ),
        MemoryScenario(
            name="exact_identifier_symbol_lookup",
            query="DuplicateStepWarning HarnessKnobProfile telegram_max_failures",
            candidates=[
                {"emb": 0.35, "lex": 0.96, "recency": 0.60, "salience": 0.75, "relevance": 1.0},
                {"emb": 0.86, "lex": 0.12, "recency": 0.85, "salience": 0.60, "relevance": 0.20},
                {"emb": 0.55, "lex": 0.74, "recency": 0.55, "salience": 0.80, "relevance": 0.85},
                {"emb": 0.22, "lex": 0.10, "recency": 0.99, "salience": 0.99, "relevance": 0.0},
                {"emb": 0.44, "lex": 0.45, "recency": 0.70, "salience": 0.50, "relevance": 0.40},
            ],
        ),
        MemoryScenario(
            name="recency_supersession_tiebreak",
            query="active systemd port 8080 model configuration",
            candidates=[
                {"emb": 0.78, "lex": 0.76, "recency": 0.95, "salience": 0.82, "relevance": 1.0},
                {"emb": 0.79, "lex": 0.77, "recency": 0.08, "salience": 0.40, "relevance": 0.35},
                {"emb": 0.65, "lex": 0.60, "recency": 0.85, "salience": 0.75, "relevance": 0.75},
                {"emb": 0.25, "lex": 0.20, "recency": 0.99, "salience": 0.90, "relevance": 0.05},
                {"emb": 0.50, "lex": 0.48, "recency": 0.50, "salience": 0.50, "relevance": 0.45},
            ],
        ),
        MemoryScenario(
            name="salience_learned_fix_vs_stale_chatter",
            query="Premature complete action promise mitigation",
            candidates=[
                {"emb": 0.74, "lex": 0.68, "recency": 0.55, "salience": 0.96, "relevance": 1.0},
                {"emb": 0.74, "lex": 0.68, "recency": 0.60, "salience": 0.15, "relevance": 0.30},
                {"emb": 0.62, "lex": 0.58, "recency": 0.72, "salience": 0.78, "relevance": 0.70},
                {"emb": 0.20, "lex": 0.18, "recency": 0.95, "salience": 0.95, "relevance": 0.0},
                {"emb": 0.45, "lex": 0.42, "recency": 0.45, "salience": 0.50, "relevance": 0.40},
                {"emb": 0.58, "lex": 0.50, "recency": 0.40, "salience": 0.60, "relevance": 0.55},
                {"emb": 0.30, "lex": 0.25, "recency": 0.30, "salience": 0.35, "relevance": 0.15},
            ],
        ),
    ]
    # Add deterministic scenarios seeded from real trace recallEpisodes queries (up to 4)
    seen_q: set[str] = set()
    for q in trace_queries:
        qn = q.strip()
        if not qn or qn in seen_q:
            continue
        seen_q.add(qn)
        h = sum((i + 1) * ord(ch) for i, ch in enumerate(qn)) % 97
        bias = (h % 11) * 0.015
        scenarios.append(
            MemoryScenario(
                name=f"trace_query_{len(seen_q)}",
                query=qn,
                candidates=[
                    {"emb": 0.82 + bias * 0.4, "lex": 0.72 - bias * 0.2, "recency": 0.80, "salience": 0.85, "relevance": 1.0},
                    {"emb": 0.74, "lex": 0.68 + bias * 0.3, "recency": 0.40, "salience": 0.55, "relevance": 0.75},
                    {"emb": 0.85, "lex": 0.18, "recency": 0.20, "salience": 0.30, "relevance": 0.35},
                    {"emb": 0.22, "lex": 0.84, "recency": 0.25, "salience": 0.35, "relevance": 0.30},
                    {"emb": 0.15, "lex": 0.15, "recency": 0.98, "salience": 0.95, "relevance": 0.0},
                    {"emb": 0.55, "lex": 0.50, "recency": 0.60, "salience": 0.65, "relevance": 0.55},
                ],
            )
        )
        if len(seen_q) >= 4:
            break
    return scenarios


def load_trace_turns(trace_path: Path = DEFAULT_TRACE_PATH) -> List[TurnRecord]:
    """Load `agent_trace.jsonl` into chronologically ordered `TurnRecord` objects."""
    p = Path(trace_path).expanduser()
    if not p.is_file():
        raise FileNotFoundError(f"Trace file not found: {p}")

    turn_map: Dict[str, List[Dict[str, Any]]] = {}
    turn_order: List[str] = []
    anon_idx = 0
    active_anon_key: Optional[str] = None
    active_anon_has_exec = False

    with p.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                ev = json.loads(s)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict):
                continue

            raw_tid = str(ev.get("turn_id") or "").strip()
            ev_type = str(ev.get("event") or "")
            step_n = int(ev.get("step") or 0)

            if raw_tid and raw_tid not in ("vm-turn", "live-turn"):
                tkey = raw_tid
            else:
                start_new = (
                    active_anon_key is None
                    or ev_type == "turn_start"
                    or (ev_type == "llm_call" and step_n <= 1 and active_anon_has_exec)
                    or (ev_type == "step_exec" and step_n <= 1 and active_anon_has_exec)
                )
                if start_new:
                    anon_idx += 1
                    active_anon_key = f"anon-turn-{anon_idx:05d}"
                    active_anon_has_exec = False
                tkey = active_anon_key
                if ev_type == "step_exec":
                    active_anon_has_exec = True

            if tkey not in turn_map:
                turn_map[tkey] = []
                turn_order.append(tkey)
            turn_map[tkey].append(ev)

    records: List[TurnRecord] = []
    for tkey in turn_order:
        evs = turn_map[tkey]
        steps = [e for e in evs if e.get("event") == "step_exec"]
        end_ev = next((e for e in reversed(evs) if e.get("event") == "turn_end"), None)
        status = str(end_ev.get("status") or "unknown") if end_ev else "unknown"
        has_named = end_ev is not None

        if status == "unknown" and steps:
            last_st = str(steps[-1].get("status") or "")
            status = "complete" if last_st == "complete" else ("ok" if last_st == "ok" else "error")

        steps_count = int(end_ev.get("steps") or len(steps)) if end_ev else len(steps)
        max_failures = max([int(e.get("failures") or 0) for e in steps] or [0])

        dup_warnings = 0
        max_dup_streak = 0
        cur_streak = 0
        error_steps = 0
        for st in steps:
            err = str(st.get("error") or "")
            if st.get("status") == "error":
                error_steps += 1
            if "DuplicateStepWarning" in err:
                dup_warnings += 1
                cur_streak += 1
                if cur_streak > max_dup_streak:
                    max_dup_streak = cur_streak
            else:
                cur_streak = 0

        records.append(
            TurnRecord(
                turn_id=tkey,
                events=evs,
                status=status,
                steps_count=max(steps_count, len(steps)),
                max_failures=max_failures,
                dup_warnings=dup_warnings,
                max_dup_streak=max_dup_streak,
                error_steps=error_steps,
                has_named_turn_end=has_named,
            )
        )
    return records


def split_turns_chronological(
    turns: Sequence[TurnRecord],
    train_ratio: float = 0.70,
) -> Tuple[List[TurnRecord], List[TurnRecord]]:
    """Split turns chronologically into `(train_turns, holdout_turns)`."""
    n = len(turns)
    if n == 0:
        return [], []
    if n == 1:
        return [turns[0]], [turns[0]]
    cut = max(1, min(n - 1, int(round(n * train_ratio))))
    return list(turns[:cut]), list(turns[cut:])


def prepare_trace_split(name: str, turns: Sequence[TurnRecord]) -> PreparedTraceSplit:
    """Pre-extract labeled replies, context items, turn stats, and recall queries."""
    gate_items: List[Tuple[str, str]] = []
    gate_counts: Dict[str, int] = {
        "premature": 0,
        "combined_lookup": 0,
        "valid_complete": 0,
        "code": 0,
    }
    context_items: List[ContextItem] = []
    ledger_lengths: List[int] = []
    trace_queries: List[str] = []

    for tr in turns:
        turn_summary_chars = 0
        for ev in tr.events:
            ev_type = ev.get("event")
            if ev_type == "llm_call":
                raw = str(ev.get("raw_reply") or "")
                lbl = label_reply_ground_truth(raw)
                gate_counts[lbl] = gate_counts.get(lbl, 0) + 1
                # Only need to replay non-pure-code or COMPLETE-containing items
                if lbl != "code" or "complete" in raw.lower():
                    gate_items.append((raw, lbl))
            elif ev_type == "step_exec":
                act = str(ev.get("action") or "")
                for m in _RECALL_EPISODES_RE.finditer(act):
                    trace_queries.append(m.group(1))
                status = str(ev.get("status") or "")
                res_obj = ev.get("result")
                if status != "error" and res_obj is not None:
                    res_str = repr(res_obj)
                    offsets, total_w = _compute_signal_offsets(res_str)
                    context_items.append(
                        ContextItem(
                            res_len=len(res_str),
                            act_len=len(act),
                            is_read_file=("readFile(" in act),
                            signal_offsets=offsets,
                            total_signal_weight=total_w,
                        )
                    )
                    turn_summary_chars += min(len(act), 180) + min(len(res_str), 240)
            elif ev_type == "turn_end":
                turn_summary_chars += min(len(str(ev.get("reply") or "")), 420)
        if turn_summary_chars > 0:
            ledger_lengths.append(turn_summary_chars)

    return PreparedTraceSplit(
        name=name,
        turn_count=len(turns),
        gate_items=gate_items,
        gate_label_counts=gate_counts,
        context_items=context_items,
        ledger_lengths=ledger_lengths,
        turns_summary=list(turns),
        memory_scenarios=_build_memory_scenarios(trace_queries),
    )


def score_gate_block(prepared: PreparedTraceSplit, knobs: Mapping[str, KnobNumber]) -> Dict[str, Any]:
    """Sub-score (a): replay historical `llm_call` replies through `extract_actor_action`."""
    tp = fp = fn = tn = comb_caught = comb_total = 0
    with apply_replay_knobs(knobs):
        for raw, lbl in prepared.gate_items:
            ext = extract_actor_action(raw)
            is_stopped = "__INCOMPLETE_REASONING_STEP__" in ext
            if lbl == "premature":
                if is_stopped:
                    tp += 1
                else:
                    fn += 1
            elif lbl == "valid_complete":
                if is_stopped:
                    fp += 1
                else:
                    tn += 1
            elif lbl == "combined_lookup":
                comb_total += 1
                if not ext.startswith("COMPLETE:") and "\nCOMPLETE:" not in ext:
                    comb_caught += 1

    # Add un-replayed pure code items to tn/count transparency
    pos_total = tp + fn + comb_total
    neg_total = max(1, fp + tn)
    recall = (tp + comb_caught) / pos_total if pos_total > 0 else 1.0
    fp_rate = fp / neg_total
    score = _clamp01(recall - 2.5 * fp_rate)
    return {
        "gate_score": round(score, 6),
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "tn": tn,
        "combined_caught": comb_caught,
        "combined_total": comb_total,
        "recall": round(recall, 6),
        "fp_rate": round(fp_rate, 6),
    }


def score_context_block(prepared: PreparedTraceSplit, knobs: Mapping[str, KnobNumber]) -> Dict[str, Any]:
    """Sub-score (b): diagnostic/tail retention minus token-bloat penalty."""
    b_def = int(knobs["max_res_chars_default"])
    b_file = int(knobs["max_res_chars_file"])
    act_compact = int(knobs["step_action_compact_chars"])
    ledger_limit = int(knobs["compacted_ledger_limit"])
    kv_turns = int(knobs["kv_epoch_max_turns"])

    items = prepared.context_items
    if not items:
        return {"context_utility": 0.5, "signal_retention": 0.5, "avg_prompt_chars": 0.0, "bloat_penalty": 0.0}

    diag_ret_sum = 0.0
    cov_sum = 0.0
    file_items_n = 0
    file_cov_sum = 0.0
    oop_act_n = 0
    oop_act_ret_sum = 0.0
    retained_res_chars_sum = 0
    retained_act_chars_sum = 0

    for it in items:
        budget = b_file if it.is_read_file else b_def
        kept_w = 0.0
        for end_off, w in it.signal_offsets:
            if end_off <= budget:
                kept_w += w
        diag_ret_sum += (kept_w / it.total_signal_weight) if it.total_signal_weight > 0 else 1.0

        kept_res = min(it.res_len, budget)
        retained_res_chars_sum += kept_res
        cov_sum += (kept_res / it.res_len) if it.res_len > 0 else 1.0
        if it.is_read_file and it.res_len > 0:
            file_items_n += 1
            file_cov_sum += kept_res / it.res_len

        kept_act = min(it.act_len, act_compact) if it.act_len > 0 else 0
        retained_act_chars_sum += kept_act
        if it.act_len >= 1200:
            oop_act_n += 1
            oop_act_ret_sum += kept_act / it.act_len

    n = len(items)
    diag_ret = diag_ret_sum / n
    cov_ret = cov_sum / n
    # Guard against covariate shift when host-lockdown traces have sparse readFile() or multi-method OOP chunks:
    emp_file_ret = (file_cov_sum / file_items_n) if file_items_n >= 10 else min(1.0, b_file / 9500.0)
    file_order_bonus = 1.0 if b_file >= b_def else max(0.5, b_file / max(1, b_def))
    file_ret = emp_file_ret * file_order_bonus
    act_ret = (
        0.5 * (oop_act_ret_sum / oop_act_n) + 0.5 * min(1.0, act_compact / 5000.0)
        if oop_act_n > 0
        else min(1.0, act_compact / 5000.0)
    )

    # Archived ledger retention across turns (interior sweet spot around ~4000..6000 chars)
    mean_turn_ledger = (sum(prepared.ledger_lengths) / len(prepared.ledger_lengths)) if prepared.ledger_lengths else 600.0
    target_ledger = min(max(3600.0, mean_turn_ledger * 7.5), 6000.0)
    ledger_ret = min(1.0, ledger_limit / target_ledger)

    # KV epoch continuity: very small epochs (<8) thrash cache; overly long (>18) accumulate drift
    epoch_ret = min(1.0, kv_turns / 12.0)

    signal_retention = (
        0.46 * diag_ret
        + 0.16 * cov_ret
        + 0.10 * file_ret
        + 0.10 * act_ret
        + 0.12 * ledger_ret
        + 0.06 * epoch_ret
    )

    mean_res = retained_res_chars_sum / n
    mean_act = retained_act_chars_sum / n
    # Model realistic multi-step prompt size in chars (~4.5 recent steps + ledger + headroom budget)
    avg_prompt_chars = (
        2600.0
        + 4.5 * mean_res
        + 4.0 * mean_act
        + 0.12 * b_def
        + 0.03 * b_file
        + 0.03 * act_compact
        + 0.65 * ledger_limit
        + 160.0 * kv_turns
    )
    lambda_tok = 0.28
    bloat_penalty = lambda_tok * (avg_prompt_chars / 24000.0)
    utility = _clamp01(signal_retention - bloat_penalty)

    return {
        "context_utility": round(utility, 6),
        "signal_retention": round(signal_retention, 6),
        "diag_retention": round(diag_ret, 6),
        "coverage_retention": round(cov_ret, 6),
        "action_retention": round(act_ret, 6),
        "ledger_retention": round(ledger_ret, 6),
        "avg_prompt_chars": round(avg_prompt_chars, 2),
        "bloat_penalty": round(bloat_penalty, 6),
    }


def score_loop_escape_block(prepared: PreparedTraceSplit, knobs: Mapping[str, KnobNumber]) -> Dict[str, Any]:
    """Sub-score (c): self-repair survival vs duplicate-streak gas waste & retry garble risk."""
    pp_dup = float(knobs["presence_penalty_dup"])
    temp_min = float(knobs["dup_retry_min_temperature"])
    max_fail = int(knobs["telegram_max_failures"])
    max_steps = int(knobs["telegram_max_steps"])

    # Calibrated loop-break probability from presence_penalty_dup and dup_retry_min_temperature
    pp_eff = 1.0 - math.exp(-2.3 * max(0.0, pp_dup))
    temp_eff = 1.0 - math.exp(-2.8 * max(0.0, temp_min - 0.20))
    p_escape = 0.62 * pp_eff + 0.38 * temp_eff
    # Excess sampling distortion on retries if penalty or temperature are cranked to extremes
    garble_penalty = (
        0.18 * (max(0.0, pp_dup - 0.85) ** 1.45)
        + 0.22 * (max(0.0, temp_min - 0.72) ** 1.45)
    )

    turns = prepared.turns_summary
    if not turns:
        return {"loop_escape_utility": 0.5, "p_escape": round(p_escape, 4)}

    complete_turns = [t for t in turns if t.status == "complete" and t.has_named_turn_end]
    if not complete_turns:
        complete_turns = [t for t in turns if t.status == "complete"]

    survived_complete = 0
    false_abort_failures = 0
    false_abort_steps = 0
    for t in complete_turns:
        aborted_by_fail = t.max_failures >= max_fail
        aborted_by_steps = t.steps_count > max_steps
        if aborted_by_fail or aborted_by_steps:
            if aborted_by_fail:
                false_abort_failures += 1
            if aborted_by_steps:
                false_abort_steps += 1
        else:
            survived_complete += 1

    survival_rate = survived_complete / max(1, len(complete_turns))

    # Wasted steps on blocked/halted turns and duplicate streaks
    total_dup_warnings = sum(t.dup_warnings for t in turns)
    blocked_turns = [t for t in turns if t.status in ("blocked", "halted")]
    wasted_fail_gas = 0.0
    for t in blocked_turns:
        # Higher max_fail lets doomed turns burn more extra failing retries before circuit-breaking
        extra_fail_budget = max(0, max_fail - 4)
        extra_step_budget = max(0, max_steps - 45) * 0.15
        wasted_fail_gas += (1.0 - 0.65 * p_escape) * (1.0 + 0.35 * extra_fail_budget) + 0.08 * extra_step_budget

    # Normalize wasted gas per turn + unescaped duplicate warnings
    n_turns = max(1, len(turns))
    dup_waste_rate = (total_dup_warnings * (1.0 - 0.75 * p_escape)) / n_turns
    blocked_waste_rate = wasted_fail_gas / n_turns

    # Mild regularization so absurd max_steps=120 / max_fail=15 can't tie with interior values
    cap_bloat_pen = 0.05 * max(0.0, (max_fail - 6) / 9.0) + 0.04 * max(0.0, (max_steps - 50) / 70.0)

    utility = _clamp01(
        0.58 * survival_rate
        + 0.42 * p_escape
        - 0.28 * min(1.0, dup_waste_rate)
        - 0.25 * min(1.0, blocked_waste_rate)
        - garble_penalty
        - cap_bloat_pen
    )

    return {
        "loop_escape_utility": round(utility, 6),
        "survival_rate": round(survival_rate, 6),
        "false_abort_failures": false_abort_failures,
        "false_abort_steps": false_abort_steps,
        "p_escape": round(p_escape, 6),
        "garble_penalty": round(garble_penalty, 6),
        "dup_warnings_observed": total_dup_warnings,
    }


def score_memory_block(prepared: PreparedTraceSplit, knobs: Mapping[str, KnobNumber]) -> Dict[str, Any]:
    """Sub-score (d): hybrid recall NDCG@k + simplex coherence vs top-k context cost."""
    top_k = int(knobs["top_k_episode_recall"])
    w_emb = float(knobs["embedding_score_weight"])
    w_lex = float(knobs["lexical_score_weight"])
    w_rec = float(knobs["recency_bonus_weight"])
    w_sal = float(knobs["salience_bonus_multiplier"])

    scenarios = prepared.memory_scenarios
    ndcg_scores: List[float] = []
    for sc in scenarios:
        scored: List[Tuple[float, float]] = []
        for cand in sc.candidates:
            sal_adj = max(0.0, min(1.0, float(cand["salience"]))) - 0.5
            s = (
                w_emb * float(cand["emb"])
                + w_lex * float(cand["lex"])
                + w_rec * float(cand["recency"])
                + w_sal * sal_adj
            )
            scored.append((s, float(cand["relevance"])))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        k_eff = min(top_k, len(scored))
        dcg = sum((rel / math.log2(idx + 2)) for idx, (_, rel) in enumerate(scored[:k_eff]))
        ideal = sorted((float(c["relevance"]) for c in sc.candidates), reverse=True)[:k_eff]
        idcg = sum((rel / math.log2(idx + 2)) for idx, rel in enumerate(ideal))
        ndcg_scores.append((dcg / idcg) if idcg > 0 else 1.0)

    mean_ndcg = sum(ndcg_scores) / max(1, len(ndcg_scores))

    # Simplex coherence: emb + lex near 1.0, both modalities active, bonuses bounded (<0.20 combined)
    modal_sum = w_emb + w_lex
    simplex_err = abs(modal_sum - 1.0)
    balance_err = max(0.0, abs(w_emb - w_lex) - 0.20)
    bonus_excess = max(0.0, (w_rec + w_sal) - 0.14)
    simplex_coherence = _clamp01(1.0 - 0.65 * simplex_err - 0.55 * balance_err - 1.1 * bonus_excess)

    # Recall coverage vs top-k context token cost (interior peak around k = 5..8)
    coverage = 1.0 - math.exp(-top_k / 3.0)
    k_cost = 0.025 * top_k
    coverage_net = _clamp01(coverage - k_cost)

    utility = _clamp01(0.45 * mean_ndcg + 0.30 * simplex_coherence + 0.25 * coverage_net)
    return {
        "memory_ranking_utility": round(utility, 6),
        "mean_ndcg": round(mean_ndcg, 6),
        "simplex_coherence": round(simplex_coherence, 6),
        "coverage_net": round(coverage_net, 6),
    }


def evaluate_prepared_split(
    prepared: PreparedTraceSplit,
    knobs: Optional[Mapping[str, KnobNumber]] = None,
    *,
    cached_gate_metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate a complete knob configuration on a `PreparedTraceSplit`."""
    merged: Dict[str, KnobNumber] = get_all_effective_knobs()
    if knobs:
        for k, v in knobs.items():
            if k in HARNESS_KNOB_SPECS and v is not None:
                spec = HARNESS_KNOB_SPECS[k]
                lo, hi = spec["bounds"]
                if spec.get("type") == "float" or isinstance(spec["default"], float):
                    merged[k] = float(max(float(lo), min(float(hi), float(v))))
                else:
                    merged[k] = int(max(int(lo), min(int(hi), int(round(float(v))))))

    gate_m = cached_gate_metrics if cached_gate_metrics is not None else score_gate_block(prepared, merged)
    ctx_m = score_context_block(prepared, merged)
    loop_m = score_loop_escape_block(prepared, merged)
    mem_m = score_memory_block(prepared, merged)

    obj = (
        SUBSCORE_WEIGHTS["gate_score"] * float(gate_m["gate_score"])
        + SUBSCORE_WEIGHTS["context_utility"] * float(ctx_m["context_utility"])
        + SUBSCORE_WEIGHTS["loop_escape_utility"] * float(loop_m["loop_escape_utility"])
        + SUBSCORE_WEIGHTS["memory_ranking_utility"] * float(mem_m["memory_ranking_utility"])
    )
    return {
        "split": prepared.name,
        "turns": prepared.turn_count,
        "objective_score": round(_clamp01(obj), 6),
        "subscores": {
            "gate_score": gate_m["gate_score"],
            "context_utility": ctx_m["context_utility"],
            "loop_escape_utility": loop_m["loop_escape_utility"],
            "memory_ranking_utility": mem_m["memory_ranking_utility"],
        },
        "details": {
            "gate": gate_m,
            "context": ctx_m,
            "loop_escape": loop_m,
            "memory": mem_m,
        },
    }


def run_benchmark(
    trace_path: Path = DEFAULT_TRACE_PATH,
    knobs: Optional[Mapping[str, KnobNumber]] = None,
    split: str = "all",
) -> Dict[str, Any]:
    """Load trace, split chronologically, and return full benchmark summary JSON dict."""
    t0 = time.perf_counter()
    turns = load_trace_turns(trace_path)
    train_turns, holdout_turns = split_turns_chronological(turns, train_ratio=0.70)

    train_prep = prepare_trace_split("train", train_turns)
    holdout_prep = prepare_trace_split("holdout", holdout_turns)

    out: Dict[str, Any] = {
        "trace_path": str(Path(trace_path).expanduser()),
        "total_turns": len(turns),
        "split": split,
    }

    if split in ("all", "train"):
        out["train_metrics"] = evaluate_prepared_split(train_prep, knobs)
    if split in ("all", "holdout"):
        out["holdout_metrics"] = evaluate_prepared_split(holdout_prep, knobs)

    if split == "train":
        out["objective_score"] = out["train_metrics"]["objective_score"]
    elif split == "holdout":
        out["objective_score"] = out["holdout_metrics"]["objective_score"]
    else:
        all_prep = prepare_trace_split("all", turns)
        all_m = evaluate_prepared_split(all_prep, knobs)
        out["all_metrics"] = all_m
        out["objective_score"] = all_m["objective_score"]

    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
    return out


def _load_knobs_from_arg(profile_path: Optional[str]) -> Optional[Dict[str, KnobNumber]]:
    if not profile_path:
        return None
    p = Path(profile_path).expanduser()
    raw = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "knobs" in raw and isinstance(raw["knobs"], dict):
        return HarnessKnobProfile.load(p).knobs
    if isinstance(raw, dict):
        return {k: v for k, v in raw.items() if k in HARNESS_KNOB_SPECS}
    return None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SP-3 Tier-0 Offline Trace Replay Benchmark")
    p.add_argument("--trace-path", default=str(DEFAULT_TRACE_PATH), help="Path to agent_trace.jsonl")
    p.add_argument("--split", choices=("all", "train", "holdout"), default="all")
    p.add_argument("--profile", default=None, help="Optional HarnessKnobProfile JSON or knob-dict JSON")
    p.add_argument("--output-json", default=None, help="Optional path to write JSON summary")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    knobs = _load_knobs_from_arg(args.profile)
    summary = run_benchmark(Path(args.trace_path), knobs=knobs, split=args.split)
    text = json.dumps(summary, indent=2)
    if args.output_json:
        out_p = Path(args.output_json).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
