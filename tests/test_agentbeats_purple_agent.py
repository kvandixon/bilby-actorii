"""Offline unit & A2A conformance tests for Bilby's AgentBeats purple-agent adapter."""

from __future__ import annotations

import json
import os
import threading
import urllib.request
from typing import Any, Dict

import pytest


@pytest.fixture(autouse=True)
def _isolate_actorii_env():
    """Prevent `BilbyPurpleRuntime._configure_llm_env_locked()` from leaking env vars into later test modules."""
    tracked = (
        "ACTORII_HOST_LOCKDOWN",
        "ACTORII_BENCH_STRICT",
        "ACTORII_DISABLE_DEMO_TWINS",
        "ACTORII_LLM_MODEL",
        "ACTORII_LLM_ENDPOINT",
        "ACTORII_LLM_API_KEY",
    )
    saved = {k: os.environ.get(k) for k in tracked}
    try:
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

from deploy.arena_adapters.agentbeats_purple_agent import (
    ADAPTER_PROVIDER_ENDPOINTS,
    BilbyPurpleRuntime,
    _TaskWallBudgetReached,
    _build_a2a_remote_host_bridge,
    build_agent_card,
    create_server,
    detect_external_json_tool_protocol,
    normalize_provider_model_and_endpoint,
    parse_and_validate_json_tool_call,
    parse_swebench_problem,
    parse_terminal_bench_shell_v1,
    resolve_endpoint_api_key,
    resolve_runtime_llm_config,
    strip_binary_diff_hunks,
    wrap_command_with_soft_timeout,
)


def _http_json(url: str, payload: Dict[str, Any] | None = None) -> Dict[str, Any]:
    if payload is None:
        req = urllib.request.Request(url, method="GET")
    else:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_resolve_llm_api_key_matches_target_endpoint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ACTORII_LLM_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-111")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-gemini-222")
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-333")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-ds-444")

    assert resolve_endpoint_api_key(ADAPTER_PROVIDER_ENDPOINTS["openai"]) == "sk-openai-111"
    assert resolve_endpoint_api_key(ADAPTER_PROVIDER_ENDPOINTS["gemini"]) == "AIza-gemini-222"
    assert resolve_endpoint_api_key(ADAPTER_PROVIDER_ENDPOINTS["openrouter"]) == "sk-or-333"
    assert resolve_endpoint_api_key(ADAPTER_PROVIDER_ENDPOINTS["deepseek"]) == "sk-ds-444"

    monkeypatch.setenv("ACTORII_LLM_API_KEY", "sk-override-999")
    assert resolve_endpoint_api_key(ADAPTER_PROVIDER_ENDPOINTS["gemini"]) == "sk-override-999"


