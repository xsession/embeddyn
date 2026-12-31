"""The plants. East, north and height are metres, bearings are degrees clockwise from north, as on a map.

What an antenna radiates goes to the radar as an event on ``beam``: the gain and the pattern, computed for this antenna. So a side lobe, a
second beam of an array with its elements too far apart, or a null really does what it does to a radar. Targets tell where they are on
``sky``; the radar sends what it hears line by line (``video``) and the places where it found something (``plots``); the tracker makes
``tracks`` of them.

What is left out: reflections from the ground between radar and target, weather, and how a pulse's echo changes within a line."""
from __future__ import annotations

import math
import zlib
from typing import Any

import numpy as np

from ...rf.design import beams

U = dict[str, float]
STAGGER = (0.89, 0.97, 1.03, 1.11)                       # the pauses between the pulses, against their mean
FINE = np.linspace(-1, 1, 1441)                          # an array's pattern in u and in v,
LINE = FINE[::12]                                        # and what of it goes to the radar


def wrap(angle: float) -> float:
    return (angle + 180.0) % 360.0 - 180.0


def compass(east: float, north: float) -> float:
    return math.degrees(math.atan2(east, north)) % 360.0


class _Quiet:
    """A plant without a differential equation that sends events."""
    inputs: tuple[str, ...] = ()
    states: tuple[str, ...] = ()

    def initial_state(self) -> list[float]:
        return []

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        return []

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.queue = self.queue, []
        return out


def _between(value: float, low: float, high: float, what: str) -> float:
    if not low <= value <= high:
        raise ValueError(f"{what}: {low:g} to {high:g}")
    return float(value)


# -- antennas ----------------------------------------------------------------------------------------------------------------------------
class DishAntenna(_Quiet):
    """A dish on a turntable. Its own drive follows ``rpm``, or a motor of the schematic turns it by the angle of its shaft."""
    inputs = ("rpm", "shaft", "tilt", "wind", "wind_from")
    outputs = ("angle", "azimuth", "elevation", "speed", "north", "counts", "torque", "load", "power", "gain", "width")
    event_outputs = ("beam", "pattern")
    text_outputs = ("pattern",)                          # for the instrument and the 3-D view
    units = {"rpm": "rpm", "shaft": "deg", "tilt": "deg", "wind": "m/s", "wind_from": "deg", "angle": "deg", "azimuth": "deg", "elevation": "deg", "speed": "rpm", "north": "1", "counts": "1",
             "torque": "N*m", "load": "N*m", "power": "W", "gain": "dB", "width": "deg"}
    states = ("angle", "speed", "elevation")             # rad, rad/s, deg
    step_limit = 0.002

    def __init__(self, diameter: float = 1.2, tall: float = 0.3, frequency: float = 9.4, focus: float = 0.4, edge: float = 11.0, blockage: float = 0.06, roughness: float = 0.3, mass: float = 18.0, drive: str = "own", max_torque: float = 60.0,
                 gear: float = 10.0, stiffness: float = 8.0, friction: float = 0.8, tilt_rate: float = 10.0, encoder: int = 4096) -> None:
        """``diameter``, ``tall`` (its height; 0: round) and ``blockage`` (the feed's) in m, ``frequency`` in GHz, ``roughness`` in mm; ``drive``: own or shaft; ``gear``: turns of the
        shaft for one of the dish; ``stiffness``: how fast the dish swings on its gear, Hz; ``friction`` in N·m; ``encoder``: counts a turn."""
        if drive not in ("own", "shaft"):
            raise ValueError("the drive is own or shaft")
        self.dish = beams.Dish(diameter, frequency * 1e9, focus, edge, blockage, roughness * 1e-3, tall=tall)
        self.drive, self.most, self.gear = drive, _between(max_torque, 0, 1e6, "max_torque"), float(gear)
        if not self.gear or mass <= 0 or encoder < 1:
            raise ValueError("a gear other than 0, a mass and an encoder above 0")
        self.inertia = 1.3 * mass * diameter ** 2 / 16
        self.spring = self.inertia * (2 * math.pi * _between(stiffness, 0.2, 100, "stiffness")) ** 2
        self.damp = 2 * 0.4 * math.sqrt(self.spring * self.inertia)
        self.friction, self.tilt_rate, self.encoder = abs(float(friction)), abs(float(tilt_rate)), int(encoder)
        self.area = math.pi * diameter ** 2 / 4 * self.dish.squeeze * diameter * 0.12 * 0.5 * 1.225
        self.width = self.dish.width()
        off = np.unique(np.concatenate([np.linspace(0, min(90, 8 * self.width), 97), np.linspace(0, 90, 46)]))
        self.shape = {"kind": "dish", "gain": round(self.dish.gain, 2), "width": round(self.width, 3), "squeeze": round(self.dish.squeeze, 4), "off": np.round(off, 3).tolist(), "db": np.round(self.dish.pattern(off), 1).tolist()}
        self.due, self.queue, self.last, self.goal, self.torque = 0.0, [], None, (0.0, 0.0), 0.0

    def initial_state(self) -> list[float]:
        return [0.0, 0.0, 0.0]

    def advance(self, start: float, end: float, u: U) -> None:
        if end >= self.due:                              # again now and then, for whoever comes later
            self.queue += [(end, port, self.shape) for port in self.event_outputs]
            self.due = end + 1.0
        at = math.radians(u.get("shaft", 0.0)) / self.gear
        rate = 0.0 if self.last is None or end <= start else (at - self.last) / (end - start)
        self.goal, self.last, self.from_time = (at, rate), at, end

    def derivatives(self, t: float, x: list[float], u: U) -> list[float]:
        angle, speed, tilt = x
        if self.drive == "own":
            pull = max(-self.most, min(self.most, 12 * self.inertia * (u.get("rpm", 0.0) * math.pi / 30 - speed) + self.friction * math.tanh(speed / 0.02)))
        else:
            pull = self.spring * (self.goal[0] - angle) + self.damp * (self.goal[1] - speed)
        self.torque = pull
        wind = self.area * u.get("wind", 0.0) ** 2 * math.sin(2 * (math.radians(u.get("wind_from", 0.0)) - angle))
        want = max(-10.0, min(90.0, u.get("tilt", 0.0)))
        return [speed, (pull + wind - self.friction * math.tanh(speed / 0.02)) / self.inertia, max(-self.tilt_rate, min(self.tilt_rate, 8 * (want - tilt)))]

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        angle = math.degrees(x[0])
        part = angle / 360 % 1
        return {"angle": angle, "azimuth": angle % 360, "elevation": x[2], "speed": x[1] * 30 / math.pi, "north": float(part < 0.01), "counts": float(int(part * self.encoder)), "torque": self.torque, "load": self.torque / self.gear,
                "power": max(0.0, self.torque * x[1]) / 0.7, "gain": self.dish.gain, "width": self.width}


