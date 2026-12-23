"""The linear simulator: a design's S-parameters, noise, gains, stability and group delay.

A design is a dictionary::

    {"name": "...", "z0": 50, "substrate": {"er": 3.66, "h": "0.508mm", "t": "35um", "tand": 0.0037},
     "variables": {"L1": {"value": "3.3n", "min": "1n", "max": "10n"}},
     "sweep": {"start": "1G", "stop": "3G", "points": 201, "log": false},
     "ports": [{"node": "in"}, {"node": "out", "z": 50}],
     "parts": [{"id": "L1", "type": "L", "nodes": ["in", "out"], "l": "L1"}],
     "files": {"bfp420.s2p": "# GHz S MA R 50 ..."}}

Every part adds its admittance matrix, and its noise, to that of the nodes; the inner nodes are then eliminated. Passive
parts make the thermal noise of their temperature (Bosma's theorem). Transistors and diodes are taken at their operating
point (:mod:`.nonlinear`).
"""
from __future__ import annotations

import math
import re
import tempfile
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from . import lines
from .units import value, variables_of

K_B = 1.380649e-23
Q_E = 1.602176634e-19
T0 = 290.0
MAX_POINTS, MAX_PARTS = 4001, 400
GROUND = {"0", "gnd", "GND"}


class DesignError(ValueError):
    """The design cannot be simulated as it stands; the text says why."""


def P(name: str, label: str, default: Any, unit: str = "", text: str = "", kind: str = "number") -> dict[str, Any]:  # noqa: N802
    return {"name": name, "label": label, "default": default, "unit": unit, "text": text, "kind": kind}


_DEG = [P("deg", "Length", 90, "°", "Electrical length at the frequency below"), P("f0", "at", "1G", "Hz")]
_ML = [P("w", "Width", "1mm", "m"), P("l", "Length", "10mm", "m")]
_Q = P("q", "Q", 0, "", "Quality factor; 0 is without loss")
_SRF = P("srf", "Self-resonance", 0, "Hz", "0: none")

