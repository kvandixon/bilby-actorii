> [!WARNING]
> This is a planning document and should not be considered as a source of truth without verification.

# Security Code Review Backlog — ActorII & Stack

**Logged:** 2026-11-30 (queued for immediately after the AgentBeats SWE-bench Pro submission wraps)

## Reviewer Requirement (No Self-Grading)
- **Use a different model** to perform the primary red-team / security code review (since Skippy authored most of the ActorII VM, harness, and adapters), avoiding author blind spots.
- Pair independent model findings with concrete proof-of-concept exploit tests and patch + add regression tests for every confirmed vulnerability.

## Review Scope (Priority Order)

### 0. Immediate OpSec & Perimeter Hardening (Right After Submission)
- **Honeypot & Port Forwarding:** User will disable router port forwarding; pause/stop `honeypot-decoy`, `honeypot-mgmt`, and `honeypot-dashboard` cleanly once directed, and verify no inbound public WAN exposure remains.
- **Host Listening-Port & Firewall Audit (`valkyrie`):** Audit `ss -tulpn`, `firewall-cmd --list-all`, Docker port bindings (`0.0.0.0` vs `127.0.0.1` — e.g. `firecrawl-api :3002`, `honeypot-decoy :8088`, `valkyrie-console :8085`), and SSH/Tailscale exposure.
- **Public GitHub / GHCR Exposure Check:** Scan public repos (`kvandixon/bilby-actorii`, `kvandixon/*-leaderboard`) and GHCR image layers for any leaked secrets, tokens, private IPs, local paths, or active Actions secrets; confirm `maintainer_can_modify: false` on all fork PRs and zero active Cloudflare tunnels.

### 1. Actor 4.1 Language & VM Core (`src/actorii/`) — Highest Code-Audit Priority
- **Sandbox & Ring-0 / Ring-1 Isolation:** Can untrusted Actor code escape the VM into Python, access private/dunder attributes, mutate `vm.global_vars` / `Actor` pool, bypass `lock_system_singletons`, or hijack host bridges?
- **Parser, Compiler, Linter & Bytecode Safety:** Malformed AST/bytecode handling, stack/frame corruption, unbounded recursion, gas-limit bypasses, memory exhaustion / DoS vectors, unsafe `eval_chunk` / dynamic compilation paths.
- **Metacircular & Self-Modification Boundaries:** Dynamic class/method mutation, engram loading/execution, capability escalation across scopes or namespaces.
- **Bridge & Serialization Surface:** Type confusion across Python↔Actor bridge boundaries, argument injection, path traversal, shell quoting, and exception leakage.

### 2. Cognitive Harness, Engrams & Memory (`src/actorii/harness*`, Neo4j / Hindsight)
- Prompt-injection persistence into `:ActorEpisode`, `:ActorLearnedFix`, or executable `:ActorEngram` definitions.
- Cypher injection / parameter binding hygiene in Neo4j queries.
- Privilege boundaries when Bilby executes self-evolved Ring-1 hooks or engrams.

### 3. Adapters, Tunnels & Runtime Ops (`deploy/arena_adapters/`, Docker, Telegram)
- `agentbeats_purple_agent.py`: A2A input parsing, sibling Docker container execution & cleanup, `docker.sock` exposure, shell command wrapping, base64 chunked writes, diff extraction.
- `valkyrie_llm_tunnel.py`: Bearer auth timing/validation, SSE streaming DoS/connection limits, request body bounds, header forwarding, error leakage.
- Local operational bridges (`ask-actorii`, Telegram service, container boundaries).

## Status (2026-11-30 — COMPLETED)
- [x] **Priority 0 (OpSec & Perimeter):** Router port forwarding disabled, honeypot stack stopped (`:8088` & `:8096` closed), leftover `AGENT_AGENT_LLM` Actions secret deleted (`0` secrets across all 3 public repos), PRs #148 & #179 locked (`maintainer_can_modify: false`), `0` active Cloudflare tunnels.
- [x] **Independent Multi-Model Review:** Completed via local `qwen3.8-27b` (`:8080`, 16 slices) + 2 zero-context read-only reviewers.
- [x] **Wave 1 (Actor 4.1 Language & VM Core):** Patched all 5 `CRITICAL` VM escapes & 6 `HIGH` lock/linter/OOM/deserializer bugs across `vm.py`, `core/`, `bridge/`, `concurrency.py`, `linter.py`, `image.py`, and `parser/`.
- [x] **Wave 2 (Harness, Bridges, Memory, Gateways & XSS):** Patched all 6 `CRITICAL` + 4 `HIGH` bugs across `host_bridge.py`, `ansible_ops.py`, `twins.py`, `memory_graph.py`, `valkyrie_llm_tunnel.py`, `telegram_gateway.py`, `display/html5.py`, `classes/thermopro.py`, and `tools/bilby_dashboard.py`.
- [x] **Wave 3 (Defense-in-Depth & Host Hardening):** Added Engram HMAC + zero-command hydration, zero-bridge Reflex VM, Ring-1 control ivar locks + `ACTORII_DISABLE_SELF_EVOLVE=1` in linter, centralized `redact_secrets()`, `0o700`/`0o600` + POSIX ACL socket bridge, bounded tunnel concurrency & 64 KiB proxy header limit, `:8082` confidence floor, O(n) parser escape scan, Tailscale-bound `exposeLanPort` + `docker0` SSRF guard, scrubbed personal Tailscale IP in `grammar_graph.py`, and rebound `valkyrie` `:3002`, `:8095`, `:8091`, and `/tmp/actorii-llm-bridge`.
- [x] **Verification:** `24 / 24` security regression tests (`tests/test_security_audit_regressions.py`), `965 passed, 3 skipped, 0 failed` (`scripts/release_gate.py --tier fast` PASS).

### Optional Future Host Decisions (Left Untouched Intentionally)
- Review root/GNOME host listeners if you ever want them tightened too: `ollama :11434` (`OLLAMA_HOST=0.0.0.0`), `cockpit :9090`, `gnome-remote-desktop :3389`, and `gnome-user-share :45773`.
