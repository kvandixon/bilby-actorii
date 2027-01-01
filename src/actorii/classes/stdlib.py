"""Modern Actor 5.0 Standard Library & Zero-Dependency Codec/Math/Stream Primitives.

Provides first-class Ring-0 implementations registered into `ActorInheritanceHierarchy`:
- `ActorError` (`Error`): Catchable structured runtime error objects with multi-frame stack traces.
- `StringStream`: O(N) list-backed mutable string builder (`write`, `writeln`, `nl`, `contents`).
- `String` protocol: Deterministic 0-based `String` methods (`slice`, `split`, `join`, `trim`,
  `startsWith`, `endsWith`, `contains`, `indexOf`, `replace`, `lower`, `upper`, `lines`, `toInt`, `toFloat`).
- `Collection` combinators: `sort`, `sorted`, `sortBy`, `inject`, `detect`, `detectOr`,
  `anySatisfy`, `allSatisfy`, `count`, `sum`, `minVal`, `maxVal`, `mean`, `flatCollect`, `unique`, `atOr`.
- `Math` & `Float` methods: `abs`, `sqrt`, `round`, `floor`, `ceil`, `pow`, `exp`, `ln`, `log10`,
  `sin`, `cos`, `tan`, `atan2`, `clamp`, `sign`, `pi`, `e`.
- `Json`, `RegExp`, `DateTime`, and `CodecBridge` (`Actor[#Codecs]`): Native Tier-0 JSON/CSV/Base64/SHA256/HMAC
  and bounded regex matching without shelling out to Python subprocesses.
"""

from __future__ import annotations

import base64
import csv
from datetime import datetime, timezone
from functools import cmp_to_key
import hashlib
import hmac
import io
import json
import math
import re
import time
from typing import Any, Callable, Dict, Iterable, List, Optional

from actorii.bridge import actor_bridge, actor_query
from actorii.classes.collections import (
    ActorArray,
    ActorCollection,
    ActorOrderedCollection,
    ActorSet,
    _eval_block,
)
from actorii.classes.dictionary import ActorDictionary, Dictionary
from actorii.core import ActorClass, ActorObject, Symbol

_MAX_REGEX_INPUT_LEN = 2_000_000


class ActorError(ActorObject):
    """First-class Actor Error object passed to `catch` / `onDo` handlers."""

    def __init__(
        self,
        message: str = "",
        kind: str = "Error",
        *,
        failed_class: str = "",
        failed_selector: str = "",
        line: Optional[int] = None,
        stack_trace: Optional[List[Dict[str, Any]]] = None,
        cause: Optional[BaseException] = None,
    ):
        super().__init__()
        self._class_name = "Error"
        self.kind = str(kind or "Error")
        self.message = str(message or "")
        self.failed_class = str(failed_class or "")
        self.failed_selector = str(failed_selector or "")
        self.line = line
        self.stack_trace = list(stack_trace or [])
        self.cause = cause
        self._fields["kind"] = Symbol(self.kind)
        self._fields["message"] = self.message
        self._fields["failedClass"] = self.failed_class
        self._fields["failedSelector"] = self.failed_selector
        self._fields["line"] = self.line

    @classmethod
    def from_exception(cls, exc: BaseException, frame_info: Optional[Dict[str, Any]] = None) -> "ActorError":
        if isinstance(exc, ActorRaisedException):
            return exc.error_obj
        info = frame_info or {}
        return cls(
            message=str(exc),
            kind=type(exc).__name__,
            failed_class=str(info.get("failedClass", "")),
            failed_selector=str(info.get("failedSelector", "")),
            line=info.get("line"),
            stack_trace=info.get("stackTrace"),
            cause=exc,
        )

    def asString(self) -> str:
        loc = f" at {self.failed_class}>>{self.failed_selector}" if self.failed_class else ""
        ln = f":{self.line}" if self.line else ""
        return f"{self.kind}{loc}{ln}: {self.message}"

    def __repr__(self) -> str:
        return f"<{self.asString()}>"


class ActorRaisedException(RuntimeError):
    """Python exception wrapper carrying a first-class `ActorError` through the VM stack."""

    def __init__(self, error_obj: ActorError):
        super().__init__(error_obj.asString())
        self.error_obj = error_obj