#: The parts there are: title, group, node names and values. The Lab builds its forms from this.
PARTS: dict[str, dict[str, Any]] = {
    "R": {"title": "Resistor", "group": "Lumped", "nodes": ["a", "b"], "params": [P("r", "Resistance", 50, "Ω")]},
    "L": {"title": "Inductor", "group": "Lumped", "nodes": ["a", "b"], "params": [P("l", "Inductance", "1n", "H"), _Q, _SRF]},
    "C": {"title": "Capacitor", "group": "Lumped", "nodes": ["a", "b"], "params": [P("c", "Capacitance", "1p", "F"), _Q, _SRF]},
    "XFMR": {"title": "Transformer", "group": "Lumped", "nodes": ["a", "b"], "params": [P("n", "Turns a : b", 1)]},
    "TLIN": {"title": "Ideal line", "group": "Lines", "nodes": ["a", "b"], "params": [P("z", "Impedance", 50, "Ω"), *_DEG, P("loss", "Loss at f0", 0, "dB")]},
    "TLOC": {"title": "Ideal open stub", "group": "Lines", "nodes": ["a"], "params": [P("z", "Impedance", 50, "Ω"), *_DEG]},
    "TLSC": {"title": "Ideal shorted stub", "group": "Lines", "nodes": ["a"], "params": [P("z", "Impedance", 50, "Ω"), *_DEG]},
    "CLIN": {"title": "Ideal coupled lines", "group": "Lines", "nodes": ["a1", "a2", "b1", "b2"],
             "params": [P("ze", "Even impedance", 70, "Ω"), P("zo", "Odd impedance", 36, "Ω"), *_DEG]},
    "MLIN": {"title": "Microstrip line", "group": "Microstrip", "nodes": ["a", "b"], "params": _ML},
    "MLOC": {"title": "Microstrip open stub", "group": "Microstrip", "nodes": ["a"], "params": _ML},
    "MLSC": {"title": "Microstrip stub with via", "group": "Microstrip", "nodes": ["a"], "params": [*_ML, P("via", "Via diameter", "0.3mm", "m")]},
    "MCLIN": {"title": "Coupled microstrip", "group": "Microstrip", "nodes": ["a1", "a2", "b1", "b2"],
              "params": [P("w", "Width", "1mm", "m"), P("s", "Gap", "0.2mm", "m"), P("l", "Length", "10mm", "m")]},
    "VIA": {"title": "Via to ground", "group": "Microstrip", "nodes": ["a"], "params": [P("d", "Diameter", "0.3mm", "m")]},
    "SLIN": {"title": "Stripline", "group": "Other lines", "nodes": ["a", "b"], "params": _ML},
    "CPWG": {"title": "Coplanar line over ground", "group": "Other lines", "nodes": ["a", "b"],
             "params": [P("w", "Width", "1mm", "m"), P("g", "Gap", "0.2mm", "m"), P("l", "Length", "10mm", "m")]},
    "COAX": {"title": "Coaxial cable", "group": "Other lines", "nodes": ["a", "b"],
             "params": [P("d", "Inner diameter", "0.9mm", "m"), P("dd", "Shield diameter", "2.95mm", "m"), P("er", "εr", 2.1),
                        P("tand", "Loss tangent", 0.0004), P("l", "Length", "0.5m", "m")]},
    "ATT": {"title": "Attenuator", "group": "Blocks", "nodes": ["a", "b"], "params": [P("db", "Attenuation", 3, "dB"), P("z", "Impedance", 50, "Ω")]},
    "AMP": {"title": "Amplifier block", "group": "Blocks", "nodes": ["in", "out"],
            "params": [P("gain", "Gain", 15, "dB"), P("nf", "Noise figure", 2, "dB"), P("iso", "Isolation", 40, "dB"),
                       P("rl", "Return loss", 60, "dB"), P("z", "Impedance", 50, "Ω")]},
    "SNP": {"title": "S-parameter file", "group": "Blocks", "nodes": [], "params": [P("file", "File", "", "", ".s1p to .s8p, with noise data if there are any", "file")]},
    "VDC": {"title": "DC supply", "group": "Bias", "nodes": ["a"], "params": [P("v", "Voltage", 3.3, "V"), P("r", "Source resistance", 0.01, "Ω")]},
    "D": {"title": "Diode", "group": "Devices", "nodes": ["a", "k"],
          "params": [P("is", "IS", "5n", "A"), P("n", "N", 1.05), P("cj", "CJ0", "0.18p", "F"), P("vj", "VJ", 0.35, "V"), P("m", "M", 0.5), P("tt", "TT", 0, "s")]},
    "NPN": {"title": "Bipolar transistor", "group": "Devices", "nodes": ["c", "b", "e"],
            "params": [P("is", "IS", "2e-17", "A"), P("bf", "BF", 90), P("br", "BR", 5), P("vaf", "VAF", 30, "V"), P("cje", "CJE", "0.3p", "F"),
                       P("cjc", "CJC", "0.1p", "F"), P("tf", "TF", "6p", "s"), P("rb", "Base resistance", 5, "Ω", "Between the pin and the base; 0 for none"),
                       P("pnp", "PNP", 0, "", "1 for a PNP transistor")]},
    "FET": {"title": "FET (Curtice)", "group": "Devices", "nodes": ["d", "g", "s"],
            "params": [P("beta", "Beta", 0.1, "A/V²"), P("vto", "Threshold", -1, "V"), P("alpha", "Alpha", 2, "1/V"), P("lam", "Lambda", 0.03, "1/V"),
                       P("theta", "Theta", 0, "1/V", "Falling gain at high drive"), P("cgs", "CGS", "0.6p", "F"), P("cgd", "CGD", "0.05p", "F"), P("cds", "CDS", "0.15p", "F"),
                       P("p", "P-channel", 0, "", "1 for a P-channel transistor")]},
}
DEVICES = {"D", "NPN", "FET"}
FOUR = {"CLIN", "MCLIN"}


