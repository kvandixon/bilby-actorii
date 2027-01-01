#!/usr/bin/env python3
"""SP-6: Model-Switch Auto-Calibration Protocol (`calibrate_model_knobs.py`).

Queries the live `:8080/v1/models` endpoint (or uses `--model-slug`), executes SP-5
`optimize_harness_knobs` (`train` 70% -> `holdout` 30% generalization gate requiring
`holdout_score >= baseline_holdout_score`), saves a versioned profile under
`~/.actorii/knob_profiles/<sanitized_slug>.json`, and optionally promotes it to
`~/.actorii/active_knob_profile.json` when `--activate` is passed.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, Optional, Sequence
from urllib import request as url_request

_SCRIPTS_DIR = Path(__file__).resolve().parent
_SRC = _SCRIPTS_DIR.parent / "src"
for _p in (str(_SRC), str(_SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from actorii.harness.knobs import (  # noqa: E402
    DEFAULT_ACTIVE_PROFILE_PATH,
    DEFAULT_PROFILES_DIR,
    HarnessKnobProfile,
)
import knob_replay_bench as krb  # noqa: E402
import optimize_harness_knobs as opt  # noqa: E402

DEFAULT_MODELS_ENDPOINT = "http://127.0.0.1:8080/v1/models"


def sanitize_model_slug(slug: str) -> str:
    """Convert a model identifier into a safe filesystem stem."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(slug or "").strip()).strip("._-")
    return cleaned or "default"


def query_live_model_slug(
    endpoint: str = DEFAULT_MODELS_ENDPOINT,
    timeout_s: float = 3.0,
) -> str:
    """Query an OpenAI-compatible `/v1/models` endpoint and extract the active model slug."""
    req = url_request.Request(endpoint, method="GET")
    try:
        with url_request.urlopen(req, timeout=timeout_s) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        raise RuntimeError(f"Failed to query live model endpoint {endpoint}: {exc}") from exc

    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list) and data and isinstance(data[0], dict):
            first = data[0]
            mid = str(first.get("id") or "").strip()
            if mid and mid.lower() != "default":
                return mid
            aliases = first.get("aliases")
            if isinstance(aliases, list):
                for alias in aliases:
                    a_str = str(alias or "").strip()
                    if a_str and a_str.lower() != "default":
                        return a_str
            if mid:
                return mid
        models = payload.get("models")
        if isinstance(models, list) and models and isinstance(models[0], dict):
            m_name = str(models[0].get("model") or models[0].get("name") or "").strip()
            if m_name:
                return m_name

    raise RuntimeError(f"No model identifier returned by {endpoint}")


