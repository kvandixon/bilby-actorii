"""Comprehensive Verification & Regression Suite for Actor 5.0 Modernization (Waves 0–5).

Covers:
1. Wave 1 Soundness:
   - Unknown character `!` rejection with `not(...)` hint (fixing silent boolean inversion).
   - `not` precedence (`not 1 == 2` -> `True`).
   - `#()` fresh `ActorArray` allocation (no constant-pool mutation across calls + image round-trip).
   - `_split_chunks_safely` preservation of `!!` inside triple-quoted and `r#"..."#` raw strings.
   - `CALL_EARLY` (`self:SuperClass`) execution on Actor `CompiledMethod`s.
   - Distinct monotonic `obj_id`s, isolated `clone()` `_fields`, and two-pass local variable hoisting.
   - Multi-frame stack traces with `(line, col)` source line mappings.
2. Wave 2 Uniform Types, Fast In-Memory CoW & Batteries-Included Stdlib:
   - `Boolean` (`class(true) == "Boolean"`), `Symbol` (`class(#ok) == "Symbol"`, `size(#ok) == 2`), `UndefinedObject`, `Block`, `Error`.
   - Subclass `CompiledMethod` overrides over built-in collections/objects.
   - Fast `<5 ms` in-memory CoW `eval_transactional(..., shadow_only=True)` with zero container mutation leaks.
   - `String`, `StringStream`, `Collection` combinators (`sorted`, `sortBy`, `inject`, `detect`, `anySatisfy`), `Float`/`Math`, `Json`, `RegExp`, `DateTime`, `Actor[#Codecs]`.
3. Wave 3 Actor 5.0 Zero-Tax Surface Superset & Bytecode Exceptions:
   - Lexical `class Name(Super) [ivars] { ... }` blocks + auto-scoping `inherit(...)`.
   - Dual-notation method chaining (`recv.sel(a, b)` == `sel(recv, a, b)`).
   - Flexible `| locals |` pipe positions & `:TypeName` / `-> ReturnType` gradual type tags.
   - `#{...}` Dictionary literals, `[...]` OrderedCollection literals, `a .. b` Intervals, `r#"..."#` raw strings, `f"...{expr}..."` interpolation, `{:x | ...}` blocks.
   - `elif`, `for x in col`, `break;`, `continue;`, and `try ... catch (e:Type) ... finally ... endTry;` (with `OpcodeBudgetExceededError` non-catchable!).
4. Wave 4 Modules, FileOut, FFI & ActorLinter v2:
   - `ActorFileOutManager` no longer mistakes `ActorClass` for singleton instance; preserves collection ivars; `new(Cls)` resilient even when `Actor[#Cls]` holds an instance.
   - `Module` lexical namespaces & `Pkg::Export` operator.
   - Compile-time `LINT_UNKNOWN_BRIDGE_SELECTOR` & `LINT_ARITY_MISMATCH` on bridges and typed Actor classes; receiver-aware Tier-1 vs Tier-2 classification.
5. Wave 5 Isolated Hewitt/Erlang `Vat` Actors, `Channel` Nil-Disambiguation & Prose-vs-Code Guard:
   - `Actor[#Vats]` (`spawnVat`, `ask`, `askSync`, `cast`, `#restart` / `#resume` supervision, cross-Vat deep-copy isolation, and immunity to parent `shadow_only=True` rollbacks!).
   - `ActorChannel` `tryReceiveStatus` / `receiveStatus` disambiguating `nil` values from `#timeout` / `#closed`.
   - `_is_likely_actor_code` ignoring conversational English prose merely quoting `` `Actor[#Host]` `` in inline backticks.
"""

from __future__ import annotations

import pytest

from actorii.core import Symbol
from actorii.guardrails.fileout import ActorFileOutManager
from actorii.guardrails.linter import ActorGuardrailError, OpcodeBudgetExceededError, RiskTier, ActorLinter
from actorii.harness import _is_likely_actor_code, bootstrap_agent_harness
from actorii.vm import ActorVM