class Circuit:
    """A design whose values are numbers: parsed once, solved at any frequencies."""

    def __init__(self, design: Mapping[str, Any], overrides: Mapping[str, float] | None = None) -> None:
        if not isinstance(design, Mapping):
            raise DesignError("a design is a mapping of parts, ports and values")
        self.design = design
        self.warnings: list[str] = []
        try:
            raw = dict(design.get("variables") or {})
            self.variables = variables_of({k: (overrides[k] if overrides and k in overrides else v) for k, v in raw.items()})
            self.z0 = self.num(design.get("z0", 50))
            sub = design.get("substrate") or {}
            self.substrate = lines.Substrate(**{k: self.num(sub[k]) for k in ("er", "h", "t", "tand", "sigma", "rough") if sub.get(k) not in (None, "")})
            celsius = self.num(design["temperature"]) if design.get("temperature") not in (None, "") else 25.0
            if not -270 < celsius < 1000:
                raise ValueError("temperature: degrees Celsius, -270 to 1000")
            self.temperature = celsius + 273.15
            # copper conducts 0.39 % less for every degree above the 25 for which the board's value is given
            self.substrate = replace(self.substrate, sigma=self.substrate.sigma / max(1 + 0.0039 * (celsius - 25), 0.05))
        except (ValueError, TypeError) as error:
            raise DesignError(str(error)) from error
        parts = design.get("parts") or []
        if len(parts) > MAX_PARTS:
            raise DesignError(f"more than {MAX_PARTS} parts")
        self.nodes: list[str] = []
        self.parts: list[dict[str, Any]] = []
        seen: set[str] = set()
        overrides = overrides or {}
        for n, raw_part in enumerate(parts):
            kind = str(raw_part.get("type", ""))
            name = str(raw_part.get("id") or f"{kind}{n + 1}")
            if kind not in PARTS:
                raise DesignError(f"{name}: there is no part of type {kind!r}")
            if name in seen:
                raise DesignError(f"two parts are called {name}")
            seen.add(name)
            if raw_part.get("off"):
                continue
            nodes = [str(x).strip() for x in raw_part.get("nodes") or []]
            wanted = len(PARTS[kind]["nodes"])
            if any(not x for x in nodes) or (kind != "SNP" and len(nodes) != wanted) or not nodes:
                raise DesignError(f"{name}: needs {wanted or 'a node for each port'}{' nodes' if wanted else ''}, every one named")
            part: dict[str, Any] = {"id": name, "type": kind, "nodes": nodes}
            for spec in PARTS[kind]["params"]:
                given = raw_part.get(spec["name"], spec["default"])
                if spec["kind"] == "file":
                    part[spec["name"]] = str(given or "")
                    continue
                try:
                    number = self.num(spec["default"] if given in (None, "") else given)
                except ValueError as error:
                    raise DesignError(f"{name}, {spec['label']}: {error}") from error
                part[spec["name"]] = overrides.get(f"{name}.{spec['name']}", number)
            self._check(part)
            if kind == "NPN" and part["rb"] > 0:                              # the base resistance is a part of its own
                inner = f"{name}#b"
                self.parts.append({"id": f"{name}.rb", "type": "R", "nodes": [nodes[1], inner], "r": part["rb"]})
                part["nodes"] = [nodes[0], inner, nodes[2]]
            self.parts.append(part)
        for part in self.parts:
            for node in part["nodes"]:
                if node not in GROUND and node not in self.nodes:
                    self.nodes.append(node)
        self.index = {node: i for i, node in enumerate(self.nodes)}
        self.ports: list[tuple[int, float]] = []
        for i, port in enumerate(design.get("ports") or []):
            node = str(port.get("node", "")).strip()
            if node not in self.index:
                raise DesignError(f"port {i + 1}: no part is connected to node {node!r}")
            if any(self.index[node] == other for other, _ in self.ports):
                raise DesignError(f"port {i + 1}: node {node!r} has a port already")
            try:
                z = self.num(port.get("z") or self.z0)
            except ValueError as error:
                raise DesignError(f"port {i + 1}: {error}") from error
            if z <= 0:
                raise DesignError(f"port {i + 1}: its impedance must be above 0")
            self.ports.append((self.index[node], z))
        self.nonlinear = [part for part in self.parts if part["type"] in DEVICES]
        self._op: Any = None

    def num(self, text: Any) -> float:
        return value(text, self.variables)

    @staticmethod
    def _check(part: dict[str, Any]) -> None:
        above = {"L": ["l"], "C": ["c"], "TLIN": ["z", "f0"], "TLOC": ["z", "f0"], "TLSC": ["z", "f0"], "CLIN": ["ze", "zo", "f0"], "XFMR": ["n"],
                 "MLIN": ["w", "l"], "MLOC": ["w", "l"], "MLSC": ["w", "l", "via"], "MCLIN": ["w", "s", "l"], "VIA": ["d"], "SLIN": ["w", "l"],
                 "CPWG": ["w", "g", "l"], "COAX": ["l"], "ATT": ["z"], "AMP": ["z"], "VDC": ["r"], "D": ["is", "n", "vj"],
                 "NPN": ["is", "bf", "br", "vaf"], "FET": ["beta", "alpha"]}
        names = {p["name"]: p["label"] for p in PARTS[part["type"]]["params"]}
        for key in above.get(part["type"], ()):
            if part[key] <= 0:
                raise DesignError(f"{part['id']}: {names[key]} must be above 0")
        for key in ("r", "q", "srf", "db", "nf", "rl", "loss", "cj", "cje", "cjc", "cgs", "cgd", "cds", "tf", "tt", "tand", "lam", "theta"):
            if key in part and part[key] < 0:
                raise DesignError(f"{part['id']}: {names[key]} must not be negative")
        if part["type"] == "CLIN" and part["ze"] < part["zo"]:
            raise DesignError(f"{part['id']}: the even mode's impedance is the higher one")

    # -- one part --------------------------------------------------------------------------------------------------------------
    def _part(self, part: dict[str, Any], f: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
        """Its admittance matrix over its nodes, and the correlation of its noise currents when it is not thermal (A²/Hz)."""
        kind, w = part["type"], 2 * math.pi * f
        if kind in ("R", "L", "C", "VIA"):
            if kind == "R":
                z = np.full(f.shape, max(part["r"], 1e-6), complex)
            elif kind == "L":
                z = 1j * w * part["l"] + (w * part["l"] / part["q"] if part["q"] else 0) + 1e-6
                if part["srf"]:
                    z = 1 / (1 / z + 1j * w / ((2 * math.pi * part["srf"]) ** 2 * part["l"]))
            elif kind == "C":
                z = 1 / (1j * w * part["c"] + (w * part["c"] / part["q"] if part["q"] else 0) + 1e-12)
                if part["srf"]:
                    z = z + 1j * w / ((2 * math.pi * part["srf"]) ** 2 * part["c"])
            else:
                z = 1j * w * lines.via_inductance(part["d"], self.substrate.h) + 1e-6
            y = 1 / z
            return (y[:, None, None] if kind == "VIA" else y[:, None, None] * np.array([[1, -1], [-1, 1]])), None
        if kind == "VDC":
            return np.full((len(f), 1, 1), 1 / part["r"], complex), None
        if kind == "XFMR":                                                       # ideal, behind 1 mΩ
            n = part["n"]
            return np.broadcast_to(np.array([[1, -n], [-n, n * n]]) / 1e-3 + 0j, (len(f), 2, 2)), None
        if kind in ("TLIN", "TLOC", "TLSC"):
            theta = 1j * np.radians(part["deg"]) * f / part["f0"] + (part.get("loss", 0) / lines.NEPER * np.sqrt(f / part["f0"]))
            return _line(np.full(f.shape, part["z"], complex), theta, kind[-2:]), None
        if kind in ("MLIN", "SLIN", "CPWG", "COAX", "MLOC", "MLSC"):
            sub = self.substrate
            line = (lines.stripline(part["w"], sub, f) if kind == "SLIN" else lines.coplanar(part["w"], part["g"], sub, f) if kind == "CPWG"
                    else lines.coax(part["d"], part["dd"], part["er"], f, part["tand"]) if kind == "COAX" else lines.microstrip(part["w"], sub, f))
            length = part["l"] + (lines.open_end(part["w"], sub) if kind == "MLOC" else 0)
            y = _line(line.z0, line.gamma(f) * length, "OC" if kind == "MLOC" else "IN")
            if kind == "MLSC":                                                   # ended by its via
                y = _reduce(y + np.array([[0, 0], [0, 1]]) / (1j * w * lines.via_inductance(part["via"], sub.h) + 1e-6)[:, None, None], 1)
            return y, None
        if kind in FOUR:
            if kind == "CLIN":
                theta = 1j * np.radians(part["deg"]) * f / part["f0"]
                ye, yo = _line(np.full(f.shape, part["ze"], complex), theta, "IN"), _line(np.full(f.shape, part["zo"], complex), theta, "IN")
            else:
                even, odd = lines.coupled_microstrip(part["w"], part["s"], self.substrate, f)
                ye, yo = _line(even.z0, even.gamma(f) * part["l"], "IN"), _line(odd.z0, odd.gamma(f) * part["l"], "IN")
            return np.block([[(ye + yo) / 2, (ye - yo) / 2], [(ye - yo) / 2, (ye + yo) / 2]]), None      # a1 a2 b1 b2
        if kind == "ATT":
            k = 10 ** (-part["db"] / 20)
            return _s_to_y(np.broadcast_to(np.array([[0, k], [k, 0]], complex), (len(f), 2, 2)), part["z"]), None
        if kind == "AMP":
            s = np.array([[10 ** (-part["rl"] / 20), 10 ** (-part["iso"] / 20)], [10 ** (part["gain"] / 20), 10 ** (-part["rl"] / 20)]], complex)
            y = _s_to_y(np.broadcast_to(s, (len(f), 2, 2)), part["z"])
            fmin = np.full(f.shape, 10 ** (part["nf"] / 10))
            return y, _noise_to_cy(y, fmin, np.zeros(f.shape, complex), (fmin - 1) * part["z"] / 4, part["z"])
        if kind == "SNP":
            return self._file(part, f)
        raise DesignError(f"{part['id']}: {kind} cannot be simulated here")

    def _file(self, part: dict[str, Any], f: np.ndarray) -> tuple[np.ndarray, np.ndarray | None]:
        text = (self.design.get("files") or {}).get(part["file"])
        if not text:
            raise DesignError(f"{part['id']}: choose an S-parameter file")
        fs, s, z0, noise = _touchstone(part["file"], text)
        n = s.shape[1]
        if len(part["nodes"]) != n:
            raise DesignError(f"{part['id']}: {part['file']} has {n} ports, the part {len(part['nodes'])} nodes")
        inside = f[f > 0]
        if len(inside) and (inside.min() < fs[0] * (1 - 1e-9) or inside.max() > fs[-1] * (1 + 1e-9)):
            self.warn(f"{part['id']}: {part['file']} covers {fs[0] / 1e9:.4g} to {fs[-1] / 1e9:.4g} GHz; beyond that its last value is used")
        mag, ang = np.abs(s), np.unwrap(np.angle(s), axis=0)                       # magnitude and phase: no shortcuts through the chart
        at = np.empty((len(f), n, n), complex)
        for i in range(n):
            for j in range(n):
                at[:, i, j] = np.interp(f, fs, mag[:, i, j]) * np.exp(1j * np.interp(f, fs, ang[:, i, j]))
        y = _s_to_y(at, z0)
        if n == 2 and noise is not None:
            nf, fmin, gopt, rn = noise
            g = np.interp(f, nf, np.abs(gopt)) * np.exp(1j * np.interp(f, nf, np.unwrap(np.angle(gopt))))
            return y, _noise_to_cy(y, np.interp(f, nf, fmin), g, np.interp(f, nf, rn), z0)
        if n == 2 and np.max(np.abs(s[:, 1, 0])) > 1:
            self.warn(f"{part['id']}: {part['file']} has no noise data, so the part adds no noise and the noise figure is too good")
            return y, np.zeros((len(f), n, n), complex)
        return y, None

    def warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)

    # -- the whole ---------------------------------------------------------------------------------------------------------------
    def matrix(self, f: np.ndarray, noise: bool = False, devices: bool = False) -> tuple[np.ndarray, np.ndarray | None]:
        """The nodes' admittance matrix without the ports' terminations; transistors at their operating point if asked."""
        n = len(self.nodes)
        y = np.zeros((len(f), n, n), complex)
        c = np.zeros_like(y) if noise else None
        for part in self.parts:
            if part["type"] in DEVICES:
                continue
            yp, cp = self._part(part, f)
            if noise and cp is None:                                               # the thermal noise of whatever loses power
                cp = 2 * K_B * self.temperature * (yp + np.conj(np.swapaxes(yp, 1, 2)))
            self.stamp(y, part["nodes"], yp)
            if noise and part["type"] != "VDC":
                self.stamp(c, part["nodes"], cp)
        if devices and self.nonlinear:
            for part, g, cap, white in self.operating_point()["small"]:
                self.stamp(y, part["nodes"], g + 2j * math.pi * f[:, None, None] * cap)
                if noise:
                    self.stamp(c, part["nodes"], np.broadcast_to(white + 0j, (len(f), *white.shape)))
        return y + np.eye(n) * 1e-12, c

    def stamp(self, target: np.ndarray, nodes: list[str], values: np.ndarray) -> None:
        for i, a in enumerate(nodes):
            for j, b in enumerate(nodes):
                if a not in GROUND and b not in GROUND:
                    target[:, self.index[a], self.index[b]] += values[:, i, j]

    def operating_point(self) -> dict[str, Any]:
        if self._op is None:
            from .nonlinear import operating_point
            self._op = operating_point(self)
        return self._op

    def solve(self, f: Any, noise: bool = True) -> "Result":
        f = np.atleast_1d(np.asarray(f, dtype=float))
        if not self.ports:
            raise DesignError("the design has no port")
        if len(f) > MAX_POINTS or np.any(f <= 0):
            raise DesignError(f"frequencies must be above 0, at most {MAX_POINTS} of them")
        y, c = self.matrix(f, noise, devices=True)
        keep = [i for i, _ in self.ports]
        order = keep + [i for i in range(len(self.nodes)) if i not in keep]
        y = y[:, order][:, :, order]
        try:
            red, move = _reduce(y, len(keep), True)
        except np.linalg.LinAlgError as error:
            raise DesignError("the circuit has no solution: a node is not connected") from error
        cr = move @ c[:, order][:, :, order] @ np.conj(np.swapaxes(move, 1, 2)) if noise else None
        z = np.array([z for _, z in self.ports])
        return Result(f, _y_to_s(red, z), red, cr, z, list(self.warnings))

    def sweep(self) -> np.ndarray:
        spec = self.design.get("sweep") or {}
        try:
            start, stop, points = self.num(spec.get("start", "100M")), self.num(spec.get("stop", "6G")), int(self.num(spec.get("points", 201)))
        except ValueError as error:
            raise DesignError(f"sweep: {error}") from error
        if not 0 < start < stop or not 2 <= points <= MAX_POINTS:
            raise DesignError(f"sweep: start above 0 and below stop, 2 to {MAX_POINTS} points")
        return np.geomspace(start, stop, points) if spec.get("log") else np.linspace(start, stop, points)