def test_normalize_litellm_agent_llm_prefixes(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "ACTORII_LLM_ENDPOINT",
        "VALKYRIE_LLM_URL",
        "ACTORII_LLM_MODEL",
        "ACTORII_LLM_PROVIDER",
        "AGENT_LLM",
        "OPENAI_BASE_URL",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    assert normalize_provider_model_and_endpoint("openai/gpt-4o-mini") == (
        "gpt-4o-mini",
        ADAPTER_PROVIDER_ENDPOINTS["openai"],
    )
    assert normalize_provider_model_and_endpoint("gemini/gemini-2.5-flash") == (
        "gemini-2.5-flash",
        ADAPTER_PROVIDER_ENDPOINTS["gemini"],
    )
    assert normalize_provider_model_and_endpoint("deepseek/deepseek-chat") == (
        "deepseek-chat",
        ADAPTER_PROVIDER_ENDPOINTS["deepseek"],
    )
    assert normalize_provider_model_and_endpoint("openrouter/qwen/qwen3-coder") == (
        "qwen/qwen3-coder",
        ADAPTER_PROVIDER_ENDPOINTS["openrouter"],
    )

    monkeypatch.setenv("AGENT_LLM", "gemini/gemini-2.5-flash")
    assert resolve_runtime_llm_config() == ("gemini-2.5-flash", ADAPTER_PROVIDER_ENDPOINTS["gemini"])

    monkeypatch.delenv("AGENT_LLM")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert resolve_runtime_llm_config() == ("gpt-4o-mini", ADAPTER_PROVIDER_ENDPOINTS["openai"])

    monkeypatch.setenv("OPENAI_BASE_URL", "https://custom.proxy.example/v1")
    assert resolve_runtime_llm_config() == (
        "gpt-4o-mini",
        "https://custom.proxy.example/v1/chat/completions",
    )


def test_agent_card_conformance() -> None:
    card = build_agent_card("http://127.0.0.1:9009", model="openai/gpt-4o-mini", streaming=True)
    for field in (
        "name",
        "description",
        "url",
        "version",
        "capabilities",
        "defaultInputModes",
        "defaultOutputModes",
        "skills",
    ):
        assert field in card
    assert card["url"] == "http://127.0.0.1:9009/"
    assert card["capabilities"]["streaming"] is True
    assert "text" in card["defaultInputModes"]
    assert "text" in card["defaultOutputModes"]
    assert "text/csv" in card["defaultOutputModes"]
    assert len(card["skills"]) >= 1


def test_stdlib_a2a_server_no_duplicate_reply_and_context_isolation() -> None:
    seen_contexts: Dict[str, int] = {}

    def _fake_runner(prompt: str, max_steps: int, context_id: str) -> Dict[str, Any]:
        seen_contexts[context_id] = seen_contexts.get(context_id, 0) + 1
        return {
            "reply": f"COMPLETE: echo({prompt}) turn={seen_contexts[context_id]}",
            "status": "completed",
            "steps": 1,
        }

    rt = BilbyPurpleRuntime(model="openai/gpt-4o-mini", runner=_fake_runner)  # type: ignore[arg-type]
    server = create_server(host="127.0.0.1", port=0, card_url="http://127.0.0.1:9009", runtime=rt)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{port}"
        health = _http_json(f"{base}/health")
        assert health["ok"] is True

        for path in ("/.well-known/agent-card.json", "/.well-known/agent.json"):
            card = _http_json(f"{base}{path}")
            assert card["name"] == "Bilby (ActorII)"

        # Turn 1 on ctx-A
        res1 = _http_json(
            f"{base}/",
            {
                "jsonrpc": "2.0",
                "id": "r1",
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "contextId": "ctx-A",
                        "parts": [{"kind": "text", "text": "hello"}],
                    }
                },
            },
        )
        task1 = res1["result"]
        assert task1["status"]["state"] == "completed"
        # Critical AgentBeats messenger.py contract: never duplicate reply in status.message + artifacts
        assert "message" not in task1["status"]
        assert len(task1["artifacts"]) == 1
        assert task1["artifacts"][0]["parts"][0]["text"] == "echo(hello) turn=1"

        # Turn 2 on same ctx-A preserves turn counter; ctx-B is isolated
        res2 = _http_json(
            f"{base}/",
            {
                "jsonrpc": "2.0",
                "id": "r2",
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "contextId": "ctx-A",
                        "parts": [{"kind": "text", "text": "again"}],
                    }
                },
            },
        )
        assert res2["result"]["artifacts"][0]["parts"][0]["text"] == "echo(again) turn=2"

        res3 = _http_json(
            f"{base}/",
            {
                "jsonrpc": "2.0",
                "id": "r3",
                "method": "message/send",
                "params": {
                    "message": {
                        "role": "user",
                        "contextId": "ctx-B",
                        "parts": [{"kind": "text", "text": "fresh"}],
                    }
                },
            },
        )
        assert res3["result"]["artifacts"][0]["parts"][0]["text"] == "echo(fresh) turn=1"

        # tasks/get + tasks/cancel
        got = _http_json(
            f"{base}/",
            {"jsonrpc": "2.0", "id": "r4", "method": "tasks/get", "params": {"id": task1["id"]}},
        )
        assert got["result"]["id"] == task1["id"]

        canceled = _http_json(
            f"{base}/",
            {"jsonrpc": "2.0", "id": "r5", "method": "tasks/cancel", "params": {"id": task1["id"]}},
        )
        assert canceled["result"]["status"]["state"] == "canceled"
    finally:
        server.shutdown()
        server.server_close()


_SAMPLE_TAU2_TURN1 = """# Airline Agent Policy
Always verify reservation details before modifying bookings.

Here's a list of tools you can use (you can use at most one tool at a time):
[
  {
    "type": "function",
    "function": {
      "name": "get_reservation_details",
      "description": "Fetch reservation details.",
      "parameters": {"type": "object", "properties": {"reservation_id": {"type": "string"}}}
    }
  }
]

Additionally, you can respond to the user with the following call:
{
  "type": "function",
  "function": {
    "name": "respond",
    "description": "Respond directly to the user.",
    "parameters": {"type": "object", "properties": {"content": {"type": "string"}}}
  }
}

Please respond in JSON format.
The JSON should contain:
- "name": the tool call function name.
- "arguments": the arguments for the tool call.

Now here are the user messages:
Hi, can you check reservation RES123?"""


