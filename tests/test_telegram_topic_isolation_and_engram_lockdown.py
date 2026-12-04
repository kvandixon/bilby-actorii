"""Regression tests for:
1. `ActorMemoryGraph.saveEngram` under `ACTORII_HOST_LOCKDOWN=1` in live `'default'` namespace.
2. `BilbyTelegramGateway` per-topic `(chat_id, thread_id)` context + scratchpad isolation.
3. Telegram hygiene commands: `/context`, `/compact [N]`, `/clearscratch`, and `/new` scratchpad flush.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest

from actorii.core import Symbol
from actorii.harness.memory_graph import ActorMemoryGraph, _compute_engram_source_sha256
from actorii.telegram_gateway import BilbyTelegramGateway
from actorii.vm import ActorVM


def test_save_engram_succeeds_under_lockdown_and_enforces_integrity_on_load(monkeypatch) -> None:
    """Verify `saveEngram` computes & passes `source_sha256` before hydration under `ACTORII_HOST_LOCKDOWN=1`."""
    monkeypatch.setenv("ACTORII_HOST_LOCKDOWN", "1")
    monkeypatch.delenv("ACTORII_BENCH_STRICT", raising=False)
    monkeypatch.setenv("ACTORII_TEST_DISABLE_EMBEDDINGS", "1")

    vm = ActorVM()
    mem = ActorMemoryGraph(vm, namespace="default", enable_engrams=True)
    assert mem._is_live_lockdown_protected_namespace() is True

    captured_writes: List[Dict[str, Any]] = []

    def _fake_cypher(stmt: str, params: Dict[str, Any] | None = None, timeout: float = 4.0) -> List[Dict[str, Any]]:
        captured_writes.append({"stmt": stmt, "params": dict(params or {})})
        return []

    monkeypatch.setattr(mem, "_run_cypher", _fake_cypher)

    engram_src = (
        "inherit(Object, #JEVRouterSkill, #(#threshold), 1, nil)!!\n"
        "now(JEVRouterSkill)!!\n"
        "Def setup(self) { self.threshold := 70; ^self; }!!\n"
        "Def selfTest(self) { setup(self); ^(self.threshold = 70); }!!\n"
        "Actor[#JEVRouterSkill] := setup(new(JEVRouterSkill))!!"
    )

    res = mem.saveEngram("JEVRouterSkill", "Route prompts via Clef-Flash confidence", engram_src)
    assert res.startswith("ENGRAM_SAVED:")
    assert vm.eval_chunk("selfTest(Actor[#JEVRouterSkill])!!") is True

    upsert_calls = [c for c in captured_writes if "MERGE (e:ActorEngram" in c["stmt"]]
    assert len(upsert_calls) == 1
    stored_params = upsert_calls[0]["params"]
    stored_src = stored_params["src"]
    stored_sha = stored_params["src_sha"]
    expected_sha = _compute_engram_source_sha256("JEVRouterSkill", "default", stored_src)
    assert stored_sha == expected_sha

    # Out-of-band missing or tampered hash on Neo4j load must STILL fail closed under lockdown!
    with pytest.raises(PermissionError, match="ENGRAM_INTEGRITY_ERROR"):
        mem._hydrate_engram_source_safely("JEVRouterSkill", stored_src, stored_sha256=None)

    tampered_src = stored_src.replace("70", "99")
    with pytest.raises(PermissionError, match="ENGRAM_INTEGRITY_ERROR"):
        mem._hydrate_engram_source_safely("JEVRouterSkill", tampered_src, stored_sha256=stored_sha)


def test_telegram_per_topic_context_isolation_and_persistence(tmp_path: Path, monkeypatch) -> None:
    """Verify separate Telegram forum topics isolate `chatLog` & `scratchpad` and survive restarts."""
    monkeypatch.setenv("ACTORII_BENCH_STRICT", "1")
    monkeypatch.setenv("ACTORII_THINKING_MODE", "medium")
    state_file = tmp_path / "telegram_gateway_state.json"

    gw = BilbyTelegramGateway(
        token="dummy",
        state_path=state_file,
        default_chat_id=8492834492,
        default_thread_id=16525,
        allowed_users={8492834492},
        api_caller=lambda *a, **k: {"ok": True, "result": []},
    )

    # Seed Topic A (thread=16525)
    gw._switch_topic_context(8492834492, 16525)
    gw.session.harness._fields["chatLog"].add(
        {"turn": 1, "user": "Design JEVRouter", "reply": "JEVRouter compiled.", "actions": []}
    )
    gw.session.harness._fields["scratchpad"].atPut(Symbol("jevState"), "active")

    # Switch to Topic B (thread=16564) -> must start clean with zero bleed from Topic A!
    gw._switch_topic_context(8492834492, 16564)
    assert gw.session.sandbox.getChatHistory(gw.session.harness) == []
    assert gw._snapshot_harness_context()["scratchpad"] == {}

    # Seed Topic B
    gw.session.harness._fields["chatLog"].add(
        {"turn": 1, "user": "How does compaction work?", "reply": "Compaction archives old turns.", "actions": []}
    )
    gw.session.harness._fields["scratchpad"].atPut(Symbol("compactionTopic"), "yes")
    gw._save_offset(100)

    # Switch back to Topic A -> Topic A's state restored intact, no Topic B bleed
    gw._switch_topic_context(8492834492, 16525)
    snap_a = gw._snapshot_harness_context()
    assert len(snap_a["chat_history"]) == 1
    assert snap_a["chat_history"][0]["user"] == "Design JEVRouter"
    assert snap_a["scratchpad"] == {"jevState": "active"}
    gw._save_offset(101)

    # Simulate restart by instantiating a brand-new gateway against the same state file
    gw2 = BilbyTelegramGateway(
        token="dummy",
        state_path=state_file,
        default_chat_id=8492834492,
        default_thread_id=16525,
        allowed_users={8492834492},
        api_caller=lambda *a, **k: {"ok": True, "result": []},
    )
    assert gw2._active_topic_key == "8492834492:16525"
    assert gw2._snapshot_harness_context()["scratchpad"] == {"jevState": "active"}

    gw2._switch_topic_context(8492834492, 16564)
    snap_b = gw2._snapshot_harness_context()
    assert len(snap_b["chat_history"]) == 1
    assert snap_b["chat_history"][0]["user"] == "How does compaction work?"
    assert snap_b["scratchpad"] == {"compactionTopic": "yes"}


def test_telegram_context_compact_clearscratch_and_new_hygiene(tmp_path: Path, monkeypatch) -> None:
    """Verify `/context`, `/compact [N]`, `/clearscratch`, and `/new` operate strictly on the active topic."""
    monkeypatch.setenv("ACTORII_BENCH_STRICT", "1")
    monkeypatch.setenv("ACTORII_THINKING_MODE", "medium")
    state_file = tmp_path / "telegram_gateway_state.json"

    gw = BilbyTelegramGateway(
        token="dummy",
        state_path=state_file,
        default_chat_id=8492834492,
        default_thread_id=16525,
        allowed_users={8492834492},
        api_caller=lambda *a, **k: {"ok": True, "result": []},
    )

    # Seed Topic B (16564) first so we can verify Topic A commands never disturb Topic B
    gw._switch_topic_context(8492834492, 16564)
    gw.session.harness._fields["chatLog"].add(
        {"turn": 1, "user": "Keep me safe", "reply": "Safe reply", "actions": []}
    )
    gw.session.harness._fields["scratchpad"].atPut(Symbol("keepKey"), "safe_val")

    # Seed Topic A (16525) with 6 turns + 3 scratchpad keys
    gw._switch_topic_context(8492834492, 16525)
    for idx in range(1, 7):
        gw.session.harness._fields["chatLog"].add(
            {"turn": idx, "user": f"Prompt {idx}", "reply": f"Reply {idx}", "actions": []}
        )
    for k in ("oldA", "oldB", "oldC"):
        gw.session.harness._fields["scratchpad"].atPut(Symbol(k), f"val_{k}")

    # 1. `/context`
    ctx_reply = gw.handle_text_command_or_goal("/context")
    assert "8492834492:16525" in ctx_reply
    assert "Active turns: **6**" in ctx_reply
    assert "Scratchpad keys: **3**" in ctx_reply
    assert "44,000" in ctx_reply

    # 2. `/compact 2` -> 6 turns become 3 (1 summary + 2 verbatim)
    cmp_reply = gw.handle_text_command_or_goal("/compact 2")
    assert "6 → **3** turn(s)" in cmp_reply
    turns_after = gw.session.sandbox.getChatHistory(gw.session.harness)
    assert len(turns_after) == 3
    assert turns_after[0]["user"] == "[COMPACTED PRIOR TURNS]"
    assert turns_after[-1]["user"] == "Prompt 6"

    # 3. `/clearscratch` -> flushes 3 scratchpad keys, retains compacted chat history
    clr_reply = gw.handle_text_command_or_goal("/clearscratch")
    assert "Cleared **3** scratchpad key(s)" in clr_reply
    assert gw._snapshot_harness_context()["scratchpad"] == {}
    assert len(gw.session.sandbox.getChatHistory(gw.session.harness)) == 3

    # 4. `/new` -> flushes both history and scratchpad in active topic
    gw.session.harness._fields["scratchpad"].atPut(Symbol("tempNote"), "drop_me")
    new_reply = gw.handle_text_command_or_goal("/new")
    assert "New session started" in new_reply
    assert "1 stale scratchpad key(s) flushed" in new_reply
    assert gw.session.sandbox.getChatHistory(gw.session.harness) == []
    assert gw._snapshot_harness_context()["scratchpad"] == {}

    # 5. Verify Topic B (16564) remained completely untouched!
    gw._switch_topic_context(8492834492, 16564)
    snap_b = gw._snapshot_harness_context()
    assert len(snap_b["chat_history"]) == 1
    assert snap_b["chat_history"][0]["user"] == "Keep me safe"
    assert snap_b["scratchpad"] == {"keepKey": "safe_val"}

    saved_json = json.loads(state_file.read_text(encoding="utf-8"))
    assert "8492834492:16525" in saved_json["topic_states"]
    assert "8492834492:16564" in saved_json["topic_states"]


def test_cypher_write_allows_episode_where_namespace_filter_while_blocking_set_tampering(monkeypatch) -> None:
    """Verify `WHERE e.namespace = 'default' ... SET e.salience = ...` is allowed while `SET e.content/namespace/episode_hash = ...` stays blocked."""
    monkeypatch.setenv("ACTORII_HOST_LOCKDOWN", "1")
    vm = ActorVM()
    mem = ActorMemoryGraph(vm, namespace="default", enable_engrams=True)

    # Allowed: read-only WHERE filter on namespace + safe metadata SET on salience/last_feedback_at/archived
    mem._guard_cypher_write(
        "MATCH (e:ActorEpisode) WHERE e.namespace = 'default' AND coalesce(e.archived, false) = false "
        "WITH e, coalesce(e.salience, 0.5) + 0.08 * coalesce(e.recall_count, 0) AS newSal "
        "SET e.salience = CASE WHEN newSal > 1.0 THEN 1.0 ELSE newSal END, e.last_feedback_at = timestamp()"
    )
    mem._guard_cypher_write(
        "MATCH (b:ActorEpisode {episode_hash: 'abc'}) WHERE b.namespace = 'default' "
        "SET b.archived = true, b.merged_into = 'def', b.last_archived_at = timestamp()"
    )

    # Blocked: mutating immutable properties inside SET or map merge
    for bad in (
        "MATCH (e:ActorEpisode) WHERE e.namespace = 'default' SET e.content = 'tampered'",
        "MATCH (e:ActorEpisode) WHERE e.namespace = 'default' SET e.archived = true, e.namespace = 'other'",
        "MATCH (e:ActorEpisode) WHERE e.namespace = 'default' SET e.episode_hash = 'fake'",
        "MATCH (e:ActorEpisode) WHERE e.namespace = 'default' SET e += {content: 'tampered'}",
        "MATCH (e:ActorEpisode) WHERE e.namespace = 'default' REMOVE e.content",
    ):
        with pytest.raises(PermissionError, match="MEMORY_SELF_PRESERVATION_GUARD"):
            mem._guard_cypher_write(bad)


def test_recall_episodes_prefers_newer_updates_and_higher_salience(monkeypatch) -> None:
    """Verify `recallEpisodes` ranks newer updates over older T1 turns and rewards DreamingCycle salience."""
    monkeypatch.setenv("ACTORII_TEST_DISABLE_EMBEDDINGS", "1")
    vm = ActorVM()
    mem = ActorMemoryGraph(vm, namespace="pytest_recall_rank", enable_engrams=True)

    fake_rows = [
        {
            "episode_hash": "h_old_t1",
            "session_id": "s1",
            "session_date": "2026-01-01",
            "turn_range": "T1",
            "content": "User: My Wells Fargo mortgage pre-approval amount is $300,000 | Assistant: Noted.",
            "embedding": [],
            "created_at": 1000,
            "salience": 0.5,
        },
        {
            "episode_hash": "h_new_update",
            "session_id": "s2",
            "session_date": "2026-02-01",
            "turn_range": "T2",
            "content": "User: My Wells Fargo mortgage pre-approval amount is $400,000 | Assistant: Updated.",
            "embedding": [],
            "created_at": 2000,
            "salience": 0.5,
        },
    ]

    def _fake_cypher(stmt: str, params=None, read_only=False, **kwargs):
        if "MATCH (ep:ActorEpisode" in stmt and "RETURN" in stmt:
            return (["episode_hash"], fake_rows)
        return ([], [])

    monkeypatch.setattr(mem, "_run_cypher", _fake_cypher)

    # With top_k=1, the newer updated episode MUST outrank the older T1 episode!
    out_update = mem.recallEpisodes("Wells Fargo mortgage pre-approval amount", top_k=1)
    assert "$400,000" in out_update
    assert "$300,000" not in out_update

    # Now test salience ranking on equal-age tie: high-salience episode beats decayed low-salience episode
    fake_rows[:] = [
        {
            "episode_hash": "h_high_sal",
            "session_id": "s_a",
            "session_date": "2026-01-10",
            "turn_range": "T1",
            "content": "User: Yoga schedule note alpha weekly | Assistant: Noted.",
            "embedding": [],
            "created_at": 1500,
            "salience": 1.0,
        },
        {
            "episode_hash": "h_low_sal",
            "session_id": "s_b",
            "session_date": "2026-01-10",
            "turn_range": "T1",
            "content": "User: Yoga schedule note beta weekly | Assistant: Noted.",
            "embedding": [],
            "created_at": 1500,
            "salience": 0.05,
        },
    ]
    mem._episode_rows_cache.clear()
    out_sal = mem.recallEpisodes("Yoga schedule weekly", top_k=1)
    assert "alpha" in out_sal
    assert "beta" not in out_sal


def test_compacted_ledger_marks_truncation_and_preserves_newest_turns_in_prompt() -> None:
    """Verify compacted ledgers flag truncated turns, warn to call recallEpisodes, and never head-truncate newest turns."""
    from actorii.harness import _COMPACTED_LEDGER_BANNER, bootstrap_agent_harness

    vm, harness, sandbox = bootstrap_agent_harness(
        endpoint="http://127.0.0.1:1/unused",
        model="fake-model",
        enable_memory_graph=False,
        enable_engrams=False,
    )
    chat_log = harness._fields["chatLog"]
    # Add 14 turns (> 2400 chars total when compacted) where turn 12 is >220 chars and contains the newest update!
    for i in range(1, 13):
        if i == 1:
            u_text = "Early turn: my mortgage pre-approval is $350,000. " + ("padding " * 25)
        elif i == 12:
            u_text = ("Longer later turn intro " * 11) + "UPDATED_NEWEST_FACT_$400000"
        else:
            u_text = f"Middle turn {i}: routine discussion about topic {i}. " + ("filler " * 22)
        chat_log.add({"turn": i, "session_id": f"s{i}", "session_date": f"2026-01-{i:02d}", "user": u_text, "reply": f"Reply {i}"})
    chat_log.add({"turn": 13, "session_id": "s13", "session_date": "2026-01-13", "user": "Recent 1", "reply": "Ok 1"})
    chat_log.add({"turn": 14, "session_id": "s14", "session_date": "2026-01-14", "user": "Recent 2", "reply": "Ok 2"})

    sandbox.compactChatHistory(harness, keep_turns=2)
    # Re-compact once more to confirm banner is NOT duplicated
    chat_log = harness._fields["chatLog"]
    chat_log.add({"turn": 15, "session_id": "s15", "session_date": "2026-01-15", "user": "Recent 3", "reply": "Ok 3"})
    sandbox.compactChatHistory(harness, keep_turns=2)

    turns = sandbox.getChatHistory(harness)
    compacted_reply = turns[0]["reply"]
    assert compacted_reply.startswith(_COMPACTED_LEDGER_BANNER)
    assert compacted_reply.count(_COMPACTED_LEDGER_BANNER) == 1
    assert "chars in Neo4j]" in compacted_reply
    assert "T12 (s12):" in compacted_reply
    assert len(compacted_reply) > 1700

    # Verify prompt serialization preserves T12 (does NOT head-truncate at 1600 chars!)
    harness._fields["goal"] = "Check my latest mortgage update"
    llm_ref = vm.global_vars["Actor"]["LLM"]
    llm_bridge = getattr(llm_ref, "_target", llm_ref)
    msgs = llm_bridge._build_append_only_messages(harness, sandbox)
    compacted_assistant_msgs = [
        m["content"]
        for i, m in enumerate(msgs)
        if m["role"] == "assistant" and i > 0 and msgs[i - 1]["content"] == "[COMPACTED PRIOR TURNS]"
    ]
    assert len(compacted_assistant_msgs) == 1
    rendered = compacted_assistant_msgs[0]
    assert "recallEpisodes" in rendered
    assert "T12 (s12):" in rendered
    assert "chars in Neo4j]" in rendered


def test_format_scratchpad_bounds_huge_values_without_mutating_stored_values() -> None:
    """Verify formatScratchpad caps per-value and total prompt size while preserving full values for readScratch."""
    from actorii.harness import bootstrap_agent_harness

    vm, harness, sandbox = bootstrap_agent_harness(
        endpoint="http://127.0.0.1:1/unused",
        model="fake-model",
        enable_memory_graph=False,
        enable_engrams=False,
    )
    for i in range(10):
        huge = f"VAL_{i}_" + ("X" * 20000)
        harness._fields["scratchpad"].atPut(Symbol(f"k{i}"), huge)

    formatted = sandbox.formatScratchpad(harness)
    assert len(formatted) <= 2600
    assert "k9" in formatted
    assert "readScratch(Actor[#Harness], #k9)" in formatted
    assert "_omitted_older_keys" in formatted

    # Full unclipped value must still be returned by readScratch in Actor 4.1
    full_val = vm.eval_chunk("readScratch(Actor[#Harness], #k0)!!")
    assert len(full_val) == len("VAL_0_") + 20000
    assert full_val.startswith("VAL_0_XXX")


def test_llm_context_overflow_auto_trims_and_surfaces_real_http_errors(monkeypatch) -> None:
    """Verify HTTP 400 context overflow auto-trims once and persistent HTTP errors never fake 'Goal processed'."""
    from actorii.harness import ValkyrieLLMClient, bootstrap_agent_harness

    vm, harness, sandbox = bootstrap_agent_harness(
        endpoint="http://127.0.0.1:8080/v1/chat/completions",
        model="qwen4-35b-a3b:latest",
        enable_memory_graph=False,
        enable_engrams=False,
    )
    harness._fields["goal"] = "Run self review"
    harness._fields["stepCount"] = 3
    harness._fields["stepLog"].add({"step": 1, "action": "x := 1!!", "status": "ok", "result": "A" * 8000, "gas_used": 2})
    harness._fields["stepLog"].add({"step": 2, "action": "y := 2!!", "status": "ok", "result": "B" * 8000, "gas_used": 2})

    calls = []

    def _fail_once_then_ok(self, msgs, **kwargs):
        calls.append(msgs)
        if len(calls) == 1:
            raise RuntimeError("HTTP Error 400: request (74153 tokens) exceeds the available context size (65536 tokens)")
        self.last_call_stats = {"prompt_tokens": 900, "completion_tokens": 12, "latency_ms": 42.0, "message_count": len(msgs)}
        return "COMPLETE: Recovered cleanly after trim."

    monkeypatch.setattr(ValkyrieLLMClient, "complete_messages", _fail_once_then_ok)
    llm_ref = vm.global_vars["Actor"]["LLM"]
    llm_bridge = getattr(llm_ref, "_target", llm_ref)
    out_ok = llm_bridge.complete("GOAL: Run self review", harness)
    assert out_ok == "COMPLETE: Recovered cleanly after trim."
    assert len(calls) == 2
    assert len(calls[1]) < len(calls[0]) or sum(len(m["content"]) for m in calls[1]) < sum(len(m["content"]) for m in calls[0])

    # Persistent HTTP 500 must surface honest error, NEVER fake 'COMPLETE: Goal processed (...)'
    def _always_500(self, msgs, **kwargs):
        raise RuntimeError("HTTP Error 500: Internal Server Error")

    monkeypatch.setattr(ValkyrieLLMClient, "complete_messages", _always_500)
    out_err = llm_bridge.complete("GOAL: Run self review", harness)
    assert "LLM Error at Step 3" in out_err
    assert "Goal processed" not in out_err
