"""A breadboard that runs: the circuit on the board in ngspice, step after step, for the Lab's 3-D breadboard.

:class:`LiveCircuit` takes a board document, writes its netlist (:func:`breadboard.export_netlist`) and keeps one
transient analysis going in a process of its own, because libngspice has one global state and a circuit that does not
converge must not take the Lab down. Each :meth:`LiveCircuit.run` advances the circuit and answers with what the view
shows: the voltage of every net, the current into every pin, the power and the stress of every part, and the waveforms of
the probed nets.

- Every pin but one of a part is fed through a 0 V source, so the current is known for any kind of device.
- Controls (a button, a knob) change resistors inside the part's subcircuit with ``alter``; the analysis goes on.
- When the board changes, or the analysis has collected many points, the circuit is loaded again from the voltages and
  inductor currents it had (``.ic`` and ``uic``), with the generators at the same phase.
- A part that takes more than it stands heats up and fails (:data:`RATINGS`); a failed part is an open circuit until it is
  repaired. The ratings are those of the usual small parts, the heating is one time constant: a warning, not a thermal model.
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import breadboard

MAX_POINTS = 60_000                 # of one analysis: then it starts again from its state
WARM = 0.8                          # seconds of simulated time to heat up
AMBIENT = 25.0


# -- what a part stands ------------------------------------------------------------------------------------------------

#: type -> (power in W, current in A, reverse or over-voltage in V); None: no limit
RATINGS: dict[str, tuple[float | None, float | None, float | None]] = {
    "resistor": (0.25, None, None), "led": (None, 0.03, 5.0), "diode": (0.5, 0.3, None), "photodiode": (0.1, 0.05, None),
    "npn": (0.625, 0.2, None), "pnp": (0.625, 0.2, None), "phototransistor": (0.1, 0.05, None), "nmos": (0.4, 0.5, None),
    "pmos": (0.4, 0.5, None), "jfet": (0.35, 0.05, None), "nmos_power": (2.0, 30.0, None), "pmos_power": (2.0, 20.0, None),
    "electrolytic": (None, None, 1.5), "timer555": (0.6, None, 18.0), "opamp": (0.6, None, 32.0), "gate": (0.5, None, 7.0),
    "potentiometer": (0.2, None, None), "seg7": (None, 0.03, 5.0), "buzzer": (0.5, None, 30.0), "motor": (4.0, None, 15.0),
}
VOLTAGE_RATING = re.compile(r"(\d+(?:\.\d+)?)\s*V\b")


def stress(kind: str, value: str, pins: dict[str, dict[str, float]]) -> tuple[float, str]:
    """How much of what it stands a part takes (1: the limit) and what it is. pins: name -> v, i (mean, into the pin), p."""
    power, current, voltage = RATINGS.get(kind, (None, None, None))
    worst = (0.0, "")
    total = abs(sum(p["p"] for p in pins.values()))
    if power:
        given = re.search(r"(\d+(?:\.\d+)?|1/[248])\s*W\b", value or "")
        if given:
            power = 1 / float(given[1][2:]) if given[1].startswith("1/") else float(given[1])
        worst = max(worst, (total / power, f"{total:.2f} W of {power:g} W"))
    if current:
        top = max((abs(p["i"]) for p in pins.values()), default=0.0)
        if kind == "seg7":
            top = max((abs(p["i"]) for n, p in pins.items() if not n.startswith("K")), default=0.0)
        worst = max(worst, (top / current, f"{top * 1000:.0f} mA of {current * 1000:.0f} mA"))
    if voltage:
        v = [p["v"] for p in pins.values()]
        if kind == "electrolytic" and len(v) == 2:
            rated = VOLTAGE_RATING.search(value or "")
            worst = max(worst, ((v[1] - v[0]) / voltage, "connected the wrong way round"))
            worst = max(worst, ((v[0] - v[1]) / (float(rated[1]) if rated else 35.0), f"{v[0] - v[1]:.1f} V across it"))
        elif kind == "led" and len(v) == 2:
            worst = max(worst, ((v[1] - v[0]) / voltage, f"{v[1] - v[0]:.1f} V backwards"))
        elif kind != "seg7" and v:
            worst = max(worst, ((max(v) - min(v)) / voltage, f"{max(v) - min(v):.1f} V across it"))
    return worst


def heat(before: float, load: float, seconds: float) -> float:
    """The part's heat after ``seconds`` at this load, as a share of what destroys it: twice the rating, slowly; more, faster."""
    target = load / 2.0
    return target + (before - target) * math.exp(-seconds * max(1.0, load / 2.0) / WARM)


