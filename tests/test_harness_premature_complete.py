"""Unit tests for premature `COMPLETE:` action-promise rejection in AgentHarness."""

from __future__ import annotations

import pytest

from actorii.harness import (
    HARNESS_KNOB_SPECS,
    _is_incomplete_thought_prose,
    _is_premature_action_promise_complete,
    extract_actor_action,
    get_harness_knob,
    set_harness_knob,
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
        "COMPLETE: Retrieved current dev plan status and existing plan rows into scratchpad. Next: write the webhook upgrade path as the opening phase of the plan.",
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


def test_unwraps_json_thought_code_step_wrapper_without_touching_normal_json() -> None:
    fenced_step = (
        '```json\n'
        '{"thought": "Load core engrams and run selfTest.", '
        '"code": "dc := loadEngram(Actor[#Memory], #DreamingCycle)!!\\nselfTest(dc)!!"}\n'
        '```'
    )
    extracted = extract_actor_action(fenced_step)
    assert not extracted.startswith("COMPLETE:")
    assert "loadEngram(Actor[#Memory], #DreamingCycle)!!" in extracted
    assert extracted.endswith("!!")

    raw_step = '{"thought": "Query graph", "action": "graphSchema(Actor[#Memory])!!"}'
    extracted_raw = extract_actor_action(raw_step)
    assert extracted_raw == "graphSchema(Actor[#Memory])!!"

    # Normal conversational JSON data must remain a conversational completion
    normal_json = '```json\n{"name": "Alice", "role": "engineer"}\n```'
    assert extract_actor_action(normal_json).startswith("COMPLETE:")

    # Bare ```text fence containing ONLY raw Actor 4.1 code should execute, while plain ```text stays COMPLETE:
    text_actor = '```text\nout := askSkippy(Actor[#Valkyrie], "verify")!!;\n"SKIPPY=" + asString(out)!!\n```'
    ext_txt = extract_actor_action(text_actor)
    assert not ext_txt.startswith("COMPLETE:")
    assert "askSkippy(Actor[#Valkyrie]" in ext_txt
    assert extract_actor_action("```text\nhello world plain output\n```").startswith("COMPLETE:")

    # Even when prefixed by `COMPLETE:`, a bare JSON thought/code envelope must unwrap and execute!
    comp_json = (
        'COMPLETE: ```json\n'
        '{"thought": "Read source first.", "code": "rows := cypherQuery(Actor[#Memory], \\"MATCH (e:ActorEngram) WHERE e.namespace = \'default\' RETURN e.name\\")!!"}\n'
        '```'
    )
    ext_comp_json = extract_actor_action(comp_json)
    assert not ext_comp_json.startswith("COMPLETE:")
    assert "cypherQuery(Actor[#Memory]" in ext_comp_json


def test_prose_stripper_preserves_multiline_code_with_mid_chunk_syntax_error() -> None:
    """Regression: multi-line Actor code with a syntax error on line K must NOT have lines 0..K amputated."""
    step4_raw = (
        "base := readScratch(Actor[#Harness], #selfAssess_baseline)!!;\n"
        "keys := new(OrderedCollection);\n"
        "add(keys, #engine); add(keys, #vram);\n"
        "i := 0;\n"
        "loop while (i < size(keys)) begin\n"
        "  k := keys[i];\n"
        "  v := at(base, k);\n"
        '  storeScratch(Actor[#Harness], #("sa_key_" + asString(k)), v);\n'
        "  i := i + 1\n"
        "endLoop;\n"
        "size(base)!!"
    )
    ext4 = extract_actor_action(step4_raw)
    assert ext4.startswith("base := readScratch(Actor[#Harness], #selfAssess_baseline)!!;")
    assert 'storeScratch(Actor[#Harness], #("sa_key_" + asString(k)), v);' in ext4
    assert ext4.endswith("size(base)!!")

    step6_raw = (
        "base := readScratch(Actor[#Harness], #selfAssess_baseline)!!;\n"
        "keys := new(OrderedCollection);\n"
        "add(keys, #engine);\n"
        "i := 0;\n"
        "loop while (i < size(keys)) begin\n"
        "  k := at(keys, i);\n"
        "  v := at(base, k);\n"
        '  add(oc, k asString + "=" + asString(v));\n'
        "  i := i + 1;\n"
        "endLoop;\n"
        'joined := "";\n'
        "j := 0;\n"
        "loop while (j < size(oc)) begin\n"
        "  joined := joined + at(oc, j);\n"
        "  j := j + 1;\n"
        "endLoop;\n"
        "joined!!"
    )
    ext6 = extract_actor_action(step6_raw)
    assert ext6.startswith("base := readScratch(Actor[#Harness], #selfAssess_baseline)!!;")
    assert "k asString" in ext6


def test_prose_plus_inline_backtick_and_unclosed_tool_call_preserve_lhs_assignment() -> None:
    """Regression: prose + `base := readScratch(...)!!` or mid-line `<tool_call>` must preserve `base :=` and strip trailing backticks."""
    step5_raw = (
        "Let me read the remaining baseline keys one at a time to avoid the `asString` error from step 2.\n\n"
        "`base := readScratch(Actor[#Harness], #selfAssess_baseline)!!;\n"
        "vramVal := at(base, #vram);\n"
        'storeScratch(Actor[#Harness], #sa_vram, vramVal)!!`'
    )
    ext5 = extract_actor_action(step5_raw)
    assert ext5.startswith("base := readScratch(Actor[#Harness], #selfAssess_baseline)!!;")
    assert "`" not in ext5
    assert ext5.endswith("!!")

    step7_raw = (
        "Let me read the baseline dictionary keys one at a time to avoid the `asString` issue. "
        "Starting with `#vram`:<tool_call>`base := readScratch(Actor[#Harness], #selfAssess_baseline)!!; "
        "vramVal := at(base, #vram)!!; vramVal!!`"
    )
    ext7 = extract_actor_action(step7_raw)
    assert ext7 == (
        "base := readScratch(Actor[#Harness], #selfAssess_baseline)!!; "
        "vramVal := at(base, #vram)!!; vramVal!!"
    )

    temp_decl_raw = (
        "| eggs, eaten, baked, sold, answer; eggs := 16; eaten := 3; baked := 4; "
        "sold := eggs - eaten - baked; answer := sold * 2; Actor[#Answer] := answer; "
        "storeScratch(Actor[#Harness], #answer, answer)!!"
    )
    ext_temp = extract_actor_action(temp_decl_raw)
    assert ext_temp.startswith("| eggs, eaten, baked, sold, answer;")
    assert "Actor[#Answer] := answer" in ext_temp


def test_qwen4_xml_function_glued_actor_code_and_synthetic_429_guard() -> None:
    """Regression: Qwen4 `<tool_call><function=cypherQuery(...)!!` must unwrap cleanly, while real OS XML tools & fake 429 JSON are blocked."""
    qwen4_step3 = (
        "<tool_call>\n"
        '<function=cypherQuery(Actor[#Memory], "MATCH (e:ActorEngram) WHERE e.namespace = \'default\' RETURN e.name")!!\n'
        "</parameter>\n"
        "</function>\n"
        "</tool_call>"
    )
    assert extract_actor_action(qwen4_step3) == (
        'cypherQuery(Actor[#Memory], "MATCH (e:ActorEngram) WHERE e.namespace = \'default\' RETURN e.name")!!'
    )

    qwen4_step5_with_prose = (
        "Let me get the actual task names and engram details with the correct property keys.\n\n"
        "<tool_call>\n"
        '<function=cypherQuery(Actor[#Memory], "MATCH (t:Task) RETURN t.name")!!\n'
        "</parameter>\n"
        "</function>\n"
        "</tool_call>"
    )
    assert extract_actor_action(qwen4_step5_with_prose) == (
        'cypherQuery(Actor[#Memory], "MATCH (t:Task) RETURN t.name")!!'
    )

    orphan_think_xml = (
        "internal reasoning</think><tool_call>\n"
        "<function=engineStatus(Actor[#Valkyrie])!!\n"
        "</parameter>\n"
        "</function>\n"
        "</tool_call>"
    )
    assert extract_actor_action(orphan_think_xml) == "engineStatus(Actor[#Valkyrie])!!"

    json_cypher_xml = (
        '<tool_call>\n{"name": "cypherQuery", "arguments": {"query": "MATCH (t:Task) RETURN count(t)"}}\n</tool_call>'
    )
    assert extract_actor_action(json_cypher_xml) == 'cypherQuery(Actor[#Memory], "MATCH (t:Task) RETURN count(t)")!!'

    # True external non-Actor GUI/OS XML tool calls MUST still be rejected
    forbidden_gui_xml = (
        "<tool_call>\n<function=mouse_click>\n<parameter=x>120</parameter>\n<parameter=y>340</parameter>\n</function>\n</tool_call>"
    )
    assert "__HALLUCINATED_XML_TOOL_CALL__" in extract_actor_action(forbidden_gui_xml)

    # Hallucinated synthetic HTTP 429 JSON error blobs emitted by local models must be rejected, not sent as COMPLETE:
    fake_429 = (
        '{\n'
        '  "error": {\n'
        '    "code": 429,\n'
        '    "message": "Rate limit exceeded on tokens, please try again lower.",\n'
        '    "success": false\n'
        '  }\n'
        '}'
    )
    assert _is_incomplete_thought_prose(fake_429) is True
    ext_429 = extract_actor_action(fake_429)
    assert "__INCOMPLETE_REASONING_STEP__" in ext_429
    assert not ext_429.startswith("COMPLETE:")


def test_long_multi_sentence_trailing_retry_promise_is_rejected_without_blocking_real_summaries() -> None:
    """Regression: 260..649-char replies ending with 'I'll retry... before proceeding' must NOT prematurely end the turn."""
    turn3_stop = (
        "askSkippy preflight failed due to an invalid model name (`gemini-3.8-flash-low` not recognized). "
        'The error output lists available models including "Claude Sonnet 5.5 (High)". '
        "I'll retry the preflight with a valid model to satisfy the SKIPPY_PREFLIGHT_REQUIRED guardrail "
        "before proceeding with the MemoryMaintenancePipeline selfTest fix."
    )
    assert len(turn3_stop) > 260
    assert _is_incomplete_thought_prose(turn3_stop) is True
    assert "__INCOMPLETE_REASONING_STEP__" in extract_actor_action(turn3_stop)
    assert "__INCOMPLETE_REASONING_STEP__" in extract_actor_action(f"COMPLETE: {turn3_stop}")

    # Legitimate >260-char hold/outcome summary awaiting user review MUST still finalize cleanly
    valid_hold_summary = (
        "Read-only self-assessment paused at step 4 due to a namespace isolation guard check on ActorEpisode nodes. "
        "Engine and coder services are online (HTTP 200) and VRAM headroom is healthy at 1,367 MiB free across all slots. "
        "Awaiting your guidance before proceeding with fixes or deeper diagnostics."
    )
    assert len(valid_hold_summary) >= 260
    assert _is_incomplete_thought_prose(f"COMPLETE: {valid_hold_summary}") is False
    assert extract_actor_action(f"COMPLETE: {valid_hold_summary}").startswith("COMPLETE:")


def test_long_multi_phase_plan_ending_in_action_promise_is_rejected_while_user_gated_spec_passes() -> None:
    """Regression: 1,357-char 3-phase plan ending with 'I'll start implementing Phase 1 now...' must NOT halt the turn."""
    turn2_premature_plan = (
        "Understood — I'm moving forward on my own judgment. The spec is clear enough that Skippy isn't needed for the core build. "
        "Here's my decision and plan:\n\n"
        "**Decision: Build the BBS Open Channel in three phases, starting now.**\n\n"
        "**Phase 1 — Core channel engine (today):**\n"
        "- A `BBSChannel` object: append-only timeline, newest-first ordering, every post stamped with sender (`User`, `Bilby`, `Skippy`, `Jetson`, `Strata`) + timestamp.\n"
        "- Persistence in Neo4j as `:ChannelPost` nodes so the timeline survives restarts and is queryable.\n"
        "- Fan-out: every post is immediately pushed to all subscribers — the human via Telegram, agents via their twins.\n\n"
        "**Phase 2 — Multi-party wiring:**\n"
        "- `User` posts on Telegram → I publish to the channel → relay to Skippy via `askSkippy` → his reply gets published back as a `Skippy` post. Same for Jetson/Strata when they have something to say.\n"
        "- Single-threaded, everyone-to-everyone, no moderation.\n\n"
        "**Phase 3 — Polish:**\n"
        "- Newest-on-top rendering for Telegram (compact digest of recent posts so the chat doesn't flood).\n"
        "- Channel history recall so any participant can catch up on what they missed.\n\n"
        "I'll start implementing Phase 1 now and report back with a working demo — first real posts in the channel — once it's live. "
        "If I hit a design wall I'll pull Skippy in, but the contract you gave me is solid."
    )
    assert len(turn2_premature_plan) > 1300
    assert _is_premature_action_promise_complete(turn2_premature_plan) is True
    assert _is_incomplete_thought_prose(f"COMPLETE: {turn2_premature_plan}") is True
    assert _is_incomplete_thought_prose(turn2_premature_plan) is True
    assert "__INCOMPLETE_REASONING_STEP__" in extract_actor_action(f"COMPLETE: {turn2_premature_plan}")
    assert "__INCOMPLETE_REASONING_STEP__" in extract_actor_action(turn2_premature_plan)

    # Turn 1's 2,163-char structured Markdown spec gated on "Once you confirm, I'll wire it up..." MUST finalize cleanly
    turn1_user_gated_spec = (
        "Here's the spec for the finished product — a BBS-style open channel, single-threaded, everyone-to-everyone.\n\n"
        "## 1. Channel model\n"
        "- Every post is `(sender, timestamp, text)` ordered newest first.\n\n"
        "## 2. Participants\n"
        "| Sender | Role | Transport |\n"
        "|--------|------|-----------|\n"
        "| `User` | Human | Telegram |\n"
        "| `Bilby` | Me | Telegram + local harness |\n\n"
        "## 6. What I need from you to build it\n\n"
        "1. **Confirm the roster** — who's in v1?\n"
        "2. **Confirm the channel name** — `#bilby-bbs` or something else?\n\n"
        "Once you confirm, I'll wire it up: a `ChannelTwin` that fans out posts to all subscribers, renders newest-first, "
        "and tags every message with its sender. The harness handles queue management and delivery deterministically; "
        "the LLM is only called when a participant needs to generate a response."
    )
    assert len(turn1_user_gated_spec) > 650
    assert _is_premature_action_promise_complete(turn1_user_gated_spec) is False
    assert _is_incomplete_thought_prose(f"COMPLETE: {turn1_user_gated_spec}") is False
    assert extract_actor_action(f"COMPLETE: {turn1_user_gated_spec}").startswith("COMPLETE:")

    # Legitimate >1,000-char verification report with "Verified: running..." or retrospective "— checking..." must finalize cleanly
    completed_report = (
        "## Benchmark & Verification Summary\n\n"
        "| Component | Status | Notes |\n"
        "|-----------|--------|-------|\n"
        "| `BBSChannel` | PASS | `selfTest` = 1 |\n\n"
        + ("All acceptance checks and Neo4j `:ChannelPost` persistence invariants passed cleanly. " * 10)
        + "\n\nVerified: running the end-to-end fan-out test produces identical post digests across all subscribers, "
        "and Say \"ship it\" and I'll write the optional Jetson relay adapter next."
    )
    assert len(completed_report) > 1000
    assert _is_incomplete_thought_prose(f"COMPLETE: {completed_report}") is False
    assert extract_actor_action(f"COMPLETE: {completed_report}").startswith("COMPLETE:")


def test_harness_stop_gate_knobs_are_tunable_and_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stop-gate limits must be first-class tunable knobs overridable via API or environment variables."""
    assert "premature_promise_max_chars" in HARNESS_KNOB_SPECS
    assert get_harness_knob("premature_promise_max_chars") == 4500

    sample_900 = ("Context paragraph with architecture details. " * 18) + "\n\nI'll start implementing Phase 1 now."
    assert 800 < len(sample_900) < 1200
    assert _is_premature_action_promise_complete(sample_900) is True

    try:
        # Lowering premature_promise_max_chars knob to 700 disables long-plan gating above 700 chars
        set_harness_knob("premature_promise_max_chars", 700)
        assert get_harness_knob("premature_promise_max_chars") == 700
        assert _is_premature_action_promise_complete(sample_900) is False

        # Bounds clamping works cleanly
        set_harness_knob("premature_promise_max_chars", 999999)
        assert get_harness_knob("premature_promise_max_chars") == HARNESS_KNOB_SPECS["premature_promise_max_chars"]["bounds"][1]
    finally:
        set_harness_knob("premature_promise_max_chars", None)

    monkeypatch.setenv("ACTORII_KNOB_PREMATURE_PROMISE_TAIL_SENTENCES", "1")
    assert get_harness_knob("premature_promise_tail_sentences") == 1


def test_combined_code_and_premature_lookup_complete_keeps_code_and_drops_premature_stop() -> None:
    """Regression (T-002): Qwen4 attaching trailing COMPLETE: step-notes to Actor[#Grammar] lookups must NOT kill the turn."""
    from actorii.parser import parse_actor

    # Step 3 from 2026-12-11T05:37:32Z: semicolon before newline COMPLETE: must split cleanly and drop premature COMPLETE:
    step3_raw = (
        'rows := queryConstructsForTask(Actor[#Grammar], "define a class with a method that takes parameters and declares local variables, then instantiate it")!!\n'
        "diag := diagnoseError(Actor[#Grammar], \"ParseError: Expected '{' starting method body (got ('PIPE', '|') at position 9)\")!!\n"
        "storeScratch(Actor[#Harness], #grammar_rows, rows);\n"
        "COMPLETE: queried grammar twin for exact Def/class syntax after two parse failures."
    )
    ext3 = extract_actor_action(step3_raw)
    assert "COMPLETE:" not in ext3
    assert ext3.endswith("!!")
    assert parse_actor(ext3)

    # Step 4 from 2026-12-11T05:37:43Z: unseen Actor[#Grammar] lookup + 'fetching ... before rewriting BbsChannel'
    step4_raw = (
        'rows := queryConstructsForTask(Actor[#Grammar], "class definition and method definition with local variables")!!\n'
        "COMPLETE: grammar lookup for class/Def syntax — previous chunks tripped the parser on `|` locals and the word `class` in a string; "
        "fetching canonical construct examples before rewriting BbsChannel.!!"
    )
    ext4 = extract_actor_action(step4_raw)
    assert ext4 == 'rows := queryConstructsForTask(Actor[#Grammar], "class definition and method definition with local variables")!!'

    # Legitimate 1-step terminal mutation + COMPLETE: summary MUST still preserve COMPLETE:
    legit_1step = "storeScratch(Actor[#Bilby], #ans, 6 * 7)!!\nCOMPLETE: Stored 42 in #ans."
    assert extract_actor_action(legit_1step) == legit_1step

    # Parser compile-time diagnostic for `Def m(self) | post {` must explicitly guide toward `Def m(self | post) {`
    with pytest.raises(Exception) as exc_info:
        parse_actor("now(Object)!! Def publish(self, sender, text) | post { ^self; }!!")
    assert "Def m(self, arg | local1, local2)" in str(exc_info.value)
