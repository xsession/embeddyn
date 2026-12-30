"""The desktop app's backend: the embeddyn Lab, served for the Electron parent process.

Electron (packaging/electron/main.cjs) starts this with a fresh token in ``EMBEDDYN_DESKTOP_TOKEN``. It listens on a free
loopback port, prints ``EMBEDDYN_READY <port>`` when it accepts requests, and exits when Electron closes its stdin
(or dies). Every request must carry the token, which Electron adds as an ``Authorization`` header.
"""
from __future__ import annotations

import os
import sys
import time
from threading import Thread


def wait_for_the_end(pipe: int) -> None:
    """Returns when the other end of this pipe is closed (or writes something)."""
    if os.name != "nt":
        os.read(pipe, 1)
        return
    # Never a waiting read on Windows: a library that starts up meanwhile (SciPy's, for one) asks what kind of file stdin
    # is, waits for that read to end while it holds the loader's lock, and no thread of this program can start any more.
    import _winapi
    import msvcrt
    handle = msvcrt.get_osfhandle(pipe)
    try:
        while not _winapi.PeekNamedPipe(handle, 0)[0]:
            time.sleep(0.3)
    except OSError:                                              # closed
        pass


def main() -> int:
    token = os.environ.pop("EMBEDDYN_DESKTOP_TOKEN", "")
    if not token:
        raise SystemExit("Launch the desktop backend through Electron.")

    from embeddyn.mechatronics.gui.server import autostart_enabled, serve

    # started again after an update (the Lab's "Restart now"): the port Electron already talks to
    server = serve(None, "127.0.0.1", int(os.environ.pop("EMBEDDYN_DESKTOP_PORT", "0")), token=token)
    server.lab_state.can_restart = os.name != "nt"
    if autostart_enabled():
        server.lab_state.autostart_workspace_services(server.server_address[1])

    def watch_parent() -> None:
        # Electron owns the write end of this pipe: EOF (a normal quit or a crash) stops the server.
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
    if server.lab_state.restarting:
        from embeddyn.mechatronics.gui.instances import start_again
        port = server.server_address[1]
        start_again(port, {"EMBEDDYN_DESKTOP_TOKEN": token, "EMBEDDYN_DESKTOP_PORT": str(port)})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