class PhasedArray(_Quiet):
    """A flat panel whose beam is moved by the phases of its elements, without anything that turns. Its mount can turn all the same."""
    inputs = ("azimuth", "elevation", "turn", "tilt", "null_on", "null_azimuth")
    outputs = ("angle", "panel_azimuth", "panel_elevation", "beam_azimuth", "beam_elevation", "gain", "width", "side_lobe", "eirp", "switches")
    event_outputs = ("beam", "pattern")
    text_outputs = ("pattern",)                          # for the instrument and the 3-D view
    units = {"azimuth": "deg", "elevation": "deg", "turn": "deg", "tilt": "deg", "null_on": "1", "null_azimuth": "deg", "angle": "deg", "panel_azimuth": "deg", "panel_elevation": "deg", "beam_azimuth": "deg",
             "beam_elevation": "deg", "gain": "dB", "width": "deg", "side_lobe": "dB", "eirp": "dB", "switches": "1"}

    def __init__(self, columns: int = 16, rows: int = 8, spacing: float = 15.0, spacing_up: float = 0.0, frequency: float = 9.4, taper: str = "taylor", side_lobes: float = 25.0, bits: int = 5, failed: float = 0.0,
                 element: float = 1.3, loss: float = 1.0, element_power: float = 1.0, switch: float = 0.005, turn_rate: float = 60.0) -> None:
        """``spacing`` in mm (``spacing_up`` 0: the same), ``frequency`` in GHz; ``bits`` of the phase shifters, 0: exact; ``failed``: percent of dead
        elements; ``loss`` in dB; ``element_power``: W each; ``switch``: s from one beam to the next; ``turn_rate`` of the mount, degrees/s."""
        self.array = beams.Array(columns, rows, spacing * 1e-3, spacing_up * 1e-3 or None, frequency * 1e9, "grid", element)
        self.kind, self.side, self.bits, self.failed, self.loss = taper, side_lobes, int(bits), failed, loss
        self.each, self.switch, self.rate = _between(element_power, 1e-9, 1e6, "element_power"), _between(switch, 1e-5, 10, "switch"), abs(turn_rate)
        self.array.shade(taper, side_lobes).steer(0, 0)
        self.full = float(self.array.field(0, 0)) ** 2 / float((np.abs(self.array.weights) ** 2).sum())
        self.straight = float(beams.db(4 * math.pi * float(self.array.field(0, 0)) ** 2 / self.array.radiated()))
        self.turn = self.tilt = self.due = 0.0
        k = 2 * math.pi / self.array.wavelength
        self.columns, self.rows = (np.exp(1j * k * np.outer(FINE, np.unique(q))) for q in (self.array.x, self.array.y))
        self.set: tuple[float, ...] | None = None
        self.switches, self.queue, self.now = 0, [], {}

    def _steer(self, t: float, want: tuple[float, ...]) -> None:
        az, el, on, at = want
        nulls = [(at, el)] if on and abs(at - az) > 0.3 * 50.8 * self.array.wavelength / (self.array.nx * self.array.dx) else []       # not in the beam itself
        self.array.steer(az, el, nulls, self.bits, 0.0, self.failed)
        self.set, self.switches = want, self.switches + 1
        u, v = (float(q) for q in beams.direction(az, el))
        w = self.array.weights.reshape(self.array.ny, self.array.nx)
        k, q = 2 * math.pi / self.array.wavelength, self.array.q / 4
        ex, ey = (np.exp(1j * k * at * np.unique(p)) for at, p in ((u, self.array.x), (v, self.array.y)))
        across = np.abs(self.columns @ (ey @ w)) * np.maximum(1 - FINE ** 2 - v * v, 0) ** q                                  # the two cuts through the beam
        up = np.abs(self.rows @ (w @ ex)) * np.maximum(1 - FINE ** 2 - u * u, 0) ** q
        top = max(float(abs(ey @ w @ ex)) * max(1 - u * u - v * v, 0) ** q, 1e-9)
        side, high = np.abs(FINE) < math.cos(math.radians(el)), np.abs(FINE) < math.sqrt(1 - u * u)
        found = beams.lobes(np.degrees(np.arcsin(FINE[side] / math.cos(math.radians(el)))), across[side], az)
        above = beams.lobes(np.degrees(np.arcsin(FINE[high])), up[high], el)
        across, up = (20 * np.log10(np.maximum(c[::12] / top, 1e-3)) for c in (across, up))
        energy = float((np.abs(self.array.weights) ** 2).sum())
        gain = self.straight + 10 * math.log10(top ** 2 / energy / self.full) - self.loss
        self.now = {"beam_azimuth": found["at"], "beam_elevation": above["at"], "gain": gain, "width": found["width"], "side_lobe": found["sidelobe"] or -60.0, "eirp": gain + 10 * math.log10(self.each * energy)}
        shape = {"kind": "array", "gain": round(gain, 2), "width": round(found["width"], 3), "az": round(az, 3), "el": round(el, 3), "u0": round(u, 5), "v0": round(v, 5),
                 "u": np.round(across, 1).tolist(), "v": np.round(up, 1).tolist()}
        self.queue += [(t, port, shape) for port in self.event_outputs]

    def advance(self, start: float, end: float, u: U) -> None:
        for key in ("turn", "tilt"):
            gap = u.get(key, 0.0) - getattr(self, key)
            setattr(self, key, getattr(self, key) + max(-self.rate * (end - start), min(self.rate * (end - start), gap)))
        want = (max(-80.0, min(80.0, u.get("azimuth", 0.0))), max(-80.0, min(80.0, u.get("elevation", 0.0))), float(u.get("null_on", 0.0) > 0.5), max(-85.0, min(85.0, u.get("null_azimuth", 0.0))))
        if end + 1e-9 >= self.due and (self.set is None or any(abs(p - q) > 0.01 for p, q in zip(want, self.set))):
            self._steer(end, want)
            self.due = end + self.switch
        elif end - self.due > 1.0:
            self._steer(end, self.set)
            self.switches -= 1
            self.due = end + self.switch

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        if not self.now:
            self.advance(t, t, u)
        return {"angle": self.turn, "panel_azimuth": self.turn % 360, "panel_elevation": self.tilt, "switches": float(self.switches), **self.now}


