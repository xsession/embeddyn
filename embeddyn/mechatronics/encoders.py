"""Motor and position encoders: what a controller really measures of a shaft, and how it gets a speed out of it.

Kinds (``KINDS``):

- ``incremental``: an optical or magnetic quadrature encoder, ``ppr`` lines a revolution, A and B a quarter period
  apart, an index pulse Z once a turn; counted x1, x2 or x4 (``decoding``). ``linear``: a linear scale, ``pitch`` metres
  a line, the input a position in metres.
- ``hall``: the three hall sensors of a BLDC motor (U, V, W 120° apart): 6 states an electrical turn, ``pole_pairs``
  electrical turns a mechanical one.
- ``absolute``: a single-turn word of ``bits`` (SPI, SSI, BiSS, I2C, PWM magnetic encoders), with ``multiturn_bits``
  of turn counter; read with a ``latency``.
- ``sincos``: an analog sin/cos encoder, ``periods`` a turn, interpolated by an ADC of ``adc_bits`` with the signal's
  ``amplitude``, offsets, gain mismatch and phase error.
- ``resolver``: a resolver (``pole_pairs`` speed) through a resolver-to-digital converter of ``adc_bits``: the
  sin/cos envelopes, the same errors.

Every kind can sit behind a gearbox (``gear_ratio``: the encoder on the motor, the input the output shaft), have an
``eccentricity`` (a once-a-turn angle error, rad) and ``noise`` on the analog signals.

Speed from the position, once every sample time ``period`` (``SPEEDS``):

- ``difference``: the M method, (θ[k] − θ[k−1]) / Ts: resolution 2π / (counts·Ts), poor at low speed;
- ``period``: the T method, the time between the last two edges (a capture timer, exact edge times): fine at low
  speed, a ``timeout`` without an edge reads 0;
- ``filtered``: the difference through a first-order low-pass of ``tau``;
- ``pll``: a tracking observer (a PLL on the angle) of ``bandwidth``: θ̂ and ω̂ follow the measured angle, the usual
  estimator of servo drives.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

TAU = 2 * math.pi

KINDS: dict[str, dict[str, Any]] = {
    "incremental": {"title": "Incremental (quadrature A/B/Z)", "parameters": {"ppr": 500, "decoding": 4, "index": 1, "linear": 0, "pitch": 20e-6}},
    "hall": {"title": "Hall sensors (BLDC U/V/W)", "parameters": {"pole_pairs": 4}},
    "absolute": {"title": "Absolute (SPI / SSI / BiSS / I2C word)", "parameters": {"bits": 14, "multiturn_bits": 0, "latency": 0.0}},
    "sincos": {"title": "Sin/cos analog (interpolated)", "parameters": {"periods": 512, "adc_bits": 12, "amplitude": 0.5, "offset": 0.0,
                                                                         "gain_mismatch": 0.0, "phase_error": 0.0}},
    "resolver": {"title": "Resolver (with an R/D converter)", "parameters": {"pole_pairs": 1, "adc_bits": 12, "amplitude": 1.0, "offset": 0.0,
                                                                             "gain_mismatch": 0.0, "phase_error": 0.0}},
}
COMMON = {"gear_ratio": 1.0, "eccentricity": 0.0, "noise": 0.0}
SPEEDS = {"difference": "difference (M method)", "period": "edge period (T method)", "filtered": "difference, low-pass filtered",
          "pll": "tracking observer (PLL)"}

# encoders you meet on motors, by class (the numbers of the kind, not one maker's part)
PRESETS: dict[str, dict[str, Any]] = {
    "incremental_500": {"name": "Optical incremental encoder, 500 lines", "kind": "incremental", "ppr": 500, "decoding": 4, "index": 1,
                        "note": "the HEDS-5500 / E6B2 class: A, B and Z to a timer in encoder mode"},
    "incremental_2048": {"name": "Optical incremental encoder, 2048 lines", "kind": "incremental", "ppr": 2048, "decoding": 4, "index": 1,
                         "note": "servo-motor class: 8192 counts a turn"},
    "gearmotor_hall_11": {"name": "Gearmotor hall encoder, 11 pulses (1:30 gearbox)", "kind": "incremental", "ppr": 11, "decoding": 4,
                          "index": 0, "gear_ratio": 30.0,
                          "note": "the magnetic encoder on the back of JGB37 / N20 gearmotors: 11 pulses a motor turn, 1320 counts an output turn"},
    "hall_bldc_4pp": {"name": "BLDC hall sensors, 4 pole pairs", "kind": "hall", "pole_pairs": 4,
                      "note": "24 states a turn: commutation, and a coarse speed"},
    "absolute_14bit": {"name": "Magnetic absolute encoder, 14 bits (SPI)", "kind": "absolute", "bits": 14, "latency": 100e-6,
                       "note": "the AS5047 / MA730 class: an on-axis magnet, read over SPI"},
    "absolute_12bit": {"name": "Magnetic absolute encoder, 12 bits (I2C)", "kind": "absolute", "bits": 12, "latency": 1e-3, "noise": 0.0,
                       "note": "the AS5600 class: I2C, slow enough that the reading lags"},
    "absolute_multiturn_23bit": {"name": "Absolute multiturn encoder, 23 + 16 bits (BiSS/SSI)", "kind": "absolute", "bits": 23,
                                 "multiturn_bits": 16, "latency": 20e-6, "note": "servo-motor class, counts turns while off"},
    "sincos_512": {"name": "Sin/cos encoder, 512 periods (1 Vpp)", "kind": "sincos", "periods": 512, "adc_bits": 12, "amplitude": 0.5,
                   "note": "interpolated by the MCU's ADC"},
    "resolver_1x": {"name": "Resolver, 1 pole pair (R/D converter 12 bits)", "kind": "resolver", "pole_pairs": 1, "adc_bits": 12,
                    "note": "robust, for harsh drives"},
    "linear_scale_5um": {"name": "Linear scale, 20 µm pitch (5 µm counts)", "kind": "incremental", "ppr": 1, "linear": 1, "pitch": 20e-6,
                         "decoding": 4, "index": 0, "note": "a glass or magnetic scale on a linear axis: positions in metres"},
}


class EncoderError(ValueError):
    pass


def normal(spec: dict[str, Any]) -> dict[str, Any]:
    """The full description: a preset's values under the ones given, the kind's defaults under those."""
    spec = dict(spec or {})
    preset = spec.get("preset")
    if preset:
        if preset not in PRESETS:
            raise EncoderError(f"no encoder preset {preset!r}")
        spec = {**PRESETS[preset], **{k: v for k, v in spec.items() if k != "name" or v}}
    kind = str(spec.get("kind") or "incremental")
    if kind not in KINDS:
        raise EncoderError(f"no encoder kind {kind!r}: {', '.join(KINDS)}")
    out: dict[str, Any] = {"kind": kind}
    for key, default in {**KINDS[kind]["parameters"], **COMMON}.items():
        value = spec.get(key, default)
        try:
            out[key] = float(value)
        except (TypeError, ValueError):
            raise EncoderError(f"{key}: a number") from None
    for key in ("preset", "name", "note"):
        if spec.get(key):
            out[key] = spec[key]
    speed = str(spec.get("speed") or "difference")
    if speed not in SPEEDS:
        raise EncoderError(f"no speed method {speed!r}: {', '.join(SPEEDS)}")
    out["speed"] = speed
    out["tau"] = float(spec.get("tau", 0.005))
    out["bandwidth"] = float(spec.get("bandwidth", 200.0))
    out["timeout"] = float(spec.get("timeout", 0.05))
    if out["gear_ratio"] <= 0:
        raise EncoderError("the gear ratio must be above 0")
    if kind == "incremental":
        if out["ppr"] < 1 or out["decoding"] not in (1.0, 2.0, 4.0):
            raise EncoderError("an incremental encoder: at least 1 line, decoded x1, x2 or x4")
        if out["linear"] and out["pitch"] <= 0:
            raise EncoderError("a linear scale: its pitch above 0")
    if kind in ("hall", "resolver") and out["pole_pairs"] < 1:
        raise EncoderError("at least 1 pole pair")
    if kind == "absolute" and not (1 <= out["bits"] <= 32 and 0 <= out["multiturn_bits"] <= 32):
        raise EncoderError("an absolute encoder: 1 to 32 bits, a turn counter of 0 to 32 bits")
    if kind in ("sincos", "resolver") and not (out.get("periods", 1) >= 1 and 4 <= out["adc_bits"] <= 24 and out["amplitude"] > 0):
        raise EncoderError("an analog encoder: at least 1 period, an ADC of 4 to 24 bits, an amplitude above 0")
    for key in ("tau", "bandwidth", "timeout"):
        if out[key] <= 0:
            raise EncoderError(f"{key} must be above 0")
    return out


def counts_per_unit(spec: dict[str, Any]) -> float:
    """Counts (the smallest step it tells apart) a turn of the input, or a metre for a linear scale."""
    k, g = spec["kind"], spec["gear_ratio"]
    if k == "incremental":
        return spec["decoding"] / spec["pitch"] if spec["linear"] else spec["ppr"] * spec["decoding"] * g
    if k == "hall":
        return 6 * spec["pole_pairs"] * g
    if k == "absolute":
        return 2 ** spec["bits"] * g
    periods = spec["periods"] if k == "sincos" else spec["pole_pairs"]
    return periods * 2 ** spec["adc_bits"] * g / 4          # an atan2 of ADC words resolves about 2^bits/4 steps a period


def unit_angle(spec: dict[str, Any]) -> float:
    """The input's angle (or length) of one full cycle: 2π, or a metre for a linear scale."""
    return 1.0 if spec["kind"] == "incremental" and spec["linear"] else TAU