# -- the circuit as ngspice gets it ------------------------------------------------------------------------------------

_PULSE = re.compile(r"pulse\s*\(([^)]*)\)", re.I)
_SIN = re.compile(r"sin\s*\(([^)]*)\)", re.I)


def _delayed(card: str, start: float) -> str:
    """A generator as it is ``start`` seconds into the run."""
    def pulse(match: re.Match[str]) -> str:
        args = match[1].replace(",", " ").split()
        numbers = [breadboard.parse_value(a) for a in args]
        if len(args) >= 7 and all(n is not None for n in numbers) and numbers[6]:
            args[2] = repr(numbers[2] - (max(0.0, start - numbers[2]) % numbers[6]) - min(start, numbers[2]))
        return f"PULSE({' '.join(args)})"

    def sine(match: re.Match[str]) -> str:
        args = match[1].replace(",", " ").split()
        numbers = [breadboard.parse_value(a) for a in args]
        if len(args) >= 3 and all(n is not None for n in numbers) and numbers[2]:
            args += ["0"] * (4 - len(args))
            args[3] = repr((numbers[3] if len(numbers) > 3 else 0.0) - start % (1 / numbers[2]))
        return f"SIN({' '.join(args)})"

    return _SIN.sub(sine, _PULSE.sub(pulse, card)) if start else card


def fastest(text: str) -> float:
    """The longest time step the generators of a netlist allow."""
    step = 5e-4
    for match in _PULSE.finditer(text):
        numbers = [breadboard.parse_value(a) for a in match[1].replace(",", " ").split()]
        if len(numbers) >= 7 and numbers[6]:
            step = min(step, numbers[6] / 60)
    for match in _SIN.finditer(text):
        numbers = [breadboard.parse_value(a) for a in match[1].replace(",", " ").split()]
        if len(numbers) >= 3 and numbers[2]:
            step = min(step, 1 / numbers[2] / 60)
    return step


def prepare(board: dict[str, Any], original: str | None, values: dict[str, float], failed: set[str] = frozenset()) -> dict[str, Any]:
    """The netlist lines of a board with a current probe in every pin, and where each part's pins are."""
    text = re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda m: format(float(values.get(m[1], 0.0)), ".9g"), breadboard.export_netlist(board, original))
    netlist = breadboard.parse_netlist(text)
    parts = {(p.get("ref") or p["id"]).lower(): p for p in board.get("parts") or []}
    lines, probes = list(netlist.lines), {}
    for element in sorted(netlist.elements, key=lambda e: -e.line):
        if element.letter == "K" or not element.nodes:
            continue
        key = element.ref.lower()
        part = parts.get(key)
        names = [pin["name"] for pin in part["pins"]] if part else [str(i + 1) for i in range(len(element.nodes))]
        nodes = [breadboard.canonical_net(n).lower() for n in element.nodes]
        if part and part["id"] in failed:
            lines[element.line:element.line + element.span] = [f"* {element.ref} has failed"]
            probes[part["id"]] = {"type": part["type"], "value": part.get("value") or "", "pins": [[n, node, None] for n, node in zip(names, nodes)]}
            continue
        fed, added, pins = list(element.nodes), [], []
        for index, node in enumerate(nodes):
            sense = None
            if index < len(nodes) - 1:
                sense = f"vz_{key}_{index}"
                fed[index] = f"z_{key}_{index}"
                added.append(f"{sense} {element.nodes[index]} {fed[index]} dc 0")
            pins.append([names[index] if index < len(names) else str(index + 1), node, sense])
        rest = [element.model or "", element.value]
        if element.letter in {"V", "I"}:
            rest = ["", re.sub(r"\bexternal\b", "", element.value, flags=re.I)]
        lines[element.line:element.line + element.span] = [" ".join([element.ref, *fed, *[r for r in rest if r]]), *added]
        if part:
            probes[part["id"]] = {"type": part["type"], "value": part.get("value") or "", "ref": element.ref, "pins": pins}
    nets = sorted({pin[1] for probe in probes.values() for pin in probe["pins"]})
    grounded = "0" in nets
    if not grounded and nets:                           # nothing is called ground: the minus of the first supply is
        minus = next((p["pins"][-1][1] for p in probes.values() if p["type"] in {"battery", "supply", "generator"}), nets[0])
        lines.insert(1, f"Rground_ {minus} 0 1m")
    lines = [line for line in lines if not re.match(r"^\s*\.(tran|end|op|ac|dc|noise|tf|save|print|plot|options?\s+rshunt)\b(?!s)", line, re.I)]
    lines = _without_control(lines)
    if not lines or lines[0].lstrip().startswith((".", "+")):
        lines.insert(0, "* breadboard")
    return {"lines": [*lines, ".options rshunt=1e9 method=gear reltol=0.003 abstol=1e-9 itl4=60"], "probes": probes, "nets": nets, "step": fastest(text)}