# -- what flies about --------------------------------------------------------------------------------------------------------------------
class Target(_Quiet):
    """Something that a radar can see: an aircraft, a drone, a ship. It can jam as well."""
    inputs = ("speed", "course")
    outputs = ("east", "north", "height", "distance", "bearing", "heading", "x", "y", "z")
    event_outputs = ("sky",)
    units = {"speed": "m/s", "course": "deg", "east": "m", "north": "m", "height": "m", "distance": "m", "bearing": "deg", "heading": "deg", "x": "mm", "y": "mm", "z": "mm"}

    def __init__(self, name: str = "T1", east: float = 6000.0, north: float = 9000.0, height: float = 600.0, speed: float = 120.0, course: float = 250.0, turn: float = 0.0, rcs: float = 2.0, steady: int = 0, jam: float = 0.0,
                 every: float = 0.05, scale: float = 2000.0) -> None:
        """Where it starts in m from the radar, ``speed`` in m/s, ``course`` in degrees, ``turn`` in degrees a second; ``rcs`` in m²; ``steady`` 0: its echo
        glitters; ``jam``: noise that it sends, W for each MHz; ``scale``: 1 m of the 3-D view is so many m; the antenna
        stands there 1 m high."""
        if rcs < 0 or jam < 0 or scale <= 0 or not 0.001 <= every <= 5:
            raise ValueError("an echo and a jammer of 0 or more, a scale above 0, a place every 0.001 to 5 s")
        self.at, self.speed, self.course, self.turn = [float(east), float(north), float(height)], float(speed), float(course), float(turn)
        self.scale, self.every, self.due, self.queue = float(scale), float(every), 0.0, []
        self.about = {"id": f"{name}#{zlib.crc32(repr((east, north, height, speed, course, rcs, jam)).encode()) & 0xffff:04x}", "name": str(name), "rcs": float(rcs), "steady": bool(steady), "jam": float(jam)}

    def advance(self, start: float, end: float, u: U) -> None:
        speed, h = u.get("speed", self.speed), end - start
        if "course" in u:
            self.course = u["course"]
        self.course += self.turn * h
        a = math.radians(self.course)
        velocity = (speed * math.sin(a), speed * math.cos(a), 0.0)
        self.at = [p + v * h for p, v in zip(self.at, velocity)]
        if end + 1e-9 >= self.due:
            self.queue.append((end, "sky", {**self.about, "t": round(end, 6), "at": [round(p, 2) for p in self.at], "v": [round(v, 3) for v in velocity]}))
            self.due = end + self.every

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        e, n, h = self.at
        k = 1000 / self.scale
        return {"east": e, "north": n, "height": h, "distance": math.sqrt(e * e + n * n + h * h), "bearing": compass(e, n), "heading": self.course % 360, "x": e * k, "y": 1000 + h * k, "z": -n * k}


