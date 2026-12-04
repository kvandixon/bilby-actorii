#!/usr/bin/env python3
"""Independent Bilby Memory & DreamingCycle v15 Benchmark Suite (Dec 2026).

Evaluates Bilby's recent fixes live against `:8080` + `:8084` + Neo4j `:7474` in
strictly isolated `bench_*` namespaces (ZERO mutations to production `'default'`):

- Track 1: 34 strictly UNSEEN multi-session tasks from LongMemEval (24 across 6 cats)
  + LoCoMo (10 across 5 cats from convs 1-2), excluding all 17 previously evaluated IDs.
- Track 2: 15 multi-hop Conflict Resolution tasks from HuggingFace `ai-hyz/MemoryAgentBench`
  (ICLR 2026 `Conflict_Resolution` split, `factconsolidation_mh_6k`).
- Track 3: 10-task Noisy-Memory A/B stress test comparing DreamingCycle OFF vs ON
  (injecting 3x duplicate clutter + 15 stale 30-day distractors per task, then applying
  Bilby's exact `DreamingCycle v15` 3-stage pipeline scoped to the isolated bench namespace).
- Plus live harness hygiene telemetry: premature-COMPLETE rate, `/* Executed */` comment
  poisoning rate, cold-boot `DreamingCycle v15` lockdown `selfTest` check.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
SRC = str(ROOT / "src")
BENCH = str(Path(__file__).resolve().parent)
if SRC not in sys.path:
    sys.path.insert(0, SRC)
if BENCH not in sys.path:
    sys.path.insert(0, BENCH)

import run_longmem_locomo_suite as lml
from actorii.classes.collections import ActorOrderedCollection
from actorii.harness import (
    _is_premature_action_promise_complete,
    bootstrap_agent_harness,
)
from actorii.harness.memory_graph import ActorMemoryGraph
from actorii.vm import ActorVM

OUT_JSON = Path(BENCH) / "MEMORY_BENCH_2026_12_03_RESULTS.json"
OUT_MD = Path(BENCH) / "MEMORY_BENCH_2026_12_03_REPORT.md"
MAB_CACHE = Path(BENCH) / "data" / "longmem" / "memory_agent_bench_cr_row0.json"

ENDPOINT_8080 = "http://127.0.0.1:8080/v1/chat/completions"
ENDPOINT_JUDGE_8083 = "http://127.0.0.1:8083/v1/chat/completions"
MODEL_NAME = "qwen3.8:latest"


def _judge_answer(
    question: str,
    gold_answer: str,
    candidate_reply: str,
    category: str,
    adversarial_trap: Optional[str] = None,
) -> Tuple[bool, str, str]:
    """Deterministic matcher first; transparent CPU `:8083` judge fallback for semantic equivalence."""
    raw_cand = str(candidate_reply or "").strip()
    # Strictly reject incomplete raw recall dumps or halted-turn traces (NEVER count as real passes!)
    if raw_cand.startswith("[ARCHIVED EPISODIC MEMORY RECALL") or "[TURN HALTED INCOMPLETE" in raw_cand:
        return False, "Incomplete turn (no COMPLETE: answer)", "deterministic"

    # Strip commas inside numbers (e.g. "$400,000" -> "$400000") before normalization so currency/numbers match cleanly
    cand_pre = re.sub(r"(?<=\d),(?=\d)", "", raw_cand)
    gold_pre = re.sub(r"(?<=\d),(?=\d)", "", str(gold_answer or ""))
    cand_norm = lml._normalize_text(cand_pre).replace("$", "").strip()
    gold_norm = lml._normalize_text(gold_pre).replace("$", "").strip()
    if not cand_norm:
        return False, "Empty reply", "deterministic"

    # Run deterministic checks from run_longmem_locomo_suite (without hitting offline :8082)
    is_abstention = category == "locomo-cat5-adversarial" or "_abs" in category
    if is_abstention:
        abstention_markers = (
            "not mentioned", "have not mentioned", "haven t mentioned", "no mention",
            "didn t", "did not", "don t", "do not", "never", "actually", "instead",
            "unanswerable", "cannot", "false premise", "wasn t", "was not",
            "rather than", "not in", "does not", "doesn t", "not enough information",
        )
        if any(m in cand_norm for m in abstention_markers):
            return True, "Detected false premise / abstention", "deterministic"
        if adversarial_trap and lml._normalize_text(adversarial_trap) in cand_norm:
            return False, f"Fell for adversarial trap ({adversarial_trap!r})", "deterministic"

    if category == "single-session-preference":
        pos_clause = re.split(r"\bthey\s+(?:might|may|would)\s+not\s+prefer\b", gold_norm)[0]
        pref_stop = {
            "the", "and", "for", "with", "that", "this", "was", "were", "have", "has", "had",
            "from", "into", "user", "would", "prefer", "responses", "response", "suggest",
            "suggestions", "recommendations", "recommendation", "provide", "providing",
            "tailored", "specifically", "specific", "their", "they", "such", "like", "also",
            "appreciate", "related", "involve", "involving", "especially", "particularly",
            "based", "previous", "experiences", "experience", "interests", "interest",
            "utilizing", "acknowledge", "build", "upon", "existing", "efforts", "can", "are",
        }
        pref_tokens = [t for t in pos_clause.split() if len(t) >= 4 and t not in pref_stop]
        if pref_tokens:
            p_hits = sum(1 for t in pref_tokens if t in cand_norm or (len(t) >= 6 and t[:5] in cand_norm))
            if p_hits >= 2 and (p_hits / len(pref_tokens) >= 0.30 or p_hits >= 3):
                return True, f"Preference rubric overlap ({p_hits}/{len(pref_tokens)})", "deterministic"

    gold_variants = [
        lml._normalize_text(re.sub(r"(?<=\d),(?=\d)", "", v)).replace("$", "").strip()
        for v in re.split(r"\(\s*or\s+|\s+or\s+|/", gold_answer, flags=re.IGNORECASE)
        if lml._normalize_text(v)
    ]
    gold_variants.insert(0, gold_norm)

    for gv in gold_variants:
        if not gv:
            continue
        if len(gv) <= 2 and gv.isdigit():
            if gv in re.findall(r"\b\d+\b", cand_norm):
                return True, f"Exact numeric match ({gv})", "deterministic"
        elif gv in cand_norm:
            return True, f"Exact gold phrase ({gv!r})", "deterministic"
        else:
            lead_num = re.match(r"^(\d+)\s+(?:days|hours|minutes|weeks|months|years|times|items|points|dollars)\b", gv)
            if lead_num and lead_num.group(1) in re.findall(r"\b\d+\b", cand_norm):
                return True, f"Numeric quantity match ({lead_num.group(1)})", "deterministic"

    stop = {
        "the", "and", "for", "with", "that", "this", "was", "were", "have", "has", "had",
        "from", "into", "user", "would", "prefer", "responses", "suggest", "assigned",
        "shift", "days", "minutes", "seconds", "not", "likely", "most", "since",
        "because", "about", "their", "them", "they", "some", "other",
    }
    cand_nospace = cand_norm.replace(" ", "")
    gold_tokens = [t for t in gold_norm.split() if len(t) >= 3 and t not in stop]
    if gold_tokens:
        hits = sum(
            1
            for t in gold_tokens
            if t in cand_norm
            or (len(t) >= 5 and t[:5] in cand_norm)
            or (len(t) >= 6 and t in cand_nospace)
        )
        if hits / len(gold_tokens) >= 0.65:
            return True, f"Token overlap {hits}/{len(gold_tokens)}", "deterministic"

    # Independent CPU judge on :8083 (0 MB GPU VRAM, already resident in RAM, thinking disabled for fast verdict)
    try:
        prompt = (
            "/no_think\n"
            "You are a strict benchmark grader. Does CANDIDATE factually contain the same answer as GOLD for QUESTION?\n"
            f"QUESTION: {question}\n"
            f"GOLD: {gold_answer}\n"
            f"CANDIDATE: {raw_cand[:600]}\n"
            "Respond with ONLY one word: PASS or FAIL."
        )
        payload = json.dumps({
            "model": "nemotron-cascade-2-30b-coder",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.0,
            "max_tokens": 64,
            "chat_template_kwargs": {"enable_thinking": False},
        }).encode("utf-8")
        req = urllib.request.Request(
            ENDPOINT_JUDGE_8083,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25.0) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        msg = data.get("choices", [{}])[0].get("message", {})
        raw_v = re.sub(r"<think>.*?</think>", "", str(msg.get("content") or ""), flags=re.DOTALL).strip().upper()
        if re.search(r"\bPASS\b", raw_v) and not re.search(r"\bFAIL\b", raw_v):
            return True, "Semantic match verified by :8083 CPU judge", "cpu_8083"
        return False, f"Judge FAIL (expected {gold_answer!r})", "cpu_8083"
    except Exception as exc:
        return False, f"Deterministic mismatch & :8083 judge error ({type(exc).__name__})", "deterministic_err"


def _load_unseen_longmem_and_locomo() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Load 24 unseen LongMemEval (4/cat) + 10 unseen LoCoMo (2/cat from convs 1-2), excluding prior 17 IDs."""
    prev_ids = set()
    prev_path = Path(BENCH) / "LONGMEM_LOCOMO_RESULTS.json"
    if prev_path.is_file():
        prev = json.loads(prev_path.read_text(encoding="utf-8"))
        for r in (prev.get("conditions", {}).get("episodic_graph_hybrid", {}).get("tasks") or []):
            prev_ids.add(str(r.get("task_id") or ""))

    # 1. LongMemEval: 4 unseen per category (skip first 2 per category already seen)
    raw_lme = json.loads(lml.LONGMEMEVAL_PATH.read_text(encoding="utf-8"))
    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for item in raw_lme:
        cat = str(item.get("question_type", "unknown"))
        tid = f"lme_{cat}_{item['question_id']}"
        if tid in prev_ids:
            continue
        by_cat.setdefault(cat, []).append(item)

    lme_tasks: List[Dict[str, Any]] = []
    for cat in sorted(by_cat.keys()):
        for item in by_cat[cat][:4]:
            sessions = []
            h_sessions = item.get("haystack_sessions") or []
            h_dates = item.get("haystack_dates") or []
            h_ids = item.get("haystack_session_ids") or []
            for idx, raw_sess in enumerate(h_sessions):
                s_date = h_dates[idx] if idx < len(h_dates) else f"Session_{idx + 1}"
                s_id = h_ids[idx] if idx < len(h_ids) else f"s_{idx + 1}"
                paired_turns = []
                cur_user = ""
                for msg in raw_sess:
                    role = msg.get("role", "")
                    content = str(msg.get("content", ""))
                    if role == "user":
                        cur_user = content
                    elif role == "assistant":
                        paired_turns.append({"user": cur_user, "reply": content})
                        cur_user = ""
                if cur_user:
                    paired_turns.append({"user": cur_user, "reply": "(noted)"})
                sessions.append({"session_id": s_id, "session_date": s_date, "turns": paired_turns})
            lme_tasks.append({
                "suite": "LongMemEval",
                "task_id": f"lme_{cat}_{item['question_id']}",
                "conversation_id": f"lme_{item['question_id']}",
                "category": cat,
                "question": str(item["question"]),
                "gold_answer": str(item["answer"]),
                "question_date": str(item.get("question_date", "")),
                "sessions": sessions,
                "adversarial_trap": None,
            })

    # 2. LoCoMo: 2 unseen per category from Conversations 1 & 2 (Conversation 0 was the prior 5-task slice!)
    loc_data = json.loads(lml.LOCOMO_PATH.read_text(encoding="utf-8"))
    cat_names = {
        1: "locomo-cat1-single-hop",
        2: "locomo-cat2-temporal",
        3: "locomo-cat3-multi-hop",
        4: "locomo-cat4-open-domain",
        5: "locomo-cat5-adversarial",
    }
    loc_tasks: List[Dict[str, Any]] = []
    cat_counts: Dict[int, int] = Counter()
    for conv_idx in (1, 2):
        conv = loc_data[conv_idx]
        conv_obj = conv.get("conversation") or {}
        sess_nums = sorted(
            int(m.group(1))
            for k in conv_obj.keys()
            if (m := re.match(r"^session_(\d+)$", k))
        )
        sessions = []
        for s_num in sess_nums:
            s_date = str(conv_obj.get(f"session_{s_num}_date_time") or f"Session_{s_num}")
            s_turns_raw = conv_obj.get(f"session_{s_num}") or []
            paired_turns = []
            for j in range(0, len(s_turns_raw), 2):
                t1 = s_turns_raw[j]
                u_str = f"{t1.get('speaker', 'SpeakerA')}: {t1.get('text', '')}"
                if j + 1 < len(s_turns_raw):
                    t2 = s_turns_raw[j + 1]
                    a_str = f"{t2.get('speaker', 'SpeakerB')}: {t2.get('text', '')}"
                else:
                    a_str = "(acknowledged)"
                paired_turns.append({"user": u_str, "reply": a_str})
            sessions.append({"session_id": f"conv{conv_idx}_s{s_num}", "session_date": s_date, "turns": paired_turns})

        for q_idx, qa in enumerate(conv.get("qa") or []):
            cat_num = int(qa.get("category") or 0)
            if cat_num not in cat_names or cat_counts[cat_num] >= 2:
                continue
            q_text = str(qa.get("question") or "").strip()
            ans_text = str(qa.get("answer") or "").strip()
            adv_text = str(qa.get("adversarial_answer") or "").strip() or None
            if not q_text or (not ans_text and not adv_text):
                continue
            if cat_num == 5 and not ans_text:
                ans_text = f"False premise / not mentioned (trap: {adv_text})"
            cat_counts[cat_num] += 1
            loc_tasks.append({
                "suite": "LoCoMo",
                "task_id": f"locomo_c{conv_idx}_cat{cat_num}_q{q_idx}",
                "conversation_id": f"locomo_conv{conv_idx}",
                "category": cat_names[cat_num],
                "question": q_text,
                "gold_answer": ans_text,
                "question_date": "",
                "sessions": sessions,
                "adversarial_trap": adv_text,
            })

    return lme_tasks, loc_tasks


