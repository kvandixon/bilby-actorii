> [!WARNING]
> This is a planning document and should not be considered as a source of truth without verification.

# Project Stabilize Bilby — Master Kanban

Updated: `2026-12-11T16:08:00-05:00` · Live GUI: `http://192.168.68.56:8085/p/bilby/` (`http://100.124.50.33:8085/p/bilby/` → **Knob Lab & Program** tab)

## Done & Verified (`9 / 9` Sub-Projects Complete — `100.0%`)
- **[SP-1] Turn-Completion & Qwen4 Parser Boundary Hardening** — `T-001` + `T-002` + `Next: <verb>` guard + `Def(self | loc)`, `now()/new()`, and `shadow_only` `EngramSelfTestError` hints.
- **[SP-2] Unified `HarnessKnobProfile` Census & Registry** — `29/29` knobs wired live across [`knobs.py`](file:///home/skippy/projects/ActorII/src/actorii/harness/knobs.py), `harness/__init__.py`, `ai.py`, `telegram_gateway.py`, `memory_graph.py`, and `wake_sleep.py`.
- **[SP-3] Tier-0 Offline Trace Replay Simulator & Failure Pareto** — [`knob_replay_bench.py`](file:///home/skippy/projects/ActorII/scripts/knob_replay_bench.py) (`1,400` turns in `~0.9s`, `0 MB` VRAM, `$0` quota).
- **[SP-4] Live "Knob Lab & Program" Tab on Valkyrie Console (`:8085/p/bilby/`)** — `/api/program` + real-time SSE `"program"` stream active on `bilby-dashboard.service`.
- **[SP-5] Block-Coordinate Ensemble Optimizer + System-1 & Live GPU Gates** — [`optimize_harness_knobs.py`](file:///home/skippy/projects/ActorII/scripts/optimize_harness_knobs.py) (`holdout: 0.8340 -> 0.8745`, System-1 `:11434` `PASS` at `90.1%`).
- **[SP-6] Base-Model Switch Auto-Calibration Playbook** — [`calibrate_model_knobs.py`](file:///home/skippy/projects/ActorII/scripts/calibrate_model_knobs.py) (`~/.actorii/active_knob_profile.json`).
- **[SP-7] Live GPU `Actor[#Bench]` Thinking-Budget & Decoding Sweep** — [`sweep_thinking_knobs_live.py`](file:///home/skippy/projects/ActorII/scripts/sweep_thinking_knobs_live.py) (`C1_crisp_focused` + `T-009` `telegram_max_failures=8`: `5/5` `Actor[#Bench]` pass, `38%` faster holdout, `10x` faster `oop_account`).
- **[SP-8] Live Multi-Party `#bilby-bbs` Engram & Relay Completion** — Bilby compiled, self-tested (`selfTest=True`), and persisted `:ActorEngram {name: "BBSChannel", version: 1}`, executed a live `askSkippy` post on `open-bbs`, and logged Jetson's offline status honestly without fabricating quotes (`9` steps, `203.1s`).
- **[SP-9] Multi-Topic FIFO Request Queue in `BilbyTelegramGateway`** — Auto-draining FIFO queue (`telegram_max_queued_updates=8`) replacing drop-on-busy in [`telegram_gateway.py`](file:///home/skippy/projects/ActorII/src/actorii/telegram_gateway.py).
