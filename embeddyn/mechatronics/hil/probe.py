"""A real microcontroller on a debug probe as a part of a run: the variables of its firmware, read and written while it runs.

OpenOCD does the work (SWD or JTAG). The core is neither halted nor reset, nothing is flashed; only the RAM named under ``takes`` is written,
and not before the part was armed (when it is disarmed again, they get their safe values). ``= name`` is a variable of the ELF file (``= axis.speed``), ``= 0x20000010:f32`` a place in memory.
"""
from __future__ import annotations

import re
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Mapping

from .real import Real
from .wires import WireError

_PLACE = re.compile(r"(0x[0-9a-fA-F]+)\s*:\s*([uif])(8|16|32|64)$")
_FORMS = {"u8": "B", "u16": "H", "u32": "I", "u64": "Q", "i8": "b", "i16": "h", "i32": "i", "i64": "q", "f32": "f", "f64": "d"}


class Place:
    """A number at an address."""
    writable = leaf = True

    def __init__(self, address: int, form: str) -> None:
        if form not in _FORMS:
            raise ValueError(f"{form}: a number is one of {', '.join(_FORMS)}")
        self.address, self._form, self.bits = address, "<" + _FORMS[form], None
        self.size = struct.calcsize(self._form)

    def decode(self, data: bytes) -> float:
        return struct.unpack(self._form, data)[0]

    def encode(self, value: float, before: bytes = b"") -> bytes:
        return struct.pack(self._form, value if self._form[1] in "fd" else round(value))


