"""Analyses of a SPICE circuit as in LTspice: one analysis, any number of steps, waveforms by expression.

    lab = run(netlist_text, ".ac dec 50 1 10meg", [".step param c list 1n 10n", ".meas bw WHEN mag(V(out))=0.707"])
    x, y = lab.trace("V(out)/V(in)", step=1)
    lab.measures            # [{"name": "bw", "values": [...]}]

- **Analyses**: ``.op``, ``.tran``, ``.ac``, ``.dc``, ``.noise``, ``.tf``, ``.pz``. LTspice's ``.tran 10m`` is understood.
- **Steps**: ``.step param|temp|SOURCE|MODEL(par)|PART`` with ``list``, ``dec``, ``oct`` or start, stop, increment; several
  lines are nested. ``mc(x, tol)``, ``gauss(sigma)``, ``flat(x)`` in a value are drawn anew for every step, and
  :class:`Spread` varies all resistors, capacitors, inductors by their tolerance (random, or every worst-case corner).
- **Waveforms**: every node voltage, and the current into every pin of every part on the top level (a 0 V source sits in
  each pin, so it is right in AC and for subcircuits too). Expressions are evaluated here, not by ngspice.
- **.meas** and **.four** are worked out here too, for every step.

Each step is a circuit of its own, in processes of their own: a circuit without a solution fails alone.
"""
from __future__ import annotations

import itertools
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

import numpy as np

MAX_STEPS = 2000
KINDS = ("op", "tran", "ac", "dc", "noise", "tf", "pz")
_NUMBER = re.compile(r"^[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?", re.I)
_SI = {"t": 1e12, "g": 1e9, "meg": 1e6, "k": 1e3, "mil": 25.4e-6, "m": 1e-3, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "n": 1e-9, "p": 1e-12, "f": 1e-15}


class LabError(ValueError):
    pass


def number(text: str) -> float:
    """``4.7k``, ``10meg``, ``100nF``, ``1e-3``, LTspice's ``4k7``."""
    text = str(text).strip().strip("{}")
    found = _NUMBER.match(text)
    if not found:
        raise LabError(f"{text!r} is not a number")
    rest = text[found.end():].lower()
    infix = re.fullmatch(r"([a-zµμ])(\d+)", rest)
    if infix and infix[1] in _SI and "." not in found[0] and "e" not in found[0].lower():
        return float(f"{found[0]}.{infix[2]}") * _SI[infix[1]]
    if rest and not re.fullmatch(r"[a-zµμΩω°]+", rest):
        raise LabError(f"{text!r} is not a number")
    for suffix in ("meg", "mil"):
        if rest.startswith(suffix):
            return float(found[0]) * _SI[suffix]
    return float(found[0]) * _SI.get(rest[:1], 1.0)


# -- cards -------------------------------------------------------------------------------------------------------------

def join(text: str) -> list[str]:
    """The cards of a netlist, continuation lines joined, comments and ``.control`` blocks gone; the first line is its title."""
    lines = text.splitlines()
    out: list[str] = [("* " + lines[0].lstrip("* ")) if lines else "* circuit"]
    # a first line that is a card (a deck written by hand without a title) is kept
    if lines and re.match(r"^\s*\.(param|model|subckt|include|lib|options?|tran|ac|dc)\b", lines[0], re.I):
        out.append(lines[0].strip())
    control = False
    for raw in lines[1:]:
        line = re.split(r"\s;|^;|\s\$\s", raw, maxsplit=1)[0].strip()
        if not line or line.startswith("*"):
            continue
        low = line.lower()
        if low.startswith(".control"):
            control = True
        if not control:
            if line.startswith("+") and len(out) > 1:
                out[-1] += " " + line[1:].strip()
            else:
                out.append(line)
        if low.startswith(".endc"):
            control = False
    return out


def _split(card: str) -> list[str]:
    """Words of a card; (…), {…}, "…" and ``a = b`` stay whole."""
    words, word, depth, quote = [], "", 0, ""
    for char in re.sub(r"\s*=\s*", "=", card):
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char in "({":
            depth += 1
        elif char in ")}":
            depth = max(0, depth - 1)
        if char.isspace() and not depth and not quote:
            if word:
                words.append(word)
            word = ""
        else:
            word += char
    return words + ([word] if word else [])


_ANALYSIS = re.compile(r"^\.(op|tran|ac|dc|noise|tf|pz)\b", re.I)
_OURS = re.compile(r"^\.(step|meas|measure|four|save|probe|print|plot|backanno|end|wave|net)\b", re.I)


@dataclass
class Deck:
    title: str
    cards: list[str]                    # everything ngspice gets, without analysis
    analysis: str = ""
    steps: list[str] = field(default_factory=list)
    measures: list[str] = field(default_factory=list)
    fours: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def read(text: str, analysis: str = "", directives: Iterable[str] = ()) -> Deck:
    """A netlist and what is asked of it. An analysis given here counts more than those written in the netlist."""
    cards = join(text)
    title, body = cards[0], cards[1:]
    # the netlist's own steps and measurements count, unless directives name some
    extra = join("*\n" + "\n".join(directives))[1:]
    deck, own = Deck(title, []), []
    for index, card in enumerate([*body, *extra]):
        low = card.lower()
        if _ANALYSIS.match(card):
            own.append(card)
        elif low.startswith(".step"):
            deck.steps.append(card)
        elif low.startswith((".meas", ".measure")):
            deck.measures.append(card)
        elif low.startswith(".four"):
            deck.fours.append(card)
        elif low.startswith((".net ", ".wave")):
            deck.notes.append(f"{card.split()[0]} is not supported and was left out")
        elif not _OURS.match(card):
            deck.cards.append(card)
    deck.analysis = analysis.strip() or (own[-1] if own else "")
    if not deck.analysis:
        raise LabError("Which analysis? Give one: .op, .tran 10m, .ac dec 50 1 10meg, .dc V1 0 5 0.1, .noise V(out) V1 dec 10 1 100k, .tf V(out) V1.")
    if not _ANALYSIS.match(deck.analysis):
        raise LabError(f"{deck.analysis.split()[0]} is not an analysis; known are {', '.join('.' + k for k in KINDS)}")
    return deck


_NODES = {"R": 2, "C": 2, "L": 2, "D": 2, "V": 2, "I": 2, "B": 2, "E": 4, "G": 4, "F": 2, "H": 2, "S": 4, "W": 2, "T": 4, "O": 4, "U": 3, "Q": 3, "M": 4, "J": 3, "Z": 3}
_PINS = {"Q": "cbes", "M": "dgsb", "J": "dgs", "Z": "dgs", "D": "ak"}


def _definitions(cards: list[str], folder: Path | None) -> tuple[dict[str, int], set[str]]:
    """Pins of the subcircuits by name, and the names of the models, those in included files too."""
    subs: dict[str, int] = {}
    models: set[str] = set()
    seen: set[Path] = set()

    def look(lines: Iterable[str]) -> None:
        for card in lines:
            low = card.lower()
            if low.startswith(".subckt"):
                words = _split(card)
                pins = list(itertools.takewhile(lambda w: "=" not in w and w.lower() not in ("params:", "params"), words[2:]))
                subs[words[1].lower()] = len(pins)
            elif low.startswith(".model"):
                models.add(re.split(r"[\s(]", card.split(None, 1)[1], maxsplit=1)[0].lower())
            elif low.startswith((".include", ".inc", ".lib")):
                words = _split(card)
                if len(words) > 1:
                    path = Path(words[1].strip("\"'")).expanduser()
                    path = path if path.is_absolute() else (folder or Path.cwd()) / path
                    if path.is_file() and path.resolve() not in seen:
                        seen.add(path.resolve())
                        look(join("*\n" + read_text(path)))
    look(cards)
    return subs, models


