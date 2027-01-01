"""Isolated Hewitt/Erlang `Vat` & `ActorRef` Message-Passing Concurrency (`Actor[#Vats]`).

Fuses Whitewater 1993 Live-Image OOP with Carl Hewitt / Erlang isolated Actor Vats:
- Each `Vat` owns a **private `ActorVM` object heap**, sequential FIFO mailbox, dedicated
  execution worker, per-message opcode gas budget, and automatic transactional CoW
  rollback on message errors (with `#restart`, `#resume`, or `#stop` supervision policies).
- Cross-Vat messages (`ask`, `askSync`, `cast`) deep-copy arguments and return values across
  the Vat boundary (`marshal_cross_vat`), eliminating shared-memory data races by construction
  and ensuring parent `AgentHarness` `dryRun` rollbacks never clobber concurrent Vats!
"""

from __future__ import annotations

import itertools
import os
import queue
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from actorii.bridge import ActorBridgeSecurityError, actor_bridge, actor_command, actor_query
from actorii.classes.collections import ActorArray, ActorOrderedCollection, ActorSet
from actorii.classes.concurrency import (
    STATUS_COMPLETED,
    STATUS_FAILED,
    ActorFuture,
    wrap_for_actor,
)
from actorii.classes.dictionary import ActorDictionary, Dictionary
from actorii.core import ActorClass, ActorObject, Symbol

_NEXT_VAT_ID = itertools.count(1)
_STOP_SENTINEL = object()


def marshal_cross_vat(val: Any, _depth: int = 0) -> Any:
    """Deep-copy / freeze values across Vat boundaries so two Vats never share mutable references."""
    if _depth > 32:
        raise ValueError("Cross-Vat message nesting depth exceeded limit (32)")
    if val is None or isinstance(val, (bool, int, float)):
        return val
    if isinstance(val, Symbol):
        return Symbol(val.name)
    if isinstance(val, str):
        return str(val)
    if hasattr(val, "_bridge_specs"):
        target = getattr(val, "_target", val)
        if isinstance(target, ActorRef):
            return target
        raise ActorBridgeSecurityError(
            f"Cannot transfer raw host bridge handle '{getattr(val, 'class_name', type(val).__name__)}' across isolated Vat boundaries."
        )
    if isinstance(val, ActorRef):
        return val
    if isinstance(val, Dictionary):
        d = Dictionary(max(8, val.size() * 2))
        for k, v in val._entries.items():
            d.atPut(marshal_cross_vat(k, _depth + 1), marshal_cross_vat(v, _depth + 1))
        return d
    if isinstance(val, dict) and not isinstance(val, ActorDictionary):
        d = Dictionary(max(8, len(val) * 2))
        for k, v in val.items():
            d.atPut(marshal_cross_vat(k, _depth + 1), marshal_cross_vat(v, _depth + 1))
        return d
    if isinstance(val, ActorOrderedCollection):
        return ActorOrderedCollection([marshal_cross_vat(x, _depth + 1) for x in val])
    if isinstance(val, (ActorArray, list, tuple)):
        return ActorArray([marshal_cross_vat(x, _depth + 1) for x in val])
    if isinstance(val, (ActorSet, set)):
        return ActorSet([marshal_cross_vat(x, _depth + 1) for x in val])
    if isinstance(val, ActorObject) and not isinstance(val, ActorClass):
        # Transfer pure value DTO fields as an immutable-by-copy Dictionary snapshot
        d = Dictionary(max(8, len(val._fields) * 2 + 2))
        d.atPut(Symbol("__class__"), Symbol(val.class_name))
        for fk, fv in val._fields.items():
            d.atPut(Symbol(fk), marshal_cross_vat(fv, _depth + 1))
        return d
    return str(val)