class RealChip(Real):
    """A real microcontroller on a debug probe: variables of its running firmware as pins."""
    kind = "chip"

    def __init__(self, chip: str = "", elf: str = "", probe: str = "", tcl_port: int = 0, gives: str = "", takes: str = "", arm: str = "by hand",
                 every: float = 0.02, pace: str = "on", late: float = 0.25, silent: float = 1.0, when_lost: str = "stop") -> None:
        super().__init__(gives, takes, arm, pace, late, silent, when_lost)
        self.chip, self.elf, self.probe, self.tcl_port, self.every = str(chip).strip(), str(elf).strip(), str(probe).strip(), int(float(tcl_port or 0)), float(every)
        self.process: subprocess.Popen | None = None
        self.memory: Any = None
        self.said = ""
        self._scratch: tempfile.TemporaryDirectory | None = None
        self._far: Any = None                            # the way to an OpenOCD at a station
        self._read_ms = 0.0
        self._places: dict[str, Any] = {}
        self._due = self._spoke = self._heard = 0.0
        self._sent: dict[str, float] = {}

    def _where(self, row: Any) -> Any:
        text = row.where or row.name
        if m := _PLACE.match(text):
            return Place(int(m[1], 16), m[2] + m[3])
        if not self.elf:
            raise WireError(f"{row.name}: name the ELF file of the firmware that runs on the chip, or give a place as in = 0x20000010:f32")
        from ...local.variables import variables
        path = Path(self.elf).expanduser()
        path = path if path.is_absolute() else Path(self.folder) / path
        if not path.is_file():
            raise WireError(f"there is no file {path}")
        try:
            one = variables(path).resolve(text)
        except (KeyError, ValueError, LookupError) as error:
            raise WireError(f"{row.name}: {str(error).strip(chr(39))}") from error
        if not one.leaf:
            raise WireError(f"{row.name}: {text} is a {one.kind}, name what is inside")
        return one

    def _open(self) -> None:
        from ...local.watch import LinkError, OpenOcdLink
        self._places = {row.name: self._where(row) for row in (*self.given, *self.taken)}
        for row in self.taken:
            if not self._places[row.name].writable:
                raise WireError(f"{row.name}: {row.where or row.name} is a constant")
        port = self.tcl_port or self._launch()
        latest = time.monotonic() + (0 if self.tcl_port else 15)
        while True:
            try:
                self.memory = OpenOcdLink(port, timeout=2.0)
                break
            except LinkError as error:
                if self.process is not None and self.process.poll() is not None:
                    raise WireError(f"OpenOCD ended: {self._last_words()}") from error
                if time.monotonic() > latest:
                    raise WireError(str(error)) from error
                time.sleep(0.1)
        self._check_program()

    def _check_program(self) -> None:
        """Another build has its variables elsewhere: writing there would hit something else."""
        if not self.elf or not any(not isinstance(p, Place) for p in self._places.values()):
            return
        from ...local.variables import variables
        path = Path(self.elf).expanduser()
        code = [(address, data) for address, data in variables(path if path.is_absolute() else Path(self.folder) / path).code if data]
        if code and self.memory.read([(address, len(data)) for address, data in code]) != [data for _, data in code]:
            raise WireError(f"the chip runs another program than {path.name}: its variables are elsewhere. Flash it first, or choose the right file")

    def _launch(self) -> int:
        from .. import stm32debug
        from ..adapters.renode import _free_port
        if not self.chip:
            raise WireError("name the chip, as in STM32L476RG, or the Tcl port of an OpenOCD that runs already (6666)")
        if self.probe.startswith("station://"):
            from ..stations import client
            try:
                self._far = client.debug(*client.split(self.probe), self.chip, ports=("tcl",))["tcl"]
            except client.StationError as error:
                raise WireError(str(error)) from error
            return self._far.port
        program = stm32debug.openocd()
        if not program:
            raise WireError("OpenOCD was not found: set OPENOCD_BIN or put openocd on the path")
        port = _free_port()
        try:
            text = stm32debug.config_text(self.chip, self.probe or None, reset="none")
        except ValueError as error:
            raise WireError(str(error)) from error
        self._scratch = tempfile.TemporaryDirectory(prefix="embeddyn-chip-")
        config, log = Path(self._scratch.name) / "probe.cfg", Path(self._scratch.name) / "openocd.log"
        config.write_text(f"gdb_port disabled\ntelnet_port disabled\ntcl_port {port}\n{text}", encoding="utf-8")
        scripts = stm32debug.scripts()
        with log.open("wb") as out:
            self.process = subprocess.Popen([program, *(["-s", str(scripts)] if scripts else []), "-f", str(config), "-c", "init"], stdout=out, stderr=subprocess.STDOUT,
                                            stdin=subprocess.DEVNULL)
        return port

    def _last_words(self) -> str:
        try:
            text = (Path(self._scratch.name) / "openocd.log").read_text(errors="replace")
        except (OSError, AttributeError):
            return ""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return next((line[6:].strip() for line in lines if line.startswith("Error:")), lines[-1] if lines else "it said nothing")

    def _await_first(self) -> None:
        with self._lock:
            self._due = 0.0
            self._listen()
        if self.lost:
            raise WireError(self.lost)

    def _hear(self) -> bool:
        now = time.monotonic()
        if now < self._due or not self.given:
            return True
        self._due = now + self.every
        rows = [self._places[g.name] for g in self.given]
        for given, row, data in zip(self.given, rows, self.memory.read([(r.address, r.size) for r in rows])):
            value = float(row.decode(data))
            if value == value and abs(value) != float("inf"):
                self.values[given.name] = value
        self._read_ms = 1000 * (time.monotonic() - now)
        return True

    def _speak(self, values: dict[str, float], at_once: bool) -> None:
        now = time.monotonic()
        if self.memory is None or not self.was_armed or (not at_once and now - self._spoke < self.every):
            return
        for name, value in values.items():
            if self._sent.get(name) == value and not at_once:
                continue
            place = self._places[name]
            before = self.memory.read([(place.address, place.size)])[0] if place.bits else b""
            self.memory.write(place.address, place.encode(value, before))
            self._sent[name] = value
        self._spoke = now

    def _shut(self) -> None:
        if self.memory is not None:
            self.memory.close()
            self.memory = None
        if self._far is not None:
            self._far.close()
            self._far = None
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()                     # OpenOCD lets go of the chip, which runs on
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        if self._scratch is not None:
            self._scratch.cleanup()
            self._scratch = None

    def _more(self) -> dict[str, Any]:
        return {"address": self.chip or f"OpenOCD on port {self.tcl_port}", "round_trip_ms": round(self._read_ms, 2)}