def read_text(path: Path) -> str:
    """LTspice writes UTF-16 or the Windows code page, others UTF-8."""
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    if len(data) > 3 and data[1] == 0 and data[3] == 0:
        return data.decode("utf-16-le")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _ideal(card: str) -> str | None:
    """LTspice's piecewise linear diode ``.model D D(Ron= Roff= Vfwd= Vrev=)`` as a subcircuit; None for any other model."""
    found = re.match(r"^\.model\s+(\S+?)\s*(?:\s|(?=\())d\b\s*\(?(.*?)\)?\s*$", card, re.I)
    values = dict((k.lower(), v) for k, v in re.findall(r"(\w+)\s*=\s*(\{[^}]*\}|[^\s,()]+)", found[2])) if found else {}
    if not {"ron", "roff", "vfwd"} & set(values):
        return None
    on, off, forward = values.get("ron", "1"), values.get("roff", "1g"), values.get("vfwd", "0")
    strip = lambda text: text.strip("{}")
    # smooth over a few mV, so that the solver finds its way round the corner
    soft = lambda over, ohms: f"(({over})+sqrt(({over})*({over})+1e-6))/2/({strip(ohms)})"
    current = f"V(a,k)/({strip(off)})+" + soft(f"V(a,k)-({strip(forward)})", on)
    if "vrev" in values:
        back = strip(values["vrev"])
        current += "-" + soft(f"-V(a,k)-({back})", values.get("rrev", on))
    return f".subckt {found[1]} a k\nB1 a k I={{0}}\n.ends".replace("{0}", current)


def probe(cards: list[str], folder: Path | None = None) -> tuple[list[str], dict[str, dict[str, Any]], list[str]]:
    """The cards with a 0 V source in every pin of the top level, the parts with where their currents are read, the nodes.

    ``parts[ref] = {"letter", "nodes": [...], "pins": [names], "sense": [[source, sign], ...]}``
    """
    subs, models = _definitions(cards, folder)
    lines: list[str] = []
    ideal: dict[str, str] = {}
    for card in cards:
        made = _ideal(card) if card.lower().startswith(".model") else None
        if made:
            ideal[made.split()[1].lower()] = made
    parts: dict[str, dict[str, Any]] = {}
    nodes: dict[str, None] = {}
    depth = 0
    for card in cards:
        low = card.lower()
        if low.startswith(".model") and card.split(None, 1)[1].split("(")[0].split()[0].lower() in ideal:
            lines += ideal[card.split(None, 1)[1].split("(")[0].split()[0].lower()].splitlines()
            continue
        if low.startswith(".subckt"):
            depth += 1
        if depth or card[0] in ".*+" or not card[0].isalpha():
            if depth and card[0] in "dD":
                words = _split(card)
                if len(words) > 3 and words[3].lower() in ideal:
                    card = f"X{words[0]} {' '.join(words[1:4])}"
            lines.append(card)
            if low.startswith(".ends"):
                depth -= 1
            continue
        words = _split(card)
        ref, letter, rest = words[0], words[0][0].upper(), words[1:]
        if letter == "K":
            lines.append(card)
            continue
        if letter == "A":
            raise LabError(f"{ref}: LTspice's built-in A-devices (gates, flip-flops, modulators) are not known to ngspice; use a subcircuit or a B source.")
        if letter == "X":
            plain = list(itertools.takewhile(lambda w: "=" not in w and w.lower() not in ("params:", "params"), rest))
            if not plain:
                raise LabError(f"{ref}: no subcircuit named")
            name = plain[-1]
            if name.lower() not in subs:
                raise LabError(f"{ref} uses the subcircuit {name}, which is not defined. Add its model (.subckt … .ends) or a .lib line with its file.")
            count = len(plain) - 1
            if count != subs[name.lower()]:
                raise LabError(f"{ref} has {count} pins, its subcircuit {name} {subs[name.lower()]}")
        elif letter in "QM":
            limit = {"Q": 4, "M": 7}[letter]
            count = next((i for i, w in enumerate(rest[:limit + 1]) if i >= 3 and w.lower() in models), min(_NODES[letter], len(rest) - 1))
        else:
            count = _NODES.get(letter, 2)
            if letter in "EG" and len(rest) > 2 and re.match(r"(value|vol|cur|table|laplace|poly|i|v)\b\s*[={(]?", rest[2], re.I) and not re.fullmatch(r"\w+", rest[2]):
                count = 2
        if len(rest) < count:
            raise LabError(f"{ref} needs {count} nodes: {card}")
        at, tail = [n.lower() for n in rest[:count]], rest[count:]
        at = ["0" if n in ("gnd", "gnd!") else n for n in at]
        if letter == "D" and tail and tail[0].lower() in ideal:
            letter_now, tail = "X", tail[:1]
        else:
            letter_now = ""
        nodes.update(dict.fromkeys(at))
        pins = list(_PINS.get(letter, "")[:count]) or [str(i + 1) for i in range(count)]
        key = ref.lower()
        sense: list[Any] = []
        if letter in "VL":                              # their own branch
            sense = [[ref.lower(), 1], [ref.lower(), -1]]
            lines.append(" ".join([ref, *at, *tail]))
        else:
            port = 2 if letter in "EG" else count       # the control pins take no current
            fed = list(at)
            for index in range(port if letter == "X" else port - 1):
                fed[index] = f"z.{key}.{index}"
                lines.append(f"Vz.{key}.{index} {at[index]} {fed[index]} dc 0")
                sense.append([f"vz.{key}.{index}", 1])
            if letter != "X":
                sense += [None] * (port - 1 - len(sense)) + [[[s[0] for s in sense], -1]]
            sense += [[[], 1]] * (count - len(sense))
            lines.append(" ".join([letter_now + ref, *fed, *tail]))
        parts[key] = {"ref": ref, "letter": letter, "nodes": at, "pins": pins, "sense": sense}
    return lines, parts, [n for n in nodes if n != "0"]


# -- steps -------------------------------------------------------------------------------------------------------------

def _series(words: list[str], what: str) -> list[float]:
    kind = words[0].lower() if words else ""
    try:
        if kind == "list":
            values = [number(w) for w in words[1:]]
        elif kind in ("dec", "oct"):
            start, stop, points = number(words[1]), number(words[2]), number(words[3])
            if start <= 0 or stop <= start or points < 1:
                raise LabError(f"{what}: a {kind} sweep needs 0 < start < stop and points")
            base = 10.0 if kind == "dec" else 2.0
            count = int(math.floor(math.log(stop / start, base) * points + 1e-9)) + 1
            values = [start * base ** (k / points) for k in range(count)]
            if values[-1] < stop * (1 - 1e-9):
                values.append(stop)
        else:
            words = words[1:] if kind == "lin" else words
            start, stop, step = (number(w) for w in words[:3])
            if not step or (stop - start) / step < 0:
                raise LabError(f"{what}: the increment does not lead from {start:g} to {stop:g}")
            if (stop - start) / step > MAX_STEPS:
                raise LabError(f"{what}: more than {MAX_STEPS} steps")
            values = [start + k * step for k in range(int(math.floor((stop - start) / step + 1e-9)) + 1)]
    except (IndexError, ValueError) as error:
        if isinstance(error, LabError):
            raise
        raise LabError(f"{what}: give start, stop, increment, or list 1k 2k 5k, or dec 1 1k 10") from None
    if not values:
        raise LabError(f"{what}: no values")
    return values