# -- the radar ---------------------------------------------------------------------------------------------------------------------------
class Radar(_Quiet):
    """A pulse radar behind an antenna: it adds up the echoes of a few pulses to a line and finds what stands out of the noise."""
    inputs = ("azimuth", "elevation", "on")
    outputs = ("bearing", "distance", "snr", "count", "lines", "noise", "mean_power")
    event_inputs = ("beam", "sky")
    event_outputs = ("video", "plots")
    text_outputs = ("video",)
    units = {"azimuth": "deg", "elevation": "deg", "on": "1", "bearing": "deg", "distance": "m", "snr": "dB", "count": "1", "lines": "1", "noise": "dB", "mean_power": "W"}

    def __init__(self, frequency: float = 9.4, power: float = 10000.0, pulse: float = 0.5, prf: float = 1500.0, pulses: int = 12, reach: float = 30000.0, noise_figure: float = 4.0, losses: float = 4.0, false_alarm: float = 1e-6,
                 moving_only: int = 1, clutter: float = 35.0, measure: str = "scan", nearest: float = 500.0, mast: float = 15.0, east: float = 0.0, north: float = 0.0, seed: int = 1) -> None:
        """``frequency`` in GHz, ``power`` in W, ``pulse`` in µs, ``prf`` in Hz; ``pulses`` for a line; ``reach`` of the screen in m; ``moving_only``: what does not
        move is taken out; ``clutter``: echo of the ground at 1 km, dB over the noise, 0: none; ``measure``: scan (the middle of what the beam
        swept over) or monopulse (each line for itself); ``nearest``: what is closer is not looked at, m; ``mast``: height of the antenna in m."""
        if measure not in ("scan", "monopulse"):
            raise ValueError("a direction is measured by scan or by monopulse")
        if min(frequency, power, pulse, prf, reach) <= 0 or not 1 <= pulses <= 4096 or not 1e-12 <= false_alarm <= 0.01:
            raise ValueError("frequency, power, pulse, pulse rate and reach above 0, 1 to 4096 pulses, false alarms of 1e-12 to 0.01")
        if pulse * 1e-6 * prf >= 0.5:
            raise ValueError("the pulses take half of the time or more")
        self.f, self.power, self.pulse, self.prf, self.pulses, self.reach = frequency * 1e9, float(power), pulse * 1e-6, float(prf), int(pulses), float(reach)
        self.figure, self.losses, self.wrong, self.moving_only, self.clutter, self.monopulse = float(noise_figure), float(losses), float(false_alarm), bool(moving_only), float(clutter), measure == "monopulse"
        self.place, self.rng, self.seed = (float(east), float(north), float(mast)), np.random.default_rng(int(seed)), int(seed)
        self.nearest = max(0.0, float(nearest))
        self.clear = beams.C0 / (2 * self.prf)                                                 # an echo from beyond comes after the next pulse
        self.cell = max(beams.C0 * self.pulse / 2, self.reach / 1024)
        self.cells = max(8, math.ceil(self.reach / self.cell))
        self.middle = (np.arange(self.cells) + 0.5) * self.cell
        around = 12 * self.pulses                        # the noise is measured beside each cell: a few more dB for few samples
        self.limit = beams.threshold(self.pulses, self.wrong) * (around * (self.wrong ** (-1 / around) - 1)) / -math.log(self.wrong)
        self.beam: dict[str, Any] | None = None
        self.sky: dict[str, dict[str, Any]] = {}
        self.glitter: dict[str, tuple[float, float]] = {}
        self.due, self.queue, self.line, self.before, self.open, self.found, self.last, self.lift = 0.0, [], 0, None, [], 0, (0.0, 0.0, 0.0), 0.0

    def receive(self, t: float, port: str, payload: Any) -> None:
        if isinstance(payload, dict):
            if port == "beam":
                self.beam = {**payload, **{k: np.asarray(payload[k], float) for k in ("off", "db", "u", "v") if k in payload}}
                if payload["kind"] == "antenna":
                    self.beam["db"] = self.beam["db"].reshape(180 // payload["step"] + 1, -1)
            elif port == "sky" and "id" in payload:
                self.sky[payload["id"]] = payload

    def advance(self, start: float, end: float, u: U) -> None:
        look = (u.get("azimuth", 0.0), u.get("elevation", 0.0))
        dwell = self.pulses / self.prf
        while self.due + dwell <= end + 1e-9:
            self.due += dwell
            if u.get("on", 1.0) > 0.5 and self.beam is not None:
                was = self.before if self.before is not None else look[0]
                self._line(self.due, was + wrap(look[0] - was) / 2, look[1])
                self.before = look[0]
            else:
                self.before = None

    # -- directions
    def _gain(self, d: tuple[float, float, float], frame: tuple[Any, ...]) -> float:
        """dBi towards the unit vector ``d`` (east, north, up)."""
        right, up, out = (sum(a * b for a, b in zip(d, axis)) for axis in frame)
        b = self.beam
        if b["kind"] == "dish":
            off = math.degrees(math.asin(min(1.0, math.hypot(right, up * b["squeeze"])))) if out > 0 else 90.0
            return b["gain"] + float(np.interp(off, b["off"], b["db"])) - (10.0 if out < 0 else 0.0)
        if b["kind"] == "antenna":
            x, y = (math.degrees(math.atan2(right, out)) + 180) / b["step"], (math.degrees(math.asin(max(-1.0, min(1.0, up)))) + 90) / b["step"]
            i, j, n = int(x), min(int(y), len(b["db"]) - 2), b["db"].shape[1]
            low, high = ((1 - x + i) * b["db"][j + k, i % n] + (x - i) * b["db"][j + k, (i + 1) % n] for k in (0, 1))
            return b["gain"] + float(low + (high - low) * (y - j))
        if out <= 0:
            return b["gain"] - 60.0
        return b["gain"] + max(-60.0, float(np.interp(right, LINE, b["u"])) + float(np.interp(up, LINE, b["v"])))

    @staticmethod
    def _frame(az: float, el: float) -> tuple[Any, ...]:
        a, e = math.radians(az), math.radians(el)
        s, c, p, q = math.sin(a), math.cos(a), math.sin(e), math.cos(e)
        return (c, -s, 0.0), (-s * p, -c * p, q), (s * q, c * q, p)

    def _line(self, t: float, az: float, el: float) -> None:
        frame, lam = self._frame(az, el), beams.C0 / self.f
        b = self.beam
        if b["kind"] == "array":                         # where its beam stands in the world
            u, v = b["u0"], b["v0"]
            w = math.sqrt(max(0.0, 1 - u * u - v * v))
            beam = [u * r + v * p + w * o for r, p, o in zip(*frame)]
        else:
            beam = list(frame[2])
        toward, lifted = compass(beam[0], beam[1]), math.degrees(math.asin(max(-1.0, min(1.0, beam[2]))))
        signal, noise, near = np.zeros(self.cells), 1.0, []
        for one in self.sky.values():
            at = [p + v * (t - one["t"]) for p, v in zip(one["at"], one["v"])]
            e, n, h = (p - q for p, q in zip(at, self.place))
            r = math.sqrt(e * e + n * n + h * h)
            if r < 1 or r > beams.horizon(self.place[2], at[2]):
                continue
            h -= r * r / (2 * beams.EARTH)
            gain = self._gain((e / r, n / r, h / r), frame)
            if one["jam"]:
                noise += one["jam"] * 1e-6 * 10 ** (gain / 10) * (lam / (4 * math.pi * r)) ** 2 / (beams.BOLTZMANN * 290 * 10 ** ((self.figure + self.losses) / 10))
            if not one["rcs"]:
                continue
            strong = 1.0
            if not one["steady"]:
                strong, until = self.glitter.get(one["id"], (1.0, -1.0))
                if t > until:                            # another turn: it shows another side
                    strong = float(self.rng.exponential())
                if gain > b["gain"] - 10 or t > until:
                    self.glitter[one["id"]] = (strong, t + 0.3)
            snr = 10 ** (float(beams.echo_snr(self.power, gain, self.f, one["rcs"], r, self.pulse, self.figure, self.losses)) / 10) * strong
            if self.moving_only:                         # each pulse less the one before. Uneven pauses: no speed is quite invisible but standing still
                closing = -sum(p * v for p, v in zip((e, n, h), one["v"])) / r
                snr *= sum(math.sin(2 * math.pi * closing / lam / self.prf * k) ** 2 for k in STAGGER) * 2 / len(STAGGER)
            seen = r % self.clear
            if seen < self.pulse * beams.C0 / 2:         # it is sending just then
                continue
            place = seen / self.cell - 0.5
            for i in (math.floor(place), math.floor(place) + 1):
                if 0 <= i < self.cells:
                    signal[i] += snr * (1 - abs(place - i)) ** 2
            if gain > b["gain"] - 6:
                near.append((seen, wrap(compass(e, n) - toward), snr))
        if self.clutter > 0:                             # the ground: always the same for the same direction
            spot = np.random.default_rng([self.seed, int(toward / max(0.2, b["width"] / 2))])
            ground = 10 ** (self.clutter / 10) * (1000 / np.maximum(self.middle, 200)) ** 3 * spot.exponential(size=self.cells) * (self.middle < beams.horizon(self.place[2], 5.0))
            down = max(0.0, lifted / max(0.5, b["width"]))
            signal = signal + ground * 10 ** (-min(6.0, 2.4 * down * down) - (5.0 if self.moving_only else 0.0))                         # a beam that looks up sees less of it
        k = self.pulses
        wave = np.sqrt(k * signal / noise) + (self.rng.standard_normal(self.cells) + 1j * self.rng.standard_normal(self.cells)) / math.sqrt(2)
        power = (np.abs(wave) ** 2 + (self.rng.gamma(k - 1, 1.0, self.cells) if k > 1 else 0.0)) / k
        self.line, self.lift = self.line + 1, 10 * math.log10(noise)
        self._send(t, toward, lifted, power * noise, self._detect(t, toward, lifted, power, near))

    def _send(self, t: float, az: float, el: float, power: np.ndarray, plots: list[dict[str, Any]]) -> None:
        step = math.ceil(self.cells / 256)
        rows = power if step == 1 else np.pad(power, (0, -self.cells % step)).reshape(-1, step).max(axis=1)
        level = np.clip((10 * np.log10(np.maximum(rows, 1e-6)) + 10) * 4, 0, 255).astype(np.uint8)
        self.queue.append((t, "video", {"line": self.line, "az": round(az, 3), "el": round(el, 2), "wide": self.beam["width"], "range": self.reach, "last": round(len(rows) * step * self.cell, 1), "db": level.tobytes().hex(), "plots": plots}))

    # -- finding things
    def _detect(self, t: float, az: float, el: float, power: np.ndarray, near: list[tuple[float, float, float]]) -> list[dict[str, Any]]:
        guard, side = 2, 12
        total = np.concatenate([[0.0], np.cumsum(power)])
        i = np.arange(self.cells)
        a0, a1 = np.maximum(i - guard - side, 0), np.maximum(i - guard, 0)
        b0, b1 = np.minimum(i + guard + 1, self.cells), np.minimum(i + guard + 1 + side, self.cells)
        left, right = (total[a1] - total[a0]) / np.maximum(a1 - a0, 1), (total[b1] - total[b0]) / np.maximum(b1 - b0, 1)
        level = np.maximum(np.where(a1 > a0, left, right), np.where(b1 > b0, right, left))        # the louder side: it holds at the edge of an area
        hits = np.nonzero((power > level * self.limit) & (self.middle >= self.nearest))[0]
        for c in hits:
            if (c and power[c - 1] > power[c]) or (c + 1 < self.cells and power[c + 1] >= power[c]):
                continue
            strong = float(power[c] / level[c])
            rows = [j for j in (c - 1, c, c + 1) if 0 <= j < self.cells]
            extra = [max(0.0, math.sqrt(power[j] / level[c]) - 1) for j in rows]
            distance = float(sum(self.middle[j] * w for j, w in zip(rows, extra)) / max(sum(extra), 1e-9))
            bearing = az
            if self.monopulse:                           # sum and difference of two halves of the antenna tell how far beside the middle it is
                for seen, off, snr in near:
                    if abs(seen - distance) < 1.5 * self.cell:
                        bearing = az + off + float(self.rng.standard_normal()) * self.beam["width"] / (1.6 * math.sqrt(2 * max(1.0, snr * self.pulses)))
                        break
            for group in self.open:
                if abs(group["r"] / group["w"] - distance) < 1.6 * self.cell and self.line - group["line"] <= 3:
                    break
            else:
                group = {"w": 0.0, "r": 0.0, "a": 0.0, "e": 0.0, "from": bearing, "start": t, "hits": 0, "best": 0.0}
                self.open.append(group)
            group.update(line=self.line, t=t, hits=group["hits"] + 1, best=max(group["best"], strong), w=group["w"] + strong, r=group["r"] + strong * distance, a=group["a"] + strong * wrap(bearing - group["from"]), e=group["e"] + strong * el)
        done = [g for g in self.open if self.line - g["line"] > 3 or t - g["start"] > 0.25]
        plots: list[dict[str, Any]] = []
        if done:
            self.open = [g for g in self.open if g not in done]
            plots = [{"az": round((g["from"] + g["a"] / g["w"]) % 360, 3), "el": round(g["e"] / g["w"], 2), "range": round(g["r"] / g["w"], 1), "snr": round(10 * math.log10(max(g["best"] - 1, 1e-3)), 1), "hits": g["hits"], "t": round(g["t"], 4)} for g in done]
            self.found += len(plots)
            best = max(plots, key=lambda p: p["snr"])
            self.last = (best["az"], best["range"], best["snr"])
            self.queue.append((t, "plots", {"frame": self.found, "plots": plots}))
        return plots

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"bearing": self.last[0], "distance": self.last[1], "snr": self.last[2], "count": float(self.found), "lines": float(self.line), "noise": self.lift, "mean_power": self.power * self.pulse * self.prf * float(u.get("on", 1.0) > 0.5)}


