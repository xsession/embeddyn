"""A design with everything its debugger has: the signals, the processor in it, a GDB server. A run in the Lab has one for each FPGA that is
debugged (adapters/renode.py), ``python -m embeddyn.mechatronics.fpga debug`` has one without Renode."""
from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

from . import Design, FpgaError
from .debug import Debugger, Local, Remote
from .gdb import GdbServer
from .processor import Processor, find


class Attached:
    def __init__(self, link: Remote | Local, design: Design, report: dict[str, Any] | None = None) -> None:
        self.design = design
        self.report = report or {}                      # of fpga.build
        self.debugger = Debugger(link, design, self.report.get("names"))
        self.clocks = list((self.report.get("pins") or {}).get("clocks") or [design.clock_port])
        self.clock = self.clocks[0]                     # the one the debugger looks at
        self.lock = threading.RLock()                   # one step at a time
        self.server: GdbServer | None = None
        self.processor: Processor | None = None
        self.note = ""                                  # why the processor or its program is not shown
        self.watched: list[str] | None = None           # what the Lab shows of the signals
        self.differs = False                            # the program in the memory is another than the shown one
        try:
            told = find(self.debugger, design.processor)
            if told:
                program, told = told["program"], {**told, "program": None}
                self.processor = Processor(self.debugger, told)
                if program:
                    path = Path(str(program)).expanduser()
                    self.processor.open(path if path.is_absolute() else (design.path.parent if design.path else Path.cwd()) / path)
                    self.differs = self.processor.differs()
        except FpgaError as error:
            self.note = str(error)

    def gdb(self, port: int = 0) -> int:
        """The port of the GDB server, which starts when it is first asked for."""
        if self.processor is None:
            raise FpgaError("GDB is for the program of a processor in the FPGA, and this design has none that the debugger knows")
        with self.lock:
            if self.server is None:
                try:
                    self.server = GdbServer(self.processor, port)
                except OSError as error:
                    raise FpgaError(f"port {port} is taken ({error.strerror})") from None
            return self.server.port

    def look_at(self, clock: str) -> None:
        """Another clock of the design: its edges are counted, and the design stops at them."""
        if clock not in self.clocks:
            raise FpgaError(f"the design has no clock {clock!r} (it has {', '.join(self.clocks)})")
        self.debugger.ask(f"clock {self.clocks.index(clock)}")
        self.clock = clock

    @property
    def clock_hz(self) -> int:
        return int((self.report.get("clocks") or {}).get(self.clock, self.design.clock_hz))

    def close(self) -> None:
        """The design goes on without stops."""
        if self.server is not None:
            self.server.close()
        self.debugger.close()

    def told(self) -> dict[str, Any]:
        """What stays the same during a run."""
        p = self.processor
        return {"name": self.design.name, "part": self.design.part, "model": self.design.model, "clock": self.clock, "clock_hz": self.clock_hz, "clocks": self.clocks, "signals": self.debugger.signals,
                "ports": [port for port in (*(n for way in ("inputs", "outputs") for n in (self.report.get("pins") or {}).get(way, [])), *self.design.links, *dict.fromkeys(re.sub(r"\d+$", "", pin.name) for pin in (*self.design.inputs, *self.design.outputs)))],
                "note": self.note,
                "processor": {"title": p.about["title"], "at": p.about["at"], "memory": [{"base": r["base"], "bytes": r["bytes"], "arrays": r["arrays"]} for r in p.memory]} if p else None}
