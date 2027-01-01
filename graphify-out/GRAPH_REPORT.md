# Graph Report - ActorII  (2027-01-01)

## Corpus Check
- 109 files · ~299,304 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 5465 nodes · 13138 edges · 166 communities (160 shown, 6 thin omitted)
- Extraction: 87% EXTRACTED · 13% INFERRED · 0% AMBIGUOUS · INFERRED: 1679 edges (avg confidence: 0.56)
- Token cost: 0 input · 0 output

## Graph Freshness
- Built from commit: `b6f0a606`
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
- ActorWorkspace
- Symbol
- compile_to_bytecode
- actor_query
- Any
- TestTier1FeatureCoverage
- Any
- Actor1993Parser
- BlockClosure
- VMSandboxBridge
- ReverseProxyTwin
- TaskPool
- BilbyTelegramGateway
- register_stdlib_extensions
- ASPSolverBridge
- AnsibleOpsBridge
- Interval
- test_wayland_websocket.py
- GreenboneTwin
- ActorTUISession
- WaylandDisplay
- NetTransportBridge
- test_actor_compiler.py
- ActorIndexedCollection
- ._handle_call_method
- actor_command
- Agent
- get_harness_knob
- Any
- ActorInheritanceHierarchy
- bootstrap_agent_harness
- TelegramBotTwin
- test_self_evolution_benchmark.py
- harness/__init__.py
- telemetry.py
- ActorFuture
- ._run
- SelfEvolutionRunner
- register_classes
- HostWorkspaceBridge
- test_conversational_polish.py
- WebSocketSurface
- ConsolidatorBridge
- ValkyrieSystemTwin
- TestEmpiricalDeepRecursion
- telegram_gateway.py
- WaylandSurface
- ActorBridgeObject
- Any
- _split_code_and_complete
- websocket_server.py
- reference_sieve
- LocalCoderBridge
- host_bridge.py
- PDFDocumentTwin
- self_evolution_bench.py
- extract_actor_action
- ActorMemoryGraph
- test_agentbeats_purple_agent.py
- TestActor41VMSecurity
- Dictionary
- ActorBenchSuite
- ActorGrammarGraph
- ActorDictionary
- ai.py
- ValkyrieLLMClient
- test_bilby_security_hardening.py
- Any
- PortableMemoryPack
- BlueZThermoProTransport
- ._build_append_only_messages
- Any
- callable
- wake_sleep.py
- TestThreadsTwinActorCode
- ActorChannel
- WaylandDriver
- _ENode
- test_actor.py
- TestAssignmentAndIndexingCompilation
- AtomicCounter
- ActorFileOutManager
- test_analogy_engine.py
- twins.py
- ReverseEngineeringTwin
- test_sparring_gym.py
- active_planner.py
- test_bridge_twins_hardening.py
- TestOpcodeSetExtensions
- TestVMHardening
- PermissionError
- _ImageSerializer
- test_active_planner.py
- .cypherQueryWith
- ._run_cypher
- TestVMClassLibraryAdversarialIntegration
- test_pi_class_harness_evolution.py
- TestParserAndBytecodeCaching
- ActivePlannerBridge
- TestWorkspaceVerificationGuard
- memory_graph.py
- test_telegram_topic_isolation_and_engram_lockdown.py
- TestDictionaryAdversarialStress
- test_web_protocols.py
- ActorMutex
- AnalogyEngineBridge
- test_metacircular_self_mutation.py
- .class_name
- .findAnalogies
- hello
- TestEmpiricalNestedClosures
- extract_and_normalize_actor_method
- analogy_engine.py
- _tokenize_with_spans
- clear_parser_caches
- TestVMClassLibraryIntegration
- _sme_align
- .atPut
- TestMethodCompilationAndSlots
- TestCollectionsAndSetHardening
- TestActorMemoryGraphAndEngrams
- Any
- _AtomTable
- .collect
- .post_event
- run_self_evolution_suite
- TestVMExecutionOfCompiledBytecode
- TestCollectionPackagingAndImports
- resolve_default_endpoint_for_model
- _transpile_xml_host_tool_call
- TestDictionary
- test_pathway_upgrades.py
- .stats
- .render
- TestDoesNotUnderstandAndJITSynthesis
- test_network_topology_and_truth_guard.py
- TestCompileBytecode
- .simulateBranches
- _FakeHTTPResponse
- _FakeHTTPResponse
- test_release_gate.py
- test_actor5_modernization.py
- TestSelfCorrectingJitAndFileOut
- CapturedVar
- .__init__
- TestAgentAndJITSynthesisImagePersistence
- TestLiveValkyrieLLMIntegration
- .register_object
- .unregister_object
- _norm_sym
- make_live_provider
- TestFirstClassAgentAndSubclassing
- .test_parse_then_execute_simple
- actorii
- vm

## God Nodes (most connected - your core abstractions)
1. `ActorVM` - 465 edges
2. `actor_query()` - 241 edges
3. `Dictionary` - 183 edges
4. `parse_actor()` - 175 edges
5. `ActorArray` - 136 edges
6. `actor_command()` - 134 edges
7. `bootstrap_agent_harness()` - 123 edges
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
- 4-file cycle: `src/actorii/bridge/__init__.py -> src/actorii/vm.py -> src/actorii/classes/__init__.py -> src/actorii/classes/concurrency.py -> src/actorii/bridge/__init__.py`
- 4-file cycle: `src/actorii/bridge/__init__.py -> src/actorii/vm.py -> src/actorii/classes/__init__.py -> src/actorii/classes/stdlib.py -> src/actorii/bridge/__init__.py`

## Communities (166 total, 6 thin omitted)

### Community 0 - "vm.py"
Cohesion: 0.02
Nodes (129): Register a Python class in `vm.hierarchy` so `new(ClassName, ...)` creates an…, register_bridge_class(), First-Class OOP `Agent` Class for the 1993 Whitewater Actor 4.1 Hierarchy.…, ActorList, 1993 Whitewater Actor 4.1 Collection Hierarchy. Reconstructed from authentic…, Dynamic sequential list collection (Smalltalk/Actor List equivalent). Source:…, KeyedCollection, 1993 Whitewater Actor 4.1 Dictionary & KeyedCollection Hierarchy. Reconstructed… (+121 more)

### Community 1 - "parse_actor"
Cohesion: 0.02
Nodes (87): CharLiteral, Identifier, is_authentic_1993_actor(), parse_actor(), Strip nested block comments, line comments, and string literals. Preserves…, Determine whether source string should be parsed with the 1993 Actor grammar.…, Parse actor language source code into an AST list. Automatically routes to…, Represents an identifier (variable or method name). (+79 more)

### Community 2 - "Opcode"
Cohesion: 0.02
Nodes (92): ArrayLiteralNode, Assignment, AssignNode, _ASTListWithSource, ASTNode, AttributeAccess, BinaryOp, BlockNode (+84 more)

### Community 3 - "ActorVM"
Cohesion: 0.03
Nodes (33): Operand, ActorBridgeSecurityError, Raised when Actor code attempts an unauthorized or blocked Python bridge call., ActorVM, Return value on top of stack. Unwinds blocks up to home_frame during non-local…, Return from current function/method., Return from block closure to immediate caller., Collection indexing read: pop index and collection, push item. (+25 more)

### Community 4 - "Point"
Cohesion: 0.03
Nodes (30): Point, Point3D, Any, setter, Round coordinates to nearest integers., Midpoint of two 2D points with optional random displacement., Authentic 1993 Whitewater Actor Point3D class (POINT3D.CLS). 3D coordinate…, Authentic 1993 projection: point(x, y - (z * 9) / 8). Source: POINT3D.CLS:28… (+22 more)

### Community 5 - "ThermoProTwin"
Cohesion: 0.04
Nodes (44): c_to_f(), compute_comfort_symbol(), compute_dew_point_c(), decode_advertisement_bytes(), _draw_line(), _fill_rect(), Any, Button (+36 more)

### Community 6 - "CompiledMethod"
Cohesion: 0.04
Nodes (69): int, IntEnum, ActorMethodSynthesizer, Synthesizes, compiles, and attaches 1993 Actor bytecode methods on the fly., ActorError, ActorRaisedException, RuntimeError, First-class Actor Error object passed to `catch` / `onDo` handlers. (+61 more)

### Community 7 - "ActorOrderedCollection"
Cohesion: 0.03
Nodes (48): ActorCollection, ActorOrderedCollection, ActorSet, _is_int(), Any, Map receiver to a new collection using a one-argument block. Source:…, Filter collection: return subset where aBlock evaluates to truthy. Smalltalk…, Authentic 1993 Whitewater Actor method name for select. Source:… (+40 more)

### Community 8 - "TestTier3CrossFeatureInteractions"
Cohesion: 0.03
Nodes (54): Button, Checkbox, DisplaySurface, HTML5Surface, setter, HTML5 canvas display surface for ActorII. Adapts the abstract DisplaySurface to…, Set keyboard focus to a widget., Present the rendered frame. (+46 more)

### Community 9 - "TestTier2BoundaryCases"
Cohesion: 0.02
Nodes (51): B2.2: Scoping to metaclass defines class-level methods., B4.1: Action handler registered for single numeric ID (e.g. 101)., B4.2: Action handler selector range spanning [102..106]., B4.3: Action handler handling inverted or empty range bounds safely., B4.5: Action handler receiving structured payload with childID and state., B5.1: Block closure with 0 arguments., B5.2: Three levels of nested block closures., B5.3: Non-local return unwinding using exception-based control flow. (+43 more)

