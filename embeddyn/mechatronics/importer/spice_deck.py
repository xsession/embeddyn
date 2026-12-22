"""A SPICE circuit from a netlist (KiCad, or read off a drawing by the schematic scanner).

Resistors, capacitors, inductors and ferrite beads come from their values; everything else needs a model::

    deck = SpiceDeck(netlist)
    deck.model("U3", ".subckt AMP p n vcc vee out ...", {"p": "3", "n": "2", "vcc": "8", "vee": "4", "out": "1"}, "a")
    deck.leave_out("J2", "PMT1")
    answer = deck.run(["Vin vin 0 5", ".tran 10u 20m"], {"vcc": "v(vcc)"})

Node names are the net names in lower case with everything SPICE could misread replaced (``+4V0`` is ``p4v0``, ``-Vin``
``mvin``): ask ``deck.node("+4V0")``. A part without a value or a model is an error, not a guess.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from .kicad_netlist import Netlist

_SCALE = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0, "r": 1.0, "k": 1e3, "meg": 1e6, "g": 1e9}
_VALUE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(meg|[pnuµμmkrg])?\s*(ohms?|Ω|Ω|f|h)?(?![a-z])", re.I)
_INFIX = re.compile(r"^\s*(\d+)([pnuµμmkrg])(\d+)\s*(ohms?|Ω|Ω|f|h)?(?![a-z])", re.I)      # 4k7, 2n2, 0R1

_FAILED = re.compile(r"simulation\(s\) aborted|timestep too small|iteration limit reached|singular matrix|stepping failed|no such vector|no convergence", re.I)


class SpiceError(ValueError):
    pass


def value(text: str, kind: str = "") -> float:
    """``10KOhm``, ``1MEG``, ``4.7nF``, ``4k7`` as a number. ``kind`` R: a capital M is mega, as on drawings; a small m milli."""
    infix = _INFIX.match(text)
    found = infix or _VALUE.match(text)
    if not found:
        raise SpiceError(f"{text!r} is not a value")
    if infix:
        number, prefix = float(f"{infix[1]}.{infix[3]}"), infix[2]
    else:
        number, prefix = float(found[1].replace(",", ".")), found[2] or ""
    if prefix == "M" and kind.upper() == "R":
        prefix = "meg"
    return number * _SCALE[prefix.lower()]


class SpiceDeck:
    def __init__(self, netlist: Netlist, ground: str = "GND") -> None:
        self.netlist = netlist
        self.nodes: dict[str, str] = {}
        used = {"0"}
        for net in netlist.nets:
            if net.name.upper() == ground.upper():
                self.nodes[net.name] = "0"
                continue
            name = net.name.lower()
            name = re.sub(r"^\+", "p", re.sub(r"^-", "m", name))
            name = base = re.sub(r"\W+", "_", name).strip("_") or "net"
            count = 1
            while name in used:
                count += 1
                name = f"{base}_{count}"
            used.add(name)
            self.nodes[net.name] = name
        self.pins = {(node.ref, node.pin): self.nodes[net.name] for net in netlist.nets for node in net.nodes}
        self.models: dict[str, list[str]] = {}
        self.texts: list[str] = []
        self.left: set[str] = set()

    def node(self, net: str) -> str:
        if net not in self.nodes:
            raise SpiceError(f"no net {net!r}")
        return self.nodes[net]

    def model(self, ref: str, text: str, ports: dict[str, str], unit: str = "", params: str = "") -> None:
        """``text`` is a .subckt; ``ports`` its port names -> the part's pin number (or ``=node`` for a node of its own)."""
        head = re.search(r"^\s*\.subckt\s+(\S+)\s+(.*)$", text, re.I | re.M)
        if not head:
            raise SpiceError(f"{ref}: the model needs a .subckt line")
        names = [n for n in re.split(r"\s+", re.split(r"\bparams:|\S+\s*=", head[2], maxsplit=1, flags=re.I)[0].strip()) if n]
        if set(names) != set(ports):
            raise SpiceError(f"{ref}: the model has the ports {' '.join(names)}, given were {' '.join(ports)}")
        nodes = []
        for name in names:
            pin = ports[name]
            if pin.startswith("="):
                nodes.append(pin[1:])
            elif (ref, pin) in self.pins:
                nodes.append(self.pins[ref, pin])
            else:
                raise SpiceError(f"{ref} has no pin {pin} in the netlist")
        if text not in self.texts:
            self.texts.append(text)
        self.models.setdefault(ref, []).append(f"X{ref}{unit} {' '.join(nodes)} {head[1]} {params}".rstrip())

    def leave_out(self, *refs: str) -> None:
        for ref in refs:
            if ref not in self.netlist.components:
                raise SpiceError(f"no part {ref}")
            self.left.add(ref)

    def lines(self) -> list[str]:
        out, missing = [], []
        for ref, part in sorted(self.netlist.components.items()):
            if ref in self.left:
                continue
            if ref in self.models:
                out += self.models[ref]
                continue
            pins = sorted(pin for r, pin in self.pins if r == ref)
            letters = re.match(r"[A-Za-z]*", ref)[0].upper()
            if letters == "TP":
                continue
            if letters in ("FB", "R", "C", "L") and len(pins) == 2:
                a, b = (self.pins[ref, p] for p in pins)
                try:
                    if letters == "FB":                     # a bead: its winding, and its losses above some MHz
                        out += [f"R{ref} {a} {ref}_x 1", f"L{ref} {ref}_x {b} 3u", f"R{ref}p {ref}_x {b} 1800"]
                    else:
                        number = value(part.value, letters)
                        out.append(f"{letters}{ref[len(letters):]} {a} {b} {max(number, 1e-3) if letters == 'R' else number:g}")
                    continue
                except SpiceError as error:
                    missing.append(f"{ref} ({error})")
                    continue
            missing.append(f"{ref} ({part.value or 'no value'})")
        if missing:
            raise SpiceError("no model for " + ", ".join(missing))
        return out

    def text(self, extra: list[str]) -> str:
        # rshunt: a net held by capacitors alone still has a voltage
        return "\n".join(["* " + self.netlist.source.name, *self.lines(), *self.texts, ".options rshunt=1e12", *extra, ".end"])

    def run(self, extra: list[str], ask: dict[str, str], timeout: float = 60.0) -> dict[str, list[float]]:
        """Run the analysis named in ``extra`` (.op, .tran, .ac) and give each expression of ``ask`` as its values.
        ``time`` or ``frequency`` can be asked for; AC results are magnitudes with ``mag(v(out))``."""
        return run_deck(self.text(extra), ask, timeout)


