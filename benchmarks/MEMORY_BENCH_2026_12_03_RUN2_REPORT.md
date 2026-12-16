# Bilby Independent Memory & DreamingCycle v16 Evaluation (2026-12-03)

- **Elapsed:** `1357.5s` | **Live Engine:** `:8080` (`Strata Inkling-2-Mini-SQ-15`) + Neo4j `:7474` + `:8084` embeddings
- **Cold-Boot `DreamingCycle v16` (`ACTORII_HOST_LOCKDOWN=1`):** `{'ok': True, 'self_test': True}`
- **Harness Hygiene Across `69` Live Turns:** premature-`COMPLETE:` = `0`, `/* Executed */` poison = `0`, runtime errors = `0`, multi-step `recallEpisodes` turns = `61`

## Track 1: Unseen LongMemEval + LoCoMo (34 Tasks)
- **Overall:** **21/34 (61.8%)**
- **LongMemEval (24 unseen):** `15/24 (62.5%)`
- **LoCoMo (10 unseen, convs 1–2):** `6/10 (60.0%)`

## Track 2: MemoryAgentBench Conflict Resolution (ICLR 2026, 15 Multi-Hop Tasks)
- **Score:** **3/15 (20.0%)**

## Track 3: Noisy-Memory DreamingCycle v16 A/B (10 Tasks, 3x Dups + 15 Stale Distractors)
- **DreamingCycle OFF:** `8/10 (80.0%)` (avg `106.1` active eps)
- **DreamingCycle ON:** `4/10 (40.0%)` (avg `81.3` active eps, `98` dupes merged)
