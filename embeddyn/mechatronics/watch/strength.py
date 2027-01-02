"""Is the watch strong enough? The load on each part, and the stress from it by SolidCraft's strength solvers (``cfd-solve``: flat_part, plane_spring, strip_bending, stepped_shaft, line_contact).

Loads: the fully wound mainspring through the train, the balance at its largest swing, and a knock. One tooth carries the whole force of its wheel. What the metals bear are usual values
of watch materials, not data sheets; the hollow corners are rounded as far as ``ROUND`` says."""
from __future__ import annotations

import json
import math
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import Point, Polygon

from . import bodies, physics, teeth
from .design import ARM, PLATE, SPRINGS, Watch, levels, staff
from .escapement import RAD

NEEDS = ("flat_part", "plane_spring", "strip_bending", "stepped_shaft", "line_contact")
#: stiffness GPa, Poisson's ratio, density kg/m³, yield MPa, what it bears back and forth for ever MPa
METAL = {"brass": (100, 0.34, 8500, 420, 140), "steel": (210, 0.3, 7850, 1600, 650), "glucydur": (130, 0.3, 8300, 1000, 280), "nickel": (128, 0.33, 8700, 500, 150), "titanium": (110, 0.34, 4500, 800, 400), "gold": (85, 0.4, 15500, 300, 100)}
SPRING = {"alloy": (1500, 500), "steel": (1600, 600), "silicon": (800, 600)}
ROUND = 0.15                                                 # modules: the hollow corner at the foot of a tooth
MM, G = 1e-3, physics.G
YEAR, LIFE = 8766, 20                                        # hours; years that each part has to last


class NoSolver(RuntimeError):
    """SolidCraft's solver is not here, or older than these studies."""


# -- the solver ----------------------------------------------------------------------------------------------------------------------------
@lru_cache(maxsize=4)
def _knows(program: str, stamp: float) -> bool:
    try:
        return set(NEEDS) <= set(json.loads(subprocess.run([program, "list", "--json"], capture_output=True, text=True, timeout=30, check=False).stdout))
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired):
        return False


def solver() -> str | None:
    """The program, if it is here and knows these studies."""
    from ..gui import mechanical
    home = mechanical.home()
    built = home / "target-gpu" / "release" / f"cfd-solve{mechanical.EXE}" if home else None     # one that came with the Lab may be older than what was built here
    for program in (mechanical.solver(), str(built) if built and built.is_file() else None):
        if program and _knows(program, Path(program).stat().st_mtime):
            return program
    return None


def _run(program: str, case: dict[str, Any], folder: Path) -> dict[str, Any]:
    file, out = folder.with_suffix(".json"), folder
    file.write_text(json.dumps(case), encoding="utf-8")
    done = subprocess.run([program, "run", str(file), "--out", str(out)], capture_output=True, text=True, timeout=120, check=False)
    if done.returncode:
        raise ValueError((done.stderr or done.stdout).strip().splitlines()[-1][-300:] if (done.stderr or done.stdout).strip() else "the solver ended without a word")
    name = {"flat_part": "flat_part", "plane_spring": "spring", "strip_bending": "strip", "stepped_shaft": "shaft", "line_contact": "contact"}[case["solver"]]
    return json.loads((out / f"{name}.json").read_text("utf-8"))


# -- shapes ----------------------------------------------------------------------------------------------------------------------------------
def _ring(line: Any) -> list[list[float]]:
    return [[round(x * MM, 10), round(y * MM, 10)] for x, y in line.coords[:-1]]


def _spot(x: float, y: float, r: float, outside: bool = False) -> dict[str, Any]:
    return {"at_m": [x * MM, y * MM], "radius_m": r * MM, **({"outside": True} if outside else {})}


def _flat(shape: Any, thick: float, metal: str, size: float, supports: list[Any], forces: list[Any], refine: list[tuple[float, float, float, float]] = (), **more: Any) -> dict[str, Any]:   # type: ignore[assignment]
    """A case of a flat part: lengths mm, forces N."""
    shape = max(shapely.get_parts(shape), key=lambda g: g.area).simplify(size * 0.01)
    e, nu, rho, _, _ = METAL[metal]
    return {"solver": "flat_part", "outline_m": _ring(shape.exterior), "holes_m": [_ring(h) for h in shape.interiors], "thickness_m": thick * MM, "youngs_modulus_pa": e * 1e9, "poisson_ratio": nu, "density_kg_m3": rho, "size_m": size * MM,
            "supports": [{"region": s} for s in supports], "forces": [{"region": r, "force_n": [float(v) for v in f]} for r, f in forces], "refine": [{"at_m": [x * MM, y * MM], "radius_m": r * MM, "size_m": s * MM} for x, y, r, s in refine], **more}