### Community 10 - "WebSocketSurface"
Cohesion: 0.03
Nodes (48): ABC, DisplayDriver, GraphicsContext, Pixel format string (e.g., 'argb32', 'rgb24', 'xrgb8888')., Get pixel color at coordinates (x, y). Returns color as hex string (e.g.,…, Set pixel color at coordinates (x, y)., Present the completed frame to the display. Wayland: commit the buffer…, Mark a region as needing redisplay. Wayland: wl_surface.damage(x, y, w, h)… (+40 more)

### Community 11 - "ActorWorkspace"
Cohesion: 0.04
Nodes (57): Button, Checkbox, Dialog, Button, Authentic 1993 Actor Dialog class (inherits Window, modal support). Source:…, Helper to create and add standard OK and Cancel buttons., Authentic 1993 Actor Button class (BUTTON.CLS)., Simulate programmatic button press. (+49 more)

### Community 12 - "Symbol"
Cohesion: 0.04
Nodes (33): Control, Any, Remove child widget by instance, ID, or Symbol (WINDOW.CLS remove)., Register an action handler for child widget events., Set focus to a child widget., Find a child by ID, identity Symbol, or title., Access child by Symbol or ID (win[#btn] in WINDOW.CLS:58)., Set child by Symbol/ID (win[#btn] := child). (+25 more)

### Community 13 - "compile_to_bytecode"
Cohesion: 0.05
Nodes (36): BlockDescriptor, BytecodeCompiler, _clone_bytecode_unit(), compile_to_bytecode(), EarlyBoundDescriptor, MethodRef, Any, setter (+28 more)

### Community 14 - "actor_query"
Cohesion: 0.05
Nodes (30): actor_query(), Decorator marking a Python method or `@property` as a Tier 0 Read-Only Actor…, ActorArray, Fixed-size sequential indexed collection. Source:…, Fill all elements of the array with anObject. Source: ARRAY.CLS:160 Prim…, Return new Array with elements from begIdx to endIdx - 1 inclusive. Source:…, Return writeable size (identical to size)., Return readable size (identical to size). (+22 more)

### Community 15 - "Any"
Cohesion: 0.06
Nodes (35): JetsonEdgeTwin, NetworkTopologyBridge, Any, Convert a Python dict into an authentic 1993 Actor `Dictionary`., Extract clean boilerplate-free text via `trafilatura` (or `web-clean` CLI…, Render and extract JS-heavy page text using `browser-fetch` (Playwright…, Search via the Keyless MCP Ring (Keenable / Exa / Parallel)., Fallback search via DuckDuckGo (`duckduckgo_search` / `ddgs` or HTML lite). (+27 more)

### Community 16 - "TestTier1FeatureCoverage"
Cohesion: 0.03
Nodes (38): Tier 1: Comprehensive feature coverage verifying core features F1-F16., F4.4: Register action method on ActorClass and verify lookup., F4.5: Dispatch simulated UI message event through ActorObject., F5.4: Execute simulated block closure and verify return value., F5.5: Verify block closure properly captures outer variable state., F6.4: Execute array indexing read and write operations., F6.5: Execute dictionary indexing with symbol string keys., F8.3: Verify global Actor dictionary holds references and returns objects. (+30 more)

### Community 17 - "Any"
Cohesion: 0.04
Nodes (32): Instruction, Any, setter, Capture full multi-frame Actor stack trace, source line numbers, and local…, Split Actor source on top-level `!!` delimiters outside triple/single/raw…, Evaluate a source string containing one or more chunks ending in !! Thread-…, Evaluate chunks in the calling thread's current execution fiber., Evaluate an Actor expression or statement chunk. (+24 more)

### Community 18 - "Actor1993Parser"
Cohesion: 0.12
Nodes (31): Actor1993Parser, _get_lbp(), NilLiteral, Return left-binding power (precedence) for token in Pratt expression parsing., Authentic 1993 Whitewater Actor 4.1 recursive-descent and Pratt expression…, Parse all top-level statements, definitions, and evaluation chunks., Parse: inherit(SuperClass, #ClassName, #(ivars...), classType, nil)!!, Parse an identifier/symbol with an optional `:TypeName` gradual type annotation. (+23 more)

### Community 19 - "BlockClosure"
Cohesion: 0.04
Nodes (37): BlockClosure, Cell, A mutable storage cell for captured lexical variables across scopes., Runtime representation of an instantiated block closure., Receiver is strictly bound to slot 0 and arguments to slots 1..N., Tests dynamic receiver-based polymorphic dispatch and inheritance lookup., Subclass override takes precedence over base class implementation., Child instance inherits parent method when not overridden. (+29 more)

### Community 20 - "VMSandboxBridge"
Cohesion: 0.05
Nodes (37): _append_collection(), _is_mutating_shell_action(), _is_workspace_coding_goal(), Any, Capability-gated reflective VM controller exposed to Actor code as…, Return full method signatures and docs for any live twin/bridge in `Actor[...]`…, Inspect any live twin/bridge in `Actor[...]` (e.g. `describe(Actor[#Sandbox],…, Execute `source` in copy-on-write speculative shadow mode (`shadow_only=True`). (+29 more)

### Community 21 - "ReverseProxyTwin"
Cohesion: 0.07
Nodes (45): IPv4Address, IPv6Address, Digital Twin (`Actor[#Proxy]`) enabling Bilby to inspect and manage the…, One-line operational summary of the Bilby Reverse Proxy., Detailed proxy status, active mode, network URLs, CIDRs, and auth gate., Return ready-to-open WLAN and Tailscale Studio & Benchmark URLs (including…, Set reverse proxy access mode: `lan`, `tailscale_only`, `local_only`, or…, Enable or disable the passcode / 1-tap magic-link cookie gate (`true` /… (+37 more)

### Community 22 - "TaskPool"
Cohesion: 0.06
Nodes (26): ActorChannelClosedError, ActorTaskCancelledError, ActorTaskError, ActorTaskTimeoutError, _invoke_callable_inline(), RuntimeError, ActorII Opt-In Multithreaded Concurrency Primitives…, Invoke a BlockClosure / Python callable in the current fiber without unwrapping… (+18 more)

### Community 23 - "BilbyTelegramGateway"
Cohesion: 0.08
Nodes (24): get_thinking_mode(), Resolve active thinking mode (`off`, `auto`, `medium`, or `high`) from…, BilbyTelegramGateway, main(), Any, Path, Process a single Telegram update dictionary and send Bilby's reply., Execute at most one due scheduled follow-up status check… (+16 more)

### Community 24 - "register_stdlib_extensions"
Cohesion: 0.09
Nodes (29): actor_to_py(), ActorModule, block_ensure(), block_on_do(), _call_block_n(), _check_regex_bounds(), collection_sort_items(), _is_truthy() (+21 more)

### Community 25 - "ASPSolverBridge"
Cohesion: 0.07
Nodes (34): ASPSolverBridge, _clamp_max_models(), _clamp_timeout(), _instrument_constraints(), _parse_atom_symbol(), Any, Declarative Constraint & Answer Set Programming Solver Bridge…, Return concise self-documentation of `Actor[#Solver]` (`ASPSolverBridge`). (+26 more)

### Community 26 - "AnsibleOpsBridge"
Cohesion: 0.08
Nodes (33): AnsibleOpsBridge, _is_protected_service(), _norm_service(), Any, Path, Guarded Ansible Host Abstraction Bridge (`Actor[#Ops]`,…, OS-agnostic, Ring-0 guarded host operations & Ansible bridge (`Actor[#Ops]`)., List managed hosts in Bilby's Ansible inventory along with roles and… (+25 more)

### Community 27 - "Interval"
Cohesion: 0.05
Nodes (23): Interval, Authentic 1993 Whitewater Actor Interval collection. Represents an arithmetic…, Species of Interval is Array., Reverse interval: start and stop swapped, step negated., Factory: create interval from start to stop with step 1., Factory: create interval from start to stop with step., Authentic 1993 Actor 4.1 size formula. Source: INTERVAL.CLS:88 Def size(self) {…, First element in interval progression, or raises IndexError if empty. (+15 more)

### Community 28 - "test_wayland_websocket.py"
Cohesion: 0.04
Nodes (44): create_driver(), Create a display driver for the given mode. Args: mode: "wayland", "websocket",…, B16.5: Verify headless driver presents frames repeatedly without native crash., F16.4: Create Wayland driver via create_driver factory in headless mode., WaylandDriver wrapping surface, handling resize, and event dispatch., Verify that WaylandDriver.resize cleanly delegates to WaylandSurface.resize., Tests for Wayland display surfaces, WebSocket surfaces, and interactive…, Verify ActorWorkspace initializes ActorVM with all core standard library… (+36 more)

### Community 29 - "GreenboneTwin"
Cohesion: 0.07
Nodes (24): GreenboneTwin, Return 1-line Greenbone GMP readiness, feed sync status, config count, and scan…, Return sync status and version of each Greenbone feed (`NVT`, `SCAP`, `CERT`,…, List available Greenbone scan & policy configurations with UUID, usage_type,…, List available Greenbone port lists with UUID and total/TCP/UDP port counts., List registered Greenbone scanners with UUID, type, and socket/host., List configured Greenbone scan targets with UUID, hosts, port list, and…, List all Greenbone scan tasks with UUID, status, progress %, target, config,… (+16 more)

### Community 30 - "ActorTUISession"
Cohesion: 0.10
Nodes (16): _actor_str_lit(), ActorTUISession, _configure_readline(), _looks_like_actor_code(), main(), Any, Path, Hermes / Antigravity-Style Terminal User Interface for ActorII (`actorii.tui`).… (+8 more)

### Community 31 - "WaylandDisplay"
Cohesion: 0.05
Nodes (26): Manages a Wayland display connection using pywayland. In headless/test mode,…, WaylandDisplay, B16.1: Set and verify pixels at all four bounding corners of Wayland surface., B16.2: Set pixel out of bounds does not raise IndexError., B16.3: Wayland surface created with 1x1 minimal dimension., B16.4: Consecutive clear operations across varying color codes., X12 (F16+F11): Project Point3D coordinate and plot pixel on Wayland surface., F16.1: Initialize WaylandDisplay in headless mode. (+18 more)

### Community 32 - "NetTransportBridge"
Cohesion: 0.06
Nodes (29): ParseResult, Request, NetTransportBridge, Block SSRF against loopback, link-local, private RFC1918, Docker host-gateway,…, Validate URLs for active protocol conformance probes (`probeHttp`,…, Low-level HTTP/HTML/MCP transport driver exposed at `Actor[#Net]` for the 1993…, Return status of low-level web transport drivers., Execute HTTP POST to Firecrawl `/v2/scrape` and return an Actor `Dictionary`. (+21 more)

### Community 33 - "test_actor_compiler.py"
Cohesion: 0.06
Nodes (21): Tests block closure compilation into BlockDescriptor and MAKE_BLOCK., {using(x) x + 1;} emits MAKE_BLOCK and stores BlockDescriptor., Block accessing enclosing method parameters and locals., Nested blocks produce nested BlockDescriptor objects in constants., Tests conditional branching and iterative loops with jump backpatching., if cond then body endif; emits JMP_IF_FALSE with backpatched target., if cond then a else b endif; emits JMP_IF_FALSE and unconditional JMP., loop while cond begin body endLoop; emits JMP_IF_FALSE and backward JMP. (+13 more)

### Community 34 - "ActorIndexedCollection"
Cohesion: 0.05
Nodes (24): ActorIndexedCollection, list, Abstract formal superclass for 0-based indexed collections. Source:…, Return element at 0-based index. Raises IndexError if out of bounds. Source:…, Store val at 0-based index. Raises IndexError if out of bounds., Authentic 1993 Actor indexing write: put(coll, val, index). Source:…, Fill elements with anObject. If count specified, fill up to count elements., Return new collection with elements from begIdx to endIdx - 1 inclusive. (+16 more)

### Community 35 - "._handle_call_method"
Cohesion: 0.06
Nodes (21): BaseException, Dispatch to the opcode handler (gas is metered per execution fiber)., Unwind frames to the nearest active `SETUP_TRY` handler if `exc` is catchable., Protect Ring-1 `AgentHarness` control ivars from tampering by untrusted Actor…, Invoke block closure., Execute dynamic message send: receiver-based polymorphic method dispatch., Push a `StackFrame` for `CompiledMethod` and run nested loop if outside `run()`., Execute a 'do' iteration loop over a collection with a block closure or… (+13 more)

### Community 36 - "actor_command"
Cohesion: 0.06
Nodes (25): actor_command(), Decorator marking a Python method as a Tier 2 Side-Effecting Actor command., ActorThreadPoolTwin, _make_array(), spawn(Actor[#Threads], receiver, #selector, argsArray[, gasLimit])!! -> Future, spawnChunk(Actor[#Threads], "expr!!", gasLimit)!! -> Future (isolated stack +…, spawnBlock(Actor[#Threads], {using(x) ...}, argsArray[, gasLimit])!! -> Future, parallelAll(Actor[#Threads], #("a!!" "b!!"), timeoutMs)!! -> Array (input order) (+17 more)

### Community 37 - "Agent"
Cohesion: 0.08
Nodes (15): Agent, _norm_key(), Any, Store a semantic fact or object reference in the Agent's persistent Dictionary., Retrieve a value from the Agent's semantic memory by key or Symbol., Remove a key from the Agent's semantic memory., Clear episodic conversation history., Register an ActorObject, BlockClosure, or callable tool under `tool_name`. (+7 more)

### Community 38 - "get_harness_knob"
Cohesion: 0.09
Nodes (38): CaptureFixture, KnobNumber, _coerce_and_clamp(), get_all_effective_knobs(), get_harness_knob(), HarnessKnobProfile, load_active_profile_knobs(), Any (+30 more)

### Community 39 - "Any"
Cohesion: 0.12
Nodes (18): _as_list(), Any, awaitAll(Actor[#Threads], futures, timeoutMs)!! -> Array of results, Unwrap an `ActorBridgeObject` handle back to its Python target., Block until done (help-run inline when awaited from a saturated worker)., Return the task value, re-raising its failure (or timeout / cancellation)., await(fut, timeoutMs)!! — block for the value; re-raises task errors / timeout., awaitOr(fut, timeoutMs, default)!! — value, or `default` on… (+10 more)

### Community 40 - "ActorInheritanceHierarchy"
Cohesion: 0.05
Nodes (24): ActorInheritanceHierarchy, Manages the single-inheritance hierarchy for actor language classes. The 1993…, B1.4: Verify re-registering class with updated method cleanly replaces…, B1.5: Verify class names with digits (Point3D, Vector2D) parse and register., B2.1: Repeatedly toggling active scoping between classes., B2.5: Hierarchy lookup on undeclared class returns None gracefully., B7.1: Early-bound call qualified explicitly to root Object., B7.3: Early-bound qualification on parent method resolution. (+16 more)

### Community 41 - "bootstrap_agent_harness"
Cohesion: 0.06
Nodes (28): bootstrap_agent_harness(), Load `agent_harness.act` into `vm` and instantiate `Actor[#Harness]` /…, Tests the 1993 Actor 4.1 `AgentHarness` class (`agent_harness.act`) inside…, TestActorNativeAgentHarness, test_actor_ops_wired_protected_and_lazy_schema_injected(), Multi-step turns must produce strictly append-only message prefixes so…, `sys_msg` stays 100% goal-invariant across turns and `prior_msgs` appends…, test_append_only_kv_cache_prefix_invariance() (+20 more)

### Community 42 - "TelegramBotTwin"
Cohesion: 0.07
Nodes (24): is_telegram_topic_thread_error(), is_transient_telegram_api_error(), Return True when a Telegram Bot API response failed due to a retryable network,…, Return True ONLY when Telegram explicitly rejects `message_thread_id`…, Telegram Bot API Digital Twin exposed at `Actor[#Telegram]`., Return earliest `due_epoch` among pending scheduled follow-ups, or None., Atomically pop and return the earliest due follow-up item (`due_epoch <=…, Cancel pending scheduled follow-ups for `(chat_id, thread_id)` (or all topics… (+16 more)

### Community 43 - "test_self_evolution_benchmark.py"
Cohesion: 0.08
Nodes (38): Run one spec (by id or object) in an isolated sandbox and return the result…, run_self_evolution_spec(), _dbl(), _load_cli(), mini_spec(), fixture, parametrize, Path (+30 more)

### Community 44 - "harness/__init__.py"
Cohesion: 0.07
Nodes (24): actor_bridge(), Capability-Gated Python-to-Actor FFI Bridge (`actorii.bridge`). Allows any…, Class decorator that prepares a Python class for registration in ActorII., BenchTaskSpec, In-Image Agentic Benchmark Suite for ActorII (`actorii.harness.benchmark`).…, Neo4j-Backed 1993 Actor Grammar & Self-Learning Remediation Graph…, LLMBridge, Metacircular Actor-Native Agent Harness Subsystem (`actorii.harness`). Loads… (+16 more)

### Community 45 - "telemetry.py"
Cohesion: 0.09
Nodes (29): convert_markdown_tables_for_mobile(), _cross_process_log_lock(), DualChannelLogger, is_test_environment(), markdown_to_telegram_html(), _parse_pipe_row(), Any, Path (+21 more)

### Community 46 - "ActorFuture"
Cohesion: 0.06
Nodes (19): _active_vm(), ActorFuture, _norm_selector(), BaseException, Handle to a task running (or queued) on a `TaskPool`., Cancel a queued task, or cooperatively abort a running Actor task (gas → 0)., isDone(fut)!! — true once completed, failed or cancelled., status(fut)!! — #pending / #completed / #failed / #cancelled. (+11 more)

### Community 47 - "._run"
Cohesion: 0.05
Nodes (19): Execute the task body if not already claimed (by a worker or an inline helper)., WebSocket `jit_synthesize` and `list_synthesized_methods` commands work end-to-…, GUI Window, Button, Checkbox, TextField and compiled action handlers survive., Button inside Window routes action to window.action_handlers mapping., Clicking standard OK and Cancel buttons closes Dialog with appropriate code., Checkbox toggles between #checked and #unChecked states on successive clicks., Checkbox inside Window dispatches checked and unChecked action events to parent., Custom widget selector invokes matching widget method with arguments. (+11 more)

### Community 48 - "SelfEvolutionRunner"
Cohesion: 0.14
Nodes (18): EvolutionSpec, normalize_value(), _pass_count(), Any, _rate(), Convert VM values into JSON-comparable Python values., Evaluate a restricted deterministic Python oracle (`result` is the normalized…, Run deterministic tests against `vm` (state is isolated per test via unique… (+10 more)

### Community 49 - "register_classes"
Cohesion: 0.08
Nodes (25): is_kind_of(), object_as_string(), object_clone(), object_error(), object_init(), object_is_equal(), object_is_identical(), object_is_not_equal() (+17 more)

### Community 50 - "HostWorkspaceBridge"
Cohesion: 0.10
Nodes (20): _atomic_write_text(), HostWorkspaceBridge, is_host_lockdown(), Path, setter, Return True when running in production host-lockdown mode…, Atomically write UTF-8 text to `target` using a unique sibling temporary file., Transactional Host Workspace I/O & Shell Bridge exposed as `Actor[#Host]`. (+12 more)

### Community 51 - "test_conversational_polish.py"
Cohesion: 0.09
Nodes (35): MonkeyPatch, Path, Comprehensive test suite for ActorII & Bilby Conversational Polish (Phases…, Verify transient retry, forum topic preservation, guaranteed status footer,…, Long fenced code blocks stay balanced across chunks, and HTTP 400 parse errors…, Parroted prose on Step 2+ is rejected once with `DuplicateReplyError`, and…, Verify lockdown instructions, `ACTORII_DISABLE_DEMO_TWINS=1`,…, Updated sensor numbers after a valid tool step must NEVER trigger… (+27 more)

### Community 52 - "WebSocketSurface"
Cohesion: 0.09
Nodes (9): test_websocket_driver_resize(), create_surface(), setter, Concrete WebSocket display driver for ActorII supporting multi-client broadcast., HTML5 canvas surface driven via WebSocket commands (sparse pixel store)., _run_sieve(), _solve_n_queens(), WebSocketDriver (+1 more)

### Community 53 - "ConsolidatorBridge"
Cohesion: 0.10
Nodes (15): ConsolidatorBridge, Wake-Sleep Neocortical Library Compression & Reflex Compilation Bridge., Record an episode trace in local memory (useful for offline…, Concise self-documentation and Actor 4.1 examples for `Actor[#Consolidator]`., consolidator(), fixture, MonkeyPatch, parametrize (+7 more)

### Community 54 - "ValkyrieSystemTwin"
Cohesion: 0.08
Nodes (17): Read-only host GPU & local service telemetry twin exposed at `Actor[#Valkyrie]`., Return formatted GPU VRAM, utilization, and temperature status., Return integer MiB of GPU VRAM currently in use., Return integer MiB of free GPU VRAM., Return integer GPU core temperature in Celsius., Check whether a local TCP service port (`8080`, `8082`, `11434`, `7687`,…, Return True if running inside the isolated `actorii-sandbox` Docker container., Probe `:8080/health` quickly to distinguish Strata Coder from llama.cpp. (+9 more)

### Community 55 - "TestEmpiricalDeepRecursion"
Cohesion: 0.06
Nodes (21): parametrize, Stress tests call stack depth up to depth 80 and verifies memory neutrality., Recursive factorial to depth 50 unwinds cleanly with empty stack., Stress tests non-local caret (^) returns unwinding through nested contexts., Caret return inside 3-level nested loop unwinds all intermediate loops., Caret return inside 4-level nested loop unwinds cleanly., Non-local return unwinds across intermediate method activation records., Non-local return in escaped block raises CannotReturn RuntimeError. (+13 more)

### Community 56 - "telegram_gateway.py"
Cohesion: 0.07
Nodes (26): Update active thinking mode in process environment and return normalized mode…, set_thinking_mode(), format_last_turn_trace(), Return a clean 1-line human summary of an Actor 4.1 expression (e.g.…, Format the most recent turn's Actor 4.1 execution trace on demand for `/last`., summarize_actor_action_brief(), Telegram Long-Polling Gateway for the ActorII Metacircular Bilby Harness…, Split long replies into <=4000 char chunks on newline boundaries. (+18 more)

### Community 57 - "WaylandSurface"
Cohesion: 0.08
Nodes (18): main(), Render a button widget on the Wayland surface. Draws a blue border with light…, Render a checkbox widget on the Wayland surface. Draws a 30x30 square frame; a…, Render a text field label on the Wayland surface., render_button(), render_checkbox(), render_textfield(), Get pixel color from the Wayland buffer. Args: x: X coordinate y: Y coordinate… (+10 more)

### Community 58 - "ActorBridgeObject"
Cohesion: 0.09
Nodes (21): ActorBridgeObject, BridgeAuditEntry, BridgeMemberSpec, _infer_callable_arity(), _infer_callable_arity_bounds(), introspect_bridge_specs(), Any, Infer `(arity, min_arity, max_arity, has_varargs, kwonly_names)` for a bridge… (+13 more)

### Community 59 - "Any"
Cohesion: 0.10
Nodes (9): Any, Check if key exists in dictionary., Remove entry with given key. Returns the removed value or None. Source:…, Lookup element by key, returning `default` if absent., Check if key exists in collection., Return collection of keys., Return collection of values., Lookup element by key. Returns None if key not found. Source: DICTIONA.CLS:230… (+1 more)

### Community 60 - "_split_code_and_complete"
Cohesion: 0.09
Nodes (29): _clean_complete_summary(), _clean_xml_wrapper_lines(), _is_likely_actor_code(), _is_premature_combined_complete(), _is_proven_actor_code_line(), _is_synthetic_api_error_json(), Detect when an LLM attaches a per-step `COMPLETE:` note to an unseen…, Strip XML `<tool_call>` / `<function=...>` / `<parameter=...>` tags while… (+21 more)

### Community 61 - "websocket_server.py"
Cohesion: 0.10
Nodes (24): Comprehensive Unit and Integration Tests for `ActorMemoryGraph`…, _build_mobile_thermometer_page(), get_shared_workspace(), handler(), _has_csrf_proof_header(), _http_response(), _is_request_authorized(), _is_request_origin_allowed() (+16 more)

### Community 62 - "reference_sieve"
Cohesion: 0.07
Nodes (16): Authoritative reference implementation of Eratosthenes sieve from SIEVE.ACT., B9.1: Sieve benchmark with limit 0 produces 0 primes., B9.2: Sieve benchmark with limit 1 produces 0 primes., B9.3: Sieve benchmark with limit 2 produces exactly 1 prime (2)., B9.4: Sieve benchmark with limit 3 produces exactly 2 primes (2, 3)., B9.5: Sieve benchmark with limit 1000 produces exactly 168 primes., B10.1: Early-bound sieve with limit 0 produces 0 primes., B10.2: Early-bound sieve with limit 2 produces 1 prime. (+8 more)

### Community 63 - "LocalCoderBridge"
Cohesion: 0.10
Nodes (17): LocalCoderBridge, Any, Review code for bugs, edge cases, syntax errors, and concrete fixes (0 MB VRAM)., Deep root-cause debugging for a failing script or runtime symptom (uses Cascade…, Draft clean, formatted code or a surgical patch for a concrete coding goal (0…, General local CPU coding/architecture second opinion (offline alternative to…, Check live availability of the primary (:8083) and fallback (:11434) CPU coder…, Self-documentation for Bilby's lazy twin discovery. (+9 more)

### Community 64 - "host_bridge.py"
Cohesion: 0.12
Nodes (18): classify_class_ring(), _norm_sym(), Any, Minimal Transactional Host Workspace Bridge (`Actor[#Host]`) & VM Reflection…, Return the protection ring (`0`, `1`, or `2`) of `class_symbol`., Return an Actor `Array` of method selector strings defined on `class_symbol`…, Return the stored `.act` source chunk, builtin signature, or bridge docstring…, Return the ordered Actor `Array` of declared instance variable names for… (+10 more)

### Community 65 - "PDFDocumentTwin"
Cohesion: 0.11
Nodes (15): PDFDocumentTwin, Path, Bind an atomic JSON persistence path for scheduled follow-up status checks and…, Atomically write a verified media frame into `/tmp/actorii_media/` (`0600`) for…, Read a local non-restricted text/markdown documentation file…, Read-only PDF Document & URL Reader Twin exposed at `Actor[#PDF]`. Safely…, Return status of `Actor[#PDF]` and list cached PDF files in…, Download a remote PDF URL into `/tmp/actorii_pdf_cache/` and return its local… (+7 more)

### Community 66 - "self_evolution_bench.py"
Cohesion: 0.09
Nodes (18): Return the catalogue of built-in deterministic self-evolution benchmark specs., check_invariants(), definitional_chunks(), list_self_evolution_suites(), LiveLLMError, _method_sig(), RuntimeError, Bilby Self-Evolution Loop Benchmark & Deterministic Evolution Runner… (+10 more)

### Community 67 - "extract_actor_action"
Cohesion: 0.10
Nodes (30): extract_actor_action(), _is_incomplete_thought_prose(), _is_premature_action_promise_complete(), Extract clean 1993 Actor code or a `COMPLETE:` directive from an LLM response., Detect `COMPLETE:` / prose replies that end by narrating an unexecuted next…, Detect mid-turn thinking-out-loud prose (e.g. 'Checking what primitives exist:'…, Extract clean Actor bytecode or a `COMPLETE:` directive from raw LLM output., test_incomplete_thought_prose_detector_catches_dangling_colon_and_narration() (+22 more)

### Community 68 - "ActorMemoryGraph"
Cohesion: 0.12
Nodes (11): ActorMemoryGraph, Deterministic manual parser & chunker (guarantees zero-loss extraction even if…, Distill raw web/PDF manual text into structured Product Knowledge JSON via…, Persist dual-mode `:Product` structured graph + `:8084` vector-embedded…, Shared hybrid Cypher + `:8084` vector retrieval engine for…, Explicitly query learned `:Product` knowledge graph + `:8084` embedded manual…, List all `:Product` entries learned in the current Neo4j namespace., Automatically inject learned `:Product` technical manuals when `goal_text`… (+3 more)

### Community 69 - "test_agentbeats_purple_agent.py"
Cohesion: 0.10
Nodes (16): _http_json(), _isolate_actorii_env(), Any, fixture, MonkeyPatch, Offline unit & A2A conformance tests for Bilby's AgentBeats purple-agent…, Prevent `BilbyPurpleRuntime._configure_llm_env_locked()` from leaking env vars…, test_llm_client_transient_retry_and_sse_streaming() (+8 more)

### Community 70 - "TestActor41VMSecurity"
Cohesion: 0.13
Nodes (6): _locked_vm(), MonkeyPatch, Path, Security Audit Regression Test Suite (2026-11-30 Independent Multi-Model…, TestActor41VMSecurity, TestHarnessAndSurfaceSecurity

### Community 71 - "Dictionary"
Cohesion: 0.09
Nodes (8): Dictionary, Return list of values., Number of active associations (tally). Source: KEYEDCOL.CLS:78, True if dictionary has 0 elements., Evaluate 2-arg `aBlock(key, value)` over each association., Authentic 1993 Whitewater Actor Dictionary (KeyedCollection). Associative key-…, Verify formatErrorDiagnostic cleanly surfaces MUC from lastErrorContext., test_format_error_diagnostic_surfaces_muc_from_context()

### Community 72 - "ActorBenchSuite"
Cohesion: 0.13
Nodes (14): ActorBenchSuite, _norm_id(), Any, In-image benchmark harness exposed at `Actor[#Bench]`., List all 5 benchmark tasks and their categories., Return in-VM ActorII Benchmark Kata & Self-Evolution diagnostic status., Alias for `scoreboard(Actor[#Bench])`., Return a concise summary of both official ActorII benchmarks and the 5 in-image… (+6 more)

### Community 73 - "ActorGrammarGraph"
Cohesion: 0.12
Nodes (12): ActorGrammarGraph, Any, Neo4j-backed 1993 Actor syntax, primitive & error-remediation knowledge graph…, Idempotently seed `:ActorSyntaxConstruct`, `:ActorPrimitive`, and…, Return live counts of 1993 Actor grammar nodes & learned fixes in Neo4j., Query Neo4j for a specific 1993 Actor syntax construct or keyword., Return a goal-invariant, compact 1993 Actor 4.1 syntax core so `sys_msg` stays…, Return extended grammar/primitive reference ONLY when `task_text` requires… (+4 more)

### Community 74 - "ActorDictionary"
Cohesion: 0.13
Nodes (10): dict, _eval_block(), Evaluate either an Actor BlockClosure or a Python callable with item., ActorDictionary, Evaluate aBlock over the VALUES of the dictionary. Authentic 1993 Whitewater…, Evaluate aBlock over the KEYS of the dictionary. Source: DICTIONA.CLS:145 Def…, Evaluate aBlock over each key-value pair [key, value]. Source: DICTIONA.CLS:177…, Filter entries whose values satisfy `aBlock` into a new Dictionary. (+2 more)

### Community 75 - "ai.py"
Cohesion: 0.13
Nodes (17): _engine_mode_file_path(), format_inspection_for_prompt(), _get_class_lineage(), inspect_actor_object(), _maybe_sync_engine_thinking_mode(), Any, ActorII AI + OOP Bridge: JIT Method Synthesis & Local Valkyrie LLM Integration.…, Sync `ACTORII_THINKING_MODE` when host `bilby-engine` writes `engine_mode.json`… (+9 more)

### Community 76 - "ValkyrieLLMClient"
Cohesion: 0.13
Nodes (13): _is_local_llamacpp_or_vllm(), Exception, Return True when `url` targets a local llama.cpp or vLLM OpenAI-compatible…, Client for local `valkyrie` LLM endpoints (:8080, :8082, :11434) or custom…, Return True for transient gateway/rate-limit/connection-drop errors worth…, Compute bounded exponential backoff (honoring numeric `Retry-After` when…, Enable SSE streaming automatically on remote OpenAI-compatible endpoints…, Allow fallback to secondary local endpoint only on connection refusal or… (+5 more)

### Community 77 - "test_bilby_security_hardening.py"
Cohesion: 0.12
Nodes (23): load_harness_system_prompt(), Build the active harness system prompt, appending an optional local host…, MonkeyPatch, Path, Dedicated security & containment hardening tests for Bilby (`Actor[#Bilby]` /…, Verify the destructive command patterns (2026-10-18 Bilby remediation…, Verify `evolveHarness` works on Ring 1 cognitive hooks during…, Verify `BilbyTelegramGateway` enforces fail-closed auth, `/controls`, and… (+15 more)

### Community 78 - "Any"
Cohesion: 0.14
Nodes (18): _extract_class_hierarchy_info(), _extract_engram_metadata(), _norm_sym(), Any, Hydrate a saved `:ActorEngram` (and any transitive `:SUBCLASS_OF` /…, File-out an already-compiled live `ActorClass` from `self.vm.hierarchy` into…, Compile & verify a 1993 Actor 4.1 class/object in the VM and persist it as a…, Update execution telemetry (`call_count`, `success_count`, `failure_count`,… (+10 more)

### Community 79 - "PortableMemoryPack"
Cohesion: 0.14
Nodes (16): load_portable_memory_pack(), PortableMemoryPack, Any, Portable, strictly sanitized, read-only cognitive memory pack for…, Load and cache a validated read-only `PortableMemoryPack` from disk, or return…, Return a list of privacy violations found in `pack_data` (empty list ==…, In-memory read-only retriever over a sanitized JSON cognitive memory snapshot., _stem_set() (+8 more)

### Community 80 - "BlueZThermoProTransport"
Cohesion: 0.11
Nodes (17): datetime, BlueZThermoProTransport, decode_history_stream(), make_datetime_sync_cmd(), make_history_request_cmds(), Build the required `0xA5` datetime-sync handshake packet., Build the 3-command sequence (`0xCCCC` framed) to request `count` 1-minute…, Deterministically decode a `cccc 01 ... 6666` GATT history stream into… (+9 more)

### Community 81 - "._build_append_only_messages"
Cohesion: 0.11
Nodes (11): Return the underlying wrapped Python object., setter, _is_harness_method_overridden(), Estimate token count for a prompt string or message collection (Tier 0…, Build a strictly append-only multi-message chat array so hybrid Gated-DeltaNet…, Invoke the active LLM directly from Actor bytecode (`complete(Actor[#LLM],…, Return a structured 4-Tier Capability vs. Containment Matrix and live…, Spawn an isolated Copy-on-Write child `AgentHarness` to execute `sub_goal`… (+3 more)

### Community 82 - "Any"
Cohesion: 0.13
Nodes (18): _extract_actions_from_episode_content(), _extract_episode_traces(), _from_actor_value(), _norm_sym(), Any, Unwrap Actor `Dictionary` / `ActorArray` / `Symbol` into Python builtins., Return an isolated, zero-bridge pure-compute `ActorVM` for Reflex…, Run a best-effort Cypher query over Neo4j HTTP transactional endpoint. (+10 more)

### Community 83 - "callable"
Cohesion: 0.12
Nodes (10): callable, Send a message to this object (method dispatch)., Get an instance field value., Check if this class defines a method., Get a method from the class definition., Resolve a method through the inheritance chain (O(1) epoch-cached, cycle-safe)., Execute the message on the receiver., Check if object responds to a message/method (cycle-safe). (+2 more)

### Community 84 - "wake_sleep.py"
Cohesion: 0.20
Nodes (17): SExpr, _anti_unify(), _collect_subtrees(), _extract_template_params(), _matches_template(), _parse_sexpr_str(), _python_anti_unify_compress(), Wake-Sleep Neocortical Library Compression & Production Compilation… (+9 more)

### Community 86 - "ActorChannel"
Cohesion: 0.13
Nodes (7): ActorChannel, Bounded, closable, thread-safe FIFO mailbox for message passing between tasks.…, receiveStatus(ch[, timeoutMs])!! -> Dictionary(#status:…, tryReceiveStatus(ch)!! -> non-blocking Dictionary(#status:…, size(ch)!! — number of buffered messages., close(ch)!! — reject further sends; receivers drain then get nil., TestSyncPrimitives

### Community 87 - "WaylandDriver"
Cohesion: 0.11
Nodes (11): Present the Wayland buffer to the display compositor. Commits the surface,…, Post an event to the Wayland surface. In headless mode, just records the event…, Concrete Wayland display driver for ActorII. Translates ActorII drawing…, Get the underlying surface., Present the rendered buffer to the Wayland compositor., Handle surface resize via Wayland driver., Process Wayland input events. Maps: - key events → ActorII keyboard messages -…, Clear the Wayland surface to the given color. (+3 more)

### Community 88 - "_ENode"
Cohesion: 0.18
Nodes (14): _canonicalize_enode(), _ENode, _enode_to_egglog(), _enode_to_str(), _parse_expr(), _prove_with_egglog(), Minimal pure-Python union-find E-Graph fallback for equational proofs., Prove equivalence of two `_ENode` trees using bounded `egglog` e-graph… (+6 more)

### Community 89 - "test_actor.py"
Cohesion: 0.10
Nodes (19): Test module for Project ActorII core and display modules. Verifies the clean-…, Test Window instantiation and rendering., Test Button widget creation and event handling., Test Checkbox widget creation and state., Test TextField widget creation and text handling., Test basic ActorObject instantiation and message passing., Test method dispatch via message passing. Note: Methods must be registered via…, Test instance field management. (+11 more)

### Community 90 - "TestAssignmentAndIndexingCompilation"
Cohesion: 0.17
Nodes (7): Tests compilation of assignments, fields, and collection indexing., Assigning to declared local variable emits STORE_LOCAL., Assigning to an object field (self.x := 10) emits SET_FIELD., Collection read coll[i] emits GET_INDEX., Collection write coll[i] := val emits SET_INDEX., Actor[#Key] := val top-level assignment emits SET_INDEX., TestAssignmentAndIndexingCompilation

### Community 91 - "AtomicCounter"
Cohesion: 0.15
Nodes (7): AtomicCounter, Lock-protected integer cell (race-free counters for parallel tasks)., add(c, delta)!! — atomically add, returning the new value., increment(c)!! — atomically +1, returning the new value., decrement(c)!! — atomically -1, returning the new value., set(c, v)!! — store v, returning the previous value., compareAndSet(c, expected, new)!! — CAS; true if swapped.

### Community 92 - "ActorFileOutManager"
Cohesion: 0.13
Nodes (15): ActorFileOutManager, _escape_actor_string(), _format_actor_literal(), _format_symbol_literal(), Any, Path, Write `<output_dir>/<class_name>.act` atomically and return its path., Escape a Python string for safe single-line 1993 Actor double-quoted string… (+7 more)

### Community 93 - "test_analogy_engine.py"
Cohesion: 0.14
Nodes (18): _actor_to_py_value(), Convert Actor `Dictionary`, `ActorArray`, or `Symbol` objects into Python…, Unit tests for the MAC/FAC Structural Analogy Engine (`AnalogyEngineBridge`)., Unmapped base relations with mapped endpoints project concrete target…, Gentner's Systematicity Principle: a 3-edge connected causal chain outranks 3…, When Neo4j is unreachable, registration falls back cleanly to the local…, Verify Cypher write statements and Neo4j-backed `findAnalogies` retrieval via…, Verify `describe()` self-documentation and capability tiers via… (+10 more)

### Community 94 - "twins.py"
Cohesion: 0.12
Nodes (16): _discover_local_host_ips(), _encode_multipart_formdata(), load_telegram_credentials(), _parse_jpeg_dimensions(), Capability-Gated Digital-Twin Bridges (`actorii.harness.twins`). Exposes real-…, Load Telegram token, allowed users, and home channel from `.env` or environment., Shared Telegram HTTPS transport with IPv4 SNI fallback and guaranteed socket…, Call `api.telegram.org/bot<token>/<method>` with automatic IPv4 SNI fallback… (+8 more)

### Community 95 - "ReverseEngineeringTwin"
Cohesion: 0.13
Nodes (11): _enforce_safe_read_path(), Resolve `raw_path` and block reads from `FORBIDDEN_READ_PREFIXES`., Capability-gated static reverse engineering (REA+Ghidra) & air-gapped…, Return readiness status of the REA+Ghidra static engine and air-gapped VT-…, Return read-only cryptographic SHA-256, byte size, and `file` magic description…, Run REA `inspect-byte-entropy` on `path` and return overall entropy and high-…, Run persistent REA+Ghidra batch audit (`rea-ghidra-batch`) on `path` and return…, Decompile a single procedure or address in `path` via REA+Ghidra and return C… (+3 more)

### Community 96 - "test_sparring_gym.py"
Cohesion: 0.15
Nodes (13): Path, Unit tests for Bilby's local RL Film-Study & Algorithmic Sparring Gym. Zero LLM…, _render_c4_obs(), _render_ttt_obs(), test_minimax_ttt_blocks_immediate_opponent_win(), test_minimax_ttt_is_unbeatable_in_self_play(), test_minimax_ttt_takes_center_on_empty_board(), test_minimax_ttt_takes_immediate_win() (+5 more)

### Community 97 - "active_planner.py"
Cohesion: 0.24
Nodes (16): ndarray, _binary_belief_from_uncertainty(), _build_action_matrices(), _compute_efe_single_numpy(), _compute_efe_single_pymdp(), _normalize_columns(), _normalize_prob_vector(), _normalized_entropy() (+8 more)

### Community 98 - "test_bridge_twins_hardening.py"
Cohesion: 0.16
Nodes (17): expose_python_object(), Wrap a live Python object as an `ActorBridgeObject` and optionally bind…, Path, Focused regression & hardening tests for ActorII bridge, host_bridge, twins,…, Server accepts WS upgrade, sends 2-byte header with plen=126, then closes…, test_bridge_aliased_query_and_command_dispatch_and_bounded_audit(), test_greenbone_twin_target_scoping_and_xml_tag_guardrails(), test_host_bridge_preview_edit_preserves_outer_shadow_vfs() (+9 more)

### Community 99 - "TestOpcodeSetExtensions"
Cohesion: 0.11
Nodes (10): Indexing opcodes GET_INDEX and SET_INDEX., Relational comparisons and stack duplication opcodes., Control flow jump additions., Closure, return, early-binding, and primitive opcodes., Opcode values contain their mnemonic in str() for test assertions., Verifies that all M2 opcodes and aliases are defined correctly., All 25 baseline opcodes retain their exact numeric values., Variable store and load opcodes have expected non-colliding values. (+2 more)

### Community 100 - "TestVMHardening"
Cohesion: 0.11
Nodes (11): Milestone M6 White-Box Adversarial Coverage Hardening Test Suite. Verifies…, Adversarial tests for VM call stack, non-local return, and field access., Verify non-local return allows caller activation records to resume., Verify zombie activation frames are cleaned up when an exception occurs., Verify deep recursion hits max_stack_depth limit rather than hanging., Verify dot instance variable access and mutation on ActorObject., Verify passing a Python class subclassing ActorObject does not crash with…, Adversarial tests for unrecognized operator rejection in compiler. (+3 more)

### Community 101 - "PermissionError"
Cohesion: 0.13
Nodes (11): PermissionError, Hard-block tampering with internal kernel/memory labels, unscoped/label-less…, Execute a mutating Cypher statement (`MERGE`, `CREATE`, `SET`, `DELETE`) in…, Restore the most recent `:ActorEngramVersion` for `name` in Neo4j and re-…, Replace string literals and comments with spaces so keyword/label scanners…, Strip comments/string literals AND unwrap backtick-escaped identifiers (e.g. ``…, Return True when live host lockdown is active and the namespace is not an…, Switch the active Neo4j memory namespace at runtime (gated during live… (+3 more)

### Community 102 - "_ImageSerializer"
Cohesion: 0.18
Nodes (9): capacity(ch)!! — max buffered messages (0 = unbounded)., setter, Checkbox state tracking (used by widget rendering)., _ImageSerializer, Serialize a CompiledMethod object to a JSON-compatible dictionary., Serializes live ActorVM classes, globals, and object graph with identity…, Encode any runtime value into a JSON-compatible representation or object ref., Serialize the entire live ActorVM state into a portable snapshot dictionary. (+1 more)

### Community 103 - "test_active_planner.py"
Cohesion: 0.15
Nodes (16): _actor_to_py_value(), Recursively convert Actor Dictionary/Array/Symbol values to plain Python…, Unit tests for Leap #2 Active-Inference Counterfactual VM Tree Search…, Shadow simulation must pick verified winner, prune dead ends, and leave live VM…, Optional :11434 System-1 prior boosts score when reachable and degrades cleanly…, `:ActorDeadEnd` record/recall works offline, respects namespaces, and syncs to…, `ActivePlannerBridge` exposes cleanly to `ActorVM` and responds to `describe()`., High belief uncertainty favors epistemic probing; low uncertainty favors… (+8 more)

### Community 104 - ".cypherQueryWith"
Cohesion: 0.14
Nodes (11): _actor_to_py_value(), _build_cypher_params(), _py_to_actor_value(), Enforce strict read-only Cypher semantics on `cypherQuery` / `cypherQueryWith`., Run a read Cypher query and return a 0-based Actor `Array` of `Dictionary` rows., Run a parameterized read Cypher query (`$p1, $p2` or a `Dictionary`) and return…, Execute a parameterized mutating Cypher statement (`$p1, $p2` or a…, Recursively convert Neo4j JSON values (dicts, lists, scalars) into native Actor… (+3 more)

### Community 105 - "._run_cypher"
Cohesion: 0.13
Nodes (8): List all saved `:ActorEngram` computational memories in Neo4j along with their…, Return a multi-level OOP class hierarchy tree of all foundational & Neo4j…, Delete all `:ActorEngram`, `:ActorEngramVersion`, and `:ActorGraphDomain` nodes…, Archive a compacted conversation episode into Neo4j (`:ActorEpisode`) with a…, Delete all `:ActorEpisode` nodes in the active namespace., Delete all `:Product` knowledge nodes and attached manual chunks in…, Block `clearEpisodes` / `clearEngrams` / `clearProducts` in live production…, Inspect domain node labels, sample properties, and relationship patterns in…

### Community 106 - "TestVMClassLibraryAdversarialIntegration"
Cohesion: 0.17
Nodes (9): Empirically challenge class library operations compiled and run on ActorVM., ActorVM bytecode execution for Array instantiation, indexing, and fill., ActorVM bytecode execution for Dictionary symbol keys, string keys, and lookup., ActorVM executes Interval do block closures with positive and negative steps., ActorVM executes collect, select, and reject blocks., ActorVM authentic iteration semantics: do (values), keysDo (keys), assocsDo…, ActorVM OrderedCollection add, pop, first, last., ActorVM Interval reverse and asArray. (+1 more)

### Community 107 - "test_pi_class_harness_evolution.py"
Cohesion: 0.12
Nodes (16): Path, Verification suite for Milestone M16: Pi-Class Self-Mutable Harness Evolution.…, Verify `countTokens(Actor[#LLM], ...)`, shadow stubbing, and automatic…, Verify `#taskContract` enforces task post-conditions in Ring 2 without mutating…, Verify `spawnSubGoal` runs an isolated CoW child harness without polluting…, Verify runtime Cypher call-stack `[:OPERATES_ON]` edges, warm-image…, Verify `searchFile(Actor[#Host], ...)` on large files and KV-cache prefix…, Verify `Actor[#Host]` file I/O, shell execution, and Copy-on-Write VFS during… (+8 more)

### Community 108 - "TestParserAndBytecodeCaching"
Cohesion: 0.12
Nodes (11): _OptTestDriver, Unit Tests & Microbenchmarks for ActorII Runtime Optimizations. Covers: 1.…, Tests cached ivar lineage & Tier 2 bridge selector sets in ActorLinter., Tests precompiled regex helpers and multi-threaded safety across parser,…, Concurrent threads calling ValkyrieLLMClient must not race on token counters or…, 8 concurrent worker threads parsing, mutating ASTs, compiling, and linting…, Tests bounded LRU caching, mutation isolation, and cache hit speedups., TestAIClientAndConcurrencySafety (+3 more)

### Community 109 - "ActivePlannerBridge"
Cohesion: 0.18
Nodes (8): ActivePlannerBridge, _dead_end_id(), _normalize_signature(), Return concise self-documentation and Actor 4.1 usage examples., Active-Inference Counterfactual VM Tree Search bridge (`Actor[#Planner]`, 0 MB…, Check whether a candidate code/action matches a known `:ActorDeadEnd`., Return the active namespace for `:ActorDeadEnd` storage and recall., Persist a counterfactual `:ActorDeadEnd` node in Neo4j (with in-memory…

### Community 110 - "TestWorkspaceVerificationGuard"
Cohesion: 0.16
Nodes (8): Trim Step-1 hydrated Neo4j engram/episode context cleanly at line boundaries., Cap Step-1 hydrated Neo4j engram/episode context cleanly at line boundaries to…, _trim_engram_context(), MonkeyPatch, Path, Unit tests for Next-Wave Harness Enhancements: 1. Step-1 Prompt Trimming,…, TestStep1PromptTrimmingAndLazyTwins, TestWorkspaceVerificationGuard

### Community 111 - "memory_graph.py"
Cohesion: 0.17
Nodes (12): _compute_embedding(), _compute_embeddings_batch(), _cosine_similarity(), _embed_request_headers(), _extract_engram_graph_links(), Neo4j-Backed Computational Memory & Active Engram Subsystem (`Actor[#Memory]`).…, Batch-embed multiple strings in a single HTTP request with LRU caching; falls…, Retrieve top-K dated `:ActorEpisode` memories from Neo4j via hybrid `:8084`… (+4 more)

### Community 112 - "test_telegram_topic_isolation_and_engram_lockdown.py"
Cohesion: 0.13
Nodes (14): _compute_engram_source_sha256(), Compute a deterministic integrity digest (keyed HMAC-SHA256 when…, Path, Regression tests for: 1. `ActorMemoryGraph.saveEngram` under…, Verify `/context`, `/compact [N]`, `/clearscratch`, and `/new` operate strictly…, Verify `WHERE e.namespace = 'default' ... SET e.salience = ...` is allowed…, Verify `saveEngram` computes & passes `source_sha256` before hydration under…, Verify `recallEpisodes` ranks newer updates over older T1 turns and rewards… (+6 more)

### Community 113 - "TestDictionaryAdversarialStress"
Cohesion: 0.12
Nodes (9): Stress tests and edge cases for Dictionary and ActorDictionary., Colliding keys like 'key', '#key', Symbol('key'), Symbol('#key') must map to…, do must iterate over values; keysDo must iterate over keys; assocsDo over [k,…, Insert 5,000 key-value pairs, read all back, delete half, verify remainder., Modifying dictionary while iterating with do, keysDo, assocsDo should not crash., Looking up or removing non-existent keys returns None or False cleanly., Dictionary supports integer, float, and tuple keys., ActorDictionary VM globals synchronization, symbol key extraction, and volume. (+1 more)

### Community 114 - "test_web_protocols.py"
Cohesion: 0.20
Nodes (15): _make_minimal_jpeg(), MonkeyPatch, Path, Real-socket conformance & Actor 4.1 OOP tests for `Actor[#Protocols]`,…, Verify `probeHttp`/`probeMjpeg` catch raw `[uint32 len][JPEG]` TCP sockets AND…, Build a syntactically valid baseline JFIF (`SOI` + `APP0` + `SOF0` + `EOI`)…, Verify `probeRtsp` (`OPTIONS`+`DESCRIBE` SDP + TX1 `level_idc=0` detection) and…, Verify `Actor[#Protocols]` compiles cleanly, exposes RTSP send/receive & MJPEG… (+7 more)

### Community 115 - "ActorMutex"
Cohesion: 0.15
Nodes (10): ActorMutex, Wrap a concurrency primitive as a capability-gated `ActorBridgeObject`., Re-entrant mutex for synchronized updates of shared Actor state., lock(m[, timeoutMs])!! — acquire; false on timeout., tryLock(m)!! — non-blocking acquire., unlock(m)!! — release (only by the owning thread)., withLock(m, {...})!! — run a block (or callable) while holding the mutex., wrap_for_actor() (+2 more)

### Community 116 - "AnalogyEngineBridge"
Cohesion: 0.18
Nodes (7): AnalogyEngineBridge, _norm_sym(), Concise self-documentation of `Actor[#Analogy]` (`AnalogyEngineBridge`)., MAC/FAC Structural Analogy Engine bridge (`Actor[#Analogy]`, 0 MB VRAM)., Return the active namespace for causal graph storage and retrieval., Switch the active causal graph namespace., Store a named `:CausalEntity` graph in Neo4j (namespace-scoped) and local…

### Community 117 - "test_metacircular_self_mutation.py"
Cohesion: 0.14
Nodes (14): skipif, Tests for Milestone M15: True Metacircular Self-Mutable AgentHarness & Peer…, `evolve` blocks a broken self-patch in shadow mode, commits a valid self-patch,…, Verify `~/bin/ask-actorii` executes 1993 Actor bytecode and dumps harness…, Hot-patching `policyNote` and `transformAction` on `AgentHarness` alters `step`…, Verify `Actor[#Harness]` can use `evolve(Actor[#Harness], ...)` with live…, Hot-patching `buildStepPrompt` and calling `complete(Actor[#LLM], ...)` works…, Hot-patching `AgentHarness>>verifyOutcome` rejects an invalid result and… (+6 more)

### Community 118 - ".class_name"
Cohesion: 0.15
Nodes (7): Path, Return `(relevant_canonical_twins, include_oop_schema)` matched against `goal`., Return a goal-aware summary of live objects, relevant twin schemas, and a…, Statistically analyze an Actor code chunk and return its RiskTier or lint…, Return compact, environment-aware Actor 4.1 execution instructions for…, Guarded Ring 1 self-modification of `AgentHarness` (or subclass) with shadow…, Export a live class to `<fileout_dir>/<class_name>.act`.

### Community 119 - ".findAnalogies"
Cohesion: 0.19
Nodes (10): _normalize_graph_spec(), _py_to_actor_value(), MAC filter + FAC SME alignment across registered graphs (Neo4j + local…, Normalize graph input into canonical `(nodes, edges)` lists of dicts. Accepts:…, Normalize a relation label into a safe uppercase Cypher/SME identifier., Recursively convert Python dicts/lists/scalars into native Actor objects., MAC stage: extract compact structural signature & topological stats from…, FAC stage: run Gentner SME relational subgraph alignment & candidate inference… (+2 more)

### Community 120 - "hello"
Cohesion: 0.19
Nodes (11): hello(), Main module for Project ActorII., Return a greeting for the project., main(), Entry point for Project ActorII command-line usage., Run the ActorII main routine., Basic tests for Project ActorII., Test the hello function with a name. (+3 more)

### Community 121 - "TestEmpiricalNestedClosures"
Cohesion: 0.14
Nodes (8): Stress tests deeply nested closures (3+ levels) with Cell mutation., 3 levels of nested closures mutate shared outer variable via Cell., Variables defined at distinct lexical levels are captured and modified…, Triple nested do loop iterates 3 * 3 * 3 = 27 times mutating cell., Quadruple nested do loop iterates 2 * 2 * 2 * 2 = 16 times., Sibling closures created in the same frame share the identical Cell., Escaped block closure retains Cell across multiple invocations., TestEmpiricalNestedClosures

### Community 122 - "extract_and_normalize_actor_method"
Cohesion: 0.19
Nodes (12): extract_and_normalize_actor_method(), _extract_def_chunk_balanced(), Extract a `Def name(...) { ... }!!` chunk with brace-depth tracking (ignoring…, Clean and normalize LLM output into a valid 1993 Actor `Def ... !!` chunk., Remove closed `<think>...</think>`, orphan `...</think>`, and truncated…, Remove <think>...</think> blocks and markdown code fences from raw code…, _strip_thinking_and_fences(), _strip_thinking_only() (+4 more)

### Community 123 - "analogy_engine.py"
Cohesion: 0.22
Nodes (12): _cosine_counter(), _edge_rel_match(), _edge_rel_monomorphic_match(), _mac_similarity(), _parse_json_or_actor(), _profile_similarity(), Any, MAC/FAC Structural Analogy Engine (`Actor[#Analogy]`). Pure-CPU (0 MB GPU VRAM)… (+4 more)

### Community 124 - "_tokenize_with_spans"
Cohesion: 0.15
Nodes (12): _decode_fstring_literal(), _decode_string_literal(), _decode_triple_quoted_string(), _match_operator_symbol(), Tokenize actor language source code into `(token_type, token_value)` tuples., Decode `f"..."` or `f\"\"\"...\"\"\"` keeping `{ ... }` expression quotes…, Decode multi-line triple-quoted string literals (`\"\"\"...\"\"\"` or…, Decode string/char literals with standard C escape sequences in O(n) time. (+4 more)

### Community 125 - "clear_parser_caches"
Cohesion: 0.17
Nodes (9): clear_parser_caches(), get_parser_cache_stats(), _parse_actor_1993(), Parse source string as authentic 1993 Whitewater Actor 4.1., Clear all thread-safe parser and bytecode compilation LRU caches., Return a thread-safe snapshot of parser and bytecode cache hit/miss counters., Mutating returned AST nodes or bytecode lists must never corrupt cached entries., Verify cache size never exceeds `_PARSER_CACHE_MAXSIZE`. (+1 more)

### Community 126 - "TestVMClassLibraryIntegration"
Cohesion: 0.15
Nodes (7): Tests VM class table registration, execution, and action event dispatch., Simulate UI action dispatch from button into registered window action handler., Higher-order collection methods with VM block evaluation., Execute compiled Actor method utilizing OrderedCollection., Execute compiled Actor method utilizing Dictionary and Symbols., Execute compiled Actor method projecting Point3D to Point., TestVMClassLibraryIntegration

### Community 127 - "_sme_align"
Cohesion: 0.23
Nodes (12): EdgeTuple, MultiDiGraph, _build_nx_graph(), _extract_signature_dict(), _max_causal_chain_depth(), Construct a `networkx.MultiDiGraph` from normalized nodes and edges., Compute the longest simple directed path length (in edges) in `g`. Uses exact…, Compute the MAC structural signature dictionary for a normalized graph. (+4 more)

### Community 128 - ".atPut"
Cohesion: 0.17
Nodes (5): Authentic 1993 Actor order: put(self, anElement, aKey). Source:…, Authentic 1993 Actor order: add(self, aKey, anElement). Source:…, Merge entries from `other` (`Dictionary` or `dict`) in-place and return `self`., Transform values into a new Dictionary preserving keys (aligned with `do`…, Filter entries whose values do NOT satisfy `aBlock` into a new Dictionary.

### Community 129 - "TestMethodCompilationAndSlots"
Cohesion: 0.17
Nodes (7): Tests compilation of methods, parameter binding, and local slots., Slot 0 is self, parameters are 1..N, declared locals are N+1..M., Methods without an explicit ^ return self (LOAD_LOCAL 0, RETURN_VALUE 0)., A bare caret return (^;) explicitly returns self., Explicit ^expr returns the evaluated expression., Method with completely empty body safely returns self., TestMethodCompilationAndSlots

### Community 130 - "TestCollectionsAndSetHardening"
Cohesion: 0.17
Nodes (7): Adversarial tests for ActorCollection safe protocols and ActorSet., Verify that ActorCollection direct instantiation supports len() and size()…, Verify Set uniqueness, add, remove, and membership testing., Verify Set iteration, do() block execution, and copy., Verify Set is registered in Actor dictionary and VM global scope., Verify Set instantiation and operations directly in Actor bytecode., TestCollectionsAndSetHardening

### Community 131 - "TestActorMemoryGraphAndEngrams"
Cohesion: 0.17
Nodes (6): Verify `VMSandboxBridge.executeStepAction` auto-crystallizes user classes into…, Verify Engram B depending on Engram A hydrates transitively on cold reboot, and…, Verify Neo4j graph read/write, zero-token auto-crystallization, transitive…, Verify `cypherWriteWith` and `cypherQueryWith` using positional `$p1, $p2`…, Verify `/engrams`, `/schema`, and `/hydrate` in `ActorTUISession` and…, TestActorMemoryGraphAndEngrams

### Community 132 - "Any"
Cohesion: 0.22
Nodes (7): Any, _py_to_actor_value(), Query `:ActorDeadEnd` nodes for `goal` (namespace-scoped, Neo4j + in-memory…, Recursively convert Python dicts/lists/scalars into native Actor objects., Bind or rebind the live `ActorVM` used for `shadow_only=True` rollouts., Fast epistemic-vs-pragmatic policy recommendation for Ring-1 step control., _token_overlap()

### Community 133 - "_AtomTable"
Cohesion: 0.31
Nodes (6): _actor_action_to_sexpr(), _ast_node_to_sexpr(), _AtomTable, Bijective mapping between arbitrary Actor literals and stitch-safe S-expr atoms., Convert an `actorii.parser` AST node into a stitch-safe S-expression tree., Parse a single Actor 4.1 action/statement into a stitch-safe S-expression.

### Community 134 - ".collect"
Cohesion: 0.20
Nodes (5): Any, Authentic 1993 Interval 'in' test. Source: INTERVAL.CLS:95, Evaluate aBlock over each element. Returns the last number evaluated or self., Evaluate aBlock over each element and return collected elements., Convert interval to Array.

### Community 135 - ".post_event"
Cohesion: 0.20
Nodes (5): Handle an event, propagating to children if unhandled. First tries focused…, Handle mouse events on this button. Returns True if the event was handled., Handle mouse click events to toggle checkbox state., Handle keyboard events for text input., Post an event to the event queue.

### Community 136 - "run_self_evolution_suite"
Cohesion: 0.24
Nodes (8): Run the scripted self-evolution benchmark suite in an isolated sandbox and…, load_spec_file(), Path, Load one or many specs from JSON: an object, a list of objects, or `{"specs":…, Resolve `all` / comma list / list of ids (+ spec files) into `EvolutionSpec`s., render_markdown(), resolve_specs(), run_self_evolution_suite()

### Community 137 - "TestVMExecutionOfCompiledBytecode"
Cohesion: 0.20
Nodes (6): Verifies that bytecode compiled by the M2 compiler executes on ActorVM., ActorVM executes compiled addition and returns expected value., ActorVM correctly branches on compiled IfNode., ActorVM executes compiled INVOKE_PRIM max., ActorVM executes compiled INVOKE_PRIM fill., TestVMExecutionOfCompiledBytecode

### Community 138 - "TestCollectionPackagingAndImports"
Cohesion: 0.20
Nodes (6): Verify that collection modules can be imported directly in fresh Python…, Direct import of actorii.classes.collections without prior actorii.core import., Direct import of actorii.classes.dictionary without prior actorii.core import., Direct import of actorii.classes.interval without prior actorii.core import., Direct import of actorii.classes without prior actorii.core import., TestCollectionPackagingAndImports

### Community 139 - "resolve_default_endpoint_for_model"
Cohesion: 0.22
Nodes (8): _default_valkyrie_endpoints(), Route CPU/Ollama specialist models (`qwen2.5-coder*`, `*-cpu*`) to…, Resolve local Valkyrie primary + CPU specialist endpoints dynamically from env., Resolve optional API key for cloud or authenticated LLM endpoints., resolve_default_endpoint_for_model(), resolve_llm_api_key(), Verify `capabilities(Actor[#Sandbox])!!`, `/capabilities`, `/config`, and…, test_capability_vs_containment_matrix_and_multi_provider_config()

### Community 140 - "_transpile_xml_host_tool_call"
Cohesion: 0.40
Nodes (5): Parse an integer parameter defensively, returning `default` on non-integer LLM…, Transpile Qwen/Hermes `<function=...>` XML or `<tool_call>{JSON}</tool_call>`…, _safe_int(), _transpile_xml_host_tool_call(), test_xml_transpiler_handles_non_integer_params()

### Community 141 - "TestDictionary"
Cohesion: 0.22
Nodes (5): Tests KeyedCollection, Dictionary, and ActorDictionary., Symbol and string keys must resolve transparently to the same entry., In 1993 Whitewater Actor (DICTIONA.CLS:107), do iterates over VALUES!, ActorDictionary provides live sync with globals and hierarchy., TestDictionary

### Community 142 - "test_pathway_upgrades.py"
Cohesion: 0.25
Nodes (8): Path, Verification suite for the 3 Self-Implemented Novel Pathway Upgrades in…, Verify `formatStepHistory` pages out step results older than the 2 most recent…, Verify `readSymbol(Actor[#Host], path, symbol_name)` extracts exact AST…, Verify `_auto_verify_python_edit` flags regressions when passing tests drop and…, test_spec1_l1_result_paging(), test_spec2_ast_read_symbol(), test_spec3_godel_test_ratchet_and_undo()

### Community 143 - ".stats"
Cohesion: 0.25
Nodes (3): activeTasks(Actor[#Threads])!! — tasks currently executing., stats(Actor[#Threads])!! — submitted/completed/failed/cancelled counters., summary(Actor[#Threads])!! — one-line pool status.

### Community 144 - ".render"
Cohesion: 0.25
Nodes (4): Generate canvas drawing commands from pixel data. Creates JavaScript…, Render the window and all children to HTML5-ready format. Generates an HTML div…, Serialize pixel data as HTML-ready representation., Return a fully-formed, mobile-ready HTML5 document. Builds an interactive Actor…

### Community 145 - "TestDoesNotUnderstandAndJITSynthesis"
Cohesion: 0.25
Nodes (5): Custom LLM provider synthesizes a method once; subsequent calls run native…, Tests `doesNotUnderstand` message interception and dynamic JIT bytecode…, Classes defining `doesNotUnderstand` or 1993 `fail` intercept unknown messages., JIT synthesis generates 1993 Actor methods from live fields and caches bytecode…, TestDoesNotUnderstandAndJITSynthesis

### Community 146 - "test_network_topology_and_truth_guard.py"
Cohesion: 0.32
Nodes (7): MonkeyPatch, Path, Tests for `Actor[#Network]` (`NetworkTopology` + `NetworkTopologyBridge`) and…, Reproduce the exact `09:43` 'Yes please. That was what I was missing.'…, Verify `Actor[#Network]` (`whoOwnsIp`, `topologyMap`, `explainReachability`,…, test_network_topology_tailnet_ownership_and_relay_ssrf_guards(), test_zero_action_hallucination_guard_blocks_fabricated_install_and_allows_real_step()

### Community 147 - "TestCompileBytecode"
Cohesion: 0.25
Nodes (5): Direct tests of compile_to_bytecode function., Non-empty AST should produce bytecode., Bytecode should include class name as constant., Bytecode should include method names as constants., TestCompileBytecode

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

### Community 152 - "test_actor5_modernization.py"
Cohesion: 0.33
Nodes (5): Comprehensive Verification & Regression Suite for Actor 5.0 Modernization…, test_wave1_lexer_precedence_chunks_super_and_cow_rollback(), test_wave2_uniform_types_combinators_streams_and_codecs(), test_wave3_surface_syntax_loops_exceptions_and_untrappable_gas(), test_wave4_modules_fileout_and_gradual_type_linter()

### Community 154 - "CapturedVar"
Cohesion: 0.40
Nodes (3): CapturedVar, 3-tuple representing captured lexical variable (name, depth, outer_slot) with…, tuple

### Community 156 - "TestAgentAndJITSynthesisImagePersistence"
Cohesion: 0.40
Nodes (4): Path, Tests that JIT-synthesized bytecode methods and live `Agent` objects survive…, Save an image containing JIT-synthesized classes and stateful Agents; restore…, TestAgentAndJITSynthesisImagePersistence

### Community 157 - "TestLiveValkyrieLLMIntegration"
Cohesion: 0.40
Nodes (4): skipif, Live integration test against valkyrie's local GPU model on port 8080 (`gpt-…, Synthesize a real 1993 Actor method and query an Agent using live inference on…, TestLiveValkyrieLLMIntegration

### Community 160 - "_norm_sym"
Cohesion: 0.50
Nodes (3): _norm_sym(), Normalize an Actor Symbol or string into a plain Python string., Switch the active namespace for `:ActorDeadEnd` storage and recall.

### Community 161 - "make_live_provider"
Cohesion: 0.50
Nodes (4): make_live_provider(), Return a `(prompt, system_prompt, opts) -> reply` callable hitting an OpenAI-…, Verify `make_live_provider` sends `force_no_think` / `reasoning_effort` and…, test_make_live_provider_sends_no_think_flags_and_recovers_reasoning_only_reply()

### Community 162 - "TestFirstClassAgentAndSubclassing"
Cohesion: 0.50
Nodes (3): Tests the native `Agent` class, memory, tools, object inspection, and multi-…, Agents remember/recall facts, inspect live objects, invoke closure tools, and…, TestFirstClassAgentAndSubclassing

### Community 163 - ".test_parse_then_execute_simple"
Cohesion: 0.50
Nodes (3): Tests ActorVM execution with code parsed from source files., Full pipeline: parse source, compile, execute on VM., TestActorVMWithParsedCode

### Community 165 - "vm"
Cohesion: 0.40
Nodes (4): Add child widget to window (WINDOW.CLS:242 add)., fixture, threads_vm(), vm()

## Knowledge Gaps
- **1 isolated node(s):** `actorii`
  These have ≤1 connection - possible missing edges or undocumented components.
- **6 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `ActorVM` connect `ActorVM` to `vm.py`, `parse_actor`, `Opcode`, `Point`, `ThermoProTwin`, `CompiledMethod`, `ActorOrderedCollection`, `TestTier3CrossFeatureInteractions`, `TestTier2BoundaryCases`, `ActorWorkspace`, `compile_to_bytecode`, `actor_query`, `TestTier1FeatureCoverage`, `Any`, `BlockClosure`, `VMSandboxBridge`, `TaskPool`, `register_stdlib_extensions`, `AnsibleOpsBridge`, `Interval`, `ActorTUISession`, `WaylandDisplay`, `NetTransportBridge`, `test_actor_compiler.py`, `ActorIndexedCollection`, `._handle_call_method`, `actor_command`, `Agent`, `ActorInheritanceHierarchy`, `bootstrap_agent_harness`, `test_self_evolution_benchmark.py`, `harness/__init__.py`, `ActorFuture`, `SelfEvolutionRunner`, `WebSocketSurface`, `ConsolidatorBridge`, `TestEmpiricalDeepRecursion`, `ActorBridgeObject`, `self_evolution_bench.py`, `extract_actor_action`, `TestActor41VMSecurity`, `Dictionary`, `ActorGrammarGraph`, `ActorDictionary`, `test_bilby_security_hardening.py`, `Any`, `PortableMemoryPack`, `BlueZThermoProTransport`, `._build_append_only_messages`, `Any`, `wake_sleep.py`, `TestThreadsTwinActorCode`, `ActorChannel`, `_ENode`, `TestAssignmentAndIndexingCompilation`, `AtomicCounter`, `ActorFileOutManager`, `active_planner.py`, `test_bridge_twins_hardening.py`, `TestOpcodeSetExtensions`, `TestVMHardening`, `test_active_planner.py`, `TestVMClassLibraryAdversarialIntegration`, `TestParserAndBytecodeCaching`, `ActivePlannerBridge`, `TestWorkspaceVerificationGuard`, `test_telegram_topic_isolation_and_engram_lockdown.py`, `TestDictionaryAdversarialStress`, `ActorMutex`, `TestEmpiricalNestedClosures`, `TestVMClassLibraryIntegration`, `TestMethodCompilationAndSlots`, `TestCollectionsAndSetHardening`, `_AtomTable`, `TestVMExecutionOfCompiledBytecode`, `TestCollectionPackagingAndImports`, `TestDictionary`, `TestDoesNotUnderstandAndJITSynthesis`, `TestCompileBytecode`, `.simulateBranches`, `_FakeHTTPResponse`, `test_actor5_modernization.py`, `TestSelfCorrectingJitAndFileOut`, `.__init__`, `TestAgentAndJITSynthesisImagePersistence`, `TestLiveValkyrieLLMIntegration`, `TestFirstClassAgentAndSubclassing`, `.test_parse_then_execute_simple`, `vm`?**
  _High betweenness centrality (0.309) - this node is a cross-community bridge._
- **Why does `Dictionary` connect `Dictionary` to `vm.py`, `.atPut`, `ActorVM`, `Any`, `ThermoProTwin`, `CompiledMethod`, `ActorOrderedCollection`, `_AtomTable`, `Point`, `ActorWorkspace`, `TestDictionary`, `actor_query`, `Any`, `VMSandboxBridge`, `ReverseProxyTwin`, `TaskPool`, `BilbyTelegramGateway`, `register_stdlib_extensions`, `ASPSolverBridge`, `AnsibleOpsBridge`, `GreenboneTwin`, `ActorTUISession`, `NetTransportBridge`, `._handle_call_method`, `actor_command`, `Agent`, `bootstrap_agent_harness`, `TelegramBotTwin`, `harness/__init__.py`, `ActorFuture`, `register_classes`, `HostWorkspaceBridge`, `ConsolidatorBridge`, `ValkyrieSystemTwin`, `telegram_gateway.py`, `Any`, `LocalCoderBridge`, `host_bridge.py`, `PDFDocumentTwin`, `ActorMemoryGraph`, `ActorBenchSuite`, `ActorDictionary`, `BlueZThermoProTransport`, `Any`, `wake_sleep.py`, `ActorChannel`, `_ENode`, `AtomicCounter`, `twins.py`, `ReverseEngineeringTwin`, `active_planner.py`, `_ImageSerializer`, `.cypherQueryWith`, `ActivePlannerBridge`, `memory_graph.py`, `TestDictionaryAdversarialStress`, `ActorMutex`, `AnalogyEngineBridge`, `.findAnalogies`, `analogy_engine.py`?**
  _High betweenness centrality (0.087) - this node is a cross-community bridge._
- **Why does `Opcode` connect `Opcode` to `vm.py`, `parse_actor`, `TestMethodCompilationAndSlots`, `CompiledMethod`, `TestTier3CrossFeatureInteractions`, `TestVMExecutionOfCompiledBytecode`, `TestTier2BoundaryCases`, `ActorWorkspace`, `compile_to_bytecode`, `TestTier1FeatureCoverage`, `Any`, `Actor1993Parser`, `BlockClosure`, `VMSandboxBridge`, `TestCompileBytecode`, `CapturedVar`, `test_actor_compiler.py`, `._handle_call_method`, `.test_parse_then_execute_simple`, `ActorInheritanceHierarchy`, `harness/__init__.py`, `WebSocketSurface`, `TestAssignmentAndIndexingCompilation`, `ActorFileOutManager`, `TestOpcodeSetExtensions`, `_ImageSerializer`, `TestParserAndBytecodeCaching`?**
  _High betweenness centrality (0.070) - this node is a cross-community bridge._
- **Are the 163 inferred relationships involving `ActorVM` (e.g. with `ActorBridgeObject` and `ActorBridgeSecurityError`) actually correct?**
  _`ActorVM` has 163 INFERRED edges - model-reasoned connections that need verification._
- **Are the 81 inferred relationships involving `Dictionary` (e.g. with `Agent` and `ActorChannel`) actually correct?**
  _`Dictionary` has 81 INFERRED edges - model-reasoned connections that need verification._
- **Are the 4 inferred relationships involving `parse_actor()` (e.g. with `test_combined_code_and_premature_lookup_complete_keeps_code_and_drops_premature_stop()` and `.test_h3_linter_catches_actor_alias_string_key_and_global_overwrite()`) actually correct?**
  _`parse_actor()` has 4 INFERRED edges - model-reasoned connections that need verification._
- **Are the 68 inferred relationships involving `ActorArray` (e.g. with `ActorVM` and `BlockClosure`) actually correct?**
  _`ActorArray` has 68 INFERRED edges - model-reasoned connections that need verification._