def sweeps(cards: Iterable[str]) -> list[tuple[str, str, list[float]]]:
    """``(kind, name, values)`` of every ``.step`` line; kind is param, temp, model or part."""
    out = []
    for card in cards:
        words = _split(card)[1:]
        shape = ""
        if words and words[0].lower() in ("dec", "oct", "lin"):             # LTspice: .step dec param r 1 1k 10
            shape = words.pop(0)
        if len(words) < 2:
            raise LabError(f"{card}: say what to step")
        kind, name = "part", words.pop(0)
        if name.lower() == "param":
            kind, name = "param", words.pop(0)
        elif name.lower() == "temp":
            kind, name = "temp", "temp"
        elif re.fullmatch(r"(npn|pnp|nmos|pmos|njf|pjf|d|r|c|l|sw|csw|vdmos)", name, re.I) and "(" in words[0]:
            kind, name = "model", words.pop(0)
        elif re.fullmatch(r"[^()]+\([^()]+\)", name):
            kind = "model"
        if "=" in name:
            name, first = name.split("=", 1)
            words.insert(0, first)
        out.append((kind, name, _series(([shape] if shape else []) + words, card)))
    return out


@dataclass
class Spread:
    """Tolerances of all parts of a kind, in per cent; ``runs`` random draws, or the corners when ``worst``."""
    runs: int = 100
    percent: dict[str, float] = field(default_factory=dict)         # {"R": 1, "C": 10, "R7": 0.1}
    worst: bool = False
    normal: bool = False                                            # else every value within the tolerance is as likely
    seed: int = 1

    def of(self, ref: str) -> float:
        by_ref = {k.lower(): float(v) for k, v in self.percent.items()}
        return by_ref.get(ref.lower(), by_ref.get(ref[0].lower(), 0.0)) / 100


def _set_part(cards: list[str], ref: str, value: str) -> list[str]:
    out, found = [], False
    for card in cards:
        words = _split(card)
        if words[0].lower() == ref.lower():
            found = True
            letter = ref[0].upper()
            if letter not in "RCLVI":
                raise LabError(f"{ref}: only resistors, capacitors, inductors and sources have one value to step")
            tail = words[3:]
            if letter in "VI" and tail:                 # the DC value; the waveform stays
                if tail[0].lower() == "dc":
                    tail = tail[2:]
                elif _NUMBER.match(tail[0]) or tail[0].startswith("{"):
                    tail = tail[1:]
                tail = ["dc", value, *tail]
            else:
                index = next((i for i, w in enumerate(tail) if "=" not in w or w.lower().startswith(f"{letter.lower()}=")), None)
                tail = [value, *tail] if index is None else [*tail[:index], value, *tail[index + 1:]]
            card = " ".join([*words[:3], *tail])
        out.append(card)
    if not found:
        raise LabError(f".step: there is no part {ref}")
    return out


def apply(cards: list[str], setting: dict[tuple[str, str], float]) -> list[str]:
    """The cards with the values of one step."""
    for (kind, name), value in setting.items():
        text = repr(float(value))
        if kind == "part":
            cards = _set_part(cards, name, text)
        elif kind == "temp":
            cards = [c for c in cards if not c.lower().startswith(".temp")] + [f".temp {text}"]
        elif kind == "param":
            pattern, out = re.compile(rf"(?<![\w.]){re.escape(name)}\s*=\s*(\{{[^}}]*\}}|'[^']*'|\S+)", re.I), []
            for card in cards:
                if card.lower().startswith(".param"):
                    card = " ".join(_split(pattern.sub("", card)))
                    if card.lower() in (".param", ".params"):
                        continue
                out.append(card)
            cards = [f".param {name}={text}", *out]
        else:
            model, par = re.fullmatch(r"([^()]+)\(([^()]+)\)", name).groups()
            out, found = [], False
            for card in cards:
                if re.match(rf"\.model\s+{re.escape(model)}(?![\w-])", card, re.I):
                    found = True
                    new = re.sub(rf"(?<!\w){re.escape(par)}\s*=\s*[^\s,()]+", f"{par}={text}", card, flags=re.I)
                    if new == card and not re.search(rf"(?<!\w){re.escape(par)}\s*=", card, re.I):
                        new = f"{card[:-1]} {par}={text})" if card.rstrip().endswith(")") else f"{card} {par}={text}"
                    card = new
                out.append(card)
            if not found:
                raise LabError(f".step: there is no model {model}")
            cards = out
    return cards


_DRAW = re.compile(r"\b(mc|gauss|flat)\s*\(", re.I)


def _draws(card: str, dice: random.Random) -> str:
    """LTspice's random functions drawn once: mc(x, tol), gauss(sigma), flat(x)."""
    while True:
        found = _DRAW.search(card)
        if not found:
            return card
        depth, end = 1, found.end()
        while end < len(card) and depth:
            depth += {"(": 1, ")": -1}.get(card[end], 0)
            end += 1
        inside, name = card[found.end():end - 1], found[1].lower()
        if name == "mc":
            value, _, tolerance = inside.rpartition(",")
            made = f"(({value})*(1+({tolerance})*{dice.uniform(-1, 1):.9f}))"
        else:
            made = f"(({inside})*{(dice.gauss(0, 1) if name == 'gauss' else dice.uniform(-1, 1)):.9f})"
        card = card[:found.start()] + made + card[end:]


def _spreads(cards: list[str], spread: Spread) -> tuple[list[str], list[dict[str, float]]]:
    """The names of the parts that vary and, for every run, their factors; run 0 is the nominal circuit."""
    refs, depth = [], 0
    for card in cards:
        low = card.lower()
        depth += low.startswith(".subckt")
        if not depth and card[0].upper() in "RCL" and spread.of(card.split()[0]):
            refs.append(card.split()[0])
        depth -= low.startswith(".ends")
    if not refs:
        raise LabError("No part has a tolerance: give one for R, C, L or for single parts.")
    nominal = dict.fromkeys(refs, 1.0)
    if spread.worst:
        if len(refs) > 10:
            raise LabError(f"The corners of {len(refs)} parts are {2 ** len(refs)} circuits; give a tolerance to at most 10 parts, or use random runs.")
        return refs, [nominal, *({ref: 1 + sign * spread.of(ref) for ref, sign in zip(refs, signs)} for signs in itertools.product((-1, 1), repeat=len(refs)))]
    dice = random.Random(spread.seed)
    draw: Callable[[float], float] = (lambda t: 1 + max(-1.0, min(1.0, dice.gauss(0, 1 / 3))) * t) if spread.normal else (lambda t: 1 + dice.uniform(-t, t))
    return refs, [nominal, *({ref: draw(spread.of(ref)) for ref in refs} for _ in range(max(1, spread.runs)))]


def _scaled(cards: list[str], factors: dict[str, float]) -> list[str]:
    by_ref, out, depth = {k.lower(): v for k, v in factors.items()}, [], 0
    for card in cards:
        low = card.lower()
        depth += low.startswith(".subckt")
        words = _split(card)
        factor = None if depth else by_ref.get(words[0].lower())
        if factor not in (None, 1.0):
            index = next((i for i in range(3, len(words)) if "=" not in words[i] or words[i].lower().startswith(f"{words[0][0].lower()}=")), None)
            if index is None:
                raise LabError(f"{words[0]} has no value")
            value = words[index].split("=", 1)[-1]
            try:
                words[index] = repr(number(value) * factor)
            except LabError:
                inner = value.strip("{}'")
                words[index] = f"{{({inner})*{factor!r}}}"
            card = " ".join(words)
        out.append(card)
        depth -= low.startswith(".ends")
    return out


# -- the analysis ------------------------------------------------------------------------------------------------------