# -- network algebra ---------------------------------------------------------------------------------------------------------------
def _line(z: np.ndarray, theta: np.ndarray, end: str) -> np.ndarray:
    theta = theta + 1e-9                                                             # never exactly singular
    if end == "OC":
        return (np.tanh(theta) / z)[:, None, None]
    if end == "SC":
        return (1 / (np.tanh(theta) * z))[:, None, None]
    d, o = 1 / (np.tanh(theta) * z), -1 / (np.sinh(np.minimum(theta.real, 300) + 1j * theta.imag) * z)
    return np.moveaxis(np.array([[d, o], [o, d]]), 2, 0)


def _reduce(y: np.ndarray, n: int, with_move: bool = False) -> Any:
    """Eliminate the nodes after the first ``n``, into which no current goes."""
    if y.shape[1] == n:
        move = np.broadcast_to(np.eye(n, dtype=complex), (len(y), n, n))
        return (y, move) if with_move else y
    t = np.swapaxes(np.linalg.solve(np.swapaxes(y[:, n:, n:], 1, 2), np.swapaxes(y[:, :n, n:], 1, 2)), 1, 2)      # Ypi / Yii
    red = y[:, :n, :n] - t @ y[:, n:, :n]
    return (red, np.concatenate([np.broadcast_to(np.eye(n, dtype=complex), (len(y), n, n)), -t], axis=2)) if with_move else red


