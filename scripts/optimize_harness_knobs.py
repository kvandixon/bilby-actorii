#!/usr/bin/env python3
"""SP-5: Block-Coordinate + Deterministic Latin-Hypercube Knob Optimizer (`optimize_harness_knobs.py`).

Optimizes the `tier0_replayable` harness hyperparameters across decoupled blocks:
  - `A_gates`: turn-completion gates and failure/step caps
  - `B_context`: observation window budgets, action compaction, ledger & KV epoch caps
  - `C_decoding`: duplicate-retry temperature & presence penalty
  - `D_memory`: hybrid recall weights & top-k

Search runs exclusively on the chronological 70% `train` split of `knob_replay_bench`,
then validates the winning `HarnessKnobProfile` on the untouched 30% `holdout` split.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
from urllib import error as url_error
from urllib import request as url_request

_SCRIPTS_DIR = Path(__file__).resolve().parent
_SRC = _SCRIPTS_DIR.parent / "src"
for _p in (str(_SRC), str(_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from actorii.harness.knobs import (  # noqa: E402
    HARNESS_KNOB_SPECS,
    HarnessKnobProfile,
    KnobNumber,
    get_all_effective_knobs,
)
import knob_replay_bench as krb  # noqa: E402

OPTIMIZATION_BLOCKS: Tuple[str, ...] = ("A_gates", "B_context", "C_decoding", "D_memory")

_GATE_REPLAY_KNOBS: Tuple[str, ...] = (
    "premature_promise_short_chars",
    "premature_promise_max_chars",
    "premature_promise_tail_sentences",
    "incomplete_thought_short_chars",
    "strip_premature_combined_complete",
)


def _coerce_knob(name: str, val: Any) -> KnobNumber:
    spec = HARNESS_KNOB_SPECS[name]
    lo, hi = spec["bounds"]
    if spec.get("type") == "float" or isinstance(spec["default"], float):
        return round(float(max(float(lo), min(float(hi), float(val)))), 6)
    return int(max(int(lo), min(int(hi), int(round(float(val))))))


def _block_knobs(group: str) -> List[str]:
    return [
        name
        for name, spec in HARNESS_KNOB_SPECS.items()
        if spec.get("group") == group and spec.get("tier0_replayable", False)
    ]


def _latin_hypercube_samples(
    knob_names: Sequence[str],
    n_samples: int,
    rng: random.Random,
) -> List[Dict[str, KnobNumber]]:
    """Generate deterministic Latin-Hypercube samples within each knob's declared bounds."""
    if not knob_names or n_samples <= 0:
        return []
    per_knob_strata: Dict[str, List[KnobNumber]] = {}
    for name in knob_names:
        spec = HARNESS_KNOB_SPECS[name]
        lo, hi = spec["bounds"]
        strata_vals: List[KnobNumber] = []
        span = float(hi) - float(lo)
        for i in range(n_samples):
            u = (i + rng.random()) / float(n_samples)
            raw_v = float(lo) + u * span
            strata_vals.append(_coerce_knob(name, raw_v))
        rng.shuffle(strata_vals)
        per_knob_strata[name] = strata_vals

    samples: List[Dict[str, KnobNumber]] = []
    for idx in range(n_samples):
        samples.append({name: per_knob_strata[name][idx] for name in knob_names})
    return samples


def _coordinate_candidates(name: str, current_val: KnobNumber) -> List[KnobNumber]:
    """Build deterministic multi-scale refinement candidates around `current_val`."""
    spec = HARNESS_KNOB_SPECS[name]
    lo, hi = spec["bounds"]
    default_val = _coerce_knob(name, spec["default"])
    is_float = spec.get("type") == "float" or isinstance(spec["default"], float)
    span = float(hi) - float(lo)

    cands: List[KnobNumber] = [_coerce_knob(name, current_val), default_val]
    if not is_float and int(span) <= 12:
        for v in range(int(lo), int(hi) + 1):
            cands.append(v)
    else:
        for frac in (-0.30, -0.15, -0.07, -0.03, 0.03, 0.07, 0.15, 0.30):
            cands.append(_coerce_knob(name, float(current_val) + frac * span))
        for q in (0.15, 0.35, 0.50, 0.65, 0.85):
            cands.append(_coerce_knob(name, float(lo) + q * span))

    deduped: List[KnobNumber] = []
    seen: set[KnobNumber] = set()
    for c in cands:
        if c not in seen:
            seen.add(c)
            deduped.append(c)
    return deduped


