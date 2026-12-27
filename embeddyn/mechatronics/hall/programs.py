"""What a program does on its machine, before a hall is built from it: {seconds, asked, tools: {name: [[speed m/min, seconds], ...]}, joule, from}.

``asked`` is the time with the speeds that are written in the program, as planners add it up. ``seconds`` has the ramps and limits of the machine.
With a block, the program is cut out of it (gcodeopt.look), so that it is known when a tool really cuts, how fast and with which power."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .. import cutheat, gcodeopt

VERSION = 2
CELL = 1.0                                                       # mm of the block's grid: the time does not depend on it, the wear hardly


def _cache() -> Path:
    return Path(os.environ.get("EMBEDDYN_CACHE_DIR") or Path.home() / ".cache" / "embeddyn") / "hall"


def milled(text: str, row: dict[str, Any], said: Callable[[float], None] | None = None) -> dict[str, Any]:
    """A program that mills the block of ``row`` (as works.py writes it out, with its material)."""
    # a program that sets its zero with G10 does it for the Lab's own mills; the zero of any other is that of the block
    job = gcodeopt.read(text, row, row.get("machine") if re.search(r"^\s*G10\s*L2\b", text, re.M) else None)
    if not any(q["whole"] and not q["fast"] for q in job["pieces"]):
        raise gcodeopt.NotRead("The program has no cutting move (G1, G2, G3)")
    gcodeopt.look(job, row, said)
    seconds, material = gcodeopt.times(job), cutheat.MATERIALS[row["material"]]
    tools: dict[str, dict[float, float]] = {t["name"]: {} for t in row["tools"]}
    joule = cuts = 0.0
    for q, spent in zip(job["pieces"], seconds):
        if q["removed"] <= 0 or q["spin"] <= 0 or not q["tool"]:
            continue
        tool = row["tools"][q["tool"] - 1]
        made = cutheat.cut_of(material, tool, q["removed"] / max(float(spent), 1e-4), q["far"] / max(float(spent), 1e-4), q["deep"], q["spin"], q["down"])
        joule += made["power"] * float(spent)
        cuts += float(spent)
        speed = float(f"{made['speed']:.3g}")
        tools[tool["name"]][speed] = tools[tool["name"]].get(speed, 0.0) + float(spent)
    return {"seconds": float(seconds.sum()), "asked": asked(job), "cuts": cuts, "joule": joule, "from": "milled", "material": row["material"],
            "tools": {k: [[s, round(v, 3)] for s, v in sorted(row_.items())] for k, row_ in tools.items() if row_}}


def asked(job: dict[str, Any]) -> float:
    """Seconds with the feeds as they are written, and rapids at the fastest that each axis can: no ramps."""
    rate, at, total = np.array(job["rate"], dtype=float) / 60, job["start"], 0.0
    for q in job["pieces"]:
        step, at = np.abs(q["to"] - at), q["to"]
        total += q["wait"]
        if q["whole"]:
            total += float((step / rate[:len(step)]).max()) if q["fast"] else q["whole"] / (max(q["feed"], 1e-3) / 60)
    return float(total)


def moved(text: str, rate: float = 12000.0, pull: float = 1500.0, corner: float = 0.05) -> dict[str, Any]:
    """The time of any other program of G0 to G4: a printer, a laser, a plasma cutter. Not its heating or homing."""
    at, pieces, feed, scale, absolute = np.zeros(5), [], 1200.0, 1.0, True
    for n, raw in enumerate(text.splitlines()):
        row = re.sub(r"\([^)]*\)", "", raw.split(";")[0]).strip().upper()
        words = re.findall(r"([A-Z])\s*([-+]?\d*\.?\d+)", row)
        codes, value = [float(v) for w, v in words if w == "G"], {w: float(v) for w, v in words if w not in "GM"}
        for m in (float(v) for w, v in words if w == "M"):
            if m == 204 and (a := value.get("S") or value.get("P")):
                pull = a
        for g in codes:
            if g in (20, 21):
                scale = 25.4 if g == 20 else 1.0
            elif g in (90, 91):
                absolute = g == 90
        if "F" in value:
            feed = value["F"] * scale
        if 4 in codes:
            pieces.append({"line": n, "to": at.copy(), "whole": 0.0, "fast": False, "feed": feed, "wait": value["S"] if "S" in value else value.get("P", 0.0) / 1000})
            continue
        if 92 in codes or 28 in codes or not any(a in value for a in "XYZE"):
            continue
        there = at.copy()
        for k, a in enumerate("XYZ"):
            if a in value:
                there[k] = value[a] * scale if absolute else at[k] + value[a] * scale
        far = float(np.linalg.norm(there - at))
        if any(g in (2, 3) for g in codes) and ("I" in value or "J" in value):
            middle = at[:2] + np.array([value.get("I", 0.0), value.get("J", 0.0)]) * scale
            begin, end = (math.atan2(q[1] - middle[1], q[0] - middle[0]) for q in (at, there))
            sweep = (end - begin) % (2 * math.pi) if 3 in codes else (begin - end) % (2 * math.pi)
            far = max(far, float(np.linalg.norm(at[:2] - middle)) * (sweep or 2 * math.pi))
        if far < 1e-9:
            if "E" in value and "F" in value:                      # filament alone: a retraction
                pieces.append({"line": n, "to": at.copy(), "whole": 0.0, "fast": False, "feed": feed, "wait": 0.05})
            continue
        at = there
        pieces.append({"line": n, "to": at.copy(), "whole": far, "fast": 0 in codes and "F" not in value, "feed": feed, "wait": 0.0})
    if not any(q["whole"] for q in pieces):
        raise gcodeopt.NotRead("The program has no move (G0 to G3)")
    job = {"pieces": pieces, "start": np.zeros(5), "rate": [rate] * 5, "pull": [pull] * 5, "corner": corner}
    return {"seconds": float(gcodeopt.times(job).sum()), "asked": asked(job), "cuts": 0.0, "joule": 0.0, "from": "moved", "tools": {}}


def of(program: dict[str, Any], root: Path, said: Callable[[float], None] | None = None) -> dict[str, Any]:
    """What the program of a plan does. The answer is kept: the same program with the same block is worked out once."""
    if not program.get("file") and not program.get("ready"):
        return {"seconds": program["seconds"], "asked": program["seconds"], "cuts": 0.0, "joule": 0.0, "from": "by hand", "tools": {}}
    from .. import millpaths
    if program.get("ready"):
        text = millpaths.program(int(program["ready"]))
    else:
        path = Path(program["file"])
        path = path if path.is_absolute() else root / path
        if not path.is_file():
            raise FileNotFoundError(f"program {program['name']}: there is no file {path}")
        if path.stat().st_size > 20e6:
            raise ValueError(f"program {program['name']}: the file is larger than 20 MB")
        text = path.read_text(encoding="utf-8", errors="replace")
    axes = program.get("axes")
    if axes:
        row = millpaths.solid_row(int(axes), CELL, program["material"], {"kind": program["coolant"]})
        if program.get("stock"):
            row["stock"] = program["stock"]
        if not re.search(r"^\s*G10\s*L2\b", text, re.M):            # one clamping, and nothing round the block that could be hit
            row["clampings"] = [{"name": "clamped", "turn": np.eye(3).tolist(), "at": [0.0, 0.0, 0.0], "hold": []}]
        if program.get("cutters"):
            row["tools"] = program["cutters"]
    else:
        row = None
    key = hashlib.sha256(json.dumps([VERSION, text, row, program.get("rate"), program.get("pull"), cutheat.MATERIALS.get(program.get("material") or "", {})], sort_keys=True, default=str).encode()).hexdigest()[:24]
    kept = _cache() / f"{key}.json"
    try:
        return json.loads(kept.read_text())
    except (OSError, ValueError):
        pass
    if program.get("ready"):                                          # those of the ready hall come with embeddyn
        try:
            return json.loads(Path(__file__).with_name("ready.json").read_text())[key]
        except (OSError, ValueError, KeyError):
            pass
    try:
        made = milled(text, row, said) if row else moved(text, program["rate"], program["pull"])
    except gcodeopt.NotRead as error:
        raise ValueError(f"program {program['name']}: {error}") from None
    kept.parent.mkdir(parents=True, exist_ok=True)
    part = kept.with_suffix(f".{os.getpid()}")
    part.write_text(json.dumps(made))
    part.replace(kept)
    return made