def _without_control(lines: list[str]) -> list[str]:
    out, inside = [], False
    for line in lines:
        low = line.strip().lower()
        inside = inside or low.startswith(".control")
        if not inside:
            out.append(line)
        if low.startswith(".endc"):
            inside = False
    return out


# -- the process that owns ngspice ------------------------------------------------------------------------------------

class _Owner:                                            # what _Ngspice asks of who uses it
    _stop_time, _time_epsilon = math.inf, 1e-12

    def _source_value(self, _name: str, _time: float) -> float:
        return 0.0


class _Worker:
    def __init__(self) -> None:
        from ..adapters.ngspice_shared import _Ngspice, find_library
        self.owner = _Owner()
        self.spice = _Ngspice.acquire(find_library(None), self.owner)
        self.circuit: dict[str, Any] = {}
        self.time = self.begin = 0.0                     # simulated time, and that at which this analysis began
        self.state: dict[str, float] = {}
        self.altered: dict[str, float] = {}
        self.index, self.started, self.slice = 0, False, 0.01
        self.horizon, self.print_step = 2.0, 0.0

    def load(self, circuit: dict[str, Any], keep: bool) -> None:
        if not keep:
            self.time, self.state, self.altered = 0.0, {}, {}
            self.slice = circuit["step"] * 40                # short first: how long one takes is not known yet
        self.circuit, self.begin = circuit, self.time
        lines = [_delayed(line, self.time) for line in circuit["lines"]]
        lines = [self._with_current(line) for line in lines]
        voltages = [f".ic v({name})={value:.9g}" for name, value in self.state.items() if not name.endswith("#branch") and abs(value) > 1e-9]
        step = float(circuit["step"])
        # ngspice estimates .tran memory up front as (tstop/tstep) * nodes and aborts
        # past ~10 GB. Keep the horizon bounded and reload (with .ic state) when it
        # runs out; only print less often when the step is too fine for the estimate.
        nodes = max(1, len(circuit["nets"]))
        horizon = 1e8 * step / nodes
        if horizon >= 2.0:
            self.print_step, self.horizon = step, min(horizon, 600.0)
        else:
            self.print_step, self.horizon = nodes * 2e-8, 2.0
        self.spice.command("destroy all")
        self.spice.load([*lines, *voltages,
                         f".tran {self.print_step!r} {self.horizon!r} 0 {step!r} uic", ".end"])
        self.index, self.started = 0, False
        for target, value in self.altered.items():
            self._alter(target, value)

    def _with_current(self, line: str) -> str:            # an inductor starts with the current it had
        ref = line.split(None, 1)[0].lower() if line.strip() else ""
        now = self.state.get(f"vz_{ref}_0#branch")
        return f"{line} ic={now:.9g}" if ref.startswith("l") and now is not None and "ic=" not in line.lower() else line

    def _alter(self, target: str, value: float) -> None:
        try:
            self.spice.command(f"alter {target} = {value!r}")
        except Exception:                                # noqa: BLE001  the part has failed or is gone
            pass

    def run(self, seconds: float, changes: dict[str, float], scope: list[str], budget: float) -> dict[str, Any]:
        import numpy as np
        length = min(seconds, self.slice)
        elapsed = self.time - self.begin
        margin = 8 * max(self.print_step, 1e-12)
        if (self.index > MAX_POINTS // max(1, len(self.circuit["nets"]) // 12)
                or elapsed + length > self.horizon - margin):
            self.load(self.circuit, True)                 # the tran horizon ended: continue from .ic state
            length = min(seconds, self.slice)
        for target, value in changes.items():
            self.altered[target] = value
            self._alter(target, value)
        target = self.time - self.begin + length
        began = time.perf_counter()
        self.owner._stop_time = target
        self.owner._time_epsilon = length * 1e-6
        self.spice.command("delete all")
        self.spice.command(f"stop when time >= {target!r}")
        self.spice.command("resume" if self.started else "run")
        self.started = True
        # as much as fits in the time the view gives, with the last slice as the measure
        took = max(time.perf_counter() - began, 1e-4)
        self.slice = min(0.25, max(self.circuit["step"] * 4, self.slice * min(3.0, max(0.2, budget / took))))

        def read(name: str):
            pointer = self.spice.lib.ngGet_Vec_Info(name.encode())
            if not pointer or not pointer.contents.v_realdata:
                return None
            info = pointer.contents
            return np.array(np.ctypeslib.as_array(info.v_realdata, (info.v_length,))[self.index:])

        when = read("time")
        if when is None or len(when) < 2:
            raise RuntimeError("the circuit does not converge: " + " / ".join(self.spice.output[-3:]))
        if when[-1] < target - max(length * 0.01, 2 * self.print_step):
            raise RuntimeError(f"ngspice stopped at {self.begin + when[-1]:.6g} s: " + " / ".join(self.spice.output[-3:]))
        width = when[-1] - when[0]
        gaps = np.diff(when)
        mean = lambda y: float(np.dot(gaps, (y[1:] + y[:-1]) / 2) / width) if width else float(y[-1])      # noqa: E731
        zero = np.zeros_like(when)
        net = {"0": zero, **{n: y for n in self.circuit["nets"] if n != "0" and (y := read(n)) is not None}}
        nets = {n: [round(float(y[-1]), 6), round(mean(y), 6), round(float(y.min()), 6), round(float(y.max()), 6)] for n, y in net.items()}
        parts = {}
        for key, probe in self.circuit["probes"].items():
            pins, total = {}, zero
            for name, node, sense in probe["pins"]:
                current = read(f"{sense}#branch") if sense else None
                if current is None:
                    current = -total if sense is None else zero
                total = total + current
                v = net.get(node, zero)
                pins[name] = {"v": mean(v), "i": mean(current), "p": mean(v * current)}
            parts[key] = pins
        state = {}
        for name in self.spice.vector_names():
            y = read(name)
            if y is not None and name != "time" and len(y) and math.isfinite(y[-1]):
                state[name.lower()] = float(y[-1])
        self.state = state
        waves = {}
        for name in [w for w in scope if w in net]:
            order = np.linspace(0, len(when) - 1, min(len(when), 500)).astype(int)
            waves[name] = [[round(float(t), 9) for t in self.begin + when[order]], [round(float(v), 5) for v in net[name][order]]]
        inner = {k: v for k, v in state.items() if k.startswith("x") and k.endswith(".w")}                # a motor's speed
        self.index += len(when) - 1
        self.time = self.begin + float(when[-1])
        return {"time": self.time, "seconds": length, "nets": nets, "parts": parts, "waves": waves, "inner": inner, "took": took}