def check_system1_endpoint(
    base_url: str = "http://127.0.0.1:11434",
    timeout_s: float = 2.0,
) -> Dict[str, Any]:
    """Query local Ollama `/api/tags` and optional `/v1/systemone` without mocking scores."""
    base = base_url.rstrip("/")
    info: Dict[str, Any] = {
        "base_url": base,
        "tags_reachable": False,
        "models": [],
        "systemone_reachable": False,
        "systemone_status": None,
        "errors": [],
    }

    try:
        req = url_request.Request(f"{base}/api/tags", method="GET")
        with url_request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            info["tags_reachable"] = True
            models = payload.get("models") if isinstance(payload, dict) else []
            if isinstance(models, list):
                info["models"] = [
                    str(m.get("name") or m.get("model") or "")
                    for m in models[:12]
                    if isinstance(m, dict)
                ]
    except Exception as exc:
        info["errors"].append(f"/api/tags: {exc}")

    try:
        body = json.dumps({"probe": "systemone_health"}).encode("utf-8")
        req2 = url_request.Request(
            f"{base}/v1/systemone",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with url_request.urlopen(req2, timeout=timeout_s) as resp2:
            info["systemone_status"] = int(getattr(resp2, "status", 200))
            info["systemone_reachable"] = 200 <= info["systemone_status"] < 300
    except url_error.HTTPError as he:
        info["systemone_status"] = int(he.code)
        info["errors"].append(f"/v1/systemone HTTP {he.code}")
    except Exception as exc:
        info["errors"].append(f"/v1/systemone: {exc}")

    return info


def append_knob_ledger(
    ledger_path: Path,
    *,
    subproject: str,
    model_target: str,
    knobs: Mapping[str, KnobNumber],
    train_metrics: Mapping[str, Any],
    holdout_metrics: Mapping[str, Any],
    baseline_holdout_score: float,
    status: str,
) -> Dict[str, Any]:
    """Append a structured trial record to `KNOB_LEDGER.jsonl`."""
    p = Path(ledger_path).expanduser()
    p.parent.mkdir(parents=True, exist_ok=True)
    max_num = -1
    if p.is_file():
        for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                rec = json.loads(s)
                tid = str(rec.get("trial_id") or "")
                if tid.startswith("T-") and tid[2:].isdigit():
                    max_num = max(max_num, int(tid[2:]))
            except Exception:
                continue

    next_id = f"T-{max_num + 1:03d}"
    entry = {
        "trial_id": next_id,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "subproject": subproject,
        "model_target": model_target,
        "knobs": dict(knobs),
        "eval_tier": "tier0_trace_replay_70_30",
        "metrics": {
            "train_objective": train_metrics.get("objective_score"),
            "holdout_objective": holdout_metrics.get("objective_score"),
            "baseline_holdout_objective": round(float(baseline_holdout_score), 6),
            "train_subscores": train_metrics.get("subscores"),
            "holdout_subscores": holdout_metrics.get("subscores"),
        },
        "status": status,
    }
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry) + "\n")
    return entry


