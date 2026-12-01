#!/usr/bin/env python3
"""Minimal Unix-domain-socket <-> TCP loopback bridge for `actorii-sandbox`.

Allows an isolated Docker container (without `--network=host`) to reach ONLY
explicitly bridged localhost ports (`127.0.0.1:8080` LLM and `127.0.0.1:7474` Neo4j)
via a shared socket directory (`/tmp/actorii-llm-bridge`), without exposing
any other host loopback services or requiring firewalld rules on `docker0`.
"""

from __future__ import annotations

import argparse
import asyncio
import os
from pathlib import Path
from typing import List, Tuple


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
    except Exception:
        pass
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def _handle_unix_to_tcp(
    client_r: asyncio.StreamReader,
    client_w: asyncio.StreamWriter,
    host: str,
    port: int,
) -> None:
    try:
        upstream_r, upstream_w = await asyncio.open_connection(host, port)
    except Exception:
        client_w.close()
        return
    await asyncio.gather(_pipe(client_r, upstream_w), _pipe(upstream_r, client_w))


async def _handle_tcp_to_unix(
    client_r: asyncio.StreamReader,
    client_w: asyncio.StreamWriter,
    sock_path: str,
) -> None:
    try:
        upstream_r, upstream_w = await asyncio.open_unix_connection(sock_path)
    except Exception:
        client_w.close()
        return
    await asyncio.gather(_pipe(client_r, upstream_w), _pipe(upstream_r, client_w))


async def run_host_side(
    sock_dir: Path,
    ports: List[int],
    *,
    dir_mode: int = 0o700,
    sock_mode: int = 0o600,
    container_uid: int | None = None,
) -> None:
    if sock_dir.is_symlink():
        raise PermissionError(f"Refusing to use symlinked socket directory: {sock_dir}")
    sock_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    # Never allow world-writable socket directories (prevents /tmp socket hijacking)
    safe_dir_mode = (dir_mode & 0o775) if container_uid is None else ((dir_mode | 0o711) & 0o755)
    os.chmod(sock_dir, safe_dir_mode)
    if container_uid is not None:
        import shutil
        import subprocess

        setfacl = shutil.which("setfacl")
        if setfacl:
            subprocess.run(
                [setfacl, "-m", f"u:{int(container_uid)}:x", str(sock_dir)],
                check=False,
                capture_output=True,
            )
    servers = []
    for port in ports:
        sock_file = sock_dir / f"port_{port}.sock"
        if sock_file.is_symlink():
            raise PermissionError(f"Refusing to unlink symlinked socket path: {sock_file}")
        if sock_file.exists():
            sock_file.unlink()
        srv = await asyncio.start_unix_server(
            lambda r, w, p=port: _handle_unix_to_tcp(r, w, "127.0.0.1", p),
            path=str(sock_file),
        )
        os.chmod(sock_file, sock_mode & 0o660)
        if container_uid is not None:
            import shutil
            import subprocess

            setfacl = shutil.which("setfacl")
            if setfacl:
                subprocess.run(
                    [setfacl, "-m", f"u:{int(container_uid)}:rw", str(sock_file)],
                    check=False,
                    capture_output=True,
                )
        servers.append(srv)
        print(f"[host-bridge] {sock_file} -> 127.0.0.1:{port} (mode={oct(sock_mode & 0o660)})", flush=True)
    await asyncio.Future()


async def run_container_side(sock_dir: Path, ports: List[int]) -> None:
    servers = []
    for port in ports:
        sock_file = sock_dir / f"port_{port}.sock"
        srv = await asyncio.start_server(
            lambda r, w, s=str(sock_file): _handle_tcp_to_unix(r, w, s),
            host="127.0.0.1",
            port=port,
        )
        servers.append(srv)
        print(f"[container-bridge] 127.0.0.1:{port} -> {sock_file}", flush=True)
    await asyncio.Future()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("host", "container"), required=True)
    parser.add_argument("--sock-dir", default="/tmp/actorii-llm-bridge")
    parser.add_argument("--ports", nargs="+", type=int, default=[8080, 8082, 8084, 11434, 7474])
    parser.add_argument("--container-uid", type=int, default=None, help="Optional unprivileged container UID to grant POSIX ACL rw access")
    args = parser.parse_args()

    sdir = Path(args.sock_dir)
    if args.mode == "host":
        asyncio.run(run_host_side(sdir, args.ports, container_uid=args.container_uid))
    else:
        asyncio.run(run_container_side(sdir, args.ports))


if __name__ == "__main__":
    main()
