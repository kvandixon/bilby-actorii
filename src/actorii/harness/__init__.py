"""Metacircular Actor-Native Agent Harness Subsystem (`actorii.harness`).

Loads `agent_harness.act` (written in authentic 1993 Whitewater Actor 4.1 syntax)
into the `ActorVM` bytecode image and bridges a capability-gated `VMSandboxBridge`
(`Actor[#Sandbox]`) so the Actor-native `AgentHarness` (`Actor[#Harness]`) can:
- Orchestrate multi-step ReAct loops (`step`, `runGoal`) in compiled VM bytecode.
- Run speculative copy-on-write dry-runs (`dryRun` -> `evalShadow`).
- Statically lint code chunks (`lint` -> `lintChunk`) into Tier 0 / Tier 1 / Tier 2.
- Enforce per-step opcode gas budgets (`gasLimit`) and a 3-strike circuit breaker.
- Self-correct across steps when a lint, gas, or runtime error rolls back a step.
"""

from __future__ import annotations

import json
import os
import re
import time
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from actorii.ai import ValkyrieLLMClient
from actorii.bridge import actor_bridge, actor_command, actor_query
from actorii.classes.agent import Agent
from actorii.classes.collections import ActorArray, ActorOrderedCollection
from actorii.classes.concurrency import ActorThreadPoolTwin
from actorii.classes.dictionary import Dictionary
from actorii.classes.stdlib import CodecBridge
from actorii.classes.vats import VatSupervisorBridge
from actorii.core import ActorClass, ActorObject, Symbol
from actorii.guardrails.fileout import ActorFileOutManager
from actorii.guardrails.linter import (
    PROTECTED_SYSTEM_CLASSES,
    RING1_MUTABLE_HARNESS_SELECTORS,
    ActorLinter,
    RiskTier,
)
from actorii.harness.active_planner import ActivePlannerBridge
from actorii.harness.analogy_engine import AnalogyEngineBridge
from actorii.harness.ansible_ops import AnsibleOpsBridge
from actorii.harness.asp_solver import ASPSolverBridge
from actorii.harness.local_coder import LocalCoderBridge
from actorii.harness.wake_sleep import ConsolidatorBridge
from actorii.harness.benchmark import BENCHMARK_TASKS, ActorBenchSuite
from actorii.harness.grammar_graph import ActorGrammarGraph
from actorii.harness.host_bridge import HostWorkspaceBridge, VMReflectionBridge, is_host_lockdown
from actorii.harness.knobs import (
    HARNESS_KNOB_SPECS,
    HarnessKnobProfile,
    get_all_effective_knobs,
    get_harness_knob,
    load_active_profile_knobs,
    reset_harness_knobs,
    set_harness_knob,
    temporary_knob_overrides,
)
from actorii.harness.memory_graph import ActorMemoryGraph
from actorii.harness.telemetry import GLOBAL_TELEMETRY, summarize_actor_action_brief
from actorii.harness.twins import (
    GreenboneTwin,
    JetsonEdgeTwin,
    NetTransportBridge,
    NetworkTopologyBridge,
    PDFDocumentTwin,
    PantryGraphTwin,
    ReverseEngineeringTwin,
    ReverseProxyTwin,
    SmartLightTwin,
    TelegramBotTwin,
    ValkyrieSystemTwin,
)
from actorii.parser import ClassDefNode, MethodDefNode, compile_to_bytecode, parse_actor
from actorii.vm import ActorVM, CompiledMethod, Opcode

HARNESS_ACT_PATH = Path(__file__).resolve().parent / "agent_harness.act"
WEB_SCRAPER_ACT_PATH = Path(__file__).resolve().parent / "web_scraper.act"
PRODUCT_LEARNER_ACT_PATH = Path(__file__).resolve().parent / "product_learner.act"
WEB_PROTOCOLS_ACT_PATH = Path(__file__).resolve().parent / "web_protocols.act"
NETWORK_TOPOLOGY_ACT_PATH = Path(__file__).resolve().parent / "network_topology.act"
OOP_FOUNDATION_ACT_PATH = Path(__file__).resolve().parent / "oop_foundation.act"
DEFAULT_PERSONA_PATH = Path.home() / ".actorii" / "persona.md"

DEFAULT_HARNESS_SYSTEM_PROMPT = (
    "You are Bilby, a metacircular OOP AI Agent (`Actor[#Bilby]` / `Actor[#Harness]`) "
    "running inside `ActorII` (a clean-room, Actor-inspired Linux bytecode VM & harness).\n"
    "CORE ESSENTIALS (`Actor[...]`):\n"
    "- `Actor[#Host]`: `searchFile`, `readFile`, `writeFile`, `editFile`, `execShell` (locked on host when `ACTORII_HOST_LOCKDOWN=1`; unlocked in `/workspace` containers).\n"
    "- `Actor[#Memory]`: `graphSchema`, `cypherQuery`, `cypherQueryWith`, `cypherWrite`, `recallEpisodes`, `persistEngram`, `rollbackEngram`.\n"
    "- `Actor[#Grammar]`: `diagnoseError`, `queryConstructsForTask`.\n"
    "- `Actor[#VM]` & `Actor[#Sandbox]`: `classes(Actor[#VM])!!`, `methodsOf(Actor[#VM], #Cls)!!`, `sourceOf(Actor[#VM], #Cls, #sel)!!`, `capabilities(Actor[#Sandbox])!!`, `describe(Actor[#Twin])!!` (call `describe(Actor[#Name])!!` on any live twin for its full method signatures).\n"
    "SECURITY & OPERATING POSTURE:\n"
    "- Ring 0/1 kernel methods and `Actor[...]` singletons are VM-locked (`evolve(Actor[#Harness], ...)` shadow-tests and auto-versions cognitive hooks with instant rollback). Never touch OS/network/DNS/VPN/desktop services, `/etc/resolv.conf`, crontabs, `~/bin/`, or `ActorII/src/`.\n"
    "- TRY-FAIL-LEARN: Your Ring-0 sandbox protects the host—bias toward fast trials (`dryRun`, `/tmp`, `evolve`, `Actor[#Coder]`), fail cheaply, and iterate. Only detached `Actor[#Threads]` (no `await`) or bulk `:ActorEpisode`/`:ActorEngram` writes need `askSkippy` preflight (`DELETE` is blocked—use `SET e.archived = true`).\n"
    "- FAST PIVOT: Casual chat -> `COMPLETE:` in 1 step. Missing twin/sensor after 1 check -> stop hunting and say so. Persist structured domain facts via `cypherWrite` + `:ActorEngram`.\n"
    "- Output ONLY raw 1993 Actor 4.1 ending in `!!` OR `COMPLETE: <answer>`. No `<tool_call>` XML or markdown fences around Actor code."
)

_OOP_BASE_CLASSES_SCHEMA = (
    "OOP Base Classes (`inherit(SuperCls, #SubCls, #(#ivar), 1, nil)!! now(SubCls)!! Def m(self) { ... }!!`): "
    "`GraphService` (`initService`, `queryRows`, `queryRowsWith`, `writeGraph`, `sumColumn`/`avgColumn`/`maxColumn`), "
    "`MetricEvaluator` extends `GraphService` (`initEvaluator`, `evaluateRow`, `evaluateAll`, `weightedTotal`), "
    "`CompositePipeline` (`initPipeline`, `addStage`, `runEvaluators`), "
    "`DomainEntity` (`initEntity`, `setMeta`, `getMeta`, `describe`)."
)

_TWIN_SCHEMA_REGISTRY: Dict[str, Dict[str, Any]] = {
    "Valkyrie": {
        "aliases": ("System",),
        "keywords": (
            "valkyrie", "gpu", "vram", "stack", "service", "8080", "8082", "8084", "8818", "11434",
            "skippy", "askskippy", "vision", "image", "photo", "health", "evolve", "preflight",
            "ollama", "llama", "nvidia", "system", "host", "honeypot",
        ),
        "signature": (
            "`Actor[#Valkyrie]` (`#System`): `summary(Actor[#Valkyrie])!!`, `stackHealth(...)!!`, `gpuStatus(...)!!`, "
            "`vramFreeMiB(...)!!`, `serviceStatus(..., 8080)!!`, `askSkippy(..., questionOrImagePath)!!` (multimodal Cloud Skippy consult/vision)"
        ),
    },
    "Jetson": {
        "aliases": (),
        "keywords": (
            "jetson", "tx1", "cuda", "nvcc", "camera", "edge", "remote", "ssh", "lan",
            "192.168.", "l4t", "tegra", "gst", "gstreamer", "v4l2", "deploy",
        ),
        "signature": (
            "`Actor[#Jetson]` (sandboxed `bilby-edge` user + local `JetsonBilby` ActorII/1.5B edge agent on `:8095`): "
            "`summary(Actor[#Jetson])!!`, `edgeHealth(Actor[#Jetson])!!`, "
            "`edgeAsk(..., goal, maxSteps, \"direct\"|\"harness\")!!`, `edgeEval(..., \"expr!!\")!!`, "
            "`telemetry(...)!!`, `discover(...)!!`, `cameraStatus(...)!!`, `exec(..., cmd, 20)!!`, "
            "`writeFile(..., \"/home/bilby-edge/workspace/code.py\", \"\"\"...\"\"\", 20)!!`, `writeAndRun(..., path, src, 45)!!`, "
            "`deployService(..., name, workDir, startCmd, port, 25)!!`, `serviceStatus(..., name, 25)!!`, `stopService(..., name)!!`, `pullFile(..., remotePath, localName, 30)!!`"
        ),
    },
    "Thermometer": {
        "aliases": (),
        "keywords": ("temp", "temperature", "humidity", "thermo", "tp358", "sensor", "ble", "weather", "room"),
        "signature": (
            "`Actor[#Thermometer]`: `summary(Actor[#Thermometer])!!`, `temperatureF(...)!!`, `temperatureC(...)!!`, "
            "`humidity(...)!!`, `syncLive(..., 6)!!`"
        ),
    },
    "ThermoUI": {
        "aliases": (),
        "keywords": ("thermo", "thermoui", "tp358", "ui", "dashboard", "button", "draw"),
        "signature": "`Actor[#ThermoUI]`: `summary(Actor[#ThermoUI])!!`, `addButton(..., label, href)!!`, `draw(...)!!`",
    },
    "Network": {
        "aliases": ("NetTopo",),
        "keywords": (
            "network", "tailscale", "tailnet", "ip", "port", "bridge", "relay", "expose",
            "100.", "192.168.", "reachability", "topology", "lan", "phone",
        ),
        "signature": (
            "`Actor[#Network]` (`#NetTopo`): `topologyMap(Actor[#Network])!!`, `whoOwnsIp(..., ipOrUrl)!!`, "
            "`tailnetStatus(...)!!`, `listBridges(...)!!`, `explainReachability(..., clientIp, targetIp, port)!!`, "
            "`exposeLanPort(..., \"192.168.68.57\", 8090, 8091)!!`, `closeLanPort(..., 8091)!!`"
        ),
    },
    "Protocols": {
        "aliases": (),
        "keywords": ("protocol", "mjpeg", "rtsp", "http", "sse", "websocket", "ws", "hls", "stream", "camera", "blueprint"),
        "signature": (
            "`Actor[#Protocols]`: `listProtocols(Actor[#Protocols])!!`, `spec(..., #mjpeg|#rtsp|#http|#sse|#ws|#hls)!!`, "
            "`blueprint(..., #rtsp, #send|#receive)!!`, `blueprint(..., #mjpeg, #python|#cpp)!!`, "
            "`recommendFor(..., goalDesc)!!`, `verify(..., url, #mjpeg|#rtsp|#http|#sse|#ws|#hls)!!`"
        ),
    },
    "Net": {
        "aliases": (),
        "keywords": ("probe", "mjpeg", "rtsp", "http", "sse", "websocket", "hls", "stream", "url", "camera", "network"),
        "signature": (
            "`Actor[#Net]`: `probeHttp`, `probeMjpeg`, `probeRtsp`, `probeSse`, `probeWebSocket`, `probeHls`"
        ),
    },
    "ProductLearner": {
        "aliases": (),
        "keywords": ("manual", "product", "driver", "learn", "datasheet", "spec", "documentation", "docs", "jetson", "tp358"),
        "signature": (
            "`Actor[#ProductLearner]`: `learnProduct(Actor[#ProductLearner], name, focus)!!`, "
            "`ingestManual(..., name, urlOrPath, focus)!!`, `recallProduct(..., name, topic)!!`, `listProducts(...)!!`"
        ),
    },
    "Web": {
        "aliases": (),
        "keywords": ("web", "search", "scrape", "url", "http://", "https://", "browser", "website", "internet", "online"),
        "signature": (
            "`Actor[#Web]`: `search(Actor[#Web], query, 5)!!`, `scrape(..., url)!!`, `extract(..., url)!!`, "
            "`cleanUrl(..., url)!!`, `renderBrowser(..., url)!!`"
        ),
    },
    "PDF": {
        "aliases": (),
        "keywords": ("pdf", "paper", "document", "pages", "manual", "arxiv"),
        "signature": (
            "`Actor[#PDF]`: `fetchUrl(Actor[#PDF], url)!!`, `info(..., p)!!`, `pageCount(..., p)!!`, "
            "`readPages(..., p, s, e, maxChars)!!`, `searchText(..., p, q, hits, maxChars)!!`"
        ),
    },
    "Pantry": {
        "aliases": (),
        "keywords": ("pantry", "recipe", "recipes", "ingredient", "meal", "food", "cook", "dinner", "grocery", "shopping"),
        "signature": (
            "`Actor[#Pantry]`: `recipeCount(Actor[#Pantry])!!`, `listRecipes(..., 5)!!`, `searchByIngredient(..., ing)!!`"
        ),
    },
    "Proxy": {
        "aliases": (),
        "keywords": ("proxy", "honeypot", "token", "auth", "reverse proxy", "mode", "rotate"),
        "signature": (
            "`Actor[#Proxy]`: `status(Actor[#Proxy])!!`, `urls(...)!!`, `setMode(..., mode)!!`, "
            "`setAuth(..., bool)!!`, `rotateToken(...)!!`, `recentLogs(..., 10)!!`"
        ),
    },
    "ReverseEngineer": {
        "aliases": ("REA",),
        "keywords": (
            "binary", "elf", "exe", "dll", "ghidra", "decompile", "malware", "reverse",
            "entropy", "disassembl", "detonate", "capa", "speakeasy", "rea",
        ),
        "signature": (
            "`Actor[#ReverseEngineer]` (`#REA`): `fileIdentity(..., p)!!`, `inspectEntropy(..., p)!!`, "
            "`staticAudit(..., p, fn)!!`, `decompileFunction(..., p, fn)!!`, `detonateSandbox(..., p, 10, name)!!`"
        ),
    },
    "Greenbone": {
        "aliases": ("GVM",),
        "keywords": (
            "greenbone", "greenstone", "openvas", "gvm", "gvmd", "vulnerability", "vuln",
            "cve", "cvss", "nvt", "scan", "scanner", "gmp", "security audit",
        ),
        "signature": (
            "`Actor[#Greenbone]` (`#GVM`): `summary(Actor[#Greenbone])!!`, `feedStatus(...)!!`, "
            "`listConfigs(...)!!`, `listPortLists(...)!!`, `listTargets(...)!!`, `listTasks(...)!!`, "
            "`taskStatus(..., taskId)!!`, `getResults(..., taskOrReportId, minSeverity, maxRows)!!`, "
            "`launchScan(..., name, hosts, config, portList, aliveTest)!!`, "
            "`createTarget(..., name, hosts, portList, aliveTest)!!`, `createTask(..., name, targetId, config, scanner)!!`, "
            "`startTask(..., taskId)!!`, `stopTask(..., taskId)!!`, `resumeTask(..., taskId)!!`, "
            "`queryXml(..., \"<get_.../>\")!!`, `commandXml(..., \"<.../>\")!!`"
        ),
    },
    "Telegram": {
        "aliases": (),
        "keywords": (
            "telegram", "bot", "sendphoto", "senddocument", "sendmessage", "photo",
            "notify", "alert", "followup", "follow-up", "background", "watch", "later",
        ),
        "signature": (
            "`Actor[#Telegram]`: `summary(...)!!`, `botInfo(...)!!`, `sendMessage(..., txt)!!`, "
            "`sendToChat(..., cid, txt, tid)!!`, `sendPhoto(..., localPath, caption)!!`, `sendDocument(..., localPath, caption)!!`, "
            "`scheduleFollowup(..., delaySec, prompt, label)!!` (auto-check async jobs & push status later), "
            "`listFollowups(...)!!`, `cancelFollowups(..., label)!!`"
        ),
    },
    "Bench": {
        "aliases": (),
        "keywords": ("bench", "benchmark", "scoreboard", "selfevo", "self-evo", "longmemeval", "canary"),
        "signature": (
            "`Actor[#Bench]`: `scoreboard(Actor[#Bench])!!`, `listTasks(...)!!`, `setupTask(..., #id)!!`, "
            "`runTask(..., #id)!!`, `selfEvoSuites(...)!!`, `runSelfEvo(..., #specId, #scripted)!!`, `selfEvoScoreboard(...)!!`"
        ),
    },
    "Threads": {
        "aliases": (),
        "keywords": ("thread", "parallel", "concurrent", "spawn", "future", "channel", "async", "worker"),
        "signature": (
            "`Actor[#Threads]`: `spawn(Actor[#Threads], recv, #sel, argsArray)!!`, `spawnChunk(..., \"expr!!\", gas)!!`, "
            "`parallelAll(..., tasksArray, timeoutMs)!!`, `parallelSettle(..., tasksArray, timeoutMs)!!`, "
            "`parallelMap(..., itemsArray, recv, #sel)!!`, `newChannel(..., cap)!!`, `await(fut, timeoutMs)!!`"
        ),
    },
    "Hue": {
        "aliases": (),
        "keywords": ("hue", "light", "lights", "lamp", "bulb", "brightness", "scene"),
        "signature": "`Actor[#Hue]`: `summary(Actor[#Hue])!!`, `turnOn(...)!!`, `turnOff(...)!!`, `setBrightness(..., pct)!!`",
    },
    "Solver": {
        "aliases": (),
        "keywords": (
            "constraint", "constraints", "schedule", "scheduling", "sat", "asp",
            "clingo", "invariant", "invariants", "combinatorial", "dag",
            "makespan", "muc", "unsat",
        ),
        "signature": (
            "`Actor[#Solver]`: `solveProgram(Actor[#Solver], aspCode, maxModels, timeoutSec)!!`, "
            "`verifyInvariants(..., factsAsp, rulesAsp, timeoutSec)!!`, "
            "`solveDAGSchedule(..., tasksJson, maxParallel, timeoutSec)!!`, `describe(...)!!`"
        ),
    },
    "Analogy": {
        "aliases": (),
        "keywords": (
            "analogy", "analogies", "analogical", "isomorphic", "isomorphism",
            "structural", "transfer", "causal", "schema", "sme", "gentner",
            "candidate inference",
        ),
        "signature": (
            "`Actor[#Analogy]`: `extractStructure(Actor[#Analogy], graphJson)!!`, "
            "`alignGraphs(..., baseJson, targetJson)!!`, `findAnalogies(..., targetJson, limit)!!`, "
            "`registerCausalGraph(..., name, nodesJson, edgesJson, domain)!!`, `describe(...)!!`"
        ),
    },
    "Planner": {
        "aliases": (),
        "keywords": (
            "plan", "planning", "branch", "counterfactual", "simulate",
            "search", "tree", "epistemic", "uncertainty", "deadend",
            "efe", "free energy", "mcts", "pomdp",
        ),
        "signature": (
            "`Actor[#Planner]`: `computeEFE(Actor[#Planner], beliefJson, actionsJson)!!`, "
            "`recommendMode(..., uncertainty, stepsRemaining, hasWrites)!!`, "
            "`simulateBranches(..., candidatesJson, verifierChunk, maxBranches)!!`, "
            "`recordDeadEnd(..., goal, actionSig, errorSig)!!`, `recallDeadEnds(..., goal, limit)!!`, `describe(...)!!`"
        ),
    },
    "Consolidator": {
        "aliases": (),
        "keywords": (
            "dream", "consolidat", "compress", "reflex", "engram", "sleep",
            "egraph", "refactor", "wake-sleep", "stitch", "equivalence", "anti-unification",
        ),
        "signature": (
            "`Actor[#Consolidator]`: `compressEpisodes(Actor[#Consolidator], episodesJson, minSupport, maxAbstractions)!!`, "
            "`proveEquivalence(..., exprA, exprB)!!`, `registerReflex(..., name, pattern, actorSource, selfTest)!!`, "
            "`matchReflex(..., goalOrPattern)!!`, `runConsolidationCycle(..., maxEpisodes, dryRun)!!`, `describe(...)!!`"
        ),
    },
    "Coder": {
        "aliases": (),
        "keywords": (
            "code", "coding", "bug", "debug", "fix", "patch", "review", "refactor",
            "error", "exception", "traceback", "crash", "freeze", "broken", "syntax",
            "javascript", "js", "html", "css", "python", "rust", "c++", "cuda", "game",
            "script", "function", "test", "pytest", "coder", "assistant",
        ),
        "signature": (
            "`Actor[#Coder]` (local 0-VRAM CPU coding partner — consult BEFORE `askSkippy` for code/debug help): "
            "`reviewCode(Actor[#Coder], code, focus, deepThink)!!`, "
            "`diagnoseBug(Actor[#Coder], code, errorOrSymptom, deepThink)!!`, "
            "`suggestPatch(Actor[#Coder], code, goal, deepThink)!!`, "
            "`askCoder(Actor[#Coder], question, deepThink)!!`, `health(Actor[#Coder])!!`, `describe(...)!!`"
        ),
    },
    "Ops": {
        "aliases": (),
        "keywords": (
            "log", "logs", "logsm", "siem", "cursor", "tape", "journal", "journalctl",
            "ansible", "playbook", "backup", "service", "systemd", "facts", "host",
            "hosts", "sysadmin", "troubleshoot", "httpcheck", "healthcheck", "cleanup",
            "valkyrie", "jetson", "ops",
        ),
        "signature": (
            "`Actor[#Ops]` (OS-agnostic guarded host ops, LogSM & Ansible): "
            "`readJournalBatch(Actor[#Ops], host, afterCursor, maxEntries, unitsCsv, since, userScope)!!` (structured JSON + nextCursor), "
            "`listLogsmAssets(Actor[#Ops], category)!!`, `readLogsmAsset(Actor[#Ops], relPath)!!`, "
            "`readLogs(Actor[#Ops], host, unit, lines, since, userScope)!!`, "
            "`serviceStatus(Actor[#Ops], host, service, userScope)!!`, `hostFacts(Actor[#Ops], host)!!`, "
            "`httpCheck(Actor[#Ops], url, timeoutSec)!!`, `listHosts(Actor[#Ops])!!`, `listPlaybooks(Actor[#Ops])!!`, "
            "`planPlaybook(Actor[#Ops], playbook, host, varsJson)!!`, "
            "`applyPlaybook(Actor[#Ops], playbook, host, varsJson, planToken)!!`, `describe(...)!!`"
        ),
    },
    "Codecs": {
        "aliases": (),
        "keywords": (
            "json", "parsejson", "tojson", "csv", "base64", "sha256", "hmac",
            "regex", "regexp", "pattern", "logsm", "siem", "codec", "codecs",
        ),
        "signature": (
            "`Actor[#Codecs]` (Fast C-backed JSON, JSONL, Regex, CSV & SHA-256): "
            "`parseJson(Actor[#Codecs], text)!!`, `parseJsonLines(Actor[#Codecs], jsonlText)!!`, `toJson(Actor[#Codecs], val, indent)!!`, "
            "`regexMatch(Actor[#Codecs], pat, text)!!`, `regexSearch(Actor[#Codecs], pat, text)!!`, "
            "`regexGroups(Actor[#Codecs], pat, text)!!` (returns Dictionary of named (?P<k>...) groups or nil), "
            "`regexFindAll(Actor[#Codecs], pat, text)!!`, `regexReplace(Actor[#Codecs], pat, text, repl)!!`, "
            "`sha256(Actor[#Codecs], text)!!`, `parseCsv(Actor[#Codecs], text, hasHeader)!!`, `describe(...)!!`"
        ),
    },
    "Vats": {
        "aliases": (),
        "keywords": (
            "vat", "vats", "actorref", "supervise", "isolated", "mailbox", "spawnvat",
        ),
        "signature": (
            "`Actor[#Vats]` (Share-nothing isolated Actor Vats with private heaps): "
            "`spawnVat(Actor[#Vats], name, initSource, supervisionPolicy, gasPerMsg)!!`, "
            "`sendAsync(Actor[#Vats], vatOrRef, selector, argsArray)!!`, "
            "`ask(Actor[#Vats], vatOrRef, selector, argsArray, timeoutMs)!!`, "
            "`vatStatus(Actor[#Vats], name)!!`, `killVat(Actor[#Vats], name)!!`, `describe(...)!!`"
        ),
    },
}

_CORE_ESSENTIAL_TWINS = frozenset({"Host", "Memory", "Grammar", "VM", "Sandbox", "LLM", "Harness", "Bilby"})


def _trim_engram_context(text: str, max_chars: int = 2800) -> str:
    """Cap Step-1 hydrated Neo4j engram/episode context cleanly at line boundaries to keep Step-1 prompts lean."""
    s = str(text or "").strip()
    if not s or max_chars <= 0 or len(s) <= max_chars:
        return s
    cutoff = s.rfind("\n", 0, max_chars)
    if cutoff < max_chars // 2:
        cutoff = max_chars
    clipped = s[:cutoff].rstrip()
    return (
        f"{clipped}\n... [truncated {len(s) - len(clipped)} chars; "
        'call `recallEpisodes(Actor[#Memory], "<query>", 8)!!` or `graphSchema(Actor[#Memory])!!` for more]'
    )


_WS_CODING_ACTION_RE = re.compile(
    r"\b(?:edit|fix|patch|implement|create|write|modify|update|refactor|replace|"
    r"add\s+(?:a\s+)?(?:function|method|class|test|feature|endpoint|fix|file|support)|"
    r"resolve\s+(?:the\s+)?(?:bug|issue|error)|debug\s+and\s+fix)\b",
    re.IGNORECASE,
)
_WS_CODING_TARGET_RE = re.compile(
    r"(?:/workspace\b|/app\b|TERMINAL-BENCH\s+CONTAINER\s+TASK|"
    r"(?<!#)\b[\w./-]+\.(?:py|js|ts|tsx|jsx|rs|go|c|cpp|h|hpp|java|sh|r|yaml|yml|json|toml|md|txt|sql|html|css|cu)\b|"
    r"\b(?:workspace|repo|repository|codebase|source\s+file|script|file|files)\b)",
    re.IGNORECASE,
)
_SHELL_MUTATION_RE = re.compile(
    r"(?:>>?\s*[^\s&;|]|"
    r"\bsed\s+[^\n]*-i\b|"
    r"\bperl\s+[^\n]*-[^\s]*i|"
    r"\b(?:tee|patch|mv|cp|rm|mkdir|touch|chmod|chown|ln|install|dpkg|apt-get|apt|pip3?|make|cmake|ninja|gcc|g\+\+|clang|cargo|rustc|git\s+(?:clone|checkout|apply|reset|pull|init|add|commit))\b|"
    r"\bopen\s*\([^)]*['\"][wa+])",
    re.IGNORECASE,
)
_SHELL_EXIT_NONZERO_RE = re.compile(r"\[exit=([1-9]\d*)\]")


def _is_mutating_shell_action(action: str) -> bool:
    """Return True if an `execShell(...)` Actor action likely mutates container/workspace files or build state."""
    s = str(action or "")
    if "execShell(" not in s:
        return False
    # Ignore stderr redirection `2>&1` or `/dev/null` when checking `>` redirects
    cleaned = re.sub(r"\b[12]?>&[12]\b|>\s*/dev/null", "", s)
    return bool(_SHELL_MUTATION_RE.search(cleaned))