def _s_to_y(s: np.ndarray, z0: float) -> np.ndarray:
    one = np.eye(s.shape[-1])
    try:
        return np.linalg.solve(one + s, one - s) / z0
    except np.linalg.LinAlgError:
        return np.linalg.solve(one * (1 + 1e-9) + s, one - s) / z0


def _y_to_s(y: np.ndarray, z: np.ndarray) -> np.ndarray:
    root = np.sqrt(z)
    yn, one = root[:, None] * y * root[None, :], np.eye(len(z))
    return np.linalg.solve(one + yn, one - yn)


def _noise_to_cy(y: np.ndarray, fmin: np.ndarray, gopt: np.ndarray, rn: np.ndarray, z0: float) -> np.ndarray:
    """Noise parameters of a two-port as the correlation of the noise currents at its two ports."""
    yopt = (1 - gopt) / (1 + gopt) / z0
    ca = np.empty_like(y)
    ca[:, 0, 0] = rn
    ca[:, 0, 1] = (fmin - 1) / 2 - rn * np.conj(yopt)
    ca[:, 1, 0] = np.conj(ca[:, 0, 1])
    ca[:, 1, 1] = rn * np.abs(yopt) ** 2
    t = np.zeros_like(y)
    t[:, 0, 0], t[:, 0, 1], t[:, 1, 0] = -y[:, 0, 0], 1, -y[:, 1, 0]
    return 4 * K_B * T0 * t @ ca @ np.conj(np.swapaxes(t, 1, 2))