def _tooth(outline: np.ndarray, m: float, foot: float, at: float, rim: float, thick: float, metal: str, force: float, whole: bool) -> tuple[dict[str, Any], tuple[float, float, float]]:
    """One tooth on its wheel, pushed at the radius ``at``. ``whole``: a pinion, held at its core. Also the place where the stress counts: its foot."""
    soft = ROUND * m
    shape = Polygon(outline).buffer(soft, 8).buffer(-soft, 8)
    wide = 3.4 * m
    if whole:
        core = 0.45 * foot
        shape, hold = shape.difference(bodies.disc(core)), _spot(0, 0, 1.02 * core)
    else:
        shape = shape.intersection(Point(foot, 0).buffer(wide, 32)).difference(bodies.disc(rim))
        hold = _spot(foot, 0, 0.97 * wide, True)
    side = float(Polygon(outline).intersection(shapely.box(at - 1e-3, 0, at + 1e-3, 1.5 * m)).bounds[3])           # half the tooth's width there
    half = float(Polygon(outline).intersection(shapely.box(foot + soft, 0, foot + soft + 1e-3, 1.5 * m)).bounds[3])
    case = _flat(shape, thick, metal, 0.35 * m, [hold], [(_spot(at, side, 0.16 * m), (0, -force, 0))], [(at, side, 0.16 * m, 0.06 * m), *((foot + 0.4 * soft, s * (half + 0.4 * soft), 1.6 * soft, soft / 5) for s in (-1, 1))])
    return case, (foot, 0.0, half + 1.6 * soft)


# -- the parts -------------------------------------------------------------------------------------------------------------------------------
STAGES = (("barrel", "z_barrel", "z_center_p", "m_barrel", "center"), ("center", "z_center", "z_third_p", "m_center", "third"), ("third", "z_third", "z_fourth_p", "m_third", "fourth"), ("fourth", "z_fourth", "z_escape_p", "m_fourth", "escape"))
CALLED = {"barrel": "Barrel", "center": "Centre wheel", "third": "Third wheel", "fourth": "Fourth wheel", "escape": "Escape wheel"}
WAY = {"barrel": -1, "center": 1, "third": -1, "fourth": 1, "escape": -1}                          # which way each turns, seen from above


def torques(watch: Watch) -> dict[str, float]:
    """N·mm on each arbor when the mainspring is fully wound."""
    p = watch.p
    now = {"barrel": watch.torque(1.0)[0]}
    for name, big, small, _, to in STAGES:
        now[to] = now[name] * p[small] / p[big] * (1 - p["train_loss"] / 100)
    return now


def _hours(watch: Watch) -> dict[str, float]:
    """Turns an hour."""
    t = watch.train
    return {"barrel": t["barrel"], "center": 1.0, "third": watch.p["z_center"] / watch.p["z_third_p"], "fourth": t["fourth"], "escape": t["escape"]}


def _round(points: np.ndarray) -> float:
    """The radius of the circle through three points."""
    a, b, c = points
    sides = [float(np.hypot(*(p - q))) for p, q in ((a, b), (b, c), (c, a))]
    u, v = b - a, c - a
    return sides[0] * sides[1] * sides[2] / max(1e-12, 2 * abs(float(u[0] * v[1] - u[1] * v[0])))