class Tracker(_Quiet):
    """Makes tracks of the radar's plots: which belong together, and where each thing goes and how fast."""
    inputs = ("select",)
    outputs = ("count", "found", "bearing", "distance", "speed", "course", "age")
    event_inputs = ("plots",)
    event_outputs = text_outputs = ("tracks",)
    units = {"select": "1", "count": "1", "found": "1", "bearing": "deg", "distance": "m", "speed": "m/s", "course": "deg", "age": "s"}

    def __init__(self, fastest: float = 400.0, gate: float = 400.0, smooth: float = 0.5, confirm: int = 3, forget: float = 9.0) -> None:
        """``fastest``: m/s that a target can do; ``gate``: m beside the expected place that still belong to it; ``smooth``: weight of a new plot, 0.05 to 1;
        ``confirm``: plots until it counts; ``forget``: s without a plot until it is dropped."""
        self.fastest, self.gate, self.alpha, self.confirm, self.forget = float(fastest), float(gate), _between(smooth, 0.05, 1, "smooth"), int(confirm), _between(forget, 0.05, 1e4, "forget")
        self.beta = self.alpha ** 2 / (2 - self.alpha)                                         # the pair that Benedict and Bordner found best
        self.rows: list[dict[str, Any]] = []
        self.next, self.queue, self.now = 1, [], 0.0

    def receive(self, t: float, port: str, payload: Any) -> None:
        for p in payload.get("plots", ()) if isinstance(payload, dict) else ():
            self._plot(float(p["t"]), float(p["range"]) * math.sin(math.radians(p["az"])), float(p["range"]) * math.cos(math.radians(p["az"])))
        self._tell(t)

    def _plot(self, t: float, e: float, n: float) -> None:
        best, near = None, math.inf
        for r in self.rows:
            h = t - r["t"]
            if h <= 0:
                continue
            off = math.hypot(e - r["e"] - r["ve"] * h, n - r["n"] - r["vn"] * h)
            if off < (self.gate + self.fastest * h if r["hits"] < 2 else self.gate) and off < near:
                best, near = r, off
        if best is None:
            self.rows.append({"id": 0, "t": t, "e": e, "n": n, "ve": 0.0, "vn": 0.0, "hits": 1, "born": t})
            return
        h = t - best["t"]
        if best["hits"] == 1:                            # two places make a speed
            k = 1 / max(h, math.hypot(e - best["e"], n - best["n"]) / self.fastest)
            best.update(ve=(e - best["e"]) * k, vn=(n - best["n"]) * k, e=e, n=n)
        else:
            pe, pn = best["e"] + best["ve"] * h, best["n"] + best["vn"] * h
            best.update(e=pe + self.alpha * (e - pe), n=pn + self.alpha * (n - pn), ve=best["ve"] + self.beta * (e - pe) / h, vn=best["vn"] + self.beta * (n - pn) / h)
        best["t"], best["hits"] = t, best["hits"] + 1
        if best["hits"] >= self.confirm and not best["id"]:
            best["id"], self.next = self.next, self.next + 1

    def _known(self) -> list[dict[str, Any]]:
        return [r for r in self.rows if r["id"]]

    def _tell(self, t: float) -> None:
        self.queue.append((t, "tracks", {"tracks": [{"id": r["id"], "t": round(r["t"], 4), "east": round(r["e"], 1), "north": round(r["n"], 1), "ve": round(r["ve"], 2), "vn": round(r["vn"], 2), "hits": r["hits"]} for r in self._known()]}))

    def advance(self, start: float, end: float, u: U) -> None:
        self.now = end
        kept = [r for r in self.rows if end - r["t"] <= self.forget]
        if len(kept) < len(self.rows):
            self.rows = kept
            self._tell(end)

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        rows, want = self._known(), int(round(u.get("select", 0.0)))
        out = {"count": float(len(rows)), "found": 0.0, "bearing": 0.0, "distance": 0.0, "speed": 0.0, "course": 0.0, "age": 0.0}
        at = [(r["e"] + r["ve"] * (t - r["t"]), r["n"] + r["vn"] * (t - r["t"]), r) for r in rows if not want or r["id"] == want]
        if at:                                           # 0: the nearest
            e, n, r = min(at, key=lambda q: math.hypot(q[0], q[1]))
            out.update(found=float(r["id"]), bearing=compass(e, n), distance=math.hypot(e, n), speed=math.hypot(r["ve"], r["vn"]), course=compass(r["ve"], r["vn"]), age=t - r["born"])
        return out


