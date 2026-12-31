"""The debugger of an FPGA design: every signal of the HDL by its name, stops at an exact clock edge, a record of the last clocks.

The model is built with ``fpga.build(design, debug=True)``, from the HDL, or with ``debug="netlist"`` from what synthesis made of it. It runs in one of two places, and :class:`Debugger` is the same for both:

* in the emulation: Renode's FPGA peripheral opens a port for the debugger (runtime/FpgaDebug.cs). While the design is held, the
  whole emulation waits at that clock edge, the microcontroller beside the FPGA too, and no virtual time passes;
* alone, in this process (:class:`Local`): for tests and for ``python -m embeddyn.mechatronics.fpga debug design.json``.

A stop condition is written as in Verilog: ``soc.led == 5 && soc.ready``, ``changes(irq)``, ``!soc.resetn``. It stops the design at
the clock edge after which it has become true.
"""
from __future__ import annotations

import ctypes
import json
import re
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import Design, FpgaError

HELD = 2                                        # fpga_advance: the debugger holds the design
WHY = {"start": "before its first clock", "pause": "you stopped it", "clocks": "the clocks are over", "break": "a stop condition became true",
       "pc": "a breakpoint", "step": "a step", "guard": "a watched address was used", "trap": "the processor stopped at an instruction it cannot do"}
_TERM = re.compile(r"""\s*(?:(?P<changes>changes)\s*\(\s*(?P<moved>[^\s()]+)\s*\)
                         |(?P<no>!)?\s*(?P<name>[A-Za-z_\\][^\s!=<>&()]*)\s*(?:(?P<op>==|!=|<=|>=|<|>)\s*(?P<value>'(?:\\.|[^\\'])'|[\w']+))?)\s*\Z""", re.X)


def number(text: str) -> int:
    """12, 0x1f, 0b101, a character as 'A' or '\\r', or as Verilog writes it: 8'h1F, 'd12."""
    if letter := re.fullmatch(r"\s*'(\\[rnt0\\']|[ -~])'\s*", text):
        return ord({"\\r": "\r", "\\n": "\n", "\\t": "\t", "\\0": "\0"}.get(letter[1], letter[1][-1]))
    text = text.strip().replace("_", "")
    if match := re.fullmatch(r"\d*'s?([hdbo])([0-9a-f]+)", text, re.I):
        return int(match[2], {"h": 16, "d": 10, "b": 2, "o": 8}[match[1].lower()])
    try:
        return int(text, 0)
    except ValueError:
        raise FpgaError(f"{text!r} is not a number (12, 0x1f, 8'h1F, 'A')") from None


def condition(text: str) -> list[tuple[str, str, int]]:
    """[(signal, comparison, value)] of a stop condition; all of them together must be true."""
    terms = []
    for piece in re.split(r"&&|\band\b", text):
        match = _TERM.match(piece)
        if not match or match["no"] and match["op"]:
            raise FpgaError(f"{piece.strip() or text!r} is no condition: write signal == 5, !signal, changes(signal), and && between several")
        if match["changes"]:
            terms.append((match["moved"], "changes", 0))
        elif match["op"]:
            terms.append((match["name"], match["op"], number(match["value"])))
        else:
            terms.append((match["name"], "==" if match["no"] else "!=", 0))
    return terms


# --- where the model runs ---------------------------------------------------------------------------------------------

class Remote:
    """The model in Renode, through the port of FpgaDebug.cs."""

    def __init__(self, port: int, timeout: float = 20.0) -> None:
        deadline = time.monotonic() + timeout
        while True:
            try:
                self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
                break
            except OSError as error:
                if time.monotonic() > deadline:
                    raise FpgaError(f"the emulation opened no port for the FPGA debugger ({error})") from error
                time.sleep(0.05)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.file = self.sock.makefile("rb")

    def ask(self, line: str) -> str:
        try:
            self.sock.sendall(line.encode() + b"\n")
            answer = self.file.readline()
        except (OSError, ValueError) as error:
            raise FpgaError(f"the emulation has ended ({error})") from error
        if not answer:
            raise FpgaError("the emulation has ended")
        return answer.decode()

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)    # at once, although a reader holds the file
        except OSError:
            pass
        self.file.close()
        self.sock.close()