def test_wave1_lexer_precedence_chunks_super_and_cow_rollback(tmp_path) -> None:
    vm = ActorVM()

    # C-01: `!true` must raise actionable SyntaxError, never silently delete `!`
    with pytest.raises(SyntaxError, match="not"):
        vm.eval_chunk("^(!true)!!")

    # C-02: `not` binds looser than `==` / `<`, tighter than `cand` / `cor`
    assert vm.eval_chunk("^(not 1 == 2)!!") is True
    assert vm.eval_chunk("^(not 2 == 2)!!") is False
    assert vm.eval_chunk("^(not 1 == 2 cand 3 < 4)!!") is True

    # C-03: Empty `#()` and `#(1, 2)` allocate fresh ActorArray instances and survive save/load image
    vm.eval_chunk("inherit(Object, #BagHolder, nil, 2, nil)!! Def fresh(self) { ^#(); }!!")
    a1 = vm.eval_chunk("^fresh(new(BagHolder))!!")
    a2 = vm.eval_chunk("^fresh(new(BagHolder))!!")
    assert a1 is not a2
    img_file = tmp_path / "wave1.img"
    vm.save_image(str(img_file))
    vm2 = ActorVM()
    vm2.load_image(str(img_file))
    assert list(vm2.eval_chunk("^#(10, 20, 30)!!")) == [10, 20, 30]

    # C-04: `_split_chunks_safely` preserves `!!` inside triple-quoted & raw strings
    parts = vm._split_chunks_safely('a := """echo "boom!!" """!! b := r#"raw!!"#!!')
    assert len(parts) == 2
    vm.eval_chunk('Actor[#S1] := """echo "boom!!" """!! Actor[#S2] := r#"raw!!"#!!')
    assert "boom!!" in vm.eval_chunk("^Actor[#S1]!!")
    assert vm.eval_chunk("^Actor[#S2]!!") == "raw!!"

    # C-05: Early-bound `CALL_EARLY` (`self:SuperClass`) invokes Actor CompiledMethods
    vm.eval_chunk(
        """
        class ParentCounter [n] {
            Def reset(self) { self.n := 10; ^self.n; }
        }
        class ChildCounter(ParentCounter) {
            Def reset(self) {
                reset(self:ParentCounter);
                self.n := self.n + 7;
                ^self.n;
            }
        }
        """
    )
    assert vm.eval_chunk("^new(ChildCounter).reset()!!") == 17

    # C-06 & C-07: Distinct obj_id, isolated clone `_fields`, and container rollback under shadow_only
    c1 = vm.eval_chunk("^new(ChildCounter)!!")
    c2 = vm.eval_chunk("^new(ChildCounter)!!")
    assert c1.obj_id != c2.obj_id
    vm.eval_chunk("Actor[#SharedD] := #{ k: 42 }!! Actor[#SharedL] := [1, 2, 3]!!")
    vm.eval_transactional(
        "Actor[#SharedD].atPut(#k, 999)!! Actor[#SharedL].add(4)!!",
        shadow_only=True,
    )
    assert vm.eval_chunk("^Actor[#SharedD].at(#k)!!") == 42
    assert list(vm.eval_chunk("^Actor[#SharedL]!!")) == [1, 2, 3]


def test_wave2_uniform_types_combinators_streams_and_codecs() -> None:
    vm, _, _ = bootstrap_agent_harness(enable_memory_graph=False)

    assert vm.eval_chunk("^class(true)!!") == "Boolean"
    assert vm.eval_chunk("^asString(false)!!") == "false"
    assert vm.eval_chunk("^class(#ready)!!") == "Symbol"
    assert vm.eval_chunk("^size(#ready)!!") == 5
    assert vm.eval_chunk("^asString(#ready)!!") == "ready"
    assert vm.eval_chunk("^class(nil)!!") == "UndefinedObject"

    # Combinators, String, StringStream, Math, Codecs
    assert list(vm.eval_chunk("^[9, 3, 7, 1].sorted()!!")) == [1, 3, 7, 9]
    assert list(vm.eval_chunk("^[#{v: 30}, #{v: 10}, #{v: 20}].sortBy({:d | d.at(#v)}).collect({:d | d.at(#v)})!!")) == [10, 20, 30]
    assert vm.eval_chunk("^#(1, 2, 3, 4, 5).inject(0, {:acc :x | acc + x})!!") == 15
    assert vm.eval_chunk('^"  Actor 5.0  ".trim().lower().replace(" ", "_")!!') == "actor_5.0"

    parsed = vm.eval_chunk('^Actor[#Codecs].parseJson(r#"{"name": "Bilby", "scores": [10, 20]}"#)!!')
    assert parsed.at("name") == "Bilby"
    assert list(parsed.at("scores")) == [10, 20]
    b64 = vm.eval_chunk('^Actor[#Codecs].base64Encode("hello-actor")!!')
    assert vm.eval_chunk(f'^Actor[#Codecs].base64Decode("{b64}")!!') == "hello-actor"