_WS_READONLY_START_RE = re.compile(
    r"^\s*(?:explain|describe|summarize|what(?:'s|\s+is|\s+does|\s+are)\b|how\s+(?:does|do|to)\b|"
    r"why\s+(?:does|is|are)\b|list\b|show\b|check\b|inspect\b|read\b|review\b|audit\b|status\b|tell\s+me\b)",
    re.IGNORECASE,
)


def _is_workspace_coding_goal(goal: str) -> bool:
    """Return True only when `goal` clearly requests editing/creating/fixing files or code in a workspace/repo."""
    g = str(goal or "").strip()
    if not g or len(g) < 10:
        return False
    if _WS_READONLY_START_RE.match(g):
        return False
    return bool(_WS_CODING_ACTION_RE.search(g) and _WS_CODING_TARGET_RE.search(g))


def load_harness_system_prompt(persona_path: Optional[Path | str] = None) -> str:
    """Build the active harness system prompt, appending an optional local host persona overlay."""
    if os.environ.get("ACTORII_DISABLE_PERSONA_OVERLAY") == "1":
        return DEFAULT_HARNESS_SYSTEM_PROMPT
    target = (
        Path(persona_path).expanduser()
        if persona_path is not None
        else Path(os.environ.get("ACTORII_PERSONA_FILE", str(DEFAULT_PERSONA_PATH))).expanduser()
    )
    try:
        if target.is_file():
            overlay = target.read_text(encoding="utf-8", errors="replace").strip()
            if overlay:
                return f"{DEFAULT_HARNESS_SYSTEM_PROMPT}\nHOST ENVIRONMENT & PERSONA OVERLAY:\n{overlay}"
    except Exception:
        pass
    return DEFAULT_HARNESS_SYSTEM_PROMPT


HARNESS_SYSTEM_PROMPT = load_harness_system_prompt()

