#!/usr/bin/env python3
"""Install embeddyn from this checkout, with only the modules you want.

    python3 installer.py                       choose in a page of your browser (it runs on this computer only)
    python3 installer.py --terminal            choose in the terminal
    python3 installer.py --modules LIST        no questions: modules or sets, separated by commas (harness,rf or firmware)
    python3 installer.py --list                the modules and sets there are
    python3 installer.py --dry-run             say what would be done, and change nothing
    python3 installer.py --remove              remove the installed embeddyn; projects and settings stay

`install.sh` (Linux, macOS), `Install embeddyn.command` (macOS) and `install.cmd` (Windows) start this file. It needs
Python 3.10 or newer and nothing else. The work itself is done by install-linux.sh, install-macos.sh or
install-windows.ps1. Run it again to change the choice; the Lab's Modules window and `embeddyn modules` do so too.
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit(f"embeddyn needs Python 3.10 or newer; this is {sys.version.split()[0]}")

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from embeddyn import modules, modules_menu  # noqa: E402  (only the standard library behind it)

STATIC = ROOT / "embeddyn" / "mechatronics" / "gui" / "static"
FILES = {"/modulelist.js": "text/javascript", "/modulelist.css": "text/css"}
GONE_AFTER = 45                                          # seconds without a page asking: the window was closed


def command(ids: list[str]) -> list[str]:
    listed = ",".join(ids)
    if os.name == "nt":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "install-windows.ps1"), "-Modules", listed]
    return ["bash", str(ROOT / ("install-macos.sh" if sys.platform == "darwin" else "install-linux.sh")), "--modules", listed]


def removal() -> list[str]:
    if os.name == "nt":
        return [*command([])[:-2], "-Uninstall"]
    return [*command([])[:-2], "--uninstall"]


def lab() -> list[str]:
    """How the installed Lab is opened."""
    if os.name == "nt":
        window = Path(os.environ["LOCALAPPDATA"]) / "CodeLayer" / "embeddyn" / "window" / "embeddyn-lab.exe"      # desktopwindow.py
        if window.is_file():
            return [str(window)]
        return [str(Path(os.environ["LOCALAPPDATA"]) / "embeddyn-app" / "venv" / "Scripts" / "pythonw.exe"), "-m", "embeddyn", "lab", "--open"]
    browser = Path.home() / ".local" / "bin" / "embeddyn-lab"
    window = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "embeddyn" / "window" / "embeddyn-window"
    return [str(window), str(browser)] if window.is_file() else [str(browser)]


def described(ids: list[str]) -> list[str]:
    """What an installation of these modules does, in words."""
    lines = ["modules: " + ", ".join(ids)]
    extras = list(dict.fromkeys(e for name in ids for e in modules.BY_ID[name].extras))
    lines.append(f"Python packages of: {', '.join(extras)}")
    for what, names in modules.plan(ids):
        if what != "packages":
            where = {"submodules": "parts of the checkout", "system": "for the whole computer"}.get(what, "outside tools")
            lines.append(f"{where}: {', '.join(names)}")
    return lines


def run(argv: list[str], note) -> list[str]:
    """Run an installation and pass on its lines; returns what went wrong."""
    try:
        process = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8", "GIT_TERMINAL_PROMPT": "0"})
    except OSError as error:
        return [f"{argv[0]} cannot be started: {error}"]
    for line in process.stdout or ():
        note(line.rstrip())
    return [] if process.wait() == 0 else [f"The installation stopped with code {process.returncode}. The last lines above say why. Run it again to go on"]


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Install embeddyn</title><link rel="stylesheet" href="/modulelist.css"><style>
:root { color-scheme: light dark; --bg: #eef0f2; --panel: #f8f9fa; --panel2: #e9ecef; --line: #c3c9d0; --text: #1b2127; --muted: #5a646e; --accent: #a8690a; --ok: #1f7a3d; --warn: #9a6200; --err: #c62a30; }
@media (prefers-color-scheme: dark) { :root { --bg: #131518; --panel: #1a1d21; --panel2: #22262b; --line: #2f343b; --text: #d5d9de; --muted: #939ba5; --accent: #e3a12f; --ok: #4caf6a; --warn: #e3a12f; --err: #e5686c; } }
* { box-sizing: border-box; } body { margin: 0; min-height: 100vh; display: flex; flex-direction: column; background: var(--bg); color: var(--text); font: 13px/1.4 "Inter", system-ui, "Segoe UI", sans-serif; }
header, main, footer { width: 100%; max-width: 1080px; margin: 0 auto; background: var(--panel); border: solid var(--line); border-width: 0 1px; }
header { padding: 16px 12px 10px; } h1 { margin: 0 0 4px; font-size: 19px; } header p { margin: 0; color: var(--muted); max-width: 70ch; } main { flex: 1; }
footer { position: sticky; bottom: 0; display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-top-width: 1px; } footer span { flex: 1; color: var(--muted); }
button { padding: 5px 13px; border: 1px solid var(--line); border-radius: 3px; background: var(--panel2); color: var(--text); font: inherit; cursor: pointer; } button:disabled { opacity: .5; }
button:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; } button.primary { background: var(--accent); border-color: var(--accent); color: #14171a; font-weight: 600; }
.ml-total { position: static; } .ml-log { max-height: 65vh; }
</style><header><h1>Install embeddyn</h1><p id="about">Tick what you want to do with it. The Lab shows only that, and only that is downloaded. You can change the choice later in the Lab under Modules.</p></header>
<main id="main"></main><footer><span id="said" role="status"></span><button id="leave" type="button">Cancel</button><button id="go" class="primary" type="button">Install</button></footer>
<script type="module">
import { moduleList } from '/modulelist.js';
const token = new URLSearchParams(location.hash.slice(1)).get('key') || '', at = (id) => document.getElementById(id);
const call = async (path, body) => { const r = await fetch(path, { method: body ? 'POST' : 'GET', headers: { 'X-Installer-Key': token }, body: body && JSON.stringify(body) }); const read = await r.json(); if (!r.ok) throw new Error(read.error); return read; };
let list = null, ended = false;
const say = (text) => { at('said').textContent = text; };
const end = async (body, text) => { ended = true; await call('/leave', body).catch(() => {}); at('go').hidden = at('leave').hidden = true; say(text); };
at('leave').onclick = () => end({}, 'You can close this page.');
const log = document.createElement('pre'); log.className = 'ml-log'; log.tabIndex = 0;
async function follow() {
  at('go').disabled = true; at('leave').hidden = true; at('about').textContent = 'embeddyn is being installed. Leave this page open.'; at('main').replaceChildren(log); say('Installing…');
  for (;;) {
    const now = await call('/state').catch(() => null);
    if (!now) { say('The installer was closed.'); return; }
    const text = now.lines.join('\\n'); if (log.textContent !== text) { log.textContent = text; log.scrollTop = log.scrollHeight; }
    if (!now.running) {
      at('leave').hidden = false; at('leave').textContent = 'Close'; at('go').disabled = false;
      if (now.wrong.length) { at('about').textContent = now.wrong.join('. '); say('Not everything could be installed.'); at('go').textContent = 'Back to the list'; at('go').onclick = () => location.reload(); }
      else { at('about').textContent = now.dry ? 'This is what an installation would do.' : 'embeddyn is installed.'; say(now.dry ? 'A trial: nothing was changed.' : ''); at('go').textContent = 'Open the Lab'; at('go').hidden = now.dry; at('go').onclick = () => end({ open: true }, 'The Lab opens in a page of its own. You can close this one.'); }
      return;
    }
    await new Promise((wake) => setTimeout(wake, 700));
  }
}
at('go').onclick = async () => { try { await call('/install', { modules: list.chosen() }); follow(); } catch (error) { say(error.message); } };
setInterval(() => { if (!ended) call('/state').catch(() => say('The installer was closed.')); }, 5000);
try { const status = await call('/modules'); if (status.running) follow(); else { list = moduleList(status); at('main').replaceChildren(list.node); } } catch (error) { say(error.message); at('go').disabled = true; }
</script></html>"""


