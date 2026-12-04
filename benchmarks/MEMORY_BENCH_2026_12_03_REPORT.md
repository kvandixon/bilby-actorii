# Bilby Independent Memory & DreamingCycle v16 Evaluation (2026-12-03)

- **Elapsed:** `1113.1s` | **Live Engine:** `:8080` (`Strata Inkling-2-Mini-SQ-15`) + Neo4j `:7474` + `:8084` embeddings
- **Cold-Boot `DreamingCycle v16` (`ACTORII_HOST_LOCKDOWN=1`):** `{'ok': True, 'self_test': True}`
- **Harness Hygiene Across `69` Live Turns:** premature-`COMPLETE:` = `0`, `/* Executed */` poison = `0`, runtime errors = `0`, multi-step `recallEpisodes` turns = `62`

## Track 1: Unseen LongMemEval + LoCoMo (34 Tasks)
- **Overall:** **23/34 (67.6%)**
- **LongMemEval (24 unseen):** `16/24 (66.7%)`
- **LoCoMo (10 unseen, convs 1–2):** `7/10 (70.0%)`

## Track 2: MemoryAgentBench Conflict Resolution (ICLR 2026, 15 Multi-Hop Tasks)
- **Score:** **3/15 (20.0%)**

## Track 3: Noisy-Memory DreamingCycle v16 A/B (10 Tasks, 3x Dups + 15 Stale Distractors)
- **DreamingCycle OFF:** `7/10 (70.0%)` (avg `106.1` active eps)
- **DreamingCycle ON:** `7/10 (70.0%)` (avg `81.2` active eps, `99` dupes merged)
