#!/usr/bin/env python3
"""Minimal bearer-token-authenticated reverse proxy in front of local valkyrie `:8080`.

Only allows `GET /v1/models` and `POST /v1/chat/completions` (constant-time Bearer token check)
so a temporary Cloudflare Quick Tunnel (or any reverse proxy) can safely serve local LLMs to
remote runners without exposing any other host port or endpoint.

Generalized streaming & proxy-timeout immunity:
- When a `POST /v1/chat/completions` payload requests `"stream": true`, the proxy uses a short
  1.5s fast-path so instant upstream 4xx/5xx validation errors return their exact HTTP status,
  while any queued or streaming request immediately starts HTTP/1.1 chunked `text/event-stream`
  and emits `: keep-alive\n\n` SSE comment heartbeats every `--heartbeat-sec` (default 15s) while
  waiting in the local GPU queue. This prevents Cloudflare/nginx/ALB 100s idle-read cutoffs even
  under heavy multi-shard concurrency.
"""

from __future__ import annotations

import argparse
import hmac
import http.server
import json
import os
import queue
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional, Union


def _parse_default_effort(raw: Any) -> Optional[Union[str, float]]:
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw)
    s = str(raw).strip().lower()
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return s


def make_proxy_handler(
    upstream_base: str,
    bearer_token: str,
    *,
    heartbeat_sec: float = 15.0,
    fast_path_sec: float = 1.5,
    default_reasoning_effort: Union[str, float] = "",
) -> type[http.server.BaseHTTPRequestHandler]:
    upstream = upstream_base.rstrip("/")
    expected = f"Bearer {bearer_token}".encode("utf-8")
    hb_interval = max(1.0, float(heartbeat_sec))
    fp_wait = max(0.05, float(fast_path_sec))
    def_effort = _parse_default_effort(default_reasoning_effort)

    class _AuthProxyHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _safe_write(self, data: bytes) -> bool:
            try:
                self.wfile.write(data)
                self.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                return False

        def _write_chunk(self, payload: bytes) -> bool:
            if not payload:
                return True
            frame = f"{len(payload):x}\r\n".encode("ascii") + payload + b"\r\n"
            return self._safe_write(frame)

        def _finish_chunked(self) -> None:
            self._safe_write(b"0\r\n\r\n")

        def _send_error_close(self, code: int, message: str, err_type: str) -> None:
            body = json.dumps({"error": {"message": message, "type": err_type}}).encode("utf-8")
            self.close_connection = True
            try:
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self._safe_write(body)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def _read_request_body(self) -> bytes:
            te = (self.headers.get("Transfer-Encoding") or "").lower()
            if "chunked" in te:
                chunks: list[bytes] = []
                total = 0
                while True:
                    line = self.rfile.readline()
                    if not line:
                        break
                    size_str = line.split(b";", 1)[0].strip()
                    chunk_size = int(size_str, 16)
                    if chunk_size == 0:
                        self.rfile.readline()
                        break
                    total += chunk_size
                    if total > 16 * 1024 * 1024:
                        raise ValueError("payload_too_large")
                    chunks.append(self.rfile.read(chunk_size))
                    self.rfile.read(2)  # trailing CRLF
                return b"".join(chunks)
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > 16 * 1024 * 1024:
                raise ValueError("payload_too_large")
            return self.rfile.read(length) if length > 0 else b"{}"

        def _check_auth(self) -> bool:
            raw_hdr = self.headers.get("Authorization") or ""
            got = raw_hdr.encode("utf-8")
            if not hmac.compare_digest(got, expected):
                diag = (
                    "missing"
                    if not raw_hdr
                    else f"mismatch(len={len(raw_hdr)},bearer={raw_hdr.startswith('Bearer ')})"
                )
                sys.stdout.write(f"[llm-auth-proxy] AUTH REJECT: {diag}\n")
                sys.stdout.flush()
                self._send_error_close(401, "Unauthorized", "auth_error")
                return False
            return True

        def _send_sse_headers(self) -> bool:
            self.close_connection = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Accel-Buffering", "no")
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Connection", "close")
                self.end_headers()
                return True
            except (BrokenPipeError, ConnectionResetError, OSError):
                return False

        def _proxy_streaming(self, req: urllib.request.Request) -> None:
            result: Dict[str, Any] = {"resp": None, "err": None}
            opened = threading.Event()

            def _open_upstream() -> None:
                try:
                    result["resp"] = urllib.request.urlopen(req, timeout=600)
                except Exception as exc:
                    result["err"] = exc
                finally:
                    opened.set()

            opener = threading.Thread(target=_open_upstream, daemon=True)
            opener.start()

            headers_sent = False
            if not opened.wait(timeout=fp_wait):
                if not self._send_sse_headers():
                    return
                headers_sent = True
                if not self._write_chunk(b": keep-alive\n\n"):
                    return
                while not opened.wait(timeout=hb_interval):
                    if not self._write_chunk(b": keep-alive\n\n"):
                        return

            err = result["err"]
            if err is not None:
                if not headers_sent:
                    if isinstance(err, urllib.error.HTTPError):
                        err_body = err.read()
                        self.close_connection = True
                        self.send_response(err.code)
                        self.send_header("Content-Type", err.headers.get("Content-Type", "application/json"))
                        self.send_header("Content-Length", str(len(err_body)))
                        self.send_header("Connection", "close")
                        self.end_headers()
                        self._safe_write(err_body)
                    else:
                        self._send_error_close(502, str(err), "upstream_error")
                else:
                    code = int(getattr(err, "code", 502) or 502)
                    msg = str(err)
                    err_evt = f"data: {json.dumps({'error': {'code': code, 'message': msg}})}\n\ndata: [DONE]\n\n".encode("utf-8")
                    self._write_chunk(err_evt)
                    self._finish_chunked()
                return

            resp = result["resp"]
            try:
                ct = (resp.headers.get("Content-Type") or "").lower()
                if not headers_sent:
                    if "text/event-stream" not in ct:
                        # Upstream returned plain JSON despite stream=True; forward as-is
                        resp_body = resp.read()
                        self.send_response(resp.status)
                        self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                        self.send_header("Content-Length", str(len(resp_body)))
                        self.end_headers()
                        self._safe_write(resp_body)
                        return
                    if not self._send_sse_headers():
                        return
                    headers_sent = True

                if "text/event-stream" in ct:
                    line_q: "queue.Queue[Optional[bytes]]" = queue.Queue(maxsize=64)

                    def _pump_lines() -> None:
                        try:
                            while True:
                                chunk = resp.readline()
                                if not chunk:
                                    break
                                line_q.put(chunk)
                        except Exception:
                            pass
                        finally:
                            line_q.put(None)

                    reader = threading.Thread(target=_pump_lines, daemon=True)
                    reader.start()
                    while True:
                        try:
                            line = line_q.get(timeout=hb_interval)
                        except queue.Empty:
                            if not self._write_chunk(b": keep-alive\n\n"):
                                return
                            continue
                        if line is None:
                            break
                        if not self._write_chunk(line):
                            return
                else:
                    # Headers already sent as text/event-stream while queued, but upstream sent plain JSON
                    raw_json = resp.read().decode("utf-8", errors="replace").strip()
                    if raw_json:
                        try:
                            obj = json.loads(raw_json)
                            choices = obj.get("choices") or []
                            if choices and isinstance(choices[0], dict) and "message" in choices[0]:
                                msg = choices[0]["message"]
                                synth = {
                                    "id": obj.get("id", "chatcmpl-proxy"),
                                    "object": "chat.completion.chunk",
                                    "model": obj.get("model", ""),
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": msg,
                                            "finish_reason": choices[0].get("finish_reason", "stop"),
                                        }
                                    ],
                                    "usage": obj.get("usage") or {},
                                }
                                self._write_chunk(f"data: {json.dumps(synth)}\n\n".encode("utf-8"))
                            else:
                                self._write_chunk(f"data: {raw_json}\n\n".encode("utf-8"))
                        except json.JSONDecodeError:
                            self._write_chunk(f"data: {raw_json}\n\n".encode("utf-8"))
                    self._write_chunk(b"data: [DONE]\n\n")
                self._finish_chunked()
            finally:
                try:
                    resp.close()
                except Exception:
                    pass

        def _proxy(self, method: str) -> None:
            if not self._check_auth():
                return
            path = self.path.split("?", 1)[0]
            if not (
                (method == "GET" and path in ("/v1/models", "/models"))
                or (method == "POST" and path in ("/v1/chat/completions", "/chat/completions"))
            ):
                self._send_error_close(404, "Not Found", "not_found")
                return

            target_path = path if path.startswith("/v1/") else f"/v1{path}"
            target_url = f"{upstream}{target_path}"
            req_body: Optional[bytes] = None
            wants_stream = False
            if method == "POST":
                try:
                    req_body = self._read_request_body()
                except ValueError:
                    self._send_error_close(413, "Payload Too Large", "payload_too_large")
                    return
                try:
                    parsed_req = json.loads(req_body.decode("utf-8", errors="replace"))
                    if isinstance(parsed_req, dict):
                        wants_stream = bool(parsed_req.get("stream"))
                        if def_effort is not None and "reasoning_effort" not in parsed_req:
                            parsed_req["reasoning_effort"] = def_effort
                            req_body = json.dumps(parsed_req).encode("utf-8")
                except json.JSONDecodeError:
                    pass

            req_hdrs = {"Content-Type": "application/json"}
            if wants_stream:
                req_hdrs["Accept"] = "text/event-stream, application/json"
            req = urllib.request.Request(
                target_url,
                data=req_body,
                headers=req_hdrs,
                method=method,
            )

            t0 = time.monotonic()
            if method == "POST" and wants_stream:
                self._proxy_streaming(req)
                dt = time.monotonic() - t0
                sys.stdout.write(
                    f"[llm-auth-proxy] STREAM {target_path} done ({dt:.1f}s, effort={def_effort if def_effort is not None else 'upstream'})\n"
                )
                sys.stdout.flush()
                return

            try:
                with urllib.request.urlopen(req, timeout=600) as resp:
                    resp_body = resp.read()
                    self.send_response(resp.status)
                    self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                    self.send_header("Content-Length", str(len(resp_body)))
                    self.end_headers()
                    self._safe_write(resp_body)
            except urllib.error.HTTPError as exc:
                err_body = exc.read()
                self.close_connection = True
                self.send_response(exc.code)
                self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(err_body)))
                self.send_header("Connection", "close")
                self.end_headers()
                self._safe_write(err_body)
            except Exception as exc:
                self._send_error_close(502, str(exc), "upstream_error")

        def do_GET(self) -> None:
            self._proxy("GET")

        def do_POST(self) -> None:
            self._proxy("POST")

        def log_message(self, fmt: str, *args: object) -> None:
            sys.stdout.write(f"[llm-auth-proxy] {self.address_string()} - {fmt % args}\n")
            sys.stdout.flush()

    return _AuthProxyHandler


