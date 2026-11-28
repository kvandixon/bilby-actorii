"""Offline unit & A2A conformance tests for Bilby's AgentBeats purple-agent adapter."""

from __future__ import annotations

import json
import threading
import urllib.request
from typing import Any, Dict

import pytest

from deploy.arena_adapters.agentbeats_purple_agent import (
    ADAPTER_PROVIDER_ENDPOINTS,
    BilbyPurpleRuntime,
    build_agent_card,
    create_server,
    detect_external_json_tool_protocol,
    normalize_provider_model_and_endpoint,
    parse_and_validate_json_tool_call,
    parse_terminal_bench_shell_v1,
    resolve_endpoint_api_key,
    resolve_runtime_llm_config,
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
    assert card["defaultInputModes"] == ["text"]
    assert card["defaultOutputModes"] == ["text"]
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
