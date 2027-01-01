"""A laser machine with GRBL, grblHAL or FluidNC at a serial port or in the network; and a pretended one to practise with.

Lines are sent as fast as the controller's buffer of 127 characters empties, its state is asked for five times a second. A job that meets an
error is ended by a reset, which puts out the light."""
from __future__ import annotations

import collections
import math
import re
import socket
import threading
import time
from typing import Any

SILENT, HOMING = 8.0, 180.0                      # seconds without an answer until the machine counts as gone
BUFFER = 127
ALARMS = {1: "a limit switch was hit while moving; home the machine before you go on", 2: "the movement would leave the machine", 3: "it was reset while moving and may have lost its place; home it", 4: "the probe was not ready", 5: "the probe touched nothing",
          6: "it was reset while homing", 7: "the door was opened while homing", 8: "a limit switch did not open again while homing", 9: "no limit switch was found while homing", 10: "the emergency stop is pressed", 11: "it has to be homed first", 14: "the spindle or laser did not start"}
ERRORS = {1: "a word without its letter", 2: "a damaged number", 3: "an unknown $ command", 5: "homing is not turned on", 7: "its settings could not be read", 8: "only possible while it stands still", 9: "locked: unlock or home it first", 10: "soft limits need homing", 11: "the line is too long",
          15: "the jog would leave the machine", 16: "a jog without =", 17: "laser mode needs a PWM output", 20: "an unknown G or M code", 21: "two codes of one group", 22: "no feed is set", 23: "a whole number is needed", 24: "two codes want the axes", 25: "a letter twice", 33: "an impossible arc", 79: "the emergency stop is pressed"}


def ports() -> list[dict[str, str]]:
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [{"port": p.device, "about": p.description if p.description != "n/a" else ""} for p in sorted(list_ports.comports()) if p.vid is not None or "ACM" in p.device or "USB" in p.device or "COM" in p.device]


class _Serial:
    def __init__(self, port: str, baud: int) -> None:
        import serial
        try:
            self.held = serial.Serial(port, baud, timeout=0.02, write_timeout=2)
        except (serial.SerialException, ValueError, OSError) as error:
            raise ConnectionError(f"{port} cannot be opened: {error}") from None

    def read(self) -> bytes:
        return self.held.read(max(1, self.held.in_waiting))

    def write(self, data: bytes) -> None:
        self.held.write(data)

    def close(self) -> None:
        self.held.close()


class _Socket:
    def __init__(self, host: str, port: int) -> None:
        try:
            self.held = socket.create_connection((host, port), 5)
        except OSError as error:
            raise ConnectionError(f"{host}:{port} does not answer: {error}") from None
        self.held.settimeout(0.02)

    def read(self) -> bytes:
        try:
            data = self.held.recv(4096)
        except TimeoutError:
            return b""
        if not data:
            raise ConnectionError("the machine closed the connection")
        return re.sub(rb"\xff[\xfb-\xfe].", b"", data, flags=re.S)                  # telnet's own words

    def write(self, data: bytes) -> None:
        self.held.sendall(data)

    def close(self) -> None:
        self.held.close()


