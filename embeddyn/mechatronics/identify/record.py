"""Measurements over the time: read from text of any usual shape, from a board on a serial port, and the sketch that makes them."""
from __future__ import annotations

import math
import re
import threading
import time
from typing import Any

import numpy as np

MOST_ROWS = 400_000
_PAIR = re.compile(r"([A-Za-z_]\w*)\s*[=:]\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)")


class RecordError(ValueError):
    pass


def _cells(line: str, mark: str) -> list[str]:
    return [c.strip().strip('"') for c in (line.split(mark) if mark != " " else line.split())]


def _number(text: str, comma: bool) -> float:
    try:
        return float(text.replace(",", ".") if comma else text)
    except ValueError:
        return math.nan


def read(text: str) -> dict[str, np.ndarray]:
    """{column: values}. CSV with commas, semicolons, tabs or spaces, decimal commas, with or without a heading; or lines name=value."""
    lines = [line.strip() for line in text.replace("\ufeff", "").splitlines()]
    lines = [line for line in lines if line and not line.startswith(("#", "//"))][:MOST_ROWS + 50]
    if len(lines) < 3:
        raise RecordError("a recording needs more lines than this")
    if sum(len(_PAIR.findall(line)) > 0 for line in lines[:20]) > len(lines[:20]) / 2:
        rows = [dict(_PAIR.findall(line)) for line in lines]
        names = list(dict.fromkeys(k for row in rows for k in row))
        return {n: np.array([float(row[n]) if n in row else math.nan for row in rows]) for n in names}
    body = lines[len(lines) // 2]
    mark = next((m for m in ("\t", ";") if m in body), None) or ("," if "," in body else " ")
    comma = mark in ("\t", ";", " ") and "," in body
    wide = len(_cells(body, mark))
    first = next((k for k, line in enumerate(lines) if len(_cells(line, mark)) == wide and not all(math.isnan(_number(c, comma)) for c in _cells(line, mark))), None)
    if first is None:
        raise RecordError("no numbers were found in it")
    heading = next((_cells(lines[k], mark) for k in range(first - 1, -1, -1) if len(_cells(lines[k], mark)) == wide), None)
    names: list[str] = []
    for k in range(wide):
        name = (heading[k] if heading and heading[k] else f"column {k + 1}")
        names.append(name if name not in names else f"{name} ({k + 1})")
    table = [[_number(c, comma) for c in row] for line in lines[first:] if len(row := _cells(line, mark)) == wide]
    data = np.array(table, dtype=float)
    return {name: data[:, k] for k, name in enumerate(names) if np.isfinite(data[:, k]).sum() > 2}


# words of a heading -> (what it is, what its unit makes of it)
_TIME = re.compile(r"^\s*(t|time|zeit|idő|ido|timestamp|seconds?|millis|micros)\b", re.I)
_SCALES = [(re.compile(r"\b(µs|us|micros|microseconds?)\b", re.I), 1e-6), (re.compile(r"\b(ms|millis|milliseconds?)\b", re.I), 1e-3)]


def _words(name: str) -> str:
    return re.sub(r"[_\[\]()/]", " ", name)


def time_of(columns: dict[str, np.ndarray]) -> tuple[str, float]:
    """(column, factor to seconds) that looks like the time, or ("", 1)."""
    for name in columns:
        if _TIME.match(_words(name)):
            return name, next((f for pattern, f in _SCALES if pattern.search(_words(name))), 1.0)
    first = next(iter(columns), "")
    if first and np.all(np.diff(columns[first][np.isfinite(columns[first])]) > 0):
        return first, 1.0
    return "", 1.0


def unit_factor(name: str, unit: str) -> float:
    """What a column must be multiplied with to be in ``unit``, as far as its name says."""
    words = _words(name).lower()
    if unit == "rad/s" and re.search(r"\b(rpm|u min|1 min|min-1)\b", words):
        return 2 * math.pi / 60
    if unit in ("rad", "rad/s") and re.search(r"\b(deg|degrees?|°|grad)\b|°", words):
        return math.pi / 180
    if unit in ("m", "m/s") and re.search(r"\bmm\b", words):
        return 1e-3
    if unit in ("A", "V") and re.search(r"\b(ma|mv)\b", words):
        return 1e-3
    return 1.0


_LIKE = {"voltage": ("voltage", "volts", "volt", "u", "v"), "current": ("current", "amps", "amp", "i", "a", "ma"), "rpm": ("rpm",), "speed": ("speed", "velocity", "omega", "w"),
         "angle": ("angle", "position", "encoder", "theta", "deg"), "load_angle": ("load_angle", "output"), "motor_angle": ("motor_angle", "input"), "position": ("position", "x", "travel"),
         "duty": ("duty", "pwm"), "pulse_width": ("pulse", "pulse_width"), "load": ("load", "torque")}


def guess(columns: list[str], pins: list[dict[str, str]]) -> dict[str, str]:
    """{pin: column} for the names that speak for themselves; a column is used once."""
    out: dict[str, str] = {}
    left = list(columns)
    for exact in (True, False):
        for pin in pins:
            if pin["name"] in out:
                continue
            for name in left:
                words = _words(name).lower().split()
                plain = re.sub(r"\W+", "_", name.lower()).strip("_")
                if (plain.startswith(pin["name"]) or plain.endswith("." + pin["name"]) or plain.endswith(f"_{pin['name']}")) if exact else any(w in _LIKE.get(pin["name"], ()) for w in words):
                    out[pin["name"]] = name
                    left.remove(name)
                    break
    return out


# -- from a board ----------------------------------------------------------------------------------------------------------

class Listener:
    """Reads the lines of a board while it works. Nothing is opened before ``start`` is called."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.state, self.said, self.thread, self.ends = "", "", None, threading.Event()

    def start(self, address: str, baud: int, seconds: float, go: str) -> None:
        if self.thread and self.thread.is_alive():
            raise RecordError("a recording is running")
        self.lines, self.state, self.said = [], "opening", ""
        self.ends.clear()
        self.thread = threading.Thread(target=self._read, args=(address, int(baud), min(max(float(seconds), 1.0), 600.0), go), daemon=True)
        self.thread.start()

    def _read(self, address: str, baud: int, seconds: float, go: str) -> None:
        import serial
        try:
            from ..stations import protocol_station
            protocol_station.register()
            with serial.serial_for_url(address, baudrate=baud, timeout=0.2) as port:
                pause = time.monotonic() + 2.5                                # many boards restart when their port is opened
                while time.monotonic() < pause and not self.ends.is_set():
                    if b"ready" in port.readline():
                        break
                if go and not self.ends.is_set():
                    port.write(go.encode())
                self.state, until = "recording", time.monotonic() + seconds
                while time.monotonic() < until and not self.ends.is_set() and len(self.lines) < MOST_ROWS:
                    line = port.readline().decode("utf-8", "replace").strip()
                    if line == "end":
                        break
                    if line:
                        self.lines.append(line)
                if go:
                    port.write(b"x")                                         # the sketch switches the motor off
            self.state = "done"
        except (OSError, ValueError) as error:                                # serial's own errors are OSErrors
            self.state, self.said = "failed", str(error)

    def stop(self) -> None:
        self.ends.set()

    def now(self) -> dict[str, Any]:
        return {"state": self.state, "said": self.said, "lines": len(self.lines), "last": self.lines[-1] if self.lines else "", "text": "\n".join(self.lines) if self.state == "done" else ""}


SKETCH = """// Records a motor for embeddyn's actuator identifier: it drives it through steps and prints a table.
// Written by embeddyn. Any Arduino core can build it. The motor turns only after the letter g came, and stops at x or at the end.
//
//   PWM {pwm} and direction {way} go to an H-bridge; encoder A {a}, B {b}; the current sensor's output to {amp}.
//   Hold the motor well, keep its shaft free, and have the switch of the supply at hand.

const float SUPPLY = {supply};          // V of the motor's supply: measure it
const float COUNTS = {counts};          // edges of A for one turn of the shaft that is measured
const float AMPS_AT_ZERO = {zero};      // V of the sensor without current
const float VOLTS_PER_AMP = {per_amp};  // of the sensor
const float VREF = {vref};              // V at which analogRead gives {full}
const unsigned long EVERY = {every};    // us between two lines

// how much of the supply, and for how long (ms): steps of different size show friction, inertia and winding apart
const float LEVEL[] = {{{levels}}};
const unsigned long LAST[] = {{{lasts}}};
const int STEPS = sizeof(LEVEL) / sizeof(LEVEL[0]);

volatile long count = 0;
#ifndef IRAM_ATTR
#define IRAM_ATTR
#endif
void IRAM_ATTR edge() {{
  if (digitalRead({a}) == digitalRead({b})) count--; else count++;
}}

void drive(float level) {{
  digitalWrite({way}, level < 0 ? HIGH : LOW);
  analogWrite({pwm}, (int)(fabs(level) * 255.0f + 0.5f));
}}

void setup() {{
  pinMode({pwm}, OUTPUT); pinMode({way}, OUTPUT); drive(0);
  pinMode({a}, INPUT_PULLUP); pinMode({b}, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt({a}), edge, CHANGE);
  Serial.begin({baud});
  Serial.println("ready");
}}

void loop() {{
  if (Serial.read() != 'g') return;
  Serial.println("time_us,voltage_V,current_A,angle_rad");
  noInterrupts(); count = 0; interrupts();
  unsigned long begun = micros(), next = begun, step = millis();
  int k = 0;
  drive(LEVEL[0]);
  while (k < STEPS) {{
    if (Serial.read() == 'x') break;
    if (millis() - step >= LAST[k]) {{ step = millis(); if (++k < STEPS) drive(LEVEL[k]); continue; }}
    if ((long)(micros() - next) < 0) continue;
    next += EVERY;
    unsigned long at = micros() - begun;
    float amps = (analogRead({amp}) * VREF / {full}.0f - AMPS_AT_ZERO) / VOLTS_PER_AMP;
    noInterrupts(); long now = count; interrupts();
    Serial.print(at); Serial.print(','); Serial.print(LEVEL[k] * SUPPLY, 3); Serial.print(',');
    Serial.print(amps, 3); Serial.print(','); Serial.println(now * 6.2831853f / COUNTS, 4);
  }}
  drive(0);
  Serial.println("end");
}}
"""


def sketch(given: dict[str, Any]) -> str:
    """The Arduino program for a brushed motor on an H-bridge with an encoder and a current sensor."""
    pins = {"pwm": "9", "way": "8", "a": "2", "b": "3", "amp": "A0"}
    out: dict[str, str] = {}
    for key, usual in pins.items():
        value = str(given.get(key) or usual).strip()
        if not re.fullmatch(r"[A-Za-z]{0,4}\d{1,3}", value):
            raise RecordError(f"{value!r} is not a pin")
        out[key] = value
    if len(set(out.values())) < len(out):
        raise RecordError("two of them are on the same pin")

    def number(key: str, usual: float, low: float, high: float) -> float:
        try:
            value = float(given.get(key) if given.get(key) not in (None, "") else usual)
        except (TypeError, ValueError):
            raise RecordError(f"{key}: a number is needed") from None
        if not low <= value <= high:
            raise RecordError(f"{key} must be between {low:g} and {high:g}")
        return value

    def real(value: float) -> str:
        text = f"{value:.6g}"
        return text + ("f" if re.search(r"[.e]", text) else ".0f")
    top = number("most", 0.8, 0.05, 1.0)
    # one large step, a small one, back, off: the run-out shows the friction
    plan = [(top, 700), (0.0, 700), (top / 2, 700), (-top / 2, 700), (0.0, 500), (-top, 700), (0.0, 700)]
    out.update(supply=real(number("supply", 12, 0.5, 60)), counts=real(number("counts", 22, 1, 1e6)), zero=real(number("zero", 2.5, 0, 5)), per_amp=real(number("per_amp", 0.185, 1e-4, 100)),
               vref=real(number("vref", 5, 0.5, 5.5)), full=str(int(number("full", 1023, 255, 65535))), every=str(int(number("every", 4000, 200, 100000))), baud=str(int(number("baud", 250000, 9600, 4000000))),
               levels=", ".join(real(a) for a, _ in plan), lasts=", ".join(str(b) for _, b in plan))
    return SKETCH.format(**out)
