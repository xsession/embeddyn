"""The processor inside an FPGA design, for the debugger: its registers, its memory, breakpoints and steps in its C program.

Two kinds are found in a design by themselves (:data:`CORES`): PicoRV32, and every RISC-V processor that shows what it does on the
signals of the RISC-V Formal Interface (RVFI: ``rvfi_valid``, ``rvfi_pc_wdata`` ...), as Ibex, SERV, VexRiscv, NERV and others can. Often a
macro switches those on: ``"defines": ["RISCV_FORMAL"]``. The memory is the largest array of 32-bit words. What a design has otherwise,
its description says::

    "processor": {"core": "picorv32", "at": "soc.cpu", "memory": [{"base": 0, "array": "soc.store.words"}],
                  "program": "firmware/monitor.elf"}

Any other 32-bit RISC-V processor is described by its signals, named from ``at`` on or in full::

    "processor": {"title": "SparrowRV", "at": "core", "launch": "hx_valid", "pc": "pc", "registers": "inst_regs.regs",
                  "bus": {"valid": "core_icb_cmd_valid", "ready": "core_icb_cmd_ready", "address": "core_icb_cmd_addr",
                          "strobes": "core_icb_cmd_wmask", "reads": "core_icb_cmd_read"},
                  "memory": [{"base": 0, "array": "core.inst_iram.inst_appram.BRAM"}]}

``launch`` is high in the clock before an instruction begins, and ``pc`` is that instruction's address after the clock edge. By then the one
before must have written its result into ``registers``. With ``"when": "now"`` both are there after the same edge, as in RVFI: ``launch`` says
that an instruction is done, ``pc`` which one comes next. ``"pc_shift": 2`` is for a pc without its two lowest bits. ``trap`` is a signal
that says the processor has stopped at an error. ``bus`` is for watched addresses: ``valid`` and, if there is one, ``ready`` high is an access,
``instruction`` high makes it one that does not count, ``strobes`` other than 0 is a write, and so is ``reads`` for a read (without it, every
access that is no write). Only ``launch``, ``pc`` and ``registers`` are needed.

The registers are an array of 32 words, or of 31 without x0, or a narrower one with several words for each register, the lowest first
(SERV). A memory is one array, or several side by side, the lowest byte first: ``"array": ["ram0", "ram1", "ram2", "ram3"]``. ``program`` is
the ELF file whose source is shown; it need not be the one in the design: :meth:`Processor.load` writes a program into the memory and
restarts the FPGA.
"""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from . import FpgaError
from .debug import Debugger
from .program import Program

NAMES = ("zero ra sp gp tp t0 t1 t2 s0 s1 a0 a1 a2 a3 a4 a5 a6 a7 s2 s3 s4 s5 s6 s7 s8 s9 s10 s11 t3 t4 t5 t6").split()
BUS = ("valid", "ready", "instruction", "address", "strobes", "reads")
CORES: dict[str, dict[str, Any]] = {
    "picorv32": {"title": "PicoRV32", "launch": "launch_next_insn", "pc": "reg_pc", "trap": "trap", "registers": "cpuregs",
                 "bus": {"valid": "mem_valid", "ready": "mem_ready", "instruction": "mem_instr", "address": "mem_addr", "strobes": "mem_wstrb"}},
    "rvfi": {"title": "RISC-V (RVFI)", "when": "now", "launch": "rvfi_valid", "pc": "rvfi_pc_wdata", "trap": "rvfi_halt",
             "bus": {"valid": "rvfi_valid", "address": "rvfi_mem_addr", "strobes": "rvfi_mem_wmask", "reads": "rvfi_mem_rmask"}},
}


def signals_of(core: dict[str, Any]) -> list[str]:
    """The nets that the debugger looks at, but not the registers."""
    return [str(n) for n in (core.get("launch"), core.get("pc"), core.get("trap"), *dict(core.get("bus") or {}).values()) if n]


