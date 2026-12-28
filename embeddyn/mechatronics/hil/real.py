"""Real hardware as a part of a run: a board, a sensor, a motor's drive beside the emulated and simulated ones.

* :class:`RealBoard`   any board that prints and reads lines ``name=value``, over a serial port or the network (sketch.py writes such a firmware),
* :class:`RealChip`    a microcontroller on a debug probe: variables of its firmware, read and written while it runs,
* :class:`RealSerial`  a serial port as a UART line of the project: the bytes of a real device to the emulated firmware and back,
* :class:`RealCan`     a CAN adapter as a CAN bus of the project.

**Time.** Hardware cannot wait. A run with such a part keeps to the clock on the wall (``pace``). When it is too slow for that, the hardware
gets the safe values and the run goes on.

**Safety.** The run begins disarmed: the hardware is read, and gets nothing but the safe values. ``arm`` lets the run drive it, for this run
only. Every number is held in its range, and its change in its slew. The safe values go out when the run ends, halts, falls behind the
clock, when the hardware falls silent, and when it reports ``stop`` other than 0. None of this replaces an emergency stop in the wiring, and a
board should have a time limit of its own for commands (the sketch has one).
"""
from __future__ import annotations

import threading
import time
from collections import deque
from typing import Any, Mapping

from ..adapters.engine import Engine
from . import names
from .names import NamesError
from .safety import HilSafetyController, HilSafetyPolicy, OutputLimit, SafetyState
from .wires import WireError, connect

STOP = "stop"                                            # what hardware calls its emergency stop
HALTED = 0.5                                             # s without a step: the run is paused, or stuck


def _yes(value: Any) -> bool:
    return str(value).strip().lower() in ("on", "yes", "true", "1", "1.0", "at once")


