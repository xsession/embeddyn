"""What a real Cortex-M chip does while it runs, through OpenOCD: the same picture that Renode's counts give
(codeheat.py, coderuntime.py), from the trace unit of the chip.

Two ways, neither of which stops the core:

* **SWO**: the chip sends every entry and return of an interrupt with its time in clock cycles, a sample of the program
  counter some thousand times a second, whether it sleeps, and, with an operating system, every change of the task. It
  needs the SWO pin wired to the probe and a Cortex-M3 or later.
* **polling**: OpenOCD reads the chip's program counter sample register as fast as the probe can. No time of interrupts.

Nothing is flashed, reset or halted. The registers of the trace unit are put back at the end."""
from __future__ import annotations

import socket
import threading
import time
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Iterator

from .codeheat import CodeMap, Meter, code_map
from .watch import LinkError, OpenOcdLink

CPUID, VTOR, DEMCR = 0xE000ED00, 0xE000ED08, 0xE000EDFC
DWT_CTRL, DWT_CYCCNT, DWT_PCSR, DWT_COMP = 0xE0001000, 0xE0001004, 0xE000101C, 0xE0001020
ITM_TER, ITM_TCR, ITM_LAR = 0xE0000E00, 0xE0000E80, 0xE0000FB0
TRCENA = 1 << 24
CORES = {0xC20: "cortex-m0", 0xC60: "cortex-m0+", 0xC23: "cortex-m3", 0xC24: "cortex-m4", 0xC27: "cortex-m7", 0xD20: "cortex-m23", 0xD21: "cortex-m33", 0xD22: "cortex-m55"}
WITH_SWO = ("cortex-m3", "cortex-m4", "cortex-m7")                # Armv8-M has other comparators and another trace unit
TASK_VARIABLES = {"pxCurrentTCB": 0, "pxCurrentTCBs": 0, "_tx_thread_current_ptr": 0, "_kernel": 8, "OSTCBCurPtr": 0, "OSTCBCur": 0}
SYNC_EVERY = 1 << 24                                             # cycles between two synchronisations, the shortest choice
EVENTS = 60000


class Decoder:
    """The packets of the ITM and DWT (Armv7-M Architecture Reference Manual, appendix D4) as events
    ``(cycles, kind, value)``: ``enter``, ``exit``, ``return`` of an exception, ``pc``, ``sleep``, ``data`` (comparator,
    value), ``lost``. The time of an event comes after it in the stream."""

    def __init__(self) -> None:
        self.cycles = 0
        self._rest = bytearray()
        self._waiting: list[tuple[str, Any]] = []
        self._in_step = False

    def feed(self, data: bytes) -> Iterator[tuple[int, str, Any]]:
        self._rest += data
        at, raw = 0, self._rest
        while at < len(raw):
            head = raw[at]
            if head == 0:                                        # synchronisation: at least 47 zeros and a one
                end = at
                while end < len(raw) and raw[end] == 0:
                    end += 1
                if end == len(raw):
                    break
                if end - at >= 5 and raw[end] == 0x80:
                    self._in_step = True
                    end += 1
                at = end
                continue
            if not self._in_step:
                at += 1
                continue
            size = self._size(raw, at)
            if size is None:
                break
            yield from self._packet(head, bytes(raw[at + 1:at + size]))
            at += size
        del raw[:at]

    @staticmethod
    def _size(raw: bytearray, at: int) -> int | None:
        head = raw[at]
        if head & 3:
            size = 1 + (1, 2, 4)[(head & 3) - 1]
            return size if at + size <= len(raw) else None
        if not head & 0x80:
            return 1
        for n in range(1, 6):                                    # each byte says whether another one follows
            if at + n >= len(raw):
                return None
            if not raw[at + n] & 0x80:
                return n + 1
        return 6

    def _packet(self, head: int, body: bytes) -> Iterator[tuple[int, str, Any]]:
        if head & 3:
            if not head & 4:
                return                                           # what the program prints
            which = head >> 3
            if which == 1 and len(body) == 2:
                what = {1: "enter", 2: "exit", 3: "return"}.get(body[1] >> 4 & 3)
                if what:
                    self._waiting.append((what, body[0] | (body[1] & 1) << 8))
            elif which == 2:
                self._waiting.append(("pc", int.from_bytes(body, "little")) if len(body) == 4 else ("sleep", None))
            elif which >= 16 and which < 24:
                self._waiting.append(("data", (which >> 1 & 3, int.from_bytes(body, "little"))))
            return
        if head == 0x70:
            self._waiting.append(("lost", None))
            return
        if head & 0x0F:
            return                                               # global time and extensions
        if head & 0xC0 == 0xC0:
            for n, byte in enumerate(body):
                self.cycles += (byte & 0x7F) << 7 * n
        else:
            self.cycles += head >> 4 & 7
        for what, value in self._waiting:
            yield self.cycles, what, value
        self._waiting.clear()