def _worker_main() -> None:
    worker = None
    answers = os.fdopen(os.dup(1), "w", buffering=1)      # ngspice prints on stdout too
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    for line in sys.stdin:
        try:
            order = json.loads(line)
            worker = worker or _Worker()
            if order["do"] == "load":
                worker.load(order["circuit"], order["keep"])
                answer: dict[str, Any] = {"ok": True, "time": worker.time}
            else:
                answer = worker.run(order["seconds"], order["set"], order["scope"], order["budget"])
        except Exception as error:                       # noqa: BLE001  told to the view
            answer = {"error": f"{error}"[:1500]}
        answers.write(json.dumps(answer) + "\n")


# -- what the Lab uses ----------------------------------------------------------------------------------------------------

class LiveCircuit:
    """One running board. Not for two threads at once: the lock lets one request in."""

    def __init__(self) -> None:
        self.process: subprocess.Popen[str] | None = None
        self.lock = threading.Lock()
        self.circuit: dict[str, Any] = {}
        self.board: dict[str, Any] = {}
        self.original: str | None = None
        self.values: dict[str, float] = {}
        self.heat: dict[str, float] = {}
        self.failed: dict[str, str] = {}
        self.changes: dict[str, float] = {}

    def _ask(self, order: dict[str, Any], seconds: float = 20.0) -> dict[str, Any]:
        if self.process is None or self.process.poll() is not None:
            self.process = subprocess.Popen([sys.executable, "-c", "from embeddyn.mechatronics.gui.livecircuit import _worker_main; _worker_main()"],
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                            env={**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[3]), os.environ.get("PYTHONPATH", "")])})
        process = self.process
        watch = threading.Timer(seconds, process.kill)
        watch.start()
        try:
            process.stdin.write(json.dumps(order) + "\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except OSError:
            line = ""
        finally:
            watch.cancel()
        if not line:
            self.stop()
            raise RuntimeError("the circuit simulation ended: a circuit that does not converge, or one too fast to follow")
        answer = json.loads(line)
        if "error" in answer:
            raise RuntimeError(answer["error"])
        return answer

    def start(self, board: dict[str, Any], original: str | None = None, values: dict[str, float] | None = None, keep: bool = False) -> dict[str, Any]:
        """Load the board; with ``keep`` the circuit goes on from its voltages (the board was changed while it ran)."""
        with self.lock:
            keep = keep and bool(self.circuit) and self.process is not None
            self.board, self.original, self.values = board, original, dict(values or {})
            if not keep:
                self.heat, self.failed, self.changes = {}, {}, {}
            known = {p["id"] for p in board.get("parts") or []}
            self.failed = {k: v for k, v in self.failed.items() if k in known}
            return self._load(keep)

    def _load(self, keep: bool) -> dict[str, Any]:
        self.circuit = prepare(self.board, self.original, self.values, set(self.failed))
        if not self.circuit["probes"]:
            raise RuntimeError("the board has no parts to simulate")
        return {**self._ask({"do": "load", "circuit": self.circuit, "keep": keep}), "nets": self.circuit["nets"],
                "pins": {key: {name: node for name, node, _ in probe["pins"]} for key, probe in self.circuit["probes"].items()}}

    def run(self, seconds: float, changes: dict[str, float] | None = None, scope: list[str] | None = None, budget: float = 0.03) -> dict[str, Any]:
        """Go on for up to ``seconds`` of simulated time, less if that takes longer than ``budget`` seconds to calculate."""
        with self.lock:
            if not self.circuit:
                raise RuntimeError("the circuit is not running")
            answer = self._ask({"do": "run", "seconds": min(0.5, max(1e-7, seconds)), "set": {str(k).lower(): float(v) for k, v in (changes or {}).items()},
                                "scope": [s.lower() for s in scope or []], "budget": budget})
            broken = []
            for key, pins in answer["parts"].items():
                probe = self.circuit["probes"][key]
                load, why = stress(probe["type"], probe["value"], pins)
                self.heat[key] = heat(self.heat.get(key, 0.0), load, answer["seconds"])
                if self.heat[key] >= 1.0 and key not in self.failed:
                    self.failed[key] = why
                    broken.append(key)
            if broken:
                self._load(True)
            return {**answer, "heat": {k: round(v, 3) for k, v in self.heat.items() if v > 0.02}, "failed": dict(self.failed), "broken": broken}

    def repair(self, part: str | None = None) -> None:
        with self.lock:
            for key in [part] if part else list(self.failed):
                self.failed.pop(key, None)
                self.heat.pop(key, None)
            if self.circuit:
                self._load(True)

    def stop(self) -> None:
        process, self.process, self.circuit = self.process, None, {}
        if process is not None:
            process.kill()
            process.wait()
