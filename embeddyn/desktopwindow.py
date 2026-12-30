"""The Lab in a window of its own on Windows and Linux: Electron, as its makers publish it, with the program of packaging/electron.

    python -m embeddyn.desktopwindow            get it for a source checkout, print what starts it (install-windows.ps1, install-linux.sh)
    place(folder)                               the same into a folder (tools/deploy.py, for the finished programs)

It takes neither Node.js nor npm. The version is the one packaging/electron/package.json names, and the archive is
checked against the SHA-256 list of the same Electron release before it is unpacked.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Callable

from . import services

APP = Path(__file__).resolve().parents[1] / "packaging" / "electron"
ICON = APP.parent / "icons" / ("embeddyn.ico" if os.name == "nt" else "512x512.png")
FILES = ("main.cjs", "preload.cjs", "spelling.cjs", "package.json")
WINDOWS = os.name == "nt"
PROGRAM = "embeddyn-lab.exe" if WINDOWS else "embeddyn-lab"   # not "electron": it then knows that it is an installed app
START = PROGRAM if WINDOWS else "embeddyn-window"             # on Linux a script that knows what Chromium needs there
RELEASES = "https://github.com/electron/electron/releases/download"


class WindowProblem(RuntimeError):
    """The window's program cannot be had; the message is for the user."""


def version() -> str:
    return json.loads((APP / "package.json").read_text(encoding="utf-8"))["devDependencies"]["electron"].lstrip("^~")


def archive_name() -> str:
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(platform.machine().lower())
    if arch is None or not (WINDOWS or sys.platform == "linux"):
        raise WindowProblem(f"there is no window for {sys.platform} on {platform.machine()}")
    return f"electron-v{version()}-{'win32' if WINDOWS else 'linux'}-{arch}.zip"


def _archive(folder: Path, note: Callable[[str], None]) -> Path:
    name, base = archive_name(), f"{RELEASES}/v{version()}"
    try:
        services._fetch(f"{base}/SHASUMS256.txt", folder / "sums", lambda _: None)
        note(f"Electron {version()}: downloading {name}")
        services._fetch(f"{base}/{name}", folder / name, note)
    except OSError as error:
        raise WindowProblem(f"Electron cannot be downloaded: {getattr(error, 'reason', None) or error}") from error
    sums = {line.split()[-1].lstrip("*"): line.split()[0] for line in (folder / "sums").read_text(encoding="utf-8").splitlines() if line.strip()}
    if hashlib.sha256((folder / name).read_bytes()).hexdigest() != sums.get(name):
        raise WindowProblem(f"{name}: the SHA-256 is not the published one; it was not used")
    return folder / name


def place(folder: Path, note: Callable[[str], None] = print) -> Path:
    """Electron and the Lab's window in ``folder``, which is made anew. Returns what starts it."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent, prefix=".window-") as temp:
        fresh = Path(temp) / "new"
        services._unpack(_archive(Path(temp), note), fresh)
        (fresh / ("electron.exe" if WINDOWS else "electron")).rename(fresh / PROGRAM)
        (fresh / "resources" / "default_app.asar").unlink(missing_ok=True)
        app = fresh / "resources" / "app"
        app.mkdir(parents=True)
        for name in FILES:
            shutil.copy2(APP / name, app / name)
        shutil.copy2(ICON, app / ICON.name)
        if not WINDOWS:
            shutil.copy2(APP / START, fresh / START)
            (fresh / START).chmod(0o755)
            shutil.copy2(APP.parent / "linux-packages.sh", fresh)
        shutil.rmtree(folder, ignore_errors=True)
        if folder.exists():
            raise WindowProblem(f"{folder} is in use: close the Lab, then try again")
        fresh.rename(folder)
    return folder / START


def for_checkout(note: Callable[[str], None] = print) -> Path:
    """The window of a source checkout, in the data folder. Fetched again only when its version changed."""
    folder = services.data_dir() / "window"
    app = folder / "resources" / "app"
    if not (folder / PROGRAM).is_file() or json.loads((app / "package.json").read_text(encoding="utf-8")).get("devDependencies", {}).get("electron", "").lstrip("^~") != version():
        place(folder, note)
    for name in FILES:                                        # the checkout may be newer than the window
        shutil.copy2(APP / name, app / name)
    (app / "python.json").write_text(json.dumps({"python": sys.executable, "folder": str(APP.parents[1])}), encoding="utf-8")
    if not WINDOWS:
        shutil.copy2(APP / START, folder / START)
        shutil.copy2(APP.parent / "linux-packages.sh", folder)
    return folder / START


def main() -> int:
    try:
        print(for_checkout(lambda text: print(text, file=sys.stderr, flush=True)))
    except (WindowProblem, OSError, services.ServiceError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