def test_detect_external_json_tool_protocol() -> None:
    assert detect_external_json_tool_protocol("Compute 27 * 14 and reply with ONLY the integer.") is None

    proto = detect_external_json_tool_protocol(_SAMPLE_TAU2_TURN1)
    assert proto is not None
    assert proto["tool_names"] == ["get_reservation_details", "respond"]
    assert proto["respond_tool"] == "respond"
    assert proto["initial_user_msg"] == "Hi, can you check reservation RES123?"
    assert "Airline Agent Policy" in proto["system_prompt"]
    assert "valid JSON object" in proto["system_prompt"]


def test_parse_and_validate_json_tool_call() -> None:
    allowed = ["get_reservation_details", "respond"]

    # Markdown fenced + thinking tags
    raw = '<think>need lookup</think>\n```json\n{"name": "get_reservation_details", "arguments": {"reservation_id": "RES123"}}\n```'
    parsed, err = parse_and_validate_json_tool_call(raw, allowed_tools=allowed)
    assert err is None
    assert json.loads(parsed or "") == {
        "name": "get_reservation_details",
        "arguments": {"reservation_id": "RES123"},
    }

    # Unknown tool rejected
    parsed2, err2 = parse_and_validate_json_tool_call(
        '{"name": "nonexistent_tool", "arguments": {}}', allowed_tools=allowed
    )
    assert parsed2 is None and err2 is not None and "unknown tool name" in err2

    # Plain prose rejected
    parsed3, err3 = parse_and_validate_json_tool_call(
        "Let me fetch the reservation details now.", allowed_tools=allowed
    )
    assert parsed3 is None and err3 is not None


def test_json_tool_multi_turn_pins_system_and_self_corrects() -> None:
    seen_calls: list[list[dict[str, str]]] = []
    scripted = iter(
        [
            # Turn 1 attempt 1: bad prose -> triggers self-correction
            "Let me fetch the reservation details now.",
            # Turn 1 attempt 2: valid JSON tool call
            '{"name": "get_reservation_details", "arguments": {"reservation_id": "RES123"}}',
            # Turn 2 after tool result: valid respond JSON
            '```json\n{"name": "respond", "arguments": {"content": "Your flight is on time."}}\n```',
        ]
    )

    def _fake_llm(messages: list[dict[str, str]]) -> str:
        seen_calls.append(messages)
        return next(scripted)

    rt = BilbyPurpleRuntime(model="openai/gpt-4o-mini", json_tool_llm=_fake_llm)
    t1 = rt.execute_turn(_SAMPLE_TAU2_TURN1, context_id="tau2-ep-1")
    assert json.loads(t1["reply"]) == {
        "name": "get_reservation_details",
        "arguments": {"reservation_id": "RES123"},
    }
    assert t1["steps"] == 2

    t2 = rt.execute_turn(
        "Tool 'get_reservation_details' result: {\"status\": \"on_time\"}",
        context_id="tau2-ep-1",
    )
    assert json.loads(t2["reply"]) == {
        "name": "respond",
        "arguments": {"content": "Your flight is on time."},
    }
    # Verify byte-identical pinned system prompt across turns and clean history (no transient retry noise)
    assert seen_calls[0][0]["role"] == "system"
    assert seen_calls[2][0]["content"] == seen_calls[0][0]["content"]
    assert [m["role"] for m in seen_calls[2]] == ["system", "user", "assistant", "user"]


def test_terminal_bench_shell_v1_multi_step_bridge() -> None:
    assert parse_terminal_bench_shell_v1("plain text") is None
    assert parse_terminal_bench_shell_v1('{"kind": "task", "protocol": "terminal-bench-shell-v1", "instruction": "fix git"}') is not None

    def _fake_tb_worker(instruction: str, exec_cb: Any) -> str:
        assert instruction == "Create /app/hello.txt containing OK"
        rc1, out1, _ = exec_cb("ls -la /app", 15)
        assert rc1 == 0 and "app" in out1
        rc2, _, _ = exec_cb("echo OK > /app/hello.txt", 30)
        assert rc2 == 0
        return "Created /app/hello.txt with OK."

    rt = BilbyPurpleRuntime(model="openai/gpt-4o-mini", tb_shell_worker=_fake_tb_worker)
    r1 = rt.execute_turn(
        json.dumps(
            {
                "kind": "task",
                "protocol": "terminal-bench-shell-v1",
                "instruction": "Create /app/hello.txt containing OK",
            }
        ),
        context_id="tb-ctx-1",
    )
    m1 = json.loads(r1["reply"])
    assert m1 == {"kind": "exec_request", "command": "ls -la /app", "timeout": 15}

    r2 = rt.execute_turn(
        json.dumps({"kind": "exec_result", "exit_code": 0, "stdout": "drwxr-xr-x app", "stderr": ""}),
        context_id="tb-ctx-1",
    )
    m2 = json.loads(r2["reply"])
    assert m2 == {"kind": "exec_request", "command": "echo OK > /app/hello.txt", "timeout": 30}

    r3 = rt.execute_turn(
        json.dumps({"kind": "exec_result", "exit_code": 0, "stdout": "", "stderr": ""}),
        context_id="tb-ctx-1",
    )
    m3 = json.loads(r3["reply"])
    assert m3 == {"kind": "final", "output": "Created /app/hello.txt with OK."}


