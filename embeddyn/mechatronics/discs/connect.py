"""Ways to give the emulated drive to a program that wants an optical drive.

On Linux a program is started with a small library before it (shim/drive.c), which makes /dev/sr9 the emulated drive, for that program
alone: no rights are needed, and the computer's own drives are out of its reach. wodim and its kin reach the drive as one of another
computer. Virtual machines and whole systems, Windows too, take it over iSCSI."""
from __future__ import annotations

import hashlib
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from .disc import folder
from .iscsi import NAME, PORT
from .media import DiscError

DEVICE = "/dev/sr9"                                              # a name that no real drive has, so that nothing real is meant if the library is missing
SOURCE = Path(__file__).with_name("shim") / "drive.c"
KEEP = 60000
LASTING = "drive.so"


def built(to_folder: Path, what: str = "discs", *flags: str) -> Path:
    """The library, built when it is first needed. With ``-DFLOPPY`` it is the one for floppies (mechatronics/floppy/)."""
    if not sys.platform.startswith("linux"):
        raise DiscError("programs can be started with the drive on Linux only")
    if set(" :") & set(str(to_folder)):
        raise DiscError(f"the folder of the {what}, {to_folder}, has a space or a colon in its name, and Linux cannot load a library from there")
    to = to_folder / f"drive-{hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:10]}.so"
    if not to.is_file():
        compiler = shutil.which("gcc") or shutil.which("cc") or shutil.which("clang")
        if not compiler:
            raise DiscError("a C compiler is needed once, to build the library that gives programs the drive: install gcc")
        to.parent.mkdir(parents=True, exist_ok=True)
        new = to.with_suffix(f".{os.getpid()}.new")
        done = subprocess.run([compiler, "-std=gnu17", "-O2", "-shared", "-fPIC", *flags, "-o", str(new), str(SOURCE), "-ldl", "-lpthread"], capture_output=True, text=True, timeout=120)
        if done.returncode:
            raise DiscError(f"the library for programs could not be built: {done.stderr.strip()[-600:]}")
        os.replace(new, to)
        for old in to_folder.glob("drive-*.so"):
            if old != to:
                old.unlink(missing_ok=True)
    lasting = to_folder / LASTING                                    # scripts name this one: it leads to the newest
    if not lasting.is_symlink() or os.readlink(lasting) != to.name:
        new = to_folder / f"{LASTING}.{os.getpid()}.new"
        new.unlink(missing_ok=True)
        new.symlink_to(to.name)
        os.replace(new, lasting)
    return to


def library() -> Path:
    return built(folder())


def environment(port: int, lib: Path | None = None) -> dict[str, str]:
    """What a program is started with to find the drive."""
    before = os.environ.get("LD_PRELOAD")
    return {**os.environ, "EMBEDDYN_DRIVE_PORT": str(int(port)), "LD_PRELOAD": str(lib or library()) + (f":{before}" if before else "")}


def _named(name: str, port: int) -> str:
    return name + ("" if port == PORT else f"-{int(port)}") + ".sh"


def _script(name: str, text: str) -> Path:
    path = folder() / name
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)
    return path


def starter(port: int) -> Path:
    """``with-drive.sh program ...``: starts the program with the drive."""
    return _script(_named("with-drive", port), f"#!/bin/sh\n# Starts a program that finds the emulated drive of embeddyn at {DEVICE} (docs/lab/disc.md)\nEMBEDDYN_DRIVE_PORT={int(port)} LD_PRELOAD={shlex.quote(str(library().with_name(LASTING)))}${{LD_PRELOAD:+:$LD_PRELOAD}} exec \"$@\"\n")


def remote(port: int) -> Path:
    """What wodim starts instead of a remote shell."""
    relay = ("import os,socket,sys,threading\ns=socket.create_connection((\"127.0.0.1\",%d))\n"
             "def go():\n    while d:=s.recv(65536):\n        while d: d=d[os.write(1,d):]\n    os._exit(0)\n"
             "threading.Thread(target=go,daemon=True).start()\nwhile d:=os.read(0,65536): s.sendall(d)\ns.shutdown(1)\n") % int(port)
    return _script(_named("wodim-drive", port), f"#!/bin/sh\n# Leads wodim to the emulated drive of embeddyn (docs/lab/disc.md)\nexec {shlex.quote(sys.executable)} -c {shlex.quote(relay)}\n")