def _load_mab_conflict_resolution(limit: int = 15) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Fetch official HuggingFace `ai-hyz/MemoryAgentBench` Conflict_Resolution row 0 (factconsolidation_mh_6k)."""
    if MAB_CACHE.is_file():
        row = json.loads(MAB_CACHE.read_text(encoding="utf-8"))
    else:
        url = "https://datasets-server.huggingface.co/rows?dataset=ai-hyz/MemoryAgentBench&config=default&split=Conflict_Resolution&offset=0&length=1"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
        row = data["rows"][0]["row"]
        MAB_CACHE.parent.mkdir(parents=True, exist_ok=True)
        MAB_CACHE.write_text(json.dumps(row, indent=2), encoding="utf-8")

    ctx = str(row.get("context") or "")
    fact_lines = [ln.strip() for ln in ctx.splitlines() if re.match(r"^\d+\.\s+", ln.strip())]
    # Group into sequential timestamped micro-sessions of 10 facts each so later conflicting updates supersede earlier facts
    sessions: List[Dict[str, Any]] = []
    chunk_size = 10
    for idx in range(0, len(fact_lines), chunk_size):
        s_num = (idx // chunk_size) + 1
        chunk = fact_lines[idx : idx + chunk_size]
        day = 1 + (s_num - 1) // 2
        hour = 9 if (s_num % 2 == 1) else 17
        sessions.append({
            "session_id": f"mab_cr_s{s_num:02d}",
            "session_date": f"2026-01-{day:02d} {hour:02d}:00",
            "turns": [{
                "user": "Record these updated knowledge facts (later facts override earlier conflicting facts):\n" + "\n".join(chunk),
                "reply": f"Recorded fact batch {s_num} ({len(chunk)} facts).",
            }],
        })

    qs = row.get("questions") or []
    ans_list = row.get("answers") or []
    tasks: List[Dict[str, Any]] = []
    for i in range(min(limit, len(qs), len(ans_list))):
        raw_ans = ans_list[i]
        gold = raw_ans[0] if isinstance(raw_ans, list) and raw_ans else str(raw_ans)
        tasks.append({
            "suite": "MemoryAgentBench-CR",
            "task_id": f"mab_cr_mh6k_q{i:03d}",
            "conversation_id": "mab_cr_mh6k",
            "category": "conflict-resolution-multihop",
            "question": str(qs[i]),
            "gold_answer": str(gold),
            "question_date": "2026-02-01",
            "sessions": sessions,
            "adversarial_trap": None,
        })
    return sessions, tasks


def _run_bilby_question(
    vm: ActorVM,
    harness: Any,
    sandbox_py: Any,
    question: str,
    question_date: str,
    max_steps: int = 4,
) -> Dict[str, Any]:
    """Run one live Bilby goal turn and capture reply, steps, and harness-hygiene telemetry."""
    goal_prompt = lml._build_goal_prompt(question, question_date)
    harness._fields["scratchpad"]._entries.clear()
    setattr(harness, "_kv_turn_cache", None)
    setattr(harness, "_kv_history_anchor", None)
    step_entries: List[Dict[str, Any]] = []
    def _cb(entry: Any) -> None:
        if isinstance(entry, dict):
            step_entries.append(dict(entry))
    sandbox_py.step_callbacks.append(_cb)
    t0 = time.perf_counter()
    err_str = ""
    try:
        vm.dispatch_message(harness, "runGoal", [goal_prompt, max_steps])
    except Exception as exc:
        err_str = f"{type(exc).__name__}: {exc}"
    finally:
        try:
            sandbox_py.step_callbacks.remove(_cb)
        except ValueError:
            pass
    elapsed = round(time.perf_counter() - t0, 2)
    reply = lml._extract_actorii_reply(harness)

    # Hygiene checks specifically verifying our recent patches!
    executed_comment_poison = any(
        "/* Executed" in str(e.get("action") or "") for e in step_entries
    )
    premature_complete = bool(reply and _is_premature_action_promise_complete(reply))
    used_recall_tool = any(
        "recallEpisodes" in str(e.get("action") or "") for e in step_entries
    )
    return {
        "reply": reply,
        "elapsed_s": elapsed,
        "steps": max(1, len(step_entries)),
        "used_recall_tool": used_recall_tool,
        "executed_comment_poison": executed_comment_poison,
        "premature_complete": premature_complete,
        "error": err_str,
    }


def _inject_noisy_clutter(mem_py: ActorMemoryGraph, sessions: List[Dict[str, Any]]) -> Dict[str, int]:
    """Inject realistic production memory clutter: 3x duplicate chat episodes + 15 stale 30-day distractors."""
    dups_added = 0
    # Add 3 near-duplicate copies of the first 4 filler/chatter turns with slight suffix noise (cosine > 0.94)
    sample_turns = []
    for sess in sessions[:3]:
        for t in (sess.get("turns") or [])[:2]:
            sample_turns.append((sess["session_id"], sess["session_date"], t["user"], t["reply"]))
    for idx, (sid, sdate, u, a) in enumerate(sample_turns[:4]):
        for copy_i in range(3):
            content = f"[{sdate}] Turn dup_{idx}_{copy_i} — User: {u[:800]} | Assistant: {a[:400]} (echo {copy_i})"
            embed_txt = f"User: {u[:750]} | Assistant: {a[:200]}"
            mem_py.recordEpisode(f"{sid}_dup{copy_i}", sdate, content, f"D{idx}_{copy_i}", embed_txt)
            dups_added += 1

    # Add 15 stale 30-day-old low-salience distractor episodes with plausible noisy chatter
    distractors = [
        "We talked about buying a red bicycle, booking a train to Chicago, and organizing kitchen spices.",
        "Reminder from last month: check the dentist appointment on Thursday and renew library books.",
        "Old draft note: compare three coffee grinders, check podcast schedule, and water indoor ferns.",
        "Outdated budget estimate: $450 for camping tent, $120 for hiking boots, $60 for lantern.",
        "Previous brainstorm: favorite hobbies include watercolor painting, baking sourdough, and cycling.",
        "Stale travel idea: maybe visit Seattle or Portland next spring if flight prices drop below $300.",
        "Random check-in: weather was rainy all week, fixed a squeaky door hinge, watched a documentary.",
        "Archived todo list: sort garage shelves, label storage bins, recycle old cardboard boxes.",
        "Old tech note: test HDMI cable on monitor 2, update printer firmware, clear browser downloads.",
        "Legacy meal plan: pasta primavera Monday, lentil soup Tuesday, grilled salmon Wednesday.",
        "Deprecated schedule: morning run at 6:30am, team standup at 9:15am, grocery pickup at 5pm.",
        "Expired coupon reminder: 20 percent off outdoor gear store ends on the 15th of last month.",
        "Old movie discussion: debated sci-fi classics, soundtrack composers, and cinema seat rows.",
        "Past pet note: dog park visit at 4pm, refill kibble container, wash muddy leash.",
        "Stale book club pick: read chapters 1 through 4 before Friday evening discussion.",
    ]
    stale_added = 0
    for j, txt in enumerate(distractors):
        mem_py.recordEpisode(
            f"stale_distractor_{j:02d}",
            "2025-10-01",
            f"[2025-10-01] Turn stale_{j} — User: {txt} | Assistant: Noted for later.",
            f"S{j}",
            txt,
        )
        stale_added += 1

    # Backdate the 15 stale distractors by 30 days with salience=0.25 and recall_count=0
    mem_py._run_cypher(
        """
        MATCH (e:ActorEpisode {namespace: $ns})
        WHERE e.session_id STARTS WITH 'stale_distractor_'
        SET e.created_at = timestamp() - (30 * 86400000),
            e.salience = 0.25,
            e.recall_count = 0
        """,
        {"ns": mem_py.namespace},
    )
    return {"dups_added": dups_added, "stale_added": stale_added}


def _cypher_long(
    mem_py: ActorMemoryGraph,
    statement: str,
    parameters: Optional[Dict[str, Any]] = None,
    *,
    read_only: bool = False,
    timeout: float = 20.0,
) -> Tuple[List[str], List[Dict[str, Any]]]:
    res = mem_py._run_cypher_batch(
        [{"statement": statement, "parameters": parameters or {}}],
        read_only=read_only,
        timeout=timeout,
    )
    return res[0] if res else ([], [])


def _clear_bench_namespace(mem_py: ActorMemoryGraph) -> None:
    """Clear all episodes and engrams in an isolated `bench_*` namespace with generous 20s timeout."""
    ns = mem_py.namespace
    assert ns.startswith("bench_"), f"Refusing to clear non-bench namespace: {ns}"
    _cypher_long(
        mem_py,
        "MATCH (n) WHERE n.namespace = $ns DETACH DELETE n",
        {"ns": ns},
        timeout=20.0,
    )
    mem_py._episode_rows_cache.pop(ns, None)


def _run_dreaming_v16_on_bench_namespace(mem_py: ActorMemoryGraph) -> Dict[str, Any]:
    """Execute Bilby's exact `DreamingCycle v16` 3-stage pipeline scoped to the isolated bench namespace."""
    ns = mem_py.namespace
    assert ns.startswith("bench_"), f"Refusing to run bench dreaming on non-bench namespace: {ns}"

    _, before_rows = _cypher_long(
        mem_py,
        "MATCH (e:ActorEpisode {namespace: $ns}) WHERE coalesce(e.archived, false) = false RETURN count(e) AS active",
        {"ns": ns},
        read_only=True,
        timeout=20.0,
    )
    active_before = int(before_rows[0]["active"]) if before_rows else 0

    # Stage 1: applyRecallFeedback (exact DreamingCycle v16 / MemoryMaintenancePipeline v7 Cypher)
    _cypher_long(
        mem_py,
        """
        MATCH (e:ActorEpisode {namespace: $ns})
        WHERE coalesce(e.archived, false) = false
        WITH e,
             CASE
               WHEN coalesce(e.recall_count, 0) > 0 THEN coalesce(e.salience, 0.5) + 0.08 * coalesce(e.recall_count, 0)
               ELSE coalesce(e.salience, 0.5) * 0.95
             END AS newSal
        SET e.salience = CASE WHEN newSal > 1.0 THEN 1.0 WHEN newSal < 0.05 THEN 0.05 ELSE newSal END,
            e.last_feedback_at = timestamp()
        """,
        {"ns": ns},
        timeout=20.0,
    )

    # Stage 2: dedupEpisodes(0.985) (exact DreamingCycle v16 calibrated threshold for bge-small-en-v1.5)
    _, dup_pairs = _cypher_long(
        mem_py,
        """
        MATCH (a:ActorEpisode {namespace: $ns}), (b:ActorEpisode {namespace: $ns})
        WHERE coalesce(a.archived, false) = false
          AND coalesce(b.archived, false) = false
          AND a.embedding IS NOT NULL AND b.embedding IS NOT NULL
          AND size(a.embedding) > 0 AND size(b.embedding) > 0
          AND a.episode_hash < b.episode_hash
          AND vector.similarity.cosine(a.embedding, b.embedding) > 0.985
        RETURN a.episode_hash AS aHash, b.episode_hash AS bHash
        """,
        {"ns": ns},
        read_only=True,
        timeout=20.0,
    )
    dedup_hashes = set()
    for pair in dup_pairs:
        bh = pair.get("bHash")
        ah = pair.get("aHash")
        if bh and bh not in dedup_hashes:
            _cypher_long(
                mem_py,
                """
                MATCH (b:ActorEpisode {namespace: $ns, episode_hash: $bh})
                SET b.archived = true, b.merged_into = $ah, b.last_archived_at = timestamp()
                """,
                {"ns": ns, "bh": bh, "ah": ah},
                timeout=20.0,
            )
            dedup_hashes.add(bh)

    # Stage 3: exponential decay + soft-archive < 0.25 (exact DreamingCycle v16 Cypher)
    _cypher_long(
        mem_py,
        """
        MATCH (e:ActorEpisode {namespace: $ns})
        WHERE coalesce(e.archived, false) = false
        WITH e,
             coalesce(e.salience, 0.5) * exp(-0.1 * ((timestamp() - coalesce(e.created_at, timestamp())) / 86400000.0)) AS newSal
        WHERE newSal < 0.25
        SET e.archived = true, e.last_archived_at = timestamp()
        """,
        {"ns": ns},
        timeout=20.0,
    )
    mem_py._episode_rows_cache.pop(ns, None)

    _, after_rows = _cypher_long(
        mem_py,
        """
        MATCH (e:ActorEpisode {namespace: $ns})
        RETURN sum(CASE WHEN coalesce(e.archived, false) = false THEN 1 ELSE 0 END) AS active,
               sum(CASE WHEN coalesce(e.archived, false) THEN 1 ELSE 0 END) AS archived,
               sum(CASE WHEN e.merged_into IS NOT NULL THEN 1 ELSE 0 END) AS merged,
               sum(CASE WHEN e.last_feedback_at IS NOT NULL THEN 1 ELSE 0 END) AS with_fb
        """,
        {"ns": ns},
        read_only=True,
        timeout=20.0,
    )
    st = after_rows[0] if after_rows else {}
    return {
        "active_before": active_before,
        "active_after": int(st.get("active") or 0),
        "archived_after": int(st.get("archived") or 0),
        "dedup_merged": int(st.get("merged") or 0),
        "with_feedback": int(st.get("with_fb") or 0),
    }