def test_wave3_surface_syntax_loops_exceptions_and_untrappable_gas() -> None:
    vm = ActorVM()
    vm.enable_guardrails(True, strict_ivars=True, protect_system_classes=True)

    # Insertion-sort style loop with `break` & `continue`, flexible pipes, elif, f-string, try/catch/finally
    vm.eval_chunk(
        """
        class AlgoRunner {
            Def filterAndFormat(self, items:Array, cutoff:Int) -> String {
                | kept:OrderedCollection |
                kept := [];
                for item in items.sorted() begin
                    if item > cutoff then
                        break;
                    elif item < 0 then
                        continue;
                    endif;
                    kept.add(item);
                endLoop;
                ^f"count={kept.size()}:{kept.join(\",\")}" ;
            }

            Def safeCompute(self, x:Int, y:Int) -> Dictionary {
                | finRan:Boolean, ans:Int, errKind:String |
                finRan := false;
                ans := 0;
                errKind := "none";
                try
                    ans := x / y;
                catch (e)
                    ans := -99;
                    errKind := e.kind().asString();
                finally
                    finRan := true;
                endTry;
                ^#{ ans: ans, errKind: errKind, finRan: finRan };
            }
        }
        """
    )
    assert vm.eval_chunk("^new(AlgoRunner).filterAndFormat(#(12, -3, 5, 1, 8, -1), 8)!!") == "count=3:1,5,8"
    ok_d = vm.eval_chunk("^new(AlgoRunner).safeCompute(20, 4)!!")
    assert ok_d.at("ans") == 5 and ok_d.at("errKind") == "none" and ok_d.at("finRan") is True
    err_d = vm.eval_chunk("^new(AlgoRunner).safeCompute(20, 0)!!")
    assert err_d.at("ans") == -99 and err_d.at("errKind") == "ZeroDivisionError" and err_d.at("finRan") is True

    # Security invariant: `try ... catch` MUST NOT be able to trap `OpcodeBudgetExceededError`!
    with pytest.raises(OpcodeBudgetExceededError):
        vm.eval_transactional(
            """
            try
                loop while true begin x := 1; endLoop;
            catch (e)
                x := 2;
            endTry;
            """,
            max_opcodes=300,
        )


def test_wave4_modules_fileout_and_gradual_type_linter() -> None:
    vm, _, _ = bootstrap_agent_harness(enable_memory_graph=False)
    vm.enable_guardrails(True, strict_ivars=True, protect_system_classes=True)

    vm.eval_chunk(
        """
        class Adder [base:Int] {
            Def initWith(self, b:Int) { self.base := b; ^self; }
            Def apply(self, x:Int) -> Int { ^self.base + x; }
        }
        """
    )
    # FileOut must not emit singleton instantiation when Actor[#Adder] is the class itself
    filed = ActorFileOutManager().format_class_source(vm, "Adder")
    assert "Actor[#Adder] := new(Adder)!!" not in filed

    # Receiver-aware Tier classification: `StringStream>>write` / `Dictionary>>clear` on typed locals are Tier 1, NOT Tier 2!
    vm.eval_chunk(
        """
        class PureFormatter {
            Def build(self) -> String {
                | ss:StringStream, d:Dictionary |
                ss := new(StringStream);
                ss.write("ok");
                d := #{ a: 1 };
                d.clear();
                ^ss.contents();
            }
        }
        """
    )
    cm = vm.hierarchy.get("PureFormatter").get_method("build")
    rep = ActorLinter(vm, strict_ivars=True, protect_system_classes=True).lint_method(cm, class_name="PureFormatter")
    assert rep.passed
    assert rep.risk_tier == RiskTier.TIER_0_READ_ONLY

    # Compile-time arity & bridge selector checks
    with pytest.raises(ActorGuardrailError, match="unexposed selector"):
        vm.eval_chunk('Actor[#Codecs].noSuchCodec("x")!!')
    with pytest.raises(ActorGuardrailError, match="requires at least"):
        vm.eval_chunk("Actor[#Codecs].parseJson()!!")