def test_soft_shell_timeout_wrapper_and_live_execution() -> None:
    import subprocess

    wrapped, soft_s, outer_s = wrap_command_with_soft_timeout("python3 train.py", 300)
    assert soft_s == 280 and outer_s == 300
    assert "< /dev/null" in wrapped and "timeout" in wrapped

    wrapped2, soft_s2, outer_s2 = wrap_command_with_soft_timeout("ls -la", 15)
    assert soft_s2 == 15 and outer_s2 == 35

    recorded_outer: list[int] = []

    def _local_exec(cmd: str, timeout: int):
        recorded_outer.append(timeout)
        cp = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, timeout=timeout)
        return cp.returncode, cp.stdout, cp.stderr

    bridge = _build_a2a_remote_host_bridge(_local_exec)
    # 1. Interactive stdin-blocking `cat` returns immediately via `< /dev/null`
    res_cat = bridge.execShell("cat", 10)
    assert res_cat.startswith("[exit=0]")

    # 2. Slow command hits soft timeout cleanly (exit=124 + recovery note) instead of outer timeout
    res_hang = bridge.execShell("sleep 5", 1)
    assert "[exit=124]" in res_hang
    assert "[soft-timeout]" in res_hang
    assert recorded_outer[-1] == 21


def test_llm_client_transient_retry_and_sse_streaming(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.server
    from actorii.ai import ValkyrieLLMClient

    monkeypatch.setenv("ACTORII_LLM_MAX_RETRIES", "3")
    monkeypatch.setenv("ACTORII_LLM_RETRY_BASE_SEC", "0.05")
    monkeypatch.setenv("ACTORII_LLM_STREAM", "1")

    state = {"attempts": 0, "saw_stream_opts_removed": False}

    class _MockLLMHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            state["attempts"] += 1
            if state["attempts"] == 1:
                # Simulate Cloudflare 524 / 502 transient timeout on attempt 1
                self.send_response(524)
                self.end_headers()
                self.wfile.write(b"origin timeout")
                return
            if state["attempts"] == 2 and "stream_options" in body:
                # Simulate strict OpenAI proxy rejecting stream_options with 400
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b'{"error": "unknown field stream_options"}')
                return
            if "stream_options" not in body:
                state["saw_stream_opts_removed"] = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()
            frames = [
                b": keep-alive\n\n",
                b'data: {"choices":[{"index":0,"delta":{"content":"HELLO "},"finish_reason":null}]}\n\n',
                b'data: {"choices":[{"index":0,"delta":{"content":"WORLD"},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12}}\n\n',
                b"data: [DONE]\n\n",
            ]
            for f in frames:
                self.wfile.write(f)
                self.wfile.flush()

        def log_message(self, fmt: str, *args: object) -> None:
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _MockLLMHandler)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        client = ValkyrieLLMClient(endpoint=f"http://127.0.0.1:{port}/v1/chat/completions", model="test-model")
        out = client.complete_messages([{"role": "user", "content": "hi"}], max_tokens=32, temperature=0.0)
        assert out == "HELLO WORLD"
        assert state["attempts"] == 3
        assert state["saw_stream_opts_removed"] is True
        assert client.total_tokens == 12
    finally:
        srv.shutdown()
        srv.server_close()