def _clone_class_lineage_into_vat(parent_vm: Any, vat_vm: Any, class_name: str) -> None:
    """Copy user class definitions and compiled bytecodes from `parent_vm` into `vat_vm`."""
    from actorii.vm import CompiledMethod

    lineage: List[ActorClass] = []
    cur = class_name
    seen = set()
    while cur and cur not in seen:
        seen.add(cur)
        p_cls = parent_vm.hierarchy.get(cur)
        if p_cls is None:
            break
        if vat_vm.hierarchy.get(cur) is not None and cur in ("Object", "Collection", "IndexedCollection", "Array", "OrderedCollection", "Dictionary", "Set", "Interval", "Point", "Point3D", "Rect"):
            break
        lineage.append(p_cls)
        bases = getattr(p_cls, "_bases", ())
        cur = bases[0] if bases else ""

    for src_cls in reversed(lineage):
        if getattr(src_cls, "is_bridge_class", False):
            raise ActorBridgeSecurityError(f"Cannot spawn Vat directly from bridge class '{src_cls.name}'")
        dst_cls = vat_vm.hierarchy.get(src_cls.name)
        if dst_cls is None:
            dst_cls = ActorClass(src_cls.name, bases=tuple(getattr(src_cls, "_bases", ("Object",))))
            vat_vm.hierarchy.register(dst_cls)
            vat_vm.global_vars[src_cls.name] = dst_cls
            vat_vm.global_vars["Actor"][src_cls.name] = dst_cls
        dst_cls.ivars = list(getattr(src_cls, "ivars", []))
        if getattr(src_cls, "ivar_types", None):
            dst_cls.ivar_types = dict(getattr(src_cls, "ivar_types"))  # type: ignore[attr-defined]
        for sel, m in getattr(src_cls, "_class_methods", {}).items():
            if sel == "new":
                continue
            if isinstance(m, CompiledMethod):
                cm_copy = CompiledMethod(
                    name=m.name,
                    class_name=m.class_name,
                    params=list(m.params),
                    locals=list(m.locals),
                    instructions=list(m.instructions),
                    constants=list(m.constants),
                    string_table=list(m.string_table),
                    receiver=m.receiver,
                    is_action=m.is_action,
                    source=m.source,
                    synthesized=m.synthesized,
                    line_table=list(getattr(m, "line_table", [])),
                    param_types=dict(getattr(m, "param_types", {})),
                    local_types=dict(getattr(m, "local_types", {})),
                    return_type=getattr(m, "return_type", None),
                )
                dst_cls.add_method(sel, cm_copy)


