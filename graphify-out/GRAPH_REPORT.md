# Graph Report - ActorII  (2027-01-01)

## Corpus Check
- 111 files · ~301,390 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 5497 nodes · 13207 edges · 149 communities (142 shown, 7 thin omitted)
- Extraction: 87% EXTRACTED · 13% INFERRED · 0% AMBIGUOUS · INFERRED: 1680 edges (avg confidence: 0.56)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `cf3b245f`
- Run `git rev-parse HEAD` and compare to check if the graph is stale.
- Run `graphify update .` after code changes (no API cost).

## Community Hubs (Navigation)
- vm.py
- parse_actor
- Opcode
- ActorVM
- Point
- ThermoProTwin
- CompiledMethod
- ActorOrderedCollection
- TestTier3CrossFeatureInteractions
- TestTier2BoundaryCases
- WebSocketSurface
- ActorArray
- Symbol
- BytecodeCompiler
- ActorRef
- Any
- TestTier1FeatureCoverage
- Any
- Actor1993Parser
- Cell
- VMSandboxBridge
- ReverseProxyTwin
- BlockClosure
- BilbyTelegramGateway
- register_stdlib_extensions
- ASPSolverBridge
- AnsibleOpsBridge
- Interval
- Rect
- GreenboneTwin
- ActorTUISession
- WaylandDisplay
- NetTransportBridge
- compile_to_bytecode
- ActorIndexedCollection
- test_leaps12_integration.py
- Any
- Agent
- knobs.py
- concurrency.py
- ActorInheritanceHierarchy
- bootstrap_agent_harness
- actor_command
- test_self_evolution_benchmark.py
- PantryGraphTwin
- telemetry.py
- ActorFuture
- ActorWorkspace
- Any
- telegram_gateway.py
- harness/__init__.py
- test_conversational_polish.py
- WebSocketSurface
- ConsolidatorBridge
- actor_query
- TestEmpiricalNestedClosures
- test_engine_switch.py
- WaylandSurface
- ActorBridgeObject
- ActorDictionary
- _split_code_and_complete
- websocket_server.py
- reference_sieve
- LocalCoderBridge
- VMReflectionBridge
- PDFDocumentTwin
- self_evolution_bench.py
- extract_actor_action
- ActorMemoryGraph
- test_agentbeats_purple_agent.py
- TestActor41VMSecurity
- Dictionary
- ActorBenchSuite
- ActorGrammarGraph
- _eval_block
- _engine_mode_file_path
- ValkyrieLLMClient
- test_bilby_security_hardening.py
- .saveEngram
- PortableMemoryPack
- TestLivePhysicalTP358WHardware
- .complete
- Any
- callable
- wake_sleep.py
- TestThreadsTwinActorCode
- ActorChannel
- WaylandDriver
- _ENode
- TaskPool
- MethodDefNode
- AtomicCounter
- ActorFileOutManager
- test_analogy_engine.py
- TestWorkspaceServerHardening
- TestWaylandDisplayHardening
- test_sparring_gym.py
- active_planner.py
- definitional_chunks
- TestOpcodeSetExtensions
- NonLocalReturn
- PermissionError
- TestActorDigitalTwinAndCollaborators
- test_active_planner.py
- ._run_cypher
- .dispatch
- TestVMClassLibraryAdversarialIntegration
- .cancel_all
- supports_authentic_grammar
- ActivePlannerBridge
- _is_workspace_coding_goal
- memory_graph.py
- test_telegram_topic_isolation_and_engram_lockdown.py
- .evalShadow
- test_web_protocols.py
- ActorMutex
- AnalogyEngineBridge
- test_metacircular_self_mutation.py
- .class_name
- .findAnalogies
- hello
- .checkpointImage
- extract_and_normalize_actor_method
- analogy_engine.py
- _tokenize_with_spans
- TestParserAndBytecodeCaching
- TestVMClassLibraryIntegration
- _sme_align
- Any
- _AtomTable
- .post_event
- EvolutionSpec
- TestCollectionPackagingAndImports
- resolve_default_endpoint_for_model
- _unwrap_xml_tool_call
- .stats
- .render
- ActorMethodSynthesizer
- test_network_topology_and_truth_guard.py
- .simulateBranches
- _FakeHTTPResponse
- _FakeHTTPResponse
- test_release_gate.py
- test_guardrails_and_bridge.py
- .__init__
- _norm_sym
- SelfEvolutionRunner
- .test_parse_then_execute_simple
- actorii

## God Nodes (most connected - your core abstractions)
1. `ActorVM` - 465 edges
2. `actor_query()` - 241 edges
3. `Dictionary` - 183 edges
4. `parse_actor()` - 175 edges
5. `ActorArray` - 136 edges
6. `actor_command()` - 134 edges
7. `bootstrap_agent_harness()` - 124 edges
8. `Opcode` - 102 edges
9. `TestTier1FeatureCoverage` - 96 edges
10. `TestTier2BoundaryCases` - 96 edges

## Surprising Connections (you probably didn't know these)
- `test_methods_of_exposes_string_primitives_and_bridge_singletons_and_evolve_blocks_def_only_validation()` --calls--> `bootstrap_agent_harness()`  [INFERRED]
  tests/test_engine_switch.py → src/actorii/harness/__init__.py
- `test_capability_vs_containment_matrix_and_multi_provider_config()` --calls--> `_is_local_llamacpp_or_vllm()`  [INFERRED]
  tests/test_bilby_security_hardening.py → src/actorii/ai.py
- `test_llm_client_transient_retry_and_sse_streaming()` --calls--> `ValkyrieLLMClient`  [INFERRED]
  tests/test_agentbeats_purple_agent.py → src/actorii/ai.py
- `test_tunnel_proxy_sse_queue_heartbeats_and_fast_error()` --calls--> `ValkyrieLLMClient`  [INFERRED]
  tests/test_agentbeats_purple_agent.py → src/actorii/ai.py
- `_CountingMemory` --uses--> `ValkyrieLLMClient`  [INFERRED]
  tests/test_core_harness_hardening.py → src/actorii/ai.py

## Import Cycles
- 4-file cycle: `src/actorii/bridge/__init__.py -> src/actorii/vm.py -> src/actorii/classes/__init__.py -> src/actorii/classes/stdlib.py -> src/actorii/bridge/__init__.py`
- 4-file cycle: `src/actorii/bridge/__init__.py -> src/actorii/vm.py -> src/actorii/classes/__init__.py -> src/actorii/classes/concurrency.py -> src/actorii/bridge/__init__.py`

## Communities (149 total, 7 thin omitted)

### Community 0 - "vm.py"
Cohesion: 0.02
Nodes (116): ActorBridgeSecurityError, Raised when Actor code attempts an unauthorized or blocked Python bridge call., First-Class OOP `Agent` Class for the 1993 Whitewater Actor 4.1 Hierarchy.…, is_kind_of(), object_as_string(), object_clone(), object_error(), object_init() (+108 more)

### Community 1 - "parse_actor"
Cohesion: 0.03
Nodes (51): CharLiteral, Identifier, is_authentic_1993_actor(), parse_actor(), Strip nested block comments, line comments, and string literals. Preserves…, Determine whether source string should be parsed with the 1993 Actor grammar.…, Parse actor language source code into an AST list. Automatically routes to…, Represents an identifier (variable or method name). (+43 more)

### Community 2 - "Opcode"
Cohesion: 0.03
Nodes (80): ArrayLiteralNode, Assignment, AssignNode, _ASTListWithSource, ASTNode, AttributeAccess, BinaryOp, BlockNode (+72 more)

### Community 3 - "ActorVM"
Cohesion: 0.03
Nodes (36): Operand, ActorVM, Protect Ring-1 `AgentHarness` control ivars from tampering by untrusted Actor…, Return value on top of stack. Unwinds blocks up to home_frame during non-local…, Return from current function/method., Return from block closure to immediate caller., Collection indexing read: pop index and collection, push item., Collection indexing write: pop value, index, collection, set item. (+28 more)

### Community 4 - "Point"
Cohesion: 0.03
Nodes (24): Point, Point3D, Any, Round coordinates to nearest integers., Midpoint of two 2D points with optional random displacement., Authentic 1993 Whitewater Actor Point3D class (POINT3D.CLS). 3D coordinate…, Authentic 1993 projection: point(x, y - (z * 9) / 8). Source: POINT3D.CLS:28…, Authentic 1993 Whitewater Actor Point class (POINT.CLS). 2D coordinate point… (+16 more)

### Community 5 - "ThermoProTwin"
Cohesion: 0.04
Nodes (57): datetime, BlueZThermoProTransport, c_to_f(), compute_comfort_symbol(), compute_dew_point_c(), decode_advertisement_bytes(), decode_history_stream(), _draw_line() (+49 more)

### Community 6 - "CompiledMethod"
Cohesion: 0.05
Nodes (61): int, IntEnum, ActorRaisedException, RuntimeError, Python exception wrapper carrying a first-class `ActorError` through the VM…, Guardrails Subsystem for ActorII (`actorii.guardrails`). Provides: -…, ActorCodeJudge, JudgeVerdict (+53 more)

### Community 7 - "ActorOrderedCollection"
Cohesion: 0.03
Nodes (49): ActorCollection, ActorOrderedCollection, ActorSet, _is_int(), Any, Map receiver to a new collection using a one-argument block. Source:…, Filter collection: return subset where aBlock evaluates to truthy. Smalltalk…, Authentic 1993 Whitewater Actor method name for select. Source:… (+41 more)

### Community 8 - "TestTier3CrossFeatureInteractions"
Cohesion: 0.03
Nodes (58): Button, Checkbox, DisplaySurface, HTML5Surface, setter, HTML5 canvas display surface for ActorII. Adapts the abstract DisplaySurface to…, Add a child widget to this window., Remove a child widget. (+50 more)