def _command(card: str, cards: list[str]) -> tuple[str, str]:
    """``(kind, ngspice's command)`` for an analysis card, with a hint when the circuit cannot answer it."""
    words = _split(card)
    kind = words[0][1:].lower()
    args = words[1:]
    if kind == "tran":
        flags = [w.lower() for w in args if w.lower() in ("uic", "startup", "steady", "nodiscard", "step")]
        values = [w for w in args if w.lower() not in ("uic", "startup", "steady", "nodiscard", "step")]
        if set(flags) - {"uic"}:
            raise LabError(f".tran … {' '.join(sorted(set(flags) - {'uic'}))} is not supported; start from zero with uic, or let the source rise with PULSE or PWL.")
        if not values:
            raise LabError(".tran needs its length, for example .tran 10m")
        numbers = [number(v) for v in values]
        step, stop = (0.0, numbers[0]) if len(numbers) == 1 else (numbers[0], numbers[1])
        start = numbers[2] if len(numbers) > 2 else 0.0
        if not stop > start >= 0:
            raise LabError(f".tran: the end {stop:g} s has to come after the start {start:g} s")
        longest = numbers[3] if len(numbers) > 3 and numbers[3] > 0 else (stop - start) / 500
        return kind, f"tran {step or min(longest, (stop - start) / 500)!r} {stop!r} {start!r} {longest!r}{' uic' if 'uic' in flags else ''}"
    if kind in ("ac", "noise"):
        rest = args[2:] if kind == "noise" else args
        if len(rest) < 4 or rest[0].lower() not in ("dec", "oct", "lin"):
            raise LabError(".noise V(out) V1 dec 10 1 100k" if kind == "noise" else ".ac needs its kind, points, start and stop: .ac dec 50 1 10meg")
        points, low, high = int(number(rest[1])), number(rest[2]), number(rest[3])
        if points < 1 or low <= 0 or high < low:
            raise LabError(f"{words[0]}: points and 0 < start ≤ stop are needed")
        if kind == "ac":
            if not any(c[0].upper() in "VI" and re.search(r"\bac\b", c, re.I) for c in cards):
                raise LabError("No source has an AC value. Write AC 1 in the value of the source that drives the circuit.")
            return kind, f"ac {rest[0]} {points} {low!r} {high!r}"
        return kind, f"noise {args[0].lower()} {args[1].lower()} {rest[0]} {points} {low!r} {high!r} 1"
    if kind == "dc":
        if len(args) != 4:
            raise LabError(".dc sweeps one source: .dc V1 0 5 0.1. For a second one add a .step line." if len(args) > 4 else ".dc needs a source, start, stop and increment: .dc V1 0 5 0.1")
        return kind, f"dc {args[0].lower()} {' '.join(repr(number(a)) for a in args[1:])}"
    if kind == "tf" and len(args) != 2 or kind == "pz" and len(args) != 6:
        raise LabError({"tf": ".tf V(out) V1", "pz": ".pz in 0 out 0 vol pz"}[kind])
    return kind, " ".join([kind, *args]).lower()                     # ngspice has every name in lower case


@dataclass
class Result:
    kind: str
    analysis: str
    nodes: list[str]
    parts: dict[str, dict[str, Any]]
    settings: list[dict[str, float]]                    # what was set in each step
    data: list[dict[str, np.ndarray] | None]            # vectors by name in lower case; None: no solution
    errors: dict[int, str]
    notes: list[str]
    seconds: float = 0.0
    measures: list[dict[str, Any]] = field(default_factory=list)
    harmonics: list[dict[str, Any]] = field(default_factory=list)
    cards: list[str] = field(default_factory=list)

    @property
    def axis(self) -> str:
        return {"tran": "time", "ac": "frequency", "noise": "frequency"}.get(self.kind, "sweep")

    def x(self, step: int) -> np.ndarray:
        data = self.data[step]
        if data is None:
            raise LabError(f"step {step + 1} has no solution: {self.errors.get(step, '')}")
        name = {"tran": "time", "ac": "frequency", "noise": "frequency"}.get(self.kind)
        found = data.get(name) if name else next((data[k] for k in data if k.endswith("-sweep")), None)
        return np.real(found) if found is not None else np.arange(len(next(iter(data.values()), [])), dtype=float)

    def current(self, step: int, ref: str, pin: str | None = None) -> np.ndarray:
        part = self.parts.get(ref.lower())
        if not part:
            raise LabError(f"there is no part {ref}")
        pins = [p.lower() for p in part["pins"]]
        index = 0
        if pin is not None:
            if pin.lower() in pins:
                index = pins.index(pin.lower())
            else:
                raise LabError(f"{part['ref']} has the pins {', '.join(part['pins'])}, not {pin}")
        source, sign = part["sense"][index]
        data = self.data[step]
        names = source if isinstance(source, list) else [source]
        total: Any = np.zeros(len(self.x(step)))
        for name in names:
            total = total + data[f"{name}#branch"]
        return sign * total

    def power(self, step: int, ref: str) -> np.ndarray:
        """Into the part: the sum over its pins of voltage and current (AC: complex power of the amplitudes, V·I*/2)."""
        part = self.parts.get(ref.lower())
        if not part:
            raise LabError(f"there is no part {ref}")
        total: Any = np.zeros(len(self.x(step)))
        for pin, node in zip(part["pins"], part["nodes"]):
            current = self.current(step, ref, pin)
            total = total + (self.voltage(step, node) * (np.conj(current) / 2 if self.kind == "ac" else current))
        return total

    def voltage(self, step: int, node: str) -> np.ndarray:
        node, data = node.lower(), self.data[step]
        if node in ("0", "gnd"):
            return np.zeros(len(self.x(step)))
        if self.kind == "noise":
            named = {"onoise": "onoise_spectrum", "inoise": "inoise_spectrum"}.get(node, f"onoise_{node}")
            if named in data:
                return data[named]
            raise LabError("a noise run knows V(onoise), V(inoise) and V(part) for each part's share")
        if node not in data:
            raise LabError(f"there is no node {node}")
        return data[node]

    def trace(self, expression: str, step: int = 0) -> tuple[np.ndarray, np.ndarray]:
        x = self.x(step)
        y = Expression(expression).value(self, step)
        y = np.broadcast_to(np.asarray(y), x.shape) if np.ndim(y) == 0 else np.asarray(y)
        return x, y

    def summary(self) -> dict[str, Any]:
        done = [d for d in self.data if d is not None]
        points = max((len(self.x(i)) for i, d in enumerate(self.data) if d is not None), default=0)
        out: dict[str, Any] = {
            "kind": self.kind, "analysis": self.analysis, "axis": self.axis, "nodes": self.nodes, "steps": [{k: v for k, v in s.items()} for s in self.settings],
            "parts": [{"ref": p["ref"], "pins": p["pins"], "nodes": p["nodes"]} for p in self.parts.values()], "points": points, "seconds": round(self.seconds, 3),
            "errors": {str(k): v for k, v in self.errors.items()}, "notes": self.notes, "measures": self.measures, "harmonics": self.harmonics,
        }
        if self.kind == "op" and done:
            first = next(i for i, d in enumerate(self.data) if d is not None)
            real = lambda v: float(np.real(v[0]))
            out["op"] = {"nodes": {n: real(self.voltage(first, n)) for n in self.nodes},
                         "parts": {p["ref"]: {"currents": {pin: real(self.current(first, p["ref"], pin)) for pin in p["pins"]}, "power": real(self.power(first, p["ref"]))} for p in self.parts.values()}}
        elif self.kind in ("tf", "pz"):
            clean = lambda v: float(np.real(v[0])) if np.isrealobj(v) else [float(np.real(v[0])), float(np.imag(v[0]))]
            out["values"] = [{k: clean(v) for k, v in d.items() if len(v)} if d is not None else None for d in self.data]
        elif self.kind == "noise" and done:
            out["noise"] = [None if d is None else {"onoise": _total(self.x(i), d["onoise_spectrum"]), "inoise": _total(self.x(i), d["inoise_spectrum"]),
                                                    "parts": sorted(([p["ref"], _total(self.x(i), d[f"onoise_{p['ref'].lower()}"])] for p in self.parts.values() if f"onoise_{p['ref'].lower()}" in d), key=lambda item: -item[1])}
                            for i, d in enumerate(self.data)]
        return out

    def csv(self, expressions: list[str], step: int | None = None) -> str:
        """The traces as a table; every step below the other, with what was set in it."""
        steps = [step] if step is not None else [i for i, d in enumerate(self.data) if d is not None]
        names = list(self.settings[0]) if self.settings and self.settings[0] else []
        head = [*names, self.axis]
        rows: list[str] = []
        for index in steps:
            columns, heads = [], []
            for text in expressions:
                x, y = self.trace(text, index)
                if np.iscomplexobj(y):
                    columns += [20 * np.log10(np.maximum(np.abs(y), 1e-300)), np.degrees(np.unwrap(np.angle(y)))]
                    heads += [f"{text} dB", f"{text} deg"]
                else:
                    columns.append(y)
                    heads.append(text)
            if not rows:
                rows.append(",".join(f'"{h}"' if re.search(r'[,"\s]', h) else h for h in [*head, *heads]))
            fixed = [f"{self.settings[index][n]:.9g}" for n in names]
            for k, at in enumerate(self.x(index)):
                rows.append(",".join([*fixed, f"{at:.9g}", *(f"{c[k]:.9g}" for c in columns)]))
        return "\n".join(rows) + "\n"