def resolution(spec: dict[str, Any]) -> float:
    """The smallest step of the measured position, in rad (or m)."""
    return unit_angle(spec) / counts_per_unit(spec)


@dataclass
class Reading:
    position: float                  # the measured position (rad or m), unwrapped
    count: int                       # the counter (incremental, hall sectors), the word (absolute), the interpolated count (analog)
    signals: dict[str, float] = field(default_factory=dict)   # a, b, z, u, v, w, sin, cos, word, turns


class Encoder:
    """One encoder on a shaft. ``read(angle, t)`` with the true input angle (rad, or m) gives what it reports;
    the times must not go back. The speed comes from ``speed(t)`` once a sample."""

    def __init__(self, spec: dict[str, Any], seed: int = 1) -> None:
        import random
        self.spec = normal(spec)
        self.rng = random.Random(seed)
        self.reset()

    def reset(self) -> None:
        self.t_last: float | None = None
        self.theta_last = 0.0
        self.count_last: int | None = None
        self.edges: list[float] = []             # the times of the last edges (a capture timer)
        self.edge_sign = 0
        self.history: list[tuple[float, float]] = []   # (t, true angle) for the latency
        self.unwrap_last: float | None = None
        self.unwrap_turns = 0
        self.pos_prev: float | None = None
        self.speed_value = 0.0
        self.pll = [0.0, 0.0]                    # θ̂, ω̂
        self.sample_t: float | None = None

    # -- the sensor --------------------------------------------------------------------------------------------------
    def _shaft(self, angle: float) -> float:
        s = self.spec
        a = angle * s["gear_ratio"]
        if s["eccentricity"]:
            a += s["eccentricity"] * math.sin(angle)
        return a

    def _count(self, angle: float) -> int:
        s = self.spec
        a = self._shaft(angle)
        if s["kind"] == "incremental":
            per = (1.0 / s["pitch"]) if s["linear"] else s["ppr"] / TAU
            return math.floor(a * per * s["decoding"] + 1e-9)
        if s["kind"] == "hall":
            return math.floor(a * s["pole_pairs"] * 6 / TAU + 1e-9)
        return 0

    def read(self, angle: float, t: float) -> Reading:
        s = self.spec
        k = s["kind"]
        if self.t_last is not None and t < self.t_last - 1e-15:
            raise EncoderError("time went back")
        signals: dict[str, float] = {}
        if k in ("incremental", "hall"):
            count = self._count(angle)
            if self.count_last is not None and count != self.count_last and self.t_last is not None:
                # the edges crossed since the last read, at the times the angle crossed them (linear in between)
                steps = count - self.count_last
                sign = 1 if steps > 0 else -1
                span = angle - self.theta_last
                for i in range(1, abs(steps) + 1):
                    edge_count = self.count_last + (i if sign > 0 else -i + 1)
                    target = self._angle_of(edge_count)
                    f = (target - self.theta_last) / span if span else 1.0
                    self.edges.append(self.t_last + min(1.0, max(0.0, f)) * (t - self.t_last))
                if sign != self.edge_sign:
                    self.edges = self.edges[-1:]
                self.edge_sign = sign
                self.edges = self.edges[-3:]
            self.count_last = count
            a = self._shaft(angle)
            if k == "incremental":
                per = (1.0 / s["pitch"]) if s["linear"] else s["ppr"] / TAU
                phase = (a * per) % 1.0
                signals.update(a=1.0 if phase < 0.5 else 0.0, b=1.0 if (phase - 0.25) % 1.0 < 0.5 else 0.0)
                if s["index"] and not s["linear"]:
                    signals["z"] = 1.0 if (a % TAU) * per < 0.25 else 0.0
                position = count / (per * s["decoding"]) / s["gear_ratio"]
            else:
                e = (a * s["pole_pairs"]) % TAU
                signals.update(u=1.0 if math.sin(e) >= 0 else 0.0, v=1.0 if math.sin(e - TAU / 3) >= 0 else 0.0,
                               w=1.0 if math.sin(e + TAU / 3) >= 0 else 0.0)
                position = count * TAU / (6 * s["pole_pairs"]) / s["gear_ratio"]
            reading = Reading(position, count, signals)
        elif k == "absolute":
            self.history.append((t, angle))
            seen = angle
            if s["latency"] > 0:
                cutoff = t - s["latency"]
                while len(self.history) > 2 and self.history[1][0] <= cutoff:
                    self.history.pop(0)
                (t0, a0), (t1, a1) = self.history[0], self.history[min(1, len(self.history) - 1)]
                seen = a0 if t1 <= t0 or cutoff <= t0 else a0 + (a1 - a0) * min(1.0, (cutoff - t0) / (t1 - t0))
            a = self._shaft(seen)
            steps = 2 ** int(s["bits"])
            raw = math.floor(a / TAU * steps + 1e-9)
            word = raw % steps
            turns = raw // steps
            if s["multiturn_bits"]:
                turns_word = turns % (2 ** int(s["multiturn_bits"]))
                signals.update(turns=float(turns_word))
            signals.update(word=float(word))
            single = word * TAU / steps
            position = self._unwrap(single, multiturn=turns if s["multiturn_bits"] else None) / s["gear_ratio"]
            reading = Reading(position, int(word), signals)
        else:                                       # sincos, resolver
            a = self._shaft(angle)
            periods = s["periods"] if k == "sincos" else s["pole_pairs"]
            e = a * periods
            amp, off = s["amplitude"], s["offset"]
            noise = (lambda: self.rng.gauss(0.0, s["noise"])) if s["noise"] else (lambda: 0.0)
            sin_v = amp * (1 + s["gain_mismatch"]) * math.sin(e) + off + noise()
            cos_v = amp * math.cos(e + s["phase_error"]) + noise()
            full = 2 ** int(s["adc_bits"])
            scale = 2.0 * max(amp * (1 + abs(s["gain_mismatch"])) + abs(off), 1e-12) * 1.1
            q = lambda v: round(v / scale * full) * scale / full    # noqa: E731
            sq, cq = q(sin_v), q(cos_v)
            signals.update(sin=sq, cos=cq)
            electrical = math.atan2(sq, cq) % TAU
            single = self._unwrap_periodic(electrical, e)          # the period counter (sincos counts A/B of the squared signals)
            position = single / periods / s["gear_ratio"]
            reading = Reading(position, int(math.floor(position * counts_per_unit(s) / TAU)), signals)
        self.t_last, self.theta_last = t, angle
        return reading

    def _angle_of(self, count: int) -> float:
        """The input angle where the counter steps to ``count`` (the edge's place)."""
        s = self.spec
        if s["kind"] == "incremental":
            per = (1.0 / s["pitch"]) if s["linear"] else s["ppr"] / TAU
            a = count / (per * s["decoding"])
        else:
            a = count * TAU / (6 * s["pole_pairs"])
        return a / s["gear_ratio"]                  # eccentricity left out here

    def _unwrap(self, single: float, multiturn: int | None = None) -> float:
        if multiturn is not None:
            return multiturn * TAU + single
        if self.unwrap_last is not None:
            jump = single - self.unwrap_last
            if jump > math.pi:
                self.unwrap_turns -= 1
            elif jump < -math.pi:
                self.unwrap_turns += 1
        self.unwrap_last = single
        return self.unwrap_turns * TAU + single

    def _unwrap_periodic(self, electrical: float, true_electrical: float) -> float:
        # the period counter of a sin/cos encoder counts the squared signals' edges: it knows the whole periods
        whole = math.floor(true_electrical / TAU)
        frac = true_electrical / TAU - whole
        measured = electrical / TAU
        if measured - frac > 0.5:
            whole -= 1
        elif frac - measured > 0.5:
            whole += 1
        return (whole + measured) * TAU

    # -- the speed ---------------------------------------------------------------------------------------------------
    def speed(self, reading: Reading, t: float, Ts: float) -> float:
        """The speed estimate (rad/s or m/s) at a sample, from the reading of that time."""
        s = self.spec
        method = s["speed"]
        p = reading.position
        if method == "period" and s["kind"] in ("incremental", "hall"):
            step = resolution(s)
            if len(self.edges) >= 2 and t - self.edges[-1] < s["timeout"]:
                dt = self.edges[-1] - self.edges[-2]
                v = self.edge_sign * step / dt if dt > 0 else 0.0
                since = t - self.edges[-1]
                if since > dt:                       # slowing down: no edge for longer than the last period
                    v = self.edge_sign * step / since
                self.speed_value = v
            else:
                self.speed_value = 0.0
        elif method == "pll":
            th, w = self.pll
            if self.sample_t is None:
                th = p
            dt = Ts
            bw = s["bandwidth"]
            err = p - th
            w += bw * bw * err * dt
            th += (w + 2 * bw * err) * dt
            self.pll = [th, w]
            self.speed_value = w
        else:
            raw = 0.0 if self.pos_prev is None else (p - self.pos_prev) / Ts
            if method == "filtered":
                a = Ts / (s["tau"] + Ts)
                self.speed_value += a * (raw - self.speed_value)
            else:
                self.speed_value = raw
        self.pos_prev = p
        self.sample_t = t
        return self.speed_value