# -- programs that move the beam ---------------------------------------------------------------------------------------------------------
class TurnProgram(_Quiet):
    """Turns a dish: round and round (mode 0), to and fro over a sector (1), or after a track (2)."""
    inputs = ("mode", "rpm", "low", "high", "azimuth", "found", "bearing")
    outputs = ("speed", "state")
    units = {"mode": "1", "rpm": "rpm", "low": "deg", "high": "deg", "azimuth": "deg", "found": "1", "bearing": "deg", "speed": "rpm", "state": "1"}

    def __init__(self, rpm: float = 24.0, low: float = -30.0, high: float = 60.0, fastest: float = 30.0, eager: float = 1.0) -> None:
        """The speed and the sector where nothing is wired to those pins; ``fastest`` in rpm; ``eager``: rpm for each degree it is off, when it follows."""
        self.rpm, self.low, self.high, self.fastest, self.eager = rpm, low, high, abs(fastest), eager
        self.queue: list[Any] = []
        self.way, self.speed, self.state = 1.0, 0.0, 0.0

    def advance(self, start: float, end: float, u: U) -> None:
        mode, rpm, az = round(u.get("mode", 0.0)), abs(u.get("rpm", self.rpm)), u.get("azimuth", 0.0)
        self.state = float(mode)
        if mode == 2 and u.get("found", 0.0) > 0.5:
            self.speed = self.eager * wrap(u.get("bearing", 0.0) - az)
        elif mode == 1:
            low, high = u.get("low", self.low), u.get("high", self.high)
            off, half = wrap(az - (low + high) / 2), max(1.0, abs(high - low) / 2)
            if abs(off) > half:
                self.way = -1.0 if off > 0 else 1.0
            self.speed = self.way * rpm
        else:                                            # nothing to follow: it searches
            self.state = 0.0
            self.speed = u.get("rpm", self.rpm)
        self.speed = max(-self.fastest, min(self.fastest, self.speed))

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"speed": self.speed, "state": self.state}