def cases(watch: Watch) -> list[dict[str, Any]]:
    """All studies: {"name", "title", "group", "case", "load" (in words), "bears" (yield, back and forth), "kind" of loading, "turns" a year, "probe"}."""
    p, z, rows = watch.p, levels(watch.p), []
    pull, speed = torques(watch), _hours(watch)
    force = {name: pull[name] / (p[m] * p[big] / 2) for name, big, _, m, _ in STAGES}
    plane = {"barrel": z["barrel_teeth"], "center": z["center"], "third": z["third"], "fourth": z["fourth"], "escape": z["escape"]}
    knock = p["shock"] * G

    def add(name: str, title: str, group: str, metal: str, kind: str, load: str, case: dict[str, Any], setting: str, turns: float = 0.0, **more: Any) -> None:
        rows.append({"name": name, "title": title, "group": group, "metal": metal, "bears": METAL[metal][3:] if metal in METAL else None, "kind": kind, "load": load, "case": case, "turns": turns * YEAR, "setting": setting, **more})

    # -- teeth, and the flanks they press on ---------------------------------------------------------------------------------------------------
    for name, big, small, m, to in STAGES:
        zw, zp, f, thick = p[big], p[small], force[name], plane[name][1] - plane[name][0]
        foot, tip = p[m] * (zw / 2 - teeth.leaf(zp) / 2 - teeth.CLEAR), teeth.high(zw, zp) * p[m]
        rim = foot - max(0.18, 1.6 * p[m])
        case, probe = _tooth(teeth.wheel(zw, zp, p[m]), p[m], foot, p[m] * zw / 2 + 0.75 * tip, rim, thick, "brass", f, False)
        add(f"{name}-tooth", f"{CALLED[name]}: a tooth", "Teeth", "brass", "pulse", f"{f:.3g} N near its tip", case, m, speed[name], probe=probe)
        low = p[m] * (zp / 2 - teeth.high(zw, zp) - teeth.CLEAR)
        case, probe = _tooth(teeth.pinion(zp, zw, p[m]), p[m], low, p[m] * zp / 2, 0, thick, "steel", f, True)
        add(f"{to}-leaf", f"{CALLED[to].split()[0]} pinion: a leaf", "Teeth", "steel", "pulse", f"{f:.3g} N at the pitch circle", case, m, speed[to], probe=probe)
        far, turn = teeth._tip(zw, zp)
        at = np.c_[far * np.cos(turn), far * np.sin(turn)][[3, 5, 7]] * p[m]
        add(f"{name}-flank", f"{CALLED[name]} on its pinion", "Contact", "brass", "press", f"{f:.3g} N on {thick:.2f} mm", {"solver": "line_contact", "contact": {"force_n": f, "length_m": thick * MM, "radius_m": [_round(at) * MM, 1.0],
            "youngs_modulus_pa": [METAL["brass"][0] * 1e9, METAL["steel"][0] * 1e9], "poisson_ratio": [METAL["brass"][1], METAL["steel"][1]]}}, m, speed[name] * zw)

    # -- arms of the wheels ----------------------------------------------------------------------------------------------------------------------
    for name, big, small, m, _ in STAGES[1:]:
        zw, thin = p[big], watch.arbor(name)
        foot = p[m] * (zw / 2 - teeth.leaf(p[small]) / 2 - teeth.CLEAR)
        q0, q1 = z[f"{name}_p"]
        by = {"center": ("z_barrel", "m_barrel"), "third": ("z_center", "m_center"), "fourth": ("z_third", "m_third")}[name]
        hole = (thin if plane[name][0] > q1 or plane[name][1] < q0 else teeth.radius(p[by[0]], p[f"z_{name}_p"], p[by[1]])[1]) + 0.004
        arms = 5 if zw > 90 else 4
        rim, hub = foot - max(0.18, 1.6 * p[m]), hole + 0.35
        shape = bodies.crossed(bodies.involute.circle(foot), rim, hub, hole, arms)
        a, f = math.pi / arms, pull[name] / foot
        add(f"{name}-arms", f"{CALLED[name]}: its arms", "Wheels and lever", "brass", "pulse", f"{f:.3g} N at the rim", _flat(shape, plane[name][1] - plane[name][0], "brass", 0.05 * foot, [_spot(0, 0, 1.01 * hole)],
            [(_spot(foot * math.cos(a), foot * math.sin(a), 0.08 * foot), (f * math.sin(a), -f * math.cos(a), 0))], [(0, 0, hub + 0.1, 0.06 * hub + 0.01)]), m, speed[name] * arms)
    lever, hole = watch.lever, watch.arbor("escape") + 0.004
    cut = bodies.crossed(lever.wheel(), lever.r * (1 - min(0.3, 4.2 / lever.teeth)) - 0.17, hole + 0.28, hole, 4)
    f = pull["escape"] / lever.r
    add("escape-wheel", "Escape wheel: a tooth", "Wheels and lever", "steel", "pulse", f"{1e3 * f:.3g} mN at its corner", _flat(cut, plane["escape"][1] - plane["escape"][0], "steel", 0.05 * lever.r, [_spot(0, 0, 1.01 * hole)],
        [(_spot(lever.r, 0, 0.035 * lever.r), (0, f, 0))], [(0.85 * lever.r, 0, 0.16 * lever.r, 0.012 * lever.r)]), "e_r", speed["escape"])
    made = lever.made
    body = max(shapely.get_parts(affinity.translate(lever.lever(), 0, -made["far"]).difference(bodies.disc(0.124))), key=lambda g: g.area)
    push = pull["escape"] * float(np.mean([q["impulse"] / abs(q["off"] - q["unlocked"]) for q in watch.table])) / made["long"]
    add("lever", "Lever: the fork in an impulse", "Wheels and lever", "steel", "pulse", f"{1e3 * push:.3g} mN from the impulse pin", _flat(body, z["lever"][1] - z["lever"][0], "steel", 0.1, [_spot(0, 0, 0.13)],
        [(_spot(lever.slot / 2, made["long"], 0.09), (push, 0, 0))], [(0, 0, 0.3, 0.03), (0, 0.5 * made["long"], 0.5 * made["long"], 0.04)]), "pin", watch.train["beats"])

    # -- arbors ------------------------------------------------------------------------------------------------------------------------------------
    at, low = watch.places(), z["bridge"][0]
    line = {"barrel": ("barrel", "center"), "center": ("center", "third"), "third": ("third", "fourth"), "fourth": ("fourth", "escape"), "escape": ("escape", "pallets")}
    after = {"center": "barrel", "third": "center", "fourth": "third", "escape": "fourth"}

    def along(name: str) -> np.ndarray:
        way = at[line[name][1]] - at[line[name][0]]
        way = way / np.hypot(*way)
        return WAY[name] * np.array([-way[1], way[0]])                     # the way the rim moves where it meets the next one
    for name, by in after.items():
        thin, pivot = watch.arbor(name), bodies.PIVOT
        pivot, begin, bear = {"center": (0.25, -PLATE, -PLATE / 2), "fourth": (min(pivot, 0.6 * thin), -0.3, -0.15)}.get(name, (min(pivot, 0.6 * thin), -0.3, -0.15))
        on, off = force[by], force[name] if name in force else pull["escape"] / lever.r
        torque = pull[name] * MM * MM / MM
        shaft = {"parts": [{"length_m": -begin * MM, "diameter_m": 2 * pivot * MM}, {"length_m": (low - 0.03) * MM, "diameter_m": 2 * thin * MM}, {"length_m": 0.33 * MM, "diameter_m": 2 * pivot * MM}], "bearings_m": [(bear - begin) * MM, (low + 0.15 - begin) * MM],
                 "loads": [{"at_m": (sum(plane[by]) / 2 - begin) * MM, "force_n": [float(v) for v in on * along(by)], "torque_nm": torque}, {"at_m": (sum(plane[name]) / 2 - begin) * MM, "force_n": [float(v) for v in -off * along(name)], "torque_nm": -torque}],
                 "youngs_modulus_pa": METAL["steel"][0] * 1e9, "fillet_m": p["fillet"] * MM}
        add(f"{name}-arbor", f"{CALLED[name].split()[0]} arbor", "Arbors and pivots", "steel", "turning", f"{on:.3g} N from its pinion, {off:.3g} N at its wheel", {"solver": "stepped_shaft", "shaft": shaft}, "fillet", speed[name])

    # -- a knock -------------------------------------------------------------------------------------------------------------------------------------
    thick, pivot, rim = staff(p), p["b_pivot"] / 2, sum(z["balance"]) / 2
    f = watch.mass * knock
    shaft = {"parts": [{"length_m": 0.3 * MM, "diameter_m": 2 * pivot * MM}, {"length_m": (low - 0.03) * MM, "diameter_m": 2 * thick * MM}, {"length_m": 0.33 * MM, "diameter_m": 2 * pivot * MM}], "bearings_m": [0.15 * MM, (low + 0.45) * MM],
             "loads": [{"at_m": (rim + 0.3) * MM, "force_n": [f, 0]}], "youngs_modulus_pa": METAL["steel"][0] * 1e9, "fillet_m": p["fillet"] * MM}
    add("balance-staff", "Balance staff: its pivots", "A knock", "steel", "once", f"{f:.3g} N sideways, {p['shock']:.0f} times its weight", {"solver": "stepped_shaft", "shaft": shaft}, "shock_proof", give=p["shock_give"] if p["shock_proof"] == "spring" else None)
    from .design import balance_shape
    metal = p["b_metal"]
    ring = [{"at_m": [0, 0], "inner_m": (p["b_r"] - p["b_wide"]) * MM, "outer_m": (p["b_r"] + 1) * MM, "thickness_m": p["b_high"] * MM}]
    for name, title, way in (("balance-flat", "Balance: arms, falling flat", (0, 0, knock)), ("balance-edge", "Balance: arms, falling on its edge", (knock, 0, 0))):
        add(name, title, "A knock", metal, "once", f"its own weight × {p['shock']:.0f}", _flat(balance_shape(p), min(ARM, p["b_high"]), metal, 0.05 * p["b_r"], [_spot(0, 0, 1.02 * thick)], [], [(0, 0, 0.2 * p["b_r"], 0.02 * p["b_r"])], rings=ring, acceleration_m_s2=[float(v) for v in way]), "b_arms")
    cock = next(q for q in bodies.made(watch)["parts"] if q["name"] == "cock")["shape"]()
    shape, spot = cock[2][2], at["balance"]
    bores = [Polygon(h) for h in max(shapely.get_parts(shape), key=lambda g: g.area).interiors]
    jewel = min(bores, key=lambda b: b.centroid.distance(Point(*spot)))
    hold = [b for b in bores if b is not jewel]
    size = math.sqrt(jewel.area / math.pi)
    add("cock", "Balance cock: the knock from the staff", "A knock", "nickel", "once", f"{f:.3g} N across it", _flat(shape, z["bridge"][1] - low, "nickel", 0.25, [_spot(b.centroid.x, b.centroid.y, 0.85) for b in hold], [(_spot(float(spot[0]), float(spot[1]), 1.05 * size), (0, 0, f))], [(float(spot[0]), float(spot[1]), 1.1 * size, 0.06)]), "shock")

    # -- springs ----------------------------------------------------------------------------------------------------------------------------------------
    swing = watch.at(wound=100.0, position="du")["amplitude"] or 0.0
    if swing:
        turn = 2 * watch.length / (p["h_in"] + p["h_out"])
        s = np.linspace(0, 1, max(120, int(turn / (2 * math.pi) * 32)) + 1)
        r = p["h_in"] + (p["h_out"] - p["h_in"]) * s
        rows.append({"name": "hairspring", "title": "Hairspring", "group": "Springs", "metal": "spring", "bears": SPRING[p["h_metal"]], "kind": "both ways", "load": f"the balance at ±{swing / RAD:.0f}°", "setting": "h_thick", "turns": watch.train["hz"] * 3600 * YEAR, "case": {"solver": "plane_spring", "spring": {
            "line_m": [[float(x), float(y)] for x, y in zip(r * np.cos(turn * s) * MM, r * np.sin(turn * s) * MM)], "width_m": p["h_wide"] * MM, "thickness_m": p["h_thick"] * MM, "youngs_modulus_pa": SPRINGS[p["h_metal"]][1] * 1e9}, "angles_rad": [0.01, swing / 2, swing, 0.0, -swing / 2, -swing]}})
    # One coil out from the arbor: further in, the spring stays on it. Wound, run down, and both again.
    t, out = p["s_thick"], 2 * math.pi * (p["s_arbor"] + p["s_thick"] / 2)
    wound = math.sqrt(p["s_arbor"] ** 2 + out * t / math.pi) + t / 2
    down = math.sqrt(watch.room ** 2 - (p["s_long"] - out) * t / math.pi) + t / 2
    rows.append({"name": "mainspring", "title": "Mainspring: its second coil", "group": "Springs", "metal": "spring", "bears": (p["s_strong"], p["s_strong"]), "kind": "wound", "load": f"from a radius of {down:.2f} mm to {wound:.2f} mm", "setting": "s_arbor", "turns": 365.0, "radii": (wound, down), "case": {"solver": "strip_bending", "strip": {
        "width_m": p["s_wide"] * MM, "thickness_m": t * MM, "youngs_modulus_pa": p["s_stiff"] * 1e9, "yield_stress_pa": p["s_strong"] * 1e6, "hardening_pa": 0.02 * p["s_stiff"] * 1e9, "curvature_per_m": [1e3 / wound, 1e3 / down, 1e3 / wound, 1e3 / down]}}})
    return rows