class ActorModule(ActorObject):
    """Lexical Module / Namespace container isolating classes & bindings from flat `Actor[...]` collisions."""

    def __init__(self, name: str):
        super().__init__()
        self._class_name = "Module"
        self.name = str(name).lstrip("#")
        self._exports: Dictionary = Dictionary(16)
        self._private: Dictionary = Dictionary(16)
        self._fields["name"] = Symbol(self.name)
        self._fields["exports"] = self._exports

    def export(self, key: Any, val: Any) -> Any:
        self._exports.atPut(Symbol(str(key).lstrip("#")), val)
        return val

    def bindPrivate(self, key: Any, val: Any) -> Any:
        self._private.atPut(Symbol(str(key).lstrip("#")), val)
        return val

    def at(self, key: Any) -> Any:
        if self._exports.includesKey(key):
            return self._exports.at(key)
        return None

    def includesKey(self, key: Any) -> bool:
        return self._exports.includesKey(key)

    def exports(self) -> ActorArray:
        return ActorArray([Symbol(str(k).lstrip("#")) for k in self._exports.keys()])

    def asString(self) -> str:
        return f"Module(#{self.name}, exports={list(self._exports.keys())})"


class StringStream(ActorObject):
    """O(N) mutable string builder avoiding quadratic string concatenation in Actor loops."""

    def __init__(self, initial: str = ""):
        super().__init__()
        self._class_name = "StringStream"
        self._chunks: List[str] = [str(initial)] if initial else []
        self._len: int = len(initial) if initial else 0

    def write(self, text: Any) -> "StringStream":
        s = "nil" if text is None else str(text)
        if s:
            self._chunks.append(s)
            self._len += len(s)
        return self

    def nextPutAll(self, text: Any) -> "StringStream":
        return self.write(text)

    def writeln(self, text: Any = "") -> "StringStream":
        self.write(text)
        return self.nl()

    def nl(self) -> "StringStream":
        self._chunks.append("\n")
        self._len += 1
        return self

    def space(self) -> "StringStream":
        self._chunks.append(" ")
        self._len += 1
        return self

    def size(self) -> int:
        return self._len

    def isEmpty(self) -> bool:
        return self._len == 0

    def clear(self) -> "StringStream":
        self._chunks.clear()
        self._len = 0
        return self

    def contents(self) -> str:
        return "".join(self._chunks)

    def asString(self) -> str:
        return self.contents()


# =============================================================================
# Python <-> Actor Recursive Value Conversion & JSON / CSV / Crypto / Regex
# =============================================================================


def py_to_actor(val: Any) -> Any:
    """Recursively convert Python containers (`dict`, `list`, `tuple`, `set`) into Actor collections."""
    if val is None or isinstance(val, (bool, int, float, Symbol)):
        return val
    if isinstance(val, str):
        return val
    if isinstance(val, (Dictionary, ActorDictionary, ActorArray, ActorOrderedCollection, ActorSet, ActorObject)):
        return val
    if isinstance(val, dict):
        d = Dictionary(max(8, len(val) * 2))
        for k, v in val.items():
            key_obj = Symbol(k) if isinstance(k, str) and k and not k.startswith("#") else k
            d.atPut(key_obj, py_to_actor(v))
        return d
    if isinstance(val, (list, tuple)):
        return ActorArray([py_to_actor(x) for x in val])
    if isinstance(val, set):
        return ActorSet([py_to_actor(x) for x in val])
    return val


def actor_to_py(val: Any, _seen: Optional[set] = None) -> Any:
    """Recursively convert Actor collections, Symbols, and ActorObjects into JSON-safe Python values."""
    if val is None or isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, Symbol):
        return str(val)
    if isinstance(val, str):
        return val
    seen = _seen if _seen is not None else set()
    oid = id(val)
    if oid in seen:
        return str(val)
    if isinstance(val, Dictionary):
        seen.add(oid)
        out: Dict[str, Any] = {}
        for k, v in val._entries.items():
            ks = str(k)
            if ks.startswith("#"):
                ks = ks[1:]
            out[ks] = actor_to_py(v, seen)
        return out
    if isinstance(val, dict):
        seen.add(oid)
        return {
            (str(k)[1:] if str(k).startswith("#") else str(k)): actor_to_py(v, seen)
            for k, v in val.items()
        }
    if isinstance(val, (list, tuple, ActorSet)):
        seen.add(oid)
        return [actor_to_py(x, seen) for x in val]
    if isinstance(val, ActorClass):
        return val.name
    if isinstance(val, ActorObject):
        seen.add(oid)
        fields = getattr(val, "_fields", None)
        if isinstance(fields, dict) and fields:
            return {str(k): actor_to_py(v, seen) for k, v in fields.items()}
        return val.asString()
    return str(val)


def json_parse(text: Any) -> Any:
    return py_to_actor(json.loads(str(text)))


def json_stringify(val: Any, indent: Optional[int] = None) -> str:
    py_val = actor_to_py(val)
    ind = int(indent) if indent and int(indent) > 0 else None
    return json.dumps(py_val, indent=ind, ensure_ascii=False, sort_keys=False)


def _check_regex_bounds(text: str) -> None:
    if len(text) > _MAX_REGEX_INPUT_LEN:
        raise ValueError(f"RegExp input length ({len(text)}) exceeds safety limit ({_MAX_REGEX_INPUT_LEN})")