class VatInstance:
    """Isolated single-threaded Actor Vat owning a private VM heap and sequential mailbox."""

    def __init__(
        self,
        parent_vm: Any,
        class_name: str,
        init_args: List[Any],
        *,
        policy: str = "resume",
        gas_per_msg: int = 100_000,
        mailbox_capacity: int = 256,
    ):
        from actorii.classes.stdlib import CodecBridge
        from actorii.vm import ActorVM

        self.vat_id = f"vat_{next(_NEXT_VAT_ID)}"
        self.class_name = str(class_name).lstrip("#")
        self.init_args = [marshal_cross_vat(a) for a in (init_args or [])]
        self.policy = str(policy or "resume").lstrip("#").lower()
        if self.policy not in ("restart", "resume", "stop"):
            self.policy = "resume"
        self.gas_per_msg = max(1_000, min(int(gas_per_msg or 100_000), 500_000))

        self.vm = ActorVM()
        self.vm.enable_guardrails(True, protect_system_classes=True, strict_ivars=True, max_opcodes=self.gas_per_msg)
        self.vm.allow_bridge_commands = False
        self.vm.expose_object(CodecBridge(vm=self.vm), global_key="#Codecs")
        _clone_class_lineage_into_vat(parent_vm, self.vm, self.class_name)

        self.actor_obj = self._instantiate_actor()
        self._initial_ckpt = self.vm._fast_memory_checkpoint()

        self._mailbox: "queue.Queue[Any]" = queue.Queue(maxsize=max(1, int(mailbox_capacity)))
        self.state = "running"
        self.processed_count = 0
        self.failed_count = 0
        self.restart_count = 0
        self.last_error = ""
        self._thread = threading.Thread(
            target=self._run_loop,
            name=f"ActorII-{self.vat_id}-{self.class_name}",
            daemon=True,
        )
        self._thread.start()

    def _instantiate_actor(self) -> Any:
        inst = self.vm.dispatch_message(self.vm.hierarchy.get(self.class_name), "new", [])
        self.vm.global_vars["Actor"]["Self"] = inst
        cls = self.vm.hierarchy.get(self.class_name)
        if cls is not None and self.init_args:
            if cls.has_method("initWith"):
                self.vm.dispatch_message(inst, "initWith", list(self.init_args))
            elif cls.has_method("init"):
                m = cls.get_method("init")
                if hasattr(m, "params") and len(getattr(m, "params", [])) == len(self.init_args):
                    self.vm.dispatch_message(inst, "init", list(self.init_args))
        elif cls is not None and cls.has_method("init"):
            self.vm.dispatch_message(inst, "init", [])
        return inst

    def _run_loop(self) -> None:
        while self.state == "running":
            item = self._mailbox.get()
            if item is _STOP_SENTINEL:
                self.state = "stopped"
                break
            selector, args, fut = item
            if fut is not None and not fut._claim():
                continue
            ckpt = self.vm._fast_memory_checkpoint()
            self.vm.max_opcodes = self.gas_per_msg
            try:
                raw_res = self.vm.dispatch_message(self.actor_obj, selector, args)
                safe_res = marshal_cross_vat(raw_res)
                self.processed_count += 1
                if fut is not None:
                    fut._finish(STATUS_COMPLETED, result=safe_res)
            except Exception as exc:
                self.failed_count += 1
                self.last_error = f"{type(exc).__name__}: {exc}"
                if self.policy == "restart":
                    self.vm._fast_memory_restore(self._initial_ckpt)
                    self.actor_obj = self.vm.global_vars["Actor"].get("Self")
                    self.restart_count += 1
                elif self.policy == "stop":
                    self.vm._fast_memory_restore(ckpt)
                    self.state = "stopped"
                else:
                    # #resume: roll back only the failed message transaction!
                    self.vm._fast_memory_restore(ckpt)
                if fut is not None:
                    fut._finish(STATUS_FAILED, exc=RuntimeError(self.last_error))

    def submit_ask(self, parent_vm: Any, selector: str, args: List[Any], timeout_s: Optional[float] = None) -> ActorFuture:
        if self.state != "running":
            raise RuntimeError(f"Vat '{self.vat_id}' ({self.class_name}) is {self.state}")
        sel = str(selector).lstrip("#")
        safe_args = [marshal_cross_vat(a) for a in (args or [])]
        fut = ActorFuture(label=f"{self.vat_id}:{self.class_name}>>{sel}")
        self._mailbox.put((sel, safe_args, fut), timeout=timeout_s if timeout_s is not None else 5.0)
        return fut

    def submit_cast(self, selector: str, args: List[Any]) -> bool:
        if self.state != "running":
            raise RuntimeError(f"Vat '{self.vat_id}' ({self.class_name}) is {self.state}")
        sel = str(selector).lstrip("#")
        safe_args = [marshal_cross_vat(a) for a in (args or [])]
        self._mailbox.put((sel, safe_args, None), timeout=5.0)
        return True

    def stop(self) -> bool:
        if self.state == "running":
            self.state = "stopping"
            try:
                self._mailbox.put_nowait(_STOP_SENTINEL)
            except queue.Full:
                pass
            self._thread.join(timeout=2.0)
            self.state = "stopped"
        return True


@actor_bridge(name="ActorRef")
class ActorRef:
    """Opaque capability-safe reference to an isolated `VatInstance`."""

    def __init__(self, vat: VatInstance, parent_vm: Any):
        self._vat = vat
        self._parent_vm = parent_vm

    @actor_command(shadow_safe=True)
    def ask(self, selector: Any, args: Any = None) -> Any:
        """ask(ref, #selector[, #(arg1, arg2)])!! -> Future"""
        arg_list = list(args) if isinstance(args, (list, tuple)) else ([] if args is None else [args])
        fut = self._vat.submit_ask(self._parent_vm, str(selector), arg_list)
        return wrap_for_actor(self._parent_vm, fut)

    @actor_command(shadow_safe=True)
    def askSync(self, selector: Any, args: Any = None, timeoutMs: Any = 10_000) -> Any:
        """askSync(ref, #selector[, #(arg1, arg2), timeoutMs])!! -> marshaled result"""
        arg_list = list(args) if isinstance(args, (list, tuple)) else ([] if args is None else [args])
        t_sec = max(0.05, float(timeoutMs or 10_000) / 1000.0)
        fut = self._vat.submit_ask(self._parent_vm, str(selector), arg_list, timeout_s=t_sec)
        return fut.await_(timeoutMs)

    @actor_command(shadow_safe=True)
    def send(self, selector: Any, args: Any = None, timeoutMs: Any = 10_000) -> Any:
        """Alias for `askSync`."""
        return self.askSync(selector, args, timeoutMs)

    @actor_command(shadow_safe=True)
    def cast(self, selector: Any, args: Any = None) -> bool:
        """cast(ref, #selector[, #(arg1, arg2)])!! -> true (FIFO async fire-and-forget)"""
        arg_list = list(args) if isinstance(args, (list, tuple)) else ([] if args is None else [args])
        return self._vat.submit_cast(str(selector), arg_list)

    @actor_query
    def status(self) -> Symbol:
        return Symbol(self._vat.state)

    @actor_query
    def vatId(self) -> str:
        return self._vat.vat_id

    @actor_query
    def targetClass(self) -> str:
        return self._vat.class_name

    @actor_query
    def stats(self) -> Dictionary:
        d = Dictionary(16)
        d.atPut(Symbol("vatId"), self._vat.vat_id)
        d.atPut(Symbol("class"), self._vat.class_name)
        d.atPut(Symbol("state"), Symbol(self._vat.state))
        d.atPut(Symbol("policy"), Symbol(self._vat.policy))
        d.atPut(Symbol("processed"), self._vat.processed_count)
        d.atPut(Symbol("failed"), self._vat.failed_count)
        d.atPut(Symbol("restarts"), self._vat.restart_count)
        d.atPut(Symbol("queued"), self._vat._mailbox.qsize())
        d.atPut(Symbol("lastError"), self._vat.last_error)
        return d

    @actor_command(shadow_safe=True)
    def stop(self) -> bool:
        return self._vat.stop()


