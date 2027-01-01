"""Unit tests for `HarnessKnobProfile`, SP-3 replay benchmark, SP-5 optimizer, and SP-6 calibrator."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any, Dict, List

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_SCRIPTS = _ROOT / "scripts"
_SRC = _ROOT / "src"
for _p in (str(_SRC), str(_SCRIPTS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from actorii.harness import extract_actor_action  # noqa: E402
from actorii.harness.knobs import (  # noqa: E402
    HARNESS_KNOB_SPECS,
    HarnessKnobProfile,
    get_all_effective_knobs,
    get_harness_knob,
    load_active_profile_knobs,
    reset_harness_knobs,
    set_harness_knob,
    temporary_knob_overrides,
)
import calibrate_model_knobs as cal  # noqa: E402
import knob_replay_bench as krb  # noqa: E402
import optimize_harness_knobs as opt  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_knobs_after_test():
    reset_harness_knobs()
    yield
    reset_harness_knobs()


def _write_synthetic_trace(path: Path) -> Path:
    """Create a chronological 10-turn synthetic trace covering all 4 replay sub-scores."""
    events: List[Dict[str, Any]] = []
    long_diag_res = ("header log line\n" * 140) + "ERROR: exitCode=1 traceback line 99\nSummary: failed 2 checks\n"
    long_file_res = ("def helper(x):\n    return x + 1\n" * 240) + "FINAL_CHECK: passed 42 assertions\n"
    long_action = "x := " + ("1 + " * 1800) + "0!!"

    for i in range(1, 11):
        tid = f"turn-synth-{i:03d}"
        ts = f"2026-12-10T00:{i:02d}:00+00:00"
        events.append({"ts": ts, "event": "turn_start", "turn_id": tid, "surface": "telegram", "goal": f"Task {i}"})

        if i in (2, 8):
            # Premature action promise (> 650 chars so old 650-char threshold misses it)
            prem = (
                "COMPLETE: "
                + ("Analysis of the current module state completed. " * 22)
                + "Let me inspect the remaining config file now."
            )
            events.append({"ts": ts, "event": "llm_call", "turn_id": tid, "step": 1, "raw_reply": prem})
        elif i in (3, 9):
            # Combined grammar lookup + premature COMPLETE note
            comb = 'queryConstructsForTask(Actor[#Grammar], "loop")!!\nCOMPLETE: Queried grammar twin before rewriting.'
            events.append({"ts": ts, "event": "llm_call", "turn_id": tid, "step": 1, "raw_reply": comb})
        elif i == 4:
            # Legitimate user-gated completion (must NOT trigger false positive)
            events.append(
                {
                    "ts": ts,
                    "event": "llm_call",
                    "turn_id": tid,
                    "step": 1,
                    "raw_reply": "COMPLETE: Diagnostics look clean. Let me know if you want me to deploy it.",
                }
            )
        else:
            events.append(
                {
                    "ts": ts,
                    "event": "llm_call",
                    "turn_id": tid,
                    "step": 1,
                    "raw_reply": 'recallEpisodes(Actor[#Memory], "harness knob calibration", 5)!!',
                }
            )

        # Step executions covering context budgets, duplicate warnings, and self-repair
        if i == 5:
            # Self-repaired turn reaching 3 failures before succeeding
            for f_idx in (1, 2, 3):
                events.append(
                    {
                        "ts": ts,
                        "event": "step_exec",
                        "turn_id": tid,
                        "step": f_idx,
                        "status": "error",
                        "failures": f_idx,
                        "action": "brokenStep()!!",
                        "error": f"DuplicateStepWarning: repeated step #{f_idx}",
                    }
                )
            events.append(
                {
                    "ts": ts,
                    "event": "step_exec",
                    "turn_id": tid,
                    "step": 4,
                    "status": "ok",
                    "failures": 3,
                    "action": 'readFile(Actor[#Host], "src/main.py")!!',
                    "result": long_file_res,
                }
            )
            events.append(
                {
                    "ts": ts,
                    "event": "turn_end",
                    "turn_id": tid,
                    "status": "complete",
                    "steps": 4,
                    "reply": "Recovered and verified.",
                }
            )
        elif i == 6:
            # Blocked turn after 6 failures
            for f_idx in range(1, 7):
                events.append(
                    {
                        "ts": ts,
                        "event": "step_exec",
                        "turn_id": tid,
                        "step": f_idx,
                        "status": "error",
                        "failures": f_idx,
                        "action": "stuckStep()!!",
                        "error": "DuplicateStepWarning: identical error",
                    }
                )
            events.append(
                {
                    "ts": ts,
                    "event": "turn_end",
                    "turn_id": tid,
                    "status": "blocked",
                    "steps": 6,
                    "reply": "Blocked.",
                }
            )
        else:
            events.append(
                {
                    "ts": ts,
                    "event": "step_exec",
                    "turn_id": tid,
                    "step": 1,
                    "status": "ok",
                    "failures": 0,
                    "action": long_action if i == 1 else 'recallEpisodes(Actor[#Memory], "gpu vram headroom", 5)!!',
                    "result": long_diag_res if i in (1, 7, 10) else "OK: 42 items checked",
                }
            )
            events.append(
                {
                    "ts": ts,
                    "event": "step_exec",
                    "turn_id": tid,
                    "step": 2,
                    "status": "ok",
                    "failures": 0,
                    "action": 'readFile(Actor[#Host], "README.md")!!',
                    "result": long_file_res if i in (4, 9) else "Short file contents.",
                }
            )
            events.append(
                {
                    "ts": ts,
                    "event": "turn_end",
                    "turn_id": tid,
                    "status": "complete",
                    "steps": 2,
                    "reply": f"Completed task {i}.",
                }
            )

    path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    return path


def test_harness_knob_profile_save_load_and_clamping(tmp_path: Path) -> None:
    prof_path = tmp_path / "profiles" / "test_model.json"
    prof = HarnessKnobProfile(
        model_slug="Qwen4-35B-A3B",
        profile_id="trial-1",
        updated_at="2026-12-11T00:00:00Z",
        score_summary={"objective_score": 0.91},
        knobs={
            "premature_promise_max_chars": 999999,  # above upper int bound 12000
            "telegram_max_failures": -5,  # below lower int bound 2
            "presence_penalty_dup": 99.5,  # above upper float bound 2.0
            "recency_bonus_weight": -1.2,  # below lower float bound 0.0
            "top_k_episode_recall": 7.6,  # float passed to int knob -> rounded to 8
        },
    )
    assert prof.knobs["premature_promise_max_chars"] == HARNESS_KNOB_SPECS["premature_promise_max_chars"]["bounds"][1]
    assert prof.knobs["telegram_max_failures"] == HARNESS_KNOB_SPECS["telegram_max_failures"]["bounds"][0]
    assert prof.knobs["presence_penalty_dup"] == pytest.approx(2.0)
    assert prof.knobs["recency_bonus_weight"] == pytest.approx(0.0)
    assert prof.knobs["top_k_episode_recall"] == 8
    assert isinstance(prof.knobs["top_k_episode_recall"], int)

    saved = prof.save(prof_path)
    assert saved.is_file()
    loaded = HarnessKnobProfile.load(saved)
    assert loaded.model_slug == "Qwen4-35B-A3B"
    assert loaded.profile_id == "trial-1"
    assert loaded.score_summary == {"objective_score": 0.91}
    assert loaded.knobs == prof.knobs


def test_bounds_clamping_for_all_int_and_float_knobs() -> None:
    for name, spec in HARNESS_KNOB_SPECS.items():
        lo, hi = spec["bounds"]
        is_float = spec.get("type") == "float" or isinstance(spec["default"], float)

        set_harness_knob(name, -1_000_000)
        low_val = get_harness_knob(name)
        set_harness_knob(name, 1_000_000)
        high_val = get_harness_knob(name)

        if is_float:
            assert isinstance(low_val, float)
            assert isinstance(high_val, float)
            assert low_val == pytest.approx(float(lo))
            assert high_val == pytest.approx(float(hi))
        else:
            assert isinstance(low_val, int) and not isinstance(low_val, bool)
            assert isinstance(high_val, int) and not isinstance(high_val, bool)
            assert low_val == int(lo)
            assert high_val == int(hi)
    reset_harness_knobs()
    defaults = get_all_effective_knobs()
    assert len(defaults) == len(HARNESS_KNOB_SPECS)


def test_temporary_knob_overrides_restores_state_and_drives_harness() -> None:
    set_harness_knob("telegram_max_failures", 9)
    mid_reply = "COMPLETE: " + ("Summary ok. " * 100) + "Let me check the logs now."
    assert "__INCOMPLETE_REASONING_STEP__" in extract_actor_action(mid_reply)

    with temporary_knob_overrides(
        {
            "premature_promise_max_chars": 700,
            "telegram_max_failures": 4,
            "presence_penalty_dup": 1.25,
        }
    ) as eff:
        assert eff["premature_promise_max_chars"] == 700
        assert eff["telegram_max_failures"] == 4
        assert eff["presence_penalty_dup"] == pytest.approx(1.25)
        assert "__INCOMPLETE_REASONING_STEP__" not in extract_actor_action(mid_reply)

    assert get_harness_knob("telegram_max_failures") == 9
    assert get_harness_knob("premature_promise_max_chars") == HARNESS_KNOB_SPECS["premature_promise_max_chars"]["default"]
    assert "__INCOMPLETE_REASONING_STEP__" in extract_actor_action(mid_reply)

    with pytest.raises(RuntimeError):
        with temporary_knob_overrides({"telegram_max_failures": 3}):
            assert get_harness_knob("telegram_max_failures") == 3
            raise RuntimeError("boom")
    assert get_harness_knob("telegram_max_failures") == 9


def test_actorii_knob_profile_env_loading_and_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prof_path = tmp_path / "active_profile.json"
    HarnessKnobProfile(
        model_slug="env-test",
        knobs={"telegram_max_steps": 66, "presence_penalty_dup": 0.77},
    ).save(prof_path)

    monkeypatch.setenv("ACTORII_KNOB_PROFILE", str(prof_path))
    loaded = load_active_profile_knobs()
    assert loaded["telegram_max_steps"] == 66
    assert get_harness_knob("telegram_max_steps") == 66
    assert get_harness_knob("presence_penalty_dup") == pytest.approx(0.77)

    # Env var overrides active JSON profile
    monkeypatch.setenv("ACTORII_KNOB_TELEGRAM_MAX_STEPS", "72")
    assert get_harness_knob("telegram_max_steps") == 72

    # Explicit runtime override beats env var and JSON profile
    set_harness_knob("telegram_max_steps", 51)
    assert get_harness_knob("telegram_max_steps") == 51
    set_harness_knob("telegram_max_steps", None)

    # Updating the JSON profile with a newer mtime invalidates cache
    monkeypatch.delenv("ACTORII_KNOB_TELEGRAM_MAX_STEPS")
    HarnessKnobProfile(model_slug="env-test", knobs={"telegram_max_steps": 88}).save(prof_path)
    future_ns = time.time_ns() + 2_000_000_000
    os.utime(prof_path, ns=(future_ns, future_ns))
    assert get_harness_knob("telegram_max_steps") == 88

    # ACTORII_KNOB_PROFILE=none disables profile loading
    monkeypatch.setenv("ACTORII_KNOB_PROFILE", "none")
    assert load_active_profile_knobs() == {}
    assert get_harness_knob("telegram_max_steps") == HARNESS_KNOB_SPECS["telegram_max_steps"]["default"]


def test_knob_replay_bench_synthetic_splits_and_tradeoffs(tmp_path: Path) -> None:
    trace_p = _write_synthetic_trace(tmp_path / "synth_trace.jsonl")

    res_all = krb.run_benchmark(trace_p, split="all")
    assert res_all["total_turns"] == 10
    assert res_all["train_metrics"]["turns"] == 7
    assert res_all["holdout_metrics"]["turns"] == 3
    assert 0.0 <= res_all["objective_score"] <= 1.0
    for sub_val in res_all["train_metrics"]["subscores"].values():
        assert 0.0 <= sub_val <= 1.0

    res_train = krb.run_benchmark(trace_p, split="train")
    res_hold = krb.run_benchmark(trace_p, split="holdout")
    assert res_train["objective_score"] == res_all["train_metrics"]["objective_score"]
    assert res_hold["objective_score"] == res_all["holdout_metrics"]["objective_score"]

    # Extreme starved/brittle configuration should score worse than well-calibrated defaults
    starved = {
        "premature_promise_max_chars": 650,
        "strip_premature_combined_complete": 0,
        "max_res_chars_default": 1000,
        "max_res_chars_file": 2000,
        "compacted_ledger_limit": 1200,
        "presence_penalty_dup": 0.0,
        "dup_retry_min_temperature": 0.2,
        "telegram_max_failures": 2,
        "top_k_episode_recall": 1,
        "embedding_score_weight": 1.0,
        "lexical_score_weight": 0.0,
    }
    res_starved = krb.run_benchmark(trace_p, knobs=starved, split="all")
    assert res_starved["objective_score"] < res_all["objective_score"]
    assert res_starved["train_metrics"]["details"]["loop_escape"]["false_abort_failures"] >= 1


def test_knob_replay_bench_sample_real_trace_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    real_trace = Path("/home/skippy/.actorii/logs/agent_trace.jsonl")
    if not real_trace.is_file():
        pytest.skip("Real agent_trace.jsonl not present on host")
    lines = real_trace.read_text(encoding="utf-8", errors="replace").splitlines()
    sample_lines = lines[:200] + lines[-150:]
    sample_p = tmp_path / "sample_real_trace.jsonl"
    sample_p.write_text("\n".join(sample_lines) + "\n", encoding="utf-8")

    rc = krb.main(["--trace-path", str(sample_p), "--split", "all"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["total_turns"] >= 4
    assert "train_metrics" in out
    assert "holdout_metrics" in out
    assert 0.0 <= out["objective_score"] <= 1.0
    assert out["elapsed_ms"] >= 0.0


def test_optimize_harness_knobs_improves_degraded_baseline_and_handles_system1(tmp_path: Path) -> None:
    trace_p = _write_synthetic_trace(tmp_path / "synth_trace.jsonl")
    degraded = {
        "premature_promise_max_chars": 650,
        "strip_premature_combined_complete": 0,
        "max_res_chars_default": 1000,
        "max_res_chars_file": 2000,
        "step_action_compact_chars": 1500,
        "compacted_ledger_limit": 1200,
        "presence_penalty_dup": 0.0,
        "dup_retry_min_temperature": 0.2,
        "telegram_max_failures": 2,
        "top_k_episode_recall": 1,
        "embedding_score_weight": 0.1,
        "lexical_score_weight": 0.1,
    }
    res = opt.optimize_harness_knobs(
        trace_p,
        initial_knobs=degraded,
        model_slug="synth-model",
        seed=7,
        lhs_samples=8,
        rounds=1,
        system1_check=True,
        system1_url="http://127.0.0.1:1",  # unreachable port -> graceful non-fatal metadata
    )
    assert res["train_metrics"]["objective_score"] > res["baseline_train_metrics"]["objective_score"]
    assert res["holdout_metrics"]["objective_score"] >= res["baseline_holdout_metrics"]["objective_score"]
    assert res["holdout_gate_passed"] is True
    assert res["system1_check"]["tags_reachable"] is False
    assert res["system1_check"]["systemone_reachable"] is False

    ledger_p = tmp_path / "KNOB_LEDGER.jsonl"
    entry1 = opt.append_knob_ledger(
        ledger_p,
        subproject="SP-5",
        model_target="synth-model",
        knobs=res["profile"]["knobs"],
        train_metrics=res["train_metrics"],
        holdout_metrics=res["holdout_metrics"],
        baseline_holdout_score=res["baseline_holdout_metrics"]["objective_score"],
        status="promoted",
    )
    entry2 = opt.append_knob_ledger(
        ledger_p,
        subproject="SP-5",
        model_target="synth-model",
        knobs=res["profile"]["knobs"],
        train_metrics=res["train_metrics"],
        holdout_metrics=res["holdout_metrics"],
        baseline_holdout_score=res["baseline_holdout_metrics"]["objective_score"],
        status="promoted",
    )
    assert entry1["trial_id"] == "T-000"
    assert entry2["trial_id"] == "T-001"
    assert len(ledger_p.read_text(encoding="utf-8").splitlines()) == 2


def test_calibrate_model_knobs_queries_models_and_activates(tmp_path: Path) -> None:
    trace_p = _write_synthetic_trace(tmp_path / "synth_trace.jsonl")

    class _MockModelsHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            payload = json.dumps({"object": "list", "data": [{"id": "Qwen4-35B-A3B:IQ4_XS"}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), _MockModelsHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        profiles_dir = tmp_path / "knob_profiles"
        active_path = tmp_path / "active_knob_profile.json"
        res = cal.calibrate_model_knobs(
            endpoint=f"http://127.0.0.1:{port}/v1/models",
            trace_path=trace_p,
            profiles_dir=profiles_dir,
            active_profile_path=active_path,
            activate=True,
            lhs_samples=6,
            rounds=1,
        )
        assert res["model_slug"] == "Qwen4-35B-A3B:IQ4_XS"
        assert res["sanitized_slug"] == "Qwen4-35B-A3B_IQ4_XS"
        assert res["gate_passed"] is True
        assert res["activated"] is True

        v_path = profiles_dir / "Qwen4-35B-A3B_IQ4_XS.json"
        assert v_path.is_file()
        assert active_path.is_file()
        loaded_active = HarnessKnobProfile.load(active_path)
        assert loaded_active.model_slug == "Qwen4-35B-A3B:IQ4_XS"
    finally:
        server.shutdown()
        server.server_close()


def test_sp7_live_objective_scoring_rewards_accuracy_and_speed() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "sweep_thinking_knobs_live",
        Path(__file__).resolve().parents[1] / "scripts" / "sweep_thinking_knobs_live.py",
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    c0 = mod.compute_live_objective(pass_rate=0.50, mean_elapsed_s=36.0, mean_steps=2.5)
    c1 = mod.compute_live_objective(pass_rate=0.75, mean_elapsed_s=9.5, mean_steps=2.75)
    assert c1 > c0
    assert 0.0 <= c0 <= 1.0 and 0.0 <= c1 <= 1.0


def test_telegram_gateway_queues_concurrent_updates_instead_of_dropping(tmp_path: Path) -> None:
    import threading
    import time
    from actorii.telegram_gateway import BilbyTelegramGateway

    executed: list[tuple[int, str]] = []
    gate = threading.Event()

    class DummyHarness:
        name = "Bilby"
        model = "test"
        _fields = {"stepCount": 2, "chatLog": [], "scratchpad": {}}

    class DummySession:
        harness = DummyHarness()
        surface_name = "telegram"

    gw = BilbyTelegramGateway(
        token="123:test",
        allowed_users=[8492834492],
        default_chat_id="8492834492",
        session=DummySession(),
        state_path=tmp_path / "gw_state.json",
    )
    gw._async_goals = True
    sent_msgs: list[str] = []
    gw.send_message = lambda cid, txt, **kw: sent_msgs.append(txt) or {"ok": True}  # type: ignore[method-assign]

    def fake_run(upd_id: int, cid: int, tid: int | None, mid: int | None, txt: str, keep_typing: bool = False) -> str:
        if txt == "first":
            gate.wait(timeout=2.0)
        executed.append((tid or 0, txt))
        return "ok"

    gw._run_update_sync = fake_run  # type: ignore[method-assign]

    r1 = gw.process_update({"update_id": 10, "message": {"message_id": 1, "message_thread_id": 16745, "chat": {"id": 8492834492}, "from": {"id": 8492834492}, "text": "first"}})
    assert r1 == "[ASYNC_GOAL_STARTED]"
    r2 = gw.process_update({"update_id": 11, "message": {"message_id": 2, "message_thread_id": 16786, "chat": {"id": 8492834492}, "from": {"id": 8492834492}, "text": "Go ahead and finish the plan"}})
    assert "Queued (#1" in str(r2)
    gate.set()
    assert gw._goal_thread is not None
    gw._goal_thread.join(timeout=3.0)
    assert executed == [(16745, "first"), (16786, "Go ahead and finish the plan")]