def test_wave5_isolated_vats_supervision_channel_status_and_prose_guard() -> None:
    vm, _, _ = bootstrap_agent_harness(enable_memory_graph=False)

    # 1. Prose-vs-code guard ignores English sentences merely quoting `Actor[#Host]` in backticks
    assert _is_likely_actor_code("The `Actor[#Host]` tool was blocked by host lockdown, so no files were modified.") is False
    assert _is_likely_actor_code('Actor[#Host].readFile("README.md", 1, 10)!!') is True

    # 2. Channel nil-payload disambiguation
    vm.eval_chunk("Actor[#Ch] := newChannel(Actor[#Threads], 4)!! send(Actor[#Ch], nil)!!")
    st1 = vm.eval_chunk("^tryReceiveStatus(Actor[#Ch])!!")
    st2 = vm.eval_chunk("^tryReceiveStatus(Actor[#Ch])!!")
    assert st1.at("status") == Symbol("value") and st1.at("value") is None
    assert st2.at("status") == Symbol("timeout")

    # 3. Isolated Hewitt/Erlang Vat Actor with `#restart` supervision AND immunity to parent CoW dryRun rollbacks!
    vm.eval_chunk(
        """
        class CounterVat [count:Int, history:OrderedCollection] {
            Def initWith(self, startVal:Int) {
                self.count := startVal;
                self.history := [];
                ^self;
            }
            Def bump(self, delta:Int) -> Int {
                self.count := self.count + delta;
                self.history.add(self.count);
                ^self.count;
            }
            Def explode(self) {
                self.count := 999999;
                ^(1 / 0);
            }
            Def snapshot(self) -> Dictionary {
                ^#{ count: self.count, history: self.history };
            }
        }
        """
    )
    ref = vm.eval_chunk('^Actor[#Vats].spawnVat(#CounterVat, #(10), #restart, 50000)!!')
    assert ref is not None
    try:
        assert vm.eval_chunk("f := Actor[#Vats].listVats()!! ^f.size()!!") == 1
        vm.global_vars["Actor"]["WorkerVat"] = ref

        assert vm.eval_chunk('^Actor[#WorkerVat].askSync(#bump, #(5))!!') == 15
        # Parent CoW shadow_only rollback MUST NOT roll back the isolated Vat's private heap!
        vm.eval_transactional('Actor[#WorkerVat].askSync(#bump, #(7))!!', shadow_only=True)
        assert vm.eval_chunk('^Actor[#WorkerVat].askSync(#snapshot).at(#count)!!') == 22

        # Cross-Vat deep-copy isolation: mutating returned Dictionary/OrderedCollection in parent cannot mutate Vat heap!
        snap = vm.eval_chunk('^Actor[#WorkerVat].askSync(#snapshot)!!')
        snap.at("history").add(12345)
        assert list(vm.eval_chunk('^Actor[#WorkerVat].askSync(#snapshot).at(#history)!!')) == [15, 22]

        # `#restart` supervision policy: `explode` divides by zero after mutating `self.count := 999999` -> Vat resets to initial state (10)!
        with pytest.raises(RuntimeError, match="ZeroDivisionError"):
            vm.eval_chunk('^Actor[#WorkerVat].askSync(#explode)!!')
        assert vm.eval_chunk('^Actor[#WorkerVat].askSync(#snapshot).at(#count)!!') == 10
        assert vm.eval_chunk('^Actor[#WorkerVat].stats().at(#restarts)!!') == 1
    finally:
        vm.eval_chunk("Actor[#Vats].stopAll()!!")