def optimize_harness_knobs(
    trace_path: Path = krb.DEFAULT_TRACE_PATH,
    *,
    initial_knobs: Optional[Mapping[str, KnobNumber]] = None,
    model_slug: str = "default",
    seed: int = 42,
    lhs_samples: int = 12,
    rounds: int = 2,
    system1_check: bool = False,
    system1_url: str = "http://127.0.0.1:11434",
) -> Dict[str, Any]:
    """Run LHS + Block-Coordinate refinement on 70% `train`, validate on 30% `holdout`."""
    t0 = time.perf_counter()
    rng = random.Random(seed)

    turns = krb.load_trace_turns(trace_path)
    train_turns, holdout_turns = krb.split_turns_chronological(turns, train_ratio=0.70)
    train_prep = krb.prepare_trace_split("train", train_turns)
    holdout_prep = krb.prepare_trace_split("holdout", holdout_turns)

    baseline_knobs: Dict[str, KnobNumber] = get_all_effective_knobs()
    if initial_knobs:
        for k, v in initial_knobs.items():
            if k in HARNESS_KNOB_SPECS and v is not None:
                baseline_knobs[k] = _coerce_knob(k, v)

    gate_cache: Dict[Tuple[KnobNumber, ...], Dict[str, Any]] = {}
    eval_count = 0

    def eval_train(cand: Mapping[str, KnobNumber]) -> Dict[str, Any]:
        nonlocal eval_count
        eval_count += 1
        gkey = tuple(cand[k] for k in _GATE_REPLAY_KNOBS)
        if gkey not in gate_cache:
            gate_cache[gkey] = krb.score_gate_block(train_prep, cand)
        return krb.evaluate_prepared_split(train_prep, cand, cached_gate_metrics=gate_cache[gkey])

    baseline_train = eval_train(baseline_knobs)
    baseline_holdout = krb.evaluate_prepared_split(holdout_prep, baseline_knobs)

    best_knobs = dict(baseline_knobs)
    best_train = baseline_train
    best_score = float(best_train["objective_score"])
    block_history: List[Dict[str, Any]] = []

    # Phase 1: Deterministic Latin-Hypercube exploration per block on train split
    for block in OPTIMIZATION_BLOCKS:
        b_knobs = _block_knobs(block)
        before_block_score = best_score
        for sample in _latin_hypercube_samples(b_knobs, lhs_samples, rng):
            cand = dict(best_knobs)
            cand.update(sample)
            m = eval_train(cand)
            sc = float(m["objective_score"])
            if sc > best_score + 1e-7:
                best_score = sc
                best_knobs = cand
                best_train = m
        block_history.append(
            {
                "phase": "lhs",
                "block": block,
                "score_before": round(before_block_score, 6),
                "score_after": round(best_score, 6),
            }
        )

    # Phase 2: Block-coordinate refinement passes on train split (prefer default on ties)
    for r_idx in range(max(1, rounds)):
        for block in OPTIMIZATION_BLOCKS:
            b_knobs = _block_knobs(block)
            before_block_score = best_score
            for kname in b_knobs:
                default_val = _coerce_knob(kname, HARNESS_KNOB_SPECS[kname]["default"])
                for cand_val in _coordinate_candidates(kname, best_knobs[kname]):
                    if cand_val == best_knobs[kname]:
                        continue
                    cand = dict(best_knobs)
                    cand[kname] = cand_val
                    m = eval_train(cand)
                    sc = float(m["objective_score"])
                    is_better = sc > best_score + 1e-7
                    is_tie_to_default = (cand_val == default_val) and (sc >= best_score - 1e-7)
                    if is_better or is_tie_to_default:
                        best_score = sc
                        best_knobs = cand
                        best_train = m
            block_history.append(
                {
                    "phase": f"coord_round_{r_idx + 1}",
                    "block": block,
                    "score_before": round(before_block_score, 6),
                    "score_after": round(best_score, 6),
                }
            )

    # Phase 3: Evaluate winning configuration on untouched 30% holdout split
    best_holdout = krb.evaluate_prepared_split(holdout_prep, best_knobs)
    base_hold_score = float(baseline_holdout["objective_score"])
    best_hold_score = float(best_holdout["objective_score"])
    holdout_gate_passed = best_hold_score >= base_hold_score

    changed_knobs = {
        k: {"before": baseline_knobs[k], "after": best_knobs[k]}
        for k in HARNESS_KNOB_SPECS
        if best_knobs[k] != baseline_knobs[k]
    }

    sys1_meta = check_system1_endpoint(system1_url) if system1_check else None

    ts_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    profile = HarnessKnobProfile(
        model_slug=model_slug,
        knobs=best_knobs,
        profile_id=f"sp5-{model_slug}-{ts_iso}",
        score_summary={
            "train_objective": best_train["objective_score"],
            "holdout_objective": best_holdout["objective_score"],
            "baseline_train_objective": baseline_train["objective_score"],
            "baseline_holdout_objective": baseline_holdout["objective_score"],
            "holdout_gate_passed": holdout_gate_passed,
            "train_subscores": best_train["subscores"],
            "holdout_subscores": best_holdout["subscores"],
        },
        updated_at=ts_iso,
    )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "trace_path": str(Path(trace_path).expanduser()),
        "model_slug": model_slug,
        "seed": seed,
        "evaluations": eval_count,
        "baseline_train_metrics": baseline_train,
        "baseline_holdout_metrics": baseline_holdout,
        "train_metrics": best_train,
        "holdout_metrics": best_holdout,
        "holdout_gate_passed": holdout_gate_passed,
        "changed_knobs": changed_knobs,
        "block_history": block_history,
        "system1_check": sys1_meta,
        "profile": profile.to_dict(),
        "elapsed_ms": elapsed_ms,
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SP-5 Block-Coordinate + LHS Harness Knob Optimizer")
    p.add_argument("--trace-path", default=str(krb.DEFAULT_TRACE_PATH), help="Path to agent_trace.jsonl")
    p.add_argument("--model-slug", default="default", help="Target base LLM slug for profile metadata")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--lhs-samples", type=int, default=12, help="LHS samples per block on train split")
    p.add_argument("--rounds", type=int, default=2, help="Coordinate refinement passes")
    p.add_argument("--system1-check", action="store_true", help="Probe local :11434 /api/tags and /v1/systemone")
    p.add_argument("--system1-url", default="http://127.0.0.1:11434")
    p.add_argument("--save-profile", default=None, help="Optional path to save winning HarnessKnobProfile JSON")
    p.add_argument("--append-ledger", default=None, help="Optional KNOB_LEDGER.jsonl path to append trial record")
    p.add_argument("--output-json", default=None, help="Optional path to write full optimization summary")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    result = optimize_harness_knobs(
        Path(args.trace_path),
        model_slug=args.model_slug,
        seed=args.seed,
        lhs_samples=args.lhs_samples,
        rounds=args.rounds,
        system1_check=args.system1_check,
        system1_url=args.system1_url,
    )

    if args.save_profile:
        prof_dict = result["profile"]
        prof = HarnessKnobProfile(
            model_slug=prof_dict["model_slug"],
            knobs=prof_dict["knobs"],
            profile_id=prof_dict["profile_id"],
            score_summary=prof_dict["score_summary"],
            updated_at=prof_dict["updated_at"],
        )
        saved_p = prof.save(args.save_profile)
        result["saved_profile_path"] = str(saved_p)

    if args.append_ledger:
        status = "promoted" if result["holdout_gate_passed"] else "rejected"
        ledger_entry = append_knob_ledger(
            Path(args.append_ledger),
            subproject="SP-5",
            model_target=args.model_slug,
            knobs=result["profile"]["knobs"],
            train_metrics=result["train_metrics"],
            holdout_metrics=result["holdout_metrics"],
            baseline_holdout_score=float(result["baseline_holdout_metrics"]["objective_score"]),
            status=status,
        )
        result["ledger_entry"] = ledger_entry

    text = json.dumps(result, indent=2)
    if args.output_json:
        out_p = Path(args.output_json).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