class BeamProgram(_Quiet):
    """Moves the beam of an array from place to place: row by row (mode 0), the same with a look at a track in between (1), or on the track only (2)."""
    inputs = ("mode", "found", "bearing", "panel")
    outputs = ("azimuth", "elevation", "scans", "state")
    units = {"mode": "1", "found": "1", "bearing": "deg", "panel": "deg", "azimuth": "deg", "elevation": "deg", "scans": "1", "state": "1"}

    def __init__(self, low: float = -50.0, high: float = 50.0, step: float = 5.0, rows: int = 1, row_step: float = 10.0, elevation: float = 4.0, dwell: float = 0.02, revisit: float = 0.5) -> None:
        """From ``low`` to ``high`` in steps of ``step`` degrees, ``rows`` of them ``row_step`` apart from ``elevation`` up; ``dwell``: s at each place; ``revisit``: s
        between two looks at the track."""
        if not (0 < step <= 90 and low <= high and 1 <= rows <= 50 and dwell > 0 and revisit > 0):
            raise ValueError("a step above 0, low below high, 1 to 50 rows, times above 0")
        self.places = [(float(a), elevation + r * row_step) for r in range(int(rows)) for a in np.arange(low, high + step / 1000, step)]
        self.base, self.dwell, self.revisit = float(elevation), float(dwell), float(revisit)
        self.at, self.due, self.look, self.scans, self.now, self.state, self.queue = -1, 0.0, 0.0, 0, self.places[0], 0.0, []

    def advance(self, start: float, end: float, u: U) -> None:
        if end + 1e-9 < self.due:
            return
        self.due = end + self.dwell
        mode, off = round(u.get("mode", 0.0)), wrap(u.get("bearing", 0.0) - u.get("panel", 0.0))
        if mode and u.get("found", 0.0) > 0.5 and abs(off) < 80 and (mode == 2 or end >= self.look):
            self.now, self.look, self.state = (off, self.base), end + self.revisit, 1.0
            return
        self.at += 1
        if self.at >= len(self.places):
            self.at, self.scans = 0, self.scans + 1
        self.now, self.state = self.places[self.at], 0.0

    def output(self, t: float, x: list[float], u: U) -> dict[str, float]:
        return {"azimuth": self.now[0], "elevation": self.now[1], "scans": float(self.scans), "state": self.state}
