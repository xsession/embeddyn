"""Backend process for the embeddyn VS Code extension.

The extension starts this module on a free loopback port, reads the readiness line,
and closes stdin when the backend should stop. Keeping the shutdown protocol in
Python lets the Lab stop live simulation sessions cleanly instead of relying on an
ungraceful process kill from the editor.
"""
from __future__ import annotations

import argparse
import sys
from threading import Thread

from embeddyn.local.desktop import wait_for_the_end

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def main() -> int:
    parser = argparse.ArgumentParser(description="embeddyn Lab backend for editor integrations")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if args.host not in _LOOPBACK:
        raise SystemExit("the editor backend only listens on loopback")

    from embeddyn.mechatronics.gui.server import autostart_enabled, serve

    server = serve(None, args.host, args.port)
    if autostart_enabled():
        server.lab_state.autostart_workspace_services(server.server_address[1])

    def watch_parent() -> None:
        # The extension owns the write end of this pipe: EOF (a normal stop, closing
        # VS Code, or an editor crash) shuts down the Lab and its simulation sessions.
        try:
            wait_for_the_end(sys.stdin.fileno())
        finally:
            server.shutdown()

    Thread(target=watch_parent, daemon=True).start()
    print(f"EMBEDDYN_READY {server.server_address[1]}", flush=True)
    try:
        server.serve_forever(poll_interval=0.2)
    finally:
        server.lab_state.stop_all()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
