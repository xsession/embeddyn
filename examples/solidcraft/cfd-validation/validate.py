"""SolidCraft's flow solver against published numbers: the lid-driven cavity of Ghia, Ghia and Shin (1982), a data set of
https://github.com/atrettel/cfd-validation-data-sets.

    python validate.py --out FOLDER [--solver cfd-solve] [--only first,second,card] [--re 100,400,1000] [--cells 64] [--jobs 6]

Each run solves the cavity until it stands still and is compared with every point of both tables: u down the middle, v across it.
Runs that are in FOLDER already are read, not run again. FOLDER/results.md and results.json tell what came out."""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SOLIDCRAFT = HERE.parents[2] / "externals" / "solidcraft"
WAYS = {"first": "finite volumes, first-order convection (what a case gets if it says nothing)", "second": "finite volumes, `bounded_convection`", "card": "lattice Boltzmann on the graphics card"}


def table(name: str) -> tuple[np.ndarray, dict[int, np.ndarray]]:
    rows = [r for r in csv.reader(q for q in (HERE / "reference" / name).read_text().splitlines() if not q.startswith("#"))]
    values = np.array([[float(v) if v else np.nan for v in r] for r in rows[1:]])
    return values[:, 0], {int(h[2:]): values[:, k + 1] for k, h in enumerate(rows[0][1:])}


def case(way: str, re_: int, cells: int, refine: int = 4) -> dict:
    """A unit square whose lid slides at 1 m/s, one cell thick."""
    walls = [{"patch": p, "kind": "fixed_value"} for p in ("left", "right", "bottom")]
    lid = {"patch": "top", "kind": "fixed_value", "value": {"x": 1.0, "y": 0.0, "z": 0.0}}
    sides = [{"patch": p, "kind": "slip"} for p in ("front", "back")]
    dt, seconds = 0.5 / cells, {100: 30, 400: 60, 1000: 100}.get(re_, 150)
    steps = round(seconds / dt)
    out = {"solver": "collocated_flow3d", "method": "piso", "mesh": {"dimensions": [cells, cells, 1], "lengths": {"x": 1.0, "y": 1.0, "z": 1.0 / cells}},
           "config": {"dt": dt, "kinematic_viscosity": 1.0 / re_, "pressure_preconditioner": "jacobi", "pressure_iterations": 4000, "pressure_tolerance": 1e-9, "piso_neighbour_update": True, "bounded_convection": way == "second"},
           "output": {"steps": steps, "output_interval": steps}, "velocity_boundaries": [*walls, lid, *sides]}
    if way == "card":
        out["config"].pop("bounded_convection")
        out["gpu"] = {"refine": refine, "smagorinsky": 0.0, "lattice_speed": 0.08, "reference_speed_m_per_s": 1.0, "duration_s": seconds, "output_refine": refine}
    else:
        out["goals"] = [{"name": "mean_speed", "kind": "global_mean_speed"}]
        out["goal_control"] = {"window_steps": 400, "relative_tolerance": 2e-6, "stop_when_converged": True, "min_steps": round(10 / dt)}
    return out