# -- what comes of it --------------------------------------------------------------------------------------------------------------------------------------
def _safety(row: dict[str, Any], most: float) -> tuple[float, str]:
    """How many times stronger than it has to be, and what sets that limit. ``most``: MPa."""
    strong, ever = row["bears"]
    once = strong / max(most, 1e-9)
    if row["kind"] == "once":
        return once, "yield"
    if row["kind"] == "press":                                # a line contact yields below its surface at 1.67 times the yield stress
        return 1.67 * strong / max(most, 1e-9), "pressure"
    back, mean = {"pulse": (most / 2, most / 2), "turning": (most, 0.0), "both ways": (most, 0.0)}[row["kind"]]
    # What it bears for so many loads: 0.9 of its tensile strength for a thousand, ``ever`` from a hundred million on, on a straight line of logarithms between. Then Goodman for the mean.
    high, n = 0.9 * 1.1 * strong, min(8.0, max(3.0, math.log10(max(1.0, row["turns"] * LIFE))))
    lasts = high * (ever / high) ** ((n - 3) / 5)
    tired = 1 / max(1e-12, back / lasts + mean / (1.1 * strong))
    return (tired, "fatigue") if tired < once else (once, "yield")


def _verdict(safety: float, kind: str) -> str:
    good, least = (0.95, 0.75) if kind == "wound" else (1.5, 1.0)
    return "good" if safety >= good else "near" if safety >= least else "bad"


