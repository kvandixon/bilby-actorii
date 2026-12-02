"""Tests for the sanitized read-only Portable Memory Pack and offline ActorMemoryGraph integration."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from actorii.harness.grammar_graph import ActorGrammarGraph
from actorii.harness.memory_graph import ActorMemoryGraph
from actorii.harness.portable_memory import (
    load_portable_memory_pack,
    validate_portable_memory_pack_privacy,
)
from actorii.vm import ActorVM

REPO_ROOT = Path(__file__).resolve().parents[1]
PACK_PATH = REPO_ROOT / "deploy" / "arena_adapters" / "bilby_memory_pack.json"


def test_committed_memory_pack_passes_strict_privacy_gate() -> None:
    assert PACK_PATH.is_file(), f"Missing portable memory pack at {PACK_PATH}"
    data = json.loads(PACK_PATH.read_text(encoding="utf-8"))
    violations = validate_portable_memory_pack_privacy(data)
    assert violations == [], f"Privacy gate failed: {violations}"
    assert len(data.get("engrams") or []) >= 1
    assert len(data.get("episodes") or []) >= 8
    assert len(data.get("learned_fixes") or []) >= 10
    # Ensure personal chat sessions are never present
    for ep in data["episodes"]:
        assert not str(ep.get("session_id", "")).startswith("live_")


@pytest.mark.parametrize(
    "bad_sample",
    [
        {"x": "Host IP is 192.168.68.56"},
        {"x": "Tailscale 100.124.50.33"},
        {"x": "Look in /home/skippy/projects/ActorII"},
        {"x": "Running on valkyrie GPU"},
        {"x": "Forward to Jetson TX1"},
        {"x": "Account kvandixon"},
        {"x": "Telegram bot token"},
        {"x": "https://foo.trycloudflare.com/v1"},
        {"x": "KGAT_abcdef1234567890"},
        {"x": "ghp_1234567890abcdefghij1234567890"},
        {"x": "sk-1234567890abcdefghij1234567890"},
        {"x": "session_id: live_bilby"},
        {"x": "RecipeScorer in food_plan"},
    ],
)
def test_privacy_gate_catches_all_forbidden_patterns(bad_sample: dict) -> None:
    violations = validate_portable_memory_pack_privacy(bad_sample)
    assert violations, f"Expected privacy violation for {bad_sample!r}"


def test_actor_memory_graph_portable_pack_hydration_recall_and_readonly(monkeypatch) -> None:
    monkeypatch.setenv("ACTORII_BENCH_STRICT", "1")
    monkeypatch.setenv("ACTORII_MEMORY_PACK", str(PACK_PATH))

    vm = ActorVM()
    t0 = time.monotonic()
    mem = ActorMemoryGraph(
        vm,
        tx_url="http://127.0.0.1:1/unreachable",
        enable_engrams=True,
        namespace="mle_a2a_test",
        memory_pack_path=str(PACK_PATH),
    )
    elapsed_ms = (time.monotonic() - t0) * 1000.0
    assert elapsed_ms < 500.0, f"Portable init should not wait on dead Neo4j ({elapsed_ms:.1f}ms)"
    assert "PortableMemoryPack (read-only" in mem.graphSchema()

    # 1. Engram hydration compiles EngineeringPlaybook live into ActorVM and passes selfTest!
    ctx_vision = mem.hydrateContext(
        "MLE-bench denoising dirty documents grayscale PNG images pixel RMSE OpenCV PyTorch CNN"
    )
    assert "EngineeringPlaybook" in ctx_vision
    assert "mlebench_run46756364822_denoising_film_review" in ctx_vision
    assert "swebench_" not in ctx_vision
    assert bool(vm.eval_chunk("selfTest(Actor[#EngineeringPlaybook])!!")) is True
    v_chk = vm.eval_chunk("checklistFor(Actor[#EngineeringPlaybook], #verification)!!")
    assert "Verify every required deliverable" in str(v_chk)

    # 2. Tabular query recalls tabular silver/raw-feature lessons, not SWE-bench
    tab_txt = mem.recallEpisodes(
        "tabular CSV classification passenger spend group features LightGBM CatBoost",
        top_k=3,
        min_score=0.14,
    )
    assert "mlebench_silver_46707551056_and_raw_feature_lesson" in tab_txt
    assert "swebench_" not in tab_txt

    # 3. Strict read-only enforcement (zero writes, zero Neo4j exceptions)
    assert mem.recordEpisode("x", "2026-12-01", "should not write") == "PORTABLE_PACK_READ_ONLY"
    assert mem.persistEngram("EngineeringPlaybook") == "PORTABLE_PACK_READ_ONLY"
    assert mem.recordEngramUsage("EngineeringPlaybook", True) == "PORTABLE_PACK_READ_ONLY"
    assert mem.cypherWrite("CREATE (n:Bad)") == 0
    assert mem.auto_crystallize_from_chunk("inherit(Object, #Foo, #(), 1, nil)!!") == []


def test_grammar_graph_and_purple_runtime_auto_enable_portable_pack(monkeypatch) -> None:
    from deploy.arena_adapters.agentbeats_purple_agent import BilbyPurpleRuntime

    monkeypatch.setenv("ACTORII_MEMORY_PACK", str(PACK_PATH))
    monkeypatch.delenv("ACTORII_NEO4J_HTTP_URL", raising=False)

    gg = ActorGrammarGraph(auto_seed=True)
    assert gg.online is False
    diag = gg.diagnoseError("ActorGuardrailError: ParseError: Unexpected token in expression: ('RBRACE', '}')")
    assert "Portable Pack" in diag or "RBRACE" in diag

    rt = BilbyPurpleRuntime(model="openai/inkling-2-mini-sq-15", endpoint="http://127.0.0.1:8080/v1")
    assert rt.enable_memory_graph is True
    assert rt.enable_engrams is True
    assert "PortableMemoryPack" in rt.memory_mode_summary

    # Explicit opt-out still honored
    rt_off = BilbyPurpleRuntime(
        model="openai/inkling-2-mini-sq-15",
        endpoint="http://127.0.0.1:8080/v1",
        enable_memory_graph=False,
    )
    assert rt_off.enable_memory_graph is False
    assert rt_off.enable_engrams is False

    # Without env var, defaults remain disabled (zero impact on existing tests)
    monkeypatch.delenv("ACTORII_MEMORY_PACK", raising=False)
    assert load_portable_memory_pack() is None
    rt_default = BilbyPurpleRuntime(model="openai/inkling-2-mini-sq-15", endpoint="http://127.0.0.1:8080/v1")
    assert rt_default.enable_memory_graph is False