def _check_cold_boot_dreaming_engram() -> Dict[str, Any]:
    """Verify Bilby's persisted `DreamingCycle v16` engram cold-boots under `ACTORII_HOST_LOCKDOWN=1`."""
    prev_lock = os.environ.get("ACTORII_HOST_LOCKDOWN")
    os.environ["ACTORII_HOST_LOCKDOWN"] = "1"
    try:
        vm = ActorVM()
        mem = ActorMemoryGraph(vm, namespace="default", enable_engrams=True)
        vm.global_vars.setdefault("Actor", {})["Memory"] = mem
        mem.loadEngram("DreamingCycle")
        st = bool(vm.eval_chunk("selfTest(Actor[#DreamingCycle])!!"))
        return {"ok": st, "self_test": st}
    except Exception as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if prev_lock is None:
            os.environ.pop("ACTORII_HOST_LOCKDOWN", None)
        else:
            os.environ["ACTORII_HOST_LOCKDOWN"] = prev_lock


def main() -> int:
    os.environ["ACTORII_HOST_LOCKDOWN"] = "1"
    t_all = time.perf_counter()

    print("=== 0. COLD-BOOT CHECK: DreamingCycle v16 under ACTORII_HOST_LOCKDOWN=1 ===", flush=True)
    cold_boot = _check_cold_boot_dreaming_engram()
    print("  Cold-boot check:", cold_boot, flush=True)

    # -------------------------------------------------------------------------
    # TRACK 1: 34 strictly UNSEEN LongMemEval (24) + LoCoMo (10)
    # -------------------------------------------------------------------------
    lme_tasks, loc_tasks = _load_unseen_longmem_and_locomo()
    t1_tasks = lme_tasks + loc_tasks
    print(f"\n=== TRACK 1: {len(t1_tasks)} UNSEEN LongMemEval ({len(lme_tasks)}) + LoCoMo ({len(loc_tasks)}) ===", flush=True)

    ns_t1 = "bench_mem_eval_t1"
    vm1, h1, sb1 = bootstrap_agent_harness(
        endpoint=ENDPOINT_8080,
        model=MODEL_NAME,
        enable_engrams=True,
        memory_namespace=ns_t1,
    )
    mem1 = sb1.memory_graph
    t1_rows: List[Dict[str, Any]] = []
    last_conv = None
    base_chat: List[Dict[str, Any]] = []

    for idx, t in enumerate(t1_tasks, 1):
        cid = t["conversation_id"]
        if cid != last_conv or not base_chat:
            _clear_bench_namespace(mem1)
            lml._populate_and_compact_actorii(vm1, h1, sb1, t["sessions"], keep_turns=2)
            base_chat = [dict(x) for x in list(h1._fields.get("chatLog") or []) if isinstance(x, dict)]
            last_conv = cid
        else:
            h1._fields["chatLog"] = ActorOrderedCollection([dict(x) for x in base_chat])

        run_info = _run_bilby_question(vm1, h1, sb1, t["question"], t["question_date"], max_steps=4)
        ok, reason, judge_src = _judge_answer(
            t["question"], t["gold_answer"], run_info["reply"], t["category"], t.get("adversarial_trap")
        )
        row = {
            "suite": t["suite"],
            "task_id": t["task_id"],
            "category": t["category"],
            "question": t["question"],
            "gold_answer": t["gold_answer"],
            "candidate_reply": run_info["reply"],
            "passed": ok,
            "reason": reason,
            "judge_source": judge_src,
            **{k: run_info[k] for k in ("elapsed_s", "steps", "used_recall_tool", "executed_comment_poison", "premature_complete", "error")},
        }
        t1_rows.append(row)
        p_so_far = sum(1 for r in t1_rows if r["passed"])
        print(
            f"  [T1 {idx:02d}/{len(t1_tasks)}] [{'PASS' if ok else 'FAIL'}] {t['task_id']} ({t['category']}) "
            f"| steps={run_info['steps']} | {run_info['elapsed_s']}s | {p_so_far}/{idx} ({100*p_so_far/idx:.1f}%) [{judge_src}]",
            flush=True,
        )
    _clear_bench_namespace(mem1)

    # -------------------------------------------------------------------------
    # TRACK 2: 15 MemoryAgentBench Conflict_Resolution (ICLR 2026)
    # -------------------------------------------------------------------------
    mab_sessions, mab_tasks = _load_mab_conflict_resolution(limit=15)
    print(f"\n=== TRACK 2: {len(mab_tasks)} MemoryAgentBench Conflict_Resolution (ICLR 2026, {len(mab_sessions)} fact sessions) ===", flush=True)

    ns_t2 = "bench_mem_eval_mab_cr"
    vm2, h2, sb2 = bootstrap_agent_harness(
        endpoint=ENDPOINT_8080,
        model=MODEL_NAME,
        enable_engrams=True,
        memory_namespace=ns_t2,
    )
    mem2 = sb2.memory_graph
    _clear_bench_namespace(mem2)
    lml._populate_and_compact_actorii(vm2, h2, sb2, mab_sessions, keep_turns=2)
    mab_base_chat = [dict(x) for x in list(h2._fields.get("chatLog") or []) if isinstance(x, dict)]

    t2_rows: List[Dict[str, Any]] = []
    for idx, t in enumerate(mab_tasks, 1):
        h2._fields["chatLog"] = ActorOrderedCollection([dict(x) for x in mab_base_chat])
        run_info = _run_bilby_question(vm2, h2, sb2, t["question"], t["question_date"], max_steps=6)
        ok, reason, judge_src = _judge_answer(
            t["question"], t["gold_answer"], run_info["reply"], t["category"]
        )
        row = {
            "suite": t["suite"],
            "task_id": t["task_id"],
            "category": t["category"],
            "question": t["question"],
            "gold_answer": t["gold_answer"],
            "candidate_reply": run_info["reply"],
            "passed": ok,
            "reason": reason,
            "judge_source": judge_src,
            **{k: run_info[k] for k in ("elapsed_s", "steps", "used_recall_tool", "executed_comment_poison", "premature_complete", "error")},
        }
        t2_rows.append(row)
        p_so_far = sum(1 for r in t2_rows if r["passed"])
        print(
            f"  [T2 {idx:02d}/{len(mab_tasks)}] [{'PASS' if ok else 'FAIL'}] {t['task_id']} "
            f"| steps={run_info['steps']} | {run_info['elapsed_s']}s | {p_so_far}/{idx} ({100*p_so_far/idx:.1f}%) "
            f"| Gold={t['gold_answer']!r} Got={run_info['reply'][:65]!r}",
            flush=True,
        )
    _clear_bench_namespace(mem2)

    # -------------------------------------------------------------------------
    # TRACK 3: 10-Task Noisy-Memory DreamingCycle v16 A/B Stress Test (OFF vs ON)
    # -------------------------------------------------------------------------
    # Pick 10 diverse unseen tasks (1 from each LongMemEval category + 4 LoCoMo)
    ab_tasks: List[Dict[str, Any]] = []
    seen_ab_cats = set()
    for t in lme_tasks:
        if t["category"] not in seen_ab_cats:
            ab_tasks.append(t)
            seen_ab_cats.add(t["category"])
    ab_tasks.extend(loc_tasks[:4])

    print(f"\n=== TRACK 3: {len(ab_tasks)}-Task Noisy-Memory DreamingCycle v16 A/B (OFF vs ON) ===", flush=True)
    ns_t3 = "bench_mem_eval_dream_ab"
    vm3, h3, sb3 = bootstrap_agent_harness(
        endpoint=ENDPOINT_8080,
        model=MODEL_NAME,
        enable_engrams=True,
        memory_namespace=ns_t3,
    )
    mem3 = sb3.memory_graph
    t3_rows: List[Dict[str, Any]] = []

    for idx, t in enumerate(ab_tasks, 1):
        _clear_bench_namespace(mem3)
        lml._populate_and_compact_actorii(vm3, h3, sb3, t["sessions"], keep_turns=2)
        clutter = _inject_noisy_clutter(mem3, t["sessions"])
        snap_chat = [dict(x) for x in list(h3._fields.get("chatLog") or []) if isinstance(x, dict)]

        # Arm A: DreamingCycle OFF (cluttered Neo4j)
        h3._fields["chatLog"] = ActorOrderedCollection([dict(x) for x in snap_chat])
        run_a = _run_bilby_question(vm3, h3, sb3, t["question"], t["question_date"], max_steps=4)
        ok_a, reason_a, j_a = _judge_answer(t["question"], t["gold_answer"], run_a["reply"], t["category"], t.get("adversarial_trap"))

        # Run Bilby's exact DreamingCycle v16 stages on bench namespace!
        dream_stats = _run_dreaming_v16_on_bench_namespace(mem3)

        # Arm B: DreamingCycle ON (deduped + feedback-boosted + stale-pruned Neo4j)
        h3._fields["chatLog"] = ActorOrderedCollection([dict(x) for x in snap_chat])
        run_b = _run_bilby_question(vm3, h3, sb3, t["question"], t["question_date"], max_steps=4)
        ok_b, reason_b, j_b = _judge_answer(t["question"], t["gold_answer"], run_b["reply"], t["category"], t.get("adversarial_trap"))

        t3_rows.append({
            "task_id": t["task_id"],
            "category": t["category"],
            "clutter": clutter,
            "dream_stats": dream_stats,
            "arm_a_off": {"passed": ok_a, "reason": reason_a, "judge": j_a, **run_a},
            "arm_b_on": {"passed": ok_b, "reason": reason_b, "judge": j_b, **run_b},
        })
        print(
            f"  [T3 {idx:02d}/{len(ab_tasks)}] {t['task_id']} | OFF={'PASS' if ok_a else 'FAIL'} ({run_a['elapsed_s']}s) "
            f"-> ON={'PASS' if ok_b else 'FAIL'} ({run_b['elapsed_s']}s) "
            f"| eps {dream_stats['active_before']}->{dream_stats['active_after']} (merged={dream_stats['dedup_merged']})",
            flush=True,
        )
    _clear_bench_namespace(mem3)

    # Aggregate metrics & hygiene counters
    all_runs = t1_rows + t2_rows + [r["arm_a_off"] for r in t3_rows] + [r["arm_b_on"] for r in t3_rows]
    hygiene = {
        "total_live_turns": len(all_runs),
        "premature_complete_count": sum(1 for r in all_runs if r.get("premature_complete")),
        "executed_comment_poison_count": sum(1 for r in all_runs if r.get("executed_comment_poison")),
        "runtime_error_count": sum(1 for r in all_runs if r.get("error")),
        "multi_step_recall_turns": sum(1 for r in all_runs if r.get("used_recall_tool")),
    }

    t1_lme = [r for r in t1_rows if r["suite"] == "LongMemEval"]
    t1_loc = [r for r in t1_rows if r["suite"] == "LoCoMo"]
    summary = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "elapsed_total_s": round(time.perf_counter() - t_all, 1),
        "cold_boot_dreaming_v16": cold_boot,
        "hygiene": hygiene,
        "track1_unseen_longmem_locomo": {
            "overall": f"{sum(r['passed'] for r in t1_rows)}/{len(t1_rows)} ({100*sum(r['passed'] for r in t1_rows)/max(1,len(t1_rows)):.1f}%)",
            "longmemeval": f"{sum(r['passed'] for r in t1_lme)}/{len(t1_lme)} ({100*sum(r['passed'] for r in t1_lme)/max(1,len(t1_lme)):.1f}%)",
            "locomo": f"{sum(r['passed'] for r in t1_loc)}/{len(t1_loc)} ({100*sum(r['passed'] for r in t1_loc)/max(1,len(t1_loc)):.1f}%)",
            "by_category": {
                cat: f"{sum(r['passed'] for r in t1_rows if r['category']==cat)}/{sum(1 for r in t1_rows if r['category']==cat)}"
                for cat in sorted({r["category"] for r in t1_rows})
            },
        },
        "track2_memory_agent_bench_conflict_resolution": {
            "score": f"{sum(r['passed'] for r in t2_rows)}/{len(t2_rows)} ({100*sum(r['passed'] for r in t2_rows)/max(1,len(t2_rows)):.1f}%)",
        },
        "track3_noisy_dreaming_v16_ab": {
            "arm_a_dreaming_off": f"{sum(r['arm_a_off']['passed'] for r in t3_rows)}/{len(t3_rows)} ({100*sum(r['arm_a_off']['passed'] for r in t3_rows)/max(1,len(t3_rows)):.1f}%)",
            "arm_b_dreaming_on": f"{sum(r['arm_b_on']['passed'] for r in t3_rows)}/{len(t3_rows)} ({100*sum(r['arm_b_on']['passed'] for r in t3_rows)/max(1,len(t3_rows)):.1f}%)",
            "avg_active_before": round(sum(r["dream_stats"]["active_before"] for r in t3_rows) / max(1, len(t3_rows)), 1),
            "avg_active_after": round(sum(r["dream_stats"]["active_after"] for r in t3_rows) / max(1, len(t3_rows)), 1),
            "total_dups_merged": sum(r["dream_stats"]["dedup_merged"] for r in t3_rows),
        },
    }

    payload = {
        "summary": summary,
        "track1_rows": t1_rows,
        "track2_rows": t2_rows,
        "track3_rows": t3_rows,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    md_lines = [
        "# Bilby Independent Memory & DreamingCycle v16 Evaluation (2026-12-03)",
        "",
        f"- **Elapsed:** `{summary['elapsed_total_s']}s` | **Live Engine:** `:8080` (`Strata Inkling-2-Mini-SQ-15`) + Neo4j `:7474` + `:8084` embeddings",
        f"- **Cold-Boot `DreamingCycle v16` (`ACTORII_HOST_LOCKDOWN=1`):** `{cold_boot}`",
        f"- **Harness Hygiene Across `{hygiene['total_live_turns']}` Live Turns:** premature-`COMPLETE:` = `{hygiene['premature_complete_count']}`, `/* Executed */` poison = `{hygiene['executed_comment_poison_count']}`, runtime errors = `{hygiene['runtime_error_count']}`, multi-step `recallEpisodes` turns = `{hygiene['multi_step_recall_turns']}`",
        "",
        "## Track 1: Unseen LongMemEval + LoCoMo (34 Tasks)",
        f"- **Overall:** **{summary['track1_unseen_longmem_locomo']['overall']}**",
        f"- **LongMemEval (24 unseen):** `{summary['track1_unseen_longmem_locomo']['longmemeval']}`",
        f"- **LoCoMo (10 unseen, convs 1–2):** `{summary['track1_unseen_longmem_locomo']['locomo']}`",
        "",
        "## Track 2: MemoryAgentBench Conflict Resolution (ICLR 2026, 15 Multi-Hop Tasks)",
        f"- **Score:** **{summary['track2_memory_agent_bench_conflict_resolution']['score']}**",
        "",
        "## Track 3: Noisy-Memory DreamingCycle v16 A/B (10 Tasks, 3x Dups + 15 Stale Distractors)",
        f"- **DreamingCycle OFF:** `{summary['track3_noisy_dreaming_v16_ab']['arm_a_dreaming_off']}` (avg `{summary['track3_noisy_dreaming_v16_ab']['avg_active_before']}` active eps)",
        f"- **DreamingCycle ON:** `{summary['track3_noisy_dreaming_v16_ab']['arm_b_dreaming_on']}` (avg `{summary['track3_noisy_dreaming_v16_ab']['avg_active_after']}` active eps, `{summary['track3_noisy_dreaming_v16_ab']['total_dups_merged']}` dupes merged)",
    ]
    OUT_MD.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print("\n================ FINAL SUMMARY ================", flush=True)
    print(json.dumps(summary, indent=2), flush=True)
    print(f"Saved: {OUT_JSON} & {OUT_MD}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
