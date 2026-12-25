"""Firmware variables read while the firmware runs, and written.

A ``Watch`` reads the chosen variables of a session at a steady rate and publishes them as telemetry channels, so the
Monitor plots them next to what the firmware prints. The memory comes through a link:

* ``RenodeLink``: Renode's External Control server. It is created in the running emulation when the first variable is
  watched, by a line typed into its monitor; the simulation is not held up.
* ``OpenOcdLink``: the Tcl port of a running OpenOCD. The chip must allow its memory to be read while it runs (Cortex-M does).

Both take the time of the computer for the points, as the lines that a firmware prints do.
"""

from __future__ import annotations

import math
import re
import socket
import threading
import time
from collections import deque
from concurrent.futures import Future, wait
from typing import Any, Callable, Protocol, Sequence

from .models import TelemetryPoint
from .variables import Variable, Variables

MOST_VARIABLES, MOST_POINTS = 32, 10_000                         # points per second: the store keeps them all
_STARTED = re.compile(r"\[INFO\]\s+(\S+): Machine started")
_TCL_PORT = re.compile(r"Listening on port (\d+) for tcl connections", re.IGNORECASE)


class LinkError(RuntimeError):
    """The memory could not be reached: the reason in words."""


class Link(Protocol):
    machine: str
    machines: list[str]

    def read(self, places: Sequence[tuple[int, int]]) -> list[bytes]: ...
    def write(self, address: int, data: bytes) -> None: ...
    def moment(self) -> tuple[bool, float | None]:
        """Whether the firmware runs, and the simulated time in seconds (None on a real chip)."""
    def close(self) -> None: ...


class RenodeLink:
    """``client``: an External Control client of the Renode adapter; its server belongs to this link."""

    def __init__(self, client: Any, machines: list[str], machine: str, big: bool = False):
        self.client, self.machines, self.order = client, machines, "big" if big else "little"
        client.sock.settimeout(10.0)
        self._seen: float | None = None
        for name in dict.fromkeys([machine] if machine else [*machines, "machine-0"]):
            try:
                client.machine(name)
                self.machine = name
                break
            except RuntimeError:
                continue
        else:
            raise LinkError(f"Renode has no machine {machine!r}" if machine else "Renode has no running machine yet: start it, or name the machine")

    def read(self, places: Sequence[tuple[int, int]]) -> list[bytes]:
        found = []
        for address, size in places:
            if size in (1, 2, 4) and address % size == 0:        # in one access, so that the firmware cannot change half of it
                found.append(self.client.bus_read(self.machine, address, size).to_bytes(size, self.order))
            else:
                found.append(self.client.bus_read_bytes(self.machine, address, size))
        return found

    def write(self, address: int, data: bytes) -> None:
        if len(data) in (1, 2, 4) and address % len(data) == 0:
            self.client.bus_write(self.machine, address, int.from_bytes(data, self.order), len(data))
        else:
            self.client.bus_write_bytes(self.machine, address, data)

    def moment(self) -> tuple[bool, float | None]:
        now = self.client.get_time_us() / 1e6
        moved, self._seen = now != self._seen, now
        return moved, now

    def close(self) -> None:
        self.client.close()