def _area(y: np.ndarray, x: np.ndarray) -> float:
    return float(np.sum((y[1:] + y[:-1]) / 2 * np.diff(x)))


def _total(x: np.ndarray, density: np.ndarray) -> float:
    return float(math.sqrt(max(0.0, _area(np.abs(density) ** 2, x)))) if len(x) > 1 else 0.0


# -- expressions -------------------------------------------------------------------------------------------------------

_TOKEN = re.compile(r"\s*(?:(?P<num>(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?(?:meg|mil|[tgkmunpfµμ](?![a-z_]))?)|(?P<name>[a-z_µ][\w.:#$+-]*(?=\s*\()|[a-z_µ]\w*)|(?P<op>\*\*|>=|<=|==|!=|&&|\|\||[-+*/^()<>,?:!]))", re.I)
_HOLD = re.compile(r"\b(v|i[xcbedgs]?|p)\s*\(([^()]*)\)", re.I)


def _deriv(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.gradient(y, x) if len(x) > 2 else np.zeros_like(y)


def _integral(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.concatenate([[0], np.cumsum((y[1:] + y[:-1]) / 2 * np.diff(x))]) if len(x) > 1 else np.zeros_like(y)


_FUNCTIONS: dict[str, tuple[int, Callable[..., Any]]] = {
    "abs": (1, np.abs), "mag": (1, np.abs), "re": (1, np.real), "im": (1, np.imag), "ph": (1, lambda v: np.degrees(np.unwrap(np.angle(v)))), "conj": (1, np.conj),
    "db": (1, lambda v: 20 * np.log10(np.maximum(np.abs(v), 1e-300))), "sqrt": (1, lambda v: np.sqrt(v + 0j) if np.iscomplexobj(v) else np.sqrt(np.maximum(v, 0))), "exp": (1, np.exp),
    "ln": (1, lambda v: np.log(np.maximum(v, 1e-300) if np.isrealobj(v) else v)), "log": (1, lambda v: np.log(np.maximum(v, 1e-300) if np.isrealobj(v) else v)), "log10": (1, lambda v: np.log10(np.maximum(v, 1e-300) if np.isrealobj(v) else v)),
    "sin": (1, np.sin), "cos": (1, np.cos), "tan": (1, np.tan), "atan": (1, np.arctan), "atan2": (2, np.arctan2), "tanh": (1, np.tanh),
    "min": (2, np.minimum), "max": (2, np.maximum), "pow": (2, lambda a, b: np.power(a, b)), "sgn": (1, np.sign), "floor": (1, np.floor), "ceil": (1, np.ceil), "round": (1, np.round),
    "u": (1, lambda v: (np.real(v) > 0) * 1.0), "limit": (3, lambda v, a, b: np.clip(v, np.minimum(a, b), np.maximum(a, b))), "if": (3, lambda c, a, b: np.where(np.real(c) > 0.5, a, b)),
}


class Expression:
    """``V(out)-V(in)``, ``V(a,b)*I(R1)``, ``Ic(Q1)``, ``Ix(U1:3)``, ``P(R1)``, ``db(V(out)/V(in))``, ``d(V(out))``, ``time``."""

    def __init__(self, text: str) -> None:
        self.text, self.held = text, []
        if not text.strip():
            raise LabError("an empty expression")

        def hold(match: re.Match[str]) -> str:              # node names may hold anything, so they are taken out first
            self.held.append((match[1].lower(), [w.strip() for w in match[2].split(",")]))
            return f" probe_{len(self.held) - 1}_ "
        plain, place, self.tokens = _HOLD.sub(hold, text), 0, []
        while plain[place:].strip():
            found = _TOKEN.match(plain, place)
            if not found:
                raise LabError(f"{text!r}: cannot read {plain[place:].strip()[:12]!r}")
            self.tokens.append((found.lastgroup, found[found.lastgroup]))
            place = found.end()

    def value(self, result: Result, step: int, known: dict[str, float] | None = None) -> Any:
        tokens, at = self.tokens, 0
        x = result.x(step)
        names: dict[str, Any] = {"pi": math.pi, "e": math.e, result.axis: x, "time": x, "freq": x, "frequency": x, "w": 2 * math.pi * x, "s": 2j * math.pi * x,
                                 **{k.lower(): v for k, v in result.settings[step].items()}, **{k.lower(): v for k, v in (known or {}).items()}}
        if result.kind != "tran":
            names.pop("time")
        if result.kind not in ("ac", "noise"):
            for name in ("freq", "frequency", "w", "s"):
                names.pop(name, None)

        def peek() -> str:
            return tokens[at][1] if at < len(tokens) else ""

        def take(wanted: str = "") -> tuple[str, str]:
            nonlocal at
            if at >= len(tokens) or wanted and tokens[at][1] != wanted:
                raise LabError(f"{self.text!r}: {wanted or 'something'} is missing")
            at += 1
            return tokens[at - 1]

        def probe_of(kind: str, args: list[str]) -> Any:
            if kind == "v":
                if len(args) not in (1, 2) or not args[0]:
                    raise LabError(f"{self.text!r}: V(node) or V(node, node)")
                return result.voltage(step, args[0]) - (result.voltage(step, args[1]) if len(args) == 2 else 0)
            if result.kind == "noise":
                raise LabError("a noise run has no currents")
            ref, _, pin = args[0].partition(":")
            if kind == "p":
                return result.power(step, ref)
            return result.current(step, ref, pin or (kind[1] if len(kind) == 2 and kind != "ix" else None))

        def atom() -> Any:
            kind, text = take()
            if text == "(":
                inner = ternary()
                take(")")
                return inner
            if text in ("-", "+", "!"):
                inner = power()
                return -inner if text == "-" else (np.real(inner) <= 0.5) * 1.0 if text == "!" else inner
            if kind == "num":
                return number(text)
            if kind != "name":
                raise LabError(f"{self.text!r}: {text!r} is out of place")
            held = re.fullmatch(r"probe_(\d+)_", text)
            if held:
                return probe_of(*self.held[int(held[1])])
            low = text.lower()
            if peek() == "(":
                take("(")
                args = [ternary()]
                while peek() == ",":
                    take(",")
                    args.append(ternary())
                take(")")
                wide = lambda v: np.broadcast_to(v, x.shape)
                if low in ("d", "deriv"):
                    return _deriv(x, wide(args[0]))
                if low in ("idt", "integ", "sdt"):
                    return _integral(x, wide(args[0]))
                if low in ("avg", "rms", "pp"):
                    return _reduce(low, x, wide(args[0]))
                if low == "delay" and len(args) == 2:
                    return np.interp(x - args[1], x, wide(args[0]))
                if low not in _FUNCTIONS:
                    raise LabError(f"{self.text!r}: there is no function {text}")
                count, work = _FUNCTIONS[low]
                if len(args) != count:
                    raise LabError(f"{self.text!r}: {text} takes {count} value{'s' if count > 1 else ''}")
                return work(*args)
            if low in names:
                return names[low]
            raise LabError(f"{self.text!r}: {text} is not known; a node is V({text})")

        def power() -> Any:
            left = atom()
            if peek() in ("**", "^"):
                take()
                return np.power(left, power())
            return left

        def level(inner: Callable[[], Any], work: dict[str, Callable[[Any, Any], Any]]) -> Callable[[], Any]:
            def go() -> Any:
                left = inner()
                while peek() in work:
                    left = work[take()[1]](left, inner())
                return left
            return go

        logic = lambda v: np.real(v) > 0.5
        product = level(power, {"*": np.multiply, "/": lambda a, b: np.divide(a, b)})
        total = level(product, {"+": np.add, "-": np.subtract})
        compare = level(total, {"<": lambda a, b: np.less(a, b) * 1.0, ">": lambda a, b: np.greater(a, b) * 1.0, "<=": lambda a, b: np.less_equal(a, b) * 1.0, ">=": lambda a, b: np.greater_equal(a, b) * 1.0,
                                "==": lambda a, b: np.equal(a, b) * 1.0, "!=": lambda a, b: np.not_equal(a, b) * 1.0})
        both = level(compare, {"&&": lambda a, b: (logic(a) & logic(b)) * 1.0, "||": lambda a, b: (logic(a) | logic(b)) * 1.0})

        def ternary() -> Any:
            test = both()
            if peek() == "?":
                take("?")
                yes = ternary()
                take(":")
                return np.where(logic(test), yes, ternary())
            return test

        with np.errstate(all="ignore"):
            out = ternary()
        if at < len(tokens):
            raise LabError(f"{self.text!r}: {peek()!r} is out of place")
        return out


def _reduce(kind: str, x: np.ndarray, y: np.ndarray) -> float:
    y = np.abs(y) if np.iscomplexobj(y) else y
    if kind == "max":
        return float(np.max(y))
    if kind == "min":
        return float(np.min(y))
    if kind == "pp":
        return float(np.max(y) - np.min(y))
    span = x[-1] - x[0]
    if not span:
        return float(abs(y[0]) if kind == "rms" else 0 if kind == "integ" else y[0])
    if kind == "rms":                       # exact for straight lines between the points
        a, b, h = y[:-1], y[1:], np.diff(x)
        return float(math.sqrt(max(0.0, np.sum((a * a + a * b + b * b) / 3 * h) / span)))
    total = float(_area(y, x))
    return total if kind == "integ" else total / span


# -- .meas and .four ---------------------------------------------------------------------------------------------------

_KEYS = {"at", "from", "to", "td", "rise", "fall", "cross", "val"}
_REDUCERS = {"avg", "max", "min", "pp", "rms", "integ"}


def _crossing(x: np.ndarray, y: np.ndarray, options: dict[str, str], after: float) -> float:
    """Where y goes through zero; the nth rise, fall or crossing of either kind, or the last."""
    edge = next((k for k in ("rise", "fall", "cross") if k in options), "cross")
    which = options.get(edge, "1").lower()
    a, b = y[:-1], y[1:]
    up, down = (a < 0) & (b >= 0), (a > 0) & (b <= 0)
    hits = np.nonzero(up if edge == "rise" else down if edge == "fall" else up | down)[0]
    places = [float(x[i] + (x[i + 1] - x[i]) * (-y[i]) / (y[i + 1] - y[i])) for i in hits]
    if y[0] == 0 and edge == "cross":
        places.insert(0, float(x[0]))
    places = [p for p in places if p >= after]
    index = -1 if which == "last" else int(number(which)) - 1
    if not places or index >= len(places):
        raise LabError("never")
    return places[index]


def _condition(text: str) -> str:
    """``V(out)=2.5`` as an expression that is zero there."""
    left, equals, right = text.partition("=")
    if not equals:
        raise LabError(f"{text!r}: a condition is expression=value")
    return f"({left})-({right})"


def measure(result: Result, step: int, card: str, known: dict[str, float]) -> tuple[str, float]:
    """One ``.meas`` line for one step."""
    raw = re.sub(r"\s*=\s*", "=", card)
    words = _split(raw)[1:]
    if words and words[0].lower() in ("tran", "ac", "dc", "op", "noise", "tf"):
        if words[0].lower() != result.kind:
            raise LabError(f"is for a .{words[0].lower()} run")
        words = words[1:]
    if len(words) < 2:
        raise LabError(f"{card}: a name and what to measure")
    name, words = words[0], words[1:]
    x = result.x(step)
    # gather the words into clauses: FIND …, WHEN …, TRIG …, TARG …, AVG …
    clauses: list[tuple[str, list[str], dict[str, str]]] = []
    for word in words:
        low = word.lower()
        key = low.split("=")[0]
        if low in ("find", "deriv", "param", "when", "trig", "targ") or low in _REDUCERS:
            clauses.append((low, [], {}))
        elif not clauses:
            raise LabError(f"{name}: {word} is not known; FIND, WHEN, AVG, MAX, MIN, PP, RMS, INTEG, DERIV, PARAM, TRIG … TARG are")
        elif "=" in word and key in _KEYS:
            clauses[-1][2][key] = word.split("=", 1)[1]
        else:
            clauses[-1][1].append(word)
    wave = lambda text: np.broadcast_to(np.asarray(Expression(text).value(result, step, known)), x.shape)
    flat = lambda values: np.abs(values) if np.iscomplexobj(values) else np.asarray(values, dtype=float)
    fixed = lambda text: float(np.real(np.ravel(Expression(text).value(result, step, known))[0]))

    def moment(kind: str, body: list[str], options: dict[str, str]) -> float:
        if "at" in options:
            return fixed(options["at"])
        text = "".join(body)
        condition = _condition(text) if "=" in text else f"({text})-({options['val']})" if "val" in options else ""
        if not condition:
            raise LabError(f"{name}: {kind.upper()} needs a condition such as V(out)=2.5")
        left, right = condition[1:].split(")-(", 1) if condition.count(")-(") == 1 else (None, None)
        values = flat(wave(left)) - flat(wave(right[:-1])) if left is not None else np.real(wave(condition))
        return _crossing(x, values, options, fixed(options["td"]) if "td" in options else -math.inf)

    by = {kind: (body, options) for kind, body, options in clauses}
    main, body, options = clauses[0]
    text = "".join(body)
    if main == "param":
        return name, fixed(text)
    if main in ("find", "deriv"):
        body_when = by.get("when")
        merged = {**(body_when[1] if body_when else {}), **options}
        at = moment("when", body_when[0] if body_when else [], merged)
        if not x[0] <= at <= x[-1]:
            raise LabError("outside the run")
        values = wave(text) if main == "find" else _deriv(x, flat(wave(text)))
        value = np.interp(at, x, np.real(values)) + (1j * np.interp(at, x, np.imag(values)) if np.iscomplexobj(values) else 0)
        return name, float(abs(value) if np.iscomplexobj(values) else value)
    if main == "when":
        return name, moment("when", body, options)
    low, high = float(x[0]), float(x[-1])
    if "trig" in by:
        low = moment("trig", *by["trig"])
        high = moment("targ", *by["targ"]) if "targ" in by else high
        if main == "trig":
            return name, high - low
    low, high = fixed(options["from"]) if "from" in options else low, fixed(options["to"]) if "to" in options else high
    low, high = max(low, float(x[0])), min(high, float(x[-1]))
    if high < low:
        raise LabError("the end comes before the start")
    values = flat(wave(text))
    inside = (x > low) & (x < high)
    return name, _reduce(main, np.concatenate([[low], x[inside], [high]]), np.concatenate([[np.interp(low, x, values)], values[inside], [np.interp(high, x, values)]]))


def measures(result: Result, cards: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    known: list[dict[str, float]] = [{} for _ in result.data]
    for card in cards:
        words = [w for w in _split(card)[1:] if w.lower() not in ("tran", "ac", "dc", "op", "noise", "tf")]
        entry: dict[str, Any] = {"name": words[0] if words else "?", "text": card, "values": []}
        for step, data in enumerate(result.data):
            if data is None:
                entry["values"].append(None)
                continue
            try:
                name, value = measure(result, step, card, known[step])
                known[step][name] = value
                entry["values"].append(value if math.isfinite(value) else None)
            except LabError as error:
                entry["values"].append(None)
                entry["error"] = str(error)
        out.append(entry)
    return out


def harmonics(result: Result, step: int, frequency: float, expression: str, count: int = 9, periods: int = 1) -> dict[str, Any]:
    """Fundamental, harmonics and distortion over the last whole periods, as LTspice's .four."""
    x, y = result.trace(expression, step)
    if result.kind != "tran":
        raise LabError(".four needs a .tran run")
    span = periods / frequency
    if x[-1] - x[0] < span * (1 - 1e-9):
        raise LabError(f"the run is shorter than {periods} period{'s' if periods > 1 else ''} of {frequency:g} Hz")
    # evenly spaced: the sums of the harmonics are then exact for them
    size = max(4096, 64 * count * periods)
    at = x[-1] - span + span * np.arange(size) / size
    wave = np.interp(at, x, np.real(y))
    lines = [2 * np.mean(wave * np.exp(-2j * math.pi * frequency * k * (at - at[0]))) for k in range(1, count + 1)]
    first = abs(lines[0])
    return {"expression": expression, "frequency": frequency, "dc": float(np.mean(wave)), "amplitudes": [float(abs(v)) for v in lines], "phases": [float(np.degrees(np.angle(v))) for v in lines],
            "thd": float(math.sqrt(sum(abs(v) ** 2 for v in lines[1:])) / first) if first > 0 else None}


_WINDOWS: dict[str, tuple[float, ...]] = {"none": (1.0,), "hann": (0.5, 0.5), "blackman": (0.35875, 0.48829, 0.14128, 0.01168), "flattop": (0.21557895, 0.41663158, 0.277263158, 0.083578947, 0.006947368)}


def spectrum(result: Result, expression: str, step: int = 0, window: str = "hann", low: float | None = None, high: float | None = None, points: int = 65536) -> tuple[np.ndarray, np.ndarray]:
    """Amplitude over frequency: a sine of 1 V peak shows 1 V on its line."""
    if result.kind != "tran":
        raise LabError("The spectrum is made from a .tran run.")
    if window not in _WINDOWS:
        raise LabError(f"windows: {', '.join(_WINDOWS)}")
    x, y = result.trace(expression, step)
    a, b = max(x[0], low if low is not None else x[0]), min(x[-1], high if high is not None else x[-1])
    if not b > a:
        raise LabError("the part of the run chosen is empty")
    points = int(min(max(points, 256), 2 ** 20))
    at = a + (b - a) * np.arange(points) / points
    turn = 2 * math.pi * np.arange(points) / points
    shape = sum(((-1) ** k) * c * np.cos(k * turn) for k, c in enumerate(_WINDOWS[window]))
    lines = np.abs(np.fft.rfft(np.interp(at, x, np.real(y)) * shape)) / np.sum(shape)
    lines[1:] *= 2
    if points % 2 == 0:
        lines[-1] /= 2
    return np.fft.rfftfreq(points, (b - a) / points), lines


def figures(x: np.ndarray, y: np.ndarray) -> dict[str, float]:
    """What one reads off a frequency response: peak, −3 dB corners, unity gain, phase margin."""
    gain = np.abs(y)
    out: dict[str, float] = {}
    if len(x) < 3 or not np.any(gain > 0):
        return out
    level, where = np.log(np.maximum(gain, 1e-300)), np.log(x)
    top = int(np.argmax(gain))
    out["peak"], out["peak_at"] = float(gain[top]), float(x[top])

    def cross(limit: float, indices: Iterable[int]) -> tuple[float, float] | None:
        for i in indices:
            if (level[i] - limit) * (level[i + 1] - limit) <= 0 and level[i] != level[i + 1]:
                part = (limit - level[i]) / (level[i + 1] - level[i])
                return float(math.exp(where[i] + part * (where[i + 1] - where[i]))), i + part
        return None
    limit = level[top] - math.log(2) / 2
    above, below = cross(limit, range(top, len(x) - 1)), cross(limit, range(top - 1, -1, -1))
    if above:
        out["high_3db"] = above[0]
    if below:
        out["low_3db"] = below[0]
    unity = cross(0.0, range(top, len(x) - 1)) if gain[top] > 1 else None
    if unity:
        phase = np.degrees(np.unwrap(np.angle(y)))
        i, part = int(unity[1]), unity[1] - int(unity[1])
        at = phase[i] + part * (phase[min(i + 1, len(x) - 1)] - phase[i])
        out["unity"], out["phase_at_unity"] = unity[0], float((at + 180) % 360 - 180)
        out["phase_margin"] = float((180 + out["phase_at_unity"] + 180) % 360 - 180)
    return out


def thin(x: np.ndarray, y: np.ndarray, pixels: int, logarithmic: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """What a screen of this width can show: the lowest and highest point of every column, so no peak gets lost."""
    if len(x) <= pixels * 4:
        return x, y
    place = np.log(np.maximum(x, x[x > 0][0] if np.any(x > 0) else 1)) if logarithmic else x
    column = np.minimum(((place - place[0]) / ((place[-1] - place[0]) or 1) * pixels).astype(int), pixels - 1)
    starts = np.nonzero(np.diff(column, prepend=-1))[0]
    keep = set()
    for a, b in zip(starts, [*starts[1:], len(x)]):
        part = y[a:b]
        keep.update((a, b - 1, a + int(np.argmin(part)), a + int(np.argmax(part))))
    index = np.array(sorted(keep))
    return x[index], y[index]


# -- running -----------------------------------------------------------------------------------------------------------

class Job:
    """A run that can be watched (``done`` of ``total``) and stopped."""

    def __init__(self) -> None:
        self.done, self.total, self.stopped, self.settled = 0, 0, False, False
        self.processes: list[subprocess.Popen[str]] = []
        self.lock = threading.Lock()

    def stop(self) -> None:
        with self.lock:
            self.stopped = True
            for process in self.processes:
                process.kill()


def run(text: str, analysis: str = "", directives: Iterable[str] = (), folder: Path | None = None, spread: Spread | None = None,
        timeout: float = 120.0, job: Job | None = None, workers: int | None = None) -> Result:
    """Run a netlist; see the module text. ``timeout`` counts for each step."""
    job, begun = job or Job(), time.perf_counter()
    deck = read(text, analysis, directives)
    steps = sweeps(deck.steps)
    total = math.prod(len(values) for _, _, values in steps) if steps else 1
    factors: list[dict[str, float] | None] = [None]
    if spread:
        _, factors = _spreads(deck.cards, spread)
    if total * len(factors) > MAX_STEPS:
        raise LabError(f"{total * len(factors)} circuits are more than the {MAX_STEPS} one run may have")
    dice = random.Random(spread.seed if spread else 1)
    lines_of: list[list[str]] = []
    settings: list[dict[str, float]] = []
    parts: dict[str, dict[str, Any]] = {}
    nodes: list[str] = []
    kind = command = ""
    for values in itertools.product(*(v for _, _, v in steps)):
        setting = {(k, n): value for (k, n, _), value in zip(steps, values)}
        for index, factor in enumerate(factors):
            cards = apply(deck.cards, setting)
            if factor:
                cards = _scaled(cards, factor)
            cards = [_draws(card, dice) for card in cards]
            kind, command = _command(deck.analysis, cards)
            lines, parts, nodes = probe(cards, folder)
            options = " ".join(c.lower() for c in cards if c.lower().startswith(".opt"))
            if "rshunt" not in options:
                lines.append(".options rshunt=1e12")
            lines_of.append([deck.title, *lines, ".end"])
            settings.append({**{n: v for (_, n), v in setting.items()}, **({"run": float(index)} if len(factors) > 1 else {})})
    if not nodes:
        raise LabError("The circuit is empty.")
    job.total = len(lines_of)
    data, errors = _execute(lines_of, kind, command, folder, timeout, job, workers)
    if job.stopped:
        raise LabError("The run was stopped.")
    if all(d is None for d in data):
        raise LabError(errors.get(0) or "ngspice gave no answer")
    result = Result(kind, deck.analysis, nodes, parts, settings, data, errors, deck.notes, cards=lines_of[0])
    if job.settled:
        result.notes.append("The circuit has no resting point (it oscillates, or switches back and forth); it was left to settle, and the state it had then was used.")
    result.measures = measures(result, deck.measures)
    for card in deck.fours:
        words = _split(card)[1:]
        frequency, rest = number(words[0]), words[1:]
        whole = [int(number(w)) for w in rest if re.fullmatch(r"\d+", w)]
        for expression in (w for w in rest if not re.fullmatch(r"\d+", w)):
            for step, vectors in enumerate(data):
                if vectors is None:
                    continue
                try:
                    result.harmonics.append({"step": step, **harmonics(result, step, frequency, expression, *(whole[:1] or [9]), *(whole[1:2] or [1]))})
                except LabError as error:
                    result.notes.append(f"{card}: {error}")
    result.seconds = time.perf_counter() - begun
    return result


def _execute(decks: list[list[str]], kind: str, command: str, folder: Path | None, timeout: float, job: Job, workers: int | None) -> tuple[list[dict[str, np.ndarray] | None], dict[int, str]]:
    data: list[dict[str, np.ndarray] | None] = [None] * len(decks)
    errors: dict[int, str] = {}
    waiting = list(range(len(decks)))
    count = min(len(decks), workers or max(1, min(4, (os.cpu_count() or 2) // 2)))
    scratch = Path(tempfile.mkdtemp(prefix="embeddyn-spice-"))
    root = str(Path(__file__).resolve().parents[3])

    def work() -> None:
        process: subprocess.Popen[str] | None = None
        while True:
            with job.lock:
                if job.stopped or not waiting:
                    break
                index = waiting.pop(0)
                if process is None or process.poll() is not None:
                    process = subprocess.Popen([sys.executable, "-c", "from embeddyn.mechatronics.importer.spice_lab import _worker; _worker()"], text=True, stdin=subprocess.PIPE,
                                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(folder or Path.cwd()), env={**os.environ, "PYTHONPATH": os.pathsep.join([root, os.environ.get("PYTHONPATH", "")]).rstrip(os.pathsep)})
                    job.processes.append(process)
            target = scratch / f"{index}.npz"
            answer: dict[str, Any] = {}
            late = threading.Timer(timeout, process.kill)
            late.start()
            try:
                process.stdin.write(json.dumps({"lines": decks[index], "kind": kind, "command": command, "file": str(target)}) + "\n")
                process.stdin.flush()
                while line := process.stdout.readline():
                    if line.startswith("@answer "):
                        answer = json.loads(line[8:])
                        break
            except (OSError, ValueError):
                pass
            finally:
                ended = not late.is_alive()
                late.cancel()
            if answer.get("ok"):
                with np.load(target) as stored:
                    data[index] = {name: stored[f"v{i}"] for i, name in enumerate(answer["names"])}
                target.unlink()
                job.settled = job.settled or bool(answer.get("settled"))
            else:
                errors[index] = answer.get("error") or (f"no solution within {timeout:g} s" if ended else "ngspice ended on this circuit")
                process.kill()                              # a failed circuit may leave ngspice unwell
                process.wait()
                process = None
            job.done += 1
        if process:
            process.stdin.close()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()

    try:
        threads = [threading.Thread(target=work, daemon=True) for _ in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        for process in job.processes:
            if process.poll() is None:
                process.kill()
            for pipe in (process.stdin, process.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass
        shutil.rmtree(scratch, ignore_errors=True)
    return data, errors


_FAILED = re.compile(r"simulation\(s\) aborted|timestep too small|iteration limit reached|stepping failed|no such vector|no convergence|run simulation\(s\) aborted|out of memory|no such", re.I)


def _why(output: list[str]) -> str:
    """The lines of ngspice that say what is wrong, without its chatter."""
    chatter = re.compile(r"^(note:|circuit:|doing analysis|using |no\. of data|reference value|compatib|\s*$|warning: .*rshunt)|reference value", re.I)
    kept = [line.strip() for line in output if not chatter.search(line)]
    told = [line for line in kept if re.search(r"error|fail|singular|too small|abort|unknown|undefined|unable|could not|no such|not found|missing", line, re.I)]
    text = "\n".join(dict.fromkeys(told or kept))[-1200:]
    text = re.sub(r"\bz\.(\S+?)\.(\d+)\b", lambda m: f"pin {int(m[2]) + 1} of {m[1].upper()}", text)
    if re.search(r"singular|too small|stepping failed|iteration limit", text, re.I):
        text += "\nngspice found no solution. Look for a loop of sources and inductors without a resistor, a node held only by capacitors, or a part value far from real."
    return text or "ngspice gave no reason"


def _worker() -> None:
    """Reads one order per line; answers when its vectors are in the file."""
    import ctypes
    from ..adapters.ngspice_shared import NgspiceError, _Ngspice, find_library
    spice = None
    for line in sys.stdin:
        order = json.loads(line)
        try:
            if spice is None:
                spice = _Ngspice(find_library(), sync=False)
                spice.command("set ngbehavior=ltpsa")       # LTspice's and PSpice's way of writing models
            else:
                spice.command("destroy all")
                spice.command("remcirc")
            spice.output.clear()
            spice.load(order["lines"])
            before = len(spice.output)
            spice.command(order["command"])
            # an oscillator has no resting point: ngspice then lets the circuit settle and goes on from there
            settled = any("Transient op finished successfully" in text for text in spice.output)
            failed = [text for text in spice.output if _FAILED.search(text) and not (settled and re.search(r"stepping failed|iteration limit", text, re.I))]
            if order["kind"] == "noise":
                spice.command("setplot noise1")
            names = spice.vector_names()
            wanted, arrays = [], {}
            for name in names:
                info = spice.lib.ngGet_Vec_Info(name.encode())
                if not info or info.contents.v_length < 1:
                    continue
                length = info.contents.v_length
                if info.contents.v_realdata:
                    values = np.ctypeslib.as_array(info.contents.v_realdata, (length,)).copy()
                elif info.contents.v_compdata:
                    values = np.ctypeslib.as_array(ctypes.cast(info.contents.v_compdata, ctypes.POINTER(ctypes.c_double)), (length * 2,)).copy().view(np.complex128)
                else:
                    continue
                arrays[f"v{len(wanted)}"] = values
                wanted.append(name.lower())
            if failed or not wanted:
                raise NgspiceError(_why(spice.output[max(0, before - 3):]))
            np.savez(order["file"], **arrays)
            answer = {"ok": True, "names": wanted, "settled": settled}
        except (NgspiceError, OSError) as error:
            answer = {"error": _why(spice.output) if spice and spice.output else str(error)}
        print("\n@answer " + json.dumps(answer), flush=True)
