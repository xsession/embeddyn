"""Serve Local Studio for the Electron parent process."""
from __future__ import annotations

import os
import socket
import sys
from dataclasses import replace
from threading import Thread

import uvicorn

from .api import create_app
from .config import LocalConfig


class DesktopServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started and not self.should_exit:
            print(f"EMBEDDYN_READY {self.config.port}", flush=True)

    def watch_parent(self) -> None:
        # Electron owns the write end of this pipe. EOF also handles a parent crash.
        os.read(sys.stdin.fileno(), 1)
        self.should_exit = True


def main() -> int:
    token = os.environ.pop("EMBEDDYN_DESKTOP_TOKEN", "")
    if not token:
        raise SystemExit("Launch the desktop backend through Electron.")

    host = "127.0.0.1"
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        if sys.platform == "win32":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind((host, 0))
        port = listener.getsockname()[1]
        config = replace(LocalConfig.from_env(host=host, port=port), api_token=token)
        server = DesktopServer(
            uvicorn.Config(create_app(config), host=host, port=port, proxy_headers=False)
        )
        Thread(target=server.watch_parent, daemon=True).start()
        server.run(sockets=[listener])
    return 0 if server.started else 1


if __name__ == "__main__":
    raise SystemExit(main())
