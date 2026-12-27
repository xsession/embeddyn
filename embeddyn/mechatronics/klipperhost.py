"""Klipper's host program (klippy, GPL-3.0) in simulated time, started by peripherals/KlipperHost.cs.

klippy reads its clock in one place (``get_monotonic`` in chelper/pyhelper.c) and talks to the microcontroller over one file. A copy of it
gets both from the simulation: the time from a file that Renode keeps writing, the bytes over a connection on this computer. Nothing else
in it is changed. The copy lies beside the Klipper it was made from (``build-klippy-sim``), and is made anew when that changes.

Only the standard library here: this file is started by the system's python. klippy runs in ``klippy-env`` beside Klipper if it is there.
Where Klipper is: ``$EMBEDDYN_KLIPPER``, ``$EMBEDDYN_VENDOR/open_machines/klipper``, or ``vendor/open_machines/klipper`` above this file.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

CLOCK = '''// The time of the simulation (embeddyn): seconds as a double, written by Renode
#include <fcntl.h>
#include <stdlib.h>
#include <sys/mman.h>
double __visible
get_monotonic(void)
{
    static volatile double *face;
    if (!face) {
        int fd = open(getenv("EMBEDDYN_CLOCK"), O_RDONLY);
        void *at = fd < 0 ? MAP_FAILED : mmap(NULL, 16, PROT_READ, MAP_SHARED, fd, 0);
        if (at == MAP_FAILED)
            abort();
        face = at;
    }
    return *face;
}
'''


# the main board, or the one whose name ends the path of its serial port
SOCKET = ("import socket; fd = socket.create_connection(('127.0.0.1', int(dict(q.split('=') for q in os.environ.get('EMBEDDYN_BOARDS', '').split())"
          ".get(filename.rsplit('/', 1)[-1], os.environ['EMBEDDYN_MCU'])))).detach()")


def klipper() -> Path:
    named = os.environ.get("EMBEDDYN_KLIPPER")
    above = [os.environ.get("EMBEDDYN_VENDOR"), *(q / "vendor" for q in Path(__file__).resolve().parents)]
    places = [named] if named else [Path(p) / "open_machines" / "klipper" for p in above if p]
    found = next((Path(p) for p in places if (Path(p) / "klippy" / "klippy.py").is_file()), None)
    if found is None:
        raise SystemExit("Klipper is not here: git clone https://github.com/Klipper3d/klipper, and say where in EMBEDDYN_KLIPPER")
    return found


def simulated(source: Path) -> Path:
    """The copy of klippy that lives in simulated time."""
    key = hashlib.sha1(CLOCK.encode() + SOCKET.encode())
    for name in ("chelper/pyhelper.c", "serialhdl.py", "klippy.py"):
        key.update((source / "klippy" / name).read_bytes())
    home = source.parent / "build-klippy-sim"
    if not os.access(source.parent, os.W_OK):
        home = Path(os.environ.get("EMBEDDYN_LOCAL_DATA_DIR") or Path.home() / ".local/share/embeddyn") / "klippy-sim"
    ready = home / key.hexdigest()[:12]
    if (ready / "klippy" / "klippy.py").is_file():
        return ready
    making = home / f"making-{os.getpid()}"
    shutil.copytree(source / "klippy", making / "klippy", ignore=shutil.ignore_patterns("__pycache__", "*.so"))
    path = making / "klippy" / "chelper" / "pyhelper.c"
    text = path.read_text()
    first = text.index("// Return the monotonic system time as a double")
    path.write_text(text[:first] + CLOCK + text[text.index("// Fill a 'struct timespec'"):])
    path = making / "klippy" / "serialhdl.py"
    text, old = path.read_text(), "fd = os.open(filename, os.O_RDWR | os.O_NOCTTY)"
    if old not in text:
        raise SystemExit("this Klipper opens its microcontroller in another way: klipperhost.py has to learn it")
    path.write_text(text.replace(old, SOCKET))
    # its C code, now: the simulation waits for this; if it does not compile, klippy says so itself
    subprocess.run([python(source), "-c", "import chelper; chelper.get_ffi()"], cwd=making / "klippy", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=100)
    try:
        making.rename(ready)
    except OSError:                                              # another run was faster
        shutil.rmtree(making, ignore_errors=True)
    return ready


def python(source: Path) -> str:
    own = source.parent / "klippy-env" / "bin" / "python"
    return str(own) if own.exists() else sys.executable


def _with_me() -> None:
    ctypes.CDLL(None).prctl(1, signal.SIGKILL)                   # it ends when this one ends


def main() -> int:
    ask = argparse.ArgumentParser()
    for name in ("config", "jobs", "mcu", "console", "clock", "folder"):
        ask.add_argument(f"--{name}", required=True)
    ask.add_argument("--board", action="append", default=[], help="name=port of another microcontroller")
    given = ask.parse_args()                                     # this one ends when the simulation closes its connection
    if os.getpgrp() != os.getpid():
        os.setsid()                                              # it outlives a kill of the simulation's process group by a moment, to clean up
    source, code, wrong = None, None, ""
    try:
        source = klipper()
        code = simulated(source)
    except (SystemExit, OSError, ValueError, subprocess.SubprocessError) as error:
        wrong = str(error)
    out = socket.create_connection(("127.0.0.1", int(given.console)))           # from here on the time of the simulation runs

    def say(line: str) -> None:
        out.sendall(f"// {line}\n".encode())
    folder = Path(given.folder)
    child = None
    try:
        if source is None or code is None:
            say(f"Klipper state: {wrong}")
            return 1
        tty, log = folder / "console", source.parent / "klippy.log"
        if not os.access(source.parent, os.W_OK):
            log = folder / "klippy.log"
        log.unlink(missing_ok=True)                              # klippy would add to it
        child = subprocess.Popen([python(source), str(code / "klippy" / "klippy.py"), given.config, "-I", str(tty), "-l", str(log)], cwd=given.jobs, preexec_fn=_with_me,
                                 env={**os.environ, "EMBEDDYN_CLOCK": given.clock, "EMBEDDYN_MCU": given.mcu, "EMBEDDYN_BOARDS": " ".join(given.board)}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        until = time.time() + 60
        while not tty.exists() and child.poll() is None and time.time() < until:
            time.sleep(0.05)
        if not tty.exists():
            say(f"Klipper state: klippy did not start: {(child.stderr.read() if child.poll() is not None else b'').decode(errors='replace')[-300:].strip()}")
            return 1
        line = os.open(tty, os.O_RDWR | os.O_NOCTTY)

        def back() -> None:
            try:
                while block := os.read(line, 4096):
                    out.sendall(block)
            except OSError:
                pass
        def errors() -> None:
            """klippy tells its log what is wrong with a configuration, not its console."""
            for _ in range(300):
                time.sleep(0.2)
                text = log.read_text(errors="replace") if log.exists() else ""
                if "\nConfig error\n" in text:
                    said = [row for row in text.split("\nConfig error\n", 1)[1].splitlines() if row and not row.startswith((" ", "Traceback"))]
                    return say(f"Klipper state: {said[0] if said else 'Config error'}")
        threading.Thread(target=errors, daemon=True).start()
        threading.Thread(target=back, daemon=True).start()
        while block := out.recv(4096):
            os.write(line, block)
        return 0
    except OSError:
        return 0
    finally:
        if child is not None:
            child.kill()
            child.wait()
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