def _seconds(value: Any, what: str, least: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{what} is a number of seconds, not {value!r}") from None
    if not number >= least:
        raise ValueError(f"{what} is at least {least:g} s")
    return number


class Real(Engine):
    """What all of them share: the clock, the safety, the state that the Hardware workspace shows."""
    kind = ""
    outputs = ("link",)                                  # what every real part has, before its own names are known

    def __init__(self, gives: str = "", takes: str = "", arm: str = "by hand", pace: str = "on", late: float = 0.25, silent: float = 1.0,
                 when_lost: str = "stop") -> None:
        self.given, self.taken = names.gives(gives), names.takes(takes)
        self.at_once, self.pace = _yes(arm), _yes(pace)
        self.late, self.silent = _seconds(late, "late", 0.001), _seconds(silent, "silent", 0.05)
        if when_lost not in ("stop", "hold"):
            raise ValueError("when_lost is stop (end the run) or hold (go on with the last values)")
        self.when_lost = when_lost
        self.values: dict[str, float] = {}
        self.log: deque[tuple[float, str]] = deque(maxlen=200)
        self.asked: dict[str, float] = {}
        self.sending: dict[str, float] = {}
        self.link = False
        self.lost = ""
        self.was_armed = False
        self.rate = 1.0                                  # simulated seconds in a second, of late
        self._lock = threading.RLock()
        self._ends = threading.Event()
        self._guard: threading.Thread | None = None
        self._origin: tuple[float, float] | None = None  # (clock, simulated time) that belong together
        self._marks: deque[tuple[float, float]] = deque(maxlen=400)
        self._stepped = 0.0
        self._began = time.monotonic()
        self.safety: HilSafetyController | None = None

    @classmethod
    def port_names(cls, settings: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        given, taken = names.gives(str(settings.get("gives") or "")), names.takes(str(settings.get("takes") or ""))
        return tuple(t.name for t in taken), (*(g.name for g in given if g.name != "link"), "link")

    @classmethod
    def port_units(cls, settings: Mapping[str, Any]) -> Mapping[str, str]:
        return {r.name: r.unit for r in (*names.gives(str(settings.get("gives") or "")), *names.takes(str(settings.get("takes") or "")))}

    # -- what each kind does --------------------------------------------------------------------------------------------------
    def _open(self) -> None: raise NotImplementedError                       # noqa: E704
    def _shut(self) -> None: raise NotImplementedError                       # noqa: E704

    def _hear(self) -> bool:
        """Take in what came; whether the hardware is there."""
        raise NotImplementedError

    def _speak(self, values: dict[str, float], at_once: bool) -> None:
        """Numbers to the hardware, already within their limits."""

    # -- run ------------------------------------------------------------------------------------------------------------------
    def note(self, text: str) -> None:
        self.log.append((time.monotonic() - self._began, text))

    def start(self, values: Mapping[str, float]) -> None:
        open_ended = [t.name for t in self.taken if not t.ready]
        if open_ended:
            raise NamesError(f"say in which range {', '.join(open_ended)} may be, as in {open_ended[0]} 0..100 safe 0: a real machine follows it")
        self._open()
        self.link = True
        limits = {t.name: OutputLimit(t.low, t.high, t.safe, t.slew) for t in self.taken}
        policy = HilSafetyPolicy(watchdog_timeout_seconds=HALTED, require_arm_token=False, emergency_stop_input=STOP, outputs=limits)
        self.safety = HilSafetyController(policy, self._stage)
        self._flush(at_once=True)
        self.note("connected. Disarmed: the hardware gets " + (self._safe_text() if self.taken else "nothing"))
        self._guard = threading.Thread(target=self._watch, name="hardware-guard", daemon=True)
        self._guard.start()
        self._await_first()
        if self.at_once:
            self.arm()

    def _await_first(self) -> None:
        """Until the hardware has said something about each number."""

    def _safe_text(self) -> str:
        return "the safe values: " + ", ".join(f"{t.name} {t.safe:g}" for t in self.taken)

    def _stage(self, name: str, value: float) -> None:
        self.sending[name] = value

    def _flush(self, at_once: bool = False) -> None:
        if self.sending and not self.lost:
            try:
                self._speak(dict(self.sending), at_once)
            except (WireError, OSError, RuntimeError) as error:
                self._lose(str(error))

    def _lose(self, why: str) -> None:
        if not self.lost:
            self.lost, self.link = why, False
            self.note(why)
            if self.safety is not None and self.safety.state == SafetyState.ARMED:
                self.safety.trip(why)

    @property
    def armed(self) -> bool:
        return self.safety is not None and self.safety.state == SafetyState.ARMED

    def arm(self) -> None:
        with self._lock:
            if self.safety is None or self._ends.is_set():
                raise WireError("the run has ended")
            if self.lost:
                raise WireError(self.lost)
            if self.values.get(STOP):
                raise WireError("the hardware reports its emergency stop")
            if self.armed:
                return
            self._origin = None                          # what was late before does not count
            self._stepped = time.monotonic()
            self.was_armed = True
            self.safety.arm()
            self.safety.last_update = time.monotonic()
            self.note("armed: the run drives the hardware")

    def disarm(self, why: str = "disarmed by hand") -> None:
        with self._lock:
            if self.safety is not None and self.safety.state != SafetyState.SHUTDOWN:
                was = self.armed
                self.safety.disarm(why)
                self._flush(at_once=True)
                if was:
                    self.note(why)

    def _trip(self, why: str) -> None:
        with self._lock:
            if self.armed:
                self.safety.trip(why)
                self._flush(at_once=True)
                self.note(f"stopped: {why}")

    def _watch(self) -> None:
        """Beside the run: a run that halts cannot notice it itself."""
        while not self._ends.wait(0.02):
            with self._lock:
                self._listen()
                if self.values.get(STOP):
                    self._trip("the hardware reports its emergency stop")
                if self.armed and time.monotonic() - self._stepped > HALTED:
                    self._trip("the run halted")
                self._flush()                            # again and again: a board gives up when it hears nothing

    def _listen(self) -> None:
        if self.lost:
            return
        try:
            there = self._hear()
        except (WireError, OSError, RuntimeError, ValueError) as error:
            self._lose(str(error))
            return
        if there != self.link:
            self.link = there
            self.note("heard again" if there else f"silent for more than {self.silent:g} s")
            if not there:
                self._trip("the hardware fell silent")

    def _keep_time(self, now: float, until: float) -> None:
        clock = time.monotonic()
        if self._origin is None:
            self._origin = (clock, now)
        target = self._origin[0] + until - self._origin[1]
        if clock < target:
            if self.pace:
                time.sleep(target - clock)
        elif clock - target > self.late:
            behind, self._origin = clock - target, (clock, until)
            if self.armed and self.pace:
                self._trip(f"the run fell {behind:.2f} s behind the clock (it manages {self.rate:.0%} of real time)")
        clock = time.monotonic()
        self._marks.append((clock, until))
        while len(self._marks) > 2 and clock - self._marks[0][0] > 2:
            self._marks.popleft()
        if clock - self._marks[0][0] > 0.05:
            self.rate = (until - self._marks[0][1]) / (clock - self._marks[0][0])

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        self._stepped = time.monotonic()
        self._keep_time(now, until)
        with self._lock:
            self._stepped = time.monotonic()
            self._listen()
            if (self.lost or not self.link) and self.when_lost == "stop":
                raise WireError(self.lost or f"the hardware said nothing for {self.silent:g} s")
            self.asked = {t.name: float(values.get(t.name, t.safe)) for t in self.taken}
            if self.armed and not self.lost:
                self.safety.heartbeat()
                self.safety.write_outputs(self.asked)
                self._flush()
            return {**{g.name: self.values.get(g.name, 0.0) for g in self.given}, "link": float(self.link and not self.lost)}

    def stop(self) -> None:
        self._ends.set()
        if self._guard is not None and self._guard is not threading.current_thread():
            self._guard.join(1.0)
        with self._lock:
            if self.safety is not None and self.safety.state != SafetyState.SHUTDOWN:
                self.safety.shutdown("the run ended")
                self._flush(at_once=True)
                self.note("the run ended" + (f": {self._safe_text()}" if self.taken else ""))
            self.link = False
        self._shut()

    # -- for the Hardware workspace ---------------------------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        with self._lock:
            state = self.safety.state.value if self.safety is not None else "closed"
            why = self.lost or (self.safety.events[-1].reason if self.safety is not None and state == "tripped" else "")
            return {"kind": self.kind, "state": state, "why": why, "link": self.link, "rate": round(self.rate, 3),
                    "gives": {g.name: self.values.get(g.name) for g in self.given},
                    "takes": {t.name: {"asked": self.asked.get(t.name), "sent": self.sending.get(t.name)} for t in self.taken},
                    "log": [[round(t, 2), text] for t, text in list(self.log)[-40:]], **self._more()}

    def _more(self) -> dict[str, Any]:
        return {}


class RealBoard(Real):
    """A board that prints lines such as speed=12.5 and reads such lines, over a serial port or the network."""
    kind = "board"

    def __init__(self, address: str = "", baud: int = 115200, gives: str = "", takes: str = "", arm: str = "by hand", every: float = 0.02,
                 pace: str = "on", late: float = 0.25, silent: float = 1.0, when_lost: str = "stop") -> None:
        super().__init__(gives, takes, arm, pace, late, silent, when_lost)
        self.address, self.baud, self.every = address, baud, _seconds(every, "every", 0.001)
        self.wire: Any = None
        self.lines: deque[str] = deque(maxlen=60)
        self.trip_ms: float | None = None                # there and back
        self._rest = b""
        self._heard = 0.0
        self._spoke, self._words = 0.0, ""
        self._ping: tuple[int, float] | None = None
        self._echoes = False

    def _open(self) -> None:
        self.wire = connect(self.address, self.baud)
        if self.taken and hasattr(self.wire, "last_words"):
            self.wire.last_words(names.said({t.name: t.safe for t in self.taken}).encode(), self.silent)
        self._heard = time.monotonic()

    def _shut(self) -> None:
        if self.wire is not None:
            self.wire.close()

    def _await_first(self) -> None:
        latest = time.monotonic() + max(3.0, self.silent)            # a board that was just opened may restart first
        while time.monotonic() < latest and not self.lost:
            with self._lock:
                missing = [g.name for g in self.given if g.name not in self.values]
                if not missing:
                    return
            time.sleep(0.01)
        if self.lost:
            raise WireError(self.lost)
        said = " / ".join(list(self.lines)[-3:])
        raise WireError(f"{self.address} has not given {', '.join(missing)}. " + (f"It says: {said[:200]!r}" if said else "It said nothing: is the speed (baud) right?")
                        + f". It should print lines such as {names.said({m: 1.5 for m in missing[:3]}).strip()!r}")

    def _hear(self) -> bool:
        for moment, piece in self.wire.take():
            *whole, self._rest = (self._rest + piece).split(b"\n")
            self._rest = self._rest[-4096:]
            for raw in whole:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                self.lines.append(line[:300])
                found = names.heard(line)
                if (back := found.pop("pong", None)) is not None:
                    self._echoes = True
                    if self._ping and int(back) == self._ping[0]:
                        self.trip_ms, self._ping = 1000 * (moment - self._ping[1]), None
                if found:                                # an answer to a ping is none about the machine
                    self._heard = moment
                self.values.update(found)
        if self.wire.error:
            raise WireError(self.wire.error)
        return time.monotonic() - self._heard <= self.silent or not self.given       # one that gives nothing may be silent

    def _speak(self, values: dict[str, float], at_once: bool) -> None:
        now, words = time.monotonic(), names.said(values)
        if not at_once and now - self._spoke < (self.every if words != self._words else 0.1):
            return
        if self._echoes and (self._ping is None or now - self._ping[1] > 1):
            self._ping = ((self._ping[0] if self._ping else int(now * 10)) % 30000 + 1, now)
            words_sent = f"{words.strip()} ping={self._ping[0]}\n"
        else:
            words_sent = words
        self.wire.send(words_sent.encode())
        self._spoke, self._words = now, words

    def _more(self) -> dict[str, Any]:
        return {"address": self.address, "lines": list(self.lines)[-12:], "round_trip_ms": self.trip_ms and round(self.trip_ms, 2),
                "bytes": [self.wire.received, self.wire.sent] if self.wire else [0, 0]}


class _Line(Real):
    """A bus of the project that goes on in reality. While it is disarmed, it only listens."""
    event_inputs = ("rx",)
    event_outputs = ("tx",)

    def __init__(self, arm: str, pace: str, late: float) -> None:
        super().__init__(arm=arm, pace=pace, late=late)
        self.name = f"real {self.kind} {id(self) & 0xFFFF:04x}"          # to know one's own frames
        self._out: list[tuple[float, str, Any]] = []
        self.counts = {"received": 0, "sent": 0, "held back": 0}
        self._until = 0.0

    @classmethod
    def port_names(cls, settings: Mapping[str, Any]) -> tuple[tuple[str, ...], tuple[str, ...]]:
        return (), ("link",)

    @classmethod
    def port_units(cls, settings: Mapping[str, Any]) -> Mapping[str, str]:
        return {}

    def _send(self, payload: Any) -> bool:
        """One frame of the bus to the hardware; False when it is none for this kind."""
        raise NotImplementedError

    def receive(self, t: float, port: str, payload: Any) -> None:
        if isinstance(payload, Mapping) and payload.get("src") == self.name:
            return
        with self._lock:
            if not self.armed or self.lost:
                self.counts["held back"] += 1
                return
            try:
                self.counts["sent"] += self._send(payload)
            except (WireError, OSError, RuntimeError) as error:
                self._lose(str(error))

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        self._until = until
        return super().step(now, until, values)

    def _give(self, payload: dict[str, Any]) -> None:
        self.counts["received"] += 1
        if len(self._out) < 20000:
            self._out.append((0.0, "tx", payload))

    def pop_events(self) -> list[tuple[float, str, Any]]:
        with self._lock:
            out, self._out = self._out, []
            return [(self._until, port, payload) for _, port, payload in out]        # it came during the step: its end is when the run knows

    def _more(self) -> dict[str, Any]:
        return {"counts": dict(self.counts)}


class RealSerial(_Line):
    """A serial port of this computer as a UART line of the project: a real device talks with the emulated firmware."""
    kind = "serial"

    def __init__(self, address: str = "", baud: int = 115200, arm: str = "by hand", pace: str = "on", late: float = 0.25) -> None:
        super().__init__(arm, pace, late)
        self.address, self.baud, self.wire = address, baud, None

    def _open(self) -> None:
        self.wire = connect(self.address, self.baud)

    def _shut(self) -> None:
        if self.wire is not None:
            self.wire.close()

    def _hear(self) -> bool:
        data = b"".join(piece for _, piece in self.wire.take())
        if data:
            self._give({"proto": "uart", "data": data.hex(), "src": self.name, "baud": int(float(self.baud))})
        if self.wire.error:
            raise WireError(self.wire.error)
        return True

    def _send(self, payload: Any) -> bool:
        if isinstance(payload, str):                     # a line of a firmware's console
            self.wire.send(payload.encode() + b"\n")
        elif isinstance(payload, Mapping) and payload.get("proto") == "uart":
            try:
                self.wire.send(bytes.fromhex(str(payload.get("data") or "")))
            except ValueError:
                return False
        else:
            return False
        return True

    def _more(self) -> dict[str, Any]:
        return {**super()._more(), "address": self.address, "bytes": [self.wire.received, self.wire.sent] if self.wire else [0, 0]}


class RealCan(_Line):
    """A CAN adapter of this computer as a CAN bus of the project: real nodes and emulated ones on one bus."""
    kind = "can"

    def __init__(self, interface: str = "socketcan", channel: str = "can0", bitrate: int = 500000, arm: str = "by hand", pace: str = "on", late: float = 0.25) -> None:
        super().__init__(arm, pace, late)
        self.interface, self.channel, self.bitrate, self.bus = interface, channel, bitrate, None

    def _open(self) -> None:
        try:
            import can
        except ImportError:
            raise WireError("CAN adapters need the package python-can: pip install python-can") from None
        if str(self.channel).startswith("station://"):   # at another computer; on Linux it has set the bitrate itself
            from ..stations.client import CanBus, StationError
            try:
                self.bus = CanBus(str(self.channel), int(float(self.bitrate)))
            except StationError as error:
                raise WireError(str(error)) from error
            return
        try:
            self.bus = can.Bus(interface=str(self.interface), channel=str(self.channel), bitrate=int(float(self.bitrate)), receive_own_messages=False)
        except Exception as error:                       # noqa: BLE001 - each driver has its own
            tip = f". On Linux: sudo ip link set {self.channel} up type can bitrate {self.bitrate}" if self.interface == "socketcan" else ""
            raise WireError(f"{self.interface} {self.channel} cannot be opened: {error}{tip}") from error

    def _shut(self) -> None:
        if self.bus is not None:
            self.bus.shutdown()

    def _hear(self) -> bool:
        import can
        for _ in range(500):
            try:
                frame = self.bus.recv(0)
            except can.CanError as error:
                raise WireError(f"the CAN adapter reports: {error}") from error
            if frame is None:
                break
            if frame.is_error_frame:
                self.counts["errors"] = self.counts.get("errors", 0) + 1
                continue
            self._give({"proto": "can", "id": frame.arbitration_id, "data": bytes(frame.data).hex(), "src": self.name,
                        **({"ext": True} if frame.is_extended_id else {}), **({"rtr": True} if frame.is_remote_frame else {})})
        return True

    def _send(self, payload: Any) -> bool:
        import can
        if not isinstance(payload, Mapping) or "id" not in payload:
            return False
        try:
            data = bytes.fromhex(str(payload.get("data") or ""))
            frame = can.Message(arbitration_id=int(payload["id"]), data=data, is_extended_id=bool(payload.get("ext")) or int(payload["id"]) > 0x7FF,
                                is_remote_frame=bool(payload.get("rtr")), is_fd=len(data) > 8, check=True)
        except (TypeError, ValueError):
            return False
        try:
            self.bus.send(frame, timeout=0.05)
        except can.CanError as error:
            raise WireError(f"a frame could not be sent: {error}. Is another node on the bus to acknowledge it, and the bitrate the same?") from error
        return True

    def _more(self) -> dict[str, Any]:
        return {**super()._more(), "address": f"{self.interface} {self.channel}"}