class Chooser(http.server.ThreadingHTTPServer):
    """The page: on this computer only, and only for the browser that got the key."""
    daemon_threads = True
    request_queue_size = 64                              # with the usual 5, Windows refuses some of a page's files

    def __init__(self, dry: bool) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.key, self.dry = secrets.token_urlsafe(24), dry
        self.lock = threading.Lock()
        self.lines: list[str] = []
        self.wrong: list[str] = []
        self.running = self.done = self.open_lab = False
        self.seen: float | None = None                    # when a page last asked
        self.over = threading.Event()

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/#key={self.key}"

    def note(self, line: str) -> None:
        with self.lock:
            self.lines.append(line)
            del self.lines[:-2000]

    def install(self, ids: list[str]) -> None:
        with self.lock:
            if self.running:
                raise modules.ModuleError("the installation is running already")
            self.running, self.done, self.lines, self.wrong = True, False, [], []

        def go() -> None:
            wrong: list[str] = []
            try:
                if self.dry:
                    for line in described(ids):
                        self.note(line)
                else:
                    wrong = run(command(ids), self.note)
            except Exception as error:                    # noqa: BLE001 - shown on the page
                wrong = [f"{type(error).__name__}: {error}"]
            with self.lock:
                self.running, self.done, self.wrong = False, True, wrong
        threading.Thread(target=go, name="install", daemon=True).start()