def check(spec: dict[str, Any], Ts: float, max_speed: float | None = None, step: float | None = None) -> list[dict[str, str]]:
    """What to know of this encoder in a loop sampled every Ts: resolutions, edge rates, aliasing on a co-simulation
    step of ``step`` seconds."""
    s = normal(spec)
    out: list[dict[str, str]] = []
    linear = s["kind"] == "incremental" and s["linear"]
    unit, vunit = ("m", "m/s") if linear else ("rad", "rad/s")
    res = resolution(s)
    out.append({"level": "info", "message": f"position resolution {res:.3g} {unit} ({counts_per_unit(s):.6g} counts a {'metre' if linear else 'turn'})"})
    if s["speed"] == "difference":
        out.append({"level": "info", "message": f"speed resolution {res / Ts:.3g} {vunit} (one count in a sample of {Ts:g} s)"})
    if max_speed:
        rate = abs(max_speed) / res
        if s["kind"] in ("incremental", "hall"):
            out.append({"level": "info", "message": f"{rate:.4g} edges a second at {abs(max_speed):.4g} {vunit}"})
            if rate > 20e6:
                out.append({"level": "warning", "message": "more than 20 M edges a second: past most timers' input filters"})
            if step and rate * step > 1 and s["kind"] == "incremental":
                out.append({"level": "warning", "message": f"{rate * step:.3g} edges a co-simulation step of {step:g} s: the A/B pins alias "
                            "(the firmware cannot count them); give it the count instead (a firmware variable) or a smaller step"})
        if s["speed"] == "difference" and abs(max_speed) * Ts / res < 10:
            out.append({"level": "warning", "message": f"at full speed only {abs(max_speed) * Ts / res:.3g} counts a sample: the difference speed is coarse; "
                        "use the edge period, a filter or the PLL"})
    if s["kind"] == "hall":
        out.append({"level": "info", "message": "hall sensors: enough for commutation; speed control at low speed needs the period method"})
    if s["kind"] == "absolute" and s["latency"] > Ts / 2:
        out.append({"level": "warning", "message": f"the reading lags {s['latency']:g} s, more than half a sample: it costs phase margin"})
    return out