class OpenOcdLink:
    """The Tcl port: commands and answers end with the byte 0x1A."""

    def __init__(self, port: int, target: str = "", big: bool = False, host: str = "127.0.0.1", timeout: float = 5.0):
        self.order = "big" if big else "little"
        try:
            self.sock = socket.create_connection((host, port), timeout=timeout)
        except OSError as error:
            raise LinkError(f"no OpenOCD answers on Tcl port {port}: {error}") from error
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            self.machines = self.command("target names").split()
            self.machine = target or self.command("target current")
            if self.machine not in self.machines:
                raise LinkError(f"OpenOCD has no target {target!r}" if target else "OpenOCD has no target")
        except BaseException:
            self.close()
            raise

    def command(self, text: str) -> str:
        """The result of a Tcl command; LinkError with OpenOCD's words when it fails."""
        try:
            self.sock.sendall(f"list [catch {{{text}}} _embeddyn] $_embeddyn".encode() + b"\x1a")
            answer, latest = bytearray(), time.monotonic() + 20
            while not answer.endswith(b"\x1a"):
                if time.monotonic() > latest:                    # another port, which sends without an end
                    raise LinkError("what answers is not OpenOCD's Tcl port")
                if not (part := self.sock.recv(65536)):
                    raise LinkError("OpenOCD closed the connection")
                answer += part
        except OSError as error:
            raise LinkError(f"OpenOCD does not answer: {error}") from error
        code, _, result = answer[:-1].decode("utf-8", "replace").strip().partition(" ")
        result = result.strip()
        if result.startswith("{") and result.endswith("}"):
            result = result[1:-1]
        if code != "0":
            raise LinkError(f"OpenOCD: {result or 'the command failed'}")
        return result

    @staticmethod
    def _access(address: int, size: int) -> tuple[int, int]:
        width = next(w for w in (4, 2, 1) if address % w == 0 and size % w == 0)
        return width, size // width

    def read(self, places: Sequence[tuple[int, int]]) -> list[bytes]:
        if not places:
            return []
        how = [(address, *self._access(address, size)) for address, size in places]
        numbers = re.findall(r"0x[0-9a-fA-F]+", self.command("concat " + " ".join(f"[{self.machine} read_memory 0x{a:x} {8 * w} {n}]" for a, w, n in how)))
        if len(numbers) != sum(n for _, _, n in how):
            raise LinkError("OpenOCD did not return the memory that was asked for")
        found, rest = [], iter(numbers)
        for _, width, count in how:
            found.append(b"".join(int(next(rest), 16).to_bytes(width, self.order) for _ in range(count)))
        return found

    def write(self, address: int, data: bytes) -> None:
        width, count = self._access(address, len(data))
        numbers = " ".join(hex(int.from_bytes(data[i * width:(i + 1) * width], self.order)) for i in range(count))
        self.command(f"{self.machine} write_memory 0x{address:x} {8 * width} {{{numbers}}}")

    def moment(self) -> tuple[bool, float | None]:
        return self.command(f"{self.machine} curstate") != "halted", None

    def close(self) -> None:
        self.sock.close()


def tcl_port(lines: Sequence[str]) -> int | None:
    """The Tcl port that OpenOCD names in its log."""
    return next((int(m[1]) for line in reversed(lines) if (m := _TCL_PORT.search(line))), None)


def started_machines(lines: Sequence[str]) -> list[str]:
    """The machines that Renode's log says were started, in that order."""
    return list(dict.fromkeys(m[1] for line in lines if (m := _STARTED.search(line))))


