"""Static AST & Bytecode Linter and Risk-Tier Classifier for ActorII (`actorii.guardrails.linter`).

Inspects 1993 Actor `CompiledMethod` bytecode and AST nodes before execution or
class attachment to enforce:
1. Bytecode Risk Classification:
   - Tier 0 (`READ_ONLY`): Pure computation / field reads (`GET_FIELD` only).
   - Tier 1 (`LOCAL_MUTATION`): Mutates receiver fields (`SET_FIELD`) or collections (`SET_INDEX`).
   - Tier 2 (`SYSTEM_OR_BRIDGE`): Mutates globals (`STORE_GLOBAL`), modifies system classes,
     or invokes `@actor_command` Tier 2 Python bridge methods.
2. Instance Variable (`ivar`) Schema Validation:
   - Verifies that every `self.<field>` (`GET_FIELD` / `SET_FIELD`) matches a declared
     ivar in the class hierarchy (or an existing field on the live receiver).
3. Protected System Class Guard:
   - Prevents accidental or LLM-hallucinated overwrites of core 1993 class methods
     on `Object`, `Collection`, `Array`, `Dictionary`, etc.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
import threading
from typing import Any, Dict, FrozenSet, List, Optional, Set, Tuple

from actorii.core import Symbol
from actorii.vm import CompiledMethod, Opcode

_LINTER_LOCK = threading.RLock()

_BUILTIN_TIER2_SELECTORS: FrozenSet[str] = frozenset(
    ("saveImage", "loadImage", "restoreImage", "snapshot")
)
_POOL_MUTATING_SELECTORS: FrozenSet[str] = frozenset(
    ("atPut", "put", "add", "removeKey", "remove", "removeAt", "clear", "pop", "popitem", "update", "setdefault")
)
_COLLECTION_VALID_SELECTORS: Dict[str, FrozenSet[str]] = {
    "OrderedCollection": frozenset((
        "add", "addFirst", "addLast", "allSatisfy", "anySatisfy", "asArray",
        "asOrderedCollection", "asSet", "asString", "at", "atOr", "atPut", "class",
        "className", "clear", "clone", "collect", "copy", "copyFrom", "count",
        "detect", "detectOr", "do", "equals", "error", "extract", "find", "first",
        "flatCollect", "hash", "includes", "indexOf", "init", "inject", "insert",
        "insertAt", "inspect", "isEmpty", "isKindOf", "isNil", "isSame", "join", "keysDo",
        "kindOf", "last", "maxVal", "mean", "minVal", "notNil", "pop", "print",
        "printString", "push", "put", "reduce", "reject", "remove", "removeAt", "removeFirst",
        "removeLast", "respondsTo", "reverse", "select", "size", "slice", "sort", "sortBy",
        "sorted", "sum", "toJson", "unique", "yourself",
        "==", "!=", "<>", "=", "===",
    )),
    "Array": frozenset((
        "allSatisfy", "anySatisfy", "asArray", "asOrderedCollection", "asSet",
        "asString", "at", "atOr", "atPut", "class", "className", "clone", "collect",
        "copy", "copyFrom", "count", "detect", "detectOr", "do", "equals", "error",
        "extract", "fill", "find", "first", "flatCollect", "hash", "includes", "indexOf",
        "init", "inject", "inspect", "isEmpty", "isKindOf", "isNil", "isSame", "join",
        "keysDo", "kindOf", "last", "maxVal", "mean", "minVal", "notNil", "print",
        "printString", "put", "reduce", "reject", "respondsTo", "reverse", "select", "size", "slice", "sort",
        "sortBy", "sorted", "sum", "toJson", "unique", "yourself",
        "==", "!=", "<>", "=", "===",
    )),
    "Dictionary": frozenset((
        "add", "allSatisfy", "anySatisfy", "asArray", "asOrderedCollection",
        "asSet", "asString", "assocsDo", "at", "atOr", "atPut", "class", "className", "clear",
        "clone", "collect", "copy", "count", "detect", "detectOr",
        "do", "equals", "error", "extract", "first", "get", "hash", "includes", "includesKey",
        "init", "inject", "inspect", "isEmpty", "isKindOf", "isNil", "isSame", "keys",
        "keysAndValuesDo", "keysDo", "kindOf", "last", "merge", "notNil", "print",
        "printString", "put", "reduce", "reject", "remove", "removeAt", "removeKey", "respondsTo", "select",
        "size", "toJson", "values", "yourself",
        "==", "!=", "<>", "=", "===",
    )),
}
_COLLECTION_SELECTOR_SUGGESTIONS: Dict[str, str] = {
    "OrderedCollection": "Use `add(col, v)`, `at(col, i)`, `atPut(col, i, v)`, `size(col)`, `isEmpty(col)`, `find(col, v)` / `indexOf(col, v)` (returns -1 if absent), `remove(col, v)`, `removeAt(col, i)`, `first(col)`, `last(col)`.",
    "Array": "Use `at(arr, i)`, `atPut(arr, i, v)`, `size(arr)`, `find(arr, v)` / `indexOf(arr, v)` (returns -1 if absent), `copyFrom(arr, s, e)`, `reverse(arr)`.",
    "Dictionary": "Use `at(dict, key)`, `atPut(dict, key, val)`, `includesKey(dict, key)`, `keys(dict)`, `values(dict)`, `removeKey(dict, key)`, `size(dict)`, `isEmpty(dict)`.",
}
_CALL_OPCODES: FrozenSet[Any] = frozenset(
    (Opcode.CALL_METHOD, Opcode.CALL_EARLY, Opcode.CALL_GLOBAL)
)
_MUTABLE_SCRAPER_CLASSES: FrozenSet[str] = frozenset(
    (
        "WebScraper",
        "ProductLearner",
        "ProtocolSpec",
        "HttpProtocolSpec",
        "SseProtocolSpec",
        "WebSocketProtocolSpec",
        "MjpegStreamProtocolSpec",
        "HlsStreamProtocolSpec",
        "RtspStreamProtocolSpec",
        "ProtocolSuite",
        "NetworkNode",
        "PortRelayRoute",
        "NetworkTopology",
    )
)
_SORTED_RING1_HARNESS_SELECTORS: List[str] = [
    "buildStepPrompt",
    "instructionBlock",
    "invokeModel",
    "parseModelReply",
    "policyNote",
    "selectEngramContext",
    "selectGrammarContext",
    "transformAction",
    "verifyOutcome",
]


class RiskTier(IntEnum):
    """Risk classification for Actor bytecode chunks and methods."""

    TIER_0_READ_ONLY = 0
    TIER_1_LOCAL_MUTATION = 1
    TIER_2_SYSTEM_OR_BRIDGE = 2


PROTECTED_SYSTEM_CLASSES: Set[str] = {
    "Object",
    "Collection",
    "IndexedCollection",
    "KeyedCollection",
    "Array",
    "OrderedCollection",
    "List",
    "Dictionary",
    "Interval",
    "Point",
    "Point3D",
    "Rect",
    "Set",
    "String",
    "Int",
    "Float",
    "Agent",
    "WindowsObject",
    "Window",
    "Dialog",
    "Control",
    "Button",
    "TextField",
    "Checkbox",
    "LLMBridge",
    "HostWorkspaceBridge",
    "VMReflectionBridge",
    "VMSandbox",
    "ActorGrammarGraph",
    "ActorMemoryGraph",
    "ActorBenchSuite",
    "ValkyrieSystemTwin",
    "SmartLightTwin",
    "PantryGraphTwin",
    "ThermoProTwin",
    "ThermometerUI",
    "GreenboneTwin",
    "ReverseEngineeringTwin",
    "ReverseProxyTwin",
    "JetsonEdgeTwin",
    "TelegramBotTwin",
    "NetTransportBridge",
    "PDFDocumentTwin",
    "WebScraper",
    "ProductLearner",
    "ProtocolSpec",
    "HttpProtocolSpec",
    "SseProtocolSpec",
    "WebSocketProtocolSpec",
    "MjpegStreamProtocolSpec",
    "HlsStreamProtocolSpec",
    "RtspStreamProtocolSpec",
    "ProtocolSuite",
    "NetworkTopologyBridge",
    "NetworkNode",
    "PortRelayRoute",
    "NetworkTopology",
    "ThreadPool",
    "Future",
    "Channel",
    "Mutex",
    "AtomicCounter",
    "ASPSolverBridge",
    "AnalogyEngineBridge",
    "ActivePlannerBridge",
    "ConsolidatorBridge",
    "LocalCoderBridge",
    "AnsibleOpsBridge",
    "UndefinedObject",
    "Boolean",
    "Symbol",
    "Block",
    "Error",
    "StringStream",
    "Json",
    "RegExp",
    "Math",
    "DateTime",
    "Module",
    "CodecBridge",
    "ActorRef",
    "VatSupervisor",
}

SYNTHESIZABLE_TWIN_CLASSES: Set[str] = {
    "ThermoProTwin",
    "ThermometerUI",
    "SmartLightTwin",
}

RING1_MUTABLE_HARNESS_SELECTORS: Set[str] = {
    "policyNote",
    "selectEngramContext",
    "selectGrammarContext",
    "instructionBlock",
    "buildStepPrompt",
    "invokeModel",
    "parseModelReply",
    "transformAction",
    "verifyOutcome",
}

PROTECTED_POOL_SINGLETONS: Set[str] = {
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
    "Greenbone",
    "GVM",
    "ReverseEngineer",
    "REA",
    "Telegram",
    "Proxy",
    "Jetson",
    "Net",
    "Web",
    "PDF",
    "ProductLearner",
    "Protocols",
    "NetTopo",
    "Network",
    "Threads",
    "Codecs",
    "Vats",
    "Solver",
    "Analogy",
    "Planner",
    "Consolidator",
    "Coder",
    "Ops",
}


class ActorGuardrailError(RuntimeError):
    """Base exception raised when a guardrail policy blocks code compilation or execution."""


class ProtectedClassError(ActorGuardrailError):
    """Raised when attempting to overwrite a method on a protected system class."""


class OpcodeBudgetExceededError(ActorGuardrailError):
    """Raised when VM execution exceeds the configured `max_opcodes` gas budget."""


@dataclass
class LintIssue:
    """Single static analysis finding on an Actor method or bytecode chunk."""

    code: str
    severity: str  # "error" or "warning"
    message: str
    class_name: str = ""
    selector: str = ""


@dataclass
class LintReport:
    """Complete static analysis & risk classification report for a `CompiledMethod`."""

    class_name: str
    selector: str
    risk_tier: RiskTier
    issues: List[LintIssue] = field(default_factory=list)
    read_fields: List[str] = field(default_factory=list)
    written_fields: List[str] = field(default_factory=list)
    called_selectors: List[str] = field(default_factory=list)
    globals_written: List[str] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not any(i.severity == "error" for i in self.issues)

    @property
    def errors(self) -> List[LintIssue]:
        return [i for i in self.issues if i.severity == "error"]


def _extract_method_call_name(const_val: Any) -> str:
    if isinstance(const_val, dict):
        return str(const_val.get("method") or const_val.get("name") or "")
    if hasattr(const_val, "method"):
        return str(getattr(const_val, "method"))
    if hasattr(const_val, "name"):
        return str(getattr(const_val, "name"))
    if isinstance(const_val, str):
        return const_val
    return ""


def _walk_instructions_and_blocks(
    instructions: List[Tuple[Any, int]],
    constants: List[Any],
) -> List[Tuple[Tuple[Any, int], List[Any]]]:
    """Yield `(instruction, active_constants)` across a method and any nested blocks."""
    collected: List[Tuple[Tuple[Any, int], List[Any]]] = []
    for inst in instructions:
        collected.append((inst, constants))
        op, arg = inst
        if op == Opcode.MAKE_BLOCK and 0 <= arg < len(constants):
            block_desc = constants[arg]
            b_insts = getattr(block_desc, "instructions", None)
            b_consts = getattr(block_desc, "constants", None) or constants
            if b_insts:
                collected.extend(_walk_instructions_and_blocks(b_insts, b_consts))
    return collected


class ActorLinter:
    """Static bytecode and schema analyzer for ActorII."""

    def __init__(
        self,
        vm: Any,
        *,
        strict_ivars: bool = True,
        protect_system_classes: bool = False,
    ) -> None:
        self.vm = vm
        self.strict_ivars = strict_ivars
        self.protect_system_classes = protect_system_classes
        self._tier2_selector_cache: Optional[Set[str]] = None
        self._allowed_fields_cache: Dict[str, Set[str]] = {}

    def collect_allowed_fields(
        self, class_name: str, receiver: Optional[Any] = None
    ) -> Set[str]:
        """Collect all declared `ivars` in `class_name` lineage plus live receiver fields."""
        with _LINTER_LOCK:
            base_allowed = self._allowed_fields_cache.get(class_name)
            if base_allowed is None:
                base_allowed = set()
                if hasattr(self.vm, "_collect_class_ivars") and class_name:
                    base_allowed.update(self.vm._collect_class_ivars(class_name))
                self._allowed_fields_cache[class_name] = base_allowed

            if receiver is None:
                return set(base_allowed)

            allowed = set(base_allowed)
            if hasattr(receiver, "_fields") and isinstance(receiver._fields, dict):
                allowed.update(str(k) for k in list(receiver._fields.keys()))
            if hasattr(receiver, "_bridge_specs") and isinstance(receiver._bridge_specs, dict):
                allowed.update(str(k) for k in list(receiver._bridge_specs.keys()))

            return allowed

    def _get_tier2_bridge_selectors(self) -> Set[str]:
        """Build or return cached set of Tier 2 bridge command selectors on `self.vm`."""
        with _LINTER_LOCK:
            if self._tier2_selector_cache is not None:
                return self._tier2_selector_cache
            tier2: Set[str] = set(_BUILTIN_TIER2_SELECTORS)
            hierarchy = getattr(self.vm, "hierarchy", None)
            if hierarchy is not None and hasattr(hierarchy, "_classes"):
                for cls in list(hierarchy._classes.values()):
                    specs = getattr(cls, "bridge_specs", None)
                    if isinstance(specs, dict):
                        for sel, spec in list(specs.items()):
                            if getattr(spec, "tier", 0) >= 2:
                                tier2.add(str(sel))
            if isinstance(getattr(self.vm, "global_vars", None), dict):
                actor_dict = self.vm.global_vars.get("Actor", {})
                if isinstance(actor_dict, dict):
                    for obj in list(actor_dict.values()):
                        b_specs = getattr(obj, "_bridge_specs", None)
                        if isinstance(b_specs, dict):
                            for sel, spec in list(b_specs.items()):
                                if getattr(spec, "tier", 0) >= 2:
                                    tier2.add(str(sel))
            self._tier2_selector_cache = tier2
            return tier2

    def _is_tier2_bridge_selector(self, selector: str) -> bool:
        """Check whether `selector` corresponds to a registered Tier 2 `@actor_command`."""
        if selector in self._get_tier2_bridge_selectors():
            return True
        with _LINTER_LOCK:
            if isinstance(getattr(self.vm, "global_vars", None), dict):
                actor_dict = self.vm.global_vars.get("Actor", {})
                if isinstance(actor_dict, dict):
                    for obj in list(actor_dict.values()):
                        if hasattr(obj, "get_member_tier"):
                            tier = obj.get_member_tier(selector)
                            if tier is not None and tier >= 2:
                                if self._tier2_selector_cache is not None:
                                    self._tier2_selector_cache.add(selector)
                                return True
        return False

    def lint_method(
        self,
        compiled_method: CompiledMethod,
        *,
        class_name: Optional[str] = None,
        receiver: Optional[Any] = None,
        is_overwrite_check: bool = True,
    ) -> LintReport:
        """Analyze a `CompiledMethod` for ivar schema compliance, protected rings, and risk tier."""
        target_cls = class_name or compiled_method.class_name or "Object"
        selector = compiled_method.name

        read_fields: List[str] = []
        read_fields_set: Set[str] = set()
        written_fields: List[str] = []
        written_fields_set: Set[str] = set()
        called_selectors: List[str] = []
        called_selectors_set: Set[str] = set()
        globals_written: List[str] = []
        globals_written_set: Set[str] = set()
        issues: List[LintIssue] = []

        lock_singletons = bool(getattr(self.vm, "lock_system_singletons", False))

        # 1. Protected system class check & Ring 1 AgentHarness kernel guard
        if is_overwrite_check and self.protect_system_classes:
            if target_cls in PROTECTED_SYSTEM_CLASSES:
                if target_cls not in _MUTABLE_SCRAPER_CLASSES or lock_singletons:
                    cls_obj = self.vm.hierarchy.get(target_cls) if hasattr(self.vm, "hierarchy") else None
                    if cls_obj is not None and cls_obj.has_method(selector):
                        issues.append(
                            LintIssue(
                                code="SYS_PROTECTED_CLASS",
                                severity="error",
                                message=f"Cannot overwrite existing method '{selector}' on protected system class '{target_cls}'.",
                                class_name=target_cls,
                                selector=selector,
                            )
                        )
            elif target_cls == "AgentHarness" and lock_singletons:
                import os as _os

                if _os.environ.get("ACTORII_DISABLE_SELF_EVOLVE") == "1":
                    issues.append(
                        LintIssue(
                            code="SYS_PROTECTED_CLASS",
                            severity="error",
                            message=(
                                f"Self-evolution disabled (`ACTORII_DISABLE_SELF_EVOLVE=1`): "
                                f"cannot modify 'AgentHarness>>{selector}'."
                            ),
                            class_name=target_cls,
                            selector=selector,
                        )
                    )
                elif selector not in RING1_MUTABLE_HARNESS_SELECTORS:
                    cls_obj = self.vm.hierarchy.get(target_cls) if hasattr(self.vm, "hierarchy") else None
                    if cls_obj is not None and cls_obj.has_method(selector):
                        issues.append(
                            LintIssue(
                                code="SYS_PROTECTED_CLASS",
                                severity="error",
                                message=(
                                    f"Cannot overwrite core Ring 1 kernel method 'AgentHarness>>{selector}'. "
                                    f"Only cognitive hooks {_SORTED_RING1_HARNESS_SELECTORS} may be hot-patched."
                                ),
                                class_name=target_cls,
                                selector=selector,
                            )
                        )

        # 2. Walk bytecode instructions (including nested blocks)
        all_ops = _walk_instructions_and_blocks(
            compiled_method.instructions,
            compiled_method.constants,
        )

        has_index_mutation = False
        has_global_Actor_mutation = False
        has_tier2_call = False
        check_singleton_lock = self.protect_system_classes and lock_singletons

        # Lightweight symbolic stack + local type/const tracker for exact receiver/key analysis
        # (eliminates both 4-op lookback bypasses and false-positive Actor[#X] escalations).
        sym_stack: List[Tuple[str, Any]] = []
        local_consts: Dict[int, str] = {}
        local_types: Dict[int, str] = {}
        method_params = list(getattr(compiled_method, "params", None) or [])
        method_locals_list = list(getattr(compiled_method, "locals", None) or [])
        first_loc_slot = 1 + len(method_params)

        # Seed local_types from `self` and any gradual type annotations (:TypeName) on params/locals!
        if target_cls and target_cls not in ("Object", "<Chunk>"):
            local_types[0] = target_cls
        cm_param_types = getattr(compiled_method, "param_types", None) or {}
        cm_local_types = getattr(compiled_method, "local_types", None) or {}
        for p_idx, p_nm in enumerate(method_params, start=1):
            if p_nm in cm_param_types:
                local_types[p_idx] = str(cm_param_types[p_nm]).split("[", 1)[0]
        for l_idx, l_nm in enumerate(method_locals_list, start=first_loc_slot):
            if l_nm in cm_local_types:
                local_types[l_idx] = str(cm_local_types[l_nm]).split("[", 1)[0]

        cls_ivar_types: Dict[str, str] = {}
        hierarchy_obj = getattr(self.vm, "hierarchy", None)
        if hierarchy_obj is not None and hasattr(hierarchy_obj, "get") and target_cls:
            cur_c = target_cls
            seen_c: Set[str] = set()
            while cur_c and cur_c not in seen_c:
                seen_c.add(cur_c)
                c_obj = hierarchy_obj.get(cur_c)
                if c_obj is None:
                    break
                for iv_k, iv_t in (getattr(c_obj, "ivar_types", None) or {}).items():
                    cls_ivar_types.setdefault(str(iv_k), str(iv_t).split("[", 1)[0])
                bases_c = getattr(c_obj, "_bases", ())
                cur_c = bases_c[0] if bases_c else ""

        # Identify basic-block jump targets so transient sym_stack states do not bleed across control-flow joins
        branch_target_pcs: Set[int] = set()
        for b_idx, ((b_op, b_arg), _) in enumerate(all_ops):
            if b_op in (
                Opcode.JMP,
                Opcode.JMP_IF_FALSE,
                Opcode.JMP_IF_TRUE,
                Opcode.POP_JUMP_IF_FALSE,
                Opcode.POP_JUMP_IF_TRUE,
            ) and isinstance(b_arg, int) and 0 <= b_arg < len(all_ops):
                branch_target_pcs.add(b_arg)

        def _local_name_for_slot(slot: int) -> str:
            if slot == 0:
                return "self"
            if 1 <= slot < first_loc_slot:
                return str(method_params[slot - 1])
            loc_i = slot - first_loc_slot
            if 0 <= loc_i < len(method_locals_list):
                return str(method_locals_list[loc_i])
            return f"local_{slot}"

        def _pop_sym() -> Tuple[str, Any]:
            return sym_stack.pop() if sym_stack else ("unknown", None)

        def _resolve_key_sym(tok: Tuple[str, Any]) -> Optional[str]:
            kind, val = tok
            if kind == "const" and isinstance(val, str):
                return val.lstrip("#")
            if kind == "local" and isinstance(val, int) and val in local_consts:
                return local_consts[val].lstrip("#")
            return None

        def _call_arity(c_val: Any) -> int:
            for attr in ("arg_count", "args", "arity"):
                v = getattr(c_val, attr, None)
                if isinstance(v, int):
                    return max(0, v)
            if isinstance(c_val, dict):
                for key in ("arg_count", "args", "arity"):
                    v = c_val.get(key)
                    if isinstance(v, int):
                        return max(0, v)
            return 0

        for idx_op, ((op, arg), consts) in enumerate(all_ops):
            if idx_op in branch_target_pcs and op != Opcode.SETUP_TRY:
                sym_stack.clear()
            const_val = consts[arg] if 0 <= arg < len(consts) else None

            if op == Opcode.PUSH_GLOBAL and isinstance(const_val, str):
                sym_stack.append(("global", const_val))
                if const_val == "pass" and self.strict_ivars:
                    issues.append(
                        LintIssue(
                            code="LINT_PYTHONISM_PASS",
                            severity="error",
                            message=(
                                f"Method '{target_cls}>>{selector}' uses Python keyword 'pass', which is not valid in 1993 Actor "
                                "(omit empty else branches or use `nil;`)."
                            ),
                            class_name=target_cls,
                            selector=selector,
                        )
                    )
            elif op == Opcode.LOAD_CONST:
                sym_stack.append(("const", const_val))
            elif op == Opcode.PUSH_LOCAL and isinstance(arg, int):
                sym_stack.append(("local", arg))
            elif op == Opcode.PUSH_STR and isinstance(arg, int):
                st = getattr(compiled_method, "string_table", None) or []
                if 0 <= arg < len(st):
                    sym_stack.append(("const", str(st[arg])))
                else:
                    sym_stack.append(("scalar", arg))
            elif op in (Opcode.PUSH_INT, Opcode.PUSH_NULL, Opcode.PUSH_OBJ):
                sym_stack.append(("scalar", arg))
            elif op == Opcode.POP:
                _pop_sym()
            elif op == Opcode.POP_N and isinstance(arg, int):
                for _ in range(max(0, arg)):
                    _pop_sym()
            elif op == Opcode.DUP:
                sym_stack.append(sym_stack[-1] if sym_stack else ("unknown", None))
            elif op == Opcode.STORE_LOCAL and isinstance(arg, int):
                rhs = _pop_sym()
                if rhs[0] == "const" and isinstance(rhs[1], str):
                    local_consts[arg] = rhs[1]
                    local_types.pop(arg, None)
                elif rhs[0] == "new_instance" and isinstance(rhs[1], str):
                    local_types[arg] = rhs[1]
                    local_consts.pop(arg, None)
                elif rhs[0] == "bridge_singleton" and isinstance(rhs[1], str):
                    local_types[arg] = f"__Bridge:{rhs[1]}"
                    local_consts.pop(arg, None)
                elif rhs == ("global", "Actor"):
                    local_types[arg] = "__ActorPool__"
                    local_consts.pop(arg, None)
                else:
                    local_consts.pop(arg, None)
                    # Preserve explicit gradual type annotation on slot if present
                    slot_nm = _local_name_for_slot(arg)
                    ann_t = cm_param_types.get(slot_nm) or cm_local_types.get(slot_nm)
                    if ann_t:
                        local_types[arg] = str(ann_t).split("[", 1)[0]
                    else:
                        local_types.pop(arg, None)
                if (
                    self.strict_ivars
                    and rhs[0] == "atput_result"
                    and (rhs[1] == ("local", arg) or rhs[1] == ("new_instance", "Dictionary"))
                ):
                    loc_nm = _local_name_for_slot(arg)
                    issues.append(
                        LintIssue(
                            code="LINT_ATPUT_REASSIGN_TRAP",
                            severity="error",
                            message=(
                                f"Method '{target_cls}>>{selector}' assigns the return value of `atPut(...)` back to '{loc_nm}'. "
                                f"`atPut(dict, #key, val)` mutates in-place and returns `val` (NOT the Dictionary) — "
                                f"call `atPut({loc_nm}, key, val);` as a standalone statement instead."
                            ),
                            class_name=target_cls,
                            selector=selector,
                        )
                    )
            elif op == Opcode.GET_INDEX:
                key_tok = _pop_sym()
                recv_tok = _pop_sym()
                if (
                    self.strict_ivars
                    and key_tok[0] == "const"
                    and (
                        isinstance(key_tok[1], Symbol)
                        or (isinstance(key_tok[1], str) and key_tok[1].startswith("#"))
                    )
                    and recv_tok[0] == "local"
                    and local_types.get(recv_tok[1]) in ("Array", "OrderedCollection")
                ):
                    loc_nm = _local_name_for_slot(recv_tok[1])
                    issues.append(
                        LintIssue(
                            code="LINT_SYMBOL_ARRAY_INDEX",
                            severity="error",
                            message=(
                                f"Method '{target_cls}>>{selector}' indexes {local_types[recv_tok[1]]} '{loc_nm}' with symbol '{key_tok[1]!r}'. "
                                "Arrays/OrderedCollections require 0-based integer indices; use a Dictionary (`at(dict, #key)`) for symbol keys."
                            ),
                            class_name=target_cls,
                            selector=selector,
                        )
                    )
                is_actor_pool_get = recv_tok == ("global", "Actor") or (
                    recv_tok[0] == "local"
                    and isinstance(recv_tok[1], int)
                    and local_types.get(recv_tok[1]) == "__ActorPool__"
                )
                pool_sym = _resolve_key_sym(key_tok) if is_actor_pool_get else None
                if pool_sym:
                    sym_stack.append(("bridge_singleton", pool_sym))
                else:
                    sym_stack.append(("unknown", None))
            elif op == Opcode.GET_FIELD and isinstance(const_val, str):
                recv_f = _pop_sym()
                iv_t = cls_ivar_types.get(const_val) if (recv_f == ("local", 0)) else None
                if iv_t:
                    sym_stack.append(("new_instance", iv_t))
                else:
                    sym_stack.append(("field", const_val))
                if const_val not in read_fields_set:
                    read_fields_set.add(const_val)
                    read_fields.append(const_val)
            elif op == Opcode.SET_FIELD and isinstance(const_val, str):
                _pop_sym()
                _pop_sym()
                if const_val not in written_fields_set:
                    written_fields_set.add(const_val)
                    written_fields.append(const_val)
            elif op in (Opcode.STORE_GLOBAL, Opcode.STORE_NAME) and isinstance(const_val, str):
                _pop_sym()
                if const_val not in globals_written_set:
                    globals_written_set.add(const_val)
                    globals_written.append(const_val)
                norm_g = const_val[1:] if const_val.startswith("#") else const_val
                if check_singleton_lock and (
                    norm_g == "Actor"
                    or norm_g in PROTECTED_POOL_SINGLETONS
                    or norm_g in PROTECTED_SYSTEM_CLASSES
                ):
                    has_global_Actor_mutation = True
                    issues.append(
                        LintIssue(
                            code="SYS_PROTECTED_SINGLETON",
                            severity="error",
                            message=f"Cannot overwrite protected global/singleton '{norm_g}'.",
                            class_name=target_cls,
                            selector=selector,
                        )
                    )
            elif op == Opcode.SET_INDEX:
                _val_tok = _pop_sym()
                key_tok = _pop_sym()
                recv_tok = _pop_sym()
                has_index_mutation = True
                is_actor_pool = recv_tok == ("global", "Actor") or (
                    recv_tok[0] == "local"
                    and isinstance(recv_tok[1], int)
                    and local_types.get(recv_tok[1]) == "__ActorPool__"
                )
                if is_actor_pool:
                    has_global_Actor_mutation = True
                    if check_singleton_lock:
                        sym_c = _resolve_key_sym(key_tok)
                        if sym_c is not None and sym_c in PROTECTED_POOL_SINGLETONS:
                            issues.append(
                                LintIssue(
                                    code="SYS_PROTECTED_SINGLETON",
                                    severity="error",
                                    message=f"Cannot overwrite protected system singleton 'Actor[#{sym_c}]'.",
                                    class_name=target_cls,
                                    selector=selector,
                                )
                            )
                        elif sym_c is None and key_tok[0] != "const":
                            issues.append(
                                LintIssue(
                                    code="SYS_PROTECTED_SINGLETON",
                                    severity="error",
                                    message="Cannot dynamically assign to `Actor[...]` with a non-literal key while singleton lock is enabled.",
                                    class_name=target_cls,
                                    selector=selector,
                                )
                            )
                sym_stack.append(("unknown", None))
            elif op in _CALL_OPCODES:
                sel = _extract_method_call_name(const_val)
                arity = _call_arity(const_val)
                call_args = [_pop_sym() for _ in range(arity)]
                call_args.reverse()
                recv_tok = _pop_sym() if op != Opcode.CALL_GLOBAL else ("global", sel)
                if sel:
                    if sel not in called_selectors_set:
                        called_selectors_set.add(sel)
                        called_selectors.append(sel)
                    # Compile-time selector & arity verification on known collection, bridge, and typed user classes
                    recv_cls: Optional[str] = None
                    recv_lbl = ""
                    bridge_key: Optional[str] = None
                    if recv_tok[0] == "bridge_singleton" and isinstance(recv_tok[1], str):
                        bridge_key = recv_tok[1]
                    elif recv_tok[0] == "local" and isinstance(recv_tok[1], int):
                        lt = local_types.get(recv_tok[1])
                        recv_lbl = f" '{_local_name_for_slot(recv_tok[1])}'"
                        if lt and lt.startswith("__Bridge:"):
                            bridge_key = lt.split(":", 1)[1]
                        else:
                            recv_cls = lt
                    elif recv_tok[0] == "new_instance" and isinstance(recv_tok[1], str):
                        recv_cls = recv_tok[1]

                    if self.strict_ivars:
                        if bridge_key and isinstance(getattr(self.vm, "global_vars", None), dict):
                            actor_pool = self.vm.global_vars.get("Actor", {})
                            b_obj = actor_pool.get(bridge_key) if isinstance(actor_pool, dict) else None
                            b_specs = getattr(b_obj, "_bridge_specs", None)
                            if isinstance(b_specs, dict):
                                std_sels = getattr(b_obj, "_STANDARD_OBJECT_SELECTORS", frozenset())
                                dyn_methods = getattr(b_obj, "_methods", {}) or {}
                                univ_sels = {
                                    "describe", "className", "printString", "inspect",
                                    "respondsTo", "equals", "hash", "yourself",
                                    "==", "!=", "<>", "=", "===", "isSame",
                                }
                                if (
                                    sel not in b_specs
                                    and sel not in dyn_methods
                                    and sel not in std_sels
                                    and sel not in univ_sels
                                ):
                                    issues.append(
                                        LintIssue(
                                            code="LINT_UNKNOWN_BRIDGE_SELECTOR",
                                            severity="error",
                                            message=(
                                                f"'{target_cls}>>{selector}' calls unexposed selector '{sel}' on `Actor[#{bridge_key}]` "
                                                f"({getattr(b_obj, 'class_name', bridge_key)}). Allowed: {sorted(b_specs.keys())}"
                                            ),
                                            class_name=target_cls,
                                            selector=selector,
                                        )
                                    )
                                elif sel in b_specs:
                                    sp = b_specs[sel]
                                    min_a = getattr(sp, "min_arity", None)
                                    max_a = getattr(sp, "max_arity", None)
                                    has_va = bool(getattr(sp, "has_varargs", False))
                                    kw_names = getattr(sp, "kwonly_names", ())
                                    eff_max = (max_a + (1 if kw_names else 0)) if max_a is not None else None
                                    if min_a is not None and arity < min_a:
                                        issues.append(
                                            LintIssue(
                                                code="LINT_ARITY_MISMATCH",
                                                severity="error",
                                                message=(
                                                    f"'{target_cls}>>{selector}' calls `{sel}(Actor[#{bridge_key}], ...)` with {arity} arg(s), "
                                                    f"but `{getattr(b_obj, 'class_name', bridge_key)}>>{sel}` requires at least {min_a}."
                                                ),
                                                class_name=target_cls,
                                                selector=selector,
                                            )
                                        )
                                    elif not has_va and eff_max is not None and arity > eff_max:
                                        issues.append(
                                            LintIssue(
                                                code="LINT_ARITY_MISMATCH",
                                                severity="error",
                                                message=(
                                                    f"'{target_cls}>>{selector}' calls `{sel}(Actor[#{bridge_key}], ...)` with {arity} arg(s), "
                                                    f"but `{getattr(b_obj, 'class_name', bridge_key)}>>{sel}` accepts at most {eff_max}."
                                                ),
                                                class_name=target_cls,
                                                selector=selector,
                                            )
                                        )
                        elif recv_cls in _COLLECTION_VALID_SELECTORS:
                            valid_sels = _COLLECTION_VALID_SELECTORS[recv_cls]
                            if sel not in valid_sels:
                                hierarchy = getattr(self.vm, "hierarchy", None)
                                has_in_vm = (
                                    hierarchy is not None
                                    and hasattr(hierarchy, "resolve_method")
                                    and hierarchy.resolve_method(recv_cls, sel) is not None
                                )
                                if not has_in_vm:
                                    issues.append(
                                        LintIssue(
                                            code="LINT_UNKNOWN_COLLECTION_SELECTOR",
                                            severity="error",
                                            message=(
                                                f"Method '{target_cls}>>{selector}' calls undefined selector '{sel}' on "
                                                f"{recv_cls}{recv_lbl} (unknown selectors silently return `nil` in Actor 4.1!). "
                                                f"{_COLLECTION_SELECTOR_SUGGESTIONS[recv_cls]}"
                                            ),
                                            class_name=target_cls,
                                            selector=selector,
                                        )
                                    )
                        elif recv_cls and hierarchy_obj is not None and hasattr(hierarchy_obj, "resolve_method"):
                            c_def = hierarchy_obj.get(recv_cls)
                            if c_def is not None and not getattr(c_def, "is_bridge_class", False):
                                resolved_m = hierarchy_obj.resolve_method(recv_cls, sel)
                                if isinstance(resolved_m, CompiledMethod) and arity != len(resolved_m.params):
                                    issues.append(
                                        LintIssue(
                                            code="LINT_ARITY_MISMATCH",
                                            severity="error",
                                            message=(
                                                f"'{target_cls}>>{selector}' calls `{sel}` on {recv_cls}{recv_lbl} with {arity} arg(s), "
                                                f"but `{recv_cls}>>{sel}` expects {len(resolved_m.params)} ({resolved_m.params})."
                                            ),
                                            class_name=target_cls,
                                            selector=selector,
                                        )
                                    )

                    # Receiver-aware Tier-2 check: pure non-bridge Actor classes calling same-named methods (e.g. `clear(dict)`, `write(stream, s)`)
                    # are local mutations (Tier 1), NOT Tier-2 bridge invocations!
                    is_known_pure_actor_recv = (
                        bridge_key is None
                        and recv_cls is not None
                        and (
                            recv_cls in ("Array", "OrderedCollection", "List", "Dictionary", "Set", "String", "StringStream", "Interval")
                            or (
                                hierarchy_obj is not None
                                and hierarchy_obj.get(recv_cls) is not None
                                and not getattr(hierarchy_obj.get(recv_cls), "is_bridge_class", False)
                            )
                        )
                    )
                    if not has_tier2_call and not is_known_pure_actor_recv and self._is_tier2_bridge_selector(sel):
                        if sel in _BUILTIN_TIER2_SELECTORS or not is_known_pure_actor_recv:
                            has_tier2_call = True
                    is_pool_recv = recv_tok == ("global", "Actor") or (
                        recv_tok[0] == "local"
                        and isinstance(recv_tok[1], int)
                        and local_types.get(recv_tok[1]) == "__ActorPool__"
                    )
                    if (
                        check_singleton_lock
                        and sel in _POOL_MUTATING_SELECTORS
                        and is_pool_recv
                    ):
                        has_global_Actor_mutation = True
                        if sel in ("clear", "pop", "popitem", "update", "setdefault"):
                            issues.append(
                                LintIssue(
                                    code="SYS_PROTECTED_SINGLETON",
                                    severity="error",
                                    message=f"Cannot mutate protected Actor[...] singleton pool via '{sel}'.",
                                    class_name=target_cls,
                                    selector=selector,
                                )
                            )
                        else:
                            cand_keys = [
                                _resolve_key_sym(a) for a in call_args[:2]
                            ]
                            bad_key = next(
                                (k for k in cand_keys if k is not None and (k in PROTECTED_POOL_SINGLETONS or k in PROTECTED_SYSTEM_CLASSES or k == "Actor")),
                                None,
                            )
                            if bad_key is not None:
                                issues.append(
                                    LintIssue(
                                        code="SYS_PROTECTED_SINGLETON",
                                        severity="error",
                                        message=f"Cannot mutate protected system singleton 'Actor[#{bad_key}]' via '{sel}'.",
                                        class_name=target_cls,
                                        selector=selector,
                                    )
                                )
                            elif not any(k is not None for k in cand_keys):
                                issues.append(
                                    LintIssue(
                                        code="SYS_PROTECTED_SINGLETON",
                                        severity="error",
                                        message=f"Cannot mutate protected Actor[...] pool with dynamic key via '{sel}'.",
                                        class_name=target_cls,
                                        selector=selector,
                                    )
                                )
                if sel == "new" and recv_tok[0] == "global" and isinstance(recv_tok[1], str):
                    sym_stack.append(("new_instance", recv_tok[1]))
                elif sel == "atPut":
                    sym_stack.append(("atput_result", recv_tok))
                else:
                    sym_stack.append(("unknown", None))
            elif op in (
                Opcode.BINARY_ADD,
                Opcode.BINARY_SUB,
                Opcode.BINARY_MUL,
                Opcode.BINARY_DIV,
                Opcode.BINARY_IDIV,
                Opcode.BINARY_MOD,
                Opcode.BINARY_BITAND,
                Opcode.BINARY_BITOR,
                Opcode.BINARY_BITXOR,
                Opcode.BINARY_IN,
                Opcode.BINARY_ASSOC,
                Opcode.BINARY_EQ,
                Opcode.BINARY_NE,
                Opcode.BINARY_LT,
                Opcode.BINARY_LE,
                Opcode.BINARY_GT,
                Opcode.BINARY_GE,
            ):
                _pop_sym()
                _pop_sym()
                sym_stack.append(("unknown", None))
            elif op == Opcode.INVOKE_PRIM:
                arity_p = _call_arity(const_val)
                for _ in range(arity_p):
                    _pop_sym()
                sym_stack.append(("scalar", None))
            elif op in (Opcode.JMP_IF_FALSE, Opcode.JMP_IF_TRUE, Opcode.POP_JUMP_IF_FALSE, Opcode.POP_JUMP_IF_TRUE):
                _pop_sym()
            elif op in (Opcode.RETURN_VALUE, Opcode.RETURN_BLOCK, Opcode.RAISE_ERR):
                _pop_sym()
            elif op == Opcode.SETUP_TRY:
                # At catch target pc, VM pushes the caught ActorError onto the operand stack
                sym_stack.append(("new_instance", "Error"))
            elif op == Opcode.POP_TRY:
                pass
            elif op in (Opcode.NEW_ARRAY, Opcode.MAKE_ARRAY):
                cnt = int(arg) if isinstance(arg, int) and arg >= 0 else 0
                for _ in range(cnt):
                    _pop_sym()
                sym_stack.append(("new_instance", "Array"))
            elif op == Opcode.MAKE_LIST:
                cnt = int(arg) if isinstance(arg, int) and arg >= 0 else 0
                for _ in range(cnt):
                    _pop_sym()
                sym_stack.append(("new_instance", "OrderedCollection"))
            elif op == Opcode.MAKE_DICT:
                cnt = int(arg) if isinstance(arg, int) and arg >= 0 else 0
                for _ in range(cnt * 2):
                    _pop_sym()
                sym_stack.append(("new_instance", "Dictionary"))
            elif op == Opcode.NEW_OBJ:
                sym_stack.append(("new_instance", str(const_val or "Object")))
            elif op == Opcode.MAKE_BLOCK:
                sym_stack.append(("block", arg))

        # 3. Validate declared instance variables (`ivars`) if class declares ivars
        if self.strict_ivars and (read_fields or written_fields):
            allowed_fields = self.collect_allowed_fields(target_cls, receiver=receiver)
            if allowed_fields:
                sorted_allowed: Optional[List[str]] = None
                for rf in read_fields:
                    if rf not in allowed_fields:
                        if sorted_allowed is None:
                            sorted_allowed = sorted(allowed_fields)
                        issues.append(
                            LintIssue(
                                code="LINT_UNDECLARED_IVAR",
                                severity="error",
                                message=(
                                    f"Method '{target_cls}>>{selector}' reads undeclared field 'self.{rf}'. "
                                    f"Allowed fields: {sorted_allowed}"
                                ),
                                class_name=target_cls,
                                selector=selector,
                            )
                        )
                for wf in written_fields:
                    if wf not in allowed_fields:
                        if sorted_allowed is None:
                            sorted_allowed = sorted(allowed_fields)
                        issues.append(
                            LintIssue(
                                code="LINT_UNDECLARED_IVAR",
                                severity="error",
                                message=(
                                    f"Method '{target_cls}>>{selector}' writes undeclared field 'self.{wf}'. "
                                    f"Allowed fields: {sorted_allowed}"
                                ),
                                class_name=target_cls,
                                selector=selector,
                            )
                        )

        # 3b. Compile-time Definite-Uninitialized Local Check (`| loc1, loc2`) — Must-Analysis (All-Paths Unassigned)
        # Flag `PUSH_LOCAL` ONLY when a local variable reaches `PUSH_LOCAL` with ZERO prior `STORE_LOCAL` on EVERY
        # acyclic forward path (`may_assigned` intersection/union):
        #   - Catches `loop while (i < cap) begin add(buf, 0); i := i + 1; endLoop;` (`i` is unassigned on entry into `PUSH_LOCAL`!)
        #   - Catches locals that are read without ever being assigned before that point
        #   - NEVER false-positives on correlated conditions like `if n >= 3 then a := ... endif; if n >= 4 then ... a ... endif;`!
        method_locals = list(getattr(compiled_method, "locals", None) or [])
        if self.strict_ivars and method_locals and target_cls != "<Chunk>":
            first_local_slot = 1 + len(getattr(compiled_method, "params", None) or [])
            max_local_slot = first_local_slot + len(method_locals)
            inst_list = list(getattr(compiled_method, "instructions", ()))
            n_inst = len(inst_list)
            if n_inst > 0:
                may_in: Dict[int, Set[int]] = {0: set()}
                worklist_pcs: List[int] = [0]
                while worklist_pcs:
                    pc = worklist_pcs.pop()
                    if not (0 <= pc < n_inst):
                        continue
                    cur_may = set(may_in.get(pc, set()))
                    op, arg = inst_list[pc]
                    out_may = set(cur_may)
                    if op == Opcode.STORE_LOCAL and isinstance(arg, int) and first_local_slot <= arg < max_local_slot:
                        out_may.add(arg)
                    if op in (Opcode.RETURN_VALUE, Opcode.RETURN, Opcode.RETURN_BLOCK, Opcode.HALT):
                        continue
                    succs: List[int] = []
                    if op == Opcode.JMP and isinstance(arg, int):
                        # Ignore backward loop-latch jumps (`arg <= pc`) so `i := i + 1` at the end of a loop
                        # does NOT mask `i` being uninitialized on iteration 0 of `loop while (i < cap)`!
                        if arg > pc:
                            succs.append(arg)
                    elif op in (
                        Opcode.JMP_IF_FALSE,
                        Opcode.JMP_IF_TRUE,
                        Opcode.POP_JUMP_IF_FALSE,
                        Opcode.POP_JUMP_IF_TRUE,
                        Opcode.SETUP_TRY,
                    ) and isinstance(arg, int):
                        if arg > pc:
                            succs.append(arg)
                        succs.append(pc + 1)
                    else:
                        succs.append(pc + 1)
                    for spc in succs:
                        if 0 <= spc < n_inst:
                            prev_set = may_in.get(spc)
                            if prev_set is None:
                                may_in[spc] = set(out_may)
                                worklist_pcs.append(spc)
                            elif not out_may.issubset(prev_set):
                                prev_set.update(out_may)
                                worklist_pcs.append(spc)

                flagged_local_slots: Set[int] = set()
                for pc, (op, arg) in enumerate(inst_list):
                    if (
                        op == Opcode.PUSH_LOCAL
                        and isinstance(arg, int)
                        and first_local_slot <= arg < max_local_slot
                        and pc in may_in
                        and arg not in may_in[pc]
                        and arg not in flagged_local_slots
                    ):
                        flagged_local_slots.add(arg)
                        loc_name = method_locals[arg - first_local_slot]
                        issues.append(
                            LintIssue(
                                code="LINT_UNINITIALIZED_LOCAL",
                                severity="error",
                                message=(
                                    f"Method '{target_cls}>>{selector}' reads local variable '{loc_name}' before assigning to it "
                                    f"(uninitialized Actor locals default to `nil`, not `0` — initialize `{loc_name} := 0;` first)."
                                ),
                                class_name=target_cls,
                                selector=selector,
                            )
                        )

        # 4. Determine Risk Tier
        if (
            globals_written
            or has_global_Actor_mutation
            or has_tier2_call
            or (target_cls in PROTECTED_SYSTEM_CLASSES and target_cls not in SYNTHESIZABLE_TWIN_CLASSES)
        ):
            risk_tier = RiskTier.TIER_2_SYSTEM_OR_BRIDGE
        elif written_fields or has_index_mutation or "setField" in called_selectors_set:
            risk_tier = RiskTier.TIER_1_LOCAL_MUTATION
        else:
            risk_tier = RiskTier.TIER_0_READ_ONLY

        return LintReport(
            class_name=target_cls,
            selector=selector,
            risk_tier=risk_tier,
            issues=issues,
            read_fields=read_fields,
            written_fields=written_fields,
            called_selectors=called_selectors,
            globals_written=globals_written,
        )