class Local:
    """The model in this process, in its own thread. It runs as fast as it can; ``serial`` gets the bytes of its serial port."""

    def __init__(self, library: str | Path, design: Design, serial: Callable[[bytes], None] | None = None, wait: bool = True) -> None:
        lib = ctypes.CDLL(str(library))
        if not hasattr(lib, "fpga_debug"):
            raise FpgaError(f"{library} was not built for debugging")
        self.pins: tuple[list[str], list[str]] | None = None             # names of the inputs and outputs of a design wired pin by pin
        lib.fpga_create.restype = ctypes.c_void_p
        lib.fpga_outputs.restype = ctypes.c_uint64
        if lib.fpga_abi() == 2:
            lib.fpga_input_names.restype = lib.fpga_output_names.restype = ctypes.c_char_p
            self.pins = lib.fpga_input_names().decode().split(), lib.fpga_output_names().decode().split()
            lib.fpga_create.argtypes = []
            lib.fpga_run.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
            lib.fpga_drive.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
            lib.fpga_outputs.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        else:
            lib.fpga_create.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
            lib.fpga_advance.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
            lib.fpga_drive.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            lib.fpga_outputs.argtypes = [ctypes.c_void_p]
        lib.fpga_destroy.argtypes = [ctypes.c_void_p]
        lib.fpga_debug.restype = ctypes.c_char_p
        lib.fpga_debug.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self.lib, self.design, self.serial = lib, design, serial
        self.model = lib.fpga_create() if self.pins else lib.fpga_create(design.clock_hz, 0)
        self.inputs, self.time, self.waiting, self.ended = 1 << 2 | 1 << 31, 0, 0, False      # not selected, the serial line at rest
        self.to_send: list[int] = []
        self._send, self._receive = [], []                                                   # quarter bits to put out, samples of a byte
        self.turn, self.count = threading.Condition(), threading.Lock()
        if not self.pins:
            lib.fpga_drive(self.model, self.inputs)
        if wait:
            lib.fpga_debug(self.model, b"halt")
        self.thread = threading.Thread(target=self._run, name="fpga", daemon=True)
        self.thread.start()

    @contextmanager
    def _between(self) -> Iterator[None]:
        """Between two pieces of the run. Without this the running thread takes the lock again before anyone else gets it."""
        with self.count:
            self.waiting += 1
        with self.turn:
            with self.count:
                self.waiting -= 1
            yield

    def ask(self, line: str) -> str:
        with self._between():
            if self.ended:
                raise FpgaError("the model was closed")
            answer = self.lib.fpga_debug(self.model, line.encode()).decode()
            self.turn.notify_all()
        return answer

    def set(self, name: str, level: int) -> None:
        """An input pin of the design."""
        if self.pins:
            with self._between():
                self.lib.fpga_drive(self.model, self.pins[0].index(name), int(bool(level)))
            return
        lane = self.design.input(name).lane
        with self._between():
            self.inputs = self.inputs & ~(1 << lane) | bool(level) << lane
            self.lib.fpga_drive(self.model, self.inputs)

    def get(self, name: str) -> int:
        with self._between():
            if self.pins:
                n = self.pins[1].index(name)
                return self.lib.fpga_outputs(self.model, n // 64) >> n % 64 & 1
            return self.lib.fpga_outputs(self.model) >> self.design.output(name).lane & 1

    def write(self, data: bytes) -> None:
        self.to_send.extend(data)

    def _advance(self, deadline: int) -> int:
        """Up to this time in nanoseconds, or HELD."""
        if not self.pins:
            return self.lib.fpga_advance(self.model, deadline)
        while (end := self.lib.fpga_run(self.model, deadline)) == 1:        # an output moved
            pass
        return end

    def _run(self) -> None:
        uart, ticks = self.design.uart, 0
        rate = 4 * uart["baud"] if uart else 20_000
        while not self.ended:
            with self.turn:
                for _ in range(200):
                    ticks += 1
                    while not self.ended and self._advance(ticks * 1_000_000_000 // rate) == HELD:
                        self.turn.wait()
                    if self.ended:
                        return
                    if uart:
                        self._line()
                    if self.waiting:                # a slow model, such as a netlist, answers soon too
                        break
            while self.waiting and not self.ended:      # who asks comes in between
                time.sleep(0.0001)

    def _line(self) -> None:
        """The serial line, four times in each bit."""
        if not self._send and self.to_send:
            byte = self.to_send.pop(0)
            self._send = [bit for value in (0, *(byte >> n & 1 for n in range(8)), 1) for bit in [value] * 4]
        if self._send:
            self.inputs = self.inputs & ~(1 << 31) | self._send.pop(0) << 31
            self.lib.fpga_drive(self.model, self.inputs)
        level = self.lib.fpga_outputs(self.model) >> 31 & 1
        if self._receive or not level:
            self._receive.append(level)
        if len(self._receive) == 2 and level:           # a spike
            self._receive = []
        if len(self._receive) == 38:
            got, self._receive = self._receive, []
            if got[37] and self.serial:
                self.serial(bytes([sum(got[4 * n + 5] << n for n in range(8))]))

    def close(self) -> None:
        with self._between():
            self.ended = True
            self.turn.notify_all()
        self.thread.join(10)
        if self.model and not self.thread.is_alive():
            self.lib.fpga_destroy(self.model)
            self.model = None


# --- the debugger -----------------------------------------------------------------------------------------------------

class Debugger:
    def __init__(self, link: Remote | Local, design: Design, names: str | None = None) -> None:
        """``names``: the file of that name in the report of the build, for arrays that synthesis has spread over RAM cells."""
        self.link, self.design = link, design
        self.breaks: dict[int, dict[str, Any]] = {}
        self._count = 0
        self._lock = threading.RLock()                  # one line and its answer
        if names:
            self.ask(f"gather {names}")
        self.signals = [{"name": n, "bits": b, "first": f, "count": c, "constant": bool(k)} for n, b, f, c, k in self.ask("signals")]
        self.by_name = {s["name"]: s for s in self.signals}

    def ask(self, line: str) -> Any:
        if "\n" in line or "\r" in line:
            raise FpgaError("one line at a time")
        with self._lock:
            answer = json.loads(self.link.ask(line))
        if isinstance(answer, dict) and "error" in answer:
            raise FpgaError(answer["error"])
        return answer

    def status(self) -> dict[str, Any]:
        return self.ask("status")

    def read(self, *names: str) -> list[int]:
        return [int(v, 16) for v in self.ask("read " + " ".join(names))] if names else []

    def words(self, name: str, first: int, count: int) -> list[int]:
        return [int(v, 16) for v in self.ask(f"words {name} {first} {count}")]

    def write(self, name: str, *values: int) -> None:
        for start in range(0, len(values), 1024):
            at = name
            if start:
                base, _, index = name.partition("[")
                at = f"{base}[{int(index.rstrip(']')) + start}]"
            self.ask(f"write {at} " + " ".join(f"{v:x}" for v in values[start:start + 1024]))

    # stops
    def add_break(self, text: str) -> int:
        terms = condition(text)
        self._count += 1
        self.ask(f"break {self._count} " + " ".join(f"{n} {op} {v:x}" for n, op, v in terms))
        self.breaks[self._count] = {"id": self._count, "text": text.strip()}
        return self._count

    def remove_break(self, ident: int) -> None:
        self.ask(f"unbreak {ident}")
        self.breaks.pop(ident, None)

    # going on
    def run(self) -> None:
        self.ask("run")

    def pause(self) -> dict[str, Any]:
        return self.ask("pause")

    def clocks(self, count: int = 1, timeout: float = 5.0) -> dict[str, Any]:
        self.ask(f"run clocks {max(1, int(count))}")
        return self.wait(timeout)

    def reset(self, *keep: str) -> dict[str, Any]:
        """The design as just loaded into the FPGA; ``keep`` names arrays whose contents stay."""
        return self.ask(" ".join(("reset", *keep)))

    def wait(self, timeout: float = 5.0) -> dict[str, Any]:
        """The status when the design is held, or after ``timeout`` seconds the status of a design that still runs."""
        deadline, nap = time.monotonic() + timeout, 0.0002
        while True:
            status = self.status()
            if status["stopped"] or time.monotonic() > deadline:
                return status
            time.sleep(nap)
            nap = min(2 * nap, 0.03)

    # the last clocks
    def capture(self, names: list[str], clocks: int = 1000) -> None:
        self.ask(f"capture {clocks if names else 0} " + " ".join(names))

    def wave(self) -> dict[str, Any]:
        """{first, last, signals: [{name, bits, changes: [[clock, value], ...]}]}"""
        found = self.ask("wave")
        return {**found, "signals": [{"name": n, "bits": b, "changes": [[at, int(v, 16)] for at, v in changes]} for n, b, changes in found["signals"]]}

    def close(self) -> None:
        self.link.close()


def vcd(wave: dict[str, Any], clock_hz: int) -> str:
    """A record as a VCD file, for GTKWave or Surfer: each clock with the values after its edge."""
    period = 1e12 / clock_hz
    lines = ["$timescale 1ps $end", "$scope module fpga $end"]
    codes = [chr(33 + n) for n in range(len(wave["signals"]) + 1)]
    lines.append(f"$var wire 1 {codes[-1]} clock $end")
    lines += [f"$var wire {s['bits']} {code} {s['name'].replace(' ', '_')} $end" for s, code in zip(wave["signals"], codes)]
    lines += ["$upscope $end", "$enddefinitions $end"]
    changes: dict[int, list[str]] = {}
    for signal, code in zip(wave["signals"], codes):
        for at, value in signal["changes"]:
            changes.setdefault(at, []).append(f"{value}{code}" if signal["bits"] == 1 else f"b{value:b} {code}")
    for at in range(wave["first"], wave["last"] + 1):
        lines += [f"#{round((at - wave['first']) * period)}", f"1{codes[-1]}", *changes.get(at, []), f"#{round((at - wave['first'] + 0.5) * period)}", f"0{codes[-1]}"]
    return "\n".join(lines) + "\n"