@lru_cache(maxsize=32)
def _touchstone(name: str, text: str) -> tuple[np.ndarray, np.ndarray, float, tuple | None]:
    from ..analysis import RFAnalysisError, parse_touchstone
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "network.txt"
        body, noise = _split_noise(name, text)
        path.write_text(body, encoding="utf-8")
        try:
            net = parse_touchstone(path, filename_hint=name)
        except (RFAnalysisError, OSError) as error:
            raise DesignError(f"{name}: {error}") from error
    s = np.array(net.s, dtype=complex)
    f = np.array(net.frequencies_hz)
    order = np.argsort(f)
    if noise is not None:
        nf, fmin, gopt, rn = noise
        noise = (nf, fmin, gopt, rn * net.z0_ohms)
    return f[order], s[order], float(net.z0_ohms), noise


def _split_noise(name: str, text: str) -> tuple[str, tuple | None]:
    """A two-port file may go on with noise data: lines of five numbers, starting again at a low frequency."""
    if not name.lower().endswith(".s2p"):
        return text, None
    out, noise, last, scale = [], [], -1.0, 1e9
    for line in text.splitlines():
        bare = line.split("!", 1)[0].split()
        if bare and bare[0].startswith("#"):
            unit = (bare[0][1:] or (bare[1] if len(bare) > 1 else "ghz")).lower()
            scale = {"hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9}.get(unit, 1e9)
        try:
            numbers = [float(x) for x in bare]
        except ValueError:
            numbers = []
        if len(numbers) == 5 and (noise or numbers[0] < last):
            noise.append(numbers)
            continue
        if len(numbers) == 9:
            last = numbers[0]
        out.append(line)
    if not noise:
        return text, None
    n = np.array(sorted(noise))
    return "\n".join(out), (n[:, 0] * scale, 10 ** (n[:, 1] / 10), n[:, 2] * np.exp(1j * np.radians(n[:, 3])), n[:, 4])


# -- what comes out -----------------------------------------------------------------------------------------------------------------
def db(x: Any) -> np.ndarray:
    return 20 * np.log10(np.maximum(np.abs(x), 1e-15))


class Result:
    """S, Y and noise of a design over frequency, and what follows from them."""

    def __init__(self, f: np.ndarray, s: np.ndarray, y: np.ndarray, cy: np.ndarray | None, z: np.ndarray, warnings: list[str]) -> None:
        self.f, self.s, self.y, self.cy, self.z, self.warnings = f, s, y, cy, z, warnings

    @property
    def ports(self) -> int:
        return self.s.shape[1]

    def group_delay(self, i: int = 1, j: int = 0) -> np.ndarray:
        return -np.gradient(np.unwrap(np.angle(self.s[:, i, j])), 2 * math.pi * self.f) if len(self.f) > 1 else np.zeros(1)

    def two_port(self) -> dict[str, np.ndarray]:
        """Stability and gains of a two-port; its S-parameters are those of its own port impedances."""
        s11, s12, s21, s22 = self.s[:, 0, 0], self.s[:, 0, 1], self.s[:, 1, 0], self.s[:, 1, 1]
        delta = s11 * s22 - s12 * s21
        loop = np.maximum(np.abs(s12 * s21), 1e-30)
        k = (1 - np.abs(s11) ** 2 - np.abs(s22) ** 2 + np.abs(delta) ** 2) / (2 * loop)
        mu = (1 - np.abs(s11) ** 2) / np.maximum(np.abs(s22 - delta * np.conj(s11)) + loop, 1e-30)
        msg = np.abs(s21) / np.maximum(np.abs(s12), 1e-30)
        stable = (k > 1) & (np.abs(delta) < 1)
        mag = np.where(stable, msg * (k - np.sqrt(np.maximum(k * k - 1, 0))), msg)
        # k - √(k²-1) loses its digits for a large k
        mag = np.where(stable & (k > 1e4), msg / (2 * np.maximum(k, 1)), mag)
        return {"k": k, "mu": mu, "delta": np.abs(delta), "gmax_db": 10 * np.log10(np.maximum(mag, 1e-30)), "stable": stable}

    def noise(self) -> dict[str, np.ndarray] | None:
        """Noise figure from port 1 to port 2 in the ports' impedances, and the noise parameters."""
        if self.cy is None or self.ports != 2:
            return None
        y21 = self.y[:, 1, 0]
        ok = np.abs(y21) > 1e-15
        y21 = np.where(ok, y21, 1)
        t = np.zeros_like(self.y)
        t[:, 0, 1], t[:, 1, 0], t[:, 1, 1] = -1 / y21, 1, -self.y[:, 0, 0] / y21
        ca = t @ self.cy @ np.conj(np.swapaxes(t, 1, 2)) / (4 * K_B * T0)
        rn = np.maximum(ca[:, 0, 0].real, 1e-15)
        g, cross = ca[:, 1, 1].real, ca[:, 0, 1]
        bopt = cross.imag / rn
        yopt = np.sqrt(np.maximum(g / rn - bopt ** 2, 0)) + 1j * bopt
        fmin = 1 + 2 * (cross.real + rn * yopt.real)
        ys = 1 / self.z[0]
        fig = np.where(ok, 1 + (g + rn * ys ** 2 + 2 * ys * cross.real) / ys, np.nan)
        gopt = (ys - yopt) / (ys + yopt)
        return {"nf_db": 10 * np.log10(np.maximum(fig, 1.0)), "fmin_db": 10 * np.log10(np.maximum(fmin, 1.0)), "rn": rn, "gopt": gopt}

    def at(self, f: float) -> int:
        return int(np.argmin(np.abs(self.f - f)))


#: Quantities a goal, a yield limit or a plot may name; sij and phases are made on demand
def measure(result: Result, name: str) -> np.ndarray:
    """``s21_db``, ``s11_deg``, ``vswr1``, ``gd21_ns``, ``k``, ``mu``, ``gmax_db``, ``nf_db``, ``fmin_db``, ``zin1_re``, ``zin1_im``."""
    if m := re.fullmatch(r"s(\d)(\d)_(db|deg|mag)", name):
        i, j = int(m[1]) - 1, int(m[2]) - 1
        if not (0 <= i < result.ports and 0 <= j < result.ports):
            raise DesignError(f"{name}: the design has {result.ports} ports")
        s = result.s[:, i, j]
        return db(s) if m[3] == "db" else np.degrees(np.angle(s)) if m[3] == "deg" else np.abs(s)
    if m := re.fullmatch(r"(vswr|zin)(\d)(?:_(re|im))?", name):
        i = int(m[2]) - 1
        if not 0 <= i < result.ports or (m[1] == "zin") != bool(m[3]):
            raise DesignError(f"{name}: no such quantity")
        g = result.s[:, i, i]
        if m[1] == "vswr":
            a = np.minimum(np.abs(g), 1 - 1e-9)
            return (1 + a) / (1 - a)
        z = result.z[i] * (1 + g) / np.where(np.abs(1 - g) < 1e-12, 1e-12, 1 - g)
        return z.real if m[3] == "re" else z.imag
    if m := re.fullmatch(r"gd(\d)(\d)_ns", name):
        if max(int(m[1]), int(m[2])) > result.ports or "0" in m.groups():
            raise DesignError(f"{name}: the design has {result.ports} ports")
        return result.group_delay(int(m[1]) - 1, int(m[2]) - 1) * 1e9
    if name in ("k", "mu", "gmax_db", "nf_db", "fmin_db"):
        if result.ports != 2:
            raise DesignError(f"{name} needs a design with two ports")
        table = result.noise() if name in ("nf_db", "fmin_db") else result.two_port()
        if table is None:
            raise DesignError("the noise was not computed")
        return table[name]
    raise DesignError(f"there is no quantity {name!r}")


def touchstone(result: Result, title: str = "") -> str:
    """The result as a Touchstone file (real and imaginary part). Unequal port impedances are brought to the first one's."""
    z = result.z
    s = result.s if np.allclose(z, z[0]) else _y_to_s(result.y, np.full(len(z), z[0]))
    n = result.ports
    out = [f"! {title or 'embeddyn RF design'}".replace("\n", " "), f"# Hz S RI R {z[0]:g}"]
    for f, m in zip(result.f, s, strict=True):
        cells = [f"{x.real:.9g} {x.imag:.9g}" for x in (m.T if n == 2 else m).ravel()]
        if n <= 2:
            out.append(f"{f:.10g} " + " ".join(cells))
        else:
            for i in range(n):
                row = cells[i * n:(i + 1) * n]
                for k in range(0, n, 4):
                    out.append((f"{f:.10g} " if i == k == 0 else "  ") + " ".join(row[k:k + 4]))
    return "\n".join(out) + "\n"