class _BoundedThreadingHTTPServer(http.server.ThreadingHTTPServer):
    """ThreadingHTTPServer capped at `max_concurrent` active connections to prevent thread exhaustion."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], handler_cls: type[http.server.BaseHTTPRequestHandler], *, max_concurrent: int = 64) -> None:
        self._conn_sem = threading.BoundedSemaphore(max(1, int(max_concurrent)))
        super().__init__(server_address, handler_cls)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._conn_sem.acquire(blocking=False):
            try:
                request.sendall(
                    b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
                    b"Content-Length: 43\r\nConnection: close\r\n\r\n"
                    b'{"error":{"message":"Busy","type":"limit"}}'
                )
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._conn_sem.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            try:
                request.settimeout(30.0)
            except OSError:
                pass
            super().process_request_thread(request, client_address)
        finally:
            self._conn_sem.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="Bearer-authenticated LLM proxy for AgentBeats tunnel")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--upstream", default="http://127.0.0.1:8080")
    parser.add_argument("--token-file", default=os.path.expanduser("~/.actorii/agentbeats_tunnel_token"))
    parser.add_argument("--heartbeat-sec", type=float, default=15.0)
    parser.add_argument("--max-concurrent", type=int, default=64)
    parser.add_argument(
        "--default-reasoning-effort",
        default="",
        help="Optional default reasoning_effort (e.g. 'medium' or 'low') injected when omitted by client",
    )
    args = parser.parse_args()

    token = os.environ.get("VALKYRIE_TUNNEL_TOKEN", "").strip()
    if not token and args.token_file and os.path.exists(args.token_file):
        token = open(args.token_file, encoding="utf-8").read().strip()
    if not token:
        token = f"vk{secrets.token_hex(24)}"
        if args.token_file:
            os.makedirs(os.path.dirname(args.token_file), exist_ok=True)
            fd = os.open(args.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(token + "\n")

    server = _BoundedThreadingHTTPServer(
        (args.host, args.port),
        make_proxy_handler(
            args.upstream,
            token,
            heartbeat_sec=args.heartbeat_sec,
            default_reasoning_effort=args.default_reasoning_effort,
        ),
        max_concurrent=args.max_concurrent,
    )
    print(
        f"[llm-auth-proxy] listening on http://{args.host}:{args.port} -> {args.upstream} "
        f"(auth=Bearer, sse_heartbeat={args.heartbeat_sec}s, default_effort={args.default_reasoning_effort or 'upstream'}, token_file={args.token_file})",
        flush=True,
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