@actor_bridge(name="VatSupervisor")
class VatSupervisorBridge:
    """Supervisor managing isolated Hewitt/Erlang `Vat` actors (`Actor[#Vats]`)."""

    _MAX_VATS_DEFAULT = 16
    _MAX_VATS_LOCKDOWN = 8

    def __init__(self, vm: Any):
        self.vm = vm
        self._vats: Dict[str, VatInstance] = {}
        self._lock = threading.Lock()

    def _cap(self) -> int:
        return self._MAX_VATS_LOCKDOWN if os.environ.get("ACTORII_HOST_LOCKDOWN") == "1" else self._MAX_VATS_DEFAULT

    @actor_command(shadow_safe=False)
    def spawnVat(
        self,
        classSymbol: Any,
        initArgs: Any = None,
        policy: Any = "resume",
        gasPerMsg: Any = 100_000,
    ) -> Any:
        """spawnVat(Actor[#Vats], #ClassName[, initArgsArray, #restart|#resume|#stop, gasPerMsg])!! -> ActorRef"""
        cls_nm = str(classSymbol).lstrip("#")
        if self.vm.hierarchy.get(cls_nm) is None:
            raise KeyError(f"Unknown Actor class '{cls_nm}' for spawnVat")
        arg_list = list(initArgs) if isinstance(initArgs, (list, tuple)) else ([] if initArgs is None else [initArgs])
        with self._lock:
            live = [v for v in self._vats.values() if v.state == "running"]
            if len(live) >= self._cap():
                raise RuntimeError(f"Active Vat limit ({self._cap()}) reached")
            vat = VatInstance(
                self.vm,
                cls_nm,
                arg_list,
                policy=str(policy or "resume"),
                gas_per_msg=int(gasPerMsg or 100_000),
            )
            self._vats[vat.vat_id] = vat
        ref = ActorRef(vat, self.vm)
        return wrap_for_actor(self.vm, ref)

    @actor_query
    def vatCount(self) -> int:
        with self._lock:
            return sum(1 for v in self._vats.values() if v.state == "running")

    @actor_query
    def listVats(self) -> ActorArray:
        with self._lock:
            vats = list(self._vats.values())
        out: List[Any] = []
        for v in vats:
            d = Dictionary(12)
            d.atPut(Symbol("vatId"), v.vat_id)
            d.atPut(Symbol("class"), v.class_name)
            d.atPut(Symbol("state"), Symbol(v.state))
            d.atPut(Symbol("policy"), Symbol(v.policy))
            d.atPut(Symbol("processed"), v.processed_count)
            d.atPut(Symbol("restarts"), v.restart_count)
            out.append(d)
        return ActorArray(out)

    @actor_command
    def stopAll(self) -> int:
        with self._lock:
            vats = list(self._vats.values())
        stopped = 0
        for v in vats:
            if v.state == "running":
                v.stop()
                stopped += 1
        return stopped

    @actor_query
    def summary(self) -> str:
        with self._lock:
            total = len(self._vats)
            running = sum(1 for v in self._vats.values() if v.state == "running")
        return f"VatSupervisor(running={running}, total_spawned={total}, cap={self._cap()})"
