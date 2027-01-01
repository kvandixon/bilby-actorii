"""Unit tests for `FrictionLedger`, Read-Live/Write-Ephemeral Neo4j overlay, consolidation lock guard, and smoke plumbing."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from actorii.harness import bootstrap_agent_harness
from actorii.harness.friction_ledger import (
    FrictionLedger,
    classify_guardrail_strike,
    format_friction_summary_markdown,
)
from actorii.telegram_gateway import BilbyTelegramGateway
from actorii.tui import ActorTUISession


def test_friction_ledger_redaction_rotation_classification_and_summary(tmp_path: Path) -> None:
    ledger_file = tmp_path / "logs" / "friction_ledger.jsonl"
    ledger = FrictionLedger(ledger_file, max_bytes=4096, trim_bytes=2500)

    # 1. Emit-site redaction of sensitive keys & inline tokens + truncation >400 chars
    ev = ledger.record(
        "delivery_fail",
        bot_token="123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghi",
        api_key="sk-secretkey12345678901234567890",
        description="Failed sending with Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 " + ("x" * 500),
    )
    assert ev["v"] == 1
    assert ev["bot_token"] == "[REDACTED]"
    assert ev["api_key"] == "[REDACTED]"
    assert "eyJhbGci" not in ev["description"]
    assert ev["description"].endswith("...[truncated]")

    # 2. Strike classification separates `model_fumble` from `guardrail_policy`
    assert classify_guardrail_strike("ActorGuardrailError: [XML_TOOL_FORBIDDEN] External XML") == "model_fumble"
    assert classify_guardrail_strike("ParseError: Unexpected token") == "model_fumble"
    assert classify_guardrail_strike("[SYS_PROTECTED_SINGLETON] Cannot overwrite Actor[#Host]") == "guardrail_policy"
    assert classify_guardrail_strike("PermissionError: BLOCKED [MEMORY_SELF_PRESERVATION_GUARD]") == "guardrail_policy"

    ledger.record("turn_ok", elapsed_ms=1200.0, steps=1, gas_used=40, est_tokens=250)
    ledger.record("turn_ok", elapsed_ms=3400.0, steps=3, gas_used=180, est_tokens=900)
    ledger.record("turn_halt", elapsed_ms=9500.0, steps=8, reason="max steps")
    ledger.record("stop_interrupt", elapsed_ms=6200.0, step_at_interrupt=4)
    ledger.record("guardrail_strike", strike_category="model_fumble", error="[XML_TOOL_FORBIDDEN]")
    ledger.record("guardrail_strike", strike_category="guardrail_policy", error="[SYS_PROTECTED_SINGLETON]")

    summary = ledger.summarize(days=7.0)
    assert summary["turns_total"] == 3
    assert summary["counts"]["turn_ok"] == 2
    assert summary["counts"]["turn_halt"] == 1
    assert summary["counts"]["stop_interrupt"] == 1
    assert summary["strike_categories"] == {"model_fumble": 1, "guardrail_policy": 1}
    assert summary["latency_ms"]["p50"] == 3400.0
    assert summary["stop_interrupt_elapsed_ms"]["p50"] == 6200.0
    md = format_friction_summary_markdown(summary)
    assert "1` model fumbles vs `1` policy blocks" in md

    # 3. Rotation cap keeps file bounded <= max_bytes
    for idx in range(80):
        ledger.record("turn_ok", elapsed_ms=100.0 + idx, steps=1, note="pad_" * 30)
    assert ledger_file.stat().st_size <= 4096


def test_telegram_gateway_friction_command_and_turn_logging(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ACTORII_MEMORY_NAMESPACE", "pytest_friction_gw")
    session = ActorTUISession(use_color=False)
    session.harness.custom_provider = lambda _p, _s="", _m=None: "COMPLETE: Clean friction test reply."

    gw = BilbyTelegramGateway(
        token="123:TEST",
        allowed_users=[8492834492],
        default_chat_id="8492834492",
        state_path=tmp_path / "gw_state.json",
        session=session,
        api_caller=lambda *_a, **_kw: {"ok": True, "result": {"message_id": 1}},
    )
    reply = gw.handle_text_command_or_goal("Say hello")
    assert "Clean friction test reply." in reply

    fric_out = gw.handle_text_command_or_goal("/friction")
    assert "Bilby Friction & Latency Ledger" in fric_out
    assert "`1` ok / `0` halted" in fric_out


def test_read_live_write_ephemeral_neo4j_overlay_and_smoke_plumbing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify `read_overlay_namespace` reads base Engrams/Episodes with valid SHA-256 while isolating writes & wiping cleanly."""
    monkeypatch.setenv("ACTORII_STATE_DIR", str(tmp_path))
    base_ns = "pytest_base_live_ns"
    smoke_ns = "smoke_pytest_overlay_ns"

    vm_base, _, _ = bootstrap_agent_harness(memory_namespace=base_ns)
    mem_base = vm_base.global_vars["Actor"]["Memory"].target
    mem_base.clearEngrams()
    mem_base.clearEpisodes()

    try:
        vm_base.eval_chunk(
            "inherit(Object, #BaseOverlaySkill, #(), 1, nil)!!\n"
            "now(BaseOverlaySkill)!!\n"
            "Def triplePlusOne(self, n) { ^(n * 3) + 1; }!!\n"
            'persistEngram(Actor[#Memory], #BaseOverlaySkill, "Base live skill for overlay read test")!!'
        )
        mem_base.recordEpisode("sess_base", "2027-01-01", "Base live episode fact: port 8080 pinned at 65536.", "Turn 1")

        # Boot cold VM in `smoke_ns` reading from `base_ns` overlay under HOST_LOCKDOWN=1
        monkeypatch.setenv("ACTORII_HOST_LOCKDOWN", "1")
        vm_smoke, _, _ = bootstrap_agent_harness(
            memory_namespace=smoke_ns,
            read_overlay_namespace=base_ns,
        )
        mem_smoke = vm_smoke.global_vars["Actor"]["Memory"].target

        # 1. Reads see `BaseOverlaySkill` and base episode across namespaces and verify SHA-256 against `base_ns`!
        assert "BaseOverlaySkill" in mem_smoke.listEngrams()
        assert "65536" in mem_smoke.recallEpisodes("port 8080 context 65536", top_k=3)
        mem_smoke.loadEngram("BaseOverlaySkill")
        assert vm_smoke.eval_chunk("triplePlusOne(new(BaseOverlaySkill), 10)!!") == 31

        # 2. Writes in `smoke_ns` NEVER touch `base_ns`
        mem_smoke.recordEpisode("sess_smoke", "2027-01-01", "Ephemeral smoke episode only", "Turn 1")
        mem_smoke.clearEpisodes()
        assert "65536" in mem_base.recallEpisodes("port 8080 context 65536", top_k=3)

        # 3. Consolidation skip-guard skips cleanly when `smoke_active.lock` is held by live PID
        lock_file = tmp_path / "smoke_active.lock"
        lock_file.write_text(
            json.dumps({"pid": subprocess.os.getpid(), "run_id": "test", "started_at": 9999999999.0}),
            encoding="utf-8",
        )
        repo_root = Path(__file__).resolve().parents[1]
        cons_proc = subprocess.run(
            [sys.executable, str(repo_root / "scripts" / "run_wake_sleep_consolidation.py"), "--dry-run"],
            cwd=repo_root,
            env={**subprocess.os.environ, "ACTORII_STATE_DIR": str(tmp_path)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert cons_proc.returncode == 0
        assert '"skipped": true' in cons_proc.stdout.lower()
        lock_file.unlink(missing_ok=True)

        # 4. Run full `run_bilby_smoke_suite.py --fast-plumbing --with-transfer` end-to-end
        smoke_proc = subprocess.run(
            [
                sys.executable,
                str(repo_root / "scripts" / "run_bilby_smoke_suite.py"),
                "--fast-plumbing",
                "--with-transfer",
                "--seed",
                "424242",
            ],
            cwd=repo_root,
            env={**subprocess.os.environ, "ACTORII_STATE_DIR": str(tmp_path)},
            capture_output=True,
            text=True,
            check=False,
        )
        assert smoke_proc.returncode == 0, f"Smoke suite failed:\n{smoke_proc.stdout}\n{smoke_proc.stderr}"
        assert "[PASS] behavioral_teach_wipe_transfer" in smoke_proc.stdout
        assert "[PASS] verifiable_smoke_teardown" in smoke_proc.stdout
    finally:
        monkeypatch.setenv("ACTORII_HOST_LOCKDOWN", "0")
        mem_base.clearEngrams()
        mem_base.clearEpisodes()
