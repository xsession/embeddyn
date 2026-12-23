"""How the plugin reaches the embeddyn Lab: it finds one that runs, or starts one. Standard library only."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent


class LabError(RuntimeError):
    """What the person at KiCad should read."""


def settings() -> dict[str, Any]:
    """Written beside this file when the plugin was installed: where running Labs are listed, and how to start one."""
    try:
        return json.loads((HERE / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "api/health", timeout=2) as reply:
            return reply.status == 200
    except (OSError, ValueError):
        return False


def _running() -> str | None:
    given = os.environ.get("EMBEDDYN_LAB_URL")
    if given:
        given = given.rstrip("/") + "/"
        return given if _answers(given) else None
    cards = []
    for file in Path(settings().get("instances") or HERE / "none").glob("*.json"):
        try:
            cards.append(json.loads(file.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    for card in sorted(cards, key=lambda c: -float(c.get("started") or 0)):
        host = str(card.get("host") or "")
        host = "127.0.0.1" if host in ("", "0.0.0.0", "::") else host
        url = f"http://{host}:{card.get('port')}/"
        if _answers(url):
            return url
    return None


def find(wait: float = 40.0) -> str:
    """The address of a running Lab; one is started when none runs."""
    url = _running()
    if url:
        return url
    start = settings().get("start")
    if not start:
        raise LabError("The embeddyn Lab is not running. Start it (embeddyn lab) and try again.")
    clean = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV")}            # KiCad's own Python is not the Lab's
    detached: dict[str, Any] = {"creationflags": 0x00000208} if os.name == "nt" else {"start_new_session": True}
    try:
        subprocess.Popen(start, env=clean, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **detached)
    except OSError as error:
        raise LabError(f"The embeddyn Lab does not start: {error}") from error
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.5)
        url = _running()
        if url:
            return url
    raise LabError("The embeddyn Lab was started but does not answer yet. Try again in a moment.")


def call(url: str, path: str, body: Any = None, timeout: float = 300.0) -> Any:
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url + "api/" + path, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            return json.loads(reply.read() or b"null")
    except urllib.error.HTTPError as error:
        try:
            text = json.loads(error.read()).get("error", "")
        except ValueError:
            text = ""
        kind, _, rest = str(text).partition(": ")
        raise LabError(rest if rest and kind.isidentifier() else text or f"The Lab answered {error.code}") from error
    except OSError as error:
        raise LabError(f"The Lab does not answer: {error}") from error


def show(url: str, query: str) -> None:
    webbrowser.open(f"{url}?detach=rf&{query}")


def tell(text: str, bad: bool = False) -> None:
    """A message box where the computer has one; KiCad shows what is printed in its status bar."""
    print(text, file=sys.stderr if bad else sys.stdout, flush=True)
    try:
        import tkinter
        from tkinter import messagebox
        root = tkinter.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        (messagebox.showerror if bad else messagebox.showinfo)("embeddyn RF", text, parent=root)
        root.destroy()
    except Exception:                                                                        # noqa: BLE001 - no window system: the print stands
        pass


def run(work: Callable[[], str | None]) -> None:
    """An action from start to end; whatever goes wrong is said in words."""
    try:
        said = work()
        if said:
            tell(said)
    except LabError as error:
        tell(str(error), bad=True)
        sys.exit(1)
    except Exception as error:                                                               # noqa: BLE001 - shown, not swallowed
        tell(f"{type(error).__name__}: {error}", bad=True)
        sys.exit(1)


def board() -> Any:
    try:
        from kipy import KiCad
        from kipy.errors import ApiError, ConnectionError as Lost
    except ImportError as error:
        raise LabError("kicad-python is missing: in the PCB editor's preferences, under Action Plugins, recreate this plugin's environment.") from error
    try:
        return KiCad(timeout_ms=20000).get_board()
    except (ApiError, Lost) as error:
        raise LabError(f"KiCad does not answer: {error}. Turn on Preferences > Plugins > Enable KiCad API, and open a board.") from error