def calibrate_model_knobs(
    *,
    model_slug: Optional[str] = None,
    endpoint: str = DEFAULT_MODELS_ENDPOINT,
    trace_path: Path = krb.DEFAULT_TRACE_PATH,
    profiles_dir: Path = DEFAULT_PROFILES_DIR,
    active_profile_path: Path = DEFAULT_ACTIVE_PROFILE_PATH,
    activate: bool = False,
    seed: int = 42,
    lhs_samples: int = 12,
    rounds: int = 2,
    system1_check: bool = False,
    system1_url: str = "http://127.0.0.1:11434",
    append_ledger: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run SP-6 calibration, enforce holdout generalization gate, and persist profile."""
    resolved_slug = str(model_slug).strip() if model_slug else query_live_model_slug(endpoint)
    sanitized_slug = sanitize_model_slug(resolved_slug)

    opt_res = opt.optimize_harness_knobs(
        trace_path=trace_path,
        model_slug=resolved_slug,
        seed=seed,
        lhs_samples=lhs_samples,
        rounds=rounds,
        system1_check=system1_check,
        system1_url=system1_url,
    )

    holdout_score = float(opt_res["holdout_metrics"]["objective_score"])
    baseline_holdout_score = float(opt_res["baseline_holdout_metrics"]["objective_score"])
    gate_passed = holdout_score >= baseline_holdout_score

    prof_dict = opt_res["profile"]
    prof = HarnessKnobProfile(
        model_slug=resolved_slug,
        knobs=prof_dict["knobs"],
        profile_id=prof_dict["profile_id"],
        score_summary=prof_dict["score_summary"],
        updated_at=prof_dict["updated_at"],
    )

    versioned_path: Optional[Path] = None
    promoted_active_path: Optional[Path] = None
    if gate_passed:
        target_dir = Path(profiles_dir).expanduser()
        versioned_path = prof.save(target_dir / f"{sanitized_slug}.json")
        if activate:
            promoted_active_path = prof.save(Path(active_profile_path).expanduser())

    ledger_entry: Optional[Dict[str, Any]] = None
    if append_ledger is not None:
        ledger_entry = opt.append_knob_ledger(
            Path(append_ledger),
            subproject="SP-6",
            model_target=resolved_slug,
            knobs=prof.knobs,
            train_metrics=opt_res["train_metrics"],
            holdout_metrics=opt_res["holdout_metrics"],
            baseline_holdout_score=baseline_holdout_score,
            status="promoted" if gate_passed else "rejected",
        )

    return {
        "model_slug": resolved_slug,
        "sanitized_slug": sanitized_slug,
        "gate_passed": gate_passed,
        "activated": bool(gate_passed and activate),
        "baseline_holdout_score": baseline_holdout_score,
        "holdout_score": holdout_score,
        "train_score": float(opt_res["train_metrics"]["objective_score"]),
        "versioned_profile_path": str(versioned_path) if versioned_path else None,
        "active_profile_path": str(promoted_active_path) if promoted_active_path else None,
        "changed_knobs": opt_res["changed_knobs"],
        "system1_check": opt_res["system1_check"],
        "ledger_entry": ledger_entry,
        "elapsed_ms": opt_res["elapsed_ms"],
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SP-6 Model-Switch Auto-Calibration Protocol")
    p.add_argument("--endpoint", default=DEFAULT_MODELS_ENDPOINT, help="Live /v1/models URL")
    p.add_argument("--model-slug", default=None, help="Explicit model slug (skips /v1/models query)")
    p.add_argument("--trace-path", default=str(krb.DEFAULT_TRACE_PATH), help="Path to agent_trace.jsonl")
    p.add_argument("--profiles-dir", default=str(DEFAULT_PROFILES_DIR), help="Directory for versioned profiles")
    p.add_argument(
        "--active-profile-path",
        default=str(DEFAULT_ACTIVE_PROFILE_PATH),
        help="Path for active_knob_profile.json when --activate is passed",
    )
    p.add_argument("--activate", action="store_true", help="Write winning profile to active_knob_profile.json")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--lhs-samples", type=int, default=12)
    p.add_argument("--rounds", type=int, default=2)
    p.add_argument("--system1-check", action="store_true")
    p.add_argument("--system1-url", default="http://127.0.0.1:11434")
    p.add_argument("--append-ledger", default=None, help="Optional KNOB_LEDGER.jsonl path to append trial record")
    p.add_argument("--output-json", default=None, help="Optional path to write JSON summary")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = calibrate_model_knobs(
            model_slug=args.model_slug,
            endpoint=args.endpoint,
            trace_path=Path(args.trace_path),
            profiles_dir=Path(args.profiles_dir),
            active_profile_path=Path(args.active_profile_path),
            activate=bool(args.activate),
            seed=args.seed,
            lhs_samples=args.lhs_samples,
            rounds=args.rounds,
            system1_check=bool(args.system1_check),
            system1_url=args.system1_url,
            append_ledger=Path(args.append_ledger) if args.append_ledger else None,
        )
    except RuntimeError as exc:
        print(json.dumps({"error": str(exc), "gate_passed": False}, indent=2), file=sys.stderr)
        return 2

    text = json.dumps(summary, indent=2)
    if args.output_json:
        out_p = Path(args.output_json).expanduser()
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if summary["gate_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