class Watch:
    """Reads variables again and again until it is closed; ``publish`` takes the points and gives a Future."""

    def __init__(self, link: Link, symbols: Variables, publish: Callable[[list[TelemetryPoint]], Future], firmware: int | None = None):
        self.link, self.symbols, self.firmware = link, symbols, firmware
        self._publish, self._lock, self._wake = publish, threading.RLock(), threading.Event()
        self._items: list[Variable] = []
        self._latest: dict[str, tuple[float, Any]] = {}
        self._times: deque[tuple[float, float | None]] = deque(maxlen=4000)
        self._rate, self._running, self._closed, self.error = 20.0, True, False, ""
        self._waiting: list[TelemetryPoint] = []
        self._sent: Future | None = None
        self.same = self._same_program()
        self._thread = threading.Thread(target=self._run, name="variable-watch", daemon=True)
        self._thread.start()

    def _same_program(self) -> bool | None:
        """Whether the code in memory is that of the ELF file: another build has its variables elsewhere."""
        code = [(address, data) for address, data in self.symbols.code if data]
        if not code:
            return None
        try:
            return self.link.read([(address, len(data)) for address, data in code]) == [data for _, data in code]
        except (RuntimeError, OSError):
            return None

    # -- what is watched ------------------------------------------------------------------------------------------
    def choose(self, names: Sequence[str], rate: float) -> None:
        names = list(dict.fromkeys(str(n) for n in names))
        if len(names) > MOST_VARIABLES:
            raise ValueError(f"at most {MOST_VARIABLES} variables are watched at a time")
        if not 0.1 <= rate <= 1000:
            raise ValueError("the rate is 0.1 to 1000 readings per second")
        if rate * len(names) > MOST_POINTS:
            raise ValueError(f"{len(names)} variables {rate:g} times a second are more than {MOST_POINTS} points a second: choose fewer, or a lower rate")
        items = [self._leaf(name) for name in names]
        with self._lock:
            self._items, self._rate, self.error = items, rate, ""
            self._times.clear()
        self._wake.set()

    def _leaf(self, name: str) -> Variable:
        one = self.symbols.resolve(name)
        if not one.leaf:
            raise ValueError(f"{one.name} is a {one.kind}: choose what is inside ({one.name}{'.' if one.kind == 'struct' else '['}…)")
        return one

    def write(self, name: str, value: Any) -> dict[str, Any]:
        """Writes a variable and reads it again: the firmware may have changed it already."""
        one = self._leaf(name)
        if not one.writable:
            raise ValueError(f"{one.name} is a constant")
        with self._lock:
            before = self.link.read([(one.address, one.size)])[0] if one.bits else b""
            self.link.write(one.address, one.encode(value, before))
            now = one.decode(self.link.read([(one.address, one.size)])[0])
            if one in self._items:
                self._latest[one.name] = (time.time(), now)
                self._waiting.append(self._point(one, time.time(), now))
        return {"variable": one.name, "value": _json(now), "text": one.text(now)}

    @staticmethod
    def _point(one: Variable, moment: float, value: Any) -> TelemetryPoint:
        logic = one.kind == "bool" or (one.bits is not None and one.bits[1] == 1)
        return TelemetryPoint(moment, one.name, value, "logic" if logic else "analog")

    # -- reading --------------------------------------------------------------------------------------------------
    def _run(self) -> None:
        due = sent = time.monotonic()
        while not self._closed:
            with self._lock:
                items, period = self._items, 1 / self._rate
            if not items or self.error:
                self._send()
                self._wake.wait(0.2)
                self._wake.clear()
                due = time.monotonic()
                continue
            try:
                self._sample(items)
            except (RuntimeError, OSError, ValueError) as error:
                self.error = str(error) or type(error).__name__
                continue
            if time.monotonic() - sent > 0.1:
                self._send()
                sent = time.monotonic()
            due += period
            if (left := due - time.monotonic()) > 0:
                self._wake.wait(left)
                if self._wake.is_set():                          # another choice: at once
                    self._wake.clear()
                    due = time.monotonic()
            elif left < -1:                                      # it cannot keep up: no burst afterwards
                due = time.monotonic()
        for _ in range(2):                                       # what is on its way, then the last points
            if self._sent is not None:
                wait([self._sent], timeout=5)
            self._send()
        if self._sent is not None:
            wait([self._sent], timeout=5)

    def _sample(self, items: list[Variable]) -> None:
        with self._lock:
            if items is not self._items:
                return
            running, simulated = self.link.moment()
            before = time.time()
            data = self.link.read([(one.address, one.size) for one in items])
            moment = (before + time.time()) / 2
            for one, raw in zip(items, data):
                value = one.decode(raw)
                still = not running and one.name in self._latest # a firmware that stands still adds no points
                if not still and (not isinstance(value, float) or math.isfinite(value)):
                    self._waiting.append(self._point(one, moment, value))
                self._latest[one.name] = (moment, value)
            self._running = running
            if running:
                self._times.append((moment, simulated))
            else:
                self._times.clear()

    def _send(self) -> None:
        """Hands the points on; while the store is still busy with the last ones they wait."""
        if self._sent is not None and self._sent.done():
            if (error := self._sent.exception()) is not None:
                self.error = f"the points cannot be stored: {error}"
            self._sent = None
        if self._sent is None:
            with self._lock:
                points, self._waiting = self._waiting, []
            if points:
                self._sent = self._publish(points)

    def status(self) -> dict[str, Any]:
        with self._lock:
            times = [t for t in self._times if t[0] > time.time() - 3]
            found: dict[str, Any] = {
                "connected": not self._closed, "error": self.error, "running": self._running, "rate": self._rate, "same_program": self.same,
                "machine": self.link.machine, "machines": self.link.machines, "firmware_asset_id": self.firmware, "real": None, "gap": None, "speed": None,
                "variables": [{**one.as_dict(), "value": None, "text": ""} for one in self._items]}
            for one, row in zip(self._items, found["variables"]):
                if one.name in self._latest:
                    value = self._latest[one.name][1]
                    row.update(value=_json(value), text=one.text(value))
        if len(times) > 1 and times[-1][0] > times[0][0]:
            span = times[-1][0] - times[0][0]
            found["real"] = (len(times) - 1) / span
            found["gap"] = max(b[0] - a[0] for a, b in zip(times, times[1:]))
            if times[0][1] is not None and times[-1][1] is not None:
                found["speed"] = (times[-1][1] - times[0][1]) / span
        return found

    def close(self) -> None:
        self._closed = True
        self._wake.set()
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=12)
        self.link.close()


def _json(value: Any) -> Any:
    """JSON has no infinity and no NaN; integers beyond 53 bits lose digits in a page."""
    if isinstance(value, float) and not abs(value) < float("inf"):
        return None
    return str(value) if isinstance(value, int) and abs(value) > 2**53 else value