def _judge(row: dict[str, Any], made: dict[str, Any]) -> dict[str, Any]:
    """Peak stress (MPa), safety and words for one study, and its picture."""
    solver_, out = row["case"]["solver"], {k: row[k] for k in ("name", "title", "group", "metal", "load", "setting", "turns")}
    more: list[list[Any]] = []
    if solver_ == "flat_part":
        xy, mises = np.array(made["points_m"]) / MM, np.array(made["von_mises_pa"]) / 1e6
        moved = np.array(made["displacement_m"]) / MM
        # Where the force presses on the edge the stress counts as contact, not here.
        counts = np.ones(len(xy), bool)
        for f in row["case"]["forces"]:
            x, y = np.array(f["region"]["at_m"]) / MM
            counts &= np.hypot(xy[:, 0] - x, xy[:, 1] - y) > 1.5 * f["region"]["radius_m"] / MM if row["name"] != "cock" else True
        if row.get("probe"):
            x, y, r = row["probe"]
            counts &= np.hypot(xy[:, 0] - x, xy[:, 1] - y) < r
        k = int(np.argmax(np.where(counts, mises, -1)))
        most, far = float(mises[k]), float(np.linalg.norm(moved, axis=1).max())
        picture = {"kind": "flat", "points": np.round(xy, 5), "triangles": made["triangles"], "stress": np.round(mises, 2), "moved": np.round(moved, 9), "peak": xy[k], "across": bool(abs(made["reaction_n"][2]) > 1e-12 and not any(made["reaction_n"][:2]))}
        more = [["Gives way by", far * 1e3, "µm"]]
    elif solver_ == "stepped_shaft":
        most = max(q["von_mises_pa"] for q in made["stations"]) / 1e6
        bear = [math.hypot(*q) for q in made["bearing_force_n"]]
        give, bare = row.get("give"), most
        if row["name"] == "balance-staff":
            more = [["Force on the pivots", bear, "N"]]
            if give and max(bear) > give:                      # the jewel's spring gives way until the thick staff meets its stop
                most *= give / max(bear)
                more += [["With the jewels in springs", give, "N"], ["Without them it would be", bare, "MPa"]]
        else:
            more = [["Force on the pivots", bear, "N"]]
        more.append(["Bends by", max(math.hypot(*q["deflection_m"]) for q in made["stations"]) * most / bare * 1e6, "µm"])
        picture = {"kind": "shaft", "rows": [[q["at_m"] / MM, q["diameter_m"] / MM, q["von_mises_pa"] / 1e6 * most / bare] for q in made["stations"]]}
    elif solver_ == "line_contact":
        most, picture = made["peak_pressure_pa"] / 1e6, None
        more = [["They touch on a strip of", 2e6 * made["half_width_m"], "µm"]]
    elif solver_ == "plane_spring":
        rows = made["states"]                                  # a little turn, half and the whole swing one way, rest, and the other way
        most = max(q["max_stress_pa"] for q in rows) / 1e6
        k = max(range(len(rows)), key=lambda q: rows[q]["max_stress_pa"])
        even, wide = rows[0]["torque_nm"] / rows[0]["angle_rad"], [q["torque_nm"] / q["angle_rad"] / (rows[0]["torque_nm"] / rows[0]["angle_rad"]) - 1 for q in (rows[2], rows[5])]
        gap = min((q["least_gap_m"] for q in rows if q["least_gap_m"] is not None), default=0) / MM
        more = [["Pushes its pivots sideways by", max(math.hypot(*q["side_force_n"]) for q in rows) * 1e6, "µN"], ["Stiffness", even * 1e9, "nN·m/rad"], ["Stiffer at the full swing by", [100 * v for v in wide], "%"], ["Least gap between coils", gap * 1e3, "µm"]]
        picture = {"kind": "line", "line": np.round(np.array(made["lines"][k]["line_m"]) / MM, 5), "stress": np.round(np.array(made["lines"][k]["stress_pa"]) / 1e6, 2), "rest": np.round(np.array(row["case"]["spring"]["line_m"]) / MM, 5), "thick": row["case"]["spring"]["thickness_m"] / MM}
        if gap <= 0:
            out["note"] = "coils touch in the swing: give it more room or fewer coils"
    else:
        states, strip = made["states"], row["case"]["strip"]
        wound, down = row["radii"]
        most = abs(states[2]["face_stress_pa"]) / 1e6
        # It sets at the first winding. After that it has to come and go without setting again: half the range of the strain, as if elastic.
        half = strip["youngs_modulus_pa"] * strip["thickness_m"] / 4 * (states[2]["curvature_per_m"] - states[3]["curvature_per_m"]) / 1e6
        first = strip["youngs_modulus_pa"] * strip["thickness_m"] / 2 * states[0]["curvature_per_m"] / 1e6
        rest = states[0]["rest_curvature_per_m"]
        more = [["Stress if it did not set", first, "MPa"], ["Half the range of each winding", half, "MPa"], ["Rests bent to a radius of", 1e3 / rest if rest > 1 else None, "mm"]]
        picture = None
        safety = row["bears"][0] / max(half, 1e-9)
        return {**out, "stress": most, "safety": safety, "limit": "setting again", "state": _verdict(safety, "wound"), "more": more, "picture": picture, "note": "Mainsprings are worked to their limit: 1 is usual"}
    safety, limit = _safety(row, most)
    return {**out, "stress": most, "safety": safety, "limit": limit, "state": _verdict(safety, row["kind"]), "more": more, "picture": picture}


