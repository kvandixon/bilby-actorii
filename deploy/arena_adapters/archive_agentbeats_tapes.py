#!/usr/bin/env python3
"""Download, archive, and forensically classify AgentBeats GitHub Actions shard tapes.

Usage:
  # Download + archive + classify a completed run:
  python3 deploy/arena_adapters/archive_agentbeats_tapes.py \
      --repo RDI-Foundation/terminal-bench-leaderboard \
      --run-id 46206277615 \
      --tunnel-log /path/to/cloudflared_tunnel.log

  # Re-parse an already-archived tape directory locally (no GitHub download):
  python3 deploy/arena_adapters/archive_agentbeats_tapes.py \
      --reparse-local /home/skippy/projects/ActorII/benchmarks/agentbeats_tapes/terminal-bench-leaderboard_run_46206277615 \
      --tunnel-log /path/to/cloudflared_tunnel.log
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import subprocess
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_GHA_CONTAINER_RE = re.compile(
    r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.\d+)?Z\s+([A-Za-z0-9_.-]+)\s+\|\s*(.*)$"
)
_TASK_START_RE = re.compile(r"\[\d+/\d+\]\s+Starting task:\s+([A-Za-z0-9_.-]+)")
_TASK_CMD_RE = re.compile(r"\[\d+/\d+\]\s+([A-Za-z0-9_.-]+):\s+\$\s+(.*)$")
_TASK_DONE_RE = re.compile(r"\[\d+/\d+\]\s+Completed task:\s+([A-Za-z0-9_.-]+)\s+[—-]\s+(.*)$")
_TASK_FAIL_RE = re.compile(r"\[\d+/\d+\]\s+Failed task:\s+([A-Za-z0-9_.-]+)\s+[—-]\s+(.*)$")
_REWARD_RE = re.compile(r"'reward'\s*:\s*([0-9.]+)|\"reward\"\s*:\s*([0-9.]+)")
_WRITEFILE_B64_RE = re.compile(r"printf %s ([A-Za-z0-9+/=]+) \| base64 -d > (\S+)")
_CF_CANCEL_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})Z\s+ERR\s+Request failed.*context canceled"
)

_NOISE_CONTAINERS = ("amber-otelcol", "amber-router", "gateway-net", "agent-net", "green-net")
_VISION_MEDIA_TASKS = {
    "chess-best-move",
    "code-from-image",
    "extract-moves-from-video",
    "video-processing",
}


def _run_gh(args: List[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["gh", *args],
        text=True,
        capture_output=True,
        check=check,
    )


def _parse_iso_sec(ts_str: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(ts_str[:19])
    except Exception:
        return None


def _load_cf_cancel_timestamps(tunnel_log_path: Optional[Path]) -> List[datetime]:
    if not tunnel_log_path or not tunnel_log_path.is_file():
        return []
    out: List[datetime] = []
    with tunnel_log_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = _CF_CANCEL_RE.match(line)
            if m:
                dt = _parse_iso_sec(m.group(1))
                if dt is not None:
                    out.append(dt)
    return out


_SOFT_WRAPPER_RE = re.compile(r'timeout(?:\s+-k\s+\d+)?\s+\d+\s+"\$_s"\s+-c\s+\'(.*?)\'\s+<\s+/dev/null')


def _summarize_cmd(cmd: str, max_len: int = 180) -> str:
    # Unwrap soft-timeout shell wrapper if present so film reviews show the real inner command
    sm = _SOFT_WRAPPER_RE.search(cmd)
    if sm:
        cmd = sm.group(1).replace("'\"'\"'", "'")
    bm = _WRITEFILE_B64_RE.search(cmd)
    if bm:
        try:
            raw = base64.b64decode(bm.group(1)).decode("utf-8", errors="replace")
            first_lines = raw.strip().replace("\n", "\\n")[:120]
            return f"[writeFile {bm.group(2)} ({len(raw)}B)] {first_lines}"
        except Exception:
            pass
    return cmd[:max_len]


def _parse_shard_log(log_text: str, shard_name: str) -> List[Dict[str, Any]]:
    tasks: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    current_task: Optional[str] = None
    last_post_ts: Dict[str, Optional[datetime]] = {}

    for raw_line in log_text.splitlines():
        line = _ANSI_RE.sub("", raw_line)
        mc_line = _GHA_CONTAINER_RE.search(line)
        if not mc_line:
            continue
        ts_str, cname, msg = mc_line.group(1), mc_line.group(2), mc_line.group(3)
        if any(noise in cname for noise in _NOISE_CONTAINERS):
            continue
        if '"GET / HTTP/1.1" 200 OK' in msg or '"GET /.well-known/agent-card.json HTTP/1.1" 200 OK' in msg:
            continue

        ts = _parse_iso_sec(ts_str)

        m_start = _TASK_START_RE.search(msg)
        if m_start:
            tname = m_start.group(1)
            current_task = tname
            if tname not in tasks:
                order.append(tname)
                tasks[tname] = {
                    "task": tname,
                    "shard": shard_name,
                    "started_at": ts_str,
                    "verify_at": None,
                    "verify_gap_sec": None,
                    "max_turn_gap_sec": 0.0,
                    "commands": [],
                    "reward": None,
                    "status": "started",
                    "error": None,
                    "signals": [],
                }
            last_post_ts[tname] = None
            continue

        if current_task is None or current_task not in tasks:
            continue

        rec = tasks[current_task]

        if cname == "c2-gateway-1":
            if '"POST /agent HTTP/1.1" 200 OK' in msg and ts is not None:
                last_post_ts[current_task] = ts
                continue

            m_cmd = _TASK_CMD_RE.search(msg)
            if m_cmd:
                tname, cmd = m_cmd.group(1), m_cmd.group(2).strip()
                target_rec = tasks.get(tname, rec)
                target_rec["commands"].append(cmd)
                lpt = last_post_ts.get(tname)
                if ts is not None and lpt is not None:
                    gap = max(0.0, (ts - lpt).total_seconds())
                    if gap > target_rec["max_turn_gap_sec"]:
                        target_rec["max_turn_gap_sec"] = round(gap, 1)
                continue

            if ": Verifying..." in msg and ts is not None:
                rec["verify_at"] = ts_str
                lpt = last_post_ts.get(current_task)
                if lpt is not None:
                    rec["verify_gap_sec"] = round(max(0.0, (ts - lpt).total_seconds()), 1)
                continue

            m_done = _TASK_DONE_RE.search(msg)
            if m_done:
                tname, detail = m_done.group(1), m_done.group(2).strip()
                target_rec = tasks.setdefault(
                    tname,
                    {
                        "task": tname,
                        "shard": shard_name,
                        "started_at": ts_str,
                        "verify_at": None,
                        "verify_gap_sec": None,
                        "max_turn_gap_sec": 0.0,
                        "commands": [],
                        "reward": None,
                        "status": "completed",
                        "error": None,
                        "signals": [],
                    },
                )
                if tname not in order:
                    order.append(tname)
                rm = _REWARD_RE.search(detail)
                if rm:
                    target_rec["reward"] = float(rm.group(1) or rm.group(2))
                target_rec["status"] = "passed" if (target_rec["reward"] or 0.0) > 0 else "failed"
                target_rec["raw_outcome"] = detail
                continue

            m_fail = _TASK_FAIL_RE.search(msg)
            if m_fail:
                tname, err = m_fail.group(1), m_fail.group(2).strip()
                target_rec = tasks.setdefault(
                    tname,
                    {
                        "task": tname,
                        "shard": shard_name,
                        "started_at": ts_str,
                        "verify_at": None,
                        "verify_gap_sec": None,
                        "max_turn_gap_sec": 0.0,
                        "commands": [],
                        "reward": 0.0,
                        "status": "error",
                        "error": err,
                        "signals": [],
                    },
                )
                if tname not in order:
                    order.append(tname)
                target_rec["status"] = "error"
                target_rec["reward"] = 0.0
                target_rec["error"] = err
                continue

        # Strict non-noise error signals from agent/green containers
        if "agent" in cname or "green" in cname:
            low = msg.lower()
            for label, needles in (
                ("http_502", ("http error 502", "502 bad gateway", "bad gateway")),
                ("http_503", ("http error 503", "network communication error", "remotedisconnected")),
                ("http_401", ("http error 401", "unauthorized")),
                ("read_timeout", ("httpcore.readtimeout", "raise timeouterror")),
                ("llm_client_error", ("valkyriellmclient failed",)),
            ):
                if any(n in low for n in needles) and label not in rec["signals"]:
                    rec["signals"].append(label)

    return [tasks[name] for name in order]


def _extract_merged_outcomes(merged_results: Optional[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    outcomes: Dict[str, Dict[str, Any]] = {}
    if not isinstance(merged_results, dict):
        return outcomes
    for res in merged_results.get("results") or []:
        if not isinstance(res, dict):
            continue
        tr = res.get("task_rewards") or {}
        if isinstance(tr, dict):
            for tname, info in tr.items():
                if isinstance(info, dict):
                    outcomes[str(tname)] = dict(info)
    return outcomes


def _classify_task(
    rec: Dict[str, Any],
    cf_cancel_times: List[datetime],
    *,
    has_tunnel_log: bool = False,
) -> Tuple[str, bool]:
    """Return `(category, cf_abort_matched)` for a parsed task record."""
    verify_dt = _parse_iso_sec(str(rec.get("verify_at") or "")) if rec.get("verify_at") else None
    cf_matched = False
    if verify_dt is not None and cf_cancel_times:
        for cts in cf_cancel_times:
            if abs((verify_dt - cts).total_seconds()) <= 3.0:
                cf_matched = True
                break

    vgap = rec.get("verify_gap_sec")
    # If an authoritative tunnel log is present with 0 CF cancels, high verify_gap is queue latency, not a CF abort.
    if has_tunnel_log and not cf_cancel_times:
        suspected_cf_timeout = False
    else:
        suspected_cf_timeout = cf_matched or (isinstance(vgap, (int, float)) and vgap >= 115.0)

    reward = float(rec.get("reward") or 0.0)
    err = str(rec.get("error") or "")
    err_low = err.lower()

    if reward > 0:
        return "passed", suspected_cf_timeout
    if err:
        if "timed out" in err_low or "timeout" in err_low:
            return "hard_cmd_timeout", cf_matched
        if any(k in err_low for k in ("503", "502", "401", "network communication", "connection")):
            return "hard_network_error", cf_matched
        return "hard_other_error", cf_matched
    if suspected_cf_timeout:
        return "tunnel_timeout_abort", cf_matched
    return "agent_failure", False


def _build_review_artifacts(
    *,
    repo: str,
    run_id: str,
    submission_id: str,
    meta: Dict[str, Any],
    merged_results: Optional[Dict[str, Any]],
    all_tasks: List[Dict[str, Any]],
    cf_cancel_times: List[datetime],
    out_dir: Path,
    has_tunnel_log: bool = False,
) -> Dict[str, Any]:
    merged_outcomes = _extract_merged_outcomes(merged_results)

    # Ensure tasks present in merged_results.json but missing from truncated shard logs still count in totals.
    seen_names = {r["task"] for r in all_tasks}
    for tname, mo in sorted(merged_outcomes.items()):
        if tname not in seen_names:
            all_tasks.append(
                {
                    "task": tname,
                    "shard": "merged_only",
                    "started_at": None,
                    "verify_at": None,
                    "verify_gap_sec": None,
                    "max_turn_gap_sec": 0.0,
                    "commands": [],
                    "reward": float(mo.get("reward") or 0.0) if "reward" in mo else 0.0,
                    "status": "error" if mo.get("error") else ("passed" if float(mo.get("reward") or 0.0) > 0 else "failed"),
                    "error": str(mo["error"]) if mo.get("error") else None,
                    "signals": [],
                }
            )

    buckets: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    passed_despite_cf = 0
    cf_exact_matches = 0

    for rec in all_tasks:
        tname = rec["task"]
        if tname in merged_outcomes:
            mo = merged_outcomes[tname]
            if "reward" in mo:
                rec["reward"] = float(mo.get("reward") or 0.0)
            if mo.get("error"):
                rec["error"] = str(mo["error"])
                rec["status"] = "error"
            elif (rec.get("reward") or 0.0) > 0:
                rec["status"] = "passed"
            else:
                rec["status"] = "failed"

        cat, cf_hit = _classify_task(rec, cf_cancel_times, has_tunnel_log=has_tunnel_log)
        rec["category"] = cat
        rec["cf_abort_correlated"] = cf_hit
        rec["vision_or_media"] = tname in _VISION_MEDIA_TASKS
        if cat == "passed" and cf_hit:
            passed_despite_cf += 1
        if cat == "tunnel_timeout_abort" and cf_hit:
            cf_exact_matches += 1
        buckets[cat].append(rec)

    total = len(all_tasks)
    passed = len(buckets["passed"])
    clean_fail = len(buckets["agent_failure"])
    cmd_to = len(buckets["hard_cmd_timeout"])
    tunnel_aborts = len(buckets["tunnel_timeout_abort"])
    net_errs = len(buckets["hard_network_error"])

    clean_denom = passed + clean_fail
    incl_cmd_to_denom = passed + clean_fail + cmd_to

    summary = {
        "repo": repo,
        "run_id": str(run_id),
        "submission_id": submission_id,
        "run_status": meta.get("status"),
        "run_conclusion": meta.get("conclusion"),
        "run_url": meta.get("url"),
        "total_tasks_parsed": total,
        "passed_count": passed,
        "official_pass_rate_pct": round((100.0 * passed / total), 2) if total else 0.0,
        "clean_non_infra_denominator": clean_denom,
        "clean_non_infra_pass_rate_pct": round((100.0 * passed / clean_denom), 2) if clean_denom else 0.0,
        "incl_cmd_timeout_denominator": incl_cmd_to_denom,
        "incl_cmd_timeout_pass_rate_pct": round((100.0 * passed / incl_cmd_to_denom), 2) if incl_cmd_to_denom else 0.0,
        "tunnel_cf_cancel_events_in_log": len(cf_cancel_times),
        "tunnel_timeout_aborts": tunnel_aborts,
        "tunnel_exact_timestamp_matches": cf_exact_matches,
        "passed_despite_cf_final_turn_abort": passed_despite_cf,
        "counts_by_category": {k: len(v) for k, v in sorted(buckets.items())},
        "merged_results_saved": merged_results is not None,
        "tasks": all_tasks,
    }
    (out_dir / "tape_summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    lines = [
        "> [!WARNING]",
        "> This is a planning document and should not be considered as a source of truth without verification.",
        "",
        f"# AgentBeats Film Review — Run `{run_id}`",
        "",
        f"- **Repo**: `{repo}`",
        f"- **Run URL**: {meta.get('url') or 'n/a'}",
        f"- **Submission ID**: `{submission_id or 'n/a'}`",
        f"- **Official Score**: **{passed} / {total}** (**{summary['official_pass_rate_pct']}%**)",
        f"- **Clean Non-Infra Pass Rate** (excluding tunnel/503/shell-timeout aborts): **{passed} / {clean_denom}** (**{summary['clean_non_infra_pass_rate_pct']}%**)",
        f"- **Pass Rate Including Agent Shell Timeouts**: **{passed} / {incl_cmd_to_denom}** (**{summary['incl_cmd_timeout_pass_rate_pct']}%**)",
        f"- **Cloudflare ~125s Tunnel Aborts**: **{tunnel_aborts}** failed tasks ({cf_exact_matches} exact ±3s tunnel-log matches) + **{passed_despite_cf}** passed tasks whose final turn still aborted",
        f"- **Category Breakdown**: `{summary['counts_by_category']}`",
        "",
        "## 1. True Clean Agent Failures (Top Priority for Bilby Self-Review)",
    ]
    if buckets["agent_failure"]:
        for r in sorted(buckets["agent_failure"], key=lambda x: x["task"]):
            tag = " [vision/media]" if r.get("vision_or_media") else ""
            lines.append(
                f"### `{r['task']}`{tag} — {len(r['commands'])} cmds, verify_gap={r.get('verify_gap_sec')}s"
            )
            if not r["commands"]:
                lines.append("- _(0 shell commands executed — exited immediately without probing container)_")
            else:
                for idx, cmd in enumerate(r["commands"], 1):
                    lines.append(f"  {idx}. `{_summarize_cmd(cmd)}`")
            lines.append("")
    else:
        lines.append("- _(none)_")
        lines.append("")

    lines.append("## 2. Agent-Triggered Shell Command Timeouts (Green-Agent Hard Aborts)")
    if buckets["hard_cmd_timeout"]:
        for r in sorted(buckets["hard_cmd_timeout"], key=lambda x: x["task"]):
            last_cmd = _summarize_cmd(r["commands"][-1]) if r["commands"] else "(none)"
            lines.append(
                f"- `{r['task']}` ({len(r['commands'])} cmds) — **{r.get('error')}** | last cmd: `{last_cmd}`"
            )
    else:
        lines.append("- _(none)_")

    lines.append("")
    lines.append("## 3. Passed Tasks (Winning Patterns to Reinforce)")
    if buckets["passed"]:
        for r in sorted(buckets["passed"], key=lambda x: x["task"]):
            cf_note = " *(CF aborted final turn after work succeeded)*" if r.get("cf_abort_correlated") else ""
            lines.append(f"- `{r['task']}` ({len(r['commands'])} cmds, {r['shard']}){cf_note}")
    else:
        lines.append("- _(none)_")

    lines.append("")
    lines.append(f"## 4. Infrastructure / Tunnel Casualties ({tunnel_aborts} CF ~125s Aborts + {net_errs} Hard 503s)")
    for r in sorted(buckets["hard_network_error"], key=lambda x: x["task"]):
        lines.append(f"- `{r['task']}` [hard_network_error] ({len(r['commands'])} cmds) err=`{r.get('error')}`")
    for r in sorted(buckets["tunnel_timeout_abort"], key=lambda x: x["task"]):
        corr = "CF±3s" if r.get("cf_abort_correlated") else f"gap={r.get('verify_gap_sec')}s"
        last_cmd = _summarize_cmd(r["commands"][-1], 110) if r["commands"] else "(none)"
        lines.append(f"- `{r['task']}` [tunnel_timeout_abort, {corr}] ({len(r['commands'])} cmds) last=`{last_cmd}`")

    (out_dir / "FILM_REVIEW.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary


def reparse_local_archive(out_dir: Path, tunnel_log: Optional[Path] = None) -> Dict[str, Any]:
    meta_path = out_dir / "run_metadata.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    merged_path = out_dir / "merged_results.json"
    merged_results = json.loads(merged_path.read_text(encoding="utf-8")) if merged_path.is_file() else None

    if tunnel_log and tunnel_log.is_file():
        dst = out_dir / "tunnel_proxy.log"
        if tunnel_log.resolve() != dst.resolve():
            shutil.copy2(tunnel_log, dst)
        effective_tunnel_log: Optional[Path] = dst
    elif (out_dir / "tunnel_proxy.log").is_file():
        effective_tunnel_log = out_dir / "tunnel_proxy.log"
    else:
        effective_tunnel_log = None

    cf_cancels = _load_cf_cancel_timestamps(effective_tunnel_log)
    shards_dir = out_dir / "shards"
    all_tasks: List[Dict[str, Any]] = []
    for sp in sorted(shards_dir.glob("*.log")):
        all_tasks.extend(_parse_shard_log(sp.read_text(encoding="utf-8", errors="replace"), sp.stem))

    head_branch = str(meta.get("headBranch") or "")
    submission_id = head_branch.replace("quick-submit-", "") if head_branch.startswith("quick-submit-") else ""
    run_id = str(meta.get("databaseId") or out_dir.name.split("_run_")[-1])
    url = str(meta.get("url") or "")
    repo = "RDI-Foundation/terminal-bench-leaderboard"
    rm = re.search(r"github\.com/([^/]+/[^/]+)/actions", url)
    if rm:
        repo = rm.group(1)

    return _build_review_artifacts(
        repo=repo,
        run_id=run_id,
        submission_id=submission_id,
        meta=meta,
        merged_results=merged_results,
        all_tasks=all_tasks,
        cf_cancel_times=cf_cancels,
        out_dir=out_dir,
        has_tunnel_log=effective_tunnel_log is not None,
    )


def archive_run(repo: str, run_id: str, out_dir: Path, tunnel_log: Optional[Path] = None) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    shards_dir = out_dir / "shards"
    shards_dir.mkdir(exist_ok=True)

    meta_cp = _run_gh([
        "run", "view", str(run_id), "-R", repo,
        "--json", "databaseId,status,conclusion,headBranch,createdAt,updatedAt,url,jobs",
    ])
    meta = json.loads(meta_cp.stdout)
    (out_dir / "run_metadata.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")

    head_branch = str(meta.get("headBranch") or "")
    submission_id = head_branch.replace("quick-submit-", "") if head_branch.startswith("quick-submit-") else ""

    merged_results: Optional[Dict[str, Any]] = None
    if submission_id:
        res_cp = _run_gh(
            ["api", f"repos/{repo}/contents/results/{submission_id}.json", "--jq", ".content"],
            check=False,
        )
        if res_cp.returncode == 0 and res_cp.stdout.strip():
            raw_json = base64.b64decode(res_cp.stdout.strip()).decode("utf-8", errors="replace")
            (out_dir / "merged_results.json").write_text(raw_json, encoding="utf-8")
            try:
                merged_results = json.loads(raw_json)
            except json.JSONDecodeError:
                pass

    if tunnel_log and tunnel_log.is_file():
        shutil.copy2(tunnel_log, out_dir / "tunnel_proxy.log")
    effective_tunnel_log = (out_dir / "tunnel_proxy.log") if (out_dir / "tunnel_proxy.log").is_file() else None
    cf_cancels = _load_cf_cancel_timestamps(effective_tunnel_log)

    all_tasks: List[Dict[str, Any]] = []
    for job in meta.get("jobs", []):
        jname = str(job.get("name") or "")
        jid = str(job.get("databaseId") or "")
        if "eval" not in jname.lower() or not jid:
            continue
        safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", jname).strip("_")
        log_cp = _run_gh(["run", "view", "--log", f"--job={jid}", "-R", repo], check=False)
        log_text = log_cp.stdout or ""
        if log_text:
            (shards_dir / f"{safe_name}_{jid}.log").write_text(log_text, encoding="utf-8")
            all_tasks.extend(_parse_shard_log(log_text, jname))

    return _build_review_artifacts(
        repo=repo,
        run_id=str(run_id),
        submission_id=submission_id,
        meta=meta,
        merged_results=merged_results,
        all_tasks=all_tasks,
        cf_cancel_times=cf_cancels,
        out_dir=out_dir,
        has_tunnel_log=effective_tunnel_log is not None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Archive and forensically classify AgentBeats shard tapes")
    parser.add_argument("--repo", default="RDI-Foundation/terminal-bench-leaderboard")
    parser.add_argument("--run-id", default="")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--reparse-local", default="", help="Re-parse an existing local archive directory")
    parser.add_argument("--tunnel-log", default="", help="Optional local cloudflared/proxy log for ±3s abort correlation")
    args = parser.parse_args()

    tunnel_log = Path(args.tunnel_log) if args.tunnel_log else None

    if args.reparse_local:
        out_dir = Path(args.reparse_local)
        summary = reparse_local_archive(out_dir, tunnel_log=tunnel_log)
    else:
        if not args.run_id:
            parser.error("--run-id is required unless --reparse-local is set")
        repo_slug = args.repo.split("/")[-1]
        out_dir = (
            Path(args.out_dir)
            if args.out_dir
            else Path("/home/skippy/projects/ActorII/benchmarks/agentbeats_tapes") / f"{repo_slug}_run_{args.run_id}"
        )
        summary = archive_run(args.repo, args.run_id, out_dir, tunnel_log=tunnel_log)

    print(json.dumps({k: v for k, v in summary.items() if k != "tasks"}, indent=2))
    print(f"ARCHIVED_TO={out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