class Pretended:
    """A GRBL that exists only here. It moves as fast as a real one, times ``haste``."""

    def __init__(self, haste: float = 1.0, width: float = 400.0, height: float = 400.0, full: float = 1000.0) -> None:
        self.haste, self.size, self.out = max(0.1, haste), (width, height), bytearray(b"\r\nGrbl 1.1h ['$' for help]\r\n")
        self.settings = {10: 1, 13: 0, 20: 0, 22: 1, 30: full, 31: 0, 32: 1, 110: 12000, 111: 12000, 120: 1000, 121: 1000, 130: width, 131: height}
        self.at, self.shift, self.feed, self.power = [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], 0.0, 0.0
        self.moves: collections.deque[Any] = collections.deque()
        self.end, self.rel, self.motion, self.lit, self.state, self.line = [0.0, 0.0, 0.0], False, 0, False, "Idle", b""
        self.waiting: collections.deque[str] = collections.deque()
        self.over, self.was, self.held = {"f": 100, "s": 100}, time.monotonic(), False

    def close(self) -> None:
        pass

    def _say(self, text: str) -> None:
        self.out += text.encode() + b"\r\n"

    def read(self) -> bytes:
        self._run()
        if not self.out:
            time.sleep(0.01)
            self._run()
        data, self.out = bytes(self.out), bytearray()
        return data

    def write(self, data: bytes) -> None:
        for c in data:
            if c == 0x18:
                moving = bool(self.moves)
                self.moves.clear()
                self.waiting.clear()
                self.line, self.lit, self.power, self.held, self.end = b"", False, 0.0, False, list(self.at)
                self.state = "Alarm" if moving else "Idle"
                self._say("\r\nGrbl 1.1h ['$' for help]")
                if moving:
                    self._say("[MSG:'$H'|'$X' to unlock]")
            elif c == ord("?") and not any(m.get("homes") for m in self.moves):       # as GRBL: no answer before the head is home
                state = "Hold:0" if self.held else self.state if self.state == "Alarm" else "Run" if self.moves else "Idle"
                self._say(f"<{state}|MPos:{','.join(f'{v:.3f}' for v in self.at)}|Bf:{max(0, 15 - len(self.moves))},{BUFFER - sum(len(q) + 1 for q in self.waiting)}|FS:{0 if self.held else self.feed:.0f},{0 if self.held else self.power:.0f}|WCO:{','.join(f'{v:.3f}' for v in self.shift)}|Ov:{self.over['f']},100,{self.over['s']}>")
            elif c == ord("!"):
                self.held = bool(self.moves)
            elif c == ord("~"):
                self.held = False
            elif c == 0x85:
                self.moves = collections.deque(m for m in self.moves if not m["jog"])
                self.end = list(self.at)
            elif 0x90 <= c <= 0x94 or 0x99 <= c <= 0x9d:
                which, k = ("f", c - 0x90) if c < 0x99 else ("s", c - 0x99)
                self.over[which] = 100 if k == 0 else max(10, min(200, self.over[which] + (10, -10, 1, -1)[k - 1]))
            elif c in (10, 13):
                if self.line.strip():
                    self.waiting.append(self.line.decode("latin1").strip())
                self.line = b""
            elif c < 0x80:
                self.line += bytes([c])

    def _run(self) -> None:
        now = time.monotonic()
        left, self.was = (now - self.was) * self.haste, now
        while True:
            while self.waiting and len(self.moves) < 15:
                self._take(self.waiting.popleft())
            if self.held or not self.moves or left <= 0:
                break
            move = self.moves[0]
            speed = move["feed"] / 60 * (self.over["f"] / 100 if move["cut"] else 1)
            far = math.dist(self.at, move["to"])
            step = speed * left
            self.feed, self.power = speed * 60, move["s"] * self.over["s"] / 100
            if step >= far:
                self.at, left = list(move["to"]), left - far / max(speed, 1e-9)
                if self.moves.popleft().get("homes"):
                    self._say("ok")
            else:
                self.at, left = [a + (b - a) * step / far for a, b in zip(self.at, move["to"])], 0
        if not self.moves:
            self.feed = self.power = 0.0

    def _take(self, line: str) -> None:
        up = re.sub(r"\s+|\(.*?\)|;.*", "", line).upper()
        if up == "$X":
            self.state = "Idle"
            return self._say("[MSG:Caution: Unlocked]\r\nok")
        if up == "$H":
            self.state, self.end = "Idle", [0.0, 0.0, 0.0]
            self.moves.append({"to": [0.0, 0.0, 0.0], "feed": 6000, "s": 0, "cut": False, "jog": False, "homes": True})
            return None
        if up == "$$":
            return self._say("".join(f"${k}={v:g}\r\n" for k, v in self.settings.items()) + "ok")
        if up == "$I":
            return self._say("[VER:1.1h.pretended:]\r\n[OPT:V,15,128]\r\nok")
        if found := re.fullmatch(r"\$(\d+)=([\d.]+)", up):
            self.settings[int(found[1])] = float(found[2])
            return self._say("ok")
        jog = up.startswith("$J=")
        if self.state == "Alarm":
            return self._say("error:9")
        if up.startswith("$") and not jog:
            return self._say("ok" if up in ("$G", "$#", "$N") else "error:3")
        words = [(a, float(b)) for a, b in re.findall(r"([A-Z])([-+]?\d*\.?\d+)", up[3:] if jog else up)]
        rel, motion, move, unit, plain = self.rel, self.motion, {}, 1.0, False
        for a, b in words:
            if a == "G":
                if b in (0, 1):
                    motion = int(b)
                elif b in (90, 91):
                    rel = b == 91
                elif b == 20:
                    unit = 25.4
                elif b == 53:
                    plain = True
                elif b == 92:
                    motion = 92
                elif b == 92.1:
                    self.shift = [0.0, 0.0, 0.0]
                elif b == 10:
                    motion = 92
                elif b not in (21, 94, 17, 54):
                    return self._say("error:20")
            elif a == "M":
                if b in (3, 4, 5, 2, 30):
                    self.lit = b in (3, 4)
                elif b not in (7, 8, 9):
                    return self._say("error:20")
            elif a == "S":
                self.s = b
            elif a == "F":
                self.rate = b * unit
            elif a in "XYZ":
                move["XYZ".index(a)] = b * unit
            elif a not in "LPN":
                return self._say("error:20")
        if motion == 92:
            for k, v in move.items():
                self.shift[k] = self.end[k] - v
            return self._say("ok")
        if not jog:
            self.rel, self.motion = rel, motion
        if move:
            to = list(self.end)
            for k, v in move.items():
                to[k] = self.end[k] + v if rel else v + (0 if plain else self.shift[k])
            if motion == 1 and not getattr(self, "rate", 0):
                return self._say("error:22")
            if jog and not (-0.01 <= to[0] <= self.size[0] + 0.01 and -0.01 <= to[1] <= self.size[1] + 0.01):
                return self._say("error:15")
            self.end = to
            cut = motion == 1 or jog
            self.moves.append({"to": to, "feed": min(self.rate if cut else 1e9, self.settings[110]), "s": getattr(self, "s", 0) if self.lit and motion == 1 and not jog else 0, "cut": cut, "jog": jog})
        self._say("ok")


