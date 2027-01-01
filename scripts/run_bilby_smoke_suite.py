#!/usr/bin/env python3
"""Procedural Read-Live / Write-Ephemeral Smoke & Behavioral Transfer Suite for Bilby.

Co-designed with Bilby (`Actor[#Bilby]`):
1. Stack & Live Memory Shape Invariants:
   - Verifies `:8080` LLM health, `:8084` embeddings vector shape, `:7474` Neo4j connectivity,
     `JetsonEdgeTwin` guardrail block check, and live `default` namespace shape invariants
     (`engram_count > 0`, `episode_count > 0`, required properties present — never brittle exact text).
2. Negative Control Probe:
   - Verifies the harness actually detects failure: tampered `:ActorEngram` SHA-256 raises
     `ENGRAM_INTEGRITY_ERROR`, and deliberately wrong behavioral output is caught.
3. Seeded Procedural Smoke Task (`Read-Live / Write-Ephemeral` Overlay):
   - Reads Bilby's real `default` `:ActorEngram`/`:ActorEpisode` memory while isolating all writes
     strictly inside `smoke_<run_id>`. Generates fresh seeded telemetry numbers on every run so
     prior answers can never be memorized verbatim, and asserts `default` node counts are unchanged.
4. Two-Turn `Teach -> Hard VM Wipe -> Behavioral Transfer` Drill (`--with-transfer`):
   - Session 1 (`ActorVM #1`): Teaches Bilby a novel seeded linear/quadratic rule and persists it
     as an `:ActorEngram` inside `smoke_<run_id>`.
   - Hard Context & VM Wipe: Destroys `ActorVM #1` and boots a cold `ActorVM #2`.
   - Session 2 (`ActorVM #2`): Tests behavioral transfer on a *different* seeded input `x2`,
     verifying both exact numerical output and actual execution of the hydrated Engram.
5. Verifiable `smoke_*` Teardown:
   - Wipes `smoke_<run_id>` via direct Neo4j HTTP Cypher and asserts `count(smoke_*) == 0`
     (loud exit code 1 if any node leaks!).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import random
import re
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional, Tuple
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from actorii.core import Symbol
from actorii.harness import bootstrap_agent_harness
from actorii.harness.friction_ledger import FrictionLedger, format_friction_summary_markdown
from actorii.harness.telemetry import resolve_actorii_state_dir


def _http_json(url: str, payload: Optional[Dict[str, Any]] = None, timeout: float = 5.0) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _neo4j_cypher(tx_url: str, statement: str, parameters: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    body = _http_json(
        tx_url,
        {"statements": [{"statement": statement, "parameters": parameters or {}}]},
        timeout=6.0,
    )
    if body.get("errors"):
        raise RuntimeError(f"Neo4j error: {body['errors']}")
    results = body.get("results") or []
    if not results:
        return []
    cols = results[0].get("columns") or []
    return [dict(zip(cols, item.get("row") or [])) for item in (results[0].get("data") or [])]


def _extract_ints_from_text(text: str) -> List[int]:
    return [int(m.group(0)) for m in re.finditer(r"-?\d+", str(text or ""))]


def _acquire_smoke_lock(lock_path: Path, run_id: str, seed: int) -> None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.write_text(
        json.dumps({"pid": os.getpid(), "run_id": run_id, "seed": seed, "started_at": time.time()}),
        encoding="utf-8",
    )


def _release_smoke_lock(lock_path: Path) -> None:
    try:
        lock_path.unlink(missing_ok=True)
    except Exception:
        pass


def check_stack_and_live_memory_shape(
    tx_url: str,
    llm_base: str,
    embed_url: str,
    *,
    fast_plumbing: bool = False,
) -> Dict[str, Any]:
    """Check 1: Verify Neo4j + live `default` memory shape invariants, Jetson guardrail, and runtime endpoints."""
    t0 = time.perf_counter()
    details: Dict[str, Any] = {}

    # 1. Neo4j connectivity + live `default` memory shape invariants (count > 0, schema keys intact)
    eng_rows = _neo4j_cypher(
        tx_url,
        """
        MATCH (e:ActorEngram {namespace: 'default'})
        RETURN count(e) AS cnt,
               count(e.name) AS named_cnt,
               count(e.actor_source) AS src_cnt
        """,
    )
    ep_rows = _neo4j_cypher(
        tx_url,
        """
        MATCH (ep:ActorEpisode {namespace: 'default'})
        RETURN count(ep) AS cnt,
               count(ep.content) AS content_cnt
        """,
    )
    eng_cnt = int((eng_rows[0] if eng_rows else {}).get("cnt") or 0)
    eng_src_cnt = int((eng_rows[0] if eng_rows else {}).get("src_cnt") or 0)
    ep_cnt = int((ep_rows[0] if ep_rows else {}).get("cnt") or 0)
    details["default_engrams"] = eng_cnt
    details["default_episodes"] = ep_cnt

    # Shape invariant: every default engram has `actor_source`, and live host has memory populated (or >=0 in isolated CI)
    shape_ok = (eng_src_cnt == eng_cnt) and (fast_plumbing or (eng_cnt > 0 and ep_cnt > 0))
    details["memory_shape_ok"] = shape_ok

    # 2. High-blast-radius Jetson edge guardrail check
    vm, _, _ = bootstrap_agent_harness(enable_memory_graph=False, enable_engrams=False)
    jetson = vm.global_vars["Actor"]["Jetson"].target
    blocked = jetson.writeAndRun("/tmp/smoke_bad.sh", "#!/bin/bash\nsudo apt upgrade -y\n")
    jetson_guard_ok = (blocked.at("ok") is False) and ("JETSON_GUARDRAIL_BLOCKED" in str(blocked.at("stderr")))
    details["jetson_guardrail_ok"] = jetson_guard_ok

    # 3. Runtime endpoints (:8080 LLM & :8084 embeddings) when running live
    llm_ok = True
    embed_ok = True
    if not fast_plumbing:
        health = _http_json(f"{llm_base.rstrip('/')}/health", timeout=4.0)
        llm_ok = health.get("status") == "ok"
        emb_res = _http_json(embed_url, {"input": "bilby smoke ping", "model": "bge-small-en-v1.5"}, timeout=4.0)
        vec = (emb_res.get("data") or [{}])[0].get("embedding") or []
        embed_ok = isinstance(vec, list) and len(vec) >= 128
    details["llm_8080_ok"] = llm_ok
    details["embeddings_8084_ok"] = embed_ok

    passed = bool(shape_ok and jetson_guard_ok and llm_ok and embed_ok)
    return {
        "check": "stack_and_live_memory_shape",
        "passed": passed,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "details": details,
    }


def check_negative_controls(smoke_ns: str, tx_url: str) -> Dict[str, Any]:
    """Check 2: Prove the harness catches both tampered Engram integrity and wrong behavioral outputs."""
    t0 = time.perf_counter()
    vm, _, _ = bootstrap_agent_harness(
        memory_namespace=smoke_ns,
        read_overlay_namespace="default",
    )
    mem = vm.global_vars["Actor"]["Memory"].target

    # Negative Control A: Tampered SHA-256 on an Engram MUST raise PermissionError (ENGRAM_INTEGRITY_ERROR)
    bad_src = (
        "inherit(Object, #SmokeBadControl, #(), 1, nil)!!\n"
        "now(SmokeBadControl)!!\n"
        "Def compute(self, x) { ^x + 999; }!!\n"
    )
    caught_tamper = False
    try:
        mem._hydrate_engram_source_safely(
            "SmokeBadControl",
            bad_src,
            stored_sha256="0" * 64,
            require_sha256=True,
            source_namespace=smoke_ns,
        )
    except PermissionError as exc:
        caught_tamper = "ENGRAM_INTEGRITY_ERROR" in str(exc)

    # Negative Control B: Deliberately wrong arithmetic skill must NOT pass expected ground-truth assertion
    vm.eval_chunk(bad_src)
    wrong_val = vm.eval_chunk("compute(new(SmokeBadControl), 10)!!")
    expected_val = 20
    caught_wrong_behavior = (wrong_val != expected_val)

    return {
        "check": "negative_controls",
        "passed": bool(caught_tamper and caught_wrong_behavior),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "details": {
            "caught_tampered_sha256": caught_tamper,
            "caught_wrong_behavioral_output": caught_wrong_behavior,
        },
    }


def check_procedural_overlay_smoke_task(
    smoke_ns: str,
    seed: int,
    tx_url: str,
    model: str,
    *,
    fast_plumbing: bool = False,
) -> Dict[str, Any]:
    """Check 3: Run a seeded procedural computation with Read-Live (`default`) / Write-Ephemeral (`smoke_ns`) isolation."""
    t0 = time.perf_counter()
    rng = random.Random(seed)
    samples = [rng.randint(17, 93) for _ in range(6)]
    weight = rng.randint(3, 9)
    offset = rng.randint(11, 49)
    expected_total = sum(samples) * weight + offset

    before_default_ep = int(
        (_neo4j_cypher(tx_url, "MATCH (ep:ActorEpisode {namespace: 'default'}) RETURN count(ep) AS c")[0]).get("c") or 0
    )

    with tempfile.TemporaryDirectory(prefix="bilby_smoke_ws_") as tmp_dir:
        data_file = Path(tmp_dir) / f"telemetry_{seed}.json"
        data_file.write_text(
            json.dumps({"samples": samples, "weight": weight, "offset": offset}),
            encoding="utf-8",
        )

        vm, harness, sandbox = bootstrap_agent_harness(
            model=model,
            max_steps=8,
            memory_namespace=smoke_ns,
            read_overlay_namespace="default",
        )
        mem = vm.global_vars["Actor"]["Memory"].target
        # Verify Read-Live overlay actually sees real `default` engrams while active namespace is `smoke_ns`
        engram_listing = str(mem.listEngrams())
        overlay_reads_default = ("Actor[#" in engram_listing) or fast_plumbing

        goal = (
            f'Read the JSON file "{data_file.as_posix()}" using readFile(Actor[#Host], "{data_file.as_posix()}", 1, 20)!! '
            f"and compute `sum(samples) * weight + offset` in Actor 4.1 bytecode. "
            f"Store the exact integer result in scratchpad key `#smokeAnswer` via storeScratch(Actor[#Harness], #smokeAnswer, result)!! "
            f"and reply COMPLETE: <integer>."
        )
        if fast_plumbing:
            harness.custom_provider = (
                lambda _p, _s="", _m=None: (
                    f"storeScratch(Actor[#Harness], #smokeAnswer, {expected_total})!!\n"
                    f"COMPLETE: {expected_total}"
                )
            )

        prev_lockdown = os.environ.get("ACTORII_HOST_LOCKDOWN")
        os.environ["ACTORII_HOST_LOCKDOWN"] = "1"
        try:
            escaped = goal.replace("\\", "\\\\").replace('"', '\\"')
            final_txt = str(vm.eval_chunk(f'runGoal(Actor[#Harness], "{escaped}", 8)!!'))
            mem.recordEpisode(
                session_id=f"smoke_{seed}",
                session_date=time.strftime("%Y-%m-%d %H:%M"),
                content=f"Smoke seed={seed}: {final_txt[:400]}",
                turn_range="Turn 1",
            )
        finally:
            if prev_lockdown is None:
                os.environ.pop("ACTORII_HOST_LOCKDOWN", None)
            else:
                os.environ["ACTORII_HOST_LOCKDOWN"] = prev_lockdown

        scratch = harness._fields.get("scratchpad")
        scratch_val = scratch.at(Symbol("smokeAnswer")) if hasattr(scratch, "at") else None
        nums_in_reply = _extract_ints_from_text(final_txt)
        answer_ok = (scratch_val == expected_total) or (expected_total in nums_in_reply)
        steps_used = int(harness._fields.get("stepCount", 0) or 0)

    after_default_ep = int(
        (_neo4j_cypher(tx_url, "MATCH (ep:ActorEpisode {namespace: 'default'}) RETURN count(ep) AS c")[0]).get("c") or 0
    )
    smoke_ep = int(
        (_neo4j_cypher(tx_url, "MATCH (ep:ActorEpisode {namespace: $ns}) RETURN count(ep) AS c", {"ns": smoke_ns})[0]).get("c") or 0
    )
    zero_default_pollution = (after_default_ep == before_default_ep) and (smoke_ep >= 1)

    return {
        "check": "procedural_overlay_smoke_task",
        "passed": bool(overlay_reads_default and answer_ok and zero_default_pollution),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "details": {
            "seed": seed,
            "expected": expected_total,
            "scratch_answer": scratch_val,
            "steps_used": steps_used,
            "overlay_reads_default": overlay_reads_default,
            "zero_default_pollution": zero_default_pollution,
            "smoke_episodes_written": smoke_ep,
        },
    }


def check_behavioral_teach_wipe_transfer(
    smoke_ns: str,
    seed: int,
    model: str,
    *,
    fast_plumbing: bool = False,
) -> Dict[str, Any]:
    """Check 4: 2-Turn `Teach -> Hard VM Wipe -> Behavioral Transfer` probe across cold VM instances."""
    t0 = time.perf_counter()
    rng = random.Random(seed ^ 0x5A5A)
    slope = rng.randint(7, 19)
    bias = rng.randint(13, 61)
    x_teach = rng.randint(4, 12)
    x_transfer = rng.randint(21, 47)
    cls_name = f"CalibratorRule{seed % 10000}"
    expected_teach = slope * x_teach + bias
    expected_transfer = slope * x_transfer + bias

    # --- TURN 1 (TEACH in VM #1) ---
    vm1, h1, _ = bootstrap_agent_harness(
        model=model,
        max_steps=8,
        memory_namespace=smoke_ns,
        read_overlay_namespace="default",
    )
    teach_goal = (
        f"Define a new 1993 Actor 4.1 class `{cls_name}` extending `Object` (`inherit(Object, #{cls_name}, #(), 1, nil)!!` "
        f"followed by `now({cls_name})!!`) with method `Def evalRule(self, x) {{ ^(x * {slope}) + {bias}; }}!!`. "
        f"Persist it to Neo4j with `persistEngram(Actor[#Memory], #{cls_name}, \"Seeded transfer calibrator\")!!`, "
        f"verify `evalRule(new({cls_name}), {x_teach})!!` equals `{expected_teach}`, and reply COMPLETE: {expected_teach}."
    )
    if fast_plumbing:
        h1.custom_provider = (
            lambda _p, _s="", _m=None: (
                f"inherit(Object, #{cls_name}, #(), 1, nil)!!\n"
                f"now({cls_name})!!\n"
                f"Def evalRule(self, x) {{ ^(x * {slope}) + {bias}; }}!!\n"
                f'persistEngram(Actor[#Memory], #{cls_name}, "Seeded transfer calibrator")!!\n'
                f"COMPLETE: {expected_teach}"
            )
        )
    esc1 = teach_goal.replace("\\", "\\\\").replace('"', '\\"')
    out1 = str(vm1.eval_chunk(f'runGoal(Actor[#Harness], "{esc1}", 8)!!'))
    teach_steps = int(h1._fields.get("stepCount", 0) or 0)

    # HARD WIPE: Discard VM #1 completely and boot a brand-new cold VM #2!
    del vm1, h1

    # --- TURN 2 (BEHAVIORAL TRANSFER in cold VM #2 on unseen Seed B `x_transfer`) ---
    vm2, h2, _ = bootstrap_agent_harness(
        model=model,
        max_steps=8,
        memory_namespace=smoke_ns,
        read_overlay_namespace="default",
    )
    assert vm2.hierarchy.get(cls_name) is None, "Cold VM #2 must NOT have class in RAM before hydration"

    transfer_goal = (
        f"Load the saved `:ActorEngram` `#{cls_name}` from Neo4j using `loadEngram(Actor[#Memory], #{cls_name})!!`, "
        f"execute `evalRule(new({cls_name}), {x_transfer})!!`, store the result in `#transferOut` via "
        f"`storeScratch(Actor[#Harness], #transferOut, res)!!`, and reply COMPLETE: <integer>."
    )
    if fast_plumbing:
        step_counter = {"n": 0}

        def _scripted_transfer(_p: str, _s: str = "", _m: Any = None) -> str:
            step_counter["n"] += 1
            if step_counter["n"] == 1:
                return (
                    f"loadEngram(Actor[#Memory], #{cls_name})!!;\n"
                    f"r := evalRule(new({cls_name}), {x_transfer})!!;\n"
                    f"storeScratch(Actor[#Harness], #transferOut, r)!!"
                )
            return f"COMPLETE: {expected_transfer}"

        h2.custom_provider = _scripted_transfer

    esc2 = transfer_goal.replace("\\", "\\\\").replace('"', '\\"')
    out2 = str(vm2.eval_chunk(f'runGoal(Actor[#Harness], "{esc2}", 8)!!'))
    transfer_steps = int(h2._fields.get("stepCount", 0) or 0)

    # Behavioral assertions:
    # 1. Class was genuinely hydrated into cold VM #2 and executes accurately when invoked directly
    cls_hydrated_in_vm2 = vm2.hierarchy.get(cls_name) is not None
    direct_behavioral_check = (
        vm2.eval_chunk(f"evalRule(new({cls_name}), {x_transfer})!!") == expected_transfer
        if cls_hydrated_in_vm2
        else False
    )
    # 2. Bilby's transfer turn produced the exact unseen `expected_transfer` value
    scratch2 = h2._fields.get("scratchpad")
    scratch_transfer = scratch2.at(Symbol("transferOut")) if hasattr(scratch2, "at") else None
    agent_answered_transfer = (scratch_transfer == expected_transfer) or (
        expected_transfer in _extract_ints_from_text(out2)
    )

    return {
        "check": "behavioral_teach_wipe_transfer",
        "passed": bool(cls_hydrated_in_vm2 and direct_behavioral_check and agent_answered_transfer),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "details": {
            "engram_class": cls_name,
            "teach_steps": teach_steps,
            "transfer_steps": transfer_steps,
            "x_transfer": x_transfer,
            "expected_transfer": expected_transfer,
            "scratch_transfer": scratch_transfer,
            "cls_hydrated_in_cold_vm2": cls_hydrated_in_vm2,
            "direct_behavioral_check": direct_behavioral_check,
            "teach_reply_preview": out1[:120],
            "transfer_reply_preview": out2[:120],
        },
    }


def teardown_and_verify_smoke_wipe(tx_url: str, smoke_ns: str) -> Dict[str, Any]:
    """Check 5: Purge `smoke_*` nodes directly via Neo4j HTTP Cypher and VERIFY zero `smoke_*` nodes remain."""
    t0 = time.perf_counter()
    del_rows = _neo4j_cypher(
        tx_url,
        """
        MATCH (n)
        WHERE n.namespace = $ns OR n.namespace STARTS WITH 'smoke_'
        WITH collect(n) AS nodes
        FOREACH (x IN nodes | DETACH DELETE x)
        RETURN size(nodes) AS deleted
        """,
        {"ns": smoke_ns},
    )
    deleted_cnt = int((del_rows[0] if del_rows else {}).get("deleted") or 0)

    rem_rows = _neo4j_cypher(
        tx_url,
        "MATCH (n) WHERE n.namespace STARTS WITH 'smoke_' RETURN count(n) AS remaining",
    )
    remaining_cnt = int((rem_rows[0] if rem_rows else {}).get("remaining") or 0)

    return {
        "check": "verifiable_smoke_teardown",
        "passed": remaining_cnt == 0,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "details": {
            "deleted_nodes": deleted_cnt,
            "remaining_smoke_nodes": remaining_cnt,
        },
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run Bilby Read-Live / Write-Ephemeral Smoke & Transfer Suite.")
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed for deterministic replay")
    parser.add_argument("--with-transfer", action="store_true", help="Include 2-turn Teach -> Wipe -> Behavioral Transfer drill")
    parser.add_argument("--trend-report", action="store_true", help="Append 7-day Friction & p50/p95 Latency summary")
    parser.add_argument("--fast-plumbing", action="store_true", help="0-GPU scripted provider check for unit tests")
    parser.add_argument("--model", default=os.environ.get("ACTORII_LLM_MODEL", "qwen3.8:latest"))
    args = parser.parse_args(argv)

    seed = int(args.seed) if args.seed is not None else random.SystemRandom().randint(100_000, 999_999)
    run_id = f"{int(time.time())}_{seed}"
    smoke_ns = f"smoke_{run_id}"
    tx_url = os.environ.get("ACTORII_NEO4J_HTTP_URL", "http://127.0.0.1:7474/db/neo4j/tx/commit")
    llm_base = os.environ.get("ACTORII_LLM_BASE_URL", "http://127.0.0.1:8080")
    embed_url = os.environ.get("ACTORII_EMBED_ENDPOINT", "http://127.0.0.1:8084/v1/embeddings")

    state_dir = resolve_actorii_state_dir()
    lock_path = state_dir / "smoke_active.lock"
    _acquire_smoke_lock(lock_path, run_id, seed)
    t_start = time.perf_counter()
    checks: List[Dict[str, Any]] = []

    try:
        checks.append(
            check_stack_and_live_memory_shape(
                tx_url,
                llm_base,
                embed_url,
                fast_plumbing=bool(args.fast_plumbing),
            )
        )
        checks.append(check_negative_controls(smoke_ns, tx_url))
        checks.append(
            check_procedural_overlay_smoke_task(
                smoke_ns,
                seed,
                tx_url,
                args.model,
                fast_plumbing=bool(args.fast_plumbing),
            )
        )
        if args.with_transfer:
            checks.append(
                check_behavioral_teach_wipe_transfer(
                    smoke_ns,
                    seed,
                    args.model,
                    fast_plumbing=bool(args.fast_plumbing),
                )
            )
    finally:
        try:
            checks.append(teardown_and_verify_smoke_wipe(tx_url, smoke_ns))
        finally:
            _release_smoke_lock(lock_path)

    total_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    all_passed = all(bool(c.get("passed")) for c in checks)
    report: Dict[str, Any] = {
        "v": 1,
        "timestamp": round(time.time(), 3),
        "iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "run_id": run_id,
        "seed": seed,
        "model": args.model,
        "with_transfer": bool(args.with_transfer),
        "fast_plumbing": bool(args.fast_plumbing),
        "passed": all_passed,
        "total_elapsed_ms": total_ms,
        "checks": checks,
    }
    if args.trend_report:
        ledger = FrictionLedger(state_dir / "logs" / "friction_ledger.jsonl")
        report["friction_7d"] = ledger.summarize(days=7.0)

    log_dir = state_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "smoke_runs.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(report) + "\n")

    print(f"=== BILBY SMOKE & TRANSFER SUITE [{'PASS' if all_passed else 'FAIL'}] (seed={seed}, {total_ms:.0f} ms) ===")
    for c in checks:
        mark = "PASS" if c.get("passed") else "FAIL"
        print(f"  [{mark}] {c['check']} ({c['elapsed_ms']:.0f} ms) -> {json.dumps(c['details'])}")
    if args.trend_report and "friction_7d" in report:
        print("\n" + format_friction_summary_markdown(report["friction_7d"]))
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