class Record:
    """The events as the call tree, counts and moments that the Lab's pages read. It is a flat tree: the chip says where
    it is and which interrupt it serves, but not who called whom."""

    def __init__(self, code: CodeMap, model: str, clock: float, vectors: list[int], files: list[str], name: str = "chip") -> None:
        self.code, self.model, self.clock, self.vectors, self.files, self.name = code, model, clock, vectors, files, name
        self.lock = threading.Lock()
        self.way, self.lost, self.tasks, self.task_variable = "", 0, {}, ""
        self.clear()

    def clear(self) -> None:
        with self.lock:
            self.start: float | None = None                      # ns
            self.now = 0.0
            self.pcs: dict[int, int] = defaultdict(int)
            self.awake = self.asleep = 0
            self.nodes: list[list[int]] = []                     # as CodeHeat.cs writes them, and the moments of the first and the latest entry
            self.places: dict[tuple[int, int, int], int] = {}
            self.moments: deque[tuple[int, int]] = deque(maxlen=EVENTS)
            self.changes: deque[tuple[int, int]] = deque(maxlen=EVENTS)
            self.history: list[list[float]] = []
            self._window = [0.0, 0, 0]
            self._changed: int | None = None
            self._active: list[int] = []
            self._task = 0
            self._root = self._place(-1, 1, 0)
            self._counts = [0, 0]

    def _place(self, parent: int, kind: int, address: int) -> int:
        key = (parent, kind, address)
        if key not in self.places:
            self.places[key] = len(self.nodes)
            self.nodes.append([parent, kind, address, 0, 0, 0, 0, 0, 0, 0])
        return self.places[key]

    def _function(self, address: int) -> int:
        at = self.code.function(address)
        return self.code.functions[at]["address"] if at is not None else address & ~0xFF

    def _handler(self, number: int) -> int:
        address = self.vectors[number] & ~1 if number < len(self.vectors) else 0
        # handlers that share one function, such as the default one, stay apart by their number
        return self._place(self._place(-1, 2, 0), 0, self._function(address) if address else number)

    def _to(self, time_: float, node: int) -> None:
        self.moments.append((round(time_), node))
        root = node
        while root >= 0 and self.nodes[root][0] >= 0 and self.nodes[self.nodes[root][0]][1] != 2:
            root = self.nodes[root][0]
        if root != self._changed:
            self._counts[1] += 1
            self.changes.append((round(time_), root))
            self._changed = root
        self._counts[0] += 1

    def event(self, time_: float, what: str, value: Any) -> None:
        """One event at a time in ns."""
        with self.lock:
            if self.start is None:
                self.start = self._window[0] = time_
            self.now = max(self.now, time_)
            if what == "enter":
                node = self._handler(value)
                row = self.nodes[node]
                if row[4]:
                    apart = round(time_ - row[9])
                    row[6], row[7] = min(row[6] or apart, apart), max(row[7], apart)
                else:
                    row[8] = round(time_)
                row[4] += 1
                row[9] = round(time_)
                self._active.append(value)
                self._to(time_, node)
            elif what == "exit":
                if value in self._active:
                    row = self.nodes[self._handler(value)]
                    row[5] = max(row[5], round(time_ - row[9]))
                    del self._active[self._active.index(value):]
            elif what == "return":
                if value == 0:
                    self._active.clear()
                elif value not in self._active:
                    self._active = [value]
                self._to(time_, self._handler(value) if value else self._root)
            elif what == "pc":
                self.awake += 1
                self.pcs[value & ~1] += 1
                function = self._function(value & ~1)
                if self._active:
                    base = self._handler(self._active[-1])
                elif self.way == "polling" and function in self._handlers():
                    base = self._place(self._place(-1, 2, 0), 0, function)
                else:
                    base = self._root
                node = base if self.nodes[base][1] == 0 and self.nodes[base][2] == function else self._place(base, 0, function)
                self.nodes[node][3] += 1
                self._to(time_, node)
            elif what == "sleep":
                self.asleep += 1
                if not self._active:
                    self._to(time_, -1)
            elif what == "data":
                self._task = value[1]
                self._root = self._place(-1, 1, self._task)
            elif what == "lost":
                self.lost += 1
                self._active.clear()
            if time_ - self._window[0] >= 50e6:
                awake, asleep = self.awake - self._window[1], self.asleep - self._window[2]
                if awake + asleep:
                    self.history.append([time_ / 1e9, awake / (awake + asleep)])
                self._window = [time_, self.awake, self.asleep]
                if len(self.history) > 1200:
                    self.history = self.history[::2]

    def _handlers(self) -> set[int]:
        return {self._function(address & ~1) for address in self.vectors[2:] if address}

    def counts(self) -> dict[str, Any]:
        with self.lock:
            start = self.start or 0.0
            return {"version": 2, "skipped": [], "cores": [{
                "machine": self.name, "name": self.model, "model": self.model, "architecture": "arm-m", "mips": self.clock / 1e6, "unit": "samples", "way": self.way, "lost": self.lost,
                "start_us": start / 1000, "now_us": self.now / 1000, "instructions": self.awake, "asleep": self.asleep, "files": self.files,
                "blocks": [[address, 1, count] for address, count in self.pcs.items()], "edges": [], "history": [], "load_history": list(self.history),
                "interrupts": [[row[2], row[4]] for row in self.nodes if row[1] == 0 and row[4] and row[0] >= 0 and self.nodes[row[0]][1] == 2],
                "nodes": [list(row) for row in self.nodes], "loops": [], "task_variable": self.task_variable, "tasks": [[k, v] for k, v in self.tasks.items()],
                "memory_state": "off", "memory": [], "devices": []}]}

    def times(self) -> dict[str, Any]:
        with self.lock:
            return {"cores": [{"now_ns": round(self.now), "moments_lost": self._counts[0] > EVENTS, "changes_lost": self._counts[1] > EVENTS,
                               "moments": [list(m) for m in self.moments], "changes": [list(c) for c in self.changes]}]}