class Machine:
    """One connected machine. All its methods may be called from any thread."""

    def __init__(self, where: str, baud: int = 115200, haste: float = 1.0, **pretended: Any) -> None:
        self.where = where
        if where == "pretended":
            self.link: Any = Pretended(haste, **pretended)
        elif found := re.fullmatch(r"(?:tcp://)?([\w.-]+):(\d{1,5})", where):
            self.link = _Socket(found[1], int(found[2]))
        else:
            self.link = _Serial(where, baud)
        self.lock = threading.RLock()
        self.todo: collections.deque[tuple[str, int]] = collections.deque()       # line, its number in the job or -1
        self.sent: collections.deque[tuple[str, int]] = collections.deque()
        self.log: collections.deque[dict[str, Any]] = collections.deque(maxlen=400)
        self.count, self.job, self.state, self.at, self.shift = 0, None, "Connecting", [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
        self.feed, self.power, self.over, self.version, self.settings, self.fault = 0.0, 0.0, [100, 100, 100], "", {}, ""
        self.alive, self.heard, self.opened, self.asked = True, 0.0, time.monotonic(), 0.0
        self.thread = threading.Thread(target=self._loop, name="laser", daemon=True)
        self.thread.start()

    # -- the wire
    def _note(self, kind: str, text: str) -> None:
        self.count += 1
        self.log.append({"n": self.count, "kind": kind, "text": text})

    def _raw(self, data: bytes) -> None:
        self.link.write(data)

    def _loop(self) -> None:
        rest, greeted = b"", False
        try:
            while self.alive:
                data = self.link.read()
                rest += data
                *rows, rest = rest.split(b"\n")
                now = time.monotonic()
                with self.lock:
                    for row in rows:
                        if line := row.decode("utf-8", "replace").strip("\r\n\0 "):
                            self.heard = now
                            self._heard(line)
                    if not greeted and (self.heard or now - self.opened > 2):       # one over USB does not always greet
                        greeted = True
                        self.todo.extend([("$I", -1), ("$$", -1)])
                    if now - self.asked > 0.2 and now - self.opened > 0.3:
                        self.asked = now
                        self._raw(b"?")
                    if greeted:
                        self._feed()
                    homes = any(q == "$H" for q, _ in self.sent)          # GRBL says nothing until the head has found its zero
                    if now - max(self.heard, self.opened) > (HOMING if homes else SILENT):
                        raise ConnectionError("the machine does not answer. Is it GRBL, and is the speed of the port right?")
        except Exception as error:                                       # noqa: BLE001: a pulled plug has many names
            with self.lock:
                if self.alive:
                    self.fault = str(error) or type(error).__name__
                    self._note("fault", self.fault)
                    self._ended("the connection was lost")
                self.alive, self.state = False, "Gone"
        finally:
            self.link.close()

    def _feed(self) -> None:
        if self.job and self.job["paused"]:
            return
        while self.todo:
            line, number = self.todo[0]
            # settings are written slowly by the controller: such a line goes alone
            alone = line.startswith("$") and not line.startswith("$J")
            used = sum(len(q) + 1 for q, _ in self.sent)
            if self.sent and (alone or used + len(line) + 1 > BUFFER or self.sent[-1][0].startswith("$") and not self.sent[-1][0].startswith("$J")):
                return
            self.todo.popleft()
            self.sent.append((line, number))
            self._raw(line.encode("ascii", "replace") + b"\n")
            if line == "$H":
                self.state = "Home"                                       # it may not say so itself
            if number < 0 and line not in ("$$", "$I"):
                self._note("sent", line)

    def _heard(self, line: str) -> None:
        if line.startswith("<"):
            return self._state(line)
        if line == "ok" or line.startswith("error:"):
            what, number = self.sent.popleft() if self.sent else ("", -1)
            if line != "ok":
                code = int(re.sub(r"\D", "", line) or 0)
                self._note("error", f"{line} {ERRORS.get(code, '')}{f' in “{what}”' if what else ''}".strip())
                if self.job and number >= 0:
                    self._reset()
                    self._ended(f"line {number + 1}, “{what}”: {ERRORS.get(code, line)}")
            elif self.job and number >= 0:
                self.job["done"] = number + 1
                if number + 1 == self.job["lines"]:
                    self.job["sent"] = True
            return None
        if found := re.fullmatch(r"\$(\d+)=([-\d.]+).*", line):
            self.settings[int(found[1])] = float(found[2])
            return None
        if line.startswith("ALARM:"):
            code = int(re.sub(r"\D", "", line) or 0)
            self.fault = ALARMS.get(code, line)
            self._ended(self.fault)
            self.sent.clear()
            self.todo.clear()
            self.state = "Alarm"
        elif re.match(r"(Grbl|GrblHAL)", line, re.I):
            self.version = line.split("[")[0].strip()
            self.sent.clear()                                          # it has just started: what was in its buffer is gone
            if self.job:
                self._ended("the controller was reset")
        elif line.startswith("[VER:") and "pretended" in line:
            self.version = "pretended machine"
        self._note("heard", line)
        return None

    def _state(self, line: str) -> None:
        parts = line.strip("<>").split("|")
        self.state = parts[0].split(":")[0]
        held = dict(q.split(":", 1) for q in parts[1:] if ":" in q)

        def three(text: str) -> list[float]:
            return ([float(v) for v in text.split(",")] + [0.0] * 3)[:3]
        try:
            if "WCO" in held:
                self.shift = three(held["WCO"])
            if "MPos" in held:
                self.at = three(held["MPos"])
            elif "WPos" in held:
                self.at = [a + b for a, b in zip(three(held["WPos"]), self.shift)]
            if "FS" in held:
                self.feed, self.power = (float(v) for v in held["FS"].split(",")[:2])
            if "Ov" in held:
                self.over = [int(v) for v in held["Ov"].split(",")]
        except ValueError:
            return
        if self.state != "Alarm":
            self.fault = "" if self.alive else self.fault
        if self.job and self.job["sent"] and self.state == "Idle":
            self._ended("")

    def _ended(self, why: str) -> None:
        if self.job:
            self.last = {**self.job, "seconds": time.time() - self.job["since"], "why": why, "state": "failed" if why else "done"}
            self._note("fault" if why else "job", f"the job ended: {why}" if why else f"the job is done after {self.last['seconds']:.0f} s")
            self.job = None
            self.todo = collections.deque(q for q in self.todo if q[1] < 0)

    def _reset(self) -> None:
        self.todo.clear()
        self.sent.clear()
        self._raw(b"\x18")

    # -- what one can do
    last: dict[str, Any] | None = None

    def _free(self) -> None:
        if not self.alive:
            raise ConnectionError(self.fault or "the machine is not connected")
        if self.job:
            raise RuntimeError("a job is running")

    def send(self, lines: str) -> None:
        with self.lock:
            self._free()
            rows = [_plain(q) for q in lines.splitlines()]
            for row in rows:
                if len(row) >= BUFFER:
                    raise ValueError("this line is too long for the controller")
            self.todo.extend((q, -1) for q in rows if q)

    def jog(self, x: float = 0.0, y: float = 0.0, z: float = 0.0, speed: float = 50.0, to: bool = False) -> None:
        """By so much, or ``to`` a place of the machine; the light is off."""
        with self.lock:
            self._free()
            if self.state not in ("Idle", "Jog"):
                raise RuntimeError("unlock or home the machine first" if self.state == "Alarm" else f"the machine is not ready: {self.state}")
            if not all(math.isfinite(v) for v in (x, y, z, speed)) or not 0 < speed <= 2000:
                raise ValueError("the speed is over 0 and up to 2000 mm/s")
            words = f"X{x:.3f}Y{y:.3f}" if to else "".join(f"{a}{v:.3f}" for a, v in (("X", x), ("Y", y), ("Z", z)) if v)
            if words:
                self.todo.append((f"$J=G21{'G53G90' if to else 'G91'}{words}F{speed * 60:.0f}", -1))

    def home(self) -> None:
        with self.lock:
            self._free()
            if self.settings and not self.settings.get(22):
                raise RuntimeError("homing is turned off in this controller ($22)")
            self.todo.append(("$H", -1))

    def unlock(self) -> None:
        self.send("$X")

    def zero(self) -> None:
        """The place where the head stands becomes 0, 0."""
        self.send("G10 L20 P1 X0 Y0")

    def jog_stop(self) -> None:
        with self.lock:
            if self.alive and not self.job:
                self.todo.clear()
                self._raw(b"\x85")

    def problems(self, full: float, lines: int = 1) -> list[str]:
        """What speaks against starting a job."""
        said = []
        if self.settings:
            if not self.settings.get(32):
                said.append("laser mode is off in the controller ($32=0): the light would stay on while the head jumps")
            if self.settings.get(30) and abs(self.settings[30] - full) > 1e-6 * full:
                said.append(f"the controller's full power is S{self.settings[30]:g} ($30), the drawing's is S{full:g}: the job would be {'weaker' if self.settings[30] > full else 'stronger'} than set")
        elif lines:
            said.append("the controller's settings are not known yet")
        return said

    def start(self, code: str, full: float = 1000.0, anyway: bool = False) -> None:
        rows = [q for q in (_plain(r) for r in code.splitlines()) if q]
        with self.lock:
            self._free()
            if self.state != "Idle":
                raise RuntimeError("unlock or home the machine first" if self.state == "Alarm" else f"the machine is not ready: {self.state}")
            if not rows:
                raise ValueError("there is nothing to do")
            if long := next((q for q in rows if len(q) >= BUFFER), None):
                raise ValueError(f"this line is too long for the controller: {long[:60]}…")
            if (said := self.problems(full)) and not anyway:
                raise RuntimeError("; ".join(said))
            self.job = {"lines": len(rows), "done": 0, "since": time.time(), "paused": False, "sent": False}
            self._note("job", f"the job starts: {len(rows)} lines")
            self.todo.extend((q, n) for n, q in enumerate(rows))

    def pause(self) -> None:
        with self.lock:
            if self.job and not self.job["paused"]:
                self.job["paused"] = True
                self._raw(b"!")

    def go_on(self) -> None:
        with self.lock:
            if self.alive:
                self._raw(b"~")
                if self.job:
                    self.job["paused"] = False

    def stop(self) -> None:
        """At once, with the light out. It may have lost its place, which GRBL says by an alarm."""
        with self.lock:
            if self.alive:
                self._reset()
                self._ended("stopped")

    def override(self, what: str, change: int) -> None:
        """Speed or power, in percent of what the job says: 0 back to 100, else by 1 or 10."""
        codes = {"speed": 0x90, "power": 0x99}
        steps = {0: 0, 10: 1, -10: 2, 1: 3, -1: 4}
        if what not in codes or change not in steps:
            raise ValueError("speed or power, by 0, 1, -1, 10 or -10")
        with self.lock:
            if self.alive:
                self._raw(bytes([codes[what] + steps[change]]))

    def close(self) -> None:
        with self.lock:
            if self.alive and self.job:
                self._reset()
                self._ended("disconnected")
            self.alive, self.state = False, "Gone"
        if threading.current_thread() is not self.thread:
            self.thread.join(3)

    def status(self, after: int = 0) -> dict[str, Any]:
        with self.lock:
            job = None
            if self.job:
                job = {k: self.job[k] for k in ("lines", "done", "paused")} | {"seconds": time.time() - self.job["since"]}
            return {"connected": self.alive, "where": self.where, "state": self.state, "at": self.at, "work": [a - b for a, b in zip(self.at, self.shift)], "feed": self.feed / 60, "power": self.power, "over": {"speed": self.over[0], "power": self.over[2] if len(self.over) > 2 else 100},
                    "version": self.version, "fault": self.fault, "settings": self.settings, "job": job, "last": self.last, "log": [q for q in self.log if q["n"] > after]}


def _plain(line: str) -> str:
    """Without notes and needless spaces: a controller's buffer is small."""
    line = re.sub(r"\([^)]*\)|;.*", "", line).strip()
    return line if line.startswith("$") and "=" not in line else re.sub(r"\s+", "", line)
