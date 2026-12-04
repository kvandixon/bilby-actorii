#!/usr/bin/env python3
"""Idle Wake-Sleep Consolidation Runner for Bilby (0 MB GPU VRAM).

Invoked periodically by `bilby-consolidate.timer` (or manually via CLI) to run
`ConsolidatorBridge.runConsolidationCycle()` over recent Neo4j `:ActorEpisode`
traces using `stitch-core` + `egglog` and append structured telemetry to
`~/.actorii/logs/wake_sleep.jsonl`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from actorii.classes.dictionary import Dictionary
from actorii.core import Symbol
from actorii.harness.memory_graph import ActorMemoryGraph
from actorii.harness.telemetry import resolve_actorii_state_dir
from actorii.harness.wake_sleep import ConsolidatorBridge
from actorii.vm import ActorVM


def _to_plain(val):
    if isinstance(val, Dictionary):
        raw = getattr(val, "_entries", getattr(val, "_data", {}))
        return {
            (k.name if isinstance(k, Symbol) else str(k)): _to_plain(v)
            for k, v in raw.items()
        }
    if hasattr(val, "_items") and not isinstance(val, (str, bytes, dict)):
        return [_to_plain(x) for x in val._items]
    if isinstance(val, (list, tuple)):
        return [_to_plain(x) for x in val]
    if isinstance(val, Symbol):
        return val.name
    return val


def _run_dreaming_cycle_engram(vm: ActorVM, namespace: str, dry_run: bool) -> dict:
    """Hydrate Bilby's SHA-256-verified `:ActorEngram` `DreamingCycle` under host lockdown and execute `runDreaming`."""
    t_dream = time.perf_counter()
    os.environ.setdefault("ACTORII_HOST_LOCKDOWN", "1")
    mem = ActorMemoryGraph(vm, namespace=namespace, enable_engrams=True)
    vm.global_vars.setdefault("Actor", {})["Memory"] = mem
    try:
        mem.loadEngram("DreamingCycle")
    except KeyError as exc:
        return {
            "ok": True,
            "skipped": True,
            "reason": str(exc),
            "elapsed_ms": round((time.perf_counter() - t_dream) * 1000.0, 2),
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": round((time.perf_counter() - t_dream) * 1000.0, 2),
        }

    try:
        self_test_ok = bool(vm.eval_chunk("selfTest(Actor[#DreamingCycle])!!"))
        if not self_test_ok:
            return {
                "ok": False,
                "self_test": False,
                "error": "DreamingCycle>>selfTest returned falsy",
                "elapsed_ms": round((time.perf_counter() - t_dream) * 1000.0, 2),
            }
        if dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "self_test": True,
                "elapsed_ms": round((time.perf_counter() - t_dream) * 1000.0, 2),
            }
        stats = _to_plain(vm.eval_chunk("runDreaming(Actor[#DreamingCycle])!!"))
        return {
            "ok": True,
            "dry_run": False,
            "self_test": True,
            "stats": stats,
            "elapsed_ms": round((time.perf_counter() - t_dream) * 1000.0, 2),
        }
    except Exception as exc:
        return {
            "ok": False,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": round((time.perf_counter() - t_dream) * 1000.0, 2),
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Bilby wake-sleep consolidation + DreamingCycle (0 MB GPU VRAM).")
    parser.add_argument("--max-episodes", type=int, default=40)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--skip-dreaming", action="store_true", help="Skip hydrating/executing the DreamingCycle engram.")
    parser.add_argument("--namespace", default="default")
    args = parser.parse_args()

    t0 = time.perf_counter()
    vm = ActorVM()
    bridge = ConsolidatorBridge(vm=vm, namespace=args.namespace)
    res = _to_plain(bridge.runConsolidationCycle(max_episodes=args.max_episodes, dry_run=args.dry_run))
    dreaming_res = (
        {"ok": True, "skipped": True, "reason": "--skip-dreaming"}
        if args.skip_dreaming
        else _run_dreaming_cycle_engram(vm=vm, namespace=args.namespace, dry_run=bool(args.dry_run))
    )
    record = {
        "timestamp": round(time.time(), 3),
        "namespace": args.namespace,
        "dry_run": bool(args.dry_run),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "result": res,
        "dreaming": dreaming_res,
    }

    log_dir = resolve_actorii_state_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "wake_sleep.jsonl"
    with open(log_path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, default=str) + "\n")

    print(json.dumps(record, default=str))
    return 0 if (bool(res.get("ok", True)) and bool(dreaming_res.get("ok", True))) else 1


if __name__ == "__main__":
    raise SystemExit(main())