class Handler(http.server.BaseHTTPRequestHandler):
    server: Chooser

    def log_message(self, *args) -> None:
        pass

    def _send(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, value, code: int = 200) -> None:
        self._send(code, json.dumps(value).encode(), "application/json")

    def _allowed(self) -> bool:
        """The page's own requests: with its key, and to this address (a web site cannot send either)."""
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_address[1]}" or not secrets.compare_digest(self.headers.get("X-Installer-Key", ""), self.server.key):
            self._json({"error": "Open the address that the installer printed"}, 403)
            return False
        self.server.seen = time.monotonic()
        return True

    def do_GET(self) -> None:                             # noqa: N802
        path = self.path.split("?")[0]
        if path == "/":
            return self._send(200, PAGE.encode(), "text/html")
        if path in FILES:
            return self._send(200, (STATIC / path[1:]).read_bytes(), FILES[path])
        if path not in ("/modules", "/state"):
            return self._json({"error": "not here"}, 404)
        if not self._allowed():
            return None
        if path == "/modules":
            return self._json({**modules.status(bare=True), "running": self.server.running})
        with self.server.lock:
            return self._json({"running": self.server.running, "done": self.server.done, "lines": self.server.lines[-400:], "wrong": self.server.wrong, "dry": self.server.dry})

    def do_POST(self) -> None:                            # noqa: N802
        if not self._allowed():
            return None
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 100_000)) or b"{}")
            if self.path == "/install":
                self.server.install(modules.resolve(str(n) for n in body["modules"]))
            elif self.path == "/leave":
                self.server.open_lab = bool(body.get("open"))
                self.server.over.set()
            else:
                return self._json({"error": "not here"}, 404)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            return self._json({"error": str(error)}, 400)
        return self._json({"ok": True})


def with_page(dry: bool, browser: bool = True) -> int:
    server = Chooser(dry)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Choose in your browser: {server.address}\nCtrl+C stops the installer.", flush=True)
    if browser and not webbrowser.open(server.address):
        print("No browser opened by itself. Open the address above, or use --terminal.")
    try:
        while not server.over.wait(1):
            if server.seen is not None and not server.running and time.monotonic() - server.seen > GONE_AFTER:
                break
    except KeyboardInterrupt:
        print()
    time.sleep(.3)                                        # the page gets its last answer
    server.shutdown()
    if server.wrong:
        print("\n".join(server.wrong), file=sys.stderr)
    if server.open_lab and not dry:
        quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
        subprocess.Popen(lab(), start_new_session=True, **quiet)
    print("Installed." if server.done and not server.wrong and not dry else "Nothing was changed." if not server.done or dry else "Not everything was installed.")
    return 1 if server.wrong else 0


def can_show_a_page() -> bool:
    if os.name == "nt" or sys.platform == "darwin":
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")) and bool(shutil.which("xdg-open") or os.environ.get("BROWSER"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, usage=argparse.SUPPRESS)
    parser.add_argument("--modules", metavar="LIST")
    parser.add_argument("--terminal", action="store_true")
    parser.add_argument("--no-browser", action="store_true", help="print the page's address and open nothing")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--remove", action="store_true")
    options = parser.parse_args(argv)
    if options.list:
        modules_menu.show(modules.status(bare=True), set(modules.chosen() or modules.resolve(["recommended"])))
        return 0
    if options.remove:
        print(" ".join(removal())) if options.dry_run else None
        return 0 if options.dry_run else subprocess.call(removal(), cwd=ROOT)
    if options.modules is None and not options.terminal and (options.no_browser or can_show_a_page()):
        return with_page(options.dry_run, browser=not options.no_browser)
    try:
        if options.modules is not None:
            ids = modules.resolve(options.modules.split(","))
        elif modules_menu.possible():
            if (picked := modules_menu.ask(modules.status(bare=True))) is None:
                print("Nothing was changed.")
                return 0
            ids = picked
        else:
            print("Nobody can be asked here. Name the modules: --modules recommended (see --list)", file=sys.stderr)
            return 2
    except modules.ModuleError as error:
        print(error, file=sys.stderr)
        return 2
    if options.dry_run:
        print("\n".join(described(ids)))
        return 0
    return subprocess.call(command(ids), cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