class ChipTrace:
    """A recording of the chip behind a running OpenOCD. Read like a :class:`~embeddyn.local.codeheat.Meter`."""

    def __init__(self, port: int, firmware: str | Path, name: str = "chip", swo: bool = True) -> None:
        self.error, self.note = "", ""
        self._before: dict[int, int] = {}                        # registers that the recording changed
        self._stop = threading.Event()
        self._link = OpenOcdLink(port)
        try:
            self._prepare(firmware, name)
        except BaseException:
            self._restore()
            raise
        self._thread = threading.Thread(target=self._run, args=(swo and self.record.model in WITH_SWO,), name="chip-trace", daemon=True)
        self._thread.start()

    # -- the registers ----------------------------------------------------------------------------------------------
    def _get(self, address: int, count: int = 1) -> list[int]:
        return [int(x, 16) for x in self._link.command(f"{self._link.machine} read_memory 0x{address:x} 32 {count}").split()]

    def _set(self, address: int, value: int) -> None:
        self._link.command(f"{self._link.machine} write_memory 0x{address:x} 32 0x{value & 0xFFFFFFFF:x}")

    def _change(self, address: int, value: int) -> None:
        """Written until the end of the recording."""
        self._before.setdefault(address, self._get(address)[0])
        self._set(address, value)

    def _prepare(self, firmware: str | Path, name: str) -> None:
        if not self._link.moment()[0]:
            raise LinkError("the chip is halted: let it run first, a trace shows a running program")
        model = CORES.get(self._get(CPUID)[0] >> 4 & 0xFFF)
        if model is None:
            raise LinkError("only Cortex-M cores can be traced this way")
        code = code_map([str(firmware)], "arm-m") if firmware else code_map([], "arm-m")
        self._same_program(code)
        vtor = self._get(VTOR)[0]
        vectors = self._get(vtor, 16)
        more = min((address & ~1 for address in vectors[1:] if address), default=0) - vtor       # the table ends where the code begins, at the latest
        if 64 < more:
            vectors = self._get(vtor, min(more // 4, 256))
        self._change(DEMCR, self._get(DEMCR)[0] | TRCENA)
        clock = self._clock() if model != "cortex-m0+" and model != "cortex-m0" else 0.0
        self.record = Record(code, model, clock, vectors, [str(firmware)] if firmware else [], name)

    def _same_program(self, code: CodeMap) -> None:
        """The names of another build would be wrong: the code on the chip must be that of the file."""
        for base, data in code.sections:
            for at in sorted({0, len(data) // 2 & ~3, max(0, len(data) - 64) & ~3}):
                want = data[at:at + 64]
                want = want[:len(want) & ~3]
                if want and self._link.read([(base + at, len(want))])[0] != want:
                    raise LinkError("the program on the chip is not the one of this file: flash it, or choose the file that is on the chip")

    def _clock(self) -> float:
        """The clock of the core: its cycle counter against the time here."""
        self._change(DWT_CTRL, self._get(DWT_CTRL)[0] | 1)
        def pair() -> tuple[float, int]:
            best = None
            for _ in range(5):
                before = time.perf_counter()
                value = self._get(DWT_CYCCNT)[0]
                after = time.perf_counter()
                if best is None or after - before < best[0]:
                    best = (after - before, (before + after) / 2, value)
            return best[1], best[2]
        t0, c0 = pair()
        time.sleep(0.4)
        t1, c1 = pair()
        return ((c1 - c0) & 0xFFFFFFFF) / (t1 - t0)

    # -- the recording ----------------------------------------------------------------------------------------------
    def _run(self, swo: bool) -> None:
        try:
            if not (swo and self._swo()) and not self._stop.is_set():
                self._poll()
        except (LinkError, OSError, ValueError) as error:
            if not self._stop.is_set():
                self.error = str(error)
        finally:
            self._restore()

    def _swo(self) -> bool:
        """Records until the end; False when nothing arrives."""
        names = self._link.command("tpiu names").split()
        if not names:
            self.note = "This OpenOCD configuration has no trace output (tpiu)."
            return False
        if self.record.clock < 100e3:
            self.note = "The core's clock does not run."
            return False
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        tpiu, stream = names[0], None
        self._watch_tasks()
        try:
            self._link.command(f"{tpiu} configure -protocol uart -traceclk {round(self.record.clock)} -pin-freq {min(2000000, round(self.record.clock) // 2)} -output :{port}")
            self._link.command(f"{tpiu} enable")
            stream = socket.create_connection(("127.0.0.1", port), timeout=2)
            stream.settimeout(0.25)
            self._set(ITM_LAR, 0xC5ACCE55)
            self._change(ITM_TCR, 1 << 16 | 0b1111)              # with the time, synchronisation and the DWT's packets
            self._change(DWT_CTRL, self._sampling())
            if not self._before[DWT_CTRL] & 1:                   # the program does not use the cycle counter
                self._set(DWT_CYCCNT, SYNC_EVERY - 1000)         # the next synchronisation comes at once
            decoder, record = Decoder(), self.record
            record.way = "SWO"
            begun, seen, came = time.monotonic(), False, False
            patience = 3 + SYNC_EVERY / record.clock             # seconds: a slow core synchronises rarely
            while not self._stop.is_set():
                try:
                    data = stream.recv(65536)
                except TimeoutError:
                    data = None
                if data == b"":
                    raise LinkError("OpenOCD closed the trace")
                came = came or bool(data)
                for cycles, what, value in decoder.feed(data or b""):
                    seen = True
                    if what == "data":
                        if value[0] != self._comparator:
                            continue
                        self._meet(value[1])
                    record.event(cycles * 1e9 / record.clock, what, value)
                if not seen and time.monotonic() - begun > (patience if came else 3):
                    self.note = "What came over SWO is no trace: is its speed right? The program counter is polled instead." if came else "Nothing came over SWO: is the pin wired to the probe, and does the program leave it alone? The program counter is polled instead."
                    record.way = ""
                    record.clear()
                    return False
            return True
        except LinkError as error:
            if self._stop.is_set() or self.record.way and self.record.start is not None:
                raise
            self.note = f"No trace over SWO ({error}). The program counter is polled instead."
            return False
        finally:
            if stream is not None:
                stream.close()
            try:
                self._link.command(f"{tpiu} disable")
            except (LinkError, OSError):
                pass

    def _sampling(self) -> int:
        """DWT_CTRL: interrupts, and up to 5000 samples of the program counter a second (some 40 of the 200 kB/s)."""
        every = max(1, min(16, round(self.record.clock / 1024 / 5000 + 0.49)))
        return 1 | (every - 1) << 1 | 1 << 9 | 1 << 10 | 1 << 12 | 1 << 16

    _comparator = -1

    def _watch_tasks(self) -> None:
        """A comparator of the DWT reports every value written to the variable that points at the running task."""
        from .coderuntime import code_objects
        found = {name: address for address, _, name, _ in code_objects(self.record.code)}
        for name, offset in TASK_VARIABLES.items():
            if name in found:
                break
        else:
            return
        for n in range((self._get(DWT_CTRL)[0] >> 28) - 1, -1, -1):
            at = DWT_COMP + 16 * n
            if self._get(at + 8)[0] & 0xF == 0:                  # else a debugger uses it
                self._change(at, found[name] + offset)
                self._change(at + 4, 0)
                self._change(at + 8, 0x80D)
                self._comparator = n
                self.record.task_variable = name
                now = self._get(found[name] + offset)[0]
                if now:
                    self._meet(now)
                    self.record.event(0.0, "data", (n, now))
                    self.record.start = None
                return
        self.note = "A debugger uses all comparators of the chip: the tasks are not told apart."

    def _meet(self, task: int) -> None:
        if task and task not in self.record.tasks:
            try:
                self.record.tasks[task] = self._link.read([(task, 256)])[0].hex()
            except LinkError:
                self.record.tasks[task] = ""

    def _poll(self) -> None:
        if self._get(DWT_PCSR)[0] == 0:
            raise LinkError("this chip cannot tell its program counter while it runs, and nothing came over SWO")
        record, begun = self.record, time.perf_counter()
        record.way = "polling"
        ask = f"set r {{}}; for {{set i 0}} {{$i < 50}} {{incr i}} {{lappend r [{self._link.machine} read_memory 0x{DWT_PCSR:x} 32 1]}}; set r"
        while not self._stop.is_set():
            before = time.perf_counter()
            values = [int(x, 16) for x in self._link.command(ask).split()]
            each = (time.perf_counter() - before) / len(values)
            for i, value in enumerate(values):
                when = (before - begun + (i + 0.5) * each) * 1e9
                record.event(when, *(("sleep", None) if value == 0xFFFFFFFF else ("pc", value)))
            if not self._link.moment()[0]:
                raise LinkError("the chip was halted")

    def _restore(self) -> None:
        try:
            for address, value in reversed(self._before.items()):
                self._set(address, value)
        except (LinkError, OSError):
            pass                                                 # OpenOCD or the chip is gone
        self._link.close()

    # -- like a Meter -----------------------------------------------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def read(self, what: str = "") -> dict[str, Any] | None:
        if self.record.start is None:
            return None
        return self.record.times() if what == ".time" else self.record.counts()

    def ask(self, what: str, timeout: float = 2.0) -> bool:
        if what == "clear" and self.running:
            self.record.clear()
        return self.running

    def keep(self) -> Meter:
        import json
        kept = Meter()
        for suffix, data in (("", self.record.counts()), (".time", self.record.times())):
            kept.path.with_name(kept.path.name + suffix).write_text(json.dumps(data), encoding="utf-8")
        return kept

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(8)
