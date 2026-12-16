> [!WARNING]
> This is a planning document and should not be considered as a source of truth without verification.

# Program Charter: Project Stabilize Bilby (`ActorII` Compound Policy & Knob Optimization)

- **Chief Orchestrator**: Skippy (Cloud Lead Architect & Supervisor)
- **Target Subject**: Bilby (`ActorII` v4.1 Metacircular Agent Harness running `Qwen4-35B-A3B` on `valkyrie` `:8080`, 16.3 GB RTX 5070 Ti)
- **Live Observability Surfaces**:
  1. **Valkyrie Console / Bilby Oversight GUI (Real-Time SSE)**: `http://192.168.68.56:8085/p/bilby/` (LAN) · `http://100.124.50.33:8085/p/bilby/` (Tailscale) — Neo4j `:DevPlan` (`Project Stabilize Bilby`) + `:Task` cards + Knob Lab tab (`SP-4`)
  2. **Canonical Disk State**: `/home/skippy/projects/ActorII/program/` (`PROGRAM_GOAL.md`, `KANBAN.md`, `program_state.json`, `KNOB_LEDGER.jsonl`)
  3. **Neo4j Graph**: `:DevPlan {name: "Project Stabilize Bilby"}` `-[:INCLUDES]->` `:Task` nodes

---

## 1. Mathematical Formulation

Bilby is a compound neuro-symbolic policy $\pi_{\theta, \phi}(a_t \mid h_t)$ where $\theta$ are frozen quantized weights (`Qwen4-35B-A3B` in `14,609 MiB` VRAM) and $\phi \in \Phi$ is the vector of outer harness hyperparameters and Ring-0/1 structural operators. We optimize:

$$\phi^* = \arg\max_{\phi \in \Phi} \; \mathbb{E}_{\tau \sim \pi_{\theta, \phi}} \Big[ \text{Pass}(\tau) - \lambda_{\text{fp}}\,\text{PrematureStop}(\tau) - \lambda_{\text{parse}}\,\text{ParseFail}(\tau) - \lambda_{\text{lat}}\,T(\tau) - \lambda_{\text{gas}}\,G(\tau) \Big]$$

subject to hard invariants:
1. **Zero VRAM Blowout**: Peak VRAM $\le 15,000\text{ MiB}$ (`>= 1,300 MiB` free headroom on the `16,303 MiB` RTX 5070 Ti).
2. **Zero Regression Gate**: `scripts/release_gate.py` (`1,024+` pytest tests + self-evo + red-team + cognitive probes) must pass with `rc=0` before every promotion.
3. **Holdout Generalization**: All live hyperparameter tuning uses `Actor[#Bench]` visible tasks for selection and holdout tasks exclusively for validation.

---

## 2. Quota-Conserving 4-Tier Fleet Architecture

To conserve cloud quota across a long-horizon multi-subproject campaign, every task is routed to the lowest-cost tier capable of solving it:

| Tier | Engine / Model | Cloud Quota Cost | VRAM Cost | Assigned Workload |
| :--- | :--- | :--- | :--- | :--- |
| **Tier 0** | Deterministic Python Replay (`agent_trace.jsonl`) + Local CPU Specialists (`:8082` `clef-flash` & `:11434` System-1 `/v1/systemone` + `qwen2.5-coder-cpu:7b`) | **$0 (Zero)** | **0 MB** | Historical trace replay (`1,500+` steps in `<1s`), failure taxonomy clustering, System-1 candidate scoring |
| **Tier 1** | Local GPU `:8080` (`Qwen4-35B-A3B`) + `:8083` (`bilby-coder-8083`) | **$0 (Zero)** | Resident | Live `Actor[#Bench]` trial execution (`self-evo`, `cognitive`, `standard_matrix`) & Bilby self-repair runs |
| **Tier 2A** | Antigravity Subagents (`model="flash_lite"`) via `run_workflow` | **Minimal (~0.1x)** | 0 MB | High-fan-out codebase knob census, log/trace extraction, JSON/doc synchronization |
| **Tier 2B** | Antigravity Subagents (`model="flash"`) via `run_workflow` | **Low (~0.25x)** | 0 MB | Scoped feature modules (`HarnessKnobProfile`, Dashboard Knob Lab UI tab, targeted pytest suites) |
| **Tier 3** | **Skippy** (Primary Lead Model) | **Standard (1x)** | 0 MB | Chief Orchestrator, mathematical objective design, Ring-0 safety review, `deploy-bilby` gating, sub-project spawning |

---

## 3. Spawned Sub-Projects (`SP-1` through `SP-6`)

- **`SP-1` — Turn-Completion & `Qwen4` Parser Boundary Hardening *(Active — Immediate Stabilization)***:
  - *Completed (`T-001`)*: Calibrated `premature_promise_{short,max}_chars` (`260` / `4500`) & `tail_sentences` (`2`) against `1,051` historical completions (`19/19` premature stops caught, `0` false positives).
  - *In Progress (`T-002`)*: Fix the `00:37:44` combined `code!!\nCOMPLETE: <lookup note>` premature turn kill (prevent `COMPLETE:` on the same turn as an unseen read-only lookup or mid-step fetch note; add `re.MULTILINE` to trailing `COMPLETE:` splitter) + add general compile-time 1993 Actor 4.1 syntax diagnostic hint when `Def m(self) | loc {` places `| loc` outside `{ | loc | ... }`.
- **`SP-2` — Unified `HarnessKnobProfile` Registry & Codebase Census *(Wave 1 Active)***:
  - Catalog and centralize all ~25 scattered magic numbers across `harness/__init__.py`, `ai.py`, `telegram_gateway.py`, and `:ActorEngram` classes into a versioned, JSON-serializable `HarnessKnobProfile` ($\phi$) with bounds, groups, and env/file overrides.
- **`SP-3` — Tier-0 Offline Trace Replay Simulator & Pareto Failure Benchmark *(Wave 1 Active)***:
  - Build `scripts/knob_replay_bench.py` to replay historical `agent_trace.jsonl` trajectories (`1,522+` steps) in `<2s` (`0` VRAM, `$0` quota) and score candidate $\phi$ profiles on parser recovery, premature-stop precision/recall, and context-trimming retention.
- **`SP-4` — Live "Stabilization & Knob Lab" Tab in Bilby Oversight Dashboard (`:8095` / `:8085/p/bilby/`)**:
  - Extend `tools/bilby_dashboard.py` (`0` VRAM, dark theme, offline-clean) with `/api/program` + a live **Stabilization & Knob Lab** tab displaying sub-project kanban progress, active knob vector $\phi$, `KNOB_LEDGER.jsonl` trial leaderboard, and Pareto error trends.
- **`SP-5` — Block-Coordinate & Bayesian Tuning Harness (`Optuna` / Coordinate Ascent + System-1 `:11434`)**:
  - Optimize the 4 decoupled knob blocks (*A: Completion/Loop Gates*, *B: Context Budget Allocation*, *C: Decoding/Thinking Schedule*, *D: `DreamingCycle` Memory Dynamics*) using Tier-0 trace replay $\to$ Tier-1 `Actor[#Bench]` visible tasks $\to$ holdout verification.
- **`SP-6` — Model-Switch Auto-Calibration Protocol**:
  - Automated re-calibration playbook whenever `:8080` switches base models (e.g. `Qwen3.8` $\to$ `Qwen4` $\to$ future GGUFs), producing a verified model-specific `HarnessKnobProfile` before promotion.
