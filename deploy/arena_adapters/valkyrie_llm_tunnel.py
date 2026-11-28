#!/usr/bin/env python3
"""Minimal bearer-token-authenticated reverse proxy in front of local valkyrie `:8080`.

Only allows `GET /v1/models` and `POST /v1/chat/completions` (constant-time Bearer token check)
so a temporary Cloudflare Quick Tunnel can safely serve local LLMs to AgentBeats GitHub Actions
runners without exposing any other host port or endpoint.
"""

from __future__ import annotations

import argparse
import hmac
import http.server
import json
import os
import secrets
import sys
import urllib.error
import urllib.request
from typing import Optional


def make_proxy_handler(upstream_base: str, bearer_token: str) -> type[http.server.BaseHTTPRequestHandler]:
    upstream = upstream_base.rstrip("/")
    expected = f"Bearer {bearer_token}".encode("utf-8")

    class _AuthProxyHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _check_auth(self) -> bool:
            got = (self.headers.get("Authorization") or "").encode("utf-8")
            if not hmac.compare_digest(got, expected):
                body = json.dumps({"error": {"message": "Unauthorized", "type": "auth_error"}}).encode("utf-8")
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return False
            return True

        def _proxy(self, method: str) -> None:
            if not self._check_auth():
                return
            path = self.path.split("?", 1)[0]
            if not (
                (method == "GET" and path in ("/v1/models", "/models"))
                or (method == "POST" and path in ("/v1/chat/completions", "/chat/completions"))
            ):
                body = json.dumps({"error": {"message": "Not Found", "type": "not_found"}}).encode("utf-8")
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            target_path = path if path.startswith("/v1/") else f"/v1{path}"
            target_url = f"{upstream}{target_path}"
            req_body: Optional[bytes] = None
            if method == "POST":
                length = int(self.headers.get("Content-Length", "0") or 0)
                if length > 16 * 1024 * 1024:
                    self.send_error(413, "Payload Too Large")
                    return
                req_body = self.rfile.read(length) if length > 0 else b"{}"

            req = urllib.request.Request(
                target_url,
                data=req_body,
                headers={"Content-Type": "application/json"},
                method=method,
            )
            try:
                with urllib.request.urlopen(req, timeout=600) as resp:
                    resp_body = resp.read()
                    self.send_response(resp.status)
                    self.send_header("Content-Type", resp.headers.get("Content-Type", "application/json"))
                    self.send_header("Content-Length", str(len(resp_body)))
                    self.end_headers()
                    self.wfile.write(resp_body)
            except urllib.error.HTTPError as exc:
                err_body = exc.read()
                self.send_response(exc.code)
                self.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
                self.send_header("Content-Length", str(len(err_body)))
                self.end_headers()
                self.wfile.write(err_body)
            except Exception as exc:
                err_body = json.dumps({"error": {"message": str(exc), "type": "upstream_error"}}).encode("utf-8")
                self.send_response(502)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(err_body)))
                self.end_headers()
                self.wfile.write(err_body)

        def do_GET(self) -> None:
            self._proxy("GET")

        def do_POST(self) -> None:
            self._proxy("POST")

        def log_message(self, fmt: str, *args: object) -> None:
            sys.stdout.write(f"[llm-auth-proxy] {self.address_string()} - {fmt % args}\n")
            sys.stdout.flush()

    return _AuthProxyHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="Bearer-authenticated LLM proxy for AgentBeats tunnel")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18080)
    parser.add_argument("--upstream", default="http://127.0.0.1:8080")
    parser.add_argument("--token-file", default=os.path.expanduser("~/.actorii/agentbeats_tunnel_token"))
    args = parser.parse_args()

    token = os.environ.get("VALKYRIE_TUNNEL_TOKEN", "").strip()
    if not token and args.token_file and os.path.exists(args.token_file):
        token = open(args.token_file, encoding="utf-8").read().strip()
    if not token:
        token = f"vk_{secrets.token_hex(24)}"
        if args.token_file:
            os.makedirs(os.path.dirname(args.token_file), exist_ok=True)
            fd = os.open(args.token_file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(token + "\n")

    server = http.server.ThreadingHTTPServer(
        (args.host, args.port),
        make_proxy_handler(args.upstream, token),
    )
    print(f"[llm-auth-proxy] listening on http://{args.host}:{args.port} -> {args.upstream} (auth=Bearer, token_file={args.token_file})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