def find(debugger: Debugger, told: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """What :class:`Processor` needs to know of the processor in a design, or None."""
    told = dict(told or {})
    core, at = str(told.get("core") or ""), told.get("at")
    if told.get("launch") or told.get("pc"):
        if missing := [k for k in ("launch", "pc", "registers") if not told.get(k)]:
            raise FpgaError(f"the description of the processor needs {', '.join(missing)}")
        return _placed(debugger, {"title": core or "processor", **told}, str(at or ""), told)
    if core and core not in CORES:
        raise FpgaError(f"the debugger does not know the processor {core!r} (known: {', '.join(CORES)}); describe it by its signals: launch, pc, registers")
    for kind in [core] if core else CORES:
        known = CORES[kind]
        places = [str(at)] if at is not None else sorted({n.rpartition(".")[0] for n in debugger.by_name if n.rpartition(".")[2] == known["launch"]}, key=len)
        for place in places:
            if all(_join(place, n) in debugger.by_name for n in (known["launch"], known["pc"], *([known["registers"]] if known.get("registers") else []))):
                return _placed(debugger, {**known, **{k: told[k] for k in ("title", "registers") if told.get(k)}, "core": kind}, place, told)
    if core or at is not None:
        raise FpgaError(f"no {core or 'known processor'} at {at or 'any place'} of this design")
    return None


def _join(place: str, name: str) -> str:
    return f"{place}.{name}" if place else name


def _placed(debugger: Debugger, core: dict[str, Any], at: str, told: dict[str, Any]) -> dict[str, Any]:
    def full(name: str | None, needed: bool = False) -> str | None:
        if not name:
            return None
        for candidate in (_join(at, name), name):
            if candidate in debugger.by_name:
                return candidate
        if needed:
            raise FpgaError(f"the processor's {name} is no signal of this model of the design" + (f" at {at}" if at else ""))
        return None

    if core.get("when", "next") not in ("next", "now"):
        raise FpgaError('"when" of the processor is "next" or "now"')
    strict = not core.get("core") or core["core"] not in CORES          # what a description names must be there
    bus = {k: full(v, strict) for k, v in dict(core.get("bus") or {}).items() if k in BUS}
    if core.get("registers"):
        registers = full(core["registers"], True)
    else:
        inside = [s for s in debugger.signals if s["bits"] == 32 and s["count"] in (31, 32) and s["name"].startswith(_join(at, "") if at else "")]
        if len(inside) != 1:
            raise FpgaError(f"say which array the registers of the processor are (\"registers\"){': ' + ', '.join(s['name'] for s in inside) if inside else ''}")
        registers = inside[0]["name"]
    array = debugger.by_name[registers]
    if array["bits"] > 32 or 32 % array["bits"] or array["count"] * array["bits"] < 15 * 32:
        raise FpgaError(f"{registers} is no array of registers with 32 bits")
    return {"core": core.get("core", ""), "title": str(core["title"]), "at": at, "when": core.get("when", "next"), "shift": int(core.get("pc_shift", 0)),
            "launch": full(core["launch"], True), "pc": full(core["pc"], True), "trap": full(core.get("trap"), strict), "bus": bus, "registers": registers,
            "memory": _memory(debugger, at, registers, told.get("memory")), "program": told.get("program")}


def _memory(debugger: Debugger, place: str, registers: str, told: Any) -> list[dict[str, Any]]:
    if not told:
        arrays = [s for s in debugger.signals if s["count"] > 32 and s["bits"] == 32 and s["name"] != registers and not (place and s["name"].startswith(_join(place, "")))]
        if not arrays:
            return []
        told = [{"base": 0, "array": max(arrays, key=lambda s: s["count"])["name"]}]
    out = []
    for entry in told if isinstance(told, list) else [told]:
        entry = {"array": entry} if isinstance(entry, str) else entry
        arrays = [entry["array"]] if isinstance(entry["array"], str) else list(entry["array"])
        found = [debugger.by_name.get(name) or debugger.by_name.get(_join(place, name)) for name in arrays]
        row = sum(s["bits"] for s in found if s)
        if None in found or any(not s["count"] or s["bits"] % 8 for s in found) or row not in (8, 16, 32, 64, 128) or len({(s["bits"], s["first"], s["count"]) for s in found}) != 1:
            raise FpgaError(f"the processor's memory {', '.join(arrays)} must be an array of the design with words of 8 to 128 bits, or equal ones that have that together")
        out.append({"base": int(str(entry.get("base", 0)), 0), "arrays": [s["name"] for s in found], "first": found[0]["first"], "words": found[0]["count"], "row": row // 8,
                    "bytes": found[0]["count"] * row // 8})
    return out


class Processor:
    def __init__(self, debugger: Debugger, told: dict[str, Any], folder: Path | None = None) -> None:
        self.debugger, self.about = debugger, told
        self.memory, array = told["memory"], debugger.by_name[told["registers"]]
        self._pieces = 32 // array["bits"]                  # words of the array for one register
        self._bits, self._array = array["bits"], array["name"]
        self._zero = array["first"] - (self._pieces if array["count"] == 31 * self._pieces else 0)      # where x0 is, or would be
        self._count_of = min(32, array["count"] // self._pieces + (array["count"] == 31 * self._pieces))
        self.program: Program | None = None
        self.stops: dict[int, dict[str, Any]] = {}          # breakpoints in the program: {id, addresses, text, file, line}
        self.others: dict[Any, tuple[str, int, int] | int] = {}      # those of GDB: an address, or (kind, low, high)
        self._count = 0
        self._lock = threading.RLock()
        debugger.ask(" ".join(["core", told["when"], str(told["shift"]), told["launch"], told["pc"], told["trap"] or "-", *(told["bus"].get(k) or "-" for k in BUS)]))
        if told.get("program"):
            path = Path(str(told["program"])).expanduser()
            self.open(path if path.is_absolute() else (folder or Path.cwd()) / path)

    # registers and memory
    def pc(self) -> int:
        return self.debugger.read(self.about["pc"])[0] << self.about["shift"] & 0xFFFFFFFF

    def registers(self) -> list[int]:
        """x0 to x31 and the address of the instruction that comes next."""
        begin = 1 if self._zero < self.debugger.by_name[self._array]["first"] else 0
        words = self.debugger.words(self._array, self._zero + begin * self._pieces, (self._count_of - begin) * self._pieces)
        values = [sum(word << self._bits * k for k, word in enumerate(words[n:n + self._pieces])) for n in range(0, len(words), self._pieces)]
        return [0, *values[1 - begin:], *[0] * (32 - self._count_of), self.pc()]

    def set_register(self, number: int, value: int) -> None:
        if number == 32:
            if value != self.pc():
                raise FpgaError("the address of the next instruction cannot be changed in this processor")
        elif number >= self._count_of:
            raise FpgaError(f"this processor has {self._count_of} registers")
        elif number:
            self.debugger.write(f"{self._array}[{self._zero + number * self._pieces}]",
                                *((value & 0xFFFFFFFF) >> self._bits * k & (1 << self._bits) - 1 for k in range(self._pieces)))

    def _region(self, address: int, count: int) -> dict[str, Any]:
        for region in self.memory:
            if region["base"] <= address and address + count <= region["base"] + region["bytes"]:
                return region
        raise FpgaError(f"no memory at {address:#x} that the debugger can reach (registers of devices are signals of the design)")

    def read(self, address: int, count: int) -> bytes:
        if count <= 0:
            return b""
        region = self._region(address, count)
        row = region["row"]
        first, last = (address - region["base"]) // row, (address + count - 1 - region["base"]) // row
        lanes = []
        for name in region["arrays"]:
            values = []
            for start in range(first, last + 1, 2048):
                values += self.debugger.words(name, region["first"] + start, min(2048, last + 1 - start))
            lanes.append(values)
        size = row // len(lanes)
        data = b"".join(value.to_bytes(size, "little") for row in zip(*lanes) for value in row)
        skip = (address - region["base"]) % row
        return data[skip:skip + count]

    def word(self, address: int) -> int:
        return int.from_bytes(self.read(address, 4), "little")

    def write(self, address: int, data: bytes) -> None:
        if not data:
            return
        region = self._region(address, len(data))
        row = region["row"]
        low = address - (address - region["base"]) % row
        high = address + len(data) + (region["base"] - address - len(data)) % row
        whole = bytearray(data)
        if low != address or high != address + len(data):
            whole = bytearray(self.read(low, high - low))
            whole[address - low:address - low + len(data)] = data
        size, at = row // len(region["arrays"]), region["first"] + (low - region["base"]) // row
        for lane, name in enumerate(region["arrays"]):
            values = [int.from_bytes(whole[k + lane * size:k + (lane + 1) * size], "little") for k in range(0, len(whole), row)]
            self.debugger.write(f"{name}[{at}]", *values)

    # the program
    def open(self, path: str | Path) -> Program:
        """Show the source of this ELF file; the memory stays as it is."""
        program = Program(path)
        for stop in list(self.stops.values()):
            self.remove_stop(stop["id"])
        self.program = program
        return self.program

    def differs(self) -> bool:
        """Whether the code in the memory is another than the shown program's."""
        try:
            return self.program is not None and any(self.read(low, high - low) != data[low - start:high - start] for start, data in self.program.segments
                                                    for low, high, _ in self.program.functions if start <= low and high <= start + len(data))
        except FpgaError:
            return True

    def load(self, path: str | Path | None = None) -> dict[str, Any]:
        """Write a program into the memory and restart the FPGA with it; the design stays held."""
        if path is not None:
            self.open(path)
        if self.program is None:
            raise FpgaError("choose a program (an ELF file) first")
        for start, data in self.program.segments:
            self._region(start, len(data))                  # refuse before anything is changed
        self.debugger.pause()
        for start, data in self.program.segments:
            self.write(start, data)
        return self.reset(keep=True)

    def reset(self, keep: bool = False) -> dict[str, Any]:
        """The FPGA as just loaded; ``keep``: with the memory as it is now. Held before the first instruction, if the design was held."""
        held = self.debugger.status()["stopped"]
        self.debugger.reset(*(name for region in self.memory for name in region["arrays"]) if keep else ())
        return self.step() if held else self.debugger.status()

    # breakpoints
    def _tell(self) -> None:
        with self._lock:
            pcs = {a for stop in self.stops.values() for a in stop["addresses"]} | {v for v in self.others.values() if isinstance(v, int)}
            guards = [v for v in self.others.values() if not isinstance(v, int)]
            self.debugger.ask("pcs " + " ".join(f"{a:x}" for a in sorted(pcs)))
            self.debugger.ask("guards " + " ".join(f"{kind} {low:x} {high:x}" for kind, low, high in guards))

    def add_stop(self, where: str = "", file: int | None = None, line: int | None = None) -> dict[str, Any]:
        """A breakpoint at a function, an address (0x1c4), ``monitor.c:80``, or a line of a file of the program."""
        program, where = self.program, where.strip()
        if file is None and ":" in where and program:
            name, _, number = where.rpartition(":")
            file = next((n for n, f in enumerate(program.files) if f["name"] == name or f["path"].endswith("/" + name)), None)
            if file is None or not number.strip().isdigit():
                raise FpgaError(f"{where}: no such place in the program")
            line = int(number)
        if file is not None:
            if program is None:
                raise FpgaError("choose a program first")
            line, addresses = program.addresses(file, int(line or 0))
            text = f"{program.files[file]['name']}:{line}"
        elif program and program.named(where) is not None:
            addresses, text = [program.named(where)], where
            file, line = (lambda p: (p["file"], p["line"]))(program.place(addresses[0]))
        else:
            try:
                addresses = [int(where, 0)]
            except ValueError:
                raise FpgaError(f"{where or 'nothing'}: no function, address or file:line of the program") from None
            text = f"{addresses[0]:#x}"
            if program:
                file, line = (lambda p: (p["file"], p["line"]))(program.place(addresses[0]))
        for stop in self.stops.values():
            if stop["addresses"] == addresses:
                return stop
        self._count += 1
        self.stops[self._count] = {"id": self._count, "addresses": addresses, "text": text, "file": file, "line": line}
        self._tell()
        return self.stops[self._count]

    def remove_stop(self, ident: int) -> None:
        if self.stops.pop(ident, None):
            self._tell()

    def set_other(self, key: Any, value: tuple[str, int, int] | int | None) -> None:
        """A breakpoint or watchpoint of GDB; None takes it away."""
        before = self.others.pop(key, None)
        if value is not None:
            self.others[key] = value
        try:
            self._tell()
        except FpgaError:
            self.others.pop(key, None)
            if before is not None:
                self.others[key] = before
            raise

    # going on; each of them gives the status at its end, or after `timeout` seconds that of a design that still runs
    def step(self, timeout: float = 5.0) -> dict[str, Any]:
        """One instruction."""
        self.debugger.ask("run step")
        return self.debugger.wait(timeout)

    def _to(self, address: int, timeout: float) -> dict[str, Any]:
        self.debugger.ask(f"run to {address:x}")
        return self.debugger.wait(timeout)

    def line(self, over: bool = False, timeout: float = 5.0) -> dict[str, Any]:
        """To the next line of the source; ``over``: a function that is called runs to its end."""
        if self.program is None or self.program.range(self.pc()) is None:
            return self.step(timeout)
        end, start = time.monotonic() + timeout, self.pc()
        home, low_high, sp = self.program.function(start), self.program.range(start), self.registers()[2]
        here = self.program.row(start)
        while True:
            self.debugger.ask(f"run step {low_high[0]:x} {low_high[1]:x}")
            status = self.debugger.wait(max(0.0, end - time.monotonic()))
            if not status["stopped"] or status["why"] != "step":
                return status
            regs = self.registers()
            pc, row = regs[32], self.program.row(regs[32])
            called = home and home[0] < regs[1] <= home[1] and regs[2] <= sp and (not home[0] <= pc < home[1] or pc == home[0])
            if called and (over or row is None):                    # also over what has no source
                deeper = regs[2]
                while True:                                         # the same function further in is not the end
                    status = self._to(regs[1], max(0.0, end - time.monotonic()))
                    if not status["stopped"] or status["why"] != "step" or self.registers()[2] >= deeper:
                        break
                if not status["stopped"] or status["why"] != "step":
                    return status
                pc = self.pc()
                row = self.program.row(pc)
            if row is None:
                return status
            if home and home[0] <= pc < home[1] and (not row.start or row.low != pc or (row.file, row.line) == (here.file, here.line)):
                low_high = self.program.range(pc)                   # in the middle of a statement, or another piece of the same line
                continue
            return status

    def out(self, timeout: float = 5.0) -> dict[str, Any]:
        """To where the function returns to."""
        stack = self.stack()
        if len(stack) < 2:
            raise FpgaError("nothing called this function, or its caller is not known")
        end = time.monotonic() + timeout
        while True:
            status = self._to(stack[1]["address"], max(0.0, end - time.monotonic()))
            if not status["stopped"] or status["why"] != "step" or self.registers()[2] >= stack[1]["sp"]:
                return status

    def pause(self, timeout: float = 1.0) -> dict[str, Any]:
        """Held where an instruction begins; where none begins any more (in reset, stopped by an error), at once."""
        status = self.debugger.status()
        if status["stopped"]:
            return status
        status = self.step(timeout)
        return status if status["stopped"] else self.debugger.pause()

    def stack(self) -> list[dict[str, Any]]:
        """[{address, sp, function, file, line}], the innermost first."""
        registers = self.registers()
        if self.program is None:
            return [{"address": registers[32], "sp": registers[2], "function": "", "file": None, "line": None}]
        frames = self.program.stack(registers[32], registers[:32], self.word)
        return [{**self.program.place(f["pc"] - (1 if n else 0)), "address": f["pc"], "sp": f["sp"]} for n, f in enumerate(frames)]