def study(watch: Watch, program: str | None = None, only: list[str] | None = None) -> list[dict[str, Any]]:
    """All parts with their stress and safety. One that cannot be worked out says why in ``error``."""
    program = program or solver()
    if not program:
        raise NoSolver("SolidCraft's strength solvers are not here yet")
    rows = cases(watch)
    if only is not None:
        strange = set(only) - {q["name"] for q in rows}
        if strange:
            raise ValueError(f"there is no study {sorted(strange)[0]!r}: {', '.join(q['name'] for q in rows)}")
        rows = [q for q in rows if q["name"] in only]
    with tempfile.TemporaryDirectory(prefix="watch-strength-") as folder:
        def one(row: dict[str, Any]) -> dict[str, Any]:
            try:
                return _judge(row, _run(program, row["case"], Path(folder) / row["name"]))
            except (OSError, ValueError, subprocess.TimeoutExpired) as error:
                return {**{k: row[k] for k in ("name", "title", "group", "metal", "load", "setting", "turns")}, "stress": None, "safety": None, "limit": "", "state": "failed", "more": [], "picture": None, "error": str(error)}
        with ThreadPoolExecutor(4) as pool:
            return list(pool.map(one, rows))


__all__ = ["METAL", "NEEDS", "NoSolver", "SPRING", "cases", "solver", "study", "torques"]
