"""The standalone embeddyn program (tools/deploy.py freezes this with PyInstaller).

    embeddyn                      no arguments (a double-click, the menu entry): the Lab, opened in the browser
    embeddyn lab [...] | embeddyn mechatronics ... | any other command of the embeddyn CLI

The Lab starts helpers with ``sys.executable`` (``-m module``, ``-c code``, ``script.py``). In a frozen build that is
this program, so it also understands those forms the way a Python interpreter would; the bundled modules run.
"""
from __future__ import annotations

import multiprocessing
import os
import runpy
import socket
import sys

LAB_PORT = 8710


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _running_lab(port: int) -> bool:
    """True when an embeddyn Lab already answers on this loopback port (a second click on the menu entry)."""
    import json
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as response:
            return json.load(response).get("app") == "embeddyn-lab"
    except (OSError, ValueError, AttributeError):
        return False


def _python_like(args: list[str]) -> bool:
    """Run ``-m module``, ``-c code`` or ``script.py`` like an interpreter; False if args are a CLI command."""
    if args[:1] == ["-m"] and len(args) > 1:
        sys.argv = [args[1], *args[2:]]
        runpy.run_module(args[1], run_name="__main__", alter_sys=True)
        return True
    if args[:1] == ["-c"] and len(args) > 1:
        sys.argv = ["-c", *args[2:]]
        exec(compile(args[1], "<string>", "exec"), {"__name__": "__main__"})
        return True
    if args and args[0].endswith(".py") and os.path.isfile(args[0]):
        sys.argv = list(args)
        sys.path.insert(0, os.path.dirname(os.path.abspath(args[0])))
        runpy.run_path(args[0], run_name="__main__")
        return True
    return False


def main() -> int:
    from embeddyn.frozen import let_others_find_their_libraries
    let_others_find_their_libraries()
    args = sys.argv[1:]
    if args == ["--electron"]:                               # the Electron app's backend, same as studio_entrypoint
        from embeddyn.local.desktop import main as desktop
        return desktop()
    if _python_like(args):
        return 0
    launched = not args                                      # from a menu entry or a double-click, not a terminal
    if launched:
        if not _port_free(LAB_PORT) and _running_lab(LAB_PORT):
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{LAB_PORT}/")
            return 0
        args = ["lab", "--open", "--port", str(LAB_PORT if _port_free(LAB_PORT) else 0)]
    sys.argv = [sys.argv[0], *args]
    from embeddyn.__main__ import main as cli
    try:
        cli()
    except SystemExit as stop:
        code = stop.code if isinstance(stop.code, int) else (0 if stop.code is None else 1)
        if launched and code and os.name == "nt":            # keep the console open so the message can be read
            input("Press Enter to close this window.")
        return code
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()          # a helper process of a pool (hall estimates, tuning) is this program again: it works here and ends
    raise SystemExit(main())