def run_deck(text: str, ask: dict[str, str], timeout: float = 60.0) -> dict[str, list[float]]:
    # in a process of its own: a bad model can end ngspice, and one process holds one circuit
    try:
        done = subprocess.run([sys.executable, "-c", "from embeddyn.mechatronics.importer.spice_deck import _worker; _worker()"], text=True,
                              capture_output=True, input=json.dumps({"deck": text, "ask": ask}), timeout=timeout, cwd=Path(__file__).resolve().parents[3])
    except subprocess.TimeoutExpired:
        raise SpiceError(f"ngspice found no answer in {timeout:g} s") from None
    last = done.stdout.strip().splitlines()[-1:] or [""]
    try:
        answer = json.loads(last[0])
    except ValueError:
        raise SpiceError((done.stderr.strip().splitlines() or ["ngspice ended without an answer"])[-1]) from None
    if "error" in answer:
        raise SpiceError(answer["error"])
    return answer["values"]


def _worker() -> None:
    from ..adapters.ngspice_shared import NgspiceError, _Ngspice, find_library
    asked = json.loads(sys.stdin.read())
    try:
        spice = _Ngspice(find_library(), sync=False)
        spice.load([line for line in asked["deck"].splitlines() if line.strip()])
        spice.command("run")
        values = {}
        for index, (name, expression) in enumerate(asked["ask"].items()):
            spice.command(f"let ask{index} = real({expression})")
            values[name] = [float(v) for v in spice.vector(f"ask{index}")]
        # ngspice keeps its last guess when it finds no solution: that is no answer
        settled = any("Transient op finished successfully" in line for line in spice.output)       # its last way to a start
        failed = [line for line in spice.output if _FAILED.search(line) and not (settled and "stepping failed" in line)]
        if failed:
            raise NgspiceError("ngspice found no solution:\n" + "\n".join(spice.output[-12:]))
        answer = {"values": values}
    except (NgspiceError, OSError) as error:
        answer = {"error": str(error)}
    print("\n" + json.dumps(answer), flush=True)