def test_tunnel_proxy_sse_queue_heartbeats_and_fast_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.server
    import time
    from actorii.ai import ValkyrieLLMClient
    from deploy.arena_adapters.valkyrie_llm_tunnel import make_proxy_handler

    monkeypatch.setenv("ACTORII_LLM_STREAM", "1")
    monkeypatch.setenv("ACTORII_LLM_API_KEY", "vktoken12345")
    monkeypatch.setenv("ACTORII_LLM_MAX_RETRIES", "1")

    class _SlowUpstreamHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if body.get("model") == "bad-model":
                err = b'{"error":{"message":"bad model"}}'
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err)))
                self.end_headers()
                self.wfile.write(err)
                return
            # Simulate queued GPU wait before headers + mid-stream pause
            time.sleep(0.35)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"index":0,"delta":{"content":"STREAM_"},"finish_reason":null}]}\n\n')
            self.wfile.flush()
            time.sleep(0.25)
            self.wfile.write(b'data: {"choices":[{"index":0,"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n')
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def log_message(self, fmt: str, *args: object) -> None:
            pass

    up = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _SlowUpstreamHandler)
    up_port = up.server_address[1]
    up_th = threading.Thread(target=up.serve_forever, daemon=True)
    up_th.start()

    proxy = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        make_proxy_handler(
            f"http://127.0.0.1:{up_port}",
            "vktoken12345",
            heartbeat_sec=1.0,
            fast_path_sec=0.1,
        ),
    )
    proxy_port = proxy.server_address[1]
    proxy_th = threading.Thread(target=proxy.serve_forever, daemon=True)
    proxy_th.start()
    try:
        # 1. Queued SSE request receives : keep-alive heartbeat and streams cleanly end-to-end
        client = ValkyrieLLMClient(
            endpoint=f"http://127.0.0.1:{proxy_port}/v1/chat/completions",
            model="good-model",
        )
        assert client.complete_messages([{"role": "user", "content": "ping"}], max_tokens=16) == "STREAM_OK"

        # 2. Fast upstream 400 returns real HTTP 400 (fast-path preserved)
        req = urllib.request.Request(
            f"http://127.0.0.1:{proxy_port}/v1/chat/completions",
            data=json.dumps({"model": "bad-model", "messages": [], "stream": True}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer vktoken12345"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as ei:
            urllib.request.urlopen(req, timeout=5)
        assert ei.value.code == 400
    finally:
        proxy.shutdown()
        proxy.server_close()
        up.shutdown()
        up.server_close()


def test_remote_host_bridge_spin_guard_and_wall_budget() -> None:
    import time

    def _noop_exec(cmd: str, timeout: int):
        return 0, "ok", ""

    bridge = _build_a2a_remote_host_bridge(_noop_exec, max_steps=10, wall_budget_sec=0.15)
    # 4 consecutive curl calls trigger spin-guard and budget notice (warn_steps = 10 - 6 = 4)
    out = ""
    for i in range(4):
        out = bridge.execShell(f"curl -s http://example.invalid/{i}", 10)
    assert "[spin-guard]" in out
    assert "[budget-notice]" in out

    # After wall budget elapses, next command cleanly stops execution and marks harness complete
    class _FakeHarness:
        def __init__(self) -> None:
            self._fields = {"status": "running"}

    fh = _FakeHarness()
    bridge2 = _build_a2a_remote_host_bridge(_noop_exec, max_steps=12, wall_budget_sec=0.12, harness=fh)
    bridge2.execShell("ls /app", 10)
    time.sleep(0.15)
    stop_out = bridge2.execShell("ls /app", 10)
    assert "[wall-budget-reached]" in stop_out
    assert bridge2.wall_budget_exceeded is True
    assert str(fh._fields["status"]).lstrip("#") == "complete"


def test_remote_host_bridge_chunked_large_write_and_edit(tmp_path: Any) -> None:
    import subprocess

    seen_cmd_lens: list[int] = []

    def _local_exec(cmd: str, timeout: int):
        seen_cmd_lens.append(len(cmd))
        # Simulate Linux MAX_ARG_STRLEN (128 KiB) guardrail
        assert len(cmd) < 65536, f"Command exceeded chunk budget: {len(cmd)} bytes"
        cp = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, timeout=timeout)
        return cp.returncode, cp.stdout, cp.stderr

    bridge = _build_a2a_remote_host_bridge(_local_exec, max_steps=20, wall_budget_sec=60.0)
    target = tmp_path / "bottle_big.py"
    # ~160 KB file (> Linux 128 KiB MAX_ARG_STRLEN when base64-encoded!)
    big_content = ("# line padding 0123456789abcdef\n" * 5000) + "def _hkey(s):\n    return s\n"
    assert len(big_content) > 150000

    res_w = bridge.writeFile(str(target), big_content)
    assert res_w.startswith("Wrote ")
    assert target.read_text(encoding="utf-8") == big_content
    assert bridge.exec_count == 1
    assert len(seen_cmd_lens) > 2  # Must have chunked into multiple exec calls
    assert max(seen_cmd_lens) < 40000

    res_e = bridge.editFile(str(target), "def _hkey(s):\n    return s\n", "def _hkey(s):\n    return s.strip()\n")
    assert res_e.startswith("Edited ")
    assert "return s.strip()" in target.read_text(encoding="utf-8")
    assert bridge.exec_count == 2
    assert max(seen_cmd_lens) < 40000


def test_tunnel_proxy_numeric_default_reasoning_effort() -> None:
    import http.server
    from deploy.arena_adapters.valkyrie_llm_tunnel import make_proxy_handler

    captured: list[dict[str, Any]] = []

    class _CaptureHandler(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            captured.append(body)
            resp = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            self.wfile.write(resp)

        def log_message(self, fmt: str, *args: object) -> None:
            pass

    up = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _CaptureHandler)
    up_port = up.server_address[1]
    threading.Thread(target=up.serve_forever, daemon=True).start()
    proxy = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        make_proxy_handler(
            f"http://127.0.0.1:{up_port}",
            "vktok999",
            default_reasoning_effort="0.45",
        ),
    )
    proxy_port = proxy.server_address[1]
    threading.Thread(target=proxy.serve_forever, daemon=True).start()
    try:
        for payload in (
            {"model": "m", "messages": [{"role": "user", "content": "a"}]},
            {"model": "m", "messages": [{"role": "user", "content": "b"}], "reasoning_effort": "high"},
        ):
            req = urllib.request.Request(
                f"http://127.0.0.1:{proxy_port}/v1/chat/completions",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json", "Authorization": "Bearer vktok999"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                assert r.status == 200
        assert captured[0]["reasoning_effort"] == 0.45
        assert isinstance(captured[0]["reasoning_effort"], float)
        assert captured[1]["reasoning_effort"] == "high"
    finally:
        proxy.shutdown()
        proxy.server_close()
        up.shutdown()
        up.server_close()


def test_tb_worker_llm_turn_wall_budget_stops_no_host_spin(monkeypatch: pytest.MonkeyPatch) -> None:
    import http.server
    import time

    calls = {"n": 0}

    class _SpinningLLM(http.server.BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            n = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(n)
            calls["n"] += 1
            time.sleep(0.08)
            # Emit pure VM computation (no Actor[#Host] call) like feal-linear-cryptanalysis spin
            body = json.dumps({"choices": [{"message": {"content": "1 + 1!!"}}]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, fmt: str, *args: object) -> None:
            pass

    monkeypatch.setenv("ACTORII_TB_MAX_STEPS", "10")
    monkeypatch.setenv("ACTORII_TB_TASK_WALL_BUDGET_SEC", "0.15")
    monkeypatch.setenv("ACTORII_LLM_STREAM", "0")

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _SpinningLLM)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        rt = BilbyPurpleRuntime(model="test-model", endpoint=f"http://127.0.0.1:{port}/v1/chat/completions")
        out = rt._run_tb_shell_actor_worker("Test spin stop", lambda cmd, to: (0, "ok", ""))
        assert "time budget" in out.lower()
        assert calls["n"] < 5  # Must stop early via LLM wall-budget wrapper instead of burning all 10 steps
    finally:
        srv.shutdown()
        srv.server_close()


def test_swebench_problem_parsing_binary_strip_and_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    assert parse_swebench_problem("hello world") is None
    assert parse_swebench_problem('{"kind": "task", "instruction": "ls"}') is None

    payload = {
        "instance_id": "instance_demo__repo-1234",
        "problem_statement": "Fix null pointer in parser.py",
        "docker_image": "jefzda/sweap-images:demo.repo-1234",
        "base_commit": "abc123",
        "repo": "demo/repo",
    }
    parsed = parse_swebench_problem(json.dumps(payload))
    assert parsed is not None and parsed["instance_id"] == "instance_demo__repo-1234"

    raw_diff = (
        "diff --git a/foo.py b/foo.py\n"
        "--- a/foo.py\n"
        "+++ b/foo.py\n"
        "@@ -1 +1 @@\n"
        "-x = 1\n"
        "+x = 2\n"
        "diff --git a/icon.png b/icon.png\n"
        "Binary files a/icon.png and b/icon.png differ\n"
    )
    cleaned = strip_binary_diff_hunks(raw_diff)
    assert "foo.py" in cleaned and "icon.png" not in cleaned

    monkeypatch.delenv("ACTORII_LLM_MODEL", raising=False)
    monkeypatch.delenv("ACTORII_LLM_ENDPOINT", raising=False)
    monkeypatch.delenv("VALKYRIE_LLM_URL", raising=False)
    monkeypatch.delenv("AGENT_LLM", raising=False)
    monkeypatch.setenv("MODEL_NAME", "openai/inkling-2-mini-sq-15")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://proxy.example/v1")
    assert resolve_runtime_llm_config() == ("inkling-2-mini-sq-15", "https://proxy.example/v1/chat/completions")

    seen: list[dict[str, Any]] = []

    def _fake_swe(prob: dict[str, Any]) -> str:
        seen.append(prob)
        return json.dumps({"instance_id": prob["instance_id"], "patch": cleaned})

    rt = BilbyPurpleRuntime(model="openai/gpt-4o-mini", swebench_worker=_fake_swe)
    res = rt.execute_turn(json.dumps(payload), context_id="swe-1")
    out_obj = json.loads(res["reply"])
    assert out_obj["instance_id"] == "instance_demo__repo-1234"
    assert "+x = 2" in out_obj["patch"]
    assert len(seen) == 1


def test_mlebench_tar_extraction_validation_and_a2a_filepart_roundtrip(tmp_path) -> None:
    import base64
    import io
    import tarfile
    from deploy.arena_adapters.agentbeats_purple_agent import (
        detect_mlebench_task,
        find_best_mle_submission,
        safe_extract_tar_bytes,
        validate_mle_submission_csv,
    )

    # 1. Build a realistic competition.tar.gz matching mle-bench-green (`home/data/...`)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for rel, content in (
            ("home/data/description.md", b"# Demo Competition\nPredict y from x. Metric: Accuracy.\n"),
            ("home/data/train.csv", b"id,x,y\n1,0.1,0\n2,0.9,1\n"),
            ("home/data/test.csv", b"id,x\n10,0.2\n11,0.8\n"),
            ("home/data/sample_submission.csv", b"id,y\n10,0\n11,0\n"),
        ):
            info = tarfile.TarInfo(name=rel)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
    tar_bytes = buf.getvalue()

    # Detection & safe extraction
    mle = detect_mlebench_task(
        "You are participating in *MLE-bench*...",
        [{"name": "competition.tar.gz", "mime_type": "application/gzip", "bytes": tar_bytes}],
    )
    assert mle is not None and mle["file_name"] == "competition.tar.gz"
    assert detect_mlebench_task("Hello world", None) is None

    extract_dir = tmp_path / "ext"
    files = safe_extract_tar_bytes(tar_bytes, extract_dir)
    assert "home/data/description.md" in files
    data_dir = extract_dir / "home" / "data"

    # Tar-slip path traversal MUST be rejected
    evil_buf = io.BytesIO()
    with tarfile.open(fileobj=evil_buf, mode="w:gz") as tf:
        info = tarfile.TarInfo(name="../pwned.txt")
        info.size = 3
        tf.addfile(info, io.BytesIO(b"bad"))
    with pytest.raises(ValueError, match="Unsafe tar member"):
        safe_extract_tar_bytes(evil_buf.getvalue(), tmp_path / "evil")

    # Submission CSV validation (good vs bad)
    good_sub = tmp_path / "submission.csv"
    good_sub.write_text("id,y\n10,0\n11,1\n", encoding="utf-8")
    ok, msg = validate_mle_submission_csv(good_sub, data_dir)
    assert ok is True, msg

    bad_nan = tmp_path / "bad_nan.csv"
    bad_nan.write_text("id,y\n10,NaN\n11,1\n", encoding="utf-8")
    ok_nan, _ = validate_mle_submission_csv(bad_nan, data_dir)
    assert ok_nan is False

    bad_rows = tmp_path / "bad_rows.csv"
    bad_rows.write_text("id,y\n10,0\n", encoding="utf-8")
    ok_rows, _ = validate_mle_submission_csv(bad_rows, data_dir)
    assert ok_rows is False

    found_p, found_msg = find_best_mle_submission(tmp_path, data_dir)
    assert found_p is not None and found_p.name == "submission.csv" and "valid CSV" in found_msg

    # Full stdlib A2A JSON-RPC roundtrip with FilePart in -> FilePart out
    expected_csv = b"id,y\n10,0\n11,1\n"

    def _fake_mle(prompt_txt: str, payload: dict[str, Any]) -> dict[str, Any]:
        assert payload["tar_bytes"] == tar_bytes
        return {
            "reply": "Trained 5-fold CV LightGBM baseline.",
            "status": "completed",
            "steps": 3,
            "artifact_files": [{"name": "submission.csv", "mime_type": "text/csv", "bytes": expected_csv}],
        }

    rt = BilbyPurpleRuntime(model="openai/qwen3.8:latest", mlebench_worker=_fake_mle)
    srv = create_server(host="127.0.0.1", port=0, runtime=rt)
    port = srv.server_address[1]
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    try:
        rpc_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "message/send",
            "params": {
                "message": {
                    "kind": "message",
                    "role": "user",
                    "parts": [
                        {"kind": "text", "text": "You are participating in *MLE-bench*..."},
                        {
                            "kind": "file",
                            "file": {
                                "name": "competition.tar.gz",
                                "mimeType": "application/gzip",
                                "bytes": base64.b64encode(tar_bytes).decode("ascii"),
                            },
                        },
                    ],
                }
            },
        }
        resp = _http_json(f"http://127.0.0.1:{port}/", rpc_req)
        task_res = resp["result"]
        assert task_res["status"]["state"] == "completed"
        parts = task_res["artifacts"][0]["parts"]
        file_parts = [p for p in parts if p.get("kind") == "file"]
        assert len(file_parts) == 1
        assert file_parts[0]["file"]["name"] == "submission.csv"
        assert base64.b64decode(file_parts[0]["file"]["bytes"]) == expected_csv
    finally:
        srv.shutdown()
        srv.server_close()