def velocity(folder: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(centres along x and y, u and v as [y, x]) of the last field that a run wrote, the layers along z averaged."""
    text = sorted(folder.glob("flow_*.vtu"))[-1].read_text()

    def array(name: str) -> np.ndarray:
        found = re.search(rf'<DataArray[^>]*Name="{name}"[^>]*>([^<]*)<', text)
        return np.array(found[1].split(), dtype=float)
    points, speed = array("Points") if 'Name="Points"' in text else np.array(re.search(r"<Points>\s*<DataArray[^>]*>([^<]*)<", text)[1].split(), dtype=float), array("velocity_m_per_s").reshape(-1, 3)
    points, each = points.reshape(-1, 3), array("connectivity").astype(int).reshape(len(speed), -1)
    middle = points[each].mean(axis=1)
    x, column = np.unique(middle[:, 0].round(9), return_inverse=True)
    y, row = np.unique(middle[:, 1].round(9), return_inverse=True)
    total, count = np.zeros((len(y), len(x), 2)), np.zeros((len(y), len(x), 1))
    np.add.at(total, (row, column), speed[:, :2])
    np.add.at(count, (row, column), 1)
    return x, y, total / count


def compared(folder: Path, re_: int) -> dict:
    """How far a run is from the tables, in parts of the lid's speed. The walls themselves are given, so they do not count."""
    x, y, field = velocity(folder)
    along = {"u": (y, np.array([np.interp(0.5, x, r) for r in field[:, :, 0]]), (0.0, 1.0)), "v": (x, np.array([np.interp(0.5, y, c) for c in field[:, :, 1].T]), (0.0, 0.0))}
    out = {}
    for which, (at, values, ends) in along.items():
        place, known = table(f"ghia1982_{which}.csv")
        got = np.interp(place, np.concatenate([[0.0], at, [1.0]]), np.concatenate([[ends[0]], values, [ends[1]]]))
        inside = (place > 0) & (place < 1) & np.isfinite(known[re_])
        off = got[inside] - known[re_][inside]
        out[which] = {"rms": float(np.sqrt((off ** 2).mean())), "worst": float(np.abs(off).max()), "worst_at": float(place[inside][np.abs(off).argmax()]),
                      "lowest": float(values.min()), "lowest_known": float(np.nanmin(known[re_])), "points": int(inside.sum())}
    return out


def ran(solver: Path, way: str, re_: int, cells: int, out: Path, limit: float) -> dict:
    name = f"{way}-re{re_}-{cells}"
    folder, seconds = out / name, out / f"{name}.seconds"
    if not seconds.is_file():
        if folder.exists():
            raise SystemExit(f"{folder} is of a run that did not end: move it away and start again")
        (out / f"{name}.json").write_text(json.dumps(case(way, re_, cells), indent=1))
        start = time.time()
        with (out / f"{name}.log").open("w") as log:
            code = subprocess.run([solver, "run", out / f"{name}.json", "--out", folder], stdout=log, stderr=subprocess.STDOUT, timeout=limit).returncode
        if code:
            return {"name": name, "way": way, "re": re_, "cells": cells, "error": (out / f"{name}.log").read_text().strip()[-300:]}
        seconds.write_text(f"{time.time() - start:.0f}")
    return {"name": name, "way": way, "re": re_, "cells": cells, "seconds": float(seconds.read_text()), **compared(folder, re_)}


def report(rows: list[dict]) -> str:
    text = ["| Re | Solver | Cells | u: rms, worst | v: rms, worst | Time (s) |", "|---|---|---|---|---|---|"]
    for q in sorted(rows, key=lambda q: (q["re"], list(WAYS).index(q["way"]), q["cells"])):
        if "error" in q:
            text.append(f"| {q['re']} | {WAYS[q['way']]} | {q['cells']} | did not run: {q['error']} | | |")
        else:
            cells = f"{q['cells']} × {q['cells']}" + (" × 4²" if q["way"] == "card" else "")
            text.append(f"| {q['re']} | {WAYS[q['way']]} | {cells} | " + " | ".join(f"{100 * q[w]['rms']:.1f} %, {100 * q[w]['worst']:.1f} % at {q[w]['worst_at']:.3f}" for w in "uv") + f" | {q['seconds']:.0f} |")
    return "\n".join(text) + "\n"


def main() -> int:
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("--out", type=Path, required=True)
    ask.add_argument("--solver", type=Path, default=SOLIDCRAFT / "companion/cfd-solvers-rs/target/release/cfd-solve")
    ask.add_argument("--card-solver", type=Path, default=SOLIDCRAFT / "target-gpu/release/cfd-solve", help="the build that can use a graphics card")
    ask.add_argument("--only", default="first,second,card")
    ask.add_argument("--re", default="100,400,1000")
    ask.add_argument("--cells", default="64")
    ask.add_argument("--jobs", type=int, default=6)
    ask.add_argument("--limit", type=float, default=3600, help="seconds for each run")
    given = ask.parse_args()
    given.out.mkdir(parents=True, exist_ok=True)
    todo = [(way, int(r), int(c)) for way in given.only.split(",") for r in given.re.split(",") for c in given.cells.split(",")]
    with ThreadPoolExecutor(given.jobs) as many, ThreadPoolExecutor(1) as card:       # one run at a time on the card
        jobs = [(card if way == "card" else many).submit(ran, given.card_solver if way == "card" else given.solver, way, r, c, given.out, given.limit) for way, r, c in todo]
        rows = [job.result() for job in jobs]
    (given.out / "results.json").write_text(json.dumps(rows, indent=1))
    (given.out / "results.md").write_text(report(rows))
    print(report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