def regex_match(pattern: Any, text: Any) -> bool:
    s = str(text)
    _check_regex_bounds(s)
    return re.search(str(pattern), s) is not None


def regex_search(pattern: Any, text: Any) -> Optional[str]:
    s = str(text)
    _check_regex_bounds(s)
    m = re.search(str(pattern), s)
    if m is None:
        return None
    return m.group(1) if m.lastindex and m.lastindex >= 1 else m.group(0)


def regex_groups(pattern: Any, text: Any) -> Optional[Dictionary]:
    s = str(text)
    _check_regex_bounds(s)
    m = re.search(str(pattern), s)
    if m is None:
        return None
    out = Dictionary(max(4, len(m.groupdict()) + 1))
    out.atPut(Symbol("_match"), m.group(0))
    for k, v in m.groupdict().items():
        if v is not None:
            out.atPut(Symbol(str(k)), v)
    return out


def regex_find_all(pattern: Any, text: Any) -> ActorArray:
    s = str(text)
    _check_regex_bounds(s)
    hits = re.findall(str(pattern), s)
    out: List[Any] = []
    for h in hits:
        if isinstance(h, tuple):
            out.append(ActorArray(list(h)))
        else:
            out.append(h)
    return ActorArray(out)


def regex_replace(pattern: Any, text: Any, repl: Any) -> str:
    s = str(text)
    _check_regex_bounds(s)
    return re.sub(str(pattern), str(repl), s)


def regex_split(pattern: Any, text: Any) -> ActorArray:
    s = str(text)
    _check_regex_bounds(s)
    return ActorArray(re.split(str(pattern), s))


