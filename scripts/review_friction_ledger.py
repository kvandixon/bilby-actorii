#!/usr/bin/env python3
"""Human-in-the-Loop Production Friction & Latency Review CLI (`scripts/review_friction_ledger.py`).

Summarizes p50/p95 turn latency, token/gas spend, `/stop` interrupt durations,
and `model_fumble` vs `guardrail_policy` strikes from `~/.actorii/logs/friction_ledger.jsonl`,
plus recent smoke/transfer drill runs from `~/.actorii/logs/smoke_runs.jsonl`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from actorii.harness.friction_ledger import FrictionLedger, format_friction_summary_markdown
from actorii.harness.telemetry import resolve_actorii_state_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="Review Bilby's Production Friction Ledger & Smoke Drill History.")
    parser.add_argument("--days", type=float, default=7.0, help="Lookback window in days (default: 7)")
    parser.add_argument("--json", action="store_true", help="Emit raw JSON summary")
    args = parser.parse_args()

    state_dir = resolve_actorii_state_dir()
    ledger = FrictionLedger(state_dir / "logs" / "friction_ledger.jsonl")
    summary = ledger.summarize(days=args.days)

    smoke_path = state_dir / "logs" / "smoke_runs.jsonl"
    recent_smokes = []
    if smoke_path.is_file():
        for ln in smoke_path.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]:
            ln = ln.strip()
            if ln:
                try:
                    recent_smokes.append(json.loads(ln))
                except Exception:
                    pass

    if args.json:
        print(json.dumps({"friction": summary, "recent_smoke_runs": recent_smokes}, indent=2))
        return 0

    print(format_friction_summary_markdown(summary))
    if recent_smokes:
        print("\n🧪 **Recent Smoke & Transfer Runs (`smoke_runs.jsonl`)**")
        for sr in recent_smokes:
            badge = "✅ PASS" if sr.get("passed") else "❌ FAIL"
            mode = "smoke+transfer" if sr.get("with_transfer") else "daily-smoke"
            print(
                f"• `{sr.get('iso', '')}` [{badge}] `{mode}` (seed=`{sr.get('seed')}`, `{sr.get('total_elapsed_ms', 0):.0f} ms`)"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