_CODE_FENCE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)[ \t]*\n?(.*?)```", re.DOTALL | re.IGNORECASE)
_NON_ACTOR_FENCE_LANGS = {
    "bash", "sh", "zsh", "shell", "console", "text", "txt", "json", "yaml", "yml",
    "toml", "ini", "xml", "html", "css", "sql", "cypher", "diff", "md", "markdown",
    "python", "py", "rust", "rs", "go", "cpp", "c", "java", "js", "javascript", "ts", "typescript",
}
_XML_PARAM_RE = re.compile(r"<parameter=(?:code|action|chunk|source)>\s*(.*?)\s*</parameter>", re.DOTALL | re.IGNORECASE)
_XML_TOOL_RE = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL | re.IGNORECASE)
_XML_FUNC_NAME_RE = re.compile(r"<function=([A-Za-z0-9_.-]+)>?", re.IGNORECASE)
_XML_KV_PARAM_RE = re.compile(r"<parameter=([A-Za-z0-9_]+)>\s*(.*?)\s*(?:</parameter>|(?=<parameter=)|(?=</function>)|(?=</tool_call>)|$)", re.DOTALL | re.IGNORECASE)


def _safe_int(val: Any, default: int) -> int:
    """Parse an integer parameter defensively, returning `default` on non-integer LLM output."""
    if val is None:
        return default
    s = str(val).strip()
    if not s:
        return default
    m = re.match(r"^-?\d+", s)
    if m:
        try:
            return int(m.group(0))
        except ValueError:
            return default
    return default


def _append_collection(col: Any, item: Any) -> None:
    """Append `item` to either an `ActorOrderedCollection` (`.add`) or Python `list` (`.append`)."""
    if isinstance(col, ActorOrderedCollection):
        col.add(item)
    elif isinstance(col, list):
        col.append(item)


def _is_harness_method_overridden(harness_obj: Any, selector: str) -> bool:
    """Return True if `AgentHarness>>selector` was evolved/patched after `bootstrap_agent_harness`."""
    defaults = getattr(harness_obj, "_default_harness_methods", None)
    if not isinstance(defaults, dict) or selector not in defaults:
        return False
    cur = getattr(harness_obj, "_methods", {}).get(selector)
    return cur is not None and cur is not defaults[selector]


def _strip_actor_comments_and_strings(source: str) -> str:
    """Remove `/* ... */` comments and string literals from Actor source for safe structural checks."""
    s = str(source or "")
    out: List[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        nxt = s[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "*":
            end = s.find("*/", i + 2)
            if end == -1:
                break
            out.append(" ")
            i = end + 2
            continue
        if s[i : i + 3] == '"""':
            end = s.find('"""', i + 3)
            if end == -1:
                break
            out.append('""')
            i = end + 3
            continue
        if ch == '"':
            i += 1
            while i < n:
                if s[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if s[i] == '"':
                    i += 1
                    break
                i += 1
            out.append('""')
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _transpile_xml_host_tool_call(text: str) -> Optional[str]:
    """Transpile Qwen/Hermes `<function=...>` XML or `<tool_call>{JSON}</tool_call>` host tool calls into 1993 Actor 4.1 `Actor[#Host]` expressions."""
    fn_name = ""
    params: Dict[str, Any] = {}
    fn_m = _XML_FUNC_NAME_RE.search(text)
    if fn_m:
        fn_name = fn_m.group(1).strip().split(".")[-1].lower()
        params = {k.lower(): v for k, v in _XML_KV_PARAM_RE.findall(text)}
    else:
        # Also support OpenAI/Hermes JSON `<tool_call>{"name": "execShell", "arguments": {...}}</tool_call>`
        jm = re.search(r"<tool_call>\s*(\{[\s\S]*?\})\s*(?:</tool_call>|$)", text, flags=re.IGNORECASE)
        if jm:
            try:
                jobj = json.loads(jm.group(1))
                if isinstance(jobj, dict):
                    fn_name = str(jobj.get("name") or "").strip().split(".")[-1].lower()
                    raw_args = jobj.get("arguments") or jobj.get("parameters") or {}
                    if isinstance(raw_args, str):
                        raw_args = json.loads(raw_args)
                    if isinstance(raw_args, dict):
                        params = {str(k).lower(): str(v) if not isinstance(v, str) else v for k, v in raw_args.items()}
            except Exception:
                pass
    if not fn_name or not params:
        return None

    if fn_name in ("writefile", "write_file", "create_file"):
        path = (params.get("path") or params.get("file_path") or params.get("filepath") or "").strip()
        content = params.get("content") or params.get("text") or ""
        if path:
            return f"writeFile(Actor[#Host], {json.dumps(path)}, {json.dumps(content)})!!"
    elif fn_name in ("execshell", "exec_shell", "bash", "run_command", "shell", "terminal", "execute_command"):
        cmd = (params.get("command") or params.get("cmd") or "").strip()
        t_sec = _safe_int(params.get("timeout") or params.get("timeout_sec") or params.get("timeoutsec"), 20)
        if cmd:
            return f"execShell(Actor[#Host], {json.dumps(cmd)}, {t_sec})!!"
    elif fn_name in ("readfile", "read_file"):
        path = (params.get("path") or params.get("file_path") or "").strip()
        s_ln = _safe_int(params.get("startline") or params.get("start_line"), 1)
        e_ln = _safe_int(params.get("endline") or params.get("end_line"), 120)
        if path:
            return f"readFile(Actor[#Host], {json.dumps(path)}, {s_ln}, {e_ln})!!"
    elif fn_name in ("editfile", "edit_file", "replace_in_file"):
        path = (params.get("path") or params.get("file_path") or "").strip()
        old_t = params.get("oldtext") or params.get("old_text") or params.get("old_str") or params.get("target") or ""
        new_t = params.get("newtext") or params.get("new_text") or params.get("new_str") or params.get("replacement") or ""
        if path and old_t:
            return f"editFile(Actor[#Host], {json.dumps(path)}, {json.dumps(old_t)}, {json.dumps(new_t)})!!"
    elif fn_name in ("cypherquery", "cypher_query"):
        q = (params.get("query") or params.get("cypher") or params.get("statement") or "").strip()
        if q:
            return f"cypherQuery(Actor[#Memory], {json.dumps(q)})!!"
    elif fn_name in ("recallepisodes", "recall_episodes"):
        q = (params.get("query") or params.get("text") or "").strip()
        k = _safe_int(params.get("limit") or params.get("k") or params.get("top_k"), 6)
        if q:
            return f"recallEpisodes(Actor[#Memory], {json.dumps(q)}, {k})!!"
    return None


def _clean_xml_wrapper_lines(raw_block: str) -> str:
    """Strip XML `<tool_call>` / `<function=...>` / `<parameter=...>` tags while preserving Actor 4.1 code glued after `<function=`."""
    out_lines: List[str] = []
    for ln in (raw_block or "").splitlines():
        s_ln = ln.strip()
        if not s_ln:
            continue
        if re.match(r"^</?(?:tool_call|function|parameter|invoke)\s*>$", s_ln, flags=re.IGNORECASE):
            continue
        tag_m = re.match(r"^<(?:function|parameter)=([\s\S]+)$", s_ln, flags=re.IGNORECASE)
        if tag_m:
            rest = tag_m.group(1).strip()
            # Pure XML tag header like `<function=VMSandbox.execute` or `<parameter=code>value</parameter>`
            hdr_m = re.match(r"^([A-Za-z0-9_.-]+)\s*>\s*(.*)$", rest, flags=re.DOTALL)
            if hdr_m:
                after_gt = re.sub(r"</(?:parameter|function|tool_call|invoke)\s*>\s*$", "", hdr_m.group(2).strip(), flags=re.IGNORECASE).strip()
                if after_gt:
                    out_lines.append(after_gt)
                continue
            if re.match(r"^[A-Za-z0-9_.-]+\s*$", rest):
                continue
            # Qwen4 `<function=cypherQuery(Actor[#Memory], "...")!!` — Actor 4.1 expression glued right after `=`
            rest = re.sub(r"</(?:parameter|function|tool_call|invoke)\s*>\s*$", "", rest, flags=re.IGNORECASE).strip()
            rest = re.sub(r"(!+)>+$", r"\1", rest)
            if rest:
                out_lines.append(rest)
            continue
        s_clean = re.sub(r"</(?:parameter|function|tool_call|invoke)\s*>\s*$", "", s_ln, flags=re.IGNORECASE).strip()
        if s_clean:
            out_lines.append(s_clean)
    return "\n".join(out_lines).strip()


def _unwrap_xml_tool_call(text: str) -> str:
    """Strip Qwen/Hermes `<tool_call>` / `<parameter=code>` XML wrappers if emitted by the model, rejecting non-Actor GUI/OS tool calls."""
    if "</think>" in text and "<think>" not in text:
        text = text.rsplit("</think>", 1)[-1].strip()
    has_xml_tool = bool(
        _XML_TOOL_RE.search(text)
        or "<tool_call" in text.lower()
        or "<function=" in text.lower()
    )
    pm = _XML_PARAM_RE.search(text)
    if pm:
        candidate = pm.group(1).strip()
        if _is_likely_actor_code(candidate):
            return candidate
        return (
            '__HALLUCINATED_XML_TOOL_CALL__("External XML tool calls are forbidden; output raw 1993 Actor 4.1 code ending in !!")!!'
        )
    if has_xml_tool:
        transpiled = _transpile_xml_host_tool_call(text)
        if transpiled:
            return transpiled
    tm = _XML_TOOL_RE.search(text)
    if tm:
        candidate = _clean_xml_wrapper_lines(tm.group(1))
        if _is_likely_actor_code(candidate):
            return candidate
        return (
            '__HALLUCINATED_XML_TOOL_CALL__("External XML tool calls are forbidden; output raw 1993 Actor 4.1 code ending in !!")!!'
        )
    if has_xml_tool:
        unclosed_tm = re.search(r"<tool_call>\s*(.+)$", text, flags=re.DOTALL | re.IGNORECASE)
        if unclosed_tm:
            u_cand = _clean_xml_wrapper_lines(unclosed_tm.group(1))
            if _is_likely_actor_code(u_cand):
                return u_cand
        candidate = _clean_xml_wrapper_lines(text)
        if _is_likely_actor_code(candidate):
            return candidate
        return (
            '__HALLUCINATED_XML_TOOL_CALL__("External XML tool calls are forbidden; output raw 1993 Actor 4.1 code ending in !!")!!'
        )
    return text


_ACTOR_CODE_MARKER_RE = re.compile(
    r"(?:\bclass\s+[A-Za-z_]\w*(?:\s*\([^)]*\))?(?:\s*(?:#\(|\[)[^\]{]*[\])])?\s*\{|\binherit\s*\(|\bnow\s*\(|\bDef\s+[A-Za-z_]|\bAction\s+[A-Za-z_]|:=|Actor\s*\[|#\s*[\(\{]|\bstoreScratch\s*\(|\breadScratch\s*\(|\bloop\b|\bendLoop\b|\bendif\b|\bnew\s*\(|\^[A-Za-z0-9_(\[\"#])"
)
_ACTOR_CALL_RE = re.compile(r"^[A-Za-z_]\w*\s*\(.*\)\s*;?\s*!*$", flags=re.DOTALL)


def _is_likely_actor_code(text: str) -> bool:
    """Return True if `text` is Actor code (including code with syntax/lint errors) rather than conversational prose."""
    s = (text or "").strip()
    if not s:
        return False
    # If the reply is conversational English prose that merely quotes an inline `` `Actor[#Foo]` `` symbol in backticks
    # (without starting as a backtick code block or ending in `!!` / `}` / `;`), strip inline backtick mentions first
    # so English sentences aren't misclassified and fed into `parse_actor()`!
    probe = s
    if (
        "`" in s
        and not s.startswith("`")
        and not s.endswith(("!!", "!!;", "}", "};"))
    ):
        probe = re.sub(r"`[^`\n]+`", " ", s)
    if _ACTOR_CODE_MARKER_RE.search(probe):
        return True
    if _ACTOR_CALL_RE.match(probe):
        return True
    if s.endswith("!!"):
        body = s[:-2].strip()
        if any(ch in body for ch in (";", "(", ")", "[", "]", "+", "-", "*", "/", "==")):
            return True
        try:
            nodes = parse_actor(s)
            return bool(nodes)
        except Exception:
            return False
    return False


_CODE_START_LINE_RE = re.compile(
    r"^\s*(?:`|(?:inherit|now|Def|Action|if|loop|Actor)\b|[A-Za-z_]\w*\s*(?:\(|:=|\[)|/\*|\^|#(?:\(|[A-Za-z_])|\(|\[|\d|\"|-\d)"
)


def _unwrap_single_backtick_code(s: str) -> str:
    """Strip outer single backticks around an Actor code block (`...` or `...`!!)."""
    t = (s or "").strip()
    if len(t) >= 2 and t.startswith("`") and not t.startswith("```"):
        if t.endswith("`") and "`" not in t[1:-1]:
            return t[1:-1].strip()
        if t.endswith("`!!") and "`" not in t[1:-3]:
            return t[1:-3].strip().rstrip("!") + "!!"
    return t


def _is_proven_actor_code_line(line: str) -> bool:
    """Return True if a single line is unmistakably Actor 4.1 code (so prose stripping must not amputate it)."""
    ln = _unwrap_single_backtick_code((line or "").strip())
    if not ln or ln.endswith(":"):
        return False
    if ln.startswith("/*") and ln.endswith("*/"):
        return False
    if re.match(
        r"^(?:(?:Def|Action)\s+[A-Za-z_]\w*\s*\(|(?:inherit|now)\s*\(|loop\s+while\b|if\s*\(|\|\s*[A-Za-z_]\w*\s*(?:,|;|\|))",
        ln,
    ):
        return True
    if not _CODE_START_LINE_RE.match(ln):
        return False
    stmt = ln.rstrip("!; \t")
    if not stmt:
        return False
    if not (":=" in stmt or "(" in stmt or "[" in stmt or ln.endswith("!!") or ln.endswith("!!;")):
        return False
    try:
        return bool(parse_actor(stmt + "!!"))
    except Exception:
        return False


def _strip_leading_prose_before_code(text: str) -> str:
    """If an LLM response contains conversational preamble or trailing prose around Actor 4.1 code, keep only the code."""
    s = _unwrap_single_backtick_code((text or "").strip())
    candidate_full = s if s.endswith("!!") else (s.rstrip("!") + "!!")
    try:
        if parse_actor(candidate_full):
            return s
    except Exception:
        pass

    # Handle leading prose followed by a single-backticked Actor 4.1 code span:
    # e.g. "Let me avoid the `asString` error:\n`base := readScratch(...)!!; vramVal := at(base, #vram)!!`"
    bt_tail_m = re.search(r"`([^`]+)`\s*!*\s*$", s, flags=re.DOTALL)
    if bt_tail_m:
        bt_inner = bt_tail_m.group(1).strip()
        bt_prefix = s[: bt_tail_m.start()].strip()
        if (
            bt_inner
            and ("!!" in bt_inner or ":=" in bt_inner or "(" in bt_inner)
            and _is_likely_actor_code(bt_inner)
            and (not bt_prefix or not _is_proven_actor_code_line(bt_prefix.splitlines()[-1]))
        ):
            return bt_inner

    # Handle inline single-line prose glued directly before an Actor call (e.g. `I'll check it.execShell(Actor[#Host], ...)!!`)
    inline_m = re.search(
        r"(?:[.!?:—-]\s*|\s+)([A-Za-z_]\w*\s*\(\s*Actor\s*\[|Actor\s*\[#\w+\]\s*:=|(?:inherit|now)\s*\()",
        s,
    )
    if inline_m:
        before_inline = s[: inline_m.start(1)].strip()
        if (
            before_inline
            and not _is_likely_actor_code(before_inline)
            and not before_inline.lstrip("` \t").startswith("|")
            and not before_inline.rstrip().endswith(":=")
        ):
            sub = _unwrap_single_backtick_code(s[inline_m.start(1) :].strip())
            if sub and _is_likely_actor_code(sub):
                cand = sub if sub.endswith("!!") else (sub.rstrip("!") + "!!")
                try:
                    if parse_actor(cand):
                        return sub
                except Exception:
                    pass

    lines = s.splitlines()
    first_proven_code_idx: Optional[int] = None
    if len(lines) > 1:
        if _is_proven_actor_code_line(lines[0]):
            first_proven_code_idx = 0
        else:
            for i in range(1, len(lines)):
                first_ln = lines[i].strip()
                if not first_ln or first_ln.endswith(":") or not _CODE_START_LINE_RE.match(first_ln):
                    continue
                sub = _unwrap_single_backtick_code("\n".join(lines[i:]).strip())
                if not _is_likely_actor_code(sub):
                    continue
                cand = sub if sub.endswith("!!") else (sub.rstrip("!") + "!!")
                try:
                    if parse_actor(cand):
                        return sub
                except Exception:
                    if first_proven_code_idx is None and _is_proven_actor_code_line(first_ln):
                        first_proven_code_idx = i
                        break

    # If there is trailing non-code prose after `!!`, try prefixes ending at each `!!`
    if "!!" in s:
        bang_positions = [m.end() for m in re.finditer(r"!!", s)]
        for end_pos in reversed(bang_positions):
            trailing_rest = s[end_pos:].lstrip("; \t\r\n")
            if trailing_rest and _is_likely_actor_code(trailing_rest):
                # Do not amputate subsequent Actor code statements after an intermediate `!!;`!
                continue
            prefix = s[:end_pos].strip()
            p_lines = prefix.splitlines()
            max_start = first_proven_code_idx if first_proven_code_idx is not None else (len(p_lines) - 1)
            for i in range(min(len(p_lines), max_start + 1)):
                first_ln = p_lines[i].strip()
                if not first_ln or first_ln.endswith(":") or not _CODE_START_LINE_RE.match(first_ln):
                    continue
                sub = _unwrap_single_backtick_code("\n".join(p_lines[i:]).strip())
                if not sub or not _is_likely_actor_code(sub):
                    continue
                cand = sub if sub.endswith("!!") else (sub.rstrip("!") + "!!")
                try:
                    if parse_actor(cand):
                        return cand
                except Exception:
                    if _is_proven_actor_code_line(first_ln):
                        break

    if first_proven_code_idx is not None and first_proven_code_idx > 0:
        return _unwrap_single_backtick_code("\n".join(lines[first_proven_code_idx:]).strip())
    return s


def _clean_complete_summary(summary_raw: str) -> str:
    """Clean trailing Actor `/* comments */` or stray trailing `!!` code outside Markdown fences in a `COMPLETE:` reply."""
    s = (summary_raw or "").strip()
    if s.endswith("`") and not s.endswith("```"):
        s = s[:-1].strip()
    # Do not strip `!` if reply ends with a closing Markdown fence ```
    if not s.endswith("```"):
        # If the model appended a standalone Actor `/* note */` or `storeScratch(...)!!` on the final line outside fences, trim it
        fence_count = s.count("```")
        if fence_count % 2 == 0 and "\n" in s:
            lines = s.splitlines()
            while lines:
                tail = lines[-1].strip()
                if tail.startswith("/*") and tail.endswith("*/"):
                    lines.pop()
                    continue
                if tail.endswith("!!") and _is_likely_actor_code(tail):
                    lines.pop()
                    continue
                break
            s = "\n".join(lines).strip()
        if s.endswith("!!"):
            s = s[:-2].strip()
    return s


_JSON_STEP_ALLOWED_KEYS = frozenset(
    {"thought", "reasoning", "plan", "step", "action", "code", "actor_code", "command"}
)


def _try_unwrap_json_actor_step(raw_json: str) -> Optional[str]:
    """Unwrap accidental JSON tool-step envelopes like `{"thought": "...", "code": "loadEngram(...)!!"}`."""
    try:
        obj = json.loads(raw_json, strict=False)
    except Exception:
        return None
    if not isinstance(obj, dict) or not obj:
        return None
    norm_keys = {str(k).strip().lower() for k in obj.keys()}
    if not norm_keys.issubset(_JSON_STEP_ALLOWED_KEYS):
        return None
    for code_key in ("code", "actor_code", "action", "command"):
        val = obj.get(code_key)
        if isinstance(val, str) and val.strip():
            cand = val.strip()
            if _is_likely_actor_code(cand) and (
                "!!" in cand
                or "Actor[" in cand
                or ":=" in cand
                or bool(re.search(r"\b(?:inherit|now|Def|storeScratch|readScratch)\b", cand))
            ):
                return cand if cand.endswith("!!") else f"{cand.rstrip('!')}!!"
    return None


def _is_synthetic_api_error_json(raw_json: str) -> bool:
    """Detect hallucinated synthetic HTTP/API error JSON blobs (e.g. `{"error": {"code": 429, "message": "Rate limit exceeded..."}}`) emitted as LLM text."""
    s = (raw_json or "").strip()
    if s.startswith("```"):
        m = _CODE_FENCE_RE.fullmatch(s)
        if m:
            s = (m.group(2) or "").strip()
    if not (s.startswith("{") and s.endswith("}")):
        return False
    try:
        obj = json.loads(s, strict=False)
    except Exception:
        return False
    if not isinstance(obj, dict) or "error" not in obj:
        return False
    allowed_top = {"error", "status", "success", "code", "message", "type"}
    if not {str(k).strip().lower() for k in obj.keys()}.issubset(allowed_top):
        return False
    err = obj.get("error")
    if isinstance(err, dict):
        err_keys = {str(k).strip().lower() for k in err.keys()}
        return "code" in err_keys and "message" in err_keys
    return False


def _try_unwrap_wrapped_actor_step(body: str) -> Optional[str]:
    """Detect a bare ```json {"thought","code"} or ```text <raw Actor code> envelope mistakenly placed after COMPLETE:."""
    s = (body or "").strip()
    if not s:
        return None
    if s.startswith("{") and s.endswith("}"):
        return _try_unwrap_json_actor_step(s)
    m = _CODE_FENCE_RE.fullmatch(s)
    if not m:
        return None
    flang = (m.group(1) or "").strip().lower()
    fenced = (m.group(2) or "").strip()
    if flang == "json":
        return _try_unwrap_json_actor_step(fenced)
    if (
        flang in ("text", "txt", "actor", "act", "")
        and _is_likely_actor_code(fenced)
        and "!!" in fenced
        and ("Actor[" in fenced or ":=" in fenced)
    ):
        return fenced if fenced.endswith("!!") else f"{fenced.rstrip('!')}!!"
    return None


def _split_code_and_complete(raw_text: str) -> Tuple[str, Optional[str]]:
    """Separate executable Actor 4.1 code chunks from any trailing `COMPLETE:` or conversational summary."""
    text = _unwrap_xml_tool_call((raw_text or "").strip())
    if not text:
        return "", None

    # Reject empty or bang-only outputs (`!!`, `!!!!`) so they NEVER silently finalize as `COMPLETE: Done`!
    if not text.strip("!` \t\r\n"):
        return "", None
    if text.startswith("!!") and len(text) > 2:
        text = text.lstrip("!").strip()
        if not text.strip("!` \t\r\n"):
            return "", None

    # Strip outer single inline backticks if the LLM wrapped the entire line/response in `...`
    if len(text) >= 2 and text.startswith("`") and not text.startswith("```"):
        if text.endswith("`") and "`" not in text[1:-1]:
            text = text[1:-1].strip()
        elif text.endswith("`!!") and "`" not in text[1:-3]:
            text = (text[1:-3].strip().rstrip("!") + "!!")

    # Strip hallucinated `/* Executed N step(s): ... */` prefix comments before executable code (never store or mimic them)
    if re.match(r"^\s*/\*\s*Executed\b", text, flags=re.IGNORECASE):
        stripped_exec = re.sub(
            r"^\s*(?:/\*\s*Executed\b.*?\*/\s*)+",
            "",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        ).strip()
        if stripped_exec and not re.match(r"^`?\s*COMPLETE\s*:", stripped_exec, flags=re.IGNORECASE):
            text = stripped_exec

    # 1. Check leading `COMPLETE:` (optionally preceded by `/* ... */` comments) FIRST so conversational Markdown
    # code blocks (` ```bash `, ` ```python `) inside human-facing answers are NEVER hijacked and executed as Actor 4.1 VM bytecode!
    lead_comp = re.match(
        r"^\s*(?:/\*.*?\*/\s*)*`?\s*COMPLETE\s*:\s*(.+)$",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if lead_comp:
        cleaned_comp = _clean_complete_summary(lead_comp.group(1))
        unwrapped_comp_step = _try_unwrap_wrapped_actor_step(cleaned_comp)
        if unwrapped_comp_step:
            return unwrapped_comp_step, None
        if _is_premature_action_promise_complete(cleaned_comp) or _is_synthetic_api_error_json(cleaned_comp):
            return (
                '__INCOMPLETE_REASONING_STEP__("Do NOT wrap an unexecuted action promise or synthetic JSON error in COMPLETE:; emit raw Actor 4.1 code ending in !! right now")!!',
                None,
            )
        return "", cleaned_comp

    # 2. Check fenced blocks ONLY when tagged as Actor/untagged AND genuinely valid Actor 4.1 code
    m = _CODE_FENCE_RE.search(text)
    if m:
        fence_lang = (m.group(1) or "").strip().lower()
        fenced = (m.group(2) or "").strip()
        fenced_code_probe = re.sub(
            r"(?:^|!!)[ \t]*`?[ \t]*COMPLETE\s*:.*$",
            "!!",
            fenced,
            flags=re.IGNORECASE | re.DOTALL | re.MULTILINE,
        ).strip()
        outside = (text[: m.start()] + "\n" + text[m.end() :]).strip()
        comp_match = re.search(r"^\s*`?\s*COMPLETE\s*:\s*(.+?)\s*`?\s*$", outside, flags=re.IGNORECASE | re.MULTILINE)
        is_actor_fence = (
            fence_lang not in _NON_ACTOR_FENCE_LANGS
            and (_is_likely_actor_code(fenced) or _is_likely_actor_code(fenced_code_probe))
            and (
                fence_lang in ("actor", "act", "smalltalk")
                or "!!" in fenced
                or "Actor[" in fenced
                or ":=" in fenced
                or bool(re.search(r"\b(?:inherit|now|Def|storeScratch|readScratch)\b", fenced))
            )
        )
        outside_is_planning_lead = bool(
            outside
            and not comp_match
            and m.end() >= len(text.strip()) - 4
            and (
                _is_premature_action_promise_complete(outside)
                or (len(outside) < 650 and bool(_INCOMPLETE_THOUGHT_RE.search(outside)))
            )
        )
        if comp_match and is_actor_fence:
            code_part = fenced_code_probe if fenced_code_probe.endswith("!!") else f"{fenced_code_probe.rstrip('!')}!!"
            comp_sum = _clean_complete_summary(comp_match.group(1))
            if _is_premature_combined_complete(code_part, comp_sum):
                return code_part, None
            return code_part, comp_sum
        if is_actor_fence and (not outside or outside_is_planning_lead):
            text = fenced
        elif fence_lang in _NON_ACTOR_FENCE_LANGS:
            # Unwrap JSON agent-step wrappers like ```json {"thought": "...", "code": "loadEngram(...)!!"} ```
            # emitted by some models (e.g. Qwen4) instead of sending raw JSON as a final user reply!
            if fence_lang == "json" and not comp_match and not outside:
                unwrapped_json_code = _try_unwrap_json_actor_step(fenced)
                if unwrapped_json_code:
                    return unwrapped_json_code, None
                if _is_synthetic_api_error_json(fenced):
                    return (
                        '__INCOMPLETE_REASONING_STEP__("Do NOT emit synthetic JSON API error payloads; you are running locally on ActorII VM — output raw 1993 Actor 4.1 code ending in !! or COMPLETE: <summary>")!!',
                        None,
                    )
            # Unwrap bare ```text / ```txt fences containing ONLY raw executable Actor 4.1 code (Qwen4 quirk)
            if (
                fence_lang in ("text", "txt")
                and not comp_match
                and not outside
                and _is_likely_actor_code(fenced)
                and "!!" in fenced
                and ("Actor[" in fenced or ":=" in fenced)
            ):
                return (fenced if fenced.endswith("!!") else f"{fenced.rstrip('!')}!!"), None
            # Conversational answer containing a bash/python/json tutorial block without leading `COMPLETE:`
            if comp_match:
                return "", _clean_complete_summary(text)
            if "!!" not in outside or not _is_likely_actor_code(outside):
                return "", text.strip()
    elif text.startswith("{") and text.endswith("}"):
        unwrapped_json_code = _try_unwrap_json_actor_step(text)
        if unwrapped_json_code:
            return unwrapped_json_code, None
        if _is_synthetic_api_error_json(text):
            return (
                '__INCOMPLETE_REASONING_STEP__("Do NOT emit synthetic JSON API error payloads; you are running locally on ActorII VM — output raw 1993 Actor 4.1 code ending in !! or COMPLETE: <summary>")!!',
                None,
            )

    # 3. Check if there is a trailing COMPLETE: directive after Actor code (either on a new line or after `!!`)
    comp_idx = re.search(
        r"(?:^|!!)[ \t]*`?[ \t]*COMPLETE\s*:\s*(.+)$",
        text,
        flags=re.IGNORECASE | re.DOTALL | re.MULTILINE,
    )
    if comp_idx and text[: comp_idx.start()].count('"') % 2 == 0:
        raw_before = text[: comp_idx.start()].strip()
        before = _strip_leading_prose_before_code(raw_before)
        summary = _clean_complete_summary(comp_idx.group(1))
        if before and _is_likely_actor_code(before):
            if not before.endswith("!!"):
                before = before.rstrip("!").rstrip(";").strip() + "!!"
            if _is_premature_combined_complete(before, summary):
                return before, None
            return before, summary
        if raw_before and (
            raw_before.endswith(":")
            or _is_premature_action_promise_complete(raw_before)
            or bool(_INCOMPLETE_THOUGHT_RE.search(raw_before))
        ):
            return (
                '__INCOMPLETE_REASONING_STEP__("HALLUCINATED_EXECUTION_BLOCKED: You wrote planning prose followed directly by COMPLETE: without executing any Actor 4.1 code (0 VM ops ran)! Output ONLY raw executable Actor 4.1 code ending in !! right now")!!',
                None,
            )
        if _is_premature_action_promise_complete(summary) or _is_synthetic_api_error_json(summary):
            return (
                '__INCOMPLETE_REASONING_STEP__("Do NOT wrap an unexecuted action promise or synthetic JSON error in COMPLETE:; emit raw Actor 4.1 code ending in !! right now")!!',
                None,
            )
        return "", summary

    text = _strip_leading_prose_before_code(text)

    # Conversational prose detection: if the model replied in natural language without Actor code constructs,
    # treat it directly as a conversational completion unless it is mid-step planning prose ("Let me check...").
    if not _is_likely_actor_code(text):
        cleaned_prose = _clean_complete_summary(text)
        if not cleaned_prose:
            return "", None
        if _is_premature_action_promise_complete(cleaned_prose) or (
            len(cleaned_prose) < get_harness_knob("incomplete_thought_short_chars")
            and re.search(
                r"\b(?:let me|let's check|i'll check|i will check|let me read|let me search|let's inspect|next step|will run|now let's|now i will)\b",
                text,
                flags=re.IGNORECASE,
            )
        ):
            return (
                '__INCOMPLETE_REASONING_STEP__("Output executable Actor 4.1 code ending in !! instead of narrating your next step in prose")!!',
                None,
            )
        return "", cleaned_prose

    # Strip stray trailing quote/brace punctuation emitted right after `!!` (e.g. `execShell(..., 10)!!"`)
    if re.search(r"!![\"'}\]]+\s*$", text):
        cand_trim = re.sub(r"(!!)[\"'}\]]+\s*$", r"\1", text)
        try:
            if parse_actor(cand_trim):
                text = cand_trim
        except Exception:
            pass

    if not text.endswith("!!"):
        text = text.rstrip("!") + "!!"
    return text, None


def extract_actor_action(raw_text: str) -> str:
    """Extract clean 1993 Actor code or a `COMPLETE:` directive from an LLM response."""
    code_part, comp_summary = _split_code_and_complete(raw_text)
    if code_part and comp_summary:
        return f"{code_part}\nCOMPLETE: {comp_summary}"
    if comp_summary is not None and not code_part:
        return f"COMPLETE: {comp_summary}"
    return code_part


_COMPACTED_LEDGER_BANNER = (
    "[ARCHIVED INDEX ONLY — truncated previews may omit later updates or details; "
    "always call recallEpisodes(Actor[#Memory], \"<query>\", 8) to inspect full chronological episodes before answering about past facts, numbers, or changes.] "
)


_INCOMPLETE_THOUGHT_RE = re.compile(
    r"(?:\b(?:let me|let's|i will|i'll|i need to|i just need to|i am going to|i'm going to|"
    r"now i'll|next i'll|first,?\s+i'll|going to check|going to inspect)\b|"
    r"(?:^|[.!?]\s+)(?:checking|inspecting|reading|running|testing|verifying|looking|searching|"
    r"writing|building|creating|calling|querying|trying)\b)",
    flags=re.IGNORECASE,
)


_PREMATURE_ACTION_PROMISE_RE = re.compile(
    r"(?:"
    r"\blet\s+me\s+(?!know\b)(?:actually\s+|first\s+|just\s+|now\s+)*(?:ask|check|inspect|read|look|search|query|run|test|verify|fetch|pull|"
    r"consult|ping|call|find|examine|review|see|start|begin|implement|build|write|create|draft|edit|fix|debug|grab|open|load|kick|"
    r"retry|re-run|rerun|try|proceed|continue|patch|update|save|apply|execute|recheck|re-check|wire)\b"
    r"|\b(?:(?:i'll|i\s+will|i'm\s+going\s+to|i\s+am\s+going\s+to|let's)\s+(?:(?:need\s+to|have\s+to|actually|first|just|now)\s+)*|"
    r"i\s+(?:need\s+to|have\s+to|must|just\s+need\s+to)\s+(?:first\s+|now\s+)?)"
    r"(?:ask\s+skippy|check|inspect|read|search|query|run|test|verify|fetch|consult|call|look\s+at|look\s+into|open|examine|implement|build|write|start|begin|kick|"
    r"retry|re-run|rerun|try|proceed|continue|patch|update|save|apply|execute|fix|debug|edit|create|recheck|re-check|wire)\b"
    r"|\b(?:see|running|executing|emitting)\s+(?:the\s+)?(?:bytecode|actor\s+code|code|command)\s+below\b"
    r"|\bnext(?:\s+step)?\s*[—–:\-]\s*(?:to\s+)?(?:write|build|implement|wire|create|add|run|test|verify|check|inspect|update|patch|deploy|configure|start|define|persist|relay|fetch|query|read|fix|edit)\b"
    r"|(?:^|(?:[.!?]|\b(?:step|round|phase|next(?:\s+step)?)\s*\d*\s*[—–:\-])\s+)"
    r"(?:reading|checking|inspecting|running|testing|verifying|looking|searching|"
    r"writing|building|creating|calling|querying|trying|asking|consulting|fetching|implementing|"
    r"starting|loading|opening|reviewing|working\s+on|retrying|patching|updating|saving|applying)\b"
    r"(?!\s+(?:done|complete|completed|finished|passed|succeeded|ready|fixed|verified|confirmed|failed|works|worked|is\s+(?:done|complete|ready|finished))\b)"
    r")",
    flags=re.IGNORECASE,
)

_PREMATURE_USER_GATE_RE = re.compile(
    r"(?:\b(?:let\s+me\s+know|if\s+you\s+want|if\s+you'd\s+like|if\s+you\s+prefer|if\s+you\s+approve|if\s+that\s+looks\s+good|"
    r"want\s+me\s+to|would\s+you\s+like|shall\s+i|should\s+i|say\s+the\s+word|your\s+call|"
    r"once\s+you\s+confirm|after\s+your\s+review|awaiting\s+your|waiting\s+for\s+your|before\s+i\s+proceed)\b"
    r"|\bsay\s+[\"'“][^\"'”]{1,40}[\"'”]\s+and\s+i(?:'ll|\s+will)\b)",
    flags=re.IGNORECASE,
)

_PREMATURE_DEFER_RE = re.compile(
    r"\b(?:later|next\s+time|in\s+the\s+future|tomorrow|on\s+the\s+next\s+run|when\s+needed|when\s+you're\s+ready|"
    r"once\s+you\s+confirm|after\s+your\s+review|awaiting\s+your|if\s+you\s+hit|when\s+you\s+ask)\b",
    flags=re.IGNORECASE,
)


_PREMATURE_STAGED_NOTE_RE = re.compile(
    r"^\s*(?:staged|staging(?:\s+\w+){0,3}|step\s+\d+\s*(?:staged|ready)?)\s*[.!]?\s*$",
    flags=re.IGNORECASE,
)


def _is_premature_action_promise_complete(summary: str) -> bool:
    """Detect `COMPLETE:` / prose replies that end by narrating an unexecuted next step ('Let me ask him.', 'I'll start implementing Phase 1 now...')."""
    s = str(summary or "").strip()
    max_chars = get_harness_knob("premature_promise_max_chars")
    short_chars = get_harness_knob("premature_promise_short_chars")
    tail_n = get_harness_knob("premature_promise_tail_sentences")
    if not s or len(s) >= max_chars:
        return False
    if _PREMATURE_STAGED_NOTE_RE.match(s):
        return True
    if s.endswith("?"):
        return False
    if len(s) < short_chars:
        if _PREMATURE_USER_GATE_RE.search(s):
            return False
        return bool(_PREMATURE_ACTION_PROMISE_RE.search(s))
    paras = [p.strip() for p in re.split(r"\n\s*\n", s) if p.strip()]
    last_para = paras[-1] if paras else s
    if last_para.startswith("```") or last_para.startswith("|") or last_para.endswith("?"):
        return False
    tail_context = "\n\n".join(paras[-2:]) if len(paras) >= 2 else last_para
    if _PREMATURE_USER_GATE_RE.search(tail_context) or "?" in last_para:
        return False
    tail_sents = [seg.strip() for seg in re.split(r"(?<=[.!?])\s+", last_para) if seg.strip()]
    for sent in tail_sents[-tail_n:]:
        if _PREMATURE_DEFER_RE.search(sent) or _PREMATURE_USER_GATE_RE.search(sent) or sent.endswith("?"):
            continue
        if re.match(r"^(?:if|when|whenever|unless|once\s+you)\b", sent, flags=re.IGNORECASE):
            continue
        if _PREMATURE_ACTION_PROMISE_RE.search(sent):
            return True
    return False


def _is_premature_combined_complete(code_part: str, summary: str) -> bool:
    """Detect when an LLM attaches a per-step `COMPLETE:` note to an unseen grammar/diagnostic lookup or mid-step chunk."""
    if get_harness_knob("strip_premature_combined_complete") <= 0:
        return False
    s = str(summary or "").strip()
    c = str(code_part or "").strip()
    if not s or not c:
        return False
    if _is_premature_action_promise_complete(s) or _is_synthetic_api_error_json(s):
        return True
    if re.search(
        r"\b(?:before\s+(?:rewriting|implementing|building|proceeding|retrying|patching|writing|editing|fixing|defining|running|creating)|"
        r"fetching\b[^.!?]{0,80}\bbefore\b|queried\s+grammar\s+twin|grammar\s+lookup\s+for)\b",
        s,
        flags=re.IGNORECASE,
    ):
        return True
    if re.search(r"\b(?:queryConstructsForTask|diagnoseError)\s*\(\s*Actor\[\s*#Grammar\s*\]", c):
        return True
    # Single-word scratchpad staging labels (e.g. `storeScratch(..., #gbAllConfigs, ...)!!\nCOMPLETE: configs`)
    if (
        re.match(r"^[A-Za-z_][A-Za-z0-9_-]{0,30}\.?$", s)
        and s.rstrip(".").lower() not in ("done", "ok", "yes", "no", "true", "false", "pass", "passed", "ready")
        and "storeScratch" in c
        and "#answer" not in c
    ):
        return True
    return False


def _is_incomplete_thought_prose(cleaned_check: str) -> bool:
    """Detect mid-turn thinking-out-loud prose (e.g. 'Checking what primitives exist:' or 'COMPLETE: I'll start implementing Phase 1 now...') that forgot to emit Actor code."""
    s = str(cleaned_check or "").strip()
    max_chars = get_harness_knob("premature_promise_max_chars")
    short_thought_chars = get_harness_knob("incomplete_thought_short_chars")
    if not s or len(s) >= max_chars:
        return False
    lead_comp = re.match(
        r"^\s*(?:/\*.*?\*/\s*)*`?\s*COMPLETE\s*:\s*(.+)$",
        s,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if lead_comp:
        return _is_premature_action_promise_complete(lead_comp.group(1)) or _is_synthetic_api_error_json(lead_comp.group(1))
    if _is_synthetic_api_error_json(s):
        return True
    mid_comp = re.search(r"(?:^|!!)[ \t]*`?[ \t]*COMPLETE\s*:", s, flags=re.IGNORECASE | re.MULTILINE)
    if mid_comp and s[: mid_comp.start()].count('"') % 2 == 0:
        raw_pre = s[: mid_comp.start()].strip()
        code_pre = _strip_leading_prose_before_code(raw_pre)
        if raw_pre and not (code_pre and _is_likely_actor_code(code_pre)):
            if (
                raw_pre.endswith(":")
                or _is_premature_action_promise_complete(raw_pre)
                or bool(_INCOMPLETE_THOUGHT_RE.search(raw_pre))
            ):
                return True
        return False
    if re.search(r"\bCOMPLETE\s*:", s, flags=re.IGNORECASE):
        return False
    if _is_likely_actor_code(s):
        return False
    if _is_premature_action_promise_complete(s):
        return True
    if len(s) >= short_thought_chars:
        return False
    if s.endswith(":"):
        return True
    return bool(_INCOMPLETE_THOUGHT_RE.search(s))


@actor_bridge(name="LLMBridge")
class LLMBridge:
    """First-class raw LLM completion primitive exposed in Actor bytecode as `Actor[#LLM]`."""

    def __init__(self, vm: ActorVM) -> None:
        self.vm = vm

    @actor_query
    def countTokens(self, text_or_messages: Any) -> int:
        """Estimate token count for a prompt string or message collection (Tier 0 `@actor_query`)."""
        if isinstance(text_or_messages, (list, tuple, ActorOrderedCollection)):
            total_chars = 0
            msg_count = 0
            for item in text_or_messages:
                msg_count += 1
                if isinstance(item, dict):
                    total_chars += len(str(item.get("content", ""))) + len(str(item.get("role", "")))
                elif isinstance(item, Dictionary):
                    c = item._entries.get(Symbol("content")) or item._entries.get("content") or ""
                    r = item._entries.get(Symbol("role")) or item._entries.get("role") or ""
                    total_chars += len(str(c)) + len(str(r))
                else:
                    total_chars += len(str(item))
            return max(1, (total_chars + 3) // 4 + msg_count * 4)
        s = str(text_or_messages or "")
        return max(1, (len(s) + 3) // 4) if s else 0

    def _build_append_only_messages(
        self,
        harness_obj: Agent,
        sandbox: "VMSandboxBridge",
    ) -> List[Dict[str, str]]:
        """Build a strictly append-only multi-message chat array so hybrid Gated-DeltaNet / KV-cache slots hit `f_keep=1.0` across steps."""
        goal = str(harness_obj._fields.get("goal", "") or "")
        raw_max_steps = harness_obj._fields.get("maxSteps")
        max_steps = 0 if raw_max_steps is None else int(raw_max_steps)
        max_steps_lbl = f"{max_steps}" if max_steps > 0 else "(unlimited)"
        step_log_obj = harness_obj._fields.get("stepLog")
        chat_hist = sandbox.getChatHistory(harness_obj)
        turn_key = (id(step_log_obj), goal)

        cache: Optional[Dict[str, Any]] = getattr(harness_obj, "_kv_turn_cache", None)
        if not isinstance(cache, dict) or cache.get("key") != turn_key:
            # 1. Static system message (100% goal-invariant across ALL turns & steps so KV prefix stays locked!)
            grammar_obj = getattr(sandbox, "grammar_graph", None)
            core_grammar = (
                grammar_obj.compactCoreReference()
                if grammar_obj is not None and hasattr(grammar_obj, "compactCoreReference")
                else ""
            )
            inst_txt = ""
            if _is_harness_method_overridden(harness_obj, "instructionBlock"):
                try:
                    inst_txt = str(self.vm.eval_chunk("instructionBlock(Actor[#Harness])!!") or "").strip()
                except Exception:
                    inst_txt = ""
            if not inst_txt:
                inst_txt = sandbox.defaultInstructions()
            static_sys = (str(getattr(harness_obj, "system_prompt", "") or "").strip() or HARNESS_SYSTEM_PROMPT)
            static_id = f"[Agent Identity]\nName: {harness_obj.name} | Class: {harness_obj.class_name}"
            sys_parts = [
                static_sys,
                static_id,
                inst_txt,
            ]
            if core_grammar:
                sys_parts.append(core_grammar)
            sys_msg = {"role": "system", "content": "\n\n".join(p for p in sys_parts if p)}

            # 2. Append-Only Epoch History Window:
            # Instead of a sliding `chat_hist[-6:]` window (which shifts message #1 right after `sys_msg` on EVERY turn
            # and invalidates cross-turn KV cache), anchor `anchor_idx` and append turns monotonically up to 14 turns
            # before rolling the epoch forward to `len(chat_hist) - 4`!
            epoch_turns: List[Any] = []
            if chat_hist:
                anchor = getattr(harness_obj, "_kv_history_anchor", None)
                if (
                    isinstance(anchor, tuple)
                    and len(anchor) == 2
                    and 0 <= anchor[1] < len(chat_hist)
                    and id(chat_hist[anchor[1]]) == anchor[0]
                    and (len(chat_hist) - anchor[1]) <= int(get_harness_knob("kv_epoch_max_turns"))
                ):
                    anchor_idx = anchor[1]
                else:
                    anchor_idx = max(0, len(chat_hist) - 4)
                    setattr(harness_obj, "_kv_history_anchor", (id(chat_hist[anchor_idx]), anchor_idx))
                epoch_turns = chat_hist[anchor_idx:]

            prior_msgs: List[Dict[str, str]] = []
            for t in epoch_turns:
                if not isinstance(t, dict):
                    continue
                u_txt = str(t.get("user") or "").strip()
                r_txt = str(t.get("reply") or "").strip()
                if u_txt == "[COMPACTED PRIOR TURNS]":
                    # Never head-truncate compacted turn ledgers (which would drop the newest archived turns
                    # while leaving older stale facts visible!). Preserve banner + tail up to compacted_ledger_limit chars.
                    ledger_limit = int(get_harness_knob("compacted_ledger_limit"))
                    if len(r_txt) > ledger_limit:
                        if r_txt.startswith(_COMPACTED_LEDGER_BANNER):
                            body_part = r_txt[len(_COMPACTED_LEDGER_BANNER):]
                            tail_budget = max(1, ledger_limit - len(_COMPACTED_LEDGER_BANNER) - 4)
                            r_txt = _COMPACTED_LEDGER_BANNER + "... " + body_part[-tail_budget:]
                        else:
                            r_txt = "... " + r_txt[-max(1, ledger_limit - 4):]
                elif len(r_txt) > 1600:
                    r_txt = r_txt[:1597] + "..."
                # Keep prior assistant messages strictly canonical (`COMPLETE: ...`) — NEVER inject synthetic
                # `/* Executed N step(s): ... */` Actor comments into the assistant role, or quantized local models
                # mimic that comment template and emit fake-executed `/* Executed ... */\nCOMPLETE:` replies!
                if u_txt:
                    prior_msgs.append({"role": "user", "content": u_txt})
                    prior_msgs.append({"role": "assistant", "content": f"COMPLETE: {r_txt}"})

            # 3. Initial user message for this turn (built ONCE at Step 1 and NEVER mutated on Steps 2..N!)
            # Reuse `cachedEngramCtx` already fetched by `AgentHarness>>step` (avoids double Neo4j/embedding calls & honors evolved `selectEngramContext`).
            cached_engram = harness_obj._fields.get("cachedEngramCtx")
            if cached_engram is not None:
                hydrated = str(cached_engram).strip()
            else:
                mem_obj = getattr(sandbox, "memory_graph", None)
                hydrated = mem_obj.hydrateContext(goal) if mem_obj is not None else ""

            if _is_harness_method_overridden(harness_obj, "selectGrammarContext"):
                cached_grammar = harness_obj._fields.get("cachedGrammarCtx")
                task_grammar = str(cached_grammar or "").strip()
            else:
                task_grammar = (
                    grammar_obj.queryTaskSpecificConstructs(goal)
                    if grammar_obj is not None and hasattr(grammar_obj, "queryTaskSpecificConstructs")
                    else ""
                )
            policy_txt = ""
            try:
                p_val = self.vm.eval_chunk("policyNote(Actor[#Harness])!!")
                policy_txt = str(p_val or "").strip()
            except Exception:
                policy_txt = ""

            if hydrated:
                hydrated = _trim_engram_context(hydrated, max_chars=2800)

            dead_ends_txt = ""
            try:
                planner_ref = self.vm.global_vars.get("Actor", {}).get("Planner")
                planner_py = getattr(planner_ref, "_target", getattr(planner_ref, "target", planner_ref))
                if planner_py is not None and hasattr(planner_py, "recallDeadEnds"):
                    de_res = planner_py.recallDeadEnds(goal, 3)
                    de_items = de_res.at(Symbol("deadEnds")) if isinstance(de_res, Dictionary) else None
                    if de_items and len(de_items) > 0:
                        de_lines = []
                        for item in list(de_items)[:3]:
                            if isinstance(item, Dictionary):
                                act_s = str(item.at(Symbol("actionSig")) or "")[:80]
                                err_s = str(item.at(Symbol("errorSig")) or "")[:80]
                                if act_s:
                                    de_lines.append(f"- Avoid `{act_s}` (failed: {err_s})")
                        if de_lines:
                            dead_ends_txt = "[KNOWN DEAD ENDS TO AVOID]:\n" + "\n".join(de_lines)
            except Exception:
                dead_ends_txt = ""

            init_lines: List[str] = []
            if policy_txt:
                init_lines.append(f"[HARNESS RUNTIME POLICY OVERRIDE]:\n{policy_txt}")
            if hydrated:
                init_lines.append(hydrated)
            if dead_ends_txt:
                init_lines.append(dead_ends_txt)
            if task_grammar:
                init_lines.append(task_grammar)
            init_lines.append(f"LIVE POOL SUMMARY: {sandbox.poolSummary(goal)}")
            init_lines.append(f"SCRATCHPAD (`Actor[#Harness].scratchpad`): {sandbox.formatScratchpad(harness_obj)}")
            init_lines.append(f"GOAL: {goal}")
            init_lines.append(
                f"STEP: 1 of {max_steps_lbl}\n"
                "Output ONLY a single raw 1993 Actor 4.1 code chunk ending in `!!` or `COMPLETE: <your answer>`."
            )
            turn_user_msg = {"role": "user", "content": "\n\n".join(init_lines)}

            cache = {
                "key": turn_key,
                "base_messages": [sys_msg, *prior_msgs, turn_user_msg],
                "step_pairs": [],  # List[Tuple[int, Dict[str, str], Dict[str, str]]]
                "pair_offset": 0,
            }
            setattr(harness_obj, "_kv_turn_cache", cache)

        messages: List[Dict[str, str]] = list(cache["base_messages"])
        step_entries = list(step_log_obj) if isinstance(step_log_obj, (ActorOrderedCollection, list)) else []
        cached_pairs: List[Tuple[int, Dict[str, str], Dict[str, str]]] = cache["step_pairs"]

        # Append any newly executed steps without ever mutating earlier cached step pairs!
        start_idx = len(cached_pairs)
        for idx in range(start_idx, len(step_entries)):
            entry = step_entries[idx]
            if not isinstance(entry, dict):
                continue
            st_n = int(entry.get("step", idx + 1) or (idx + 1))
            st_status = str(entry.get("status", "ok"))
            raw_act = str(entry.get("action") or "").strip()
            if "__HALLUCINATED_XML_TOOL_CALL__" in raw_act:
                asst_act = "<invalid XML tool call>"
            elif len(raw_act) <= int(get_harness_knob("step_action_compact_chars")):
                asst_act = raw_act
            else:
                asst_act = sandbox._compact_step_action_for_history(raw_act)
            asst_msg = {"role": "assistant", "content": asst_act or "nil!!"}

            cur_scratch = sandbox.formatScratchpad(harness_obj)
            next_st = st_n + 1
            if st_status == "error":
                err_txt = str(entry.get("error") or "")
                diag_txt = sandbox.formatErrorDiagnostic(harness_obj) if idx == len(step_entries) - 1 else f"Error: {err_txt}"
                obs_body = (
                    f"[Step {st_n} ROLLED BACK]\n{diag_txt}\n"
                    f"SCRATCHPAD (`Actor[#Harness].scratchpad`): {cur_scratch}\n"
                    f"STEP: {next_st} of {max_steps_lbl}\n"
                    "Self-correct with valid 1993 Actor 4.1 code ending in `!!` or reply `COMPLETE: <clear explanation>`."
                )
            else:
                res_repr = repr(entry.get("result"))
                is_read_file_act = "readFile(" in str(entry.get("action") or "")
                max_res_chars = int(
                    get_harness_knob("max_res_chars_file" if is_read_file_act else "max_res_chars_default")
                )
                if len(res_repr) > max_res_chars:
                    res_repr = res_repr[:max_res_chars] + "...'"
                unhandled_hint = entry.get("unhandled_selector")
                hint_line = (
                    f"\n[Warning: `{unhandled_hint}` is not a defined method on that receiver — call `methodsOf(Actor[#VM], #ClassName)!!` to inspect real selectors!]"
                    if unhandled_hint
                    else ""
                )
                nudge_line = sandbox._step_loop_nudge(step_entries[: idx + 1])
                midpoint_line = sandbox._midpoint_implementation_nudge(
                    harness_obj, step_entries[: idx + 1], st_n
                )
                obs_body = (
                    f"[Step {st_n} OK | gas={entry.get('gas_used', 0)} ops]\n"
                    f"LAST RESULT: {res_repr}{hint_line}{nudge_line}{midpoint_line}\n"
                    f"SCRATCHPAD (`Actor[#Harness].scratchpad`): {cur_scratch}\n"
                    f"STEP: {next_st} of {max_steps_lbl}\n"
                    "Execute the next 1993 Actor 4.1 expression ending in `!!`, or if you have enough information to answer the user, reply `COMPLETE: <detailed answer>`."
                )
            obs_msg = {"role": "user", "content": obs_body}
            cached_pairs.append((st_n, asst_msg, obs_msg))

        pair_offset = int(cache.get("pair_offset", 0) or 0)
        if len(cached_pairs) - pair_offset > 40:
            pair_offset = len(cached_pairs) - 28
            cache["pair_offset"] = pair_offset

        def _assemble(offset: int) -> List[Dict[str, str]]:
            assembled = list(cache["base_messages"])
            for _, a_m, u_m in cached_pairs[offset:]:
                assembled.append(a_m)
                assembled.append(u_m)
            return assembled

        messages = _assemble(pair_offset)
        token_budget = int(harness_obj._fields.get("tokenBudget") or 44000)
        if token_budget > 0 and self.countTokens(messages) > token_budget:
            while pair_offset < max(0, len(cached_pairs) - 2) and self.countTokens(messages) > token_budget:
                step_advance = max(2, (len(cached_pairs) - pair_offset) // 4)
                pair_offset = min(len(cached_pairs) - 2, pair_offset + step_advance)
                messages = _assemble(pair_offset)
            cache["pair_offset"] = pair_offset

        return messages

    @actor_query
    def complete(self, prompt_or_messages: Any, options_or_harness: Any = None) -> str:
        """Invoke the active LLM directly from Actor bytecode (`complete(Actor[#LLM], promptText, self)`)."""
        allow_shadow = (
            options_or_harness == Symbol("allowShadow")
            or options_or_harness == "allowShadow"
        )
        if getattr(self.vm, "_in_shadow_run", False) and not allow_shadow:
            return "COMPLETE: Shadow dry-run stub"

        harness_obj = (
            options_or_harness
            if isinstance(options_or_harness, Agent)
            else self.vm.global_vars.get("Actor", {}).get("Harness")
        )

        if isinstance(prompt_or_messages, (list, tuple, ActorOrderedCollection)):
            parts = []
            for item in prompt_or_messages:
                if isinstance(item, dict):
                    parts.append(f"{item.get('role', 'user')}: {item.get('content', '')}")
                elif isinstance(item, Dictionary):
                    role = item._entries.get(Symbol("role")) or item._entries.get("role") or "user"
                    content = item._entries.get(Symbol("content")) or item._entries.get("content") or ""
                    parts.append(f"{role}: {content}")
                else:
                    parts.append(str(item))
            prompt_str = "\n".join(parts)
        else:
            prompt_str = str(prompt_or_messages or "")

        if isinstance(harness_obj, Agent):
            custom_prov = getattr(harness_obj, "custom_provider", None) or getattr(self.vm, "ai_provider", None)
            sandbox_ref = self.vm.global_vars.get("Actor", {}).get("Sandbox")
            sandbox_py = getattr(sandbox_ref, "_target", sandbox_ref)
            use_append_only_http = (
                custom_prov is None
                and isinstance(options_or_harness, Agent)
                and getattr(harness_obj, "class_name", "") == "AgentHarness"
                and isinstance(sandbox_py, VMSandboxBridge)
                and "GOAL: " in prompt_str
                and not _is_harness_method_overridden(harness_obj, "buildStepPrompt")
            )

            if use_append_only_http:
                step_num = int(harness_obj._fields.get("stepCount", 1) or 1)
                turn_id = str(getattr(harness_obj, "_active_turn_id", "") or "live-turn")
                messages = self._build_append_only_messages(harness_obj, sandbox_py)
                client = ValkyrieLLMClient(
                    endpoint=harness_obj.endpoint,
                    model=harness_obj.model,
                )
                try:
                    try:
                        raw_reply = client.complete_messages(messages, max_tokens=4096, temperature=0.2)
                    except Exception as first_exc:
                        err_low = str(first_exc).lower()
                        is_ctx_err = any(
                            tok in err_low
                            for tok in ("exceed", "context", "http error 400", "too long", "token")
                        )
                        if not is_ctx_err or len(messages) <= 2:
                            raise
                        # Auto-recover once from context overflow by dropping prior turns & old steps,
                        # keeping system + goal + latest step pair (each message bounded).
                        cache_obj = getattr(harness_obj, "_kv_turn_cache", None)
                        sys_m = messages[0]
                        goal_m = (
                            cache_obj["base_messages"][-1]
                            if isinstance(cache_obj, dict) and cache_obj.get("base_messages")
                            else messages[1]
                        )
                        trimmed_msgs: List[Dict[str, str]] = [sys_m]
                        goal_txt = str(goal_m.get("content") or "")
                        if len(goal_txt) > 8000:
                            goal_txt = goal_txt[:4000] + "\n...[trimmed for context]...\n" + goal_txt[-3500:]
                        trimmed_msgs.append({"role": "user", "content": goal_txt})
                        if len(messages) >= 4:
                            for tail_m in messages[-2:]:
                                t_txt = str(tail_m.get("content") or "")
                                if len(t_txt) > 6000:
                                    t_txt = t_txt[:3000] + "\n...[trimmed for context]...\n" + t_txt[-2500:]
                                trimmed_msgs.append({"role": tail_m.get("role", "user"), "content": t_txt})
                        messages = trimmed_msgs
                        raw_reply = client.complete_messages(messages, max_tokens=4096, temperature=0.2)
                    stats1 = dict(client.last_call_stats or {})
                    agg_p_tok = int(stats1.get("prompt_tokens") or 0)
                    agg_c_tok = int(stats1.get("completion_tokens") or 0)
                    agg_lat_ms = float(stats1.get("latency_ms") or 0.0)
                    cleaned_check = _strip_leading_prose_before_code(
                        _unwrap_xml_tool_call(str(raw_reply or "").strip())
                    )
                    hallucinated_exec_comment = bool(
                        step_num <= 1
                        and re.match(
                            r"^\s*(?:/\*\s*Executed\b.*?\*/\s*)+`?\s*COMPLETE\s*:",
                            cleaned_check,
                            flags=re.IGNORECASE | re.DOTALL,
                        )
                    )
                    is_incomplete_thought = hallucinated_exec_comment or _is_incomplete_thought_prose(cleaned_check)
                    if is_incomplete_thought:
                        was_premature_comp = (
                            hallucinated_exec_comment
                            or bool(
                                re.match(r"^\s*(?:/\*.*?\*/\s*)*`?\s*COMPLETE\s*:", cleaned_check, flags=re.IGNORECASE)
                            )
                            or _is_premature_action_promise_complete(cleaned_check)
                        )
                        nudge_txt = (
                            "DO NOT emit `COMPLETE:` with an unexecuted plan/action promise ('I'll start implementing...', 'Let me...') "
                            "or fake `/* Executed ... */` comments — stopping here terminates your turn before any code runs! "
                            "Output ONLY a single raw executable 1993 Actor 4.1 command ending in `!!` right now to execute your next step "
                            "(e.g. `recallEpisodes(Actor[#Memory], \"...\", 6)!!` or `inherit(...)!!`). "
                            "No prose, no `/* Executed */` comments, no `COMPLETE:`:"
                            if was_premature_comp
                            else (
                                "Now output ONLY the single executable 1993 Actor 4.1 expression ending in `!!` "
                                "or `COMPLETE: <final summary>` if the task is already finished. Do NOT output prose:"
                            )
                        )
                        cont_msgs = [
                            *messages,
                            {"role": "assistant", "content": str(raw_reply).strip()},
                            {
                                "role": "user",
                                "content": nudge_txt,
                            },
                        ]
                        raw_reply = client.complete_messages(cont_msgs, max_tokens=4096, temperature=0.2)
                        stats2 = dict(client.last_call_stats or {})
                        agg_p_tok += int(stats2.get("prompt_tokens") or 0)
                        agg_c_tok += int(stats2.get("completion_tokens") or 0)
                        agg_lat_ms += float(stats2.get("latency_ms") or 0.0)
                        stats = stats2 or stats1
                    else:
                        stats = stats1
                    GLOBAL_TELEMETRY.log_llm_call(
                        turn_id=turn_id,
                        step=step_num,
                        endpoint=str(stats.get("endpoint") or client.endpoint),
                        model=str(harness_obj.model),
                        message_count=int(stats.get("message_count") or len(messages)),
                        prompt_tokens=agg_p_tok,
                        completion_tokens=agg_c_tok,
                        latency_ms=agg_lat_ms,
                        raw_reply=str(raw_reply or ""),
                        extracted_action=extract_actor_action(str(raw_reply or "")),
                    )
                except Exception as exc:
                    if os.environ.get("ACTORII_BENCH_STRICT") == "1" or os.environ.get("ACTORII_LLM_FAIL_FAST_ON_ERROR") == "1":
                        raise
                    exc_str = str(exc)
                    is_live_http_or_timeout = any(
                        tok in exc_str.lower()
                        for tok in ("http error", "exceed", "context", "timed out", "timeout", "status 4", "status 5")
                    )
                    if is_live_http_or_timeout:
                        raw_reply = f"COMPLETE: [LLM Error at Step {step_num}] {exc_str[:400]}"
                    else:
                        mem_keys = sorted(str(k).lstrip("#") for k in harness_obj.memory()._entries.keys())
                        raw_reply = (
                            f"[{harness_obj.name} ({harness_obj.class_name})] Processed: {prompt_str} "
                            f"(memory_keys={mem_keys}, error={exc})"
                        )
                harness_obj.last_response = str(raw_reply)
            else:
                saved_hist = list(harness_obj._history) if hasattr(harness_obj, "_history") else []
                harness_obj.clearHistory()
                t_call0 = time.perf_counter()
                try:
                    raw_reply = harness_obj.ask(prompt_str)
                    cleaned_check = _strip_leading_prose_before_code(
                        _unwrap_xml_tool_call(str(raw_reply or "").strip())
                    )
                    is_incomplete_thought = (
                        not str(raw_reply).startswith(f"[{harness_obj.name} ({harness_obj.class_name})] Processed:")
                        and _is_incomplete_thought_prose(cleaned_check)
                    )
                    if is_incomplete_thought:
                        harness_obj.clearHistory()
                        followup_prompt = (
                            f"{prompt_str}\n\n"
                            f"[Your Reasoning]: {str(raw_reply).strip()}\n\n"
                            "Now output ONLY the single executable 1993 Actor 4.1 expression ending in `!!` "
                            "(e.g. `readFile(Actor[#Host], \"/workspace/...\", 1, 100)!!` or `editFile(...)!!`) "
                            "or `COMPLETE: <final summary>` if the task is already finished. Do NOT output prose:"
                        )
                        raw_reply = harness_obj.ask(followup_prompt)
                finally:
                    if hasattr(harness_obj, "_history") and isinstance(harness_obj._history, (ActorOrderedCollection, list)):
                        harness_obj._history.clear()
                        for h_item in saved_hist:
                            _append_collection(harness_obj._history, h_item)
                if not getattr(self.vm, "_in_shadow_run", False):
                    try:
                        step_num = int(harness_obj._fields.get("stepCount", 1) or 1)
                        turn_id = str(getattr(harness_obj, "_active_turn_id", "") or "live-turn")
                        GLOBAL_TELEMETRY.log_llm_call(
                            turn_id=turn_id,
                            step=step_num,
                            endpoint=str(getattr(harness_obj, "endpoint", "custom_provider")),
                            model=str(getattr(harness_obj, "model", "unknown")),
                            message_count=1,
                            prompt_tokens=self.countTokens(prompt_str),
                            completion_tokens=self.countTokens(str(raw_reply or "")),
                            latency_ms=(time.perf_counter() - t_call0) * 1000.0,
                            raw_reply=str(raw_reply or ""),
                            extracted_action=extract_actor_action(str(raw_reply or "")),
                        )
                    except Exception:
                        pass

            if raw_reply.startswith(f"[{harness_obj.name} ({harness_obj.class_name})] Processed:"):
                goal = str(harness_obj._fields.get("goal", "") or "")
                step_count = int(harness_obj._fields.get("stepCount", 1) or 1)
                scratch = harness_obj._fields.get("scratchpad")
                has_res = False
                if isinstance(scratch, Dictionary):
                    has_res = Symbol("result") in scratch._entries or "result" in scratch._entries
                if step_count == 1 and not has_res:
                    return f"storeScratch(Actor[#Harness], #goalAck, {goal!r})!!"
                return f"COMPLETE: Goal processed ({goal})"
            return str(raw_reply)

        if self.vm.ai_provider is not None:
            return str(self.vm.ai_provider(prompt_str, HARNESS_SYSTEM_PROMPT, {"model": self.vm.ai_model}))
        return "COMPLETE: No active LLM provider"


@actor_bridge(name="VMSandbox")
class VMSandboxBridge:
    """Capability-gated reflective VM controller exposed to Actor code as `Actor[#Sandbox]`."""

    def __init__(
        self,
        vm: ActorVM,
        grammar_graph: Optional[ActorGrammarGraph] = None,
        memory_graph: Optional[ActorMemoryGraph] = None,
    ) -> None:
        self.vm = vm
        self.grammar_graph = grammar_graph
        self.memory_graph = memory_graph
        self.step_callbacks: List[Callable[[Dict[str, Any]], None]] = []
        self._ws_linecount_cache: Dict[str, Tuple[int, int, int]] = {}

    # =========================================================================
    # Tier 0: Read-Only Queries & Speculative Dry-Runs (`@actor_query`)
    # =========================================================================

    @actor_query
    def trimEngramContext(self, engram_ctx: str = "", max_chars: int = 2800) -> str:
        """Trim Step-1 hydrated Neo4j engram/episode context cleanly at line boundaries."""
        return _trim_engram_context(str(engram_ctx or ""), max_chars=int(max_chars or 2800))

    @staticmethod
    def _select_relevant_twins(goal: str, live_twins: set[str]) -> Tuple[List[str], bool]:
        """Return `(relevant_canonical_twins, include_oop_schema)` matched against `goal`."""
        g_low = str(goal or "").lower()
        if not g_low.strip():
            return [], False
        matched: List[str] = []
        for canonical, meta in _TWIN_SCHEMA_REGISTRY.items():
            if canonical not in live_twins:
                continue
            aliases = meta.get("aliases", ())
            explicit_names = (f"#{canonical.lower()}", canonical.lower()) + tuple(
                f"#{a.lower()}" for a in aliases
            ) + tuple(a.lower() for a in aliases)
            if any(
                re.search(rf"(?<![a-z0-9_]){re.escape(tok)}(?![a-z0-9_])", g_low)
                for tok in explicit_names
            ):
                matched.append(canonical)
                continue
            for kw in meta.get("keywords", ()):
                if kw.endswith(".") or "://" in kw or " " in kw:
                    if kw in g_low:
                        matched.append(canonical)
                        break
                elif re.search(rf"\b{re.escape(kw)}", g_low):
                    matched.append(canonical)
                    break
        include_oop = bool(
            re.search(
                r"\b(?:subclass|inherit|oop|graphservice|metricevaluator|compositepipeline|domainentity|engram)\b",
                g_low,
            )
        )
        return matched, include_oop

    @actor_query
    def describeBridge(self, target: Any) -> str:
        """Return full method signatures and docs for any live twin/bridge in `Actor[...]` (by `#Name` or object)."""
        import inspect as _inspect

        actor_dict = self.vm.global_vars.get("Actor", {})
        resolved_key = ""
        obj = None

        if isinstance(target, (Symbol, str)):
            raw_k = target.name if isinstance(target, Symbol) else str(target).strip().lstrip("#")
            resolved_key = raw_k
            if isinstance(actor_dict, dict):
                obj = actor_dict.get(raw_k)
        else:
            obj = target
            if isinstance(actor_dict, dict):
                for k, v in actor_dict.items():
                    if v is target:
                        resolved_key = k.name if isinstance(k, Symbol) else str(k).lstrip("#")
                        break

        # Map alias -> canonical registry key
        canonical = resolved_key
        if canonical not in _TWIN_SCHEMA_REGISTRY:
            for c_name, meta in _TWIN_SCHEMA_REGISTRY.items():
                if resolved_key in meta.get("aliases", ()):
                    canonical = c_name
                    break

        parts: List[str] = []
        reg = _TWIN_SCHEMA_REGISTRY.get(canonical)
        if reg:
            parts.append(f"Quick Reference: {reg['signature']}")

        if obj is None:
            if parts:
                return "\n".join(parts)
            return f"Twin/bridge `Actor[#{resolved_key}]` not found in live pool."

        cls_name = str(getattr(obj, "class_name", getattr(obj, "_class_name", type(obj).__name__)))
        header = f"=== `Actor[#{resolved_key or cls_name}]` ({cls_name}) ==="
        method_lines: List[str] = []

        if hasattr(obj, "_bridge_specs"):
            specs = getattr(obj, "_bridge_specs", {})
            py_target = getattr(obj, "_target", getattr(obj, "target", None))
            for sel in sorted(specs.keys()):
                spec = specs[sel]
                tier_tag = "T0" if getattr(spec, "tier", 0) == 0 else "T2"
                sig_s = "(...)"
                doc_s = ""
                if py_target is not None:
                    py_attr = getattr(spec, "py_attr", "") or sel
                    fn = getattr(py_target, py_attr, None)
                    if callable(fn):
                        try:
                            sig_s = str(_inspect.signature(fn))
                        except Exception:
                            sig_s = "(...)"
                        doc = (_inspect.getdoc(fn) or "").splitlines()
                        doc_s = f" — {doc[0][:100]}" if doc else ""
                method_lines.append(f"  - [{tier_tag}] `{sel}(Actor[#{resolved_key or cls_name}], ...)` {sig_s}{doc_s}")
        else:
            cls_obj = self.vm.hierarchy.get(cls_name)
            seen_m: set[str] = set()
            all_methods: Dict[str, Any] = {}
            if cls_obj is not None:
                all_methods.update(getattr(cls_obj, "_class_methods", {}))
                all_methods.update(getattr(cls_obj, "_methods", {}))
            if hasattr(obj, "_methods"):
                all_methods.update(getattr(obj, "_methods", {}))
            for sel in sorted(all_methods.keys()):
                if sel.startswith("_") or sel in seen_m:
                    continue
                seen_m.add(sel)
                m_obj = all_methods[sel]
                params = getattr(m_obj, "params", None)
                if isinstance(params, (list, tuple)):
                    p_str = ", ".join(str(p) for p in params)
                    method_lines.append(f"  - `{sel}({p_str})`")
                else:
                    method_lines.append(f"  - `{sel}(...)`")

        out = [header]
        out.extend(parts)
        if method_lines:
            out.append("Live Methods:")
            out.extend(method_lines[:45])
        return "\n".join(out)

    @actor_query
    def describe(self, target: Any = None) -> str:
        """Inspect any live twin/bridge in `Actor[...]` (e.g. `describe(Actor[#Sandbox], #Jetson)!!` or `describe(Actor[#Jetson])!!`)."""
        if target is None:
            return self.describeBridge("Sandbox")
        return self.describeBridge(target)

    @actor_query
    def poolSummary(self, goal: str = "") -> str:
        """Return a goal-aware summary of live objects, relevant twin schemas, and a compact catalog of other live twins."""
        actor_dict = self.vm.global_vars.get("Actor", {})
        active_goal = str(goal or "").strip()
        if not active_goal and isinstance(actor_dict, dict):
            h_obj = actor_dict.get("Harness")
            if h_obj is not None and hasattr(h_obj, "_fields"):
                active_goal = str(h_obj._fields.get("goal", "") or "").strip()

        builtin_classes = set(PROTECTED_SYSTEM_CLASSES) | {
            "Agent",
            "AgentHarness",
            "Float",
            "Int",
            "KeyedCollection",
            "String",
            "ThermoProTwin",
            "ThermometerUI",
        }
        builtin_singletons = {
            "Sandbox",
            "Grammar",
            "Memory",
            "LLM",
            "VM",
            "Host",
            "Bench",
            "Hue",
            "Pantry",
            "System",
            "Valkyrie",
            "Harness",
            "Bilby",
            "PDF",
            "Net",
            "Web",
            "ProductLearner",
            "Protocols",
            "NetTopo",
            "Network",
            "Jetson",
            "Proxy",
            "Telegram",
            "Greenbone",
            "GVM",
            "ReverseEngineer",
            "REA",
            "Threads",
            "Thermometer",
            "ThermoUI",
            "Solver",
            "Analogy",
            "Planner",
            "Consolidator",
            "Coder",
            "Ops",
        }
        alias_to_canonical: Dict[str, str] = {}
        for c_name, meta in _TWIN_SCHEMA_REGISTRY.items():
            for al in meta.get("aliases", ()):
                alias_to_canonical[al] = c_name

        objs: List[str] = []
        live_twins: set[str] = set()
        classes: List[str] = []
        if isinstance(actor_dict, dict):
            seen_keys = set()
            for k, v in actor_dict.items():
                norm_k = k.name if isinstance(k, Symbol) else str(k).lstrip("#")
                if norm_k in seen_keys:
                    continue
                seen_keys.add(norm_k)
                if isinstance(v, ActorClass):
                    if norm_k not in builtin_classes and not getattr(v, "is_bridge_class", False):
                        methods = sorted(v._methods.keys())
                        ivars = getattr(v, "ivars", [])
                        classes.append(f"{norm_k}(ivars={ivars}, methods={methods})")
                elif not isinstance(v, type):
                    cls_name = str(getattr(v, "class_name", type(v).__name__))
                    if norm_k in builtin_singletons:
                        live_twins.add(norm_k)
                    else:
                        passive_fn = getattr(v, "_passive_summary", None)
                        val_str = passive_fn() if callable(passive_fn) else repr(v)
                        objs.append(f"Actor[#{norm_k}]: {cls_name} = {val_str[:96]}")

        relevant_twins, include_oop = self._select_relevant_twins(active_goal, live_twins)
        relevant_set = set(relevant_twins)
        other_twins = sorted(
            f"#{t}"
            for t in live_twins
            if t not in _CORE_ESSENTIAL_TWINS
            and t not in relevant_set
            and t not in alias_to_canonical
        )

        summary_parts: List[str] = []
        if relevant_twins:
            rel_sigs = [
                _TWIN_SCHEMA_REGISTRY[t]["signature"]
                for t in relevant_twins
                if t in _TWIN_SCHEMA_REGISTRY
            ]
            summary_parts.append("Relevant twin methods: " + " ; ".join(rel_sigs))
        if include_oop:
            summary_parts.append(_OOP_BASE_CLASSES_SCHEMA)
        if other_twins:
            summary_parts.append(
                "Other live twins (call describe(Actor[#Name]) for methods): " + ", ".join(other_twins)
            )
        if objs:
            summary_parts.append("Objects: " + "; ".join(sorted(objs)))
        if classes:
            summary_parts.append("Classes: " + "; ".join(sorted(classes)))
        ws_dir = Path("/workspace")
        if ws_dir.is_dir():
            try:
                entries = sorted(p for p in ws_dir.iterdir() if not p.name.startswith("."))
                if 0 < len(entries) <= 10:
                    ws_items: List[str] = []
                    for p in entries:
                        if p.is_dir():
                            ws_items.append(f"{p.name}/")
                        elif p.is_file():
                            try:
                                st = p.stat()
                                if st.st_size <= 250_000:
                                    p_key = str(p)
                                    cached_lc = self._ws_linecount_cache.get(p_key)
                                    if cached_lc is not None and cached_lc[0] == st.st_mtime_ns and cached_lc[1] == st.st_size:
                                        lc = cached_lc[2]
                                    else:
                                        lc = len(p.read_text(encoding="utf-8", errors="ignore").splitlines())
                                        if len(self._ws_linecount_cache) >= 64:
                                            self._ws_linecount_cache.clear()
                                        self._ws_linecount_cache[p_key] = (st.st_mtime_ns, st.st_size, lc)
                                    ws_items.append(f"{p.name} ({lc}L)")
                                else:
                                    ws_items.append(p.name)
                            except Exception:
                                ws_items.append(p.name)
                        else:
                            ws_items.append(p.name)
                    summary_parts.append("Workspace(/workspace): " + ", ".join(ws_items))
            except Exception:
                pass
        return " | ".join(summary_parts) if summary_parts else "Pool: empty"

    @actor_query
    def capabilities(self) -> str:
        """Return a structured 4-Tier Capability vs. Containment Matrix and live configuration status."""
        import os as _os
        import shutil as _shutil

        actor_dict = self.vm.global_vars.get("Actor", {})
        harness_obj = actor_dict.get("Harness")
        model = getattr(harness_obj, "model", "qwen3.8:latest")
        endpoint = getattr(harness_obj, "endpoint", "http://127.0.0.1:8080/v1/chat/completions")
        provider = _os.environ.get("ACTORII_LLM_PROVIDER", "").strip() or (
            "ollama" if ":11434" in str(endpoint) else ("llamacpp" if ":8080" in str(endpoint) else "openai-compatible")
        )
        has_api_key = bool(
            _os.environ.get("ACTORII_LLM_API_KEY")
            or _os.environ.get("OPENAI_API_KEY")
            or _os.environ.get("OPENROUTER_API_KEY")
            or _os.environ.get("GEMINI_API_KEY")
        )
        in_docker = _os.environ.get("ACTORII_IN_DOCKER") == "1" or Path("/.dockerenv").exists()
        lockdown = _os.environ.get("ACTORII_HOST_LOCKDOWN") == "1"
        no_evolve = _os.environ.get("ACTORII_DISABLE_SELF_EVOLVE") == "1"
        ns = self.memory_graph.namespace if self.memory_graph is not None else "disabled"
        neo_url = self.memory_graph.tx_url if self.memory_graph is not None else _os.environ.get("ACTORII_NEO4J_HTTP_URL", "offline")

        pdf_obj = actor_dict.get("PDF")
        pdf_target = getattr(pdf_obj, "_target", pdf_obj)
        pdf_stat = pdf_target.summary() if pdf_target and hasattr(pdf_target, "summary") else "unknown"
        net_obj = actor_dict.get("Net")
        net_target = getattr(net_obj, "_target", net_obj)
        net_stat = net_target.summary() if net_target and hasattr(net_target, "summary") else "unknown"
        has_nvidia = bool(_shutil.which("nvidia-smi"))
        ws_exists = Path("/workspace").is_dir()

        lines = [
            "=== Bilby (ActorII v4.1) Capability vs. Containment Matrix ===",
            f"[Runtime Mode]: {'Docker Container' if in_docker else 'Host Native'} | ACTORII_HOST_LOCKDOWN={'1 (LOCKED — Default Defense-Up)' if lockdown else '0 (UNLOCKED)'}",
            "",
            "Tier 0 — Pure In-VM & Memory Graph (Safe in Lockdown, 0 Host Access):",
            f"  • LLM Provider (`Actor[#Harness]`) : READY (provider={provider}, model={model}, endpoint={endpoint}, api_key={'SET' if has_api_key else 'none'})",
            "    ↳ Configure: `ACTORII_LLM_PROVIDER`, `ACTORII_LLM_ENDPOINT`, `ACTORII_LLM_MODEL`, `ACTORII_LLM_API_KEY` or `/model <name> <url>`",
            f"  • Neo4j Memory (`Actor[#Memory]`)  : {'ENABLED' if self.memory_graph else 'DISABLED'} (namespace={ns}, url={neo_url})",
            "    ↳ Configure: `ACTORII_NEO4J_HTTP_URL`, `ACTORII_NEO4J_USER`, `ACTORII_NEO4J_PASSWORD`, `ACTORII_MEMORY_NAMESPACE`",
            f"  • Vector Recall (`:8084`/Ollama)   : model={_os.environ.get('ACTORII_EMBED_MODEL', 'bge-small-en-v1.5')} @ {_os.environ.get('ACTORII_EMBED_ENDPOINT', 'http://127.0.0.1:8084/v1/embeddings')}",
            "    ↳ Configure: `ACTORII_EMBED_ENDPOINT`, `ACTORII_EMBED_MODEL`, `ACTORII_EMBED_API_KEY`",
            "",
            "Tier 1 — Read-Only Document & Web Research (Safe in Lockdown, Container-Baked):",
            f"  • PDF Reader (`Actor[#PDF]`)       : {pdf_stat}",
            "    ↳ Host/Container Req: `pypdf` (pre-installed in container) + outbound HTTPS or local `/workspace`/`/tmp` PDF file",
            f"  • Web & Search (`Actor[#Web]`)     : {net_stat}",
            "    ↳ Host/Container Req: Outbound HTTPS (Keenable/Exa/DDGS + `trafilatura` work keyless; set `FIRECRAWL_API_KEY` for Firecrawl API)",
            "",
            "Tier 2 — Scoped Workspace File I/O & Ring-1 Evolution:",
            f"  • Workspace I/O (`Actor[#Host]`)   : {'SCOPED (/tmp & /workspace only)' if lockdown else 'UNLOCKED (project & workspace roots)'} (/workspace mounted={ws_exists})",
            "    ↳ To enable host folder access: mount `-v ./workspace:/workspace` in Docker; `src/actorii` & `~/.ssh` remain hard-blocked",
            f"  • Ring-1 Self-Evolve (`evolve`)    : {'LOCKED (ACTORII_DISABLE_SELF_EVOLVE=1)' if no_evolve else 'ENABLED (Cognitive hooks only; Kernel & Tier-2 calls blocked)'}",
            "    ↳ Configure: `ACTORII_DISABLE_SELF_EVOLVE=1` to freeze cognitive hook evolution",
            "",
            "Tier 3 — Privileged Execution & Hardware Telemetry (Blocked on Host in Lockdown):",
            f"  • Shell Exec (`execShell`)         : {'CONTAINER-SANDBOXED (Allowed inside isolated Docker)' if in_docker else ('BLOCKED (ACTORII_HOST_LOCKDOWN=1)' if lockdown else 'ENABLED ON HOST (48 destructive patterns blocked)')}",
            "    ↳ To enable safely: run inside Docker (`ACTORII_IN_DOCKER=1`) OR set `ACTORII_HOST_LOCKDOWN=0` on a dedicated sandbox host",
            f"  • GPU Telemetry (`Actor[#Valkyrie]`): {'READY (nvidia-smi detected)' if has_nvidia else 'OFFLINE (No GPU passthrough)'}",
            "    ↳ To enable in Docker: pass `--gpus all` or `deploy.resources.reservations.devices` in `docker-compose.yml`",
        ]
        return "\n".join(lines)

    @actor_query
    def lintChunk(self, source: str) -> str:
        """Statistically analyze an Actor code chunk and return its RiskTier or lint errors."""
        chunk_src = str(source or "").strip()
        if not chunk_src:
            return "ERROR:Empty source chunk"
        if "__HALLUCINATED_XML_TOOL_CALL__" in chunk_src:
            return (
                "ERROR:[XML_TOOL_FORBIDDEN] External XML tool calls are forbidden in ActorII! "
                "Output raw 1993 Actor 4.1 code ending in `!!`, e.g. "
                "`searchFile(Actor[#Host], \"/workspace\", \"pattern\", 15)!!`, "
                "`readFile(Actor[#Host], \"/workspace/file.py\", 1, 100)!!`, or "
                "`editFile(Actor[#Host], \"/workspace/file.py\", \"old\", \"new\")!!`."
            )
        if "__INCOMPLETE_REASONING_STEP__" in chunk_src:
            return (
                "ERROR:[REASONING_ONLY] You output reasoning prose ('Let me check...') without an executable "
                "1993 Actor 4.1 expression ending in `!!`. Output ONLY the Actor 4.1 code call ending in `!!`."
            )
        if "__PREMATURE_COMPLETE_ON_FAIL__" in chunk_src:
            return (
                "ERROR:[TESTS_STILL_FAILING] Cannot mark task COMPLETE while unit tests or syntax checks are failing! "
                "Read `/workspace/INSTRUCTIONS.md` or the failing test with `readFile(Actor[#Host], \"/workspace/...\", 1, 100)!!` "
                "and fix the code with `writeFile` or `editFile` until `[AUTO-TEST PASS]`."
            )
        if not chunk_src.endswith("!!"):
            chunk_src = chunk_src.rstrip("!") + "!!"

        linter = ActorLinter(
            self.vm,
            strict_ivars=self.vm.strict_ivars,
            protect_system_classes=self.vm.protect_system_classes,
        )
        max_tier = RiskTier.TIER_0_READ_ONLY
        errors: List[str] = []
        active_cls = self.vm._current_compilation_class or "Object"
        pending_ivars: Dict[str, List[str]] = {}

        try:
            for raw_piece in self.vm._split_chunks_safely(chunk_src):
                nodes = parse_actor(raw_piece)
                stmt_nodes = []
                for node in nodes:
                    if isinstance(node, ClassDefNode):
                        active_cls = node.name
                        pending_ivars[node.name] = [
                            str(iv).lstrip("#") for iv in getattr(node, "ivars", [])
                        ]
                        stub = ActorObject()
                        stub._fields = {iv: None for iv in pending_ivars[node.name]}
                        for m in getattr(node, "methods", []):
                            cm = self.vm.compile_method_node(m, class_name=node.name)
                            rep = linter.lint_method(cm, class_name=node.name, receiver=stub)
                            if rep.risk_tier > max_tier:
                                max_tier = rep.risk_tier
                            errors.extend(f"[{e.code}] {e.message}" for e in rep.errors)
                    elif hasattr(node, "target_class"):
                        active_cls = node.target_class
                    elif isinstance(node, MethodDefNode):
                        t_cls = getattr(node, "class_name", "")
                        if (not t_cls or t_cls == "Object") and active_cls:
                            t_cls = active_cls
                        if not t_cls:
                            t_cls = "Object"
                        stub = None
                        if t_cls in pending_ivars:
                            stub = ActorObject()
                            stub._fields = {iv: None for iv in pending_ivars[t_cls]}
                        cm = self.vm.compile_method_node(node, class_name=t_cls, raw_chunk=raw_piece)
                        rep = linter.lint_method(cm, class_name=t_cls, receiver=stub)
                        if rep.risk_tier > max_tier:
                            max_tier = rep.risk_tier
                        errors.extend(f"[{e.code}] {e.message}" for e in rep.errors)
                    else:
                        stmt_nodes.append(node)

                if stmt_nodes:
                    insts, consts, strings = compile_to_bytecode(stmt_nodes)
                    temp_cm = CompiledMethod(
                        name="<chunk>",
                        class_name="<Chunk>",
                        params=[],
                        locals=[],
                        instructions=list(insts),
                        constants=list(consts),
                        string_table=list(strings),
                    )
                    rep = linter.lint_method(temp_cm, class_name="<Chunk>", is_overwrite_check=False)
                    if rep.risk_tier > max_tier:
                        max_tier = rep.risk_tier
                    errors.extend(f"[{e.code}] {e.message}" for e in rep.errors)
        except Exception as exc:
            return f"ERROR:ParseError: {exc}"

        if errors:
            return f"ERROR:{'; '.join(errors)}"
        return f"OK:{max_tier.name}"

    @actor_query
    def evalShadow(self, source: str, max_opcodes: int = 25000) -> str:
        """Execute `source` in copy-on-write speculative shadow mode (`shadow_only=True`)."""
        chunk_src = str(source or "").strip()
        if not chunk_src.endswith("!!"):
            chunk_src = chunk_src.rstrip("!") + "!!"
        try:
            res = self.vm.eval_transactional(
                chunk_src,
                max_opcodes=int(max_opcodes or 25000),
                shadow_only=True,
            )
            gas = getattr(self.vm, "last_eval_opcodes", 0)
            return f"SHADOW_OK(gas={gas}): {res}"
        except Exception as exc:
            gas = getattr(self.vm, "last_eval_opcodes", 0)
            return f"SHADOW_ERR(gas={gas}): {type(exc).__name__}: {exc}"

    @actor_query
    def getChatHistory(self, harness_obj: Any = None) -> List[Dict[str, Any]]:
        """Return the multi-turn episodic conversation log for `Actor[#Harness]`."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        if target is None or not hasattr(target, "_fields"):
            return []
        chat_log = target._fields.get("chatLog")
        if isinstance(chat_log, ActorOrderedCollection):
            return list(chat_log)
        if isinstance(chat_log, list):
            return list(chat_log)
        return []

    @actor_command
    def clearChatHistory(self, harness_obj: Any = None) -> str:
        """Clear multi-turn conversation history on `Actor[#Harness]` while preserving VM pool state."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        if target is not None and hasattr(target, "_fields"):
            target._fields["chatLog"] = ActorOrderedCollection()
            setattr(target, "_kv_turn_cache", None)
            setattr(target, "_kv_history_anchor", None)
            if hasattr(target, "clearHistory"):
                target.clearHistory()
        return "CLEARED"

    @actor_command
    def compactChatHistory(self, harness_obj: Any = None, keep_turns: int = 3) -> int:
        """Compact older conversation turns in `chatLog` into a single summary turn, retaining `keep_turns` verbatim."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        if target is None or not hasattr(target, "_fields"):
            return 0
        chat_log = target._fields.get("chatLog")
        if not isinstance(chat_log, (ActorOrderedCollection, list)):
            return 0
        keep_n = max(1, int(keep_turns or 3))
        if len(chat_log) <= keep_n:
            return len(chat_log)

        all_items = list(chat_log)
        older = all_items[:-keep_n]
        recent = all_items[-keep_n:]

        user_ledger_lines: List[str] = []
        episode_records: List[Tuple[str, str, str, str, str]] = []
        for idx_o, t in enumerate(older):
            if isinstance(t, dict):
                u_full = str(t.get("user", "")).strip()
                r_full = str(t.get("reply", "")).strip()
                if u_full == "[COMPACTED PRIOR TURNS]":
                    if r_full:
                        stripped_prev = (
                            r_full[len(_COMPACTED_LEDGER_BANNER):].strip()
                            if r_full.startswith(_COMPACTED_LEDGER_BANNER)
                            else r_full
                        )
                        if stripped_prev:
                            user_ledger_lines.append(stripped_prev)
                    continue
                t_num = t.get("turn", idx_o + 1)
                t_date = str(t.get("session_date") or t.get("date") or "").strip()
                t_sid = str(t.get("session_id") or f"turn_{t_num}").strip()
                date_tag = f"[{t_date}] " if t_date else ""
                u_clean = " ".join(u_full.split())
                r_clean = " ".join(r_full.split())
                if len(u_clean) > 220:
                    u_preview = f"{u_clean[:220]}... [+{len(u_clean) - 220} chars in Neo4j]"
                else:
                    u_preview = u_clean
                user_ledger_lines.append(f"{date_tag}T{t_num} ({t_sid}): {u_preview}")
                ep_content = f"{date_tag}Turn {t_num} — User: {u_full[:1100]} | Assistant: {r_full[:550]}"
                ep_embed_text = f"User: {u_full[:750]} | Assistant: {r_full[:200]}"
                episode_records.append((t_sid, t_date, ep_content, f"T{t_num}", ep_embed_text))

        mem_obj = self.memory_graph
        if mem_obj is not None and getattr(mem_obj, "enable_engrams", False) and hasattr(mem_obj, "recordEpisode"):
            for ep_sid, ep_date, ep_body, ep_trng, ep_emb in episode_records:
                try:
                    mem_obj.recordEpisode(ep_sid, ep_date, ep_body, ep_trng, ep_emb)
                except Exception:
                    pass

        ledger_body = " | ".join(user_ledger_lines)
        if len(ledger_body) > 3400:
            ledger_body = "... " + ledger_body[-3400:]
        ledger_text = _COMPACTED_LEDGER_BANNER + ledger_body
        summary_entry = {
            "turn": 1,
            "user": "[COMPACTED PRIOR TURNS]",
            "reply": ledger_text,
            "actions": [],
            "steps": len(older),
            "gas_used": 0,
            "last_result": "",
            "timestamp": time.time(),
        }
        new_log = ActorOrderedCollection([summary_entry] + recent)
        target._fields["chatLog"] = new_log
        return len(new_log)

    def _build_error_context_dict(
        self,
        error_kind: str,
        message: str,
        frame_info: Optional[Dict[str, Any]] = None,
    ) -> Dictionary:
        """Construct a structured Actor `Dictionary` for `harness_obj.lastErrorContext`."""
        info = frame_info or {}
        d = Dictionary(16)
        d.atPut(Symbol("errorKind"), Symbol(error_kind))
        d.atPut("errorKind", Symbol(error_kind))
        d.atPut(Symbol("message"), str(message))
        d.atPut("message", str(message))
        f_cls = str(info.get("failedClass") or "<Chunk>")
        f_sel = str(info.get("failedSelector") or "<chunk>")
        f_off = int(info.get("bytecodeOffset") or 0)
        d.atPut(Symbol("failedClass"), Symbol(f_cls.lstrip("#")))
        d.atPut("failedClass", Symbol(f_cls.lstrip("#")))
        d.atPut(Symbol("failedSelector"), Symbol(f_sel.lstrip("#")))
        d.atPut("failedSelector", Symbol(f_sel.lstrip("#")))
        d.atPut(Symbol("bytecodeOffset"), f_off)
        d.atPut("bytecodeOffset", f_off)

        locals_dict = Dictionary(16)
        for lk, lv in (info.get("localBindings") or {}).items():
            locals_dict.atPut(Symbol(str(lk)), str(lv))
            locals_dict.atPut(str(lk), str(lv))
        d.atPut(Symbol("localBindings"), locals_dict)
        d.atPut("localBindings", locals_dict)
        return d

    @staticmethod
    def _extract_turn_failures_and_tail(steps_list: List[Any]) -> Tuple[List[str], List[str]]:
        """Extract compact failed-step / non-zero-exit diagnostics and tail actions from a turn's `stepLog`."""
        failures_seen: List[str] = []
        for e in steps_list:
            if not isinstance(e, dict):
                continue
            st = e.get("status", "ok")
            act = " ".join(str(e.get("action", "")).splitlines()).strip()
            if act.upper().startswith("COMPLETE:"):
                continue
            short_act = (act[:95] + "...") if len(act) > 98 else act
            if st == "error":
                err_txt = " ".join(str(e.get("error", "")).splitlines()).strip()
                if not err_txt.startswith(("DuplicateStepWarning:", "DuplicateReplyError:")):
                    failures_seen.append(f"Step {e.get('step')} ERR `{short_act}` -> {err_txt[:150]}")
            else:
                res_obj = e.get("result")
                if isinstance(res_obj, Dictionary) and res_obj.at("ok") is False:
                    ec = res_obj.at("exitCode")
                    out_s = " ".join(str(res_obj.at("stderr") or res_obj.at("stdout") or "").splitlines()).strip()
                    failures_seen.append(f"Step {e.get('step')} rc={ec} `{short_act}` -> {out_s[:150]}")
        # Deduplicate while preserving order, keeping the last 4 failure signals
        dedup_fails: List[str] = []
        for f_item in failures_seen:
            if f_item not in dedup_fails:
                dedup_fails.append(f_item)
        return dedup_fails[-4:], []

    def _record_completed_turn(
        self,
        harness_obj: Any,
        summary: str,
        last_exec_result: Any = None,
        *,
        halted_incomplete: bool = False,
    ) -> Dict[str, Any]:
        """Record a completed (or halted/paused) multi-turn exchange into `chatLog` and `Agent._history`."""
        chat_log = harness_obj._fields.get("chatLog")
        if not isinstance(chat_log, ActorOrderedCollection):
            chat_log = ActorOrderedCollection()
            harness_obj._fields["chatLog"] = chat_log

        goal = str(harness_obj._fields.get("goal", "") or "")
        step_log = harness_obj._fields.get("stepLog")
        steps_list = list(step_log) if isinstance(step_log, ActorOrderedCollection) else []
        executed_actions = [
            str(e.get("action", "")).strip()
            for e in steps_list
            if isinstance(e, dict)
            and e.get("status") == "ok"
            and not str(e.get("action", "")).upper().startswith("COMPLETE:")
        ]
        failed_signals, _ = self._extract_turn_failures_and_tail(steps_list)
        turn_gas = sum(
            int(e.get("gas_used", 0) or 0)
            for e in steps_list
            if isinstance(e, dict)
        )
        turn_entry = {
            "turn": len(chat_log) + 1,
            "user": goal,
            "reply": str(summary),
            "actions": executed_actions,
            "failed_signals": failed_signals,
            "halted_incomplete": bool(halted_incomplete),
            "steps": int(harness_obj._fields.get("stepCount", 1) or 1),
            "gas_used": turn_gas,
            "last_result": repr(last_exec_result) if last_exec_result is not None else "",
            "timestamp": time.time(),
        }
        chat_log.add(turn_entry)

        # Persist completed turn to Neo4j `:ActorEpisode` so multi-session recall & audit stay current
        import os as _os

        is_live_session = (
            _os.environ.get("ACTORII_BENCH_STRICT") != "1"
            and "PYTEST_CURRENT_TEST" not in _os.environ
        )
        if (
            is_live_session
            and self.memory_graph is not None
            and self.memory_graph.enable_engrams
            and getattr(self.memory_graph, "namespace", "default") == "default"
        ):
            try:
                import datetime as _dt

                s_date = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
                t_num = turn_entry["turn"]
                acts_str = f" [Actions: {'; '.join(executed_actions)}]" if executed_actions else ""
                ep_content = f"User: {goal}\nBilby{acts_str}: {summary}"
                self.memory_graph.recordEpisode(
                    session_id=f"live_{getattr(harness_obj, 'name', 'Bilby').lower()}",
                    session_date=s_date,
                    content=ep_content[:2000],
                    turn_range=f"Turn {t_num}",
                )
            except Exception:
                pass

        # Sync clean compact turn pairs into `Agent._history` so `historyCount(Actor[#Harness])` stays accurate
        if hasattr(harness_obj, "_history") and isinstance(harness_obj._history, (ActorOrderedCollection, list)):
            harness_obj._history.clear()
            for t in list(chat_log)[-10:]:
                if isinstance(t, dict):
                    u_txt = str(t.get("user", ""))
                    a_txt = str(t.get("reply", ""))
                    acts = t.get("actions") or []
                    if acts:
                        a_txt = f"[Executed: {'; '.join(acts)}] {a_txt}"
                    _append_collection(harness_obj._history, {"role": "user", "content": u_txt})
                    _append_collection(harness_obj._history, {"role": "assistant", "content": a_txt})
        return turn_entry

    @actor_query
    def formatScratchpad(self, harness_obj: Any = None, max_val_chars: int = 360, max_total_chars: int = 2400) -> str:
        """Format `harness_obj.scratchpad` as a bounded compact string for `AgentHarness>>buildStepPrompt`.

        Full unclipped values remain intact inside `Actor[#Harness].scratchpad` for `readScratch(...)`,
        while prompt serialization stays strictly bounded so multi-step turns never explode context.
        """
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        scratch = getattr(target, "_fields", {}).get("scratchpad") if target is not None else None
        if not isinstance(scratch, Dictionary) or not scratch._entries:
            return "{}"

        # Deduplicate Symbol vs str keys while preserving insertion order (latest keys last)
        ordered_items: List[Tuple[str, Any]] = []
        seen_idx: Dict[str, int] = {}
        for k, v in scratch._entries.items():
            norm_k = k.name if isinstance(k, Symbol) else str(k).lstrip("#")
            if norm_k in seen_idx:
                ordered_items[seen_idx[norm_k]] = (norm_k, v)
            else:
                seen_idx[norm_k] = len(ordered_items)
                ordered_items.append((norm_k, v))

        rendered_pairs: List[str] = []
        total_len = 2  # "{}"
        omitted = 0
        # Keep newest entries preferentially when total scratchpad is large
        selected_rev: List[str] = []
        for norm_k, v in reversed(ordered_items):
            v_repr = repr(v)
            if len(v_repr) > max_val_chars:
                extra = len(v_repr) - max_val_chars
                v_repr = f"{v_repr[:max_val_chars]}... [+{extra} chars; use readScratch(Actor[#Harness], #{norm_k})]'"
            entry_txt = f"{norm_k!r}: {v_repr}"
            if selected_rev and total_len + len(entry_txt) + 2 > max_total_chars:
                omitted += 1
                continue
            selected_rev.append(entry_txt)
            total_len += len(entry_txt) + 2
        rendered_pairs = list(reversed(selected_rev))
        if omitted:
            rendered_pairs.insert(0, f"'_omitted_older_keys': {omitted}")
        return "{" + ", ".join(rendered_pairs) + "}"

    @actor_query
    def formatLastResult(self, harness_obj: Any = None) -> str:
        """Format `harness_obj.lastResult` as a Python repr string for `AgentHarness>>buildStepPrompt`."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        last_result = getattr(target, "_fields", {}).get("lastResult") if target is not None else None
        s = repr(last_result)
        return (s[:3500] + "...'") if len(s) > 3500 else s

    @actor_command
    def tryReflexShortcut(self, harness_obj: Any, goal_text: str) -> bool:
        """Attempt a <1 ms, 0-token Reflex Engram shortcut before invoking the LLM.

        Fires ONLY when `Actor[#Consolidator]` has a high-confidence promoted Reflex
        (`score >= 0.90`) whose `actorSource` succeeds cleanly inside a `shadow_only=True`
        transaction. Otherwise returns `False` so `runGoal` proceeds normally.
        """
        if not isinstance(harness_obj, Agent):
            return False
        goal = str(goal_text or "").strip()
        if not goal:
            return False
        cons_ref = self.vm.global_vars.get("Actor", {}).get("Consolidator")
        cons_py = getattr(cons_ref, "_target", getattr(cons_ref, "target", cons_ref))
        if cons_py is None or not hasattr(cons_py, "matchReflex"):
            return False
        try:
            match = cons_py.matchReflex(goal)
            if not isinstance(match, Dictionary):
                return False
            if not bool(match.at(Symbol("matched"))):
                return False
            score = float(match.at(Symbol("score")) or 0.0)
            actor_src = str(match.at(Symbol("actorSource")) or "").strip()
            reflex_name = str(match.at(Symbol("name")) or "reflex")
            if score < 0.90 or not actor_src:
                return False
            gas_limit = int(harness_obj._fields.get("gasLimit") or 100000)
            # Security invariant: Execute 0-token Reflex shortcuts strictly inside a fresh
            # zero-bridge, pure-compute ActorVM (never against the live bridged VM).
            from actorii.vm import ActorVM as _IsoReflexVM

            iso_vm = _IsoReflexVM()
            iso_vm.protect_system_classes = True
            iso_vm.lock_system_singletons = True
            iso_vm.allow_bridge_commands = False
            iso_vm.max_allowed_tier = 0
            result = iso_vm.eval_transactional(actor_src, max_opcodes=gas_limit, shadow_only=True)
            gas_used = int(getattr(iso_vm, "last_opcodes_used", 0) or 0)
            harness_obj._fields["stepCount"] = 1
            harness_obj._fields["lastAction"] = actor_src
            harness_obj._fields["lastResult"] = result
            harness_obj._fields["lastError"] = ""
            harness_obj._fields["totalGasUsed"] = int(harness_obj._fields.get("totalGasUsed") or 0) + gas_used
            harness_obj._fields["status"] = Symbol("completed")
            entry = {
                "step": 1,
                "action": actor_src,
                "status": "ok",
                "tier": "REFLEX_0TOK",
                "reflex": reflex_name,
                "gas_used": gas_used,
                "result": result,
                "timestamp": time.time(),
            }
            step_log = harness_obj._fields.get("stepLog")
            if isinstance(step_log, ActorOrderedCollection):
                step_log.add(entry)
            chat_log = harness_obj._fields.get("chatLog")
            if isinstance(chat_log, ActorOrderedCollection):
                chat_log.add({
                    "user": goal,
                    "reply": str(result),
                    "actions": [actor_src],
                    "reflex": reflex_name,
                    "timestamp": time.time(),
                })
            self._notify_step(entry)
            return True
        except Exception:
            return False

    @actor_command
    def recordHaltedTurn(self, harness_obj: Any = None, reason: str = "") -> str:
        """Persist a halted/blocked turn's actions and failure signals into `chatLog` so follow-up turns retain full context."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        if target is None or not hasattr(target, "_fields"):
            return ""
        step_log = target._fields.get("stepLog")
        if not isinstance(step_log, (ActorOrderedCollection, list)) or len(step_log) == 0:
            return ""
        # Avoid double-recording if `COMPLETE:` already recorded this turn
        for e in reversed(list(step_log)):
            if isinstance(e, dict) and e.get("status") == "complete":
                return ""
        steps_used = int(target._fields.get("stepCount", len(step_log)) or len(step_log))
        last_err = str(reason or target._fields.get("lastError") or "").strip()
        halt_summary = (
            f"[TURN HALTED INCOMPLETE after {steps_used} steps"
            + (f" — {last_err[:180]}]" if last_err else " — step budget reached; continue from last state without repeating prior probes]")
        )
        self._record_completed_turn(
            target,
            halt_summary,
            last_exec_result=target._fields.get("lastResult"),
            halted_incomplete=True,
        )
        return halt_summary

    @actor_query
    def formatRecentTurns(self, harness_obj: Any = None) -> str:
        """Format recent multi-turn conversation history with both head+tail actions and failure signals so continuation turns never suffer amnesia."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        recent_turns = self.getChatHistory(target)[-6:]
        if not recent_turns:
            return ""
        turn_lines = ["CONVERSATION HISTORY (RECENT TURNS):"]
        for t in recent_turns:
            if isinstance(t, dict):
                acts = t.get("actions") or []
                compact_acts: List[str] = []

                def _fmt_act(raw_a: Any, is_latest: bool = False) -> str:
                    a_s = " ".join(str(raw_a).splitlines()).strip()
                    limit = 420 if (is_latest or "askSkippy(" in a_s) else 200
                    return (a_s[: limit - 25] + "... !!") if len(a_s) > limit else a_s

                is_latest_turn = t is recent_turns[-1]
                if len(acts) <= 6:
                    compact_acts = [_fmt_act(a, is_latest=is_latest_turn) for a in acts]
                else:
                    head_acts = [_fmt_act(a, is_latest=is_latest_turn) for a in acts[:2]]
                    tail_acts = [_fmt_act(a, is_latest=is_latest_turn) for a in acts[-4:]]
                    compact_acts = head_acts + [f"... (+{len(acts) - 6} middle steps) ..."] + tail_acts
                act_str = f" | Executed: `{' ; '.join(compact_acts)}`" if compact_acts else ""
                fails = t.get("failed_signals") or []
                fail_str = f" | Unresolved/Failed in Turn: `{' || '.join(str(f) for f in fails[-3:])}`" if fails else ""
                last_r = str(t.get("last_result") or "").strip()
                last_r_str = f" | FinalStepResult: {last_r[:220]}" if (last_r and last_r not in ("None", "''", '""') and len(acts) > 4) else ""
                rep = str(t.get("reply") or "")
                if len(rep) > 650:
                    rep = rep[:647] + "..."
                turn_lines.append(
                    f"- Turn {t.get('turn')}: User={t.get('user')!r}{act_str}{fail_str}{last_r_str} -> Reply={rep!r}"
                )
        return "\n".join(turn_lines)

    @staticmethod
    def _compact_step_action_for_history(act: str) -> str:
        """Compact multi-KB `writeFile` / `editFile` string literals in step history so old steps don't bloat prompts."""
        if "__HALLUCINATED_XML_TOOL_CALL__" in act:
            return "<invalid XML tool call>"
        if len(act) > 260 and ("writeFile" in act or "editFile" in act or "writeAndRun" in act):
            return f"{act[:140]} ... <{len(act)} chars total> ... {act[-35:]}"
        if len(act) > 600:
            return f"{act[:300]} ... <{len(act)} chars total> ... {act[-60:]}"
        return act

    @staticmethod
    def _step_loop_nudge(recent_steps: List[Any]) -> str:
        """Return targeted anti-thrashing guidance if recent steps are stuck in read-only or edge SSH loops."""
        in_docker = os.environ.get("ACTORII_IN_DOCKER") == "1" or Path("/.dockerenv").exists()
        is_lockdown = is_host_lockdown() and not in_docker
        consec_readonly = 0
        consec_readonly_shell = 0
        consec_def_only = 0
        consec_edge_probes = 0
        has_mutated = False
        ssh_self_kill_hint = False
        ssh_bg_hang_hint = False
        for s_entry in recent_steps[-12:]:
            if isinstance(s_entry, dict):
                st = s_entry.get("status", "ok")
                raw_act = str(s_entry.get("action", ""))
                res_obj = s_entry.get("result")
                if st == "ok" and "Def " in raw_act and res_obj is None:
                    consec_def_only += 1
                else:
                    consec_def_only = 0
                if isinstance(res_obj, Dictionary) and not bool(res_obj.at("ok")):
                    ec = res_obj.at("exitCode")
                    if ec == 255 and "pkill -f" in raw_act:
                        ssh_self_kill_hint = True
                    elif ec == 124 and ("nohup " in raw_act or "&" in raw_act):
                        ssh_bg_hang_hint = True
                if any(
                    m in raw_act
                    for m in (
                        "editFile",
                        "writeFile",
                        "storeScratch",
                        "Def ",
                        "inherit(",
                        "learnProduct",
                        "ingestManual",
                        "writeAndRun",
                        "pullFile",
                        "fetchFile",
                        "sendPhoto",
                        "sendDocument",
                        "sendFile",
                    )
                ) or _is_mutating_shell_action(raw_act):
                    has_mutated = True
                    consec_readonly = 0
                    consec_readonly_shell = 0
                    consec_edge_probes = 0
                elif "execShell(" in raw_act:
                    consec_readonly_shell += 1
                    consec_readonly = 0
                elif any(r in raw_act for r in ("searchFile", "readFile")):
                    consec_readonly += 1
                elif "Actor[#Jetson]" in raw_act and ("exec(" in raw_act or "runCommand(" in raw_act):
                    failed_ssh = (st == "error") or (isinstance(res_obj, Dictionary) and not bool(res_obj.at("ok")))
                    is_probe = any(p in raw_act for p in ("ls ", "find ", "which ", "grep ", "cat ", "dpkg ", "apt-cache"))
                    if failed_ssh or is_probe:
                        consec_edge_probes += 1
        out: List[str] = []
        if ssh_self_kill_hint:
            out.append(
                "\n[SSH SELF-KILL DIAGNOSTIC (`exitCode: 255` with `pkill -f`)]: "
                "`pkill -f <pattern>` matched and killed your own SSH command shell! Use `pkill -x <exact_binary_name>` or a bracketed character class like `pkill -f '[j]ulia_stream'`."
            )
        if ssh_bg_hang_hint:
            out.append(
                "\n[SSH BACKGROUND FD HANG DIAGNOSTIC (`exitCode: 124` timeout)]: "
                "Background processes over SSH keep stdout/stderr/stdin FDs open and hang SSH until timeout unless fully detached: use `setsid nohup ./prog </dev/null >/tmp/prog.log 2>&1 &`."
            )
        if consec_readonly >= 4 and not has_mutated and not is_lockdown:
            out.append(
                f"\n[ACTION REQUIRED — {consec_readonly} CONSECUTIVE READ-ONLY STEPS WITHOUT EDITING]: "
                "Stop searching/reading! Apply your fix NOW using `editFile(Actor[#Host], \"/workspace/...\", \"\"\"old\"\"\", \"\"\"new\"\"\")!!` "
                "(or `writeFile` / `execShell`), then verify it with `execShell`."
            )
        if consec_readonly_shell >= 6 and not is_lockdown:
            out.append(
                f"\n[ACTION REQUIRED — {consec_readonly_shell} CONSECUTIVE EXPLORATORY SHELL PROBES WITHOUT WRITING CODE]: "
                "Stop running repetitive read-only `execShell` probes (`python3 -c`, `curl`, `sed -n`, etc.)! "
                "Write your implementation/solver script cleanly with `writeFile(Actor[#Host], \"...\", \"\"\"...\"\"\")!!` "
                "(or switch to a concrete build/edit step), then run and verify it."
            )
        if consec_def_only >= 2:
            out.append(
                f"\n[ACTION REQUIRED — {consec_def_only} CONSECUTIVE METHOD REDEFINITIONS WITHOUT TESTING]: "
                "Your class and methods are ALREADY compiled in the live VM (`Def ...!!` always returns `None` on success). "
                "Do NOT redefine the whole class again! Execute concrete test expressions NOW to verify actual return values, "
                "compare them against expected outputs, and patch only the specific method that fails."
            )
        if consec_edge_probes >= 3:
            out.append(
                f"\n[READ THE MANUAL BEFORE GUESSING — {consec_edge_probes} CONSECUTIVE EDGE PROBES/FAILURES]: "
                "Stop blind trial-and-error shell probing! Call `recallProduct(Actor[#ProductLearner], \"NVIDIA Jetson TX1\", \"<topic>\")!!` "
                "or `learnProduct(Actor[#ProductLearner], \"NVIDIA Jetson TX1 L4T R32.7.6\", \"<subsystem/driver>\")!!` to research and store the official manual in Neo4j first, or reply `COMPLETE: <findings>` if you already have the answer!"
            )
        return "".join(out)

    @actor_query
    def formatStepHistory(self, harness_obj: Any = None, page_old_results: bool = False) -> str:
        """Format steps executed so far in the current goal turn (append-only uniform truncation for KV-cache reuse)."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        step_log = getattr(target, "_fields", {}).get("stepLog") if target is not None else None
        if not isinstance(step_log, (ActorOrderedCollection, list)) or len(step_log) == 0:
            return ""
        cur_step_lines = ["STEPS EXECUTED IN CURRENT TURN SO FAR:"]
        recent_steps = list(step_log)[-12:]
        n_recent = len(recent_steps)
        for idx_s, s_entry in enumerate(recent_steps):
            if isinstance(s_entry, dict):
                st = s_entry.get("status", "ok")
                raw_act = str(s_entry.get("action", ""))
                act = self._compact_step_action_for_history(raw_act)
                if st == "error":
                    cur_step_lines.append(
                        f"- Step {s_entry.get('step')} [ERROR]: `{act}` -> {s_entry.get('error')}"
                    )
                else:
                    res_repr = repr(s_entry.get("result"))
                    max_cap = 2500 if idx_s == n_recent - 1 else 1200
                    if page_old_results and idx_s < n_recent - 2 and len(res_repr) > 200:
                        res_repr = res_repr[:200] + "... [paged out]'"
                    elif len(res_repr) > max_cap:
                        res_repr = res_repr[:max_cap] + "...'"
                    unhandled = s_entry.get("unhandled_selector")
                    uh_note = (
                        f" [UnknownSelectorWarning: `{unhandled}` is not defined — check `methodsOf(Actor[#VM], #ClassName)!!`]"
                        if unhandled
                        else ""
                    )
                    cur_step_lines.append(
                        f"- Step {s_entry.get('step')} [OK | gas={s_entry.get('gas_used', 0)}]: `{act}` -> {res_repr}{uh_note}"
                    )
        nudge = self._step_loop_nudge(recent_steps)
        if nudge:
            cur_step_lines.append(nudge)
        if target is not None and hasattr(target, "_fields"):
            step_cnt = int(target._fields.get("stepCount", 0) or 0)
            mid_nudge = self._midpoint_implementation_nudge(target, recent_steps, step_cnt)
            if mid_nudge:
                cur_step_lines.append(mid_nudge)
            raw_ms = target._fields.get("maxSteps")
            max_st = 0 if raw_ms is None else int(raw_ms)
            if max_st >= 12 and step_cnt >= max_st - 2:
                rem = max(0, max_st - step_cnt)
                cur_step_lines.append(
                    f"\n[STEP BUDGET CHECKPOINT — {rem} step(s) left after this step (`{step_cnt}/{max_st}`)]: "
                    "If the goal is not yet verified end-to-end, do NOT fake victory and do NOT repeat an old plan! "
                    "Use `storeScratch(Actor[#Harness], #progress, \"<exact failed approaches + exact next command>\")!!` "
                    "or state honestly what failed in THIS turn and what remains."
                )
        return "\n".join(cur_step_lines)

    @staticmethod
    def _midpoint_implementation_nudge(
        harness_obj: Any, step_entries: List[Any], step_num: int
    ) -> str:
        """Nudge at ~35% and ~50% of maxSteps on coding/deliverable goals if zero files have been written yet."""
        if harness_obj is None or not hasattr(harness_obj, "_fields"):
            return ""
        raw_ms = harness_obj._fields.get("maxSteps")
        max_st = 0 if raw_ms is None else int(raw_ms)
        if max_st < 12:
            return ""
        trigger_steps = {max_st // 2}
        if max_st >= 18:
            trigger_steps.add(max_st // 3)
        if step_num not in trigger_steps:
            return ""
        goal = str(harness_obj._fields.get("goal", "") or "")
        if not _is_workspace_coding_goal(goal):
            return ""
        write_tokens = ("writeFile(", "editFile(", "writeAndRun(", "cat >", "cat <<", "sed -i", "perl -", "tee ")
        has_written = any(
            isinstance(e, dict)
            and e.get("status") == "ok"
            and any(tok in str(e.get("action", "")) for tok in write_tokens)
            for e in step_entries
        )
        if has_written:
            return ""
        rem = max(0, max_st - step_num)
        return (
            f"\n[MIDPOINT IMPLEMENTATION CHECKPOINT — {step_num}/{max_st} steps used, 0 workspace files written yet]: "
            "Stop running exploratory one-liners! Write your Python solver/implementation script with `writeFile(...)` now, "
            f"run it to produce the required output file, and verify the deliverable while you still have {rem} steps left."
        )

    @actor_query
    def formatErrorDiagnostic(self, harness_obj: Any = None) -> str:
        """Format Neo4j error diagnostics when `self.lastError` is non-empty."""
        target = harness_obj or self.vm.global_vars.get("Actor", {}).get("Harness")
        if target is None:
            return ""
        last_error = str(getattr(target, "_fields", {}).get("lastError", "") or "")
        if not last_error:
            return ""
        step_log = getattr(target, "_fields", {}).get("stepLog")
        prev_bad = ""
        repeated_runtime_guard = ""
        if isinstance(step_log, (ActorOrderedCollection, list)) and len(step_log) > 0:
            entries = list(step_log)
            last_entry = entries[-1]
            if isinstance(last_entry, dict) and last_entry.get("status") == "error":
                raw_bad = str(last_entry.get("action", ""))
                if "__HALLUCINATED_XML_TOOL_CALL__" in raw_bad:
                    prev_bad = "<invalid XML tool call>"
                else:
                    prev_bad = self._compact_step_action_for_history(raw_bad)
                    if len(raw_bad) > 2000:
                        prev_bad += " [TRUNCATED AT MAX_TOKENS — write a compact Python script (< 70 lines, no comments) so it fits cleanly!]"
            if len(entries) >= 4 and "ParseError" not in last_error:
                tail4 = entries[-4:]
                if all(
                    isinstance(e, dict)
                    and e.get("status") == "error"
                    and str(e.get("error", "") or "") == last_error
                    for e in tail4
                ):
                    repeated_runtime_guard = (
                        "[CRITICAL — REPEATED RUNTIME/BRIDGE ERROR (4+ IDENTICAL FAILURES)]:\n"
                        "Stop retrying this exact broken call with minor argument tweaks in an infinite loop! "
                        "Either switch to an alternative pool object/method to achieve the goal, or immediately "
                        "reply with `COMPLETE: <clear explanation of the exact error blocking execution>` so the user is not left waiting.\n"
                    )
        diag = (
            self.grammar_graph.diagnoseError(last_error)
            if self.grammar_graph is not None
            else ""
        )
        err_ctx = getattr(target, "_fields", {}).get("lastErrorContext")
        ctx_line = ""
        method_src_hint = ""
        muc_line = ""
        muc_items: List[str] = []

        if isinstance(err_ctx, Dictionary):
            raw_muc = (
                err_ctx.at(Symbol("unsatCore"))
                or err_ctx.at("unsatCore")
                or err_ctx.at(Symbol("muc"))
                or err_ctx.at("muc")
            )
            if not raw_muc:
                lb = err_ctx.at(Symbol("localBindings")) or err_ctx.at("localBindings")
                if isinstance(lb, Dictionary):
                    raw_muc = lb.at(Symbol("unsatCore")) or lb.at("unsatCore") or lb.at(Symbol("muc")) or lb.at("muc")
                elif isinstance(lb, dict):
                    raw_muc = lb.get("unsatCore") or lb.get("muc")
            if raw_muc is not None:
                if isinstance(raw_muc, (ActorArray, list, tuple)):
                    muc_items = [str(x) for x in raw_muc if str(x).strip()]
                elif isinstance(raw_muc, str) and raw_muc.strip():
                    muc_items = [raw_muc.strip()]
            ek = err_ctx.at(Symbol("errorKind")) or ""
            fc = err_ctx.at(Symbol("failedClass")) or ""
            fs = err_ctx.at(Symbol("failedSelector")) or ""
            bo = err_ctx.at(Symbol("bytecodeOffset")) or 0
            ctx_line = f"Structured ErrorContext: kind={ek} at {fc}>>{fs} (offset={bo})\n"
            if fc and fs and fc not in ("<Chunk>", "Object", "AgentHarness"):
                cls_obj = self.vm.hierarchy.get(str(fc))
                m_obj = getattr(cls_obj, "_class_methods", {}).get(str(fs)) if cls_obj is not None else None
                m_src = getattr(m_obj, "source", None)
                if m_src:
                    method_src_hint = (
                        f"Failing Method Source (`{fc}>>{fs}`):\n  `{m_src.strip()}`\n"
                        f" Auto-Repair Hint: Redefine `{fc}>>{fs}` via `now({fc})!! Def {fs}(...) {{ ... }}!!` "
                        f"and re-save the Engram (`persistEngram(Actor[#Memory], #{fc}, \"...\")!!`).\n"
                    )
        elif isinstance(err_ctx, dict):
            raw_muc = err_ctx.get("unsatCore") or err_ctx.get("muc")
            if raw_muc is not None:
                if isinstance(raw_muc, (ActorArray, list, tuple)):
                    muc_items = [str(x) for x in raw_muc if str(x).strip()]
                elif isinstance(raw_muc, str) and raw_muc.strip():
                    muc_items = [raw_muc.strip()]

        if not muc_items:
            last_res = getattr(target, "_fields", {}).get("lastResult")
            if isinstance(last_res, Dictionary):
                lr_muc = last_res.at(Symbol("unsatCore")) or last_res.at("unsatCore")
                if lr_muc and isinstance(lr_muc, (ActorArray, list, tuple)):
                    muc_items = [str(x) for x in lr_muc if str(x).strip()]
            elif isinstance(last_res, dict):
                lr_muc = last_res.get("unsatCore")
                if lr_muc and isinstance(lr_muc, (list, tuple, ActorArray)):
                    muc_items = [str(x) for x in lr_muc if str(x).strip()]

        if not muc_items and last_error:
            m = re.search(
                r"\b(?:unsatCore|unsat_core|MUC)[\s:=]+(\[[^\]]*\]|(?:[a-zA-Z0-9_:@-]+)(?:,\s*[a-zA-Z0-9_:@-]+)*)",
                last_error,
                re.IGNORECASE,
            )
            if m:
                val = m.group(1).strip()
                if val.startswith("[") and val.endswith("]"):
                    try:
                        parsed = json.loads(val.replace("'", '"'))
                        if isinstance(parsed, list):
                            muc_items = [str(x) for x in parsed if str(x).strip()]
                    except Exception:
                        muc_items = [val]
                elif val:
                    muc_items = [v.strip() for v in val.split(",") if v.strip()]

        if muc_items:
            muc_fmt = ", ".join(muc_items)
            muc_line = (
                f"Minimal Unsatisfiable Core (MUC): [{muc_fmt}]\n"
                f"Conflict Resolution Hint: Invariant violation or constraint conflict detected in rules/assumptions: [{muc_fmt}]. "
                "Modify or relax these conflicting constraints or remove the conflicting facts.\n"
            )

        return (
            "[PREVIOUS STEP FAILED — SELF-CORRECT THIS ERROR]:\n"
            + (f"Previous failed code: `{prev_bad}`\n" if prev_bad else "")
            + f"Error: {last_error}\n"
            + ctx_line
            + muc_line
            + method_src_hint
            + repeated_runtime_guard
            + (f"{diag}\n" if diag else "")
            + "Fix the Actor 4.1 syntax, ivar declaration, or logic error in your next chunk."
        )

    @actor_query
    def defaultInstructions(self) -> str:
        """Return compact, environment-aware Actor 4.1 execution instructions for `AgentHarness>>instructionBlock`."""
        in_docker = os.environ.get("ACTORII_IN_DOCKER") == "1" or Path("/.dockerenv").exists()
        lockdown = is_host_lockdown() and not in_docker
        lines = [
            "INSTRUCTIONS:",
            "1. Emit ONE raw Actor 4.1 chunk ending in `!!` OR `COMPLETE: <answer>` (Markdown/code fences allowed inside `COMPLETE:`; compute arithmetic in bytecode, never guess).",
            "2. Save intermediate values with `storeScratch(Actor[#Harness], #key, val)!!` or `Actor[#Key] := val!!`; call `describe(Actor[#Twin])!!` to inspect any unlisted twin's methods.",
        ]
        if lockdown:
            lines.append(
                "3. [HOST LOCKDOWN ACTIVE (`ACTORII_HOST_LOCKDOWN=1`)]: `execShell(Actor[#Host], ...)` and host writes outside `/tmp` are locked (`/workspace` not mounted). Use live Digital Twins (`#Valkyrie`, `#Jetson`, `#Thermometer`, `#Network`, `#Web`, `#PDF`, `#ProductLearner`, `#Memory`, `#Bench`, `#Threads`)."
            )
        else:
            lines.append(
                "3. Workspace `/workspace` (`Actor[#Host]`): `searchFile`, `readFile`, `editFile`, `writeFile`, `execShell(Actor[#Host], \"python3 -m pytest -q\", 15)!!`. Inspect file schemas (`head -n 5`) before parsing."
            )
        lines.append(
            "4. Once verified in `LAST RESULT` or scratchpad, reply `COMPLETE: <concise answer>`. "
            "Never invent numbers if a query returns `nil`/`None` or fails (`cypherQuery` returns an `Array` of `Dictionary` rows: use `rows[0][#col]`); "
            "for meta-questions about your prior turn, answer directly with `COMPLETE:` from `CONVERSATION HISTORY` without re-executing the prior tool."
        )
        return "\n".join(lines)

    @actor_query
    def extractAction(self, raw_reply: str) -> str:
        """Extract clean Actor bytecode or a `COMPLETE:` directive from raw LLM output."""
        return extract_actor_action(str(raw_reply or ""))

    @actor_query
    def planNextStep(self, harness_obj: Any) -> str:
        """Ask the `AgentHarness` LLM brain to plan the next Actor 4.1 step toward `self.goal`."""
        return self.planStepWithContext(harness_obj, None, None, "")

    @actor_query
    def planStepWithContext(
        self,
        harness_obj: Any,
        engram_ctx: Optional[str] = None,
        grammar_ctx: Optional[str] = None,
        policy_note: str = "",
    ) -> str:
        """Metacircular planner invoked by `AgentHarness>>step` with Actor-selected contexts and policy note."""
        if not isinstance(harness_obj, Agent):
            return "COMPLETE: Invalid harness receiver"

        goal = str(harness_obj._fields.get("goal", "") or "")
        step_count = int(harness_obj._fields.get("stepCount", 1) or 1)
        raw_max_steps = harness_obj._fields.get("maxSteps")
        max_steps = 20 if raw_max_steps is None else int(raw_max_steps)
        last_error = str(harness_obj._fields.get("lastError", "") or "")
        last_result = harness_obj._fields.get("lastResult")
        scratch = harness_obj._fields.get("scratchpad")

        scratch_dict: Dict[str, Any] = {}
        if isinstance(scratch, Dictionary):
            for k, v in scratch._entries.items():
                norm_k = k.name if isinstance(k, Symbol) else str(k).lstrip("#")
                scratch_dict[norm_k] = v

        engram_context = (
            str(engram_ctx)
            if engram_ctx is not None
            else (
                self.memory_graph.hydrateRelevantEngrams(goal)
                if self.memory_graph is not None and self.memory_graph.enable_engrams
                else ""
            )
        )
        pool_info = self.poolSummary()
        grammar_context = (
            str(grammar_ctx)
            if grammar_ctx is not None
            else (
                self.grammar_graph.queryConstructsForTask(goal)
                if self.grammar_graph is not None
                else ""
            )
        )
        policy_str = str(policy_note or "").strip()

        prompt_lines = [
            "You are executing inside `ActorII` (the modern Linux-ported, Actor-inspired bytecode virtual machine & metacircular harness).",
            f"GOAL: {goal}",
        ]
        if policy_str:
            prompt_lines.append(f"\n[HARNESS RUNTIME POLICY OVERRIDE]:\n{policy_str}")
        if engram_context:
            prompt_lines.append(f"\n{engram_context}")
        if grammar_context:
            prompt_lines.append(f"\n{grammar_context}")

        inst_block = self.defaultInstructions()
        if inst_block:
            prompt_lines.append(f"\n{inst_block}")

        # 1. Include Multi-Turn Conversation History (last 6 turns, with tail actions & failure signals)
        turns_txt = self.formatRecentTurns(harness_obj)
        if turns_txt:
            prompt_lines.append(f"\n{turns_txt}")

        # 2. Include steps executed so far in the current goal turn (append-only for prefix KV-cache reuse)
        steps_txt = self.formatStepHistory(harness_obj)
        if steps_txt:
            prompt_lines.append(f"\n{steps_txt}")

        prompt_lines.extend(
            [
                f"\nLIVE POOL SUMMARY: {pool_info}",
                (
                    f"STEP: {step_count} of {max_steps}"
                    if max_steps > 0
                    else f"STEP: {step_count} (unlimited)"
                ),
                f"SCRATCHPAD (`Actor[#Harness].scratchpad`): {scratch_dict}",
                f"LAST RESULT: {self.formatLastResult(harness_obj)}",
            ]
        )
        if last_error:
            err_txt = self.formatErrorDiagnostic(harness_obj)
            if err_txt:
                prompt_lines.append(f"\n{err_txt}")
        full_prompt = "\n".join(prompt_lines)

        # Temporarily clear `_history` during `ask(full_prompt)` so `full_prompt` boilerplate isn't duplicated,
        # since `CONVERSATION HISTORY (RECENT TURNS)` is already injected cleanly above.
        saved_hist = list(harness_obj._history) if hasattr(harness_obj, "_history") else []
        harness_obj.clearHistory()
        try:
            raw_reply = harness_obj.ask(full_prompt)
        finally:
            if hasattr(harness_obj, "_history") and isinstance(harness_obj._history, ActorOrderedCollection):
                harness_obj._history._items = list(saved_hist)

        # If offline deterministic fallback string was returned by `Agent.ask`, synthesize a deterministic action
        if raw_reply.startswith(f"[{harness_obj.name} ({harness_obj.class_name})] Processed:"):
            if step_count == 1 and "result" not in scratch_dict:
                return f'storeScratch(Actor[#Harness], #goalAck, {goal!r})!!'
            return f"COMPLETE: Goal processed ({goal})"

        return extract_actor_action(raw_reply)

    _DETACHED_THREAD_SPAWN_RE = re.compile(
        r"\b(?:spawnChunk|spawnBlock|spawn)\s*\(\s*Actor\s*\[\s*#Threads\s*\]",
        re.IGNORECASE,
    )
    _HARNESS_MUTATION_RE = re.compile(
        r"(?:\b(?:evolve|evolveHarness)\s*\(\s*Actor\s*\[\s*#(?:Harness|Bilby|Sandbox)\s*\]"
        r"|\bnow\s*\(\s*AgentHarness\s*\)\s*!!)",
        re.IGNORECASE,
    )
    _LIVE_MEMORY_BULK_MUTATION_RE = re.compile(
        r"(?:\b(?:cypherWrite(?:With)?|writeGraph)\s*\([\s\S]*?:\s*(?:ActorEpisode|ActorEngram|ActorEngramVersion|ActorGrammarRule|ActorLearnedFix|Product|ProductManualChunk|Recipe|Ingredient|MealPlan)\b[\s\S]*?\b(?:SET|REMOVE|DELETE|MERGE|CREATE)\b"
        r"|\b(?:clearEpisodes|clearEngrams|clearProducts|setNamespace)\s*\(\s*Actor\s*\[\s*#(?:Memory|ProductLearner)\s*\])",
        re.IGNORECASE,
    )

    def _has_turn_skippy_preflight(self, harness_obj: Any, chunk_src: str = "", risk_pos: Optional[int] = None) -> bool:
        """Return True if `askSkippy(...)` already succeeded earlier in THIS turn (or is genuinely called before the risky op in `chunk_src`)."""
        stripped_chunk = _strip_actor_comments_and_strings(chunk_src or "")
        ask_m = re.search(r"\baskSkippy\s*\(", stripped_chunk)
        if ask_m is not None:
            if risk_pos is None or ask_m.start() < risk_pos:
                return True
        step_log = getattr(harness_obj, "_fields", {}).get("stepLog")
        if isinstance(step_log, (ActorOrderedCollection, list)):
            for e in list(step_log):
                if (
                    isinstance(e, dict)
                    and e.get("status") == "ok"
                    and re.search(r"\baskSkippy\s*\(", _strip_actor_comments_and_strings(str(e.get("action", ""))))
                    and not str(e.get("result", "")).startswith(("ERROR:", "askSkippy error", "askSkippy timed out"))
                ):
                    return True
        return False

    def _check_skippy_preflight_required(self, harness_obj: Any, chunk_src: str) -> Optional[str]:
        """Require `askSkippy` pre-flight approval in live production before detached threads, `AgentHarness` evolution, or bulk memory rewrites."""
        import os as _os

        enforced = _os.environ.get("ACTORII_ENFORCE_SKIPPY_PREFLIGHT") == "1" or (
            _os.environ.get("ACTORII_HOST_LOCKDOWN") == "1"
            and _os.environ.get("ACTORII_BENCH_STRICT") != "1"
            and "PYTEST_CURRENT_TEST" not in _os.environ
            and _os.environ.get("ACTORII_ENFORCE_SKIPPY_PREFLIGHT", "1") != "0"
        )
        if not enforced:
            return None

        stripped_chunk = _strip_actor_comments_and_strings(chunk_src or "")
        risk_kind = ""
        risk_pos: Optional[int] = None
        # Note: `evolve(Actor[#Harness], ...)` is already protected by Ring-0 CoW shadow-testing,
        # Tier-2 call blocking, and `:ActorEngramVersion` rollback — no Skippy preflight needed.
        m_dt = self._DETACHED_THREAD_SPAWN_RE.search(stripped_chunk)
        m_lm = self._LIVE_MEMORY_BULK_MUTATION_RE.search(chunk_src or "")
        if m_dt and "await(" not in stripped_chunk and "awaitAll(" not in stripped_chunk:
            risk_kind = "spawning a detached background task on `Actor[#Threads]` without `await(...)`"
            risk_pos = m_dt.start()
        elif m_lm:
            risk_kind = "bulk-mutating live `:ActorEpisode` / `:ActorEngram` nodes in `Actor[#Memory]`"
            risk_pos = None

        if not risk_kind:
            return None
        if self._has_turn_skippy_preflight(harness_obj, chunk_src, risk_pos=risk_pos):
            return None

        return (
            f"[SKIPPY_PREFLIGHT_REQUIRED] You are attempting a self-risking operation ({risk_kind}) that could "
            "affect your recall, thread pool, or ability to self-correct without first consulting Cloud Skippy in this turn! "
            "First call `askSkippy(Actor[#Valkyrie], \"PREFLIGHT MONITOR: <describe exact code, blast radius, and rollback plan>\")!!`, "
            "incorporate Skippy's safety feedback, and only then execute the guarded step."
        )

    # =========================================================================
    # Tier 2: Audited State-Mutating Harness Commands (`@actor_command`)
    # =========================================================================

    @actor_command
    def executeStepAction(
        self,
        harness_obj: Any,
        action_text: str,
        max_opcodes: int = 25000,
    ) -> Any:
        """Execute a single planned step inside a guarded transaction with gas metering."""
        raw = str(action_text or "").strip()
        step_num = int(harness_obj._fields.get("stepCount", 1) or 1)
        step_log = harness_obj._fields.get("stepLog")
        prev_exec_result = harness_obj._fields.get("lastResult")

        chunk_src, comp_summary = _split_code_and_complete(raw)

        # 0a. Guard against LLM echoing history summary truncation placeholders (`... <N chars total> ...`) into code:
        if chunk_src and re.search(r"<\d+\s+chars\s+total>", chunk_src):
            trunc_msg = (
                "ActorGuardrailError: TruncatedPlaceholderError: Your code contains a literal history summary placeholder "
                "(`... <N chars total> ...`). Never copy abbreviated summary markers—always emit complete, compilable source code!"
            )
            failures = int(harness_obj._fields.get("failures", 0) or 0) + 1
            harness_obj._fields["failures"] = failures
            harness_obj._fields["lastError"] = trunc_msg
            trunc_entry = {
                "step": step_num,
                "action": chunk_src,
                "status": "error",
                "tier": "TIER_0_READ_ONLY",
                "gas_used": 0,
                "error": trunc_msg,
                "rolled_back": True,
                "failures": failures,
                "timestamp": time.time(),
            }
            if isinstance(step_log, ActorOrderedCollection):
                step_log.add(trunc_entry)
            self._notify_step(trunc_entry)
            return f"ERROR: {trunc_msg}"

        # 0. Guard against identical recent step repetition (including A-B-A-B ping-pong across warnings)
        # with state-aware escalation on repeat #2+ (nil result, non-nil result, or identical error).
        # Crucially, an intervening state-mutating step (e.g. writeFile/editFile/Def) invalidates the
        # lookback so iterative edit -> re-run test loops are never falsely flagged as duplicates.
        _STATE_MUTATION_TOKENS = (
            "writeFile(",
            "editFile(",
            "writeAndRun(",
            "undoLastEdit(",
            "Def ",
            "def ",
            "now(",
            "inherit(",
            "saveEngram(",
            "persistEngram(",
            "rollbackEngram(",
            "cypherWrite(",
            "storeScratch(",
        )
        if chunk_src and comp_summary is None and isinstance(step_log, (ActorOrderedCollection, list)) and len(step_log) > 0:
            norm_chunk = chunk_src.strip()
            matched_prev = None
            matched_prev_err = None
            for cand_entry in reversed(list(step_log)[-4:]):
                if not isinstance(cand_entry, dict):
                    continue
                cand_action = str(cand_entry.get("action", "")).strip()
                cand_st = cand_entry.get("status")
                if cand_action == norm_chunk:
                    if cand_st == "ok":
                        matched_prev = cand_entry
                        break
                    if cand_st == "error" and not str(cand_entry.get("error", "")).startswith("DuplicateStepWarning"):
                        matched_prev_err = cand_entry
                        break
                    continue
                # Stop scanning past an intervening successful state mutation so edit -> re-run is allowed
                if cand_st == "ok" and (
                    any(tok in cand_action for tok in _STATE_MUTATION_TOKENS)
                    or _is_mutating_shell_action(cand_action)
                ):
                    break

            def _consecutive_dup_warnings() -> int:
                cnt = 0
                for e in reversed(list(step_log)):
                    if isinstance(e, dict) and str(e.get("error", "")).startswith("DuplicateStepWarning"):
                        cnt += 1
                    else:
                        break
                return cnt

            if matched_prev is not None:
                dup_count = _consecutive_dup_warnings() + 1
                failures = int(harness_obj._fields.get("failures", 0) or 0)
                if dup_count >= 2:
                    failures += 1
                    harness_obj._fields["failures"] = failures
                raw_max_failures = harness_obj._fields.get("maxFailures")
                max_failures = 5 if raw_max_failures is None else int(raw_max_failures)
                if dup_count >= 3 or (max_failures > 0 and failures >= max_failures):
                    harness_obj._fields["status"] = Symbol("blocked")
                    try:
                        planner_ref = self.vm.global_vars.get("Actor", {}).get("Planner")
                        planner_py = getattr(planner_ref, "_target", getattr(planner_ref, "target", planner_ref))
                        if planner_py is not None and hasattr(planner_py, "recordDeadEnd"):
                            planner_py.recordDeadEnd(
                                str(harness_obj._fields.get("goal", "") or ""),
                                norm_chunk[:200],
                                f"DuplicateStepWarning #{dup_count}",
                            )
                    except Exception:
                        pass
                prev_res = matched_prev.get("result")
                scratch_str = self.formatScratchpad(harness_obj)
                shell_exit_code = None
                shell_stderr = ""
                if isinstance(prev_res, Dictionary):
                    ec_val = prev_res.at(Symbol("exitCode"))
                    if ec_val is None:
                        ec_val = prev_res.at("exitCode")
                    if isinstance(ec_val, int) and ec_val != 0:
                        shell_exit_code = ec_val
                        se_val = prev_res.at(Symbol("stderr"))
                        if se_val is None:
                            se_val = prev_res.at("stderr")
                        shell_stderr = str(se_val or "")[:280].strip()
                elif isinstance(prev_res, dict) and isinstance(prev_res.get("exitCode"), int) and prev_res["exitCode"] != 0:
                    shell_exit_code = int(prev_res["exitCode"])
                    shell_stderr = str(prev_res.get("stderr") or "")[:280].strip()
                elif isinstance(prev_res, str):
                    em = _SHELL_EXIT_NONZERO_RE.search(prev_res)
                    if em:
                        shell_exit_code = int(em.group(1))
                        shell_stderr = prev_res[em.end() :].strip()[:280]

                strict_bench = os.environ.get("ACTORII_BENCH_STRICT") == "1"
                alt_hint = (
                    "write/edit your implementation script with `writeFile`/`editFile`, change strategy, "
                    if strict_bench
                    else "consult `recallProduct(Actor[#ProductLearner], \"<product>\", \"<topic>\")!!` for a different approach, "
                )
                if dup_count >= 2:
                    if shell_exit_code is not None:
                        dup_msg = (
                            f"DuplicateStepWarning [ESCALATED #{dup_count}]: This exact shell command already ran "
                            f"in Step {matched_prev.get('step')} and FAILED with exitCode={shell_exit_code} "
                            f"(stderr={shell_stderr!r}). Do NOT re-run the same broken command! "
                            "Fix the script/command (e.g., write a clean script with `writeFile` and inspect the traceback) "
                            "or try a different approach."
                        )
                    elif prev_res is None:
                        dup_msg = (
                            f"DuplicateStepWarning [ESCALATED #{dup_count}]: This exact expression already succeeded "
                            f"in Step {matched_prev.get('step')} and returned `nil` (`None`) — it is side-effect only "
                            "or an empty lookup, so re-running it will NOT produce new output! "
                            f"(scratchpad={scratch_str}). Pivot now: inspect the target variable/file/collection "
                            f"(e.g. `readScratch`, `readFile`, or `describe(Actor[#Twin])!!`), {alt_hint}"
                            "or move to the next step / finalize with `COMPLETE: <summary>`."
                        )
                    else:
                        dup_msg = (
                            f"DuplicateStepWarning [ESCALATED #{dup_count}]: This exact expression already succeeded "
                            f"in Step {matched_prev.get('step')} — its value (`{prev_res!r}`) is ALREADY in `LAST RESULT` "
                            f"(scratchpad={scratch_str}). Do NOT re-run it! Either act on that value in your next step, "
                            f"{alt_hint}"
                            "or finalize now with `COMPLETE: <summary>`."
                        )
                else:
                    if shell_exit_code is not None:
                        dup_msg = (
                            f"DuplicateStepWarning: You just re-emitted the exact same shell command from Step "
                            f"{matched_prev.get('step')}, which FAILED with exitCode={shell_exit_code} "
                            f"(stderr={shell_stderr!r}). Do NOT repeat the broken command — fix the error in your script/arguments first!"
                        )
                    else:
                        dup_msg = (
                            "DuplicateStepWarning: You just re-emitted the exact same Actor 4.1 code chunk that already "
                            f"executed in Step {matched_prev.get('step')} (result={prev_res!r}, "
                            f"scratchpad={scratch_str}). "
                            "Do NOT repeat identical code! If the values in SCRATCHPAD or LAST RESULT already answer the goal, reply "
                            "`COMPLETE: <summary>`. Otherwise take a genuinely NEW action ("
                            + (
                                "write/edit your deliverable file with `writeFile`/`editFile`, test a different hypothesis, or inspect a different file)."
                                if strict_bench
                                else "call `recallProduct(Actor[#ProductLearner], \"<product>\", \"<topic>\")!!` or inspect `sourceOf(Actor[#VM], #ClassName, #selector)!!`)."
                            )
                        )
                harness_obj._fields["lastError"] = dup_msg
                dup_entry = {
                    "step": step_num,
                    "action": chunk_src,
                    "status": "error",
                    "tier": "TIER_0_READ_ONLY",
                    "gas_used": 0,
                    "error": dup_msg,
                    "rolled_back": True,
                    "failures": failures,
                    "timestamp": time.time(),
                }
                if isinstance(step_log, ActorOrderedCollection):
                    step_log.add(dup_entry)
                self._notify_step(dup_entry)
                return f"ERROR: {dup_msg}"

            if matched_prev_err is not None:
                dup_count = _consecutive_dup_warnings() + 1
                failures = int(harness_obj._fields.get("failures", 0) or 0) + 1
                harness_obj._fields["failures"] = failures
                raw_max_failures = harness_obj._fields.get("maxFailures")
                max_failures = 5 if raw_max_failures is None else int(raw_max_failures)
                if max_failures > 0 and failures >= max_failures:
                    harness_obj._fields["status"] = Symbol("blocked")
                prev_err_txt = str(matched_prev_err.get("error") or "unknown error")
                if dup_count >= 2:
                    dup_msg = (
                        f"DuplicateStepWarning [ESCALATED #{dup_count} — IDENTICAL ERROR]: Re-running the exact same "
                        f"chunk from Step {matched_prev_err.get('step')} fails identically with `{prev_err_txt}`. "
                        "Stop repeating this broken expression! Try a concrete different selector or approach "
                        "(inspect `methodsOf(Actor[#VM], #ClassName)!!` or `describe(Actor[#Twin])!!`), or call "
                        f"`diagnoseError(Actor[#Grammar], {prev_err_txt[:120]!r})!!` to get a grammar fix."
                    )
                else:
                    dup_msg = (
                        f"DuplicateStepWarning: You just re-emitted the exact same failing chunk from Step "
                        f"{matched_prev_err.get('step')} (`{prev_err_txt}`). Change your selector/arguments or call "
                        f"`diagnoseError(Actor[#Grammar], {prev_err_txt[:120]!r})!!` instead of retrying identically."
                    )
                harness_obj._fields["lastError"] = dup_msg
                dup_entry = {
                    "step": step_num,
                    "action": chunk_src,
                    "status": "error",
                    "tier": "TIER_0_READ_ONLY",
                    "gas_used": 0,
                    "error": dup_msg,
                    "rolled_back": True,
                    "failures": failures,
                    "timestamp": time.time(),
                }
                if isinstance(step_log, ActorOrderedCollection):
                    step_log.add(dup_entry)
                self._notify_step(dup_entry)
                return f"ERROR: {dup_msg}"

        # 1. Pure `COMPLETE:` directive (or direct conversational reply) with no preceding code
        if not chunk_src and comp_summary is not None:
            summary = comp_summary or str(prev_exec_result if prev_exec_result is not None else "Done")
            chat_log = harness_obj._fields.get("chatLog")
            current_goal = str(harness_obj._fields.get("goal", "") or "").strip()
            has_valid_tool_step = any(
                isinstance(e, dict)
                and e.get("status") == "ok"
                and not e.get("unhandled_selector")
                and not str(e.get("action", "")).strip().upper().startswith("COMPLETE:")
                for e in (list(step_log) if isinstance(step_log, (ActorOrderedCollection, list)) else [])
            )

            # 1a. Zero-Action Mutation / Telemetry Hallucination Guard (`UnverifiedExecutionClaimError`):
            # Block fabricated `COMPLETE:` claims of installing/restarting/deploying/verifying live state
            # when ZERO Actor 4.1 tool calls ran in this turn (`not has_valid_tool_step`).
            prior_unverified_warnings = (
                sum(
                    1
                    for e in list(step_log)
                    if isinstance(e, dict) and str(e.get("error", "")).startswith("UnverifiedExecutionClaimError:")
                )
                if isinstance(step_log, (ActorOrderedCollection, list))
                else 0
            )
            if (
                not has_valid_tool_step
                and prior_unverified_warnings < 1
                and os.environ.get("ACTORII_BENCH_STRICT") != "1"
                and len(summary) >= 60
            ):
                prev_asst_question = False
                if isinstance(chat_log, (ActorOrderedCollection, list)) and len(chat_log) > 0:
                    last_t = list(chat_log)[-1]
                    if isinstance(last_t, dict):
                        prev_rep_tail = str(last_t.get("reply") or "").strip()[-240:].lower()
                        prev_asst_question = "?" in prev_rep_tail or "want me to" in prev_rep_tail or "shall i" in prev_rep_tail

                confirm_goal = bool(
                    re.match(
                        r"^\s*(?:yes|yep|yeah|sure|ok|okay|please|go ahead|do it|do that|install|restart|deploy|start|stop|fix|run|proceed)\b",
                        current_goal,
                        flags=re.IGNORECASE,
                    )
                )
                claims_live_mutation = bool(
                    re.search(
                        r"(?:\b(?:installed and running|restarted and verified|deployed and running|updated and verified|tailscale installed)\b"
                        r"|\bpid\s*:?\s*\d{3,7}\b"
                        r"|\binterface\s*:?\s*`?[a-z0-9_]+`?\s+is\s+up\b"
                        r"|\b(?:service|daemon|stream|container)\s+is\s+(?:now\s+)?running\b)",
                        summary,
                        flags=re.IGNORECASE,
                    )
                )
                if claims_live_mutation and (confirm_goal or prev_asst_question or "?" not in current_goal):
                    unv_msg = (
                        "UnverifiedExecutionClaimError: You emitted `COMPLETE:` claiming a live system/network state change "
                        "(e.g. installed/restarted/running PID/interface UP) on Step 1 with ZERO executed Actor 4.1 tool calls in this turn! "
                        "NEVER fabricate installation, PID, or network status from memory. Execute the real Actor 4.1 diagnostic or action first "
                        "(e.g. `exec(Actor[#Jetson], ...)!!`, `whoOwnsIp(Actor[#Network], ...)!!`, or `exposeLanPort(Actor[#Network], ...)!!`), "
                        "or state clearly if an operation requires manual interactive authorization."
                    )
                    harness_obj._fields["lastError"] = unv_msg
                    unv_entry = {
                        "step": step_num,
                        "action": f"COMPLETE: {summary}",
                        "status": "error",
                        "tier": "TIER_0_READ_ONLY",
                        "gas_used": 0,
                        "error": unv_msg,
                        "rolled_back": True,
                        "failures": int(harness_obj._fields.get("failures", 0) or 0),
                        "timestamp": time.time(),
                    }
                    if isinstance(step_log, ActorOrderedCollection):
                        step_log.add(unv_entry)
                    self._notify_step(unv_entry)
                    return f"ERROR: {unv_msg}"

            # 1a-2. Workspace Verification-Before-Complete & Zero-Diff Guard (`WorkspaceVerificationGuard`):
            # For clear coding/file-modification tasks, intercept ONCE per turn when `COMPLETE:` is emitted
            # with zero workspace edits/writes AND zero test/verification commands executed in this turn.
            in_docker = os.environ.get("ACTORII_IN_DOCKER") == "1" or Path("/.dockerenv").exists()
            is_lockdown = is_host_lockdown() and not in_docker
            prior_ws_guards = (
                sum(
                    1
                    for e in list(step_log)
                    if isinstance(e, dict) and str(e.get("error", "")).startswith("WorkspaceVerificationGuard:")
                )
                if isinstance(step_log, (ActorOrderedCollection, list))
                else 0
            )
            if (
                prior_ws_guards < 1
                and (not is_lockdown or "/workspace" in current_goal)
                and _is_workspace_coding_goal(current_goal)
            ):
                ok_steps = [
                    e
                    for e in (list(step_log) if isinstance(step_log, (ActorOrderedCollection, list)) else [])
                    if isinstance(e, dict) and e.get("status") == "ok"
                ]
                has_ws_edit = any(
                    re.search(r"\b(?:editFile|writeFile|writeAndRun)\s*\(", str(e.get("action", "")))
                    or _is_mutating_shell_action(str(e.get("action", "")))
                    for e in ok_steps
                )
                has_verify_cmd = any(
                    re.search(r"\bexecShell\s*\(", str(e.get("action", "")))
                    for e in ok_steps
                )
                claims_file_edit = bool(
                    re.search(
                        r"\b(?:fixed|patched|updated|edited|implemented|wrote|created|modified)\b[^.\n]{0,60}"
                        r"(?:/[\w./-]+|\b[\w.-]+\.(?:py|cpp|cc|c|h|hpp|r|rs|go|js|ts|sh|txt|json|yaml|yml|md|cfg|conf)\b)",
                        summary,
                        flags=re.IGNORECASE,
                    )
                )
                is_strict = os.environ.get("ACTORII_BENCH_STRICT") == "1"
                if (not has_ws_edit and claims_file_edit) or (not is_strict and not has_ws_edit and not has_verify_cmd):
                    ws_msg = (
                        "WorkspaceVerificationGuard: You claimed to have fixed/modified a file in `COMPLETE:`, "
                        "but ZERO file edits/writes (`editFile`, `writeFile`, or mutating shell edit) executed in this turn! "
                        "Apply your actual fix now, rebuild/re-run your verification command, and confirm it passes before finalizing with `COMPLETE:`."
                        if (not has_ws_edit and claims_file_edit)
                        else "WorkspaceVerificationGuard: This goal asks to modify/create code or files, "
                        "but you emitted `COMPLETE:` with zero workspace edits/writes (`editFile`/`writeFile`) "
                        "and zero test/verification commands (`execShell`) executed in this turn. "
                        "Apply and verify the change (and run tests, e.g. `execShell(Actor[#Host], \"python3 -m pytest -q\", 30)!!`) "
                        "before finalizing with `COMPLETE:`, or explain clearly why no edit is needed."
                    )
                    harness_obj._fields["lastError"] = ws_msg
                    ws_entry = {
                        "step": step_num,
                        "action": f"COMPLETE: {summary}",
                        "status": "error",
                        "tier": "TIER_0_READ_ONLY",
                        "gas_used": 0,
                        "error": ws_msg,
                        "rolled_back": True,
                        "failures": int(harness_obj._fields.get("failures", 0) or 0),
                        "timestamp": time.time(),
                    }
                    if isinstance(step_log, ActorOrderedCollection):
                        step_log.add(ws_entry)
                    self._notify_step(ws_entry)
                    return f"ERROR: {ws_msg}"

            # 1b. Guard against verbatim or near-verbatim reply parroting across ALL steps (not only step 1!):
            # reject stale copy-pasted speeches from the last 3 turns unless already rejected twice in this turn.
            prior_parrot_warnings = (
                sum(
                    1
                    for e in list(step_log)
                    if isinstance(e, dict) and str(e.get("error", "")).startswith("DuplicateReplyError:")
                )
                if isinstance(step_log, (ActorOrderedCollection, list))
                else 0
            )
            if (
                prior_parrot_warnings < 2
                and len(summary) > 120
                and isinstance(chat_log, (ActorOrderedCollection, list))
                and len(chat_log) > 0
            ):
                norm_sum = " ".join(summary.lower().split())
                nums_sum = re.findall(r"-?\d+(?:\.\d+)?", norm_sum)
                stop_goal_w = {"what", "whats", "where", "when", "check", "give", "show", "tell", "current", "status", "the", "and", "for", "with", "how", "now"}
                cur_goal_words = {
                    w.lower()
                    for w in re.findall(r"[A-Za-z0-9]+", current_goal)
                    if len(w) >= 4 and w.lower() not in stop_goal_w
                }
                matched_stale_turn = None
                for prev_turn in reversed(list(chat_log)[-3:]):
                    if not isinstance(prev_turn, dict):
                        continue
                    prev_user = str(prev_turn.get("user", "")).strip()
                    if prev_user == current_goal:
                        continue
                    prev_rep = str(prev_turn.get("reply", "") or "").strip()
                    if len(prev_rep) <= 100:
                        continue
                    norm_prev = " ".join(prev_rep.lower().split())
                    nums_prev = re.findall(r"-?\d+(?:\.\d+)?", norm_prev)
                    # Never flag as parroted when numeric measurements/metrics changed!
                    if nums_sum != nums_prev and (nums_sum or nums_prev):
                        continue
                    # When a valid tool step ran in THIS turn, allow template-similar answers or repeated sensor queries
                    if has_valid_tool_step:
                        prev_goal_words = {
                            w.lower()
                            for w in re.findall(r"[A-Za-z0-9]+", prev_user)
                            if len(w) >= 4 and w.lower() not in stop_goal_w
                        }
                        if norm_prev != norm_sum or bool(cur_goal_words & prev_goal_words):
                            continue
                    if norm_prev == norm_sum or SequenceMatcher(None, norm_prev[:1200], norm_sum[:1200]).ratio() >= 0.86:
                        matched_stale_turn = prev_turn
                        break
                if matched_stale_turn is not None:
                    rep_msg = (
                        "DuplicateReplyError: You just repeated nearly the exact same prose reply from a previous turn "
                        f"(Turn {matched_stale_turn.get('turn')}) instead of directly answering the user's current request ({current_goal!r})! "
                        "Synthesize a fresh, concise response grounded specifically in the steps executed during THIS turn (or execute the needed Actor 4.1 tool call first)."
                    )
                    harness_obj._fields["lastError"] = rep_msg
                    rep_entry = {
                        "step": step_num,
                        "action": f"COMPLETE: {summary}",
                        "status": "error",
                        "tier": "TIER_0_READ_ONLY",
                        "gas_used": 0,
                        "error": rep_msg,
                        "rolled_back": True,
                        "failures": int(harness_obj._fields.get("failures", 0) or 0),
                        "timestamp": time.time(),
                    }
                    if isinstance(step_log, ActorOrderedCollection):
                        step_log.add(rep_entry)
                    self._notify_step(rep_entry)
                    return f"ERROR: {rep_msg}"

            harness_obj._fields["status"] = Symbol("complete")
            harness_obj._fields["lastResult"] = summary
            harness_obj._fields["lastError"] = ""
            entry = {
                "step": step_num,
                "action": f"COMPLETE: {summary}",
                "status": "complete",
                "tier": "TIER_0_READ_ONLY",
                "gas_used": 0,
                "result": summary,
                "timestamp": time.time(),
            }
            step_log = harness_obj._fields.get("stepLog")
            if isinstance(step_log, ActorOrderedCollection):
                step_log.add(entry)
            self._record_completed_turn(harness_obj, summary, last_exec_result=prev_exec_result)
            self._notify_step(entry)
            return summary

        lint_status = self.lintChunk(chunk_src)
        tier_label = lint_status.split(":", 1)[1] if lint_status.startswith("OK:") else "UNKNOWN"

        try:
            if lint_status.startswith("ERROR:"):
                from actorii.guardrails.linter import ActorGuardrailError

                raise ActorGuardrailError(lint_status[6:])

            # Enforce mandatory Cloud Skippy pre-flight monitor (`askSkippy`) before self-risking actions in live production
            preflight_reason = self._check_skippy_preflight_required(harness_obj, chunk_src)
            if preflight_reason:
                from actorii.guardrails.linter import ActorGuardrailError

                raise ActorGuardrailError(preflight_reason)

            result = self.vm.eval_transactional(
                chunk_src,
                max_opcodes=int(max_opcodes or 25000),
                shadow_only=False,
            )
            gas_used = int(getattr(self.vm, "last_eval_opcodes", 0))
            prev_total_gas = int(harness_obj._fields.get("totalGasUsed", 0) or 0)
            prev_error = str(harness_obj._fields.get("lastError", "") or "")
            step_log = harness_obj._fields.get("stepLog")
            if prev_error and self.grammar_graph is not None:
                prev_bad = ""
                if isinstance(step_log, ActorOrderedCollection) and len(step_log) > 0:
                    last_entry = list(step_log)[-1]
                    if isinstance(last_entry, dict) and last_entry.get("status") == "error":
                        prev_bad = str(last_entry.get("action", ""))
                self.grammar_graph.recordLearnedFix(
                    prev_error,
                    prev_bad,
                    chunk_src,
                    model=getattr(harness_obj, "model", "unknown"),
                )
            harness_obj._fields["totalGasUsed"] = prev_total_gas + gas_used
            harness_obj._fields["failures"] = 0
            harness_obj._fields["lastError"] = ""
            harness_obj._fields["lastErrorContext"] = None
            harness_obj._fields["lastResult"] = result

            auto_engrams: List[str] = []
            if self.memory_graph is not None and self.memory_graph.enable_engrams:
                auto_engrams = self.memory_graph.auto_crystallize_from_chunk(
                    chunk_src,
                    goal_description=str(harness_obj._fields.get("goal", "") or ""),
                )

            unhandled_sel = getattr(self.vm, "_last_unhandled_selector", None)
            entry = {
                "step": step_num,
                "action": chunk_src,
                "status": "ok",
                "tier": tier_label,
                "gas_used": gas_used,
                "result": result,
                "auto_engrams": auto_engrams,
                "timestamp": time.time(),
            }
            if unhandled_sel:
                entry["unhandled_selector"] = str(unhandled_sel)
            step_log = harness_obj._fields.get("stepLog")
            if isinstance(step_log, ActorOrderedCollection):
                step_log.add(entry)
            self._notify_step(entry)

            if comp_summary is not None:
                harness_obj._fields["status"] = Symbol("complete")
                harness_obj._fields["lastResult"] = comp_summary
                comp_entry = {
                    "step": step_num,
                    "action": f"COMPLETE: {comp_summary}",
                    "status": "complete",
                    "tier": tier_label,
                    "gas_used": 0,
                    "result": comp_summary,
                    "timestamp": time.time(),
                }
                if isinstance(step_log, ActorOrderedCollection):
                    step_log.add(comp_entry)
                self._record_completed_turn(harness_obj, comp_summary, last_exec_result=result)
                self._notify_step(comp_entry)
                return comp_summary

            return result

        except Exception as exc:
            gas_used = int(getattr(self.vm, "last_eval_opcodes", 0))
            prev_total_gas = int(harness_obj._fields.get("totalGasUsed", 0) or 0)
            harness_obj._fields["totalGasUsed"] = prev_total_gas + gas_used

            failures = int(harness_obj._fields.get("failures", 0) or 0) + 1
            raw_max_failures = harness_obj._fields.get("maxFailures")
            max_failures = 5 if raw_max_failures is None else int(raw_max_failures)
            err_msg = f"{type(exc).__name__}: {exc}"

            exc_name = type(exc).__name__
            if "Syntax" in exc_name or "Parse" in exc_name:
                err_kind = "SyntaxError"
            elif "Guardrail" in exc_name or "ProtectedClass" in exc_name:
                err_kind = "LintViolation"
            elif "OpcodeBudget" in exc_name:
                err_kind = "GasExhausted"
            elif "BridgeSecurity" in exc_name:
                err_kind = "BridgeSecurityViolation"
            elif "not understood" in str(exc).lower() or "AttributeError" in exc_name:
                err_kind = "MessageNotUnderstood"
            else:
                err_kind = "RuntimeError"

            frame_info = getattr(self.vm, "_last_failed_frame_info", None)
            if isinstance(frame_info, dict) and self.memory_graph is not None and self.memory_graph.enable_engrams:
                failed_cls = str(frame_info.get("failedClass") or "")
                if (
                    failed_cls
                    and failed_cls not in PROTECTED_SYSTEM_CLASSES
                    and failed_cls not in ("<Chunk>", "Object", "AgentHarness")
                ):
                    try:
                        self.memory_graph.recordEngramUsage(failed_cls, success=False)
                    except Exception:
                        pass
            harness_obj._fields["failures"] = failures
            harness_obj._fields["lastError"] = err_msg
            harness_obj._fields["lastErrorContext"] = self._build_error_context_dict(
                err_kind, err_msg, frame_info
            )
            step_log = harness_obj._fields.get("stepLog")
            identical_err_streak = 0
            if isinstance(step_log, (ActorOrderedCollection, list)):
                for prev_e in reversed(list(step_log)[-3:]):
                    if (
                        isinstance(prev_e, dict)
                        and prev_e.get("status") == "error"
                        and str(prev_e.get("action", "")).strip() == chunk_src.strip()
                        and str(prev_e.get("error", "")) == err_msg
                    ):
                        identical_err_streak += 1
                    else:
                        break
            if (max_failures > 0 and failures >= max_failures) or (max_failures <= 0 and identical_err_streak >= 3):
                harness_obj._fields["status"] = Symbol("blocked")

            entry = {
                "step": step_num,
                "action": chunk_src,
                "status": "error",
                "tier": tier_label,
                "gas_used": gas_used,
                "error": err_msg,
                "rolled_back": True,
                "failures": failures,
                "timestamp": time.time(),
            }
            if isinstance(step_log, ActorOrderedCollection):
                step_log.add(entry)
            self._notify_step(entry)
            return f"ERROR: {err_msg}"

    @actor_command
    def rejectStepOutcome(self, harness_obj: Any, reason: str) -> str:
        """Called by `AgentHarness>>step` when `verifyOutcome(self, outcome)` returns `false`."""
        was_complete = harness_obj._fields.get("status") == Symbol("complete")
        if was_complete:
            chat_log = harness_obj._fields.get("chatLog")
            if isinstance(chat_log, (ActorOrderedCollection, list)) and len(chat_log) > 0:
                chat_log.pop()

        failures = int(harness_obj._fields.get("failures", 0) or 0) + 1
        raw_max_failures = harness_obj._fields.get("maxFailures")
        max_failures = 5 if raw_max_failures is None else int(raw_max_failures)
        last_res = harness_obj._fields.get("lastResult")
        err_msg = f"OutcomeVerificationError: {reason} (lastResult={last_res!r})"

        harness_obj._fields["failures"] = failures
        harness_obj._fields["lastError"] = err_msg
        harness_obj._fields["lastErrorContext"] = self._build_error_context_dict(
            "OutcomeVerificationError",
            err_msg,
            {"failedClass": getattr(harness_obj, "class_name", "AgentHarness"), "failedSelector": "verifyOutcome", "bytecodeOffset": 0, "localBindings": {"outcome": repr(last_res)[:120]}},
        )
        if max_failures > 0 and failures >= max_failures:
            harness_obj._fields["status"] = Symbol("blocked")
        elif harness_obj._fields.get("status") != Symbol("halted"):
            harness_obj._fields["status"] = Symbol("running")

        step_log = harness_obj._fields.get("stepLog")
        if isinstance(step_log, (ActorOrderedCollection, list)) and len(step_log) > 0:
            last_entry = step_log[-1]
            if isinstance(last_entry, dict):
                last_entry["status"] = "error"
                last_entry["error"] = err_msg
                last_entry["failures"] = failures
                self._notify_step(last_entry)
        return f"ERROR: {err_msg}"

    @actor_command
    def evolveHarness(
        self,
        harness_obj: Any,
        patch_source: str,
        validation_chunk: str = "",
    ) -> str:
        """Guarded Ring 1 self-modification of `AgentHarness` (or subclass) with shadow validation & Neo4j Engram versioning."""
        import os as _os

        if _os.environ.get("ACTORII_DISABLE_SELF_EVOLVE") == "1":
            return (
                "EVOLVE_REJECTED(lockdown): Self-modification of AgentHarness is explicitly disabled "
                "(`ACTORII_DISABLE_SELF_EVOLVE=1`)."
            )
        patch_src = str(patch_source or "").strip()
        if not patch_src:
            return "EVOLVE_REJECTED(empty): Empty patch source"
        if not patch_src.endswith("!!"):
            patch_src = patch_src.rstrip("!") + "!!"

        target_cls = getattr(harness_obj, "class_name", "AgentHarness") or "AgentHarness"
        if not re.search(r"\b(now|inherit)\s*\(", patch_src):
            patch_src = f"now({target_cls})!!\n{patch_src}"

        # Block Tier 2 side-effecting bridge calls (`execShell`, `writeFile`, `editFile`, `runShell`, `sendMessage`, or any `@actor_command`) inside evolved harness hooks
        for forbidden_call in ("execShell", "writeFile", "editFile", "runShell", "detonateSandbox", "sendMessage", "sendToChat"):
            if re.search(rf"\b{forbidden_call}\s*\(", patch_src):
                return f"EVOLVE_REJECTED(forbidden_bridge_call): Evolved AgentHarness hook cannot invoke Tier 2 side-effecting method `{forbidden_call}`."

        lint_status = self.lintChunk(patch_src)
        if lint_status.startswith("ERROR:"):
            return f"EVOLVE_REJECTED(lint): {lint_status[6:]}"
        if "TIER_2_SYSTEM_OR_BRIDGE" in lint_status:
            return (
                "EVOLVE_REJECTED(forbidden_bridge_call): Evolved AgentHarness cognitive hook cannot invoke "
                f"Tier 2 side-effecting commands ({lint_status})."
            )

        val_src = str(validation_chunk or "").strip()
        if val_src and not val_src.endswith("!!"):
            val_src = val_src.rstrip("!") + "!!"
        if val_src:
            has_executable_val = False
            try:
                for val_piece in self.vm._split_chunks_safely(val_src):
                    for v_node in parse_actor(val_piece):
                        if not isinstance(v_node, MethodDefNode) and not hasattr(v_node, "target_class"):
                            has_executable_val = True
                            break
                    if has_executable_val:
                        break
            except Exception:
                # Let shadow_script surface any actual ParseError cleanly below
                has_executable_val = True
            if not has_executable_val:
                return (
                    "EVOLVE_REJECTED(validation_not_executed): `validationCode` only defined a `Def` method "
                    "(which returns its symbol without executing an assertion). Pass an executable boolean "
                    "expression ending in `!!`, e.g. `(transformAction(Actor[#Harness], \"COMPLETE: ok.\") <> nil) "
                    "and (transformAction(Actor[#Harness], \"COMPLETE: cut,\") == nil)!!`."
                )

        # 1. Snapshot baseline `AgentHarness` into Neo4j `:ActorEngram` before applying patch so rollback is always available
        if self.memory_graph is not None and self.memory_graph.enable_engrams:
            try:
                self.memory_graph.persistEngram(
                    target_cls,
                    f"Pre-evolution snapshot of {target_cls}",
                )
            except Exception:
                pass

        # 2. Execute `patch_src` + `val_src` inside a speculative copy-on-write shadow transaction (`shadow_only=True`)
        shadow_script = f"{patch_src}\n{val_src}" if val_src else patch_src
        try:
            val_res = self.vm.eval_transactional(
                shadow_script,
                max_opcodes=25000,
                shadow_only=True,
            )
        except Exception as exc:
            return f"EVOLVE_REJECTED(shadow_error): {type(exc).__name__}: {exc}"

        if val_src and (val_res is False or val_res == 0 or val_res is None or str(val_res).startswith("ERROR")):
            return f"EVOLVE_REJECTED(validation_failed): validation returned {val_res!r}"

        # 2b. Ring-0 liveness invariant: a candidate `transformAction` patch must never
        # silently drop valid VM actions or clean `COMPLETE:` replies (prevents self-bricking
        # the harness into `Empty source chunk` loops).
        if re.search(r"\bDef\s+transformAction\s*\(", patch_src):
            for probe_label, probe_input in (
                ("vm_action", "methodsOf(Actor[#VM], #String)!!"),
                ("clean_complete", "COMPLETE: ok."),
            ):
                probe_script = f"{patch_src}\ntransformAction(Actor[#Harness], {json.dumps(probe_input)})!!"
                try:
                    probe_out = self.vm.eval_transactional(
                        probe_script,
                        max_opcodes=25000,
                        shadow_only=True,
                    )
                except Exception as exc:
                    return (
                        f"EVOLVE_REJECTED(liveness_error): transformAction liveness probe "
                        f"({probe_label}) raised {type(exc).__name__}: {exc}"
                    )
                if not isinstance(probe_out, str) or not probe_out.strip():
                    return (
                        "EVOLVE_REJECTED(liveness_failed): `transformAction` returned empty/nil "
                        f"({probe_out!r}) for valid {probe_label} ({probe_input!r}). "
                        "Refusing to commit a hook that would brick harness action execution."
                    )
                if probe_label == "vm_action" and "!!" not in probe_out and not probe_out.strip().upper().startswith("COMPLETE:"):
                    return (
                        "EVOLVE_REJECTED(liveness_failed): `transformAction` corrupted valid VM action "
                        f"into non-executable output ({probe_out!r})."
                    )

        # 3. Commit the verified `patch_src` to the live VM and refresh `harness_obj` method bindings
        try:
            self.vm.eval_transactional(
                patch_src,
                max_opcodes=25000,
                shadow_only=False,
            )
            cls_obj = self.vm.hierarchy.get(target_cls)
            if cls_obj is not None and isinstance(harness_obj, ActorObject):
                harness_obj._methods = {
                    k: v
                    for k, v in harness_obj._methods.items()
                    if k in getattr(harness_obj, "_instance_methods", set())
                }
                harness_obj.inherit_from(cls_obj)
        except Exception as exc:
            return f"EVOLVE_REJECTED(commit_error): {type(exc).__name__}: {exc}"

        engram_status = "live_vm_only"
        if self.memory_graph is not None and self.memory_graph.enable_engrams:
            try:
                engram_status = self.memory_graph.persistEngram(
                    target_cls,
                    f"Evolved {target_cls} via evolveHarness",
                )
            except Exception as exc:
                engram_status = f"engram_warn: {exc}"

        return f"EVOLVE_COMMITTED: {target_cls} ({engram_status})"

    @actor_command
    def forkHarness(
        self,
        harness_obj: Any,
        sub_goal: str,
        policy_override: str = "",
        max_steps: int = 4,
        gas_limit: int = 25000,
    ) -> Any:
        """Spawn an isolated Copy-on-Write child `AgentHarness` to execute `sub_goal` without polluting the parent's transcript."""
        parent_snap = self.vm.snapshot_to_dict()
        child_vm = ActorVM()
        child_vm.restore_from_dict(parent_snap, clear_existing=True)
        child_vm.ai_provider = self.vm.ai_provider
        child_vm.ai_model = self.vm.ai_model

        parent_model = getattr(harness_obj, "model", "qwen3.8:latest") if isinstance(harness_obj, Agent) else "qwen3.8:latest"
        parent_endpoint = getattr(harness_obj, "endpoint", None) if isinstance(harness_obj, Agent) else None
        parent_max_failures = (
            int(harness_obj._fields.get("maxFailures", 5) or 5)
            if isinstance(harness_obj, Agent) and hasattr(harness_obj, "_fields")
            else 5
        )
        ns = self.memory_graph.namespace if self.memory_graph is not None else "default"
        engrams_on = self.memory_graph.enable_engrams if self.memory_graph is not None else False

        # Snapshot any evolved Ring-1 methods on parent `AgentHarness` before `bootstrap_agent_harness` reloads disk `.act`
        parent_evolved_methods: Dict[str, Any] = {}
        parent_cls = self.vm.hierarchy.get(getattr(harness_obj, "class_name", "AgentHarness") or "AgentHarness")
        default_methods = getattr(harness_obj, "_default_harness_methods", {}) if harness_obj is not None else {}
        if parent_cls is not None:
            for m_sel, m_obj in getattr(parent_cls, "_class_methods", {}).items():
                if m_sel in default_methods and m_obj is not default_methods[m_sel]:
                    parent_evolved_methods[m_sel] = m_obj
                elif getattr(m_obj, "synthesized", False):
                    parent_evolved_methods[m_sel] = m_obj

        sub_max_steps = 4 if max_steps is None else int(max_steps)
        child_vm, child_harness, _ = bootstrap_agent_harness(
            child_vm,
            name="SubHarness",
            model=parent_model,
            endpoint=parent_endpoint,
            max_steps=sub_max_steps,
            max_failures=parent_max_failures,
            gas_limit=int(gas_limit or 25000),
            enable_memory_graph=(self.memory_graph is not None),
            enable_engrams=engrams_on,
            memory_namespace=ns,
        )
        if parent_evolved_methods:
            child_cls = child_vm.hierarchy.get("AgentHarness")
            if child_cls is not None:
                for m_sel, m_obj in parent_evolved_methods.items():
                    child_cls.add_method(m_sel, m_obj)
                    if isinstance(child_harness, ActorObject):
                        child_harness.set_method(m_sel, m_obj)
        if isinstance(harness_obj, Agent) and getattr(harness_obj, "custom_provider", None) is not None:
            child_harness.custom_provider = harness_obj.custom_provider

        try:
            policy_txt = str(policy_override or "").strip()
            if policy_txt:
                child_vm.eval_chunk(
                    f"now(AgentHarness)!!\nDef policyNote(self) {{ ^{json.dumps(policy_txt)}; }}!!"
                )

            res = child_vm.eval_chunk(
                f"runGoal(Actor[#Harness], {json.dumps(str(sub_goal))}, {sub_max_steps})!!"
            )
            return res
        finally:
            try:
                child_threads = child_vm.global_vars.get("Actor", {}).get("Threads")
                t_target = getattr(child_threads, "target", getattr(child_threads, "_target", child_threads))
                if t_target is not None:
                    if hasattr(t_target, "shutdown"):
                        t_target.shutdown()
                    elif hasattr(t_target, "_executor") and hasattr(t_target._executor, "shutdown"):
                        t_target._executor.shutdown(wait=False)
            except Exception:
                pass

    @actor_command
    def checkpointImage(self, path: str = "ACTOR_HARNESS.IMG") -> str:
        """Save an atomic whole-world `.img` snapshot of the VM."""
        out = self.vm.save_image(str(path))
        return str(out)

    @actor_command
    def fileOutClass(self, class_name: str) -> str:
        """Export a live class to `<fileout_dir>/<class_name>.act`."""
        norm = class_name.name if isinstance(class_name, Symbol) else str(class_name).lstrip("#")
        out_dir = self.vm.fileout_dir or str(Path(__file__).resolve().parents[3] / "examples" / "fileout")
        mgr = ActorFileOutManager(out_dir)
        out_path = mgr.file_out_class(self.vm, norm)
        return str(out_path)

    def _notify_step(self, entry: Dict[str, Any]) -> None:
        if not getattr(self.vm, "_in_shadow_run", False):
            try:
                actor_dict = self.vm.global_vars.get("Actor", {})
                h_obj = actor_dict.get("Harness") if isinstance(actor_dict, dict) else None
                turn_id = str(getattr(h_obj, "_active_turn_id", "") or "vm-turn")
                GLOBAL_TELEMETRY.log_step_exec(turn_id=turn_id, entry=entry)
            except Exception:
                pass
        for cb in list(self.step_callbacks):
            try:
                cb(entry)
            except Exception:
                pass


def bootstrap_agent_harness(
    vm: Optional[ActorVM] = None,
    *,
    name: str = "Bilby",
    model: Optional[str] = None,
    endpoint: Optional[str] = None,
    max_steps: int = 20,
    max_failures: Optional[int] = None,
    gas_limit: int = 100000,
    enable_guardrails: bool = True,
    fileout_dir: Optional[str] = None,
    enable_memory_graph: bool = True,
    enable_engrams: bool = True,
    memory_namespace: Optional[str] = None,
    read_overlay_namespace: Optional[str] = None,
) -> Tuple[ActorVM, Agent, VMSandboxBridge]:
    """Load `agent_harness.act` into `vm` and instantiate `Actor[#Harness]` / `Actor[#Bilby]` and `Actor[#Sandbox]`."""
    model = model or os.environ.get("ACTORII_LLM_MODEL", "qwen3.8:latest").strip() or "qwen3.8:latest"
    disable_demo = os.environ.get("ACTORII_DISABLE_DEMO_TWINS") == "1"
    active_vm = vm or ActorVM()
    active_vm.lock_system_singletons = False
    if enable_guardrails:
        active_vm.enable_guardrails(
            True,
            protect_system_classes=True,
            strict_ivars=True,
            max_opcodes=max(100_000, gas_limit * 4),
            fileout_dir=fileout_dir,
        )

    grammar_py = ActorGrammarGraph(auto_seed=True)
    active_vm.expose_object(grammar_py, global_key="#Grammar")

    llm_py = LLMBridge(active_vm)
    active_vm.expose_object(llm_py, global_key="#LLM")

    host_py = HostWorkspaceBridge(active_vm)
    active_vm.expose_object(host_py, global_key="#Host")

    vm_ref_py = VMReflectionBridge(active_vm)
    active_vm.expose_object(vm_ref_py, global_key="#VM")

    memory_py: Optional[ActorMemoryGraph] = None
    if enable_memory_graph:
        memory_py = ActorMemoryGraph(
            active_vm,
            enable_engrams=enable_engrams,
            namespace=memory_namespace,
            read_overlay_namespace=read_overlay_namespace,
        )
        active_vm.expose_object(memory_py, global_key="#Memory")

    sandbox_py = VMSandboxBridge(
        active_vm,
        grammar_graph=grammar_py,
        memory_graph=memory_py,
    )
    active_vm.expose_object(sandbox_py, global_key="#Sandbox")

    bench_py = ActorBenchSuite(active_vm)
    active_vm.expose_object(bench_py, global_key="#Bench")

    threads_py = ActorThreadPoolTwin(active_vm, max_workers=8)
    active_vm.expose_object(threads_py, global_key="#Threads")

    valkyrie_py = ValkyrieSystemTwin()
    active_vm.expose_object(valkyrie_py, global_key="#Valkyrie")
    active_vm.expose_object(valkyrie_py, global_key="#System")

    if not disable_demo:
        hue_py = SmartLightTwin()
        active_vm.expose_object(hue_py, global_key="#Hue")

    pantry_py = PantryGraphTwin()
    active_vm.expose_object(pantry_py, global_key="#Pantry")

    re_py = ReverseEngineeringTwin()
    active_vm.expose_object(re_py, global_key="#ReverseEngineer")
    active_vm.expose_object(re_py, global_key="#REA")

    gb_py = GreenboneTwin()
    active_vm.expose_object(gb_py, global_key="#Greenbone")
    active_vm.expose_object(gb_py, global_key="#GVM")

    tg_py = TelegramBotTwin()
    active_vm.expose_object(tg_py, global_key="#Telegram")

    proxy_py = ReverseProxyTwin()
    active_vm.expose_object(proxy_py, global_key="#Proxy")

    jetson_py = JetsonEdgeTwin()
    active_vm.expose_object(jetson_py, global_key="#Jetson")

    net_py = NetTransportBridge()
    active_vm.expose_object(net_py, global_key="#Net")

    pdf_py = PDFDocumentTwin()
    active_vm.expose_object(pdf_py, global_key="#PDF")

    solver_py = ASPSolverBridge()
    active_vm.expose_object(solver_py, global_key="#Solver")

    analogy_py = AnalogyEngineBridge(namespace=memory_namespace)
    active_vm.expose_object(analogy_py, global_key="#Analogy")

    planner_py = ActivePlannerBridge(
        vm=active_vm,
        namespace=memory_namespace,
        enable_neo4j=enable_memory_graph,
    )
    active_vm.expose_object(planner_py, global_key="#Planner")

    consolidator_py = ConsolidatorBridge(
        vm=active_vm,
        namespace=memory_namespace or "default",
    )
    active_vm.expose_object(consolidator_py, global_key="#Consolidator")

    coder_py = LocalCoderBridge()
    active_vm.expose_object(coder_py, global_key="#Coder")

    ops_py = AnsibleOpsBridge()
    active_vm.expose_object(ops_py, global_key="#Ops")

    codecs_py = CodecBridge(vm=active_vm)
    active_vm.expose_object(codecs_py, global_key="#Codecs")

    vats_py = VatSupervisorBridge(vm=active_vm)
    active_vm.expose_object(vats_py, global_key="#Vats")

    thermo_mac_env = os.environ.get("ACTORII_THERMO_MAC", "").strip()
    if not disable_demo or thermo_mac_env:
        thermo_mac = thermo_mac_env or "00:11:22:33:44:55"
        thermo_label = "TP358S" if disable_demo else "TP358S (Demo)"
        active_vm.eval_chunk(
            f"Actor[#Thermometer] := new(ThermoProTwin, {json.dumps(thermo_mac)}, {json.dumps(thermo_label)})!!\n"
            'Actor[#ThermoUI] := new(ThermometerUI, Actor[#Thermometer], "ThermoPro TP358W Digital Twin")!!'
        )

    oop_source = OOP_FOUNDATION_ACT_PATH.read_text(encoding="utf-8")
    active_vm.eval_chunk(oop_source)

    web_source = WEB_SCRAPER_ACT_PATH.read_text(encoding="utf-8")
    active_vm.eval_chunk(web_source)
    active_vm.eval_chunk(
        'Actor[#Web] := initWeb(new(WebScraper), Actor[#Net], "https://api.firecrawl.dev", 8000)!!'
    )

    learner_source = PRODUCT_LEARNER_ACT_PATH.read_text(encoding="utf-8")
    active_vm.eval_chunk(learner_source)
    active_vm.eval_chunk(
        "Actor[#ProductLearner] := initLearner(new(ProductLearner), Actor[#Web], Actor[#PDF], Actor[#Net], at(Actor, #Memory))!!"
    )

    protocols_source = WEB_PROTOCOLS_ACT_PATH.read_text(encoding="utf-8")
    active_vm.eval_chunk(protocols_source)
    active_vm.eval_chunk("Actor[#Protocols] := initSuite(new(ProtocolSuite), Actor[#Net])!!")

    net_topo_py = NetworkTopologyBridge(jetson_twin=jetson_py)
    active_vm.expose_object(net_topo_py, global_key="#NetTopo")
    net_topo_source = NETWORK_TOPOLOGY_ACT_PATH.read_text(encoding="utf-8")
    active_vm.eval_chunk(net_topo_source)
    active_vm.eval_chunk(
        "Actor[#Network] := initTopology(new(NetworkTopology), Actor[#NetTopo], Actor[#Jetson], Actor[#Proxy])!!"
    )

    act_source = HARNESS_ACT_PATH.read_text(encoding="utf-8")
    active_vm.eval_chunk(act_source)

    active_vm.eval_chunk(
        f'Actor[#Harness] := initHarness(new(AgentHarness, {name!r}, {model!r}), Actor[#Sandbox])!!'
    )
    active_vm.eval_chunk("Actor[#Bilby] := Actor[#Harness]!!")
    active_vm.eval_chunk(f"setMaxSteps(Actor[#Harness], {int(max_steps)})!!")
    if max_failures is not None:
        active_vm.eval_chunk(f"setMaxFailures(Actor[#Harness], {int(max_failures)})!!")
    active_vm.eval_chunk(f"setGasLimit(Actor[#Harness], {int(gas_limit)})!!")

    harness_obj = active_vm.global_vars["Actor"]["Harness"]
    if isinstance(harness_obj, Agent):
        harness_obj.system_prompt = load_harness_system_prompt()
        harness_obj._fields["chatLog"] = ActorOrderedCollection()
        if endpoint:
            harness_obj.endpoint = endpoint
        harness_obj._default_harness_methods = dict(getattr(harness_obj, "_methods", {}))

    # Attach Tier-0 `describe` reflection method onto every live twin/bridge in `Actor[...]`
    # so `describe(Actor[#Name])!!` works on demand for any lazy-loaded twin.
    actor_pool = active_vm.global_vars.get("Actor", {})
    if isinstance(actor_pool, dict):
        def _make_describe_handler(_sb: VMSandboxBridge, _key: str) -> Callable[..., str]:
            def _desc(*_args: Any) -> str:
                return _sb.describeBridge(_key)
            setattr(_desc, "__actor_tier__", 0)
            return _desc

        for _k, _v in actor_pool.items():
            _norm = _k.name if isinstance(_k, Symbol) else str(_k).lstrip("#")
            if isinstance(_v, ActorObject) and not isinstance(_v, ActorClass):
                if "describe" not in getattr(_v, "_methods", {}):
                    _v.set_method("describe", _make_describe_handler(sandbox_py, _norm))

    if enable_guardrails:
        active_vm.lock_system_singletons = True

    return active_vm, harness_obj, sandbox_py


__all__ = [
    "ActivePlannerBridge",
    "ActorBenchSuite",
    "ActorMemoryGraph",
    "AnalogyEngineBridge",
    "AnsibleOpsBridge",
    "ASPSolverBridge",
    "BENCHMARK_TASKS",
    "ConsolidatorBridge",
    "DEFAULT_HARNESS_SYSTEM_PROMPT",
    "HARNESS_ACT_PATH",
    "HARNESS_KNOB_SPECS",
    "HARNESS_SYSTEM_PROMPT",
    "HarnessKnobProfile",
    "LocalCoderBridge",
    "VMSandboxBridge",
    "bootstrap_agent_harness",
    "extract_actor_action",
    "get_all_effective_knobs",
    "get_harness_knob",
    "load_active_profile_knobs",
    "load_harness_system_prompt",
    "reset_harness_knobs",
    "set_harness_knob",
    "temporary_knob_overrides",
]