@actor_bridge(name="CodecBridge")
class CodecBridge:
    """Ring-0 Tier-0 data format, binary, hash, and regex codecs (`Actor[#Codecs]`)."""

    def __init__(self, vm: Any = None):
        self.vm = vm

    @actor_query
    def summary(self) -> str:
        return (
            "CodecBridge(parseJson, toJson, parseCsv, toCsv, base64Encode, base64Decode, "
            "sha256, hmacSha256, regexMatch, regexSearch, regexFindAll, regexReplace, regexSplit)"
        )

    @actor_query
    def parseJson(self, text: str) -> Any:
        return json_parse(text)

    @actor_query
    def parseJsonLines(self, text: str) -> ActorArray:
        return ActorArray([py_to_actor(json.loads(ln)) for ln in str(text).splitlines() if ln.strip()])

    @actor_query
    def toJson(self, val: Any, indent: int = 0) -> str:
        return json_stringify(val, indent=indent)

    @actor_query
    def parseCsv(self, text: str, has_header: bool = True) -> ActorArray:
        buf = io.StringIO(str(text))
        if bool(has_header):
            reader = csv.DictReader(buf)
            return ActorArray([py_to_actor(dict(row)) for row in reader])
        raw_reader = csv.reader(buf)
        return ActorArray([ActorArray(list(r)) for r in raw_reader])

    @actor_query
    def toCsv(self, rows: Any) -> str:
        py_rows = actor_to_py(rows)
        if not isinstance(py_rows, list) or not py_rows:
            return ""
        buf = io.StringIO()
        if isinstance(py_rows[0], dict):
            headers = list(py_rows[0].keys())
            writer = csv.DictWriter(buf, fieldnames=headers, lineterminator="\n")
            writer.writeheader()
            for r in py_rows:
                if isinstance(r, dict):
                    writer.writerow(r)
        else:
            raw_writer = csv.writer(buf, lineterminator="\n")
            for r in py_rows:
                raw_writer.writerow(r if isinstance(r, (list, tuple)) else [r])
        return buf.getvalue()

    @actor_query
    def base64Encode(self, text: str) -> str:
        return base64.b64encode(str(text).encode("utf-8")).decode("ascii")

    @actor_query
    def base64Decode(self, b64_text: str) -> str:
        return base64.b64decode(str(b64_text).encode("ascii")).decode("utf-8", errors="replace")

    @actor_query
    def sha256(self, text: str) -> str:
        return hashlib.sha256(str(text).encode("utf-8")).hexdigest()

    @actor_query
    def hmacSha256(self, key: str, message: str) -> str:
        return hmac.new(
            str(key).encode("utf-8"),
            str(message).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    @actor_query
    def regexMatch(self, pattern: str, text: str) -> bool:
        return regex_match(pattern, text)

    @actor_query
    def regexSearch(self, pattern: str, text: str) -> Optional[str]:
        return regex_search(pattern, text)

    @actor_query
    def regexGroups(self, pattern: str, text: str) -> Optional[Dictionary]:
        return regex_groups(pattern, text)

    @actor_query
    def regexFindAll(self, pattern: str, text: str) -> ActorArray:
        return regex_find_all(pattern, text)

    @actor_query
    def regexReplace(self, pattern: str, text: str, repl: str) -> str:
        return regex_replace(pattern, text, repl)

    @actor_query
    def regexSplit(self, pattern: str, text: str) -> ActorArray:
        return regex_split(pattern, text)


# =============================================================================
# Collection Combinator & Block Exception Helpers
# =============================================================================


def _call_block_n(block: Any, args: List[Any]) -> Any:
    if hasattr(block, "descriptor"):
        from actorii.vm import ActorVM

        vm = getattr(block, "vm", None) or ActorVM._active_vm
        if vm is not None:
            return vm._call_block_closure(block, args)
    if callable(block):
        return block(*args)
    return None


def _is_truthy(val: Any) -> bool:
    return val is not None and val is not False and val != 0


def collection_sort_items(items: List[Any], block: Any = None) -> List[Any]:
    if block is None:
        try:
            return sorted(items)
        except TypeError:
            return sorted(items, key=lambda x: (str(type(x)), str(x)))
    arity = len(getattr(block, "params", [])) if hasattr(block, "descriptor") else 1
    if arity >= 2:
        def _cmp(a: Any, b: Any) -> int:
            res = _call_block_n(block, [a, b])
            if isinstance(res, bool):
                return -1 if res else (0 if a == b else 1)
            if isinstance(res, (int, float)):
                return -1 if res < 0 else (1 if res > 0 else 0)
            return -1 if _is_truthy(res) else 1

        return sorted(items, key=cmp_to_key(_cmp))
    return sorted(items, key=lambda x: _call_block_n(block, [x]))


def block_on_do(protected_block: Any, err_filter: Any, handler_block: Any) -> Any:
    """Execute `protected_block`; catch matching Actor/VM errors (never gas exhaustion!) and pass `ActorError` to `handler_block`."""
    from actorii.guardrails.linter import OpcodeBudgetExceededError
    from actorii.vm import ActorVM, NonLocalReturn

    try:
        return _call_block_n(protected_block, [])
    except (OpcodeBudgetExceededError, NonLocalReturn, KeyboardInterrupt, SystemExit):
        raise
    except Exception as exc:
        vm = ActorVM._active_vm
        f_info = getattr(vm, "_last_failed_frame_info", None) if vm is not None else None
        err_obj = ActorError.from_exception(exc, f_info)
        if err_filter is not None:
            filt_name = err_filter.name if isinstance(err_filter, ActorClass) else str(err_filter).lstrip("#")
            if filt_name and filt_name not in ("Error", "Exception", "Object", "Any"):
                if filt_name.lower() not in err_obj.kind.lower():
                    raise
        if vm is not None:
            vm._last_failed_frame_info = None
        return _call_block_n(handler_block, [err_obj])


def block_ensure(protected_block: Any, cleanup_block: Any) -> Any:
    """Execute `protected_block` and unconditionally run `cleanup_block` on return, error, or `NonLocalReturn`."""
    try:
        return _call_block_n(protected_block, [])
    finally:
        _call_block_n(cleanup_block, [])


# =============================================================================
# Registration Hook Called from `register_classes`
# =============================================================================


def register_stdlib_extensions(
    hierarchy: Any,
    actor_dict: Optional[Any] = None,
    global_vars: Optional[Dict[str, Any]] = None,
) -> None:
    """Attach Actor 5.0 value classes, String/Collection/Float/Math/Json/RegExp/DateTime/Block protocols."""
    extra_specs = [
        ("UndefinedObject", ("Object",)),
        ("Boolean", ("Object",)),
        ("Symbol", ("String",)),
        ("Block", ("Object",)),
        ("Error", ("Object",)),
        ("StringStream", ("Object",)),
        ("Json", ("Object",)),
        ("RegExp", ("Object",)),
        ("Math", ("Object",)),
        ("DateTime", ("Object",)),
        ("Module", ("Object",)),
    ]
    for name, bases in extra_specs:
        cls = hierarchy.get(name)
        if cls is None:
            cls = ActorClass(name, bases=bases)
            hierarchy.register(cls)
        else:
            cls._bases = bases
        if global_vars is not None:
            global_vars[name] = cls
        if actor_dict is not None:
            actor_dict[name] = cls

    # Constructors for StringStream & Error
    ss_cls = hierarchy.get("StringStream")
    if ss_cls:
        ss_cls._default_constructor = lambda *args: StringStream(str(args[0]) if args else "")
        ss_cls.set_method("new", lambda self, init="": StringStream(str(init) if init else ""))
        ss_cls.add_method("write", lambda self, txt: self.write(txt))
        ss_cls.add_method("nextPutAll", lambda self, txt: self.nextPutAll(txt))
        ss_cls.add_method("writeln", lambda self, txt="": self.writeln(txt))
        ss_cls.add_method("nl", lambda self: self.nl())
        ss_cls.add_method("space", lambda self: self.space())
        ss_cls.add_method("size", lambda self: self.size())
        ss_cls.add_method("isEmpty", lambda self: self.isEmpty())
        ss_cls.add_method("clear", lambda self: self.clear())
        ss_cls.add_method("contents", lambda self: self.contents())
        ss_cls.add_method("asString", lambda self: self.contents())

    err_cls = hierarchy.get("Error")
    if err_cls:
        err_cls._default_constructor = lambda *args: ActorError(
            str(args[0]) if args else "",
            str(args[1]).lstrip("#") if len(args) > 1 else "Error",
        )
        err_cls.set_method(
            "new",
            lambda self, msg="", kind="Error": ActorError(str(msg), str(kind).lstrip("#")),
        )
        err_cls.add_method("message", lambda self: self.message)
        err_cls.add_method("kind", lambda self: Symbol(self.kind))
        err_cls.add_method("failedClass", lambda self: self.failed_class)
        err_cls.add_method("failedSelector", lambda self: self.failed_selector)
        err_cls.add_method("line", lambda self: self.line)
        err_cls.add_method("stackTrace", lambda self: py_to_actor(self.stack_trace))
        err_cls.add_method("asString", lambda self: self.asString())

    # Boolean & UndefinedObject & Symbol & Block
    bool_cls = hierarchy.get("Boolean")
    if bool_cls:
        bool_cls.add_method("asString", lambda self: "true" if bool(self) else "false")
        bool_cls.add_method("not", lambda self: not bool(self))

    nil_cls = hierarchy.get("UndefinedObject")
    if nil_cls:
        nil_cls.add_method("asString", lambda self: "nil")
        nil_cls.add_method("isNil", lambda self: True)

    obj_cls = hierarchy.get("Object")
    if obj_cls:
        def _actor_class_of(self: Any) -> str:
            if self is None:
                return "UndefinedObject"
            if isinstance(self, bool):
                return "Boolean"
            if isinstance(self, Symbol):
                return "Symbol"
            if hasattr(self, "descriptor"):
                return "Block"
            if hasattr(self, "class_name"):
                cn = self.class_name
                return cn() if callable(cn) else str(cn)
            if isinstance(self, int):
                return "Int"
            if isinstance(self, float):
                return "Float"
            if isinstance(self, str):
                return "String"
            if isinstance(self, dict):
                return "Dictionary"
            if isinstance(self, (list, tuple)):
                return "Array"
            return type(self).__name__.replace("Actor", "")

        obj_cls.add_method("class", _actor_class_of)
        obj_cls.add_method("isNil", lambda self: self is None)
        obj_cls.add_method("notNil", lambda self: self is not None)
        obj_cls.add_method("===", lambda self, other: self is other)
        obj_cls.add_method("isSame", lambda self, other: self is other)
        obj_cls.add_method("toJson", lambda self, indent=0: json_stringify(self, indent=indent))
        obj_cls.add_method("yourself", lambda self: self)

    sym_cls = hierarchy.get("Symbol")
    if sym_cls:
        sym_cls.add_method("asString", lambda self: str(self)[1:] if str(self).startswith("#") else str(self))
        sym_cls.add_method("asSymbol", lambda self: Symbol(self))

    blk_cls = hierarchy.get("Block")
    if blk_cls:
        blk_cls.add_method("value", lambda self, *args: _call_block_n(self, list(args)))
        blk_cls.add_method("eval", lambda self, *args: _call_block_n(self, list(args)))
        blk_cls.add_method("call", lambda self, *args: _call_block_n(self, list(args)))
        blk_cls.add_method("onDo", lambda self, err_cls_or_sym, handler: block_on_do(self, err_cls_or_sym, handler))
        blk_cls.add_method("tryCatch", lambda self, handler: block_on_do(self, None, handler))
        blk_cls.add_method("ensure", lambda self, cleanup: block_ensure(self, cleanup))

    # Canonical String methods
    str_cls = hierarchy.get("String")
    if str_cls:
        def _str_at(s: str, idx: int) -> str:
            i = int(idx)
            if 0 <= i < len(s):
                return s[i]
            raise IndexError(f"String index out of bounds: {i} (size: {len(s)})")

        def _str_slice(s: str, start: int, stop: Optional[int] = None) -> str:
            b = max(0, int(start))
            e = len(s) if stop is None else min(len(s), max(b, int(stop)))
            return s[b:e]

        str_cls.add_method("size", lambda self: len(self))
        str_cls.add_method("isEmpty", lambda self: len(self) == 0)
        str_cls.add_method("at", _str_at)
        str_cls.add_method("atOr", lambda self, idx, default=None: self[int(idx)] if 0 <= int(idx) < len(self) else default)
        str_cls.add_method("slice", _str_slice)
        str_cls.add_method("copyFrom", _str_slice)
        str_cls.add_method("indexOf", lambda self, sub: self.find(str(sub)))
        str_cls.add_method("find", lambda self, sub: self.find(str(sub)))
        str_cls.add_method("contains", lambda self, sub: str(sub) in self)
        str_cls.add_method("includes", lambda self, sub: str(sub) in self)
        str_cls.add_method("startsWith", lambda self, pfx: self.startswith(str(pfx)))
        str_cls.add_method("startswith", lambda self, pfx: self.startswith(str(pfx)))
        str_cls.add_method("endsWith", lambda self, sfx: self.endswith(str(sfx)))
        str_cls.add_method("endswith", lambda self, sfx: self.endswith(str(sfx)))
        str_cls.add_method("trim", lambda self: self.strip())
        str_cls.add_method("strip", lambda self: self.strip())
        str_cls.add_method("trimLeft", lambda self: self.lstrip())
        str_cls.add_method("trimRight", lambda self: self.rstrip())
        str_cls.add_method("lower", lambda self: self.lower())
        str_cls.add_method("lowercase", lambda self: self.lower())
        str_cls.add_method("upper", lambda self: self.upper())
        str_cls.add_method("uppercase", lambda self: self.upper())
        str_cls.add_method("replace", lambda self, old, new: self.replace(str(old), str(new)))
        str_cls.add_method("split", lambda self, sep=None: ActorArray(self.split(str(sep)) if sep is not None else self.split()))
        str_cls.add_method("lines", lambda self: ActorArray(self.splitlines()))
        str_cls.add_method("splitlines", lambda self: ActorArray(self.splitlines()))
        str_cls.add_method("splitLines", lambda self: ActorArray(self.splitlines()))
        str_cls.add_method("chars", lambda self: ActorArray(list(self)))
        str_cls.add_method("join", lambda self, coll: str(self).join(str(x) for x in coll))
        str_cls.add_method("repeat", lambda self, n: str(self) * max(0, int(n)))
        str_cls.add_method("asInt", lambda self: int(str(self).strip(), 0))
        str_cls.add_method("toInt", lambda self: int(str(self).strip(), 0))
        str_cls.add_method("asFloat", lambda self: float(str(self).strip()))
        str_cls.add_method("toFloat", lambda self: float(str(self).strip()))
        str_cls.add_method("asSymbol", lambda self: Symbol(self))

    # Rich Collection combinators
    col_cls = hierarchy.get("Collection")
    if col_cls:
        col_cls.add_method("includes", lambda self, item: self.includes(item) if hasattr(self, "includes") else (item in self))
        col_cls.add_method("asSet", lambda self: ActorSet(list(self)))
        col_cls.add_method("join", lambda self, sep="": str(sep).join(str(x) for x in self))
        col_cls.add_method(
            "sorted",
            lambda self: (
                ActorArray(collection_sort_items(list(self)))
                if isinstance(self, ActorArray)
                else ActorOrderedCollection(collection_sort_items(list(self)))
            ),
        )
        col_cls.add_method(
            "sortBy",
            lambda self, block: (
                ActorArray(collection_sort_items(list(self), block))
                if isinstance(self, ActorArray)
                else ActorOrderedCollection(collection_sort_items(list(self), block))
            ),
        )
        def _col_sort_inplace(self: Any) -> Any:
            s_items = collection_sort_items(list(self))
            if isinstance(self, list):
                self[:] = s_items
                return self
            return ActorArray(s_items)

        col_cls.add_method("sort", _col_sort_inplace)

        def _col_inject(self: Any, init_val: Any, block: Any) -> Any:
            acc = init_val
            for x in self:
                acc = _call_block_n(block, [acc, x])
            return acc

        def _col_detect_or(self: Any, block: Any, default_val: Any = None) -> Any:
            for x in self:
                if _is_truthy(_call_block_n(block, [x])):
                    return x
            return default_val

        def _col_count(self: Any, block: Any = None) -> int:
            if block is None:
                return len(self)
            return sum(1 for x in self if _is_truthy(_call_block_n(block, [x])))

        def _col_flat_collect(self: Any, block: Any) -> ActorOrderedCollection:
            out = ActorOrderedCollection()
            for x in self:
                r = _call_block_n(block, [x])
                if isinstance(r, (list, tuple, ActorCollection)) and not isinstance(r, (str, Dictionary)):
                    for sub in r:
                        out.add(sub)
                else:
                    out.add(r)
            return out

        def _col_unique(self: Any) -> ActorOrderedCollection:
            out = ActorOrderedCollection()
            seen_s = ActorSet()
            for x in self:
                if not seen_s.includes(x):
                    seen_s.add(x)
                    out.add(x)
            return out

        col_cls.add_method("inject", _col_inject)
        col_cls.add_method("reduce", _col_inject)
        col_cls.add_method("detect", lambda self, block: _col_detect_or(self, block, None))
        col_cls.add_method("detectOr", _col_detect_or)
        col_cls.add_method("anySatisfy", lambda self, block: any(_is_truthy(_call_block_n(block, [x])) for x in self))
        col_cls.add_method("allSatisfy", lambda self, block: all(_is_truthy(_call_block_n(block, [x])) for x in self))
        col_cls.add_method("count", _col_count)
        col_cls.add_method("sum", lambda self: sum(self))
        col_cls.add_method("minVal", lambda self: min(self) if len(self) > 0 else None)
        col_cls.add_method("maxVal", lambda self: max(self) if len(self) > 0 else None)
        col_cls.add_method("mean", lambda self: (sum(self) / float(len(self))) if len(self) > 0 else 0.0)
        col_cls.add_method("flatCollect", _col_flat_collect)
        col_cls.add_method("unique", _col_unique)

    idx_cls = hierarchy.get("IndexedCollection")
    if idx_cls:
        idx_cls.add_method(
            "atOr",
            lambda self, idx, default=None: self[int(idx)] if 0 <= int(idx) < len(self) else default,
        )
        idx_cls.add_method(
            "slice",
            lambda self, start, stop=None: self.__class__(
                self[max(0, int(start)) : (len(self) if stop is None else min(len(self), max(0, int(stop))))]
            ),
        )

    for oc_nm in ("OrderedCollection", "List"):
        oc_cls = hierarchy.get(oc_nm)
        if oc_cls:
            oc_cls.add_method(
                "insertAt",
                lambda self, idx, elem: self.insertAt(idx, elem) if hasattr(self, "insertAt") else (self.insert(int(idx), elem), elem)[1],
            )

    # Set algebra
    set_cls = hierarchy.get("Set")
    if set_cls:
        set_cls.add_method("clear", lambda self: (self.clear(), self)[1])
        set_cls.add_method("asSet", lambda self: self)
        set_cls.add_method("isEmpty", lambda self: self.size() == 0)
        set_cls.add_method("union", lambda self, other: ActorSet(list(self) + list(other)))
        set_cls.add_method("intersection", lambda self, other: ActorSet([x for x in self if (other.includes(x) if hasattr(other, "includes") else x in other)]))
        set_cls.add_method("difference", lambda self, other: ActorSet([x for x in self if not (other.includes(x) if hasattr(other, "includes") else x in other)]))
        set_cls.add_method("isSubsetOf", lambda self, other: all((other.includes(x) if hasattr(other, "includes") else x in other) for x in self))

    # Dictionary enrichments
    dict_cls = hierarchy.get("Dictionary")
    if dict_cls:
        dict_cls.add_method("atOr", lambda self, k, default=None: self.atOr(k, default) if hasattr(self, "atOr") else (self.get(k, default) if isinstance(self, dict) else default))
        dict_cls.add_method("get", lambda self, k, default=None: self.atOr(k, default) if hasattr(self, "atOr") else (self.get(k, default) if isinstance(self, dict) else default))
        dict_cls.add_method("keysAndValuesDo", lambda self, blk: self.keysAndValuesDo(blk) if hasattr(self, "keysAndValuesDo") else None)
        dict_cls.add_method("merge", lambda self, other: self.merge(other) if hasattr(self, "merge") else self)

    # Numeric methods on Int & Float + Math static methods
    for num_nm in ("Int", "Float"):
        n_cls = hierarchy.get(num_nm)
        if n_cls:
            n_cls.add_method("abs", lambda self: abs(self))
            n_cls.add_method("sqrt", lambda self: math.sqrt(self))
            n_cls.add_method("round", lambda self, nd=0: round(self, int(nd)) if int(nd) > 0 else int(round(self)))
            n_cls.add_method("floor", lambda self: math.floor(self))
            n_cls.add_method("ceil", lambda self: math.ceil(self))
            n_cls.add_method("pow", lambda self, exp_v: math.pow(self, exp_v))
            n_cls.add_method("exp", lambda self: math.exp(self))
            n_cls.add_method("ln", lambda self: math.log(self))
            n_cls.add_method("log10", lambda self: math.log10(self))
            n_cls.add_method("sin", lambda self: math.sin(self))
            n_cls.add_method("cos", lambda self: math.cos(self))
            n_cls.add_method("tan", lambda self: math.tan(self))
            n_cls.add_method("clamp", lambda self, lo, hi: max(lo, min(hi, self)))
            n_cls.add_method("sign", lambda self: (1 if self > 0 else (-1 if self < 0 else 0)))
            n_cls.add_method("asInt", lambda self: int(self))
            n_cls.add_method("toInt", lambda self: int(self))
            n_cls.add_method("asFloat", lambda self: float(self))
            n_cls.add_method("toFloat", lambda self: float(self))
            n_cls.add_method("asReal", lambda self: float(self))
            n_cls.add_method("@", lambda self, y: hierarchy.get("Point")._default_constructor(self, y))

    math_cls = hierarchy.get("Math")
    if math_cls:
        math_cls.add_method("pi", lambda self: math.pi)
        math_cls.add_method("e", lambda self: math.e)
        math_cls.add_method("sqrt", lambda self, x: math.sqrt(x))
        math_cls.add_method("abs", lambda self, x: abs(x))
        math_cls.add_method("pow", lambda self, x, y: math.pow(x, y))
        math_cls.add_method("exp", lambda self, x: math.exp(x))
        math_cls.add_method("ln", lambda self, x: math.log(x))
        math_cls.add_method("log10", lambda self, x: math.log10(x))
        math_cls.add_method("sin", lambda self, x: math.sin(x))
        math_cls.add_method("cos", lambda self, x: math.cos(x))
        math_cls.add_method("tan", lambda self, x: math.tan(x))
        math_cls.add_method("atan2", lambda self, y, x: math.atan2(y, x))
        math_cls.add_method("floor", lambda self, x: math.floor(x))
        math_cls.add_method("ceil", lambda self, x: math.ceil(x))
        math_cls.add_method("round", lambda self, x, nd=0: round(x, int(nd)) if int(nd) > 0 else int(round(x)))
        math_cls.add_method("clamp", lambda self, x, lo, hi: max(lo, min(hi, x)))
        math_cls.add_method("min", lambda self, a, b: a if a <= b else b)
        math_cls.add_method("max", lambda self, a, b: a if a >= b else b)

    json_cls = hierarchy.get("Json")
    if json_cls:
        json_cls.add_method("parse", lambda self, txt: json_parse(txt))
        json_cls.add_method("stringify", lambda self, val, indent=0: json_stringify(val, indent))

    re_cls = hierarchy.get("RegExp")
    if re_cls:
        re_cls.add_method("match", lambda self, pat, txt: regex_match(pat, txt))
        re_cls.add_method("search", lambda self, pat, txt: regex_search(pat, txt))
        re_cls.add_method("groups", lambda self, pat, txt: regex_groups(pat, txt))
        re_cls.add_method("findAll", lambda self, pat, txt: regex_find_all(pat, txt))
        re_cls.add_method("replace", lambda self, pat, txt, repl: regex_replace(pat, txt, repl))
        re_cls.add_method("split", lambda self, pat, txt: regex_split(pat, txt))

    dt_cls = hierarchy.get("DateTime")
    if dt_cls:
        dt_cls.add_method("now", lambda self: time.time())
        dt_cls.add_method("epochSec", lambda self: int(time.time()))
        dt_cls.add_method("epochMs", lambda self: int(time.time() * 1000))
        dt_cls.add_method("monotonicMs", lambda self: int(time.monotonic() * 1000))
        dt_cls.add_method("isoNow", lambda self: datetime.now(timezone.utc).isoformat())
        dt_cls.add_method("fromEpoch", lambda self, sec: datetime.fromtimestamp(float(sec), tz=timezone.utc).isoformat())
        dt_cls.add_method("parseIso", lambda self, s: datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp())

    mod_cls = hierarchy.get("Module")
    if mod_cls:
        mod_cls._default_constructor = lambda *args: ActorModule(str(args[0]) if args else "Anonymous")
        mod_cls.set_method("new", lambda self, name="Anonymous": ActorModule(str(name)))
        mod_cls.add_method("name", lambda self: Symbol(self.name))
        mod_cls.add_method("export", lambda self, k, v: self.export(k, v))
        mod_cls.add_method("bindPrivate", lambda self, k, v: self.bindPrivate(k, v))
        mod_cls.add_method("at", lambda self, k: self.at(k))
        mod_cls.add_method("atPut", lambda self, k, v: self.export(k, v))
        mod_cls.add_method("includesKey", lambda self, k: self.includesKey(k))
        mod_cls.add_method("exports", lambda self: self.exports())
        mod_cls.add_method("asString", lambda self: self.asString())

    # Register Rect methods explicitly in hierarchy
    rect_cls = hierarchy.get("Rect")
    if rect_cls:
        rect_cls.add_method("origin", lambda self: self.origin)
        rect_cls.add_method("corner", lambda self: self.corner)
        rect_cls.add_method("width", lambda self: self.width)
        rect_cls.add_method("height", lambda self: self.height)
        rect_cls.add_method("containsPoint", lambda self, pt: self.containsPoint(pt))
        rect_cls.add_method("contains", lambda self, pt: self.contains(pt))
        rect_cls.add_method("intersects", lambda self, other: self.intersects(other))
        rect_cls.add_method("union", lambda self, other: self.union(other))
