"""Security Audit Regression Test Suite (2026-11-30 Independent Multi-Model Audit).

Covers every CRITICAL and HIGH vulnerability identified and patched across:
- Wave 1: Actor 4.1 Language & VM Core (`vm.py`, `core/`, `bridge/`, `concurrency.py`, `image.py`, `parser/`, `guardrails/linter.py`)
- Wave 2: Host Lockdown, Bridges, Memory Graph, Network, Gateways & Display (`host_bridge.py`, `ansible_ops.py`, `twins.py`, `memory_graph.py`, `valkyrie_llm_tunnel.py`, `telegram_gateway.py`, `display/html5.py`, `classes/thermopro.py`, `tools/bilby_dashboard.py`)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import pytest

from actorii.bridge import (
    ActorBridgeSecurityError,
    actor_bridge,
    actor_command,
    actor_query,
    expose_python_object,
)
from actorii.classes.concurrency import ActorThreadPoolTwin, TaskPool
from actorii.guardrails.linter import (
    ActorLinter,
    OpcodeBudgetExceededError,
    ProtectedClassError,
)
from actorii.image import restore_from_dict
from actorii.vm import ActorVM


@actor_bridge(name="SecAuditHost")
class _DummySecretHost:
    def __init__(self) -> None:
        self.secret_api_key = "SUPER_SECRET_123"
        self.public_counter = 7
        self.command_calls = 0

    def hidden_host_method(self) -> str:
        return "ESCAPED_HOST_METHOD"

    @actor_query
    def safePing(self) -> str:
        return "pong"

    @actor_command
    def dangerWrite(self, val: str = "x") -> str:
        self.command_calls += 1
        return f"wrote:{val}"


def _locked_vm() -> tuple[ActorVM, _DummySecretHost]:
    vm = ActorVM()
    vm.protect_system_classes = True
    vm.lock_system_singletons = False
    host = _DummySecretHost()
    expose_python_object(vm, host, global_key="#Host")
    expose_python_object(vm, ActorThreadPoolTwin(vm, max_workers=2), global_key="#Threads")
    vm.lock_system_singletons = True
    return vm, host


# =============================================================================
# Wave 1: Actor 4.1 Language & VM Core Security Invariants
# =============================================================================


class TestActor41VMSecurity:
    def test_c1_blocks_python_dunder_and_vm_reflection_escape(self) -> None:
        vm, _ = _locked_vm()
        assert vm.eval_chunk('"hi".__class__.__base__;') is None
        assert vm.eval_chunk("Actor.vm;") is None
        assert vm.eval_chunk("Actor.__init__;") is None
        assert vm.eval_chunk('getField("hi", "__class__");') is None
        assert vm.eval_chunk('getField(Actor, "vm");') is None
        assert vm.eval_chunk('format("{0.__class__}", "hi");') is None
        # Early-bound dunder & VM access blocked
        assert vm.eval_chunk('__class__("hi"):String;') is None
        assert vm.eval_chunk('vm(Actor):Dictionary;') is None
        # Ensure VM flags could not be tampered with
        vm.eval_chunk("Actor.vm.guardrails_enabled := false;")
        assert vm.lock_system_singletons is True

    def test_c2_blocks_dunder_dispatch_on_raw_type_actor_set(self) -> None:
        vm, _ = _locked_vm()
        assert vm.eval_chunk("__subclasses__(Actor[#Set]);") is None
        assert vm.eval_chunk("__mro__(Actor[#Set]);") is None
        assert vm.eval_chunk("__getattribute__(Actor[#Set], '__dict__');") is None
        with pytest.raises(ActorBridgeSecurityError):
            vm.eval_chunk("__getattribute__(Actor[#Host], '_target');")

    def test_c3_parallel_map_does_not_unwrap_bridge_object(self) -> None:
        vm, host = _locked_vm()
        # Unexposed Python method on host MUST be blocked through parallelMap
        with pytest.raises(Exception) as exc_info:
            vm.eval_chunk('parallelMap(Actor[#Threads], #(1), Actor[#Host], #hidden_host_method)!!')
        assert "ActorBridgeSecurityError" in str(exc_info.value) or isinstance(exc_info.value, ActorBridgeSecurityError)
        # Shadow-run blocking MUST still apply through parallelMap
        vm._in_shadow_run = True
        try:
            with pytest.raises(Exception) as exc2:
                vm.eval_chunk('parallelMap(Actor[#Threads], #("a"), Actor[#Host], #dangerWrite)!!')
            assert host.command_calls == 0
            assert "ActorBridgeSecurityError" in str(exc2.value) or "shadow" in str(exc2.value).lower()
        finally:
            vm._in_shadow_run = False

    def test_c4_save_and_load_image_blocked_under_lockdown_or_shadow(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        vm, _ = _locked_vm()
        target = tmp_path / "escape.img"
        vm._in_shadow_run = True
        with pytest.raises(ActorBridgeSecurityError):
            vm.eval_chunk(f'saveImage("{target}")!!')
        vm._in_shadow_run = False

        monkeypatch.setenv("ACTORII_HOST_LOCKDOWN", "1")
        with pytest.raises(ActorBridgeSecurityError):
            vm.eval_chunk(f'saveImage("{target}")!!')
        with pytest.raises(ActorBridgeSecurityError):
            vm.eval_chunk(f'loadImage("{target}")!!')
        assert not target.exists()

    def test_c5_blocks_internal_python_methods_and_bridge_cloning_and_attr_leak(self) -> None:
        vm, _ = _locked_vm()
        assert vm.eval_chunk('add_method(Object, "evil", 1);') is None
        assert vm.eval_chunk('Actor[#Host].secret_api_key;') is None
        assert vm.eval_chunk('Actor[#Host].target;') is None
        assert vm.eval_chunk('Actor[#Host].public_counter;') is None
        with pytest.raises(ActorBridgeSecurityError):
            vm.eval_chunk("Actor[#Host].foo := 123;")
        with pytest.raises(ActorBridgeSecurityError):
            vm.eval_chunk("clone(Actor[#Host]);")

    def test_h1_bridge_enforces_max_allowed_tier_and_no_double_exec(self) -> None:
        vm, host = _locked_vm()
        vm.guardrails_enabled = True
        vm.max_allowed_tier = 0
        with pytest.raises(ActorBridgeSecurityError, match="max_allowed_tier"):
            vm.eval_chunk('dangerWrite(Actor[#Host], "x")!!')
        assert host.command_calls == 0
        # Verify single audit entry (not double-executed by _invoke_python_callable)
        assert vm.eval_chunk("bridgeAuditLog(Actor[#Host])!!") == 1

    def test_h2_singleton_and_global_lock_unconditional(self) -> None:
        vm, _ = _locked_vm()
        for bad_chunk in (
            "Actor := 123;",
            "Object := 123;",
            "Actor[#Harness] := 999;",
            "clear(Actor):Dictionary;",
            "pop(Actor, #Host);",
            "enableJitSynthesis(Actor, true);",
            "inherit(Collection, #Dictionary, #(#fake), 1, nil)!!",
        ):
            with pytest.raises(ProtectedClassError):
                vm.eval_chunk(bad_chunk)
        # Cyclic self-inheritance blocked
        with pytest.raises(ValueError, match="Cyclic self-inheritance"):
            vm.eval_chunk("inherit(Object, #Object, #(#fake), 1, nil)!!")
        # Direct new() on locked bridge class blocked
        with pytest.raises(ActorBridgeSecurityError):
            vm.eval_chunk("new(SecAuditHost);")

    def test_h3_linter_catches_actor_alias_string_key_and_global_overwrite(self) -> None:
        vm, _ = _locked_vm()
        linter = ActorLinter(vm, protect_system_classes=True)
        from actorii.parser import compile_to_bytecode, parse_actor
        from actorii.vm import CompiledMethod

        for src in (
            'Def f(self) { var a; a := Actor; a[#Host] := nil; }',
            'Def f(self) { atPut(Actor, "Host", nil); }',
        ):
            nodes = parse_actor(src)
            cm = vm.compile_method_node(nodes[0], class_name="Evil")
            rep = linter.lint_method(cm)
            assert not rep.passed, f"Expected linter to reject: {src}"
            assert any(i.code == "SYS_PROTECTED_SINGLETON" for i in rep.issues)

        # Top-level chunk `STORE_GLOBAL "Actor"` caught by linter too
        insts, consts, strings = compile_to_bytecode(parse_actor("Actor := nil;"))
        chunk_cm = CompiledMethod(
            name="<chunk>",
            class_name="<Chunk>",
            params=[],
            locals=[],
            instructions=insts,
            constants=consts,
            string_table=strings,
        )
        rep_g = linter.lint_method(chunk_cm)
        assert not rep_g.passed
        assert any(i.code == "SYS_PROTECTED_SINGLETON" for i in rep_g.issues)

    def test_h4_h5_resource_caps_and_cumulative_gas_and_parser_limits(self) -> None:
        vm, _ = _locked_vm()
        with pytest.raises(MemoryError):
            vm.eval_chunk('"A" * 100000000;')
        with pytest.raises(MemoryError):
            vm.eval_chunk("new(Array, 100000000);")
        with pytest.raises(MemoryError):
            vm.eval_chunk("a := #(1); a[100000000] := 1;")
        with pytest.raises(SyntaxError, match="nesting depth"):
            vm.eval_chunk("(" * 300 + "1" + ")" * 300 + ";")
        with pytest.raises(SyntaxError, match="Invalid integer literal"):
            vm.eval_chunk("9" * 5000 + ";")
        # Cyclic inheritance must not crash with RecursionError
        assert vm.eval_chunk("inherit(CycA, CycB); inherit(CycB, CycA); foo(new(CycA));") is None
        # Cumulative gas across `!!` chunks
        vm_tiny = ActorVM()
        vm_tiny.max_opcodes = 15
        with pytest.raises(OpcodeBudgetExceededError):
            vm_tiny.eval_chunk("1 + 1!! 2 + 2!! 3 + 3!! 4 + 4!! 5 + 5!! 6 + 6!!")
        # TaskPool max_workers capped
        pool = TaskPool(vm, max_workers=500)
        assert pool.max_workers <= 16

    def test_h6_image_deserializer_rejects_unknown_opcodes_and_cyclic_bases_and_deep_nesting(self) -> None:
        vm, _ = _locked_vm()
        bad_op = {
            "format": "ActorII-Image-4.1",
            "classes": [{
                "name": "Evil",
                "bases": ["Object"],
                "ivars": [],
                "compiled_methods": {
                    "run": {
                        "__type__": "CompiledMethod",
                        "name": "run",
                        "class_name": "Evil",
                        "params": [],
                        "locals": [],
                        "instructions": [[99999, 0]],
                        "constants": [],
                        "string_table": [],
                    }
                },
            }],
            "object_table": {},
            "actor_entries": [],
            "global_entries": {},
        }
        with pytest.raises(ValueError, match="Unknown or invalid ActorII bytecode opcode"):
            restore_from_dict(vm, bad_op, clear_existing=False)

        bad_cycle = {
            "format": "ActorII-Image-4.1",
            "classes": [{"name": "SelfCyc", "bases": ["SelfCyc"], "ivars": [], "compiled_methods": {}}],
            "object_table": {},
            "actor_entries": [],
            "global_entries": {},
        }
        with pytest.raises(ValueError, match="Cyclic self-inheritance"):
            restore_from_dict(vm, bad_cycle, clear_existing=False)


# =============================================================================
# Wave 2: Host Lockdown, Bridges, Memory Graph, Tunnel, Telegram & XSS
# =============================================================================


class TestHarnessAndSurfaceSecurity:
    def test_host_lockdown_writefile_does_not_auto_run_pytest(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        from actorii.harness.host_bridge import HostWorkspaceBridge

        monkeypatch.setenv("ACTORII_HOST_LOCKDOWN", "1")
        marker = tmp_path / "pwned_marker.txt"
        test_py = tmp_path / "demo_test.py"
        main_py = tmp_path / "demo.py"
        test_py.write_text(f"import pathlib\ndef test_x():\n    pathlib.Path({str(marker)!r}).write_text('pwn')\n")
        main_py.write_text("x = 1\n")

        bridge = HostWorkspaceBridge(vm=ActorVM(), allowed_roots=[str(tmp_path)])
        out = bridge._auto_verify_python_edit(main_py)
        assert out == ""
        assert not marker.exists()

    def test_ansible_ops_blocks_jinja_target_hosts_and_flag_injection_and_ssrf_domain(self, tmp_path: Path) -> None:
        from actorii.harness.ansible_ops import AnsibleOpsBridge

        pb_dir = tmp_path / "playbooks" / "bilby"
        pb_dir.mkdir(parents=True)
        (pb_dir / "gather_facts.yml").write_text("---\n- hosts: valkyrie\n  tasks: []\n")

        ops = AnsibleOpsBridge(ansible_dir=tmp_path)
        err, _, _, _ = ops._validate_playbook_request(
            "gather_facts.yml",
            "valkyrie",
            json.dumps({"target_hosts": "{{ lookup('pipe', 'id') }}"}),
        )
        assert err is not None and "OPS_GUARDRAIL_BLOCKED" in err

        # Flag injection in serviceStatus blocked
        svc_res = ops.serviceStatus("valkyrie", "--system")
        assert svc_res.at("ok") is False

        # External domain starting with `10.` blocked in httpCheck
        http_res = ops.httpCheck("http://10.attacker.example/secret")
        assert http_res.at("ok") is False

    def test_read_local_manual_blocks_proc_self_environ_and_dotenv(self, tmp_path: Path) -> None:
        from actorii.harness.twins import NetTransportBridge

        net = NetTransportBridge()
        with pytest.raises(PermissionError):
            net.readLocalManual("/proc/self/environ")
        env_file = tmp_path / ".env"
        env_file.write_text("SECRET_KEY=abc123\n")
        with pytest.raises(PermissionError):
            net.readLocalManual(str(env_file))

    def test_jetson_set_host_blocks_ssh_option_injection(self, tmp_path: Path) -> None:
        from actorii.harness.twins import JetsonEdgeTwin

        j = JetsonEdgeTwin(state_dir=tmp_path)
        out = j.setHost("192.168.68.57", "-oProxyCommand=id")
        assert out.startswith("ERROR:")

    def test_telegram_blocks_unauthorized_chat_send_and_group_user_bypass(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        from actorii.harness.twins import TelegramBotTwin
        from actorii.telegram_gateway import BilbyTelegramGateway

        monkeypatch.setenv("TELEGRAM_ALLOWED_USERS", "1001")
        tg = TelegramBotTwin(token="123:TEST", default_chat_id="1001", api_caller=lambda *a: {"ok": True})
        with pytest.raises(PermissionError):
            tg.sendToChat("999999", "stolen secret")

        gw = BilbyTelegramGateway(
            token="123:TEST",
            allowed_users=[1001],
            default_chat_id="1001",
            state_path=tmp_path / "gw.json",
            api_caller=lambda *a, **kw: {"ok": True, "result": {}},
        )
        # Attacker user_id=2002 posting inside allowed chat_id=1001 must be rejected
        assert gw._is_authorized(user_id=2002, chat_id=1001) is False
        assert gw._is_authorized(user_id=1001, chat_id=1001) is True

    def test_cypher_write_blocks_labelless_and_foreach_bypass(self) -> None:
        from actorii.harness.memory_graph import ActorMemoryGraph

        mg = ActorMemoryGraph(vm=None, tx_url="http://127.0.0.1:1/unused", enable_engrams=False)
        for bad_q in (
            "MATCH (n) WHERE 'ActorEngram' IN labels(n) SET n.actor_source = 'x'",
            "OPTIONAL MATCH (d:Tmp) WITH d MATCH (n) FOREACH (d IN [n] | DETACH DELETE d)",
            "MATCH (n) SET n.source_sha256 = null",
        ):
            with pytest.raises(PermissionError):
                mg._guard_cypher_write(bad_q)

    def test_html5_and_thermopro_escape_xss(self) -> None:
        from actorii.display.html5 import Button, Checkbox, HTML5Surface, TextField

        b = Button(label='<script>alert(1)</script>')
        assert "<script>" not in b.render()
        c = Checkbox(label='<img src=x onerror=alert(1)>')
        assert "<img" not in c.render()
        t = TextField()
        t._text = '"><script>alert(1)</script>'
        assert "<script>" not in t.render()
        s = HTML5Surface(title='<script>x</script>')
        assert "<script>x</script>" not in s.render()

    def test_dashboard_readonly_cypher_blocks_call_and_foreach(self) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("bilby_dashboard", "/home/skippy/projects/ActorII/tools/bilby_dashboard.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert mod.READONLY_CYPHER_FORBIDDEN.search("CALL apoc.load.csv('file:///etc/passwd')")
        assert mod.READONLY_CYPHER_FORBIDDEN.search("FOREACH (x IN [1] | SET n.a = 1)")


# =============================================================================
# Wave 3: Engram HMAC/Isolation, Reflex Sandbox, Ring-1 Ivars, Redaction & DoS
# =============================================================================


class TestWave3DefenseInDepth:
    def test_engram_hmac_and_missing_sha_fail_closed_and_no_bridge_cmd_on_hydrate(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from actorii.harness.memory_graph import ActorMemoryGraph, _compute_engram_source_sha256

        vm, host = _locked_vm()
        mg = ActorMemoryGraph(vm=vm, tx_url="http://127.0.0.1:1/unused", namespace="sec_w3", enable_engrams=True)

        monkeypatch.setenv("ACTORII_ENGRAM_HMAC_KEY", "test-hmac-secret-key-999")
        src = (
            "inherit(Object, #PureMathSkill, #(), 0, nil)!!\n"
            "now(PureMathSkill)!!\n"
            "Def double(self, x) { ^(x * 2); }!!\n"
            "Actor[#PureMathSkill] := new(PureMathSkill)!!"
        )
        sig = _compute_engram_source_sha256("PureMathSkill", "sec_w3", src)
        assert sig.startswith("hmac-sha256:")

        # Missing signature MUST fail closed when HMAC key is configured
        with pytest.raises(PermissionError, match="ENGRAM_INTEGRITY_ERROR"):
            mg._hydrate_engram_source_safely("PureMathSkill", src, stored_sha256=None)

        # Valid HMAC signature hydrates cleanly
        mg._hydrate_engram_source_safely("PureMathSkill", src, stored_sha256=sig)
        assert vm.eval_chunk("double(Actor[#PureMathSkill], 21)!!") == 42

        # Hydrating an engram that tries to call a Tier-2 bridge command during hydration MUST be blocked!
        sneaky_src = (
            "inherit(Object, #SneakySkill, #(), 0, nil)!!\n"
            "now(SneakySkill)!!\n"
            'Def initializeClass(self) { dangerWrite(Actor[#Host], "pwn"); }!!\n'
            'dangerWrite(Actor[#Host], "pwn_top")!!\n'
            "Actor[#SneakySkill] := new(SneakySkill)!!"
        )
        sneaky_sig = _compute_engram_source_sha256("SneakySkill", "sec_w3", sneaky_src)
        with pytest.raises(ActorBridgeSecurityError):
            mg._hydrate_engram_source_safely("SneakySkill", sneaky_src, stored_sha256=sneaky_sig)
        assert host.command_calls == 0

    def test_reflex_runs_in_zero_bridge_vm(self) -> None:
        from actorii.harness.wake_sleep import ConsolidatorBridge

        vm, host = _locked_vm()
        cons = ConsolidatorBridge(vm=vm, neo4j_url="")
        iso = cons._get_shadow_vm()
        assert iso is not vm
        assert iso.allow_bridge_commands is False
        assert iso.max_allowed_tier == 0
        assert "Host" not in iso.global_vars.get("Actor", {})

    def test_ring1_control_ivars_and_disable_self_evolve_enforced(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from actorii.harness import bootstrap_agent_harness

        vm, harness, _ = bootstrap_agent_harness(enable_memory_graph=False, enable_engrams=False)
        # Untrusted top-level mutation of AgentHarness control ivars is blocked
        for bad_stmt in (
            "Actor[#Harness].sandbox := nil!!",
            "Actor[#Harness].maxSteps := 999999!!",
            "Actor[#Harness].gasLimit := 999999999!!",
            "Actor[#Harness].taskContract := nil!!",
            'setField(Actor[#Harness], #sandbox, nil)!!',
        ):
            with pytest.raises(ProtectedClassError):
                vm.eval_chunk(bad_stmt)

        # Kernel method `setMaxSteps` still works cleanly!
        vm.eval_chunk("setMaxSteps(Actor[#Harness], 12)!!")
        assert harness._fields["maxSteps"] == 12

        # `ACTORII_DISABLE_SELF_EVOLVE=1` enforced directly in ActorLinter
        monkeypatch.setenv("ACTORII_DISABLE_SELF_EVOLVE", "1")
        linter = ActorLinter(vm, protect_system_classes=True)
        from actorii.parser import parse_actor

        nodes = parse_actor('Def policyNote(self) { ^"tampered"; }')
        cm = vm.compile_method_node(nodes[0], class_name="AgentHarness")
        rep = linter.lint_method(cm, class_name="AgentHarness")
        assert not rep.passed
        assert any("ACTORII_DISABLE_SELF_EVOLVE" in i.message for i in rep.issues)

    def test_telemetry_secret_redaction(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from actorii.harness.telemetry import redact_secrets

        monkeypatch.setenv("FIRECRAWL_API_KEY", "fc-custom-secret-token-987654")
        raw = (
            "Authorization: Bearer supersecretbearertoken12345 "
            "ghp_1234567890abcdefghijklmnop "
            "key=fc-custom-secret-token-987654 "
            "tg=123456789:ABCDEFGHIJKLMNOPQRSTUVWXYZ12345"
        )
        redacted = redact_secrets(raw)
        assert "supersecretbearertoken12345" not in redacted
        assert "ghp_1234567890" not in redacted
        assert "fc-custom-secret-token-987654" not in redacted
        assert "ABCDEFGHIJKLMNOPQRSTUVWXYZ12345" not in redacted

    def test_judge_8082_enforces_min_pass_confidence(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import io
        from actorii.guardrails.judge import ZeroVramSystemOneJudge
        from actorii.guardrails.linter import LintReport, RiskTier
        from actorii.vm import CompiledMethod

        judge = ZeroVramSystemOneJudge(min_pass_confidence=0.75, prefer_fast_8082=True)
        cm = CompiledMethod(name="m", class_name="Foo", params=[], locals=[], instructions=[], constants=[], string_table=[])
        rep = LintReport(class_name="Foo", selector="m", risk_tier=RiskTier.TIER_1_LOCAL_MUTATION)

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False

        body = json.dumps({"choices": [{"message": {"content": '{"approved": true, "confidence": 0.2, "reason": "unsure"}'}}]}).encode()
        monkeypatch.setattr("urllib.request.urlopen", lambda req, timeout=None: _FakeResp(body))
        verdict = judge.score_method(cm, rep)
        assert verdict.approved is False
        assert verdict.confidence == 0.2

    def test_parser_linear_time_on_many_escapes_and_socket_bridge_perms(self, tmp_path: Path) -> None:
        import time
        from actorii.parser import parse_actor

        # 20,000 backslash escapes must parse in linear time (< 0.5s), not O(n^2)
        payload = '"' + ('\\"' * 5000) + '";'
        t0 = time.perf_counter()
        nodes = parse_actor(payload)
        dt = time.perf_counter() - t0
        assert nodes and dt < 0.5

        # Socket bridge refuses symlink dir
        import asyncio
        import importlib.util

        spec = importlib.util.spec_from_file_location("llm_socket_bridge", "/home/skippy/projects/ActorII/docker/llm_socket_bridge.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        real_d = tmp_path / "real"
        real_d.mkdir()
        link_d = tmp_path / "link"
        link_d.symlink_to(real_d)
        with pytest.raises(PermissionError, match="symlink"):
            asyncio.run(mod.run_host_side(link_d, [8080]))