### Community 9 - "TestTier2BoundaryCases"
Cohesion: 0.02
Nodes (51): B2.2: Scoping to metaclass defines class-level methods., B4.1: Action handler registered for single numeric ID (e.g. 101)., B4.2: Action handler selector range spanning [102..106]., B4.3: Action handler handling inverted or empty range bounds safely., B4.5: Action handler receiving structured payload with childID and state., B5.1: Block closure with 0 arguments., B5.2: Three levels of nested block closures., B5.3: Non-local return unwinding using exception-based control flow. (+43 more)

### Community 10 - "WebSocketSurface"
Cohesion: 0.03
Nodes (49): ABC, DisplayDriver, GraphicsContext, Pixel format string (e.g., 'argb32', 'rgb24', 'xrgb8888')., Get pixel color at coordinates (x, y). Returns color as hex string (e.g.,…, Set pixel color at coordinates (x, y)., Present the completed frame to the display. Wayland: commit the buffer…, Mark a region as needing redisplay. Wayland: wl_surface.damage(x, y, w, h)… (+41 more)

### Community 11 - "ActorArray"
Cohesion: 0.03
Nodes (92): ActorArray, ActorList, Fixed-size sequential indexed collection. Source:…, Return new Array with elements from begIdx to endIdx - 1 inclusive. Source:…, Return writeable size (identical to size)., Return readable size (identical to size)., Dynamic sequential list collection (Smalltalk/Actor List equivalent). Source:…, 1993 Whitewater Actor 4.1 Geometry Classes (Point, Point3D, Rect).… (+84 more)

### Community 12 - "Symbol"
Cohesion: 0.04
Nodes (34): Any, Add child widget to window (WINDOW.CLS:242 add)., Remove child widget by instance, ID, or Symbol (WINDOW.CLS remove)., Register an action handler for child widget events., Set focus to a child widget., Find a child by ID, identity Symbol, or title., Access child by Symbol or ID (win[#btn] in WINDOW.CLS:58)., Set child by Symbol/ID (win[#btn] := child). (+26 more)

### Community 13 - "BytecodeCompiler"
Cohesion: 0.09
Nodes (21): BlockDescriptor, BytecodeCompiler, CapturedVar, _clone_bytecode_unit(), EarlyBoundDescriptor, MethodRef, Any, setter (+13 more)

### Community 14 - "ActorRef"
Cohesion: 0.10
Nodes (11): ActorRef, Any, Isolated single-threaded Actor Vat owning a private VM heap and sequential…, Opaque capability-safe reference to an isolated `VatInstance`., ask(ref, #selector[, #(arg1, arg2)])!! -> Future, askSync(ref, #selector[, #(arg1, arg2), timeoutMs])!! -> marshaled result, cast(ref, #selector[, #(arg1, arg2)])!! -> true (FIFO async fire-and-forget), Supervisor managing isolated Hewitt/Erlang `Vat` actors (`Actor[#Vats]`). (+3 more)

### Community 15 - "Any"
Cohesion: 0.05
Nodes (39): _discover_local_host_ips(), JetsonEdgeTwin, load_telegram_credentials(), NetworkTopologyBridge, Any, Load Telegram token, allowed users, and home channel from `.env` or environment., Convert a Python dict into an authentic 1993 Actor `Dictionary`., Return all IPv4/IPv6 addresses bound on the local `valkyrie` host so LAN probes… (+31 more)

### Community 16 - "TestTier1FeatureCoverage"
Cohesion: 0.02
Nodes (66): Tier 1: Comprehensive feature coverage verifying core features F1-F16., F1.3: Parse authentic 1993 inherit directive into ClassDef / ClassDefNode., F1.4: Parse authentic inherit with instance variables #(x y)., F2.1: Parse now(Sieve)!! active compilation scoping directive., F2.2: Parse now(class(FractalWindow))!! active metaclass scoping., F2.3: Verify Def parsed under now(ClassName)!! is associated with ClassName., F2.4: Verify sequential now(A)!! ... now(B)!! switches active class target., F3.2: Parse authentic 1993 Def method(self, cnt | flags count) syntax. (+58 more)

### Community 17 - "Any"
Cohesion: 0.04
Nodes (41): Instruction, Any, BaseException, setter, Capture full multi-frame Actor stack trace, source line numbers, and local…, Dispatch to the opcode handler (gas is metered per execution fiber)., Unwind frames to the nearest active `SETUP_TRY` handler if `exc` is catchable., Invoke block closure. (+33 more)

### Community 18 - "Actor1993Parser"
Cohesion: 0.11
Nodes (31): Actor1993Parser, _get_lbp(), Return left-binding power (precedence) for token in Pratt expression parsing., Authentic 1993 Whitewater Actor 4.1 recursive-descent and Pratt expression…, Parse all top-level statements, definitions, and evaluation chunks., Parse: inherit(SuperClass, #ClassName, #(ivars...), classType, nil)!!, Parse an identifier/symbol with an optional `:TypeName` gradual type annotation., Parse Actor 5.0 lexical class block: `class SubName(SuperName) #(#ivar1 #ivar2)… (+23 more)

### Community 19 - "Cell"
Cohesion: 0.04
Nodes (35): Cell, A mutable storage cell for captured lexical variables across scopes., Receiver is strictly bound to slot 0 and arguments to slots 1..N., Tests dynamic receiver-based polymorphic dispatch and inheritance lookup., Subclass override takes precedence over base class implementation., Child instance inherits parent method when not overridden., Sending undefined message returns None or invokes fallback handler., Tests BlockClosure, parameter binding, Cell shared environments, and do loops. (+27 more)

### Community 20 - "VMSandboxBridge"
Cohesion: 0.06
Nodes (36): Return the underlying wrapped Python object., is_host_lockdown(), Return True when running in production host-lockdown mode…, _is_mutating_shell_action(), Any, Build a strictly append-only multi-message chat array so hybrid Gated-DeltaNet…, Capability-gated reflective VM controller exposed to Actor code as…, Return full method signatures and docs for any live twin/bridge in `Actor[...]`… (+28 more)

### Community 21 - "ReverseProxyTwin"
Cohesion: 0.07
Nodes (45): IPv4Address, IPv6Address, Digital Twin (`Actor[#Proxy]`) enabling Bilby to inspect and manage the…, One-line operational summary of the Bilby Reverse Proxy., Detailed proxy status, active mode, network URLs, CIDRs, and auth gate., Return ready-to-open WLAN and Tailscale Studio & Benchmark URLs (including…, Set reverse proxy access mode: `lan`, `tailscale_only`, `local_only`, or…, Enable or disable the passcode / 1-tap magic-link cookie gate (`true` /… (+37 more)

### Community 22 - "BlockClosure"
Cohesion: 0.06
Nodes (28): ActorChannelClosedError, ActorTaskCancelledError, ActorTaskError, ActorTaskTimeoutError, RuntimeError, Base class for ActorII concurrency errors., Raised when awaiting a task / fan-out exceeds its timeout., Raised when awaiting a cancelled task. (+20 more)

### Community 23 - "BilbyTelegramGateway"
Cohesion: 0.07
Nodes (31): get_thinking_mode(), Resolve active thinking mode (`off`, `auto`, `medium`, or `high`) from…, Update active thinking mode in process environment and return normalized mode…, set_thinking_mode(), get_harness_knob(), Resolve an active int/float harness hyperparameter with bounds clamping., BilbyTelegramGateway, main() (+23 more)

### Community 24 - "register_stdlib_extensions"
Cohesion: 0.09
Nodes (29): actor_to_py(), ActorModule, block_ensure(), block_on_do(), _call_block_n(), _check_regex_bounds(), collection_sort_items(), _is_truthy() (+21 more)

### Community 25 - "ASPSolverBridge"
Cohesion: 0.07
Nodes (36): ASPSolverBridge, _clamp_max_models(), _clamp_timeout(), _instrument_constraints(), _parse_atom_symbol(), Any, Declarative Constraint & Answer Set Programming Solver Bridge…, Return concise self-documentation of `Actor[#Solver]` (`ASPSolverBridge`). (+28 more)

### Community 26 - "AnsibleOpsBridge"
Cohesion: 0.07
Nodes (36): AnsibleOpsBridge, _is_protected_service(), _norm_service(), Any, Path, Guarded Ansible Host Abstraction Bridge (`Actor[#Ops]`,…, OS-agnostic, Ring-0 guarded host operations & Ansible bridge (`Actor[#Ops]`)., List managed hosts in Bilby's Ansible inventory along with roles and… (+28 more)

### Community 27 - "Interval"
Cohesion: 0.04
Nodes (28): Interval, Any, Authentic 1993 Interval 'in' test. Source: INTERVAL.CLS:95, Evaluate aBlock over each element. Returns the last number evaluated or self., Evaluate aBlock over each element and return collected elements., Convert interval to Array., Authentic 1993 Whitewater Actor Interval collection. Represents an arithmetic…, Species of Interval is Array. (+20 more)

### Community 28 - "Rect"
Cohesion: 0.07
Nodes (9): setter, Authentic 1993 Actor Rect (rectangle) class. Defined by origin (left, top) and…, Test if (x, y) point lies within the rectangle., Rect, Tests WindowsObject, Window, Dialog, Control, Button, TextField, Checkbox., TestGUIHierarchy, Adversarial stress tests for Rect geometry., Negative / inverted coordinates (left > right, top > bottom). (+1 more)

### Community 29 - "GreenboneTwin"
Cohesion: 0.07
Nodes (24): GreenboneTwin, Return 1-line Greenbone GMP readiness, feed sync status, config count, and scan…, Return sync status and version of each Greenbone feed (`NVT`, `SCAP`, `CERT`,…, List available Greenbone scan & policy configurations with UUID, usage_type,…, List available Greenbone port lists with UUID and total/TCP/UDP port counts., List registered Greenbone scanners with UUID, type, and socket/host., List configured Greenbone scan targets with UUID, hosts, port list, and…, List all Greenbone scan tasks with UUID, status, progress %, target, config,… (+16 more)

### Community 30 - "ActorTUISession"
Cohesion: 0.10
Nodes (18): Return a clean 1-line human summary of an Actor 4.1 expression (e.g.…, summarize_actor_action_brief(), _actor_str_lit(), ActorTUISession, _configure_readline(), _looks_like_actor_code(), main(), Any (+10 more)

### Community 31 - "WaylandDisplay"
Cohesion: 0.04
Nodes (35): create_driver(), Manages a Wayland display connection using pywayland. In headless/test mode,…, # NOTE: pywayland is a client library that connects to an existing Wayland, Create a new Wayland surface for rendering. Args: width: Surface width in…, Create a display driver for the given mode. Args: mode: "wayland", "websocket",…, WaylandDisplay, B16.1: Set and verify pixels at all four bounding corners of Wayland surface., B16.2: Set pixel out of bounds does not raise IndexError. (+27 more)

### Community 32 - "NetTransportBridge"
Cohesion: 0.05
Nodes (33): ParseResult, Request, NetTransportBridge, _parse_jpeg_dimensions(), Block SSRF against loopback, link-local, private RFC1918, Docker host-gateway,…, Validate URLs for active protocol conformance probes (`probeHttp`,…, Extract `(width, height)` from a baseline or progressive JPEG (`SOF0`..`SOF3`)…, Low-level HTTP/HTML/MCP transport driver exposed at `Actor[#Net]` for the 1993… (+25 more)

### Community 33 - "compile_to_bytecode"
Cohesion: 0.02
Nodes (71): compile_to_bytecode(), Compile an AST into bytecode for the ActorVM. Returns (instructions, constants,…, Tests compilation of methods, parameter binding, and local slots., Slot 0 is self, parameters are 1..N, declared locals are N+1..M., Methods without an explicit ^ return self (LOAD_LOCAL 0, RETURN_VALUE 0)., A bare caret return (^;) explicitly returns self., Explicit ^expr returns the evaluated expression., Method with completely empty body safely returns self. (+63 more)

### Community 34 - "ActorIndexedCollection"
Cohesion: 0.05
Nodes (24): ActorIndexedCollection, list, Abstract formal superclass for 0-based indexed collections. Source:…, Return element at 0-based index. Raises IndexError if out of bounds. Source:…, Store val at 0-based index. Raises IndexError if out of bounds., Authentic 1993 Actor indexing write: put(coll, val, index). Source:…, Fill elements with anObject. If count specified, fill up to count elements., Return new collection with elements from begIdx to endIdx - 1 inclusive. (+16 more)

### Community 35 - "test_leaps12_integration.py"
Cohesion: 0.05
Nodes (36): harness_env(), fixture, Leaps 1 & 2 Integration Tests (`tests/test_leaps12_integration.py`). Verifies…, Test live recommendMode dispatch via Actor VM., Test live simulateBranches dispatch leaving live VM state 100% untouched., Test live recordDeadEnd and recallDeadEnds via Actor VM., Test live compressEpisodes dispatch via Actor VM., Test live proveEquivalence dispatch for equivalent & non-equivalent expressions. (+28 more)

### Community 36 - "Any"
Cohesion: 0.07
Nodes (27): _active_vm(), ActorThreadPoolTwin, _make_array(), Any, spawn(Actor[#Threads], receiver, #selector, argsArray[, gasLimit])!! -> Future, spawnChunk(Actor[#Threads], "expr!!", gasLimit)!! -> Future (isolated stack +…, spawnBlock(Actor[#Threads], {using(x) ...}, argsArray[, gasLimit])!! -> Future, parallelAll(Actor[#Threads], #("a!!" "b!!"), timeoutMs)!! -> Array (input order) (+19 more)

### Community 37 - "Agent"
Cohesion: 0.08
Nodes (15): Agent, _norm_key(), Any, Store a semantic fact or object reference in the Agent's persistent Dictionary., Retrieve a value from the Agent's semantic memory by key or Symbol., Remove a key from the Agent's semantic memory., Clear episodic conversation history., Register an ActorObject, BlockClosure, or callable tool under `tool_name`. (+7 more)

### Community 38 - "knobs.py"
Cohesion: 0.09
Nodes (36): CaptureFixture, KnobNumber, _coerce_and_clamp(), get_all_effective_knobs(), HarnessKnobProfile, load_active_profile_knobs(), Any, Path (+28 more)

### Community 39 - "concurrency.py"
Cohesion: 0.20
Nodes (11): _as_list(), ActorII Opt-In Multithreaded Concurrency Primitives…, Unwrap an `ActorBridgeObject` handle back to its Python target., Concurrently evaluate a BlockClosure (or Python callable)., Spawn a polymorphic task spec. - `str` -> Actor chunk - `BlockClosure` /…, Run all tasks concurrently; results in input order; first error (in order) re-…, Like `parallel_all` but never raises: each entry is `[status, value, error]`., Apply `selector(receiver, item)` (or a block / `selector(item)` when receiver… (+3 more)

### Community 40 - "ActorInheritanceHierarchy"
Cohesion: 0.05
Nodes (29): format_inspection_for_prompt(), _get_class_lineage(), inspect_actor_object(), Any, ActorII AI + OOP Bridge: JIT Method Synthesis & Local Valkyrie LLM Integration.…, Synthesize a valid 1993 Actor `Def` method deterministically from live object…, Construct the user prompt with full live object/class introspection., Return a structured dictionary describing any live Actor object or class. (+21 more)

### Community 41 - "bootstrap_agent_harness"
Cohesion: 0.03
Nodes (60): bootstrap_agent_harness(), Trim Step-1 hydrated Neo4j engram/episode context cleanly at line boundaries., Cap Step-1 hydrated Neo4j engram/episode context cleanly at line boundaries to…, Load `agent_harness.act` into `vm` and instantiate `Actor[#Harness]` /…, _trim_engram_context(), Comprehensive Verification & Regression Suite for Actor 5.0 Modernization…, test_wave1_lexer_precedence_chunks_super_and_cow_rollback(), test_wave2_uniform_types_combinators_streams_and_codecs() (+52 more)

### Community 42 - "actor_command"
Cohesion: 0.07
Nodes (24): actor_command(), Decorator marking a Python method as a Tier 2 Side-Effecting Actor command., is_telegram_topic_thread_error(), is_transient_telegram_api_error(), Return True when a Telegram Bot API response failed due to a retryable network,…, Return True ONLY when Telegram explicitly rejects `message_thread_id`…, Telegram Bot API Digital Twin exposed at `Actor[#Telegram]`., Return earliest `due_epoch` among pending scheduled follow-ups, or None. (+16 more)

### Community 43 - "test_self_evolution_benchmark.py"
Cohesion: 0.09
Nodes (36): Run one spec (by id or object) in an isolated sandbox and return the result…, run_self_evolution_spec(), _dbl(), _load_cli(), mini_spec(), parametrize, Path, skipif (+28 more)

### Community 44 - "PantryGraphTwin"
Cohesion: 0.24
Nodes (6): PantryGraphTwin, Read-only Neo4j recipe & ingredient digital twin exposed at `Actor[#Pantry]`., Return total number of `:Recipe` nodes in Neo4j., Return comma-separated titles of up to `limit` `:Recipe` nodes in Neo4j., Find `:Recipe` nodes in Neo4j linked to an `:Ingredient` matching `ingredient`., test_pantry_graph_twin_surfaces_neo4j_errors()

### Community 45 - "telemetry.py"
Cohesion: 0.05
Nodes (44): convert_markdown_tables_for_mobile(), _cross_process_log_lock(), DualChannelLogger, format_last_turn_trace(), is_test_environment(), markdown_to_telegram_html(), _parse_pipe_row(), Any (+36 more)

### Community 46 - "ActorFuture"
Cohesion: 0.07
Nodes (16): ActorFuture, BaseException, Handle to a task running (or queued) on a `TaskPool`., Return the task value, re-raising its failure (or timeout / cancellation)., Cancel a queued task, or cooperatively abort a running Actor task (gas → 0)., await(fut, timeoutMs)!! — block for the value; re-raises task errors / timeout., awaitOr(fut, timeoutMs, default)!! — value, or `default` on…, isDone(fut)!! — true once completed, failed or cancelled. (+8 more)

### Community 47 - "ActorWorkspace"
Cohesion: 0.03
Nodes (50): Execute the task body if not already claimed (by a worker or an inline helper)., GUI Window, Button, Checkbox, TextField and compiled action handlers survive., Button inside Window routes action to window.action_handlers mapping., Clicking standard OK and Cancel buttons closes Dialog with appropriate code., Checkbox toggles between #checked and #unChecked states on successive clicks., Checkbox inside Window dispatches checked and unChecked action events to parent., Custom widget selector invokes matching widget method with arguments., Stress-test unhandled widget IDs, missing IDs, None, and numeric ID lookup. (+42 more)

### Community 48 - "Any"
Cohesion: 0.17
Nodes (20): check_invariants(), make_live_provider(), _method_sig(), normalize_value(), _pass_count(), Any, _rate(), Convert VM values into JSON-comparable Python values. (+12 more)

### Community 49 - "telegram_gateway.py"
Cohesion: 0.09
Nodes (25): classify_guardrail_strike(), format_friction_summary_markdown(), FrictionLedger, _percentile(), Any, Path, Passive Production Friction & Latency Telemetry Ledger…, Thread-safe, bounded, emit-redacted production friction & latency JSONL logger. (+17 more)

### Community 50 - "harness/__init__.py"
Cohesion: 0.04
Nodes (58): actor_bridge(), Capability-Gated Python-to-Actor FFI Bridge (`actorii.bridge`). Allows any…, Class decorator that prepares a Python class for registration in ActorII., Neo4j-Backed 1993 Actor Grammar & Self-Learning Remediation Graph…, _atomic_write_text(), HostWorkspaceBridge, Path, setter (+50 more)

### Community 51 - "test_conversational_polish.py"
Cohesion: 0.09
Nodes (35): MonkeyPatch, Path, Comprehensive test suite for ActorII & Bilby Conversational Polish (Phases…, Verify transient retry, forum topic preservation, guaranteed status footer,…, Long fenced code blocks stay balanced across chunks, and HTTP 400 parse errors…, Multi-step turns must produce strictly append-only message prefixes so…, Parroted prose on Step 2+ is rejected once with `DuplicateReplyError`, and…, Verify lockdown instructions, `ACTORII_DISABLE_DEMO_TWINS=1`,… (+27 more)

### Community 52 - "WebSocketSurface"
Cohesion: 0.09
Nodes (10): Tests `ThermometerUI` / `ThermometerWindow` child controls, Wayland/WebSocket…, test_websocket_driver_resize(), create_surface(), setter, Concrete WebSocket display driver for ActorII supporting multi-client broadcast., HTML5 canvas surface driven via WebSocket commands (sparse pixel store)., _run_sieve(), _solve_n_queens() (+2 more)

### Community 53 - "ConsolidatorBridge"
Cohesion: 0.11
Nodes (14): ConsolidatorBridge, Wake-Sleep Neocortical Library Compression & Reflex Compilation Bridge., Concise self-documentation and Actor 4.1 examples for `Actor[#Consolidator]`., consolidator(), fixture, MonkeyPatch, parametrize, Unit tests for `ConsolidatorBridge` (`actorii.harness.wake_sleep`). (+6 more)

### Community 54 - "actor_query"
Cohesion: 0.04
Nodes (30): actor_query(), Decorator marking a Python method or `@property` as a Tier 0 Read-Only Actor…, CodecBridge, Ring-0 Tier-0 data format, binary, hash, and regex codecs (`Actor[#Codecs]`)., Return the number of files currently staged in the Copy-on-Write shadow VFS., Read-only host GPU & local service telemetry twin exposed at `Actor[#Valkyrie]`., Return formatted GPU VRAM, utilization, and temperature status., Return integer MiB of GPU VRAM currently in use. (+22 more)

### Community 55 - "TestEmpiricalNestedClosures"
Cohesion: 0.04
Nodes (29): parametrize, Stress tests deeply nested closures (3+ levels) with Cell mutation., 3 levels of nested closures mutate shared outer variable via Cell., Variables defined at distinct lexical levels are captured and modified…, Triple nested do loop iterates 3 * 3 * 3 = 27 times mutating cell., Quadruple nested do loop iterates 2 * 2 * 2 * 2 = 16 times., Stress tests call stack depth up to depth 80 and verifies memory neutrality., Sibling closures created in the same frame share the identical Cell. (+21 more)

### Community 56 - "test_engine_switch.py"
Cohesion: 0.29
Nodes (6): Path, Unit tests for Bilby `:8080` dual-engine switching, `reasoning_budget_tokens`,…, test_methods_of_exposes_string_primitives_and_bridge_singletons_and_evolve_blocks_def_only_validation(), test_switch_engine_sandbox_and_whitelist_guards(), test_telegram_new_and_unknown_slash_typo_guard(), test_thinking_request_uses_reasoning_budget_and_stitches_truncated_complete()

### Community 57 - "WaylandSurface"
Cohesion: 0.08
Nodes (18): main(), Render a button widget on the Wayland surface. Draws a blue border with light…, Render a checkbox widget on the Wayland surface. Draws a 30x30 square frame; a…, Render a text field label on the Wayland surface., render_button(), render_checkbox(), render_textfield(), setter (+10 more)

### Community 58 - "ActorBridgeObject"
Cohesion: 0.09
Nodes (26): ActorBridgeObject, BridgeAuditEntry, BridgeMemberSpec, expose_python_object(), _infer_callable_arity(), _infer_callable_arity_bounds(), introspect_bridge_specs(), Any (+18 more)

### Community 59 - "ActorDictionary"
Cohesion: 0.08
Nodes (14): dict, ActorDictionary, Any, Check if key exists in dictionary., Return list of values., Remove entry with given key. Returns the removed value or None. Source:…, Lookup element by key, returning `default` if absent., Authentic 1993 Actor global dictionary. Contains all top-level symbols,… (+6 more)

### Community 60 - "_split_code_and_complete"
Cohesion: 0.08
Nodes (31): _clean_complete_summary(), _is_likely_actor_code(), _is_premature_action_promise_complete(), _is_premature_combined_complete(), _is_proven_actor_code_line(), _is_synthetic_api_error_json(), Detect `COMPLETE:` / prose replies that end by narrating an unexecuted next…, Detect when an LLM attaches a per-step `COMPLETE:` note to an unseen… (+23 more)

### Community 61 - "websocket_server.py"
Cohesion: 0.14
Nodes (21): _build_mobile_thermometer_page(), get_shared_workspace(), handler(), _has_csrf_proof_header(), _http_response(), _is_request_authorized(), _is_request_origin_allowed(), main() (+13 more)

### Community 62 - "reference_sieve"
Cohesion: 0.07
Nodes (16): Authoritative reference implementation of Eratosthenes sieve from SIEVE.ACT., B9.1: Sieve benchmark with limit 0 produces 0 primes., B9.2: Sieve benchmark with limit 1 produces 0 primes., B9.3: Sieve benchmark with limit 2 produces exactly 1 prime (2)., B9.4: Sieve benchmark with limit 3 produces exactly 2 primes (2, 3)., B9.5: Sieve benchmark with limit 1000 produces exactly 168 primes., B10.1: Early-bound sieve with limit 0 produces 0 primes., B10.2: Early-bound sieve with limit 2 produces 1 prime. (+8 more)

### Community 63 - "LocalCoderBridge"
Cohesion: 0.10
Nodes (17): LocalCoderBridge, Any, Review code for bugs, edge cases, syntax errors, and concrete fixes (0 MB VRAM)., Deep root-cause debugging for a failing script or runtime symptom (uses Cascade…, Draft clean, formatted code or a surgical patch for a concrete coding goal (0…, General local CPU coding/architecture second opinion (offline alternative to…, Check live availability of the primary (:8083) and fallback (:11434) CPU coder…, Self-documentation for Bilby's lazy twin discovery. (+9 more)

### Community 64 - "VMReflectionBridge"
Cohesion: 0.20
Nodes (11): classify_class_ring(), _norm_sym(), Any, Return the protection ring (`0`, `1`, or `2`) of `class_symbol`., Return an Actor `Array` of method selector strings defined on `class_symbol`…, Return the stored `.act` source chunk, builtin signature, or bridge docstring…, Return the ordered Actor `Array` of declared instance variable names for…, Return Ring 0 (Protected Kernel), Ring 1 (Harness/Bridge), or Ring 2… (+3 more)

### Community 65 - "PDFDocumentTwin"
Cohesion: 0.06
Nodes (26): _enforce_safe_read_path(), PDFDocumentTwin, Path, Bind an atomic JSON persistence path for scheduled follow-up status checks and…, Atomically write a verified media frame into `/tmp/actorii_media/` (`0600`) for…, Read a local non-restricted text/markdown documentation file…, Read-only PDF Document & URL Reader Twin exposed at `Actor[#PDF]`. Safely…, Return status of `Actor[#PDF]` and list cached PDF files in… (+18 more)

### Community 66 - "self_evolution_bench.py"
Cohesion: 0.12
Nodes (9): Run the scripted self-evolution benchmark suite in an isolated sandbox and…, list_self_evolution_suites(), LiveLLMError, RuntimeError, Bilby Self-Evolution Loop Benchmark & Deterministic Evolution Runner…, Human-readable catalogue of built-in specs (for `selfEvoSuites(Actor[#Bench])`)., render_markdown(), _scoped_env() (+1 more)

### Community 67 - "extract_actor_action"
Cohesion: 0.11
Nodes (24): extract_actor_action(), _is_incomplete_thought_prose(), Extract clean 1993 Actor code or a `COMPLETE:` directive from an LLM response., Detect mid-turn thinking-out-loud prose (e.g. 'Checking what primitives exist:'…, Extract clean Actor bytecode or a `COMPLETE:` directive from raw LLM output., test_incomplete_thought_prose_detector_catches_dangling_colon_and_narration(), parametrize, Unit tests for premature `COMPLETE:` action-promise rejection in AgentHarness. (+16 more)

### Community 68 - "ActorMemoryGraph"
Cohesion: 0.11
Nodes (11): ActorMemoryGraph, Return a multi-level OOP class hierarchy tree of all foundational & Neo4j…, Deterministic manual parser & chunker (guarantees zero-loss extraction even if…, Distill raw web/PDF manual text into structured Product Knowledge JSON via…, Persist dual-mode `:Product` structured graph + `:8084` vector-embedded…, Explicitly query learned `:Product` knowledge graph + `:8084` embedded manual…, List all `:Product` entries learned in the current Neo4j namespace., Neo4j-backed graph query & executable `:ActorEngram` persistence bridge… (+3 more)

### Community 69 - "test_agentbeats_purple_agent.py"
Cohesion: 0.10
Nodes (16): _http_json(), _isolate_actorii_env(), Any, fixture, MonkeyPatch, Offline unit & A2A conformance tests for Bilby's AgentBeats purple-agent…, Prevent `BilbyPurpleRuntime._configure_llm_env_locked()` from leaking env vars…, test_llm_client_transient_retry_and_sse_streaming() (+8 more)

### Community 70 - "TestActor41VMSecurity"
Cohesion: 0.11
Nodes (7): _locked_vm(), MonkeyPatch, Path, Security Audit Regression Test Suite (2026-11-30 Independent Multi-Model…, TestActor41VMSecurity, TestHarnessAndSurfaceSecurity, TestWave3DefenseInDepth

### Community 71 - "Dictionary"
Cohesion: 0.06
Nodes (18): Dictionary, Number of active associations (tally). Source: KEYEDCOL.CLS:78, True if dictionary has 0 elements., Authentic 1993 Whitewater Actor Dictionary (KeyedCollection). Associative key-…, Stress tests and edge cases for Dictionary and ActorDictionary., Colliding keys like 'key', '#key', Symbol('key'), Symbol('#key') must map to…, do must iterate over values; keysDo must iterate over keys; assocsDo over [k,…, Insert 5,000 key-value pairs, read all back, delete half, verify remainder. (+10 more)

### Community 72 - "ActorBenchSuite"
Cohesion: 0.12
Nodes (15): ActorBenchSuite, _norm_id(), Any, In-image benchmark harness exposed at `Actor[#Bench]`., List all 5 benchmark tasks and their categories., Return in-VM ActorII Benchmark Kata & Self-Evolution diagnostic status., Alias for `scoreboard(Actor[#Bench])`., Return a concise summary of both official ActorII benchmarks and the 5 in-image… (+7 more)

### Community 73 - "ActorGrammarGraph"
Cohesion: 0.11
Nodes (14): ActorGrammarGraph, Any, Neo4j-backed 1993 Actor syntax, primitive & error-remediation knowledge graph…, Idempotently seed `:ActorSyntaxConstruct`, `:ActorPrimitive`, and…, Return live counts of 1993 Actor grammar nodes & learned fixes in Neo4j., Query Neo4j for a specific 1993 Actor syntax construct or keyword., Return a goal-invariant, compact 1993 Actor 4.1 syntax core so `sys_msg` stays…, Return extended grammar/primitive reference ONLY when `task_text` requires… (+6 more)

### Community 74 - "_eval_block"
Cohesion: 0.09
Nodes (12): _eval_block(), Evaluate either an Actor BlockClosure or a Python callable with item., Authentic 1993 Actor order: put(self, anElement, aKey). Source:…, Authentic 1993 Actor order: add(self, aKey, anElement). Source:…, Evaluate aBlock over the VALUES of the dictionary. Authentic 1993 Whitewater…, Evaluate aBlock over the KEYS of the dictionary. Source: DICTIONA.CLS:145 Def…, Evaluate aBlock over each key-value pair [key, value]. Source: DICTIONA.CLS:177…, Evaluate 2-arg `aBlock(key, value)` over each association. (+4 more)

### Community 75 - "_engine_mode_file_path"
Cohesion: 0.50
Nodes (4): _engine_mode_file_path(), _maybe_sync_engine_thinking_mode(), Sync `ACTORII_THINKING_MODE` when host `bilby-engine` writes `engine_mode.json`…, Return host `~/.actorii/engine_mode.json` path when not inside strict/container…

### Community 76 - "ValkyrieLLMClient"
Cohesion: 0.11
Nodes (15): _is_local_llamacpp_or_vllm(), Exception, Synthesize a `CompiledMethod` for `class_name>>selector`, attach it to the…, Return True when `url` targets a local llama.cpp or vLLM OpenAI-compatible…, Client for local `valkyrie` LLM endpoints (:8080, :8082, :11434) or custom…, Return the most recent call stats for the current thread (or client fallback)., Return True for transient gateway/rate-limit/connection-drop errors worth…, Compute bounded exponential backoff (honoring numeric `Retry-After` when… (+7 more)

### Community 77 - "test_bilby_security_hardening.py"
Cohesion: 0.12
Nodes (23): load_harness_system_prompt(), Build the active harness system prompt, appending an optional local host…, MonkeyPatch, Path, Dedicated security & containment hardening tests for Bilby (`Actor[#Bilby]` /…, Verify the destructive command patterns (2026-10-18 Bilby remediation…, Verify `evolveHarness` works on Ring 1 cognitive hooks during…, Verify `BilbyTelegramGateway` enforces fail-closed auth, `/controls`, and… (+15 more)

### Community 78 - ".saveEngram"
Cohesion: 0.11
Nodes (20): _compute_engram_source_sha256(), _extract_class_hierarchy_info(), _extract_engram_metadata(), _norm_sym(), Hydrate a saved `:ActorEngram` (and any transitive `:SUBCLASS_OF` /…, File-out an already-compiled live `ActorClass` from `self.vm.hierarchy` into…, Compile & verify a 1993 Actor 4.1 class/object in the VM and persist it as a…, Restore the most recent `:ActorEngramVersion` for `name` in Neo4j and re-… (+12 more)

### Community 79 - "PortableMemoryPack"
Cohesion: 0.14
Nodes (16): load_portable_memory_pack(), PortableMemoryPack, Any, Portable, strictly sanitized, read-only cognitive memory pack for…, Load and cache a validated read-only `PortableMemoryPack` from disk, or return…, Return a list of privacy violations found in `pack_data` (empty list ==…, In-memory read-only retriever over a sanitized JSON cognitive memory snapshot., _stem_set() (+8 more)

### Community 80 - "TestLivePhysicalTP358WHardware"
Cohesion: 0.50
Nodes (3): skipif, Live BLE hardware test against 00:11:22:33:44:55 (`TP358S (Demo)`) on valkyrie., TestLivePhysicalTP358WHardware

### Community 81 - ".complete"
Cohesion: 0.12
Nodes (9): setter, _append_collection(), _is_harness_method_overridden(), Estimate token count for a prompt string or message collection (Tier 0…, Invoke the active LLM directly from Actor bytecode (`complete(Actor[#LLM],…, Return a structured 4-Tier Capability vs. Containment Matrix and live…, Spawn an isolated Copy-on-Write child `AgentHarness` to execute `sub_goal`…, Append `item` to either an `ActorOrderedCollection` (`.add`) or Python `list`… (+1 more)

### Community 82 - "Any"
Cohesion: 0.12
Nodes (19): _extract_actions_from_episode_content(), _extract_episode_traces(), _from_actor_value(), _norm_sym(), Any, Unwrap Actor `Dictionary` / `ActorArray` / `Symbol` into Python builtins., Return an isolated, zero-bridge pure-compute `ActorVM` for Reflex…, Run a best-effort Cypher query over Neo4j HTTP transactional endpoint. (+11 more)

### Community 83 - "callable"
Cohesion: 0.19
Nodes (7): callable, Get an instance field value., Check if this class defines a method., Get a method from the class definition., Resolve a method through the inheritance chain (O(1) epoch-cached, cycle-safe)., Check if object responds to a message/method (cycle-safe)., Retrieve a method by name (message passing), honoring live class hot-updates…

### Community 84 - "wake_sleep.py"
Cohesion: 0.20
Nodes (17): SExpr, _anti_unify(), _collect_subtrees(), _extract_template_params(), _matches_template(), _parse_sexpr_str(), _python_anti_unify_compress(), Wake-Sleep Neocortical Library Compression & Production Compilation… (+9 more)

### Community 86 - "ActorChannel"
Cohesion: 0.09
Nodes (10): ActorChannel, Block until done (help-run inline when awaited from a saturated worker)., Bounded, closable, thread-safe FIFO mailbox for message passing between tasks.…, send(ch, value[, timeoutMs])!! — enqueue (blocks while full); false on timeout., receive(ch, timeoutMs)!! — dequeue next value; nil on timeout or closed+drained., receiveStatus(ch[, timeoutMs])!! -> Dictionary(#status:…, tryReceiveStatus(ch)!! -> non-blocking Dictionary(#status:…, size(ch)!! — number of buffered messages. (+2 more)

### Community 87 - "WaylandDriver"
Cohesion: 0.11
Nodes (11): Present the Wayland buffer to the display compositor. Commits the surface,…, Post an event to the Wayland surface. In headless mode, just records the event…, Concrete Wayland display driver for ActorII. Translates ActorII drawing…, Get the underlying surface., Present the rendered buffer to the Wayland compositor., Handle surface resize via Wayland driver., Process Wayland input events. Maps: - key events → ActorII keyboard messages -…, Clear the Wayland surface to the given color. (+3 more)

### Community 88 - "_ENode"
Cohesion: 0.18
Nodes (14): _canonicalize_enode(), _ENode, _enode_to_egglog(), _enode_to_str(), _parse_expr(), _prove_with_egglog(), Minimal pure-Python union-find E-Graph fallback for equational proofs., Prove equivalence of two `_ENode` trees using bounded `egglog` e-graph… (+6 more)

### Community 89 - "TaskPool"
Cohesion: 0.09
Nodes (9): _norm_selector(), Bounded worker pool executing Actor work in isolated execution fibers. Not…, Stop accepting work; cancel queued tasks and abort running Actor code., Submit a Python callable that runs inside a fresh VM fiber on a worker thread., Concurrently send `selector` to `receiver` with `args`., Concurrently evaluate an Actor 4.1 chunk with an isolated stack + gas budget., TaskPool, TestFutures (+1 more)

### Community 90 - "MethodDefNode"
Cohesion: 0.09
Nodes (14): ClassDef, ClassDefNode, MethodDef, MethodDefNode, _parse_method(), _parse_tokens(), PrimDefNode, Represents a class definition in actor source. (+6 more)

### Community 91 - "AtomicCounter"
Cohesion: 0.12
Nodes (8): AtomicCounter, Lock-protected integer cell (race-free counters for parallel tasks)., add(c, delta)!! — atomically add, returning the new value., increment(c)!! — atomically +1, returning the new value., decrement(c)!! — atomically -1, returning the new value., set(c, v)!! — store v, returning the previous value., compareAndSet(c, expected, new)!! — CAS; true if swapped., F5.5: Verify block closure properly captures outer variable state.

### Community 92 - "ActorFileOutManager"
Cohesion: 0.15
Nodes (13): ActorFileOutManager, _escape_actor_string(), _format_actor_literal(), _format_symbol_literal(), Any, Path, Write `<output_dir>/<class_name>.act` atomically and return its path., Escape a Python string for safe single-line 1993 Actor double-quoted string… (+5 more)

### Community 93 - "test_analogy_engine.py"
Cohesion: 0.14
Nodes (18): _actor_to_py_value(), Convert Actor `Dictionary`, `ActorArray`, or `Symbol` objects into Python…, Unit tests for the MAC/FAC Structural Analogy Engine (`AnalogyEngineBridge`)., Unmapped base relations with mapped endpoints project concrete target…, Gentner's Systematicity Principle: a 3-edge connected causal chain outranks 3…, When Neo4j is unreachable, registration falls back cleanly to the local…, Verify Cypher write statements and Neo4j-backed `findAnalogies` retrieval via…, Verify `describe()` self-documentation and capability tiers via… (+10 more)

### Community 94 - "TestWorkspaceServerHardening"
Cohesion: 0.17
Nodes (7): Adversarial tests for ActorWorkspace expression eval, widget resolution, and…, Verify _eval_source delegates to eval_chunk and returns statement expression…, Verify _eval_source accurately evaluates benchmark code., Verify _resolve_widget resolves widgets across all valid scopes., Verify ui_event returns handled: False with error for nonexistent widgets., Verify inspect_object returns instance_methods, class_methods, and combined…, TestWorkspaceServerHardening

### Community 95 - "TestWaylandDisplayHardening"
Cohesion: 0.20
Nodes (6): Verify boundary inputs (zero, negative) are clamped to at least 1x1., Verify WaylandDriver.resize cleanly delegates to WaylandSurface.resize., Adversarial tests for WaylandSurface.resize and WaylandDriver.resize., Verify that WaylandSurface.resize reallocates the buffer correctly., Verify that resize preserves existing pixel contents in overlapping regions., TestWaylandDisplayHardening

### Community 96 - "test_sparring_gym.py"
Cohesion: 0.15
Nodes (13): Path, Unit tests for Bilby's local RL Film-Study & Algorithmic Sparring Gym. Zero LLM…, _render_c4_obs(), _render_ttt_obs(), test_minimax_ttt_blocks_immediate_opponent_win(), test_minimax_ttt_is_unbeatable_in_self_play(), test_minimax_ttt_takes_center_on_empty_board(), test_minimax_ttt_takes_immediate_win() (+5 more)

### Community 97 - "active_planner.py"
Cohesion: 0.24
Nodes (16): ndarray, _binary_belief_from_uncertainty(), _build_action_matrices(), _compute_efe_single_numpy(), _compute_efe_single_pymdp(), _normalize_columns(), _normalize_prob_vector(), _normalized_entropy() (+8 more)

### Community 98 - "definitional_chunks"
Cohesion: 0.29
Nodes (6): definitional_chunks(), Split Actor source into `!!` terminated chunks (string/comment aware)., Keep only class/method definition chunks (`inherit`, `now`, `Def`) - never…, Snapshot accepted evolved classes canonically via `ActorFileOutManager`…, split_chunks(), test_definitional_chunks_drop_probes_and_side_effects()

### Community 99 - "TestOpcodeSetExtensions"
Cohesion: 0.11
Nodes (10): Indexing opcodes GET_INDEX and SET_INDEX., Relational comparisons and stack duplication opcodes., Control flow jump additions., Closure, return, early-binding, and primitive opcodes., Opcode values contain their mnemonic in str() for test assertions., Verifies that all M2 opcodes and aliases are defined correctly., All 25 baseline opcodes retain their exact numeric values., Variable store and load opcodes have expected non-colliding values. (+2 more)

### Community 100 - "NonLocalReturn"
Cohesion: 0.06
Nodes (21): NonLocalReturn, Exception, Exception used to unwind Python and VM activation frames during non-local block…, Milestone M6 White-Box Adversarial Coverage Hardening Test Suite. Verifies…, Adversarial tests for ActorCollection safe protocols and ActorSet., Verify that ActorCollection direct instantiation supports len() and size()…, Verify Set uniqueness, add, remove, and membership testing., Verify Set iteration, do() block execution, and copy. (+13 more)

### Community 101 - "PermissionError"
Cohesion: 0.11
Nodes (12): PermissionError, Hard-block tampering with internal kernel/memory labels, unscoped/label-less…, Delete all `:ActorEngram`, `:ActorEngramVersion`, and `:ActorGraphDomain` nodes…, Delete all `:ActorEpisode` nodes in the active namespace., Replace string literals and comments with spaces so keyword/label scanners…, Strip comments/string literals AND unwrap backtick-escaped identifiers (e.g. ``…, Delete all `:Product` knowledge nodes and attached manual chunks in…, Return True when live host lockdown is active and the namespace is not an… (+4 more)

### Community 102 - "TestActorDigitalTwinAndCollaborators"
Cohesion: 0.29
Nodes (4): Tests the 1993 Actor Digital Twin program (`examples/tp358w_digital_twin.act`)., Tests synthesizing a new method onto ThermoProTwin and saving/restoring `.img`., Tests WebSocket `render_thermometer` and interactive `ui_event` unit toggle on…, TestActorDigitalTwinAndCollaborators

### Community 103 - "test_active_planner.py"
Cohesion: 0.15
Nodes (16): _actor_to_py_value(), Recursively convert Actor Dictionary/Array/Symbol values to plain Python…, Unit tests for Leap #2 Active-Inference Counterfactual VM Tree Search…, Shadow simulation must pick verified winner, prune dead ends, and leave live VM…, Optional :11434 System-1 prior boosts score when reachable and degrades cleanly…, `:ActorDeadEnd` record/recall works offline, respects namespaces, and syncs to…, `ActivePlannerBridge` exposes cleanly to `ActorVM` and responds to `describe()`., High belief uncertainty favors epistemic probing; low uncertainty favors… (+8 more)

### Community 104 - "._run_cypher"
Cohesion: 0.15
Nodes (14): _actor_to_py_value(), _build_cypher_params(), Any, _py_to_actor_value(), Enforce strict read-only Cypher semantics on `cypherQuery` / `cypherQueryWith`., Run a read Cypher query and return a 0-based Actor `Array` of `Dictionary` rows., Run a parameterized read Cypher query (`$p1, $p2` or a `Dictionary`) and return…, Execute a mutating Cypher statement (`MERGE`, `CREATE`, `SET`, `DELETE`) in… (+6 more)

### Community 105 - ".dispatch"
Cohesion: 0.33
Nodes (3): Send a message to this object (method dispatch)., Execute the message on the receiver., B4.4: Dispatching event with ID outside any registered action selector.

### Community 106 - "TestVMClassLibraryAdversarialIntegration"
Cohesion: 0.17
Nodes (9): Empirically challenge class library operations compiled and run on ActorVM., ActorVM bytecode execution for Array instantiation, indexing, and fill., ActorVM bytecode execution for Dictionary symbol keys, string keys, and lookup., ActorVM executes Interval do block closures with positive and negative steps., ActorVM executes collect, select, and reject blocks., ActorVM authentic iteration semantics: do (values), keysDo (keys), assocsDo…, ActorVM OrderedCollection add, pop, first, last., ActorVM Interval reverse and asArray. (+1 more)

### Community 108 - "supports_authentic_grammar"
Cohesion: 0.50
Nodes (3): Detect if authentic 1993 Actor syntax parsing is active in the parser., F2.5: Verify tokenizer handles whitespace and line breaks around scoping…, supports_authentic_grammar()

### Community 109 - "ActivePlannerBridge"
Cohesion: 0.18
Nodes (8): ActivePlannerBridge, _dead_end_id(), _normalize_signature(), Return concise self-documentation and Actor 4.1 usage examples., Active-Inference Counterfactual VM Tree Search bridge (`Actor[#Planner]`, 0 MB…, Check whether a candidate code/action matches a known `:ActorDeadEnd`., Return the active namespace for `:ActorDeadEnd` storage and recall., Persist a counterfactual `:ActorDeadEnd` node in Neo4j (with in-memory…

### Community 111 - "memory_graph.py"
Cohesion: 0.10
Nodes (19): _compute_embedding(), _compute_embeddings_batch(), _cosine_similarity(), _embed_request_headers(), _extract_engram_graph_links(), Neo4j-Backed Computational Memory & Active Engram Subsystem (`Actor[#Memory]`).…, Batch-embed multiple strings in a single HTTP request with LRU caching; falls…, List all saved `:ActorEngram` computational memories in Neo4j along with their… (+11 more)

### Community 112 - "test_telegram_topic_isolation_and_engram_lockdown.py"
Cohesion: 0.17
Nodes (12): Path, Regression tests for: 1. `ActorMemoryGraph.saveEngram` under…, Verify `/context`, `/compact [N]`, `/clearscratch`, and `/new` operate strictly…, Verify `WHERE e.namespace = 'default' ... SET e.salience = ...` is allowed…, Verify `saveEngram` computes & passes `source_sha256` before hydration under…, Verify `recallEpisodes` ranks newer updates over older T1 turns and rewards…, Verify separate Telegram forum topics isolate `chatLog` & `scratchpad` and…, test_cypher_write_allows_episode_where_namespace_filter_while_blocking_set_tampering() (+4 more)

### Community 114 - "test_web_protocols.py"
Cohesion: 0.20
Nodes (15): _make_minimal_jpeg(), MonkeyPatch, Path, Real-socket conformance & Actor 4.1 OOP tests for `Actor[#Protocols]`,…, Verify `probeHttp`/`probeMjpeg` catch raw `[uint32 len][JPEG]` TCP sockets AND…, Build a syntactically valid baseline JFIF (`SOI` + `APP0` + `SOF0` + `EOI`)…, Verify `probeRtsp` (`OPTIONS`+`DESCRIBE` SDP + TX1 `level_idc=0` detection) and…, Verify `Actor[#Protocols]` compiles cleanly, exposes RTSP send/receive & MJPEG… (+7 more)

### Community 115 - "ActorMutex"
Cohesion: 0.15
Nodes (8): ActorMutex, _invoke_callable_inline(), Re-entrant mutex for synchronized updates of shared Actor state., lock(m[, timeoutMs])!! — acquire; false on timeout., tryLock(m)!! — non-blocking acquire., unlock(m)!! — release (only by the owning thread)., withLock(m, {...})!! — run a block (or callable) while holding the mutex., Invoke a BlockClosure / Python callable in the current fiber without unwrapping…

### Community 116 - "AnalogyEngineBridge"
Cohesion: 0.18
Nodes (7): AnalogyEngineBridge, _norm_sym(), Concise self-documentation of `Actor[#Analogy]` (`AnalogyEngineBridge`)., MAC/FAC Structural Analogy Engine bridge (`Actor[#Analogy]`, 0 MB VRAM)., Return the active namespace for causal graph storage and retrieval., Switch the active causal graph namespace., Store a named `:CausalEntity` graph in Neo4j (namespace-scoped) and local…

### Community 117 - "test_metacircular_self_mutation.py"
Cohesion: 0.14
Nodes (14): skipif, Tests for Milestone M15: True Metacircular Self-Mutable AgentHarness & Peer…, `evolve` blocks a broken self-patch in shadow mode, commits a valid self-patch,…, Verify `~/bin/ask-actorii` executes 1993 Actor bytecode and dumps harness…, Hot-patching `policyNote` and `transformAction` on `AgentHarness` alters `step`…, Verify `Actor[#Harness]` can use `evolve(Actor[#Harness], ...)` with live…, Hot-patching `buildStepPrompt` and calling `complete(Actor[#LLM], ...)` works…, Hot-patching `AgentHarness>>verifyOutcome` rejects an invalid result and… (+6 more)

### Community 118 - ".class_name"
Cohesion: 0.18
Nodes (6): Path, Return `(relevant_canonical_twins, include_oop_schema)` matched against `goal`., Return a goal-aware summary of live objects, relevant twin schemas, and a…, Statistically analyze an Actor code chunk and return its RiskTier or lint…, Guarded Ring 1 self-modification of `AgentHarness` (or subclass) with shadow…, Export a live class to `<fileout_dir>/<class_name>.act`.

### Community 119 - ".findAnalogies"
Cohesion: 0.19
Nodes (10): _normalize_graph_spec(), _py_to_actor_value(), MAC filter + FAC SME alignment across registered graphs (Neo4j + local…, Normalize graph input into canonical `(nodes, edges)` lists of dicts. Accepts:…, Normalize a relation label into a safe uppercase Cypher/SME identifier., Recursively convert Python dicts/lists/scalars into native Actor objects., MAC stage: extract compact structural signature & topological stats from…, FAC stage: run Gentner SME relational subgraph alignment & candidate inference… (+2 more)

### Community 120 - "hello"
Cohesion: 0.19
Nodes (11): hello(), Main module for Project ActorII., Return a greeting for the project., main(), Entry point for Project ActorII command-line usage., Run the ActorII main routine., Basic tests for Project ActorII., Test the hello function with a name. (+3 more)

### Community 122 - "extract_and_normalize_actor_method"
Cohesion: 0.19
Nodes (12): extract_and_normalize_actor_method(), _extract_def_chunk_balanced(), Extract a `Def name(...) { ... }!!` chunk with brace-depth tracking (ignoring…, Clean and normalize LLM output into a valid 1993 Actor `Def ... !!` chunk., Remove closed `<think>...</think>`, orphan `...</think>`, and truncated…, Remove <think>...</think> blocks and markdown code fences from raw code…, _strip_thinking_and_fences(), _strip_thinking_only() (+4 more)

### Community 123 - "analogy_engine.py"
Cohesion: 0.22
Nodes (12): _cosine_counter(), _edge_rel_match(), _edge_rel_monomorphic_match(), _mac_similarity(), _parse_json_or_actor(), _profile_similarity(), Any, MAC/FAC Structural Analogy Engine (`Actor[#Analogy]`). Pure-CPU (0 MB GPU VRAM)… (+4 more)

### Community 124 - "_tokenize_with_spans"
Cohesion: 0.13
Nodes (13): _decode_fstring_literal(), _decode_string_literal(), _decode_triple_quoted_string(), _match_operator_symbol(), Tokenize actor language source code into `(token_type, token_value)` tuples., Decode `f"..."` or `f\"\"\"...\"\"\"` keeping `{ ... }` expression quotes…, Decode multi-line triple-quoted string literals (`\"\"\"...\"\"\"` or…, Decode string/char literals with standard C escape sequences in O(n) time. (+5 more)

### Community 125 - "TestParserAndBytecodeCaching"
Cohesion: 0.11
Nodes (17): clear_parser_caches(), get_parser_cache_stats(), _parse_actor_1993(), Parse source string as authentic 1993 Whitewater Actor 4.1., Clear all thread-safe parser and bytecode compilation LRU caches., Return a thread-safe snapshot of parser and bytecode cache hit/miss counters., Unit Tests & Microbenchmarks for ActorII Runtime Optimizations. Covers: 1.…, Mutating returned AST nodes or bytecode lists must never corrupt cached entries. (+9 more)

### Community 126 - "TestVMClassLibraryIntegration"
Cohesion: 0.15
Nodes (7): Tests VM class table registration, execution, and action event dispatch., Simulate UI action dispatch from button into registered window action handler., Higher-order collection methods with VM block evaluation., Execute compiled Actor method utilizing OrderedCollection., Execute compiled Actor method utilizing Dictionary and Symbols., Execute compiled Actor method projecting Point3D to Point., TestVMClassLibraryIntegration

### Community 127 - "_sme_align"
Cohesion: 0.23
Nodes (12): EdgeTuple, MultiDiGraph, _build_nx_graph(), _extract_signature_dict(), _max_causal_chain_depth(), Construct a `networkx.MultiDiGraph` from normalized nodes and edges., Compute the longest simple directed path length (in edges) in `g`. Uses exact…, Compute the MAC structural signature dictionary for a normalized graph. (+4 more)

### Community 132 - "Any"
Cohesion: 0.22
Nodes (7): Any, _py_to_actor_value(), Query `:ActorDeadEnd` nodes for `goal` (namespace-scoped, Neo4j + in-memory…, Recursively convert Python dicts/lists/scalars into native Actor objects., Bind or rebind the live `ActorVM` used for `shadow_only=True` rollouts., Fast epistemic-vs-pragmatic policy recommendation for Ring-1 step control., _token_overlap()

### Community 133 - "_AtomTable"
Cohesion: 0.31
Nodes (6): _actor_action_to_sexpr(), _ast_node_to_sexpr(), _AtomTable, Bijective mapping between arbitrary Actor literals and stitch-safe S-expr atoms., Convert an `actorii.parser` AST node into a stitch-safe S-expression tree., Parse a single Actor 4.1 action/statement into a stitch-safe S-expression.

### Community 135 - ".post_event"
Cohesion: 0.20
Nodes (5): Handle an event, propagating to children if unhandled. First tries focused…, Handle mouse events on this button. Returns True if the event was handled., Handle mouse click events to toggle checkbox state., Handle keyboard events for text input., Post an event to the event queue.

### Community 136 - "EvolutionSpec"
Cohesion: 0.21
Nodes (8): EvolutionSpec, load_spec_file(), Path, Load one or many specs from JSON: an object, a list of objects, or `{"specs":…, Resolve `all` / comma list / list of ids (+ spec files) into `EvolutionSpec`s., resolve_specs(), run_self_evolution_suite(), summarize_suite()

### Community 138 - "TestCollectionPackagingAndImports"
Cohesion: 0.20
Nodes (6): Verify that collection modules can be imported directly in fresh Python…, Direct import of actorii.classes.collections without prior actorii.core import., Direct import of actorii.classes.dictionary without prior actorii.core import., Direct import of actorii.classes.interval without prior actorii.core import., Direct import of actorii.classes without prior actorii.core import., TestCollectionPackagingAndImports

### Community 139 - "resolve_default_endpoint_for_model"
Cohesion: 0.22
Nodes (8): _default_valkyrie_endpoints(), Route CPU/Ollama specialist models (`qwen2.5-coder*`, `*-cpu*`) to…, Resolve local Valkyrie primary + CPU specialist endpoints dynamically from env., Resolve optional API key for cloud or authenticated LLM endpoints., resolve_default_endpoint_for_model(), resolve_llm_api_key(), Verify `capabilities(Actor[#Sandbox])!!`, `/capabilities`, `/config`, and…, test_capability_vs_containment_matrix_and_multi_provider_config()

### Community 140 - "_unwrap_xml_tool_call"
Cohesion: 0.22
Nodes (9): _clean_xml_wrapper_lines(), Parse an integer parameter defensively, returning `default` on non-integer LLM…, Transpile Qwen/Hermes `<function=...>` XML or `<tool_call>{JSON}</tool_call>`…, Strip XML `<tool_call>` / `<function=...>` / `<parameter=...>` tags while…, Strip Qwen/Hermes `<tool_call>` / `<parameter=code>` XML wrappers if emitted by…, _safe_int(), _transpile_xml_host_tool_call(), _unwrap_xml_tool_call() (+1 more)

### Community 143 - ".stats"
Cohesion: 0.25
Nodes (3): activeTasks(Actor[#Threads])!! — tasks currently executing., stats(Actor[#Threads])!! — submitted/completed/failed/cancelled counters., summary(Actor[#Threads])!! — one-line pool status.

### Community 144 - ".render"
Cohesion: 0.25
Nodes (4): Generate canvas drawing commands from pixel data. Creates JavaScript…, Render the window and all children to HTML5-ready format. Generates an HTML div…, Serialize pixel data as HTML-ready representation., Return a fully-formed, mobile-ready HTML5 document. Builds an interactive Actor…

### Community 145 - "ActorMethodSynthesizer"
Cohesion: 0.08
Nodes (20): ActorMethodSynthesizer, Synthesizes, compiles, and attaches 1993 Actor bytecode methods on the fly., Path, skipif, Track 2 Test Suite: The AI + OOP Bridge (`doesNotUnderstand` JIT Synthesis &…, Custom LLM provider synthesizes a method once; subsequent calls run native…, Tests the native `Agent` class, memory, tools, object inspection, and multi-…, Agents remember/recall facts, inspect live objects, invoke closure tools, and… (+12 more)

### Community 146 - "test_network_topology_and_truth_guard.py"
Cohesion: 0.32
Nodes (7): MonkeyPatch, Path, Tests for `Actor[#Network]` (`NetworkTopology` + `NetworkTopologyBridge`) and…, Reproduce the exact `09:43` 'Yes please. That was what I was missing.'…, Verify `Actor[#Network]` (`whoOwnsIp`, `topologyMap`, `explainReachability`,…, test_network_topology_tailnet_ownership_and_relay_ssrf_guards(), test_zero_action_hallucination_guard_blocks_fabricated_install_and_allows_real_step()

### Community 148 - ".simulateBranches"
Cohesion: 0.29
Nodes (5): _ensure_chunk_terminated(), _parse_json_or_actor(), Parse a JSON string or convert a native Actor object into Python data., Query optional `:11434` zero-VRAM System-1 prior; strictly offline-safe., Evaluate candidate Actor 4.1 code chunks inside isolated `shadow_only=True`…

### Community 149 - "_FakeHTTPResponse"
Cohesion: 0.29
Nodes (3): _FakeHTTPResponse, Any, Minimal context-manager mock for `urllib.request.urlopen`.

### Community 150 - "_FakeHTTPResponse"
Cohesion: 0.29
Nodes (3): _FakeHTTPResponse, Any, Minimal context-manager mock for `urllib.request.urlopen`.

### Community 151 - "test_release_gate.py"
Cohesion: 0.52
Nodes (6): _load_release_gate(), Path, Unit tests for the ActorII 3-Tier DevOps Release & Benchmark Gate…, test_canary_hard_block_and_frontier_auto_ratchet(), test_src_tree_hash_deterministic_and_sensitive(), test_verify_stamp_tier_and_hash_enforcement()

### Community 153 - "test_guardrails_and_bridge.py"
Cohesion: 0.10
Nodes (7): Test Suite for ActorII Guardrails Subsystem & Python-to-Actor FFI Bridge.…, Tests static bytecode linting, risk tiers, opcode gas limits, and transactions., Tests LLM self-correction on lint errors, Judge gating, and `.act` File-Out., Tests capability-gated Python-to-Actor bridging., TestGuardrailsLinterAndSandbox, TestPythonToActorBridge, TestSelfCorrectingJitAndFileOut

### Community 160 - "_norm_sym"
Cohesion: 0.50
Nodes (3): _norm_sym(), Normalize an Actor Symbol or string into a plain Python string., Switch the active namespace for `:ActorDeadEnd` storage and recall.

### Community 161 - "SelfEvolutionRunner"
Cohesion: 0.20
Nodes (6): Deterministic Phase 0..3 self-evolution state machine., SelfEvolutionRunner, fixture, Verify `make_live_provider` sends `force_no_think` / `reasoning_effort` and…, runner(), test_make_live_provider_sends_no_think_flags_and_recovers_reasoning_only_reply()

### Community 163 - ".test_parse_then_execute_simple"
Cohesion: 0.50
Nodes (3): Tests ActorVM execution with code parsed from source files., Full pipeline: parse source, compile, execute on VM., TestActorVMWithParsedCode

## Knowledge Gaps
- **1 isolated node(s):** `actorii`
  These have ≤1 connection - possible missing edges or undocumented components.
- **7 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `ActorVM` connect `ActorVM` to `vm.py`, `parse_actor`, `Opcode`, `Point`, `ThermoProTwin`, `CompiledMethod`, `ActorOrderedCollection`, `TestTier3CrossFeatureInteractions`, `TestTier2BoundaryCases`, `ActorArray`, `ActorRef`, `TestTier1FeatureCoverage`, `Any`, `Cell`, `VMSandboxBridge`, `BlockClosure`, `register_stdlib_extensions`, `AnsibleOpsBridge`, `Interval`, `Rect`, `ActorTUISession`, `compile_to_bytecode`, `ActorIndexedCollection`, `Any`, `Agent`, `concurrency.py`, `ActorInheritanceHierarchy`, `bootstrap_agent_harness`, `test_self_evolution_benchmark.py`, `ActorFuture`, `ActorWorkspace`, `Any`, `harness/__init__.py`, `WebSocketSurface`, `ConsolidatorBridge`, `actor_query`, `TestEmpiricalNestedClosures`, `ActorBridgeObject`, `ActorDictionary`, `self_evolution_bench.py`, `extract_actor_action`, `TestActor41VMSecurity`, `Dictionary`, `ActorGrammarGraph`, `test_bilby_security_hardening.py`, `.saveEngram`, `PortableMemoryPack`, `TestLivePhysicalTP358WHardware`, `.complete`, `Any`, `wake_sleep.py`, `TestThreadsTwinActorCode`, `ActorChannel`, `_ENode`, `TaskPool`, `AtomicCounter`, `ActorFileOutManager`, `TestWorkspaceServerHardening`, `TestWaylandDisplayHardening`, `active_planner.py`, `definitional_chunks`, `TestOpcodeSetExtensions`, `NonLocalReturn`, `TestActorDigitalTwinAndCollaborators`, `test_active_planner.py`, `TestVMClassLibraryAdversarialIntegration`, `ActivePlannerBridge`, `test_telegram_topic_isolation_and_engram_lockdown.py`, `ActorMutex`, `_tokenize_with_spans`, `TestParserAndBytecodeCaching`, `TestVMClassLibraryIntegration`, `_AtomTable`, `EvolutionSpec`, `TestCollectionPackagingAndImports`, `ActorMethodSynthesizer`, `.simulateBranches`, `_FakeHTTPResponse`, `test_guardrails_and_bridge.py`, `.__init__`, `SelfEvolutionRunner`, `.test_parse_then_execute_simple`?**
  _High betweenness centrality (0.267) - this node is a cross-community bridge._
- **Why does `Dictionary` connect `Dictionary` to `vm.py`, `ActorVM`, `Any`, `ThermoProTwin`, `CompiledMethod`, `ActorOrderedCollection`, `_AtomTable`, `Point`, `ActorArray`, `ActorRef`, `Any`, `VMSandboxBridge`, `ReverseProxyTwin`, `BlockClosure`, `BilbyTelegramGateway`, `register_stdlib_extensions`, `ASPSolverBridge`, `AnsibleOpsBridge`, `GreenboneTwin`, `ActorTUISession`, `NetTransportBridge`, `Any`, `Agent`, `concurrency.py`, `bootstrap_agent_harness`, `actor_command`, `PantryGraphTwin`, `ActorFuture`, `telegram_gateway.py`, `harness/__init__.py`, `ConsolidatorBridge`, `actor_query`, `ActorDictionary`, `LocalCoderBridge`, `VMReflectionBridge`, `PDFDocumentTwin`, `ActorMemoryGraph`, `ActorBenchSuite`, `_eval_block`, `Any`, `wake_sleep.py`, `ActorChannel`, `_ENode`, `TaskPool`, `AtomicCounter`, `active_planner.py`, `._run_cypher`, `ActivePlannerBridge`, `memory_graph.py`, `ActorMutex`, `AnalogyEngineBridge`, `.findAnalogies`, `analogy_engine.py`?**
  _High betweenness centrality (0.094) - this node is a cross-community bridge._
- **Why does `Opcode` connect `Opcode` to `vm.py`, `parse_actor`, `CompiledMethod`, `ActorOrderedCollection`, `TestTier3CrossFeatureInteractions`, `TestTier2BoundaryCases`, `ActorArray`, `BytecodeCompiler`, `TestTier1FeatureCoverage`, `Any`, `Actor1993Parser`, `ActorMethodSynthesizer`, `VMSandboxBridge`, `Cell`, `BlockClosure`, `compile_to_bytecode`, `.test_parse_then_execute_simple`, `ActorWorkspace`, `harness/__init__.py`, `WebSocketSurface`, `actor_query`, `MethodDefNode`, `ActorFileOutManager`, `TestOpcodeSetExtensions`, `TestParserAndBytecodeCaching`?**
  _High betweenness centrality (0.063) - this node is a cross-community bridge._
- **Are the 163 inferred relationships involving `ActorVM` (e.g. with `ActorBridgeObject` and `ActorBridgeSecurityError`) actually correct?**
  _`ActorVM` has 163 INFERRED edges - model-reasoned connections that need verification._
- **Are the 81 inferred relationships involving `Dictionary` (e.g. with `Agent` and `ActorChannel`) actually correct?**
  _`Dictionary` has 81 INFERRED edges - model-reasoned connections that need verification._
- **Are the 4 inferred relationships involving `parse_actor()` (e.g. with `test_combined_code_and_premature_lookup_complete_keeps_code_and_drops_premature_stop()` and `.test_h3_linter_catches_actor_alias_string_key_and_global_overwrite()`) actually correct?**
  _`parse_actor()` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Are the 68 inferred relationships involving `ActorArray` (e.g. with `ActorVM` and `BlockClosure`) actually correct?**
  _`ActorArray` has 68 INFERRED edges - model-reasoned connections that need verification._