def test_mlebench_wave2_trigger_and_unwrapped_command_logging(tmp_path) -> None:
    import os
    from deploy.arena_adapters.agentbeats_purple_agent import (
        _build_a2a_remote_host_bridge,
        _should_run_mle_wave2,
        find_best_mle_submission,
    )

    # Wave-2 triggers when stopped early with plenty of time & steps remaining
    assert _should_run_mle_wave2(elapsed_sec=400, wall_budget_sec=1200, exec_count=13, max_steps=24) is True
    # Does NOT trigger when >55% wall budget already spent, or <6 steps left, or short smoke test (<300s)
    assert _should_run_mle_wave2(elapsed_sec=700, wall_budget_sec=1200, exec_count=13, max_steps=24) is False
    assert _should_run_mle_wave2(elapsed_sec=300, wall_budget_sec=1200, exec_count=20, max_steps=24) is False
    assert _should_run_mle_wave2(elapsed_sec=30, wall_budget_sec=180, exec_count=5, max_steps=10) is False
    assert _should_run_mle_wave2(elapsed_sec=200, wall_budget_sec=1200, exec_count=5, max_steps=24, wall_budget_exceeded=True) is False

    # Bridge logs unwrapped command + metric/CV lines even when pandas value_counts() follows at tail
    logs: list[str] = []

    def _fake_exec(cmd: str, timeout: int):
        return (
            0,
            "fold 1: 0.811\nmean OOF accuracy: 0.8165\nTransported\nTrue 440\nFalse 430\nName: count, dtype: int64\n",
            "",
        )

    bridge = _build_a2a_remote_host_bridge(_fake_exec, max_steps=10, wall_budget_sec=300, log_fn=logs.append)
    bridge.execShell("python3 train_cv.py", 60)
    bridge.writeFile("train_cv.py", "print('ok')\n")
    assert any("python3 train_cv.py" in ln and "0.8165" in ln for ln in logs), logs
    assert any("writeFile" in ln and "train_cv.py" in ln for ln in logs), logs
    assert not any("command -v bash" in ln for ln in logs), logs

    # Mobile copy-paste line-wrap spaces in OPENAI_BASE_URL are sanitized automatically
    from deploy.arena_adapters.agentbeats_purple_agent import _normalize_openai_base_url

    assert (
        _normalize_openai_base_url("https://demo-cycle-continually-okay.trycl oudflare.com/v1\n")
        == "https://demo-cycle-continually-okay.trycloudflare.com/v1/chat/completions"
    )

    # Primary best_submission.csv wins over newer experimental candidate_submission.csv
    data_dir = tmp_path / "data"
    work_dir = tmp_path / "work"
    data_dir.mkdir()
    work_dir.mkdir()
    sample = "id,target\n1,0\n2,0\n"
    (data_dir / "sample_submission.csv").write_text(sample, encoding="utf-8")
    best_p = work_dir / "best_submission.csv"
    cand_p = work_dir / "candidate_submission.csv"
    best_p.write_text("id,target\n1,1\n2,0\n", encoding="utf-8")
    cand_p.write_text("id,target\n1,0\n2,1\n", encoding="utf-8")
    os.utime(best_p, (1000.0, 1000.0))
    os.utime(cand_p, (2000.0, 2000.0))
    picked, _msg = find_best_mle_submission(work_dir, data_dir)
    assert picked is not None and picked.resolve() == best_p.resolve()