def ways(about: dict[str, Any]) -> list[dict[str, Any]]:
    """How programs reach the drive that is on: {id, name, text, commands}."""
    host, port, out = about["host"], about["port"], []
    linux = sys.platform.startswith("linux")
    if about["local"] and linux:
        out.append({"id": "program", "name": "A program", "text": f"The Lab starts it, and it finds the drive at {DEVICE}. No rights are needed, and this computer's own drives are out of its reach.", "commands": []})
        try:
            out[-1]["commands"] = [f"{shlex.quote(str(starter(port)))} wodim dev={DEVICE} -atip"]
        except (DiscError, OSError) as error:
            out[-1]["problem"] = str(error)
        out.append({"id": "wodim", "name": "wodim, cdrecord", "text": "They know drives of other computers; this drive appears as one.", "commands": [f"RSH={shlex.quote(str(remote(port)))} wodim dev=REMOTE:disc@lab:0,0,0 -v image.iso", f"RSH={shlex.quote(str(remote(port)))} readom dev=REMOTE:disc@lab:0,0,0 f=copy.iso"]})
    drive = f"driver=iscsi,transport=tcp,portal={host}:{port},target={NAME},lun=0"
    secret = f"-object secret,id=word,data=PASSWORD " if about["user"] else ""          # noqa: F541
    drive += f",user={about['user']},password-secret=word" if about["user"] else ""
    out.append({"id": "machine", "name": "A virtual machine", "text": "QEMU gives a whole system the drive: a reader in the first way, the writer with all its commands in the second.",
                "commands": [f"qemu-system-x86_64 -m 2G {secret}-drive {drive},if=none,id=disc,media=cdrom,readonly=on -device ide-cd,drive=disc", f"qemu-system-x86_64 -m 2G {secret}-blockdev {drive},node-name=disc -device virtio-scsi-pci -device scsi-block,drive=disc"]})
    out.append({"id": "windows", "name": "Windows", "text": f"Open “iSCSI Initiator”, type {host} as the target{f' and port {port} under Advanced' if port != 3260 else ''}, and press Quick Connect. The drive appears in the Explorer." + (f" Under Advanced, turn on CHAP: the name is {about['user']}, the secret is your password." if about["user"] else ""), "commands": []})
    out.append({"id": "linux", "name": "A whole Linux system", "text": "With the package open-iscsi, all programs see a drive /dev/sr…. The system asks for the administrator's password.", "commands": [f"sudo iscsiadm -m discovery -t sendtargets -p {host}:{port}", f"sudo iscsiadm -m node -T {NAME} -p {host}:{port} --login", f"sudo iscsiadm -m node -T {NAME} -p {host}:{port} --logout"]})
    return out


class Program:
    """A program that runs with the drive. What it says is kept."""

    def __init__(self, line: str, port: int, lib: Path | None = None, device: str = DEVICE, system: str = "") -> None:
        try:
            words = shlex.split(line)
        except ValueError as error:
            raise DiscError(f"the command cannot be read: {error}") from None
        if not words:
            raise DiscError("type the program that wants a drive")
        named = re.findall(r"/dev/(?:sr|sd|fd|scd)[a-z0-9]+", line)
        if plain := bool(system and system in named):                    # the drive of the system: a program needs no help to find it
            pass
        elif wrong := next((n for n in named if n != device), ""):
            raise DiscError(f"{wrong} is not the emulated drive. A program that the Lab starts finds it at {system or device}" + ("" if system else ". For a drive that every program sees, press “Connect to this system”"))
        found = shutil.which(os.path.expanduser(words[0]))
        if not found:
            raise DiscError(f"there is no program {words[0]!r} on this computer")
        if os.stat(found).st_mode & 0o6000:
            raise DiscError(f"{words[0]} runs with the rights of another user, and such programs do not take the drive this way")
        self.line, self.text, self.began = line, "", time.monotonic()
        around = dict(os.environ) if plain else environment(port, lib)
        try:
            self.process = subprocess.Popen([found, *words[1:]], env=around, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=Path.home(), start_new_session=True)
        except OSError as error:
            raise DiscError(f"{words[0]} does not start: {error.strerror}") from None
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self) -> None:
        assert self.process.stdout is not None
        while data := os.read(self.process.stdout.fileno(), 65536):
            self.text = (self.text + data.decode("utf-8", "replace"))[-KEEP:]
        self.process.wait()

    def state(self) -> dict[str, Any]:
        lines = [row.rsplit("\r", 1)[-1] for row in self.text.replace("\r\n", "\n").split("\n")]      # a counter that writes over itself: its last state
        return {"line": self.line, "running": self.process.poll() is None, "code": self.process.poll(), "text": "\n".join(lines)[-KEEP:]}

    def stop(self) -> None:
        if self.process.poll() is None:
            try:
                os.killpg(self.process.pid, 15)                        # the group is its own: start_new_session
            except ProcessLookupError:
                pass
