"""Unit tests for premature `COMPLETE:` action-promise rejection in AgentHarness."""

from __future__ import annotations

import pytest

from actorii.harness import (
    _is_incomplete_thought_prose,
    _is_premature_action_promise_complete,
    extract_actor_action,
)


@pytest.mark.parametrize(
    "premature",
    [
        "COMPLETE: Let me check the reference implementation first.",
        "COMPLETE: Reading the reference implementation now.",
        "COMPLETE: Checking the logs right now.",
        "COMPLETE: Implementing JEVRouter now.",
        "COMPLETE: Need Skippy's details on the local JEV model before I can implement. Let me ask him.",
        "COMPLETE: Let me inspect specialist_kanban_team.py first.",
        "COMPLETE: I'll check the logs right now.",
        "COMPLETE: I'm going to read judge.py first.",
        "COMPLETE: Let's inspect the service status.",
        '/* Executed 1 step(s): recallEpisodes(Actor[#Memory], "jev queue harness kanban", 8) */\nCOMPLETE: 1 step only — I\'ll need to inspect the graph before acting. (See bytecode below.)',
        "COMPLETE: I need to inspect the graph first.",
        "COMPLETE: Running the command below.",
        "COMPLETE: Round 3 step 1 — inspecting live MemoryMaintenancePipeline source before polishing.",
    ],
)
def test_premature_action_promise_complete_is_rejected(premature: str) -> None:
    assert _is_incomplete_thought_prose(premature) is True
    extracted = extract_actor_action(premature)
    assert "__INCOMPLETE_REASONING_STEP__" in extracted
    assert not extracted.startswith("COMPLETE:")


@pytest.mark.parametrize(
    "valid_complete",
    [
        "COMPLETE: Let me know if you want me to implement that next.",
        "COMPLETE: Done! If you want, I can persist this as an :ActorEngram next.",
        "COMPLETE: Understood — I'll treat that context as not-in-play.",
        "COMPLETE: Should I check the reference implementation first?",
        "COMPLETE: All 18 tests passed and the service is healthy.",
        "COMPLETE: I read the file and it says 42.",
        "COMPLETE: I run on valkyrie.",
        "COMPLETE: Checking done — game is ready.",
        "COMPLETE: " + ("Verified end-to-end details. " * 15) + "Let me check one more note later.",
    ],
)
def test_legitimate_complete_replies_are_preserved(valid_complete: str) -> None:
    assert _is_incomplete_thought_prose(valid_complete) is False
    extracted = extract_actor_action(valid_complete)
    assert extracted.startswith("COMPLETE:")
    assert "__INCOMPLETE_REASONING_STEP__" not in extracted


def test_premature_helper_ignores_empty_and_questions() -> None:
    assert _is_premature_action_promise_complete("") is False
    assert _is_premature_action_promise_complete("Want me to check the logs?") is False


def test_strips_hallucinated_executed_comment_before_code_and_never_injects_in_history() -> None:
    from actorii.harness import bootstrap_agent_harness
    from actorii.vm import ActorVM

    raw = '/* Executed 1 step(s): graphSchema(Actor[#Memory]) */\ngraphSchema(Actor[#Memory])!!'
    assert extract_actor_action(raw) == "graphSchema(Actor[#Memory])!!"

    vm, harness, sandbox = bootstrap_agent_harness(ActorVM(), enable_memory_graph=False, enable_engrams=False)
    harness._fields["chatLog"].add(
        {
            "turn": 1,
            "user": "Where were we?",
            "reply": "Working on JEVRouter.",
            "actions": ['recallEpisodes(Actor[#Memory], "jev", 6)!!'],
        }
    )
    harness._fields["goal"] = "Add kanban visibility."
    llm_ref = vm.global_vars["Actor"]["LLM"]
    llm_bridge = getattr(llm_ref, "_target", llm_ref)
    msgs = llm_bridge._build_append_only_messages(harness, sandbox)
    assistant_msgs = [m["content"] for m in msgs if m.get("role") == "assistant"]
    assert assistant_msgs == ["COMPLETE: Working on JEVRouter."]
    assert all("/* Executed" not in c for c in assistant_msgs)
