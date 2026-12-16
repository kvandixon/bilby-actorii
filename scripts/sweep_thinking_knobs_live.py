#!/usr/bin/env python3
"""SP-7 Live GPU Thinking-Budget & Decoding Calibration Sweep (`scripts/sweep_thinking_knobs_live.py`).

Evaluates non-replayable Block-C decoding & `<think>` token budget configurations
live on `:8080` across:
- Visible calibration set: `Actor[#Bench]` (`alg_primes`, `oop_account`, `bugfix_hotpatch`)
  + live `self_evolution_bench` (`sensor_window_median`).
- Untouched holdout set: `Actor[#Bench]` (`data_pipeline`, `vault_state`)
  + live `self_evolution_bench` (`ring_buffer_telemetry`).

Objective:
    J_live(phi_C) = pass_rate - 0.003 * mean_elapsed_s - 0.025 * mean_extra_steps

Logs each evaluated candidate to `KNOB_LEDGER.jsonl` and optionally updates the
active `HarnessKnobProfile` when the holdout generalization gate passes.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from actorii.harness import bootstrap_agent_harness
from actorii.harness.benchmark import ActorBenchSuite
from actorii.harness.knobs import (
    DEFAULT_ACTIVE_PROFILE_PATH,
    DEFAULT_PROFILES_DIR,
    HarnessKnobProfile,
    KnobNumber,
    get_all_effective_knobs,
    temporary_knob_overrides,
)
from actorii.harness.self_evolution_bench import run_self_evolution_spec
from actorii.vm import ActorVM

TRAIN_BENCH_TASKS = ("alg_primes", "oop_account", "bugfix_hotpatch")
HOLDOUT_BENCH_TASKS = ("data_pipeline", "vault_state")
TRAIN_SELFEVO_SPECS = ("sensor_window_median",)
HOLDOUT_SELFEVO_SPECS = ("ring_buffer_telemetry",)

DEFAULT_BLOCK_C_CANDIDATES: List[Dict[str, Any]] = [
    {
        "label": "C0_baseline",
        "knobs": {
            "default_temperature": 0.20,
            "thinking_budget_auto": 400,
            "thinking_budget_medium": 768,
            "thinking_temperature": 0.60,
        },
    },
    {
        "label": "C1_crisp_focused",
        "knobs": {
            "default_temperature": 0.12,
            "thinking_budget_auto": 320,
            "thinking_budget_medium": 640,
            "thinking_temperature": 0.45,
        },
    },
    {
        "label": "C2_deep_recovery",
        "knobs": {
            "default_temperature": 0.18,
            "thinking_budget_auto": 640,
            "thinking_budget_medium": 1024,
            "thinking_temperature": 0.55,
        },
    },
]


def compute_live_objective(pass_rate: float, mean_elapsed_s: float, mean_steps: float) -> float:
    extra_steps = max(0.0, float(mean_steps) - 1.5)
    raw = float(pass_rate) - 0.003 * float(mean_elapsed_s) - 0.025 * extra_steps
    return round(max(0.0, min(1.0, raw)), 6)


def evaluate_live_split(
    knobs_override: Mapping[str, KnobNumber],
    bench_tasks: Sequence[str] | tuple[str, ...],
    selfevo_specs: Sequence[str] | tuple[str, ...],
    endpoint: str,
    model: str,
) -> Dict[str, Any]:
    task_records: List[Dict[str, Any]] = []
    with temporary_knob_overrides(knobs_override):
        for tid in bench_tasks:
            vm, harness, _ = bootstrap_agent_harness(
                ActorVM(),
                model=model,
                endpoint=f"{endpoint.rstrip('/')}/chat/completions" if not endpoint.endswith("/chat/completions") else endpoint,
                enable_memory_graph=True,
                enable_engrams=False,
                memory_namespace="sp7_bench_readonly",
            )
            suite = ActorBenchSuite(vm)
            suite.runTask(tid)
            res = dict(suite.results[tid])
            task_records.append(
                {
                    "kind": "actor_bench",
                    "id": tid,
                    "passed": bool(res.get("passed")),
                    "steps": int(res.get("steps", 1) or 1),
                    "elapsed_s": float(res.get("elapsed_s", 0.0) or 0.0),
                    "detail": str(res.get("detail", "")),
                }
            )

        evo_ep = endpoint[:-len("/chat/completions")] if endpoint.endswith("/chat/completions") else endpoint
        for sid in selfevo_specs:
            t0 = time.perf_counter()
            evo_res = run_self_evolution_spec(sid, mode="live", endpoint=evo_ep, model=model)
            dt = round(time.perf_counter() - t0, 2)
            passed = bool(getattr(evo_res, "succeeded", False))
            gens = getattr(evo_res, "generations", []) or []
            steps_sum = sum(int(getattr(g, "steps_used", 1) or 1) for g in gens) or 1
            task_records.append(
                {
                    "kind": "self_evo_live",
                    "id": sid,
                    "passed": passed,
                    "steps": steps_sum,
                    "elapsed_s": dt,
                    "detail": f"succeeded={passed}, gens={len(gens)}",
                }
            )

    n = max(1, len(task_records))
    pass_cnt = sum(1 for r in task_records if r["passed"])
    pass_rate = pass_cnt / n
    mean_elapsed = sum(r["elapsed_s"] for r in task_records) / n
    mean_steps = sum(r["steps"] for r in task_records) / n
    obj = compute_live_objective(pass_rate, mean_elapsed, mean_steps)
    return {
        "tasks_total": len(task_records),
        "tasks_passed": pass_cnt,
        "pass_rate": round(pass_rate, 4),
        "mean_elapsed_s": round(mean_elapsed, 2),
        "mean_steps": round(mean_steps, 2),
        "live_objective": obj,
        "records": task_records,
    }


def _next_trial_id(ledger_path: Path) -> str:
    max_num = 0
    if ledger_path.is_file():
        for ln in ledger_path.read_text(encoding="utf-8", errors="replace").splitlines():
            ln = ln.strip()
            if not ln:
                continue
            try:
                tid = str(json.loads(ln).get("trial_id", ""))
                if tid.startswith("T-") and tid[2:].isdigit():
                    max_num = max(max_num, int(tid[2:]))
            except Exception:
                continue
    return f"T-{max_num + 1:03d}"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="SP-7 Live GPU Block-C Thinking & Decoding Sweep")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8080/v1")
    parser.add_argument("--model", default="qwen3.8:latest")
    parser.add_argument("--append-ledger", default="")
    parser.add_argument("--activate", action="store_true")
    parser.add_argument("--output-json", default="")
    args = parser.parse_args(argv)

    base_knobs = get_all_effective_knobs()
    t_start = time.perf_counter()
    candidate_reports: List[Dict[str, Any]] = []

    for cand in DEFAULT_BLOCK_C_CANDIDATES:
        merged = dict(base_knobs)
        merged.update(cand["knobs"])
        print(f"[SP-7] Evaluating {cand['label']} on visible calibration tasks...", flush=True)
        train_eval = evaluate_live_split(
            merged,
            TRAIN_BENCH_TASKS,
            TRAIN_SELFEVO_SPECS,
            endpoint=args.endpoint,
            model=args.model,
        )
        candidate_reports.append(
            {
                "label": cand["label"],
                "block_c_knobs": cand["knobs"],
                "full_knobs": merged,
                "train_eval": train_eval,
            }
        )
        print(
            f"  -> {cand['label']}: passed={train_eval['tasks_passed']}/{train_eval['tasks_total']} "
            f"| mean_s={train_eval['mean_elapsed_s']}s | obj={train_eval['live_objective']}",
            flush=True,
        )

    baseline_cand = candidate_reports[0]
    winner = max(candidate_reports, key=lambda c: c["train_eval"]["live_objective"])

    print(f"[SP-7] Running untouched holdout validation on baseline ({baseline_cand['label']}) and winner ({winner['label']})...", flush=True)
    base_holdout = evaluate_live_split(
        baseline_cand["full_knobs"],
        HOLDOUT_BENCH_TASKS,
        HOLDOUT_SELFEVO_SPECS,
        endpoint=args.endpoint,
        model=args.model,
    )
    if winner["label"] == baseline_cand["label"]:
        win_holdout = base_holdout
    else:
        win_holdout = evaluate_live_split(
            winner["full_knobs"],
            HOLDOUT_BENCH_TASKS,
            HOLDOUT_SELFEVO_SPECS,
            endpoint=args.endpoint,
            model=args.model,
        )

    gate_passed = (
        win_holdout["pass_rate"] >= base_holdout["pass_rate"]
        and win_holdout["live_objective"] >= base_holdout["live_objective"]
    )
    promoted = winner if gate_passed else baseline_cand
    promoted_holdout = win_holdout if gate_passed else base_holdout

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ledger_path = Path(args.append_ledger).expanduser() if args.append_ledger else None
    ledger_entries: List[Dict[str, Any]] = []
    if ledger_path is not None:
        ledger_path.parent.mkdir(parents=True, exist_ok=True)
        for rep in candidate_reports:
            is_prom = rep["label"] == promoted["label"]
            tid = _next_trial_id(ledger_path)
            entry: Dict[str, Any] = {
                "trial_id": tid,
                "ts": now_iso,
                "subproject": "SP-7",
                "candidate": rep["label"],
                "model_target": "Qwen4-35B-A3B (:8080 live)",
                "knobs": rep["full_knobs"],
                "eval_tier": "tier1_live_gpu_actorbench_selfevo",
                "metrics": {
                    "train_pass_rate": rep["train_eval"]["pass_rate"],
                    "train_mean_s": rep["train_eval"]["mean_elapsed_s"],
                    "train_live_objective": rep["train_eval"]["live_objective"],
                    **(
                        {
                            "holdout_pass_rate": promoted_holdout["pass_rate"],
                            "holdout_mean_s": promoted_holdout["mean_elapsed_s"],
                            "holdout_live_objective": promoted_holdout["live_objective"],
                        }
                        if is_prom
                        else {}
                    ),
                },
                "status": "promoted" if is_prom else "evaluated",
            }
            with ledger_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
            ledger_entries.append(entry)

    activated = False
    if args.activate:
        prof = HarnessKnobProfile(
            model_slug="qwen3.8:64k",
            knobs=promoted["full_knobs"],
            profile_id=f"sp7_{promoted['label']}",
            score_summary={
                "train_live_objective": promoted["train_eval"]["live_objective"],
                "holdout_live_objective": promoted_holdout["live_objective"],
                "holdout_pass_rate": promoted_holdout["pass_rate"],
            },
            updated_at=now_iso,
        )
        prof.save(DEFAULT_PROFILES_DIR / "qwen3.8_64k.json")
        prof.save(DEFAULT_ACTIVE_PROFILE_PATH)
        activated = True

    summary = {
        "ok": True,
        "winner_label": winner["label"],
        "promoted_label": promoted["label"],
        "holdout_gate_passed": gate_passed,
        "activated": activated,
        "baseline_holdout": base_holdout,
        "winner_holdout": win_holdout,
        "candidates": [
            {
                "label": r["label"],
                "block_c_knobs": r["block_c_knobs"],
                "train_eval": r["train_eval"],
            }
            for r in candidate_reports
        ],
        "ledger_trials_added": [e["trial_id"] for e in ledger_entries],
        "elapsed_s": round(time.perf_counter() - t_start, 2),
    }
    if args.output_json:
        out_p = Path(args.output_json).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    from typing import Sequence  # noqa: E402
    raise SystemExit(main())
