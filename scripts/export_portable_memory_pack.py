#!/usr/bin/env python3
"""Export a strictly sanitized, privacy-audited read-only Portable Memory Pack from Neo4j.

Only exports strictly allowlisted, general engineering/coding/ML nodes:
  - Verified public `:ActorEngram` classes (`EngineeringPlaybook`)
  - Curated benchmark/ML engineering `:ActorEpisode` film reviews (`mlebench_*`, `tb2_*`, `swebench_*`)
  - Deduplicated general Actor 4.1 compiler/runtime `:ActorLearnedFix` hints

NEVER exports personal/chat episodes (`live_bilby`), host briefings, recipes, home-automation,
or private network/credential strings. Fails hard if any forbidden privacy pattern survives.
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from actorii.harness.memory_graph import ActorMemoryGraph
from actorii.harness.portable_memory import (
    PORTABLE_PACK_SCHEMA_VERSION,
    validate_portable_memory_pack_privacy,
)
from actorii.vm import ActorVM

ALLOWED_ENGRAM_NAMES = ("EngineeringPlaybook",)
ALLOWED_EPISODE_PREFIXES = ("mlebench_", "tb2_", "swebench_")

# Sanitize benign operational references so public packs contain zero host/user/repo metadata
_TEXT_SCRUB_RULES = (
    (re.compile(r"on\s+valkyrie\s+16GB\s+GPU", re.IGNORECASE), "on local 16GB GPU"),
    (re.compile(r"\bvalkyrie\b", re.IGNORECASE), "local-host"),
    (re.compile(r"/home/skippy[^\s\"'`,;)]*", re.IGNORECASE), "/workspace"),
    (re.compile(r"\bkvandixon\b", re.IGNORECASE), "maintainer"),
    (re.compile(r"\bskippy\b", re.IGNORECASE), "supervisor"),
    (re.compile(r"RDI-Foundation/[A-Za-z0-9_.-]+", re.IGNORECASE), "leaderboard-repo"),
    (re.compile(r"\b192\.168\.\d{1,3}\.\d{1,3}\b"), "127.0.0.1"),
    (re.compile(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b"), "127.0.0.1"),
)


def _scrub_text(text: str) -> str:
    s = str(text or "").strip()
    for pat, repl in _TEXT_SCRUB_RULES:
        s = pat.sub(repl, s)
    return s


def _infer_episode_tags(session_id: str, content: str) -> List[str]:
    low = f"{session_id} {content}".lower()
    tags: List[str] = []
    if session_id.startswith("mlebench_"):
        tags.extend(["mle", "kaggle", "machine_learning", "cv", "oof", "submission"])
    if session_id.startswith("tb2_"):
        tags.extend(["terminal", "shell", "linux", "cli", "build", "debug", "verification"])
    if session_id.startswith("swebench_"):
        tags.extend(["swebench", "git", "patch", "diff", "pytest", "repository", "bugfix"])
    if session_id.startswith("mlebench_") and any(
        k in low for k in ("denois", "pixel", "png", "cnn", "opencv", "morpholog", "vision", "restoration", "image-to-image")
    ):
        tags.extend(["vision", "image", "denoising", "restoration", "pixel", "opencv", "pytorch", "cnn", "rmse", "cpu"])
    if session_id.startswith("mlebench_") and any(
        k in low for k in ("tabular", "titanic", "spend", "lightgbm", "catboost", "xgboost", "group")
    ):
        tags.extend(["tabular", "gbdt", "lightgbm", "catboost", "xgboost", "features", "ensemble", "classification"])
    if session_id.startswith("mlebench_") and any(k in low for k in ("nlp", "tfidf", "text", "toxic", "sparse")):
        tags.extend(["nlp", "text", "tfidf", "sparse", "logistic"])
    if any(k in low for k in ("python3 -u", "timeout", "epoch", "wall")):
        tags.extend(["timeout", "profiling", "unbuffered", "compute_budget"])
    # Preserve order, deduplicate
    seen = set()
    out: List[str] = []
    for t in tags:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def export_pack(output_path: Path, *, max_fixes: int = 35) -> Dict[str, Any]:
    vm = ActorVM()
    g = ActorMemoryGraph(vm, namespace="default")

    # 1. Strictly allowlisted public engrams
    engrams: List[Dict[str, Any]] = []
    for name in ALLOWED_ENGRAM_NAMES:
        _, rows = g._run_cypher(
            """
            MATCH (e:ActorEngram {namespace: 'default', name: $name})
            RETURN e.name AS name,
                   coalesce(e.description, '') AS description,
                   coalesce(e.superclass, 'Object') AS superclass,
                   coalesce(e.ivars, []) AS ivars,
                   coalesce(e.signatures, []) AS signatures,
                   coalesce(e.actor_source, '') AS actor_source,
                   coalesce(e.version, 1) AS version
            LIMIT 1
            """,
            {"name": name},
            read_only=True,
        )
        for r in rows:
            src = _scrub_text(r.get("actor_source") or "")
            if not src:
                continue
            engrams.append(
                {
                    "name": str(r["name"]),
                    "description": _scrub_text(r.get("description") or ""),
                    "superclass": str(r.get("superclass") or "Object"),
                    "ivars": list(r.get("ivars") or []),
                    "signatures": list(r.get("signatures") or []),
                    "version": int(r.get("version") or 1),
                    "always_hydrate": (str(r["name"]) == "EngineeringPlaybook"),
                    "tags": ["engineering", "playbook", "verification", "builds", "forensics", "actor_vm"],
                    "actor_source": src,
                }
            )

    # 2. Strictly allowlisted curated benchmark/ML episodes
    _, ep_rows = g._run_cypher(
        """
        MATCH (ep:ActorEpisode)
        WHERE coalesce(ep.archived, false) = false
          AND (ep.session_id STARTS WITH 'mlebench_'
               OR ep.session_id STARTS WITH 'tb2_'
               OR ep.session_id STARTS WITH 'swebench_')
        RETURN ep.session_id AS session_id,
               coalesce(ep.session_date, '') AS session_date,
               coalesce(ep.turn_range, '') AS turn_range,
               ep.content AS content
        ORDER BY ep.session_date DESC, ep.session_id ASC
        """,
        {},
        read_only=True,
    )
    episodes: List[Dict[str, Any]] = []
    seen_sids = set()
    for r in ep_rows:
        sid = str(r.get("session_id") or "").strip()
        if not sid or sid in seen_sids:
            continue
        if not any(sid.startswith(p) for p in ALLOWED_EPISODE_PREFIXES):
            continue
        seen_sids.add(sid)
        clean_content = _scrub_text(r.get("content") or "")
        if not clean_content:
            continue
        episodes.append(
            {
                "session_id": sid,
                "session_date": str(r.get("session_date") or ""),
                "turn_range": str(r.get("turn_range") or ""),
                "tags": _infer_episode_tags(sid, clean_content),
                "content": clean_content,
            }
        )

    # 3. Curated deduplicated general Actor 4.1 learned fixes (syntax/compiler/runtime self-repair)
    _, fix_rows = g._run_cypher(
        """
        MATCH (lf:ActorLearnedFix)
        WHERE lf.error_summary IS NOT NULL AND lf.fixed_code IS NOT NULL
        RETURN lf.error_summary AS error_summary,
               lf.fixed_code AS fixed_code,
               coalesce(lf.created_at, 0) AS created_at
        ORDER BY created_at DESC
        LIMIT 200
        """,
        {},
        read_only=True,
    )
    learned_fixes: List[Dict[str, Any]] = []
    seen_fix_keys = set()
    for r in fix_rows:
        err_s = _scrub_text(r.get("error_summary") or "")[:220]
        fix_c = _scrub_text(r.get("fixed_code") or "")[:360]
        if not err_s or not fix_c:
            continue
        # Only keep clean Actor compiler/guardrail/syntax fixes (skip test-specific problem snippets)
        if not any(
            k in err_s
            for k in (
                "ParseError",
                "ActorGuardrailError",
                "LINT_",
                "E_UNDECLARED_IVAR",
                "Expected ",
                "Unexpected token",
                "doesNotUnderstand",
                "ZeroDivisionError",
                "IndexError",
            )
        ):
            continue
        # Check privacy per candidate so any host-specific fix is cleanly dropped
        if validate_portable_memory_pack_privacy({"e": err_s, "f": fix_c}):
            continue
        key = (err_s[:80], fix_c[:80])
        if key in seen_fix_keys:
            continue
        seen_fix_keys.add(key)
        learned_fixes.append({"error_summary": err_s, "fixed_code": fix_c})
        if len(learned_fixes) >= max_fixes:
            break

    pack = {
        "schema_version": PORTABLE_PACK_SCHEMA_VERSION,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "sanitized_public_engineering_subset",
        "engrams": engrams,
        "episodes": episodes,
        "learned_fixes": learned_fixes,
    }

    violations = validate_portable_memory_pack_privacy(pack)
    if violations:
        raise ValueError(f"PRIVACY GATE FAILED — refusing to export portable memory pack: {violations}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(pack, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return pack


def main() -> int:
    ap = argparse.ArgumentParser(description="Export sanitized portable read-only ActorII memory pack.")
    ap.add_argument(
        "--output",
        default=str(REPO_ROOT / "deploy" / "arena_adapters" / "bilby_memory_pack.json"),
        help="Output JSON path",
    )
    ap.add_argument("--max-fixes", type=int, default=35)
    args = ap.parse_args()
    out_p = Path(args.output)
    pack = export_pack(out_p, max_fixes=args.max_fixes)
    sz = out_p.stat().st_size
    print(
        f"EXPORTED_OK path={out_p} bytes={sz:,} ({sz/1024:.1f} KB) "
        f"engrams={len(pack['engrams'])} episodes={len(pack['episodes'])} "
        f"learned_fixes={len(pack['learned_fixes'])} privacy_violations=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
