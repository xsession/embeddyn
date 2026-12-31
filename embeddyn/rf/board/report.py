"""What the analysis of the signals means: held against what is asked of each, with what to change, and the waveform at its end."""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from ..design.lines import C0
from . import cross
from .model import BoardError, is_ground
from .signals import Analysis, Piece, Route

STITCH = 3.0                                                                   # mm: a ground via this near carries the return current


def _z(p: Piece, pair: bool) -> float | None:
    return None if not p.line else p.line["z"] if p.gap or not pair else 2 * p.line["z"]


def _speed(p: Piece) -> float:
    """ps per mm."""
    return math.sqrt(p.line.get("eeff") or 4.0) / C0 * 1e9


def _side(a: Analysis, nets: list[str], pair: bool, rule: dict[str, Any], start: str = "", stop: str = "") -> tuple[Route, dict[str, Any]]:
    r = a.route(nets, start, stop)
    steps = r.steps()
    pieces = [s["piece"] for s in steps if s["kind"] == "track"] or [p for _, _, e in r.edges if e["kind"] == "track" for p in e["pieces"]]
    known = [(p, z) for p in pieces if (z := _z(p, pair)) is not None and p.length > 1e-3]
    long = sum(p.length for p, _ in known)
    out: dict[str, Any] = {"nets": nets, "pads": r.ends, "from": r.from_, "to": r.to, "routed": bool(r.path), "whole": r.whole, "length": r.length, "total": r.total(), "delay_ps": r.delay * 1e12,
                           "vias": len({id(s["via"]) for s in steps if s["kind"] == "via"}), "parts": [s["ref"] for s in steps if s["kind"] == "part"],
                           "stub": max(0.0, r.total() - sum(s["length"] for s in steps if s["kind"] == "track")) if r.path else 0.0,
                           "z": sum(z * p.length for p, z in known) / long if long else None, "z_min": min((z for _, z in known), default=None), "z_max": max((z for _, z in known), default=None),
                           "bare": sum(p.length for p in pieces if not p.line), "coupled": sum(p.length for p in pieces if p.gap)}
    return r, out


def _runs(pieces: list[Piece], pair: bool, low: float, high: float) -> list[tuple[float, float, Piece]]:
    """Stretches in a row that are off target: length, mean impedance, where."""
    out: list[tuple[float, float, Piece]] = []
    long, total, first = 0.0, 0.0, None
    for p in [*pieces, None]:
        z = _z(p, pair) if p else None
        if first and p and p.layer != first.layer:                              # each layer has its own width that is right
            out.append((long, total / long, first))
            long, total, first = 0.0, 0.0, None
        if p and z is not None and not low <= z <= high:
            first, long, total = first or p, long + p.length, total + z * p.length
        elif first:
            out.append((long, total / long, first))
            long, total, first = 0.0, 0.0, None
    return out


def signal(a: Analysis, s: dict[str, Any], detail: bool = False, start: str = "", stop: str = "") -> dict[str, Any]:
    """One signal or pair: what it is, and what is wrong with it."""
    rule, pair = s["rule"], bool(s["mates"])
    route, one = _side(a, s["nets"], pair, rule, start, stop)
    found: list[dict[str, Any]] = []
    say = lambda level, text, at=None: found.append({"level": level, "text": text, "at": list(at) if at else None})          # noqa: E731
    row = {"id": s["id"], "mate": min(s["mates"], key=lambda n: (len(n), n)) if pair else "", "rule": rule, "class": a.board.net_class.get(s["id"], ""), **one}
    sides = [(route, one)]
    if pair:
        other, two = _side(a, s["mates"], pair, rule)
        sides.append((other, two))
        row |= {"mate_length": two["length"], "skew_mm": one["length"] - two["length"], "skew_ps": one["delay_ps"] - two["delay_ps"], "gap": _mean([(p.gap, p.length) for _, ps in _all(a, s["nets"]) for p in ps if p.gap])}
    fast = rule.get("fast")
    for r, side in sides:
        name = side["nets"][0]
        if not side["whole"]:
            say("bad" if fast else "note", f"{name} is not in one piece: a connection is still open, or it goes through a filled zone.")
        if not fast:
            continue
        steps = r.steps()
        pieces = [q["piece"] for q in steps if q["kind"] == "track"] or [p for _, ps in _all(a, side["nets"]) for p in ps]
        short = rule["rise"] / 6 / (_speed(pieces[0]) * 1e-12) if pieces else 1.0           # a bump much shorter than the edge is not seen by it
        if side["bare"] > min(short, 1.0):
            at = next(p for p in pieces if not p.line)
            say("bad", f"{name}: {side['bare']:.1f} mm has no plane above or below. The return current makes a detour there; give it a ground plane.", at.points[0])
        if rule.get("z"):
            low, high = rule["z"] * (1 - rule["tol"] / 100), rule["z"] * (1 + rule["tol"] / 100)
            for long, z, p in sorted(_runs(pieces, pair, low, high), key=lambda q: -q[0])[:3]:
                level = "bad" if long > max(short, 0.5) else "note"
                text = f"{name}: {long:.1f} mm on {p.layer} has {z:.0f} Ω, wanted {low:.0f} to {high:.0f} Ω"
                if pair and not p.gap:
                    text += "; the two traces run apart there"
                elif level == "bad":
                    w = width(a, p, rule["z"], pair)
                    text += f". {w:.3g} mm wide instead of {p.w:.3g} mm would give {rule['z']:g} Ω" if w else ". No usual width gives it with these layers: change the distance to the plane"
                    text += f", at the same gap of {p.gap:.3g} mm." if p.gap and w else "."
                say(level, text if text.endswith(".") else text + ("." if level == "bad" else ". Too short to matter at this edge."), p.points[0])
        last: Piece | None = None
        for i, q in enumerate(steps):                                           # does the return current find its way?
            if q["kind"] == "track":
                p = q["piece"]
                if last is not None and p.line and last.line and p.layer == last.layer and i and steps[i - 1]["kind"] == "track" and set(p.refs).isdisjoint(last.refs):
                    say("bad", f"{name} crosses from over {'/'.join(last.refs)} to over {'/'.join(p.refs)} on {p.layer}: the return current cannot follow. Route it over one plane.", p.points[0])
                last = p
            elif q["kind"] == "via" and last is not None:
                if i and steps[i - 1].get("via") is q["via"]:
                    continue                                                    # the same hole, one layer further
                after = next((x["piece"] for x in steps[i + 1:] if x["kind"] == "track"), None)
                if after is None or not after.line or not last.line or {last.up, last.down} & {after.up, after.down} - {None}:
                    continue
                v = q["via"]
                if not any(is_ground(n) for n in last.refs) or not any(is_ground(n) for n in after.refs):
                    say("note", f"{name} changes from {last.layer} over {'/'.join(last.refs)} to {after.layer} over {'/'.join(after.refs)}: put a capacitor between these planes near the via.", (v["x"], v["y"]))
                elif not any(is_ground(g["net"]) and math.hypot(g["x"] - v["x"], g["y"] - v["y"]) <= STITCH for g in a.board.vias):
                    say("bad", f"{name} changes from {last.layer} to {after.layer} without a ground via within {STITCH:g} mm for its return current.", (v["x"], v["y"]))
        if side["stub"] > max(short, 0.5):
            say("bad" if side["stub"] > 2 * short else "note", f"{name}: {side['stub']:.1f} mm of trace hangs beside the way from {side['from']} to {side['to']} and reflects.")
    if fast and pair and row["routed"] and rule.get("skew"):
        per = one["delay_ps"] / one["length"] if one["length"] else 6.0
        if abs(row["skew_ps"]) > rule["skew"] * per:
            late = s["mates"][0] if row["skew_ps"] > 0 else s["nets"][0]
            say("bad", f"The two sides differ by {abs(row['skew_mm']):.2f} mm ({abs(row['skew_ps']):.1f} ps); {rule['skew']:g} mm is allowed. Make {late} {abs(row['skew_ps']) / per:.2f} mm longer.")
    row["delay_ps"] = max(q["delay_ps"] for _, q in sides)
    row["found"] = found = sorted(found, key=lambda f: f["level"] != "bad")
    row["verdict"] = "none" if not fast else "bad" if any(f["level"] == "bad" for f in found) else "open" if not all(q["routed"] for _, q in sides) else "good"
    if detail:
        row["steps"] = _steps(route, pair)
        row["neighbours"] = a.neighbours(s["nets"], rule["rise"], s["mates"])
        row["shape"] = shapes(a, s)
    return row


def _all(a: Analysis, nets: list[str]) -> list[tuple[int, list[Piece]]]:
    return [q for n in nets for q in a.pieces(n)]


def _mean(rows: list[tuple[float, float]]) -> float | None:
    long = sum(b for _, b in rows)
    return sum(a * b for a, b in rows) / long if long else None


def _step(q: dict[str, Any], pair: bool) -> dict[str, Any]:
    if q["kind"] == "track":
        p = q["piece"]
        return {"kind": "track", "layer": p.layer, "w": p.w, "gap": p.gap, "length": p.length, "delay_ps": p.delay * 1e12, "z": _z(p, pair), "refs": list(p.refs), "at": list(p.points[0])}
    return {"kind": q["kind"], "length": q["length"], "delay_ps": q["delay"] * 1e12, "name": q.get("ref") or f"{q.get('from')} to {q.get('to')}"}


def _steps(route: Route, pair: bool) -> list[dict[str, Any]]:
    """The way as rows; a hole through several layers is one."""
    out: list[dict[str, Any]] = []
    last: Any = None
    for q in route.steps():
        row = _step(q, pair)
        if q["kind"] == "via" and last is q["via"]:
            ends = [n for r in (out[-1], row) for n in r["name"].split(" to ")]
            order = [n for n in route.a.board.copper if ends.count(n) == 1]
            row = {**row, "name": " to ".join(order), "length": out[-1]["length"] + row["length"], "delay_ps": out[-1]["delay_ps"] + row["delay_ps"]}
            out.pop()
        out.append(row)
        last = q.get("via")
    return out


def shapes(a: Analysis, s: dict[str, Any]) -> list[dict[str, Any]]:
    """Every piece with its impedance, to be drawn on the board."""
    pair = bool(s["mates"])
    return [{"layer": p.layer, "w": p.w, "z": _z(p, pair), "points": [[round(x, 3), round(y, 3)] for x, y in p.points]} for _, ps in _all(a, [*s["nets"], *s["mates"]]) for p in ps]


def width(a: Analysis, p: Piece, z: float, pair: bool) -> float | None:
    if not (p.up or p.down) or pair and not p.gap:
        return None
    return cross.width_for(a.board, z, p.layer, p.up, p.down, p.gap, (max(p.sides),) * 2 if p.gap else p.sides)


def table(a: Analysis) -> dict[str, Any]:
    """All signals, and the groups that must arrive together."""
    rows = [signal(a, s) for s in a.signals()]
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["rule"]["group"] and r["routed"]:
            groups.setdefault(r["rule"]["group"], []).append(r)
    out = []
    for name, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        last = max(m["delay_ps"] for m in members)
        allowed = max(m["rule"].get("spread") or 5.0 for m in members)
        part = []
        for m in members:
            per = m["delay_ps"] / m["length"] if m["length"] else 6.0
            short = (last - m["delay_ps"]) / per
            part.append({"id": m["id"], "length": m["length"], "delay_ps": m["delay_ps"], "add_mm": short, "ok": short <= allowed})
            if short > allowed:
                m["found"].append({"level": "bad", "text": f"It arrives {last - m['delay_ps']:.0f} ps before the slowest of {name}: make it {short - allowed:.1f} to {short:.1f} mm longer.", "at": None})
                m["verdict"] = "bad"
        out.append({"name": name, "allowed_mm": allowed, "spread_ps": last - min(m["delay_ps"] for m in members), "ok": all(q["ok"] for q in part), "members": part})
    return {"signals": rows, "groups": out}


# -- in time -----------------------------------------------------------------------------------------------------------------------------
def _edges(bits: np.ndarray, per: int, rise: float) -> np.ndarray:
    """The bits as a waveform, ``per`` points each, with edges of ``rise`` points (10 to 90 %) as a smooth filter gives them."""
    x = np.repeat(bits.astype(float), per)
    f = np.fft.rfftfreq(len(x))
    return np.fft.irfft(np.fft.rfft(x) * np.exp(-((math.pi * f * rise / 1.8124) ** 2)), len(x))       # a Gaussian with that rise time


def prbs(n: int = 7) -> np.ndarray:
    state, out = (1 << n) - 1, []
    for _ in range((1 << n) - 1):
        new = ((state >> (n - 1)) ^ (state >> (n - 2))) & 1
        out.append(state >> (n - 1) & 1)
        state = (state << 1 | new) & ((1 << n) - 1)
    return np.array(out)


def waves(a: Analysis, s: dict[str, Any], given: dict[str, Any], start: str = "", stop: str = "") -> dict[str, Any]:
    """The eye at the receiver, an edge at both ends, what a reflectometer sees, and the loss over frequency."""
    rule, pair = s["rule"], bool(s["mates"])
    num = lambda k, default, low, high: _between(given.get(k), default, low, high, k)                     # noqa: E731
    rate, rise = num("rate", rule["rate"], 1e3, 1e12), num("rise", rule["rise"], 1e-13, 1e-6)
    target = rule.get("z") or 50.0
    rs, swing = num("source", target, 0.1, 1e5), num("swing", 0.8 if pair else 3.3, 1e-3, 100)
    rl = num("load", target if pair or rule["rate"] >= 5e8 else 1e6, 0.1, 1e9)
    c = num("input_pf", 1.0 if pair else 3.0, 0.0, 1000) * 1e-12
    r = a.route(s["nets"], start, stop)
    half = 2.0 if pair else 1.0                                                  # of a pair one half is worked out, against the middle
    zs, zl = rs / half, rl / half

    def through(f: np.ndarray, zs: float, zl: float, cap: float) -> tuple[np.ndarray, np.ndarray]:
        m = r.network(f, pair, c)
        y = 1 / zl + 2j * math.pi * f * cap
        up, down = m[:, 0, 0] + m[:, 0, 1] * y, m[:, 1, 0] + m[:, 1, 1] * y
        return 1 / (up + zs * down), up / (up + zs * down)

    per = 32
    bits = prbs()
    dt = 1 / rate / per
    sent = _edges(bits, per, rise / dt)
    f = np.fft.rfftfreq(len(sent), dt)
    h, _ = through(f, zs, zl, c)
    got = np.fft.irfft(np.fft.rfft(sent - sent.mean()) * h, len(sent)) + sent.mean() * float(h[0].real)
    top = float(h[0].real)                                                         # what a steady one gives
    scale = lambda v: (2 * v - top) * swing / 2 if pair else v * swing             # noqa: E731
    q = scale(got)
    middle = 0.0 if pair else top * swing / 2
    delay = int(round(r.delay / dt))
    q = np.roll(q, -delay)
    phases = np.arange(per)
    folded = q.reshape(len(bits), per)
    ones, zeros = folded[bits == 1], folded[bits == 0]
    openings = ones.min(0) - zeros.max(0)
    best = int(np.argmax(openings))
    cross_at = []
    for i in np.flatnonzero(np.sign(q - middle) != np.sign(np.roll(q, -1) - middle)):
        u, v = q[i] - middle, q[(i + 1) % len(q)] - middle
        cross_at.append((i + (u / (u - v) if u != v else 0)) % per)
    turned = (np.array(cross_at) - best) % per if cross_at else np.array([0.0])
    jitter = float(turned.max() - turned.min()) / per
    shift = (best - per // 2) % per
    lines = np.roll(q, per - shift if shift else 0)
    eye = [np.round(lines[(k * per + np.arange(2 * per + 1)) % len(lines)], 4).tolist() for k in range(len(bits))]
    # one edge, long enough to die away
    span = max(40 * r.delay, 30 * rise, 4e-9)
    n = 8192
    dt2 = span / n
    step = _edges(np.array([0, 1]), n // 2, rise / dt2)
    f2 = np.fft.rfftfreq(n, dt2)
    far, near = through(f2, zs, zl, c)
    out_far, out_near = (np.fft.irfft(np.fft.rfft(step) * g, n) * swing for g in (far, near))
    m = r.network(f2, pair, c)
    z0 = target / half
    zin = (m[:, 0, 0] * z0 + m[:, 0, 1]) / (m[:, 1, 0] * z0 + m[:, 1, 1])
    back = (zin - z0) / (zin + z0)
    sharp = min(rise, max(r.delay / 6, 1e-11, 4 * dt2))                             # a reflectometer's edge is fast enough to see the pieces
    rho = np.fft.irfft(np.fft.rfft(_edges(np.array([0, 1]), n // 2, sharp / dt2)) * back, n)
    rho = rho - rho[n // 2 - max(int(3 * sharp / dt2), 8)]
    show = slice(n // 2 - int(2 * rise / dt2) - 4, min(n, n // 2 + int((10 * r.delay + 12 * rise) / dt2) + 40))
    seen = slice(n // 2 - int(0.2 * r.delay / dt2), min(n, n // 2 + int(2.2 * r.delay / dt2) + 8))
    thin = lambda x, sl: x[sl][:: max(1, len(x[sl]) // 600)]                       # noqa: E731
    t = (np.arange(n) - n / 2) * dt2
    settled = float(far[0].real) * swing
    fs = np.geomspace(1e6, max(3 * rate, 0.5 / rise * 2), 200)
    mm = r.network(fs, pair, c)
    s21 = 2 / (mm[:, 0, 0] + mm[:, 0, 1] / z0 + mm[:, 1, 0] * z0 + mm[:, 1, 1])
    s11 = (mm[:, 0, 0] + mm[:, 0, 1] / z0 - mm[:, 1, 0] * z0 - mm[:, 1, 1]) / (mm[:, 0, 0] + mm[:, 0, 1] / z0 + mm[:, 1, 0] * z0 + mm[:, 1, 1])
    db = lambda v: np.round(20 * np.log10(np.maximum(np.abs(v), 1e-6)), 3).tolist()                                # noqa: E731
    height, whole = float(openings[best]), float(scale(top) - scale(0.0))
    return {"from": r.from_, "to": r.to, "rate": rate, "rise": rise, "source": rs, "load": rl, "input_pf": c * 1e12, "swing": swing, "bit_s": 1 / rate,
            "eye": {"lines": eye, "per": per, "height": max(height, 0.0), "whole": whole, "open": max(height, 0.0) / whole if whole else 0.0, "width": max(0.0, 1 - jitter), "jitter_ps": jitter / rate * 1e12},
            "edge": {"t": thin(t, show).tolist(), "far": np.round(thin(out_far, show), 4).tolist(), "near": np.round(thin(out_near, show), 4).tolist(), "settled": settled,
                     "over": max(0.0, float(out_far[show].max()) / settled - 1) if settled else 0.0, "under": max(0.0, -float(out_far[n // 2:].min()) / settled) if settled else 0.0},
            "tdr": {"t": (thin(t, seen) / 2).tolist(), "z": np.round(half * z0 * (1 + np.clip(thin(rho, seen), -0.98, 0.98)) / (1 - np.clip(thin(rho, seen), -0.98, 0.98)), 2).tolist()},
            "loss": {"f": fs.tolist(), "s21": db(s21), "s11": db(s11), "at_rate": float(np.interp(rate / 2, fs, 20 * np.log10(np.maximum(np.abs(s21), 1e-6))))}}


def _between(given: Any, default: float, low: float, high: float, name: str) -> float:
    if given in (None, ""):
        return float(default)
    try:
        v = float(given)
    except (TypeError, ValueError) as error:
        raise BoardError(f"{name}: {given!r} is not a number") from error
    if not low <= v <= high:
        raise BoardError(f"{name} must be between {low:g} and {high:g}")
    return v


def rules_file(a: Analysis, rows: list[dict[str, Any]]) -> str:
    """KiCad's custom rules (.kicad_dru): widths that give the impedance, the pairs' gap and skew, and the groups' lengths."""
    out = ["(version 1)", "# Made by the embeddyn Lab from the board's stackup. Board Setup > Design Rules > Custom Rules."]
    text = lambda s: s.replace("\\", "\\\\").replace("'", "\\'")                                            # noqa: E731
    for r in rows:
        rule = r["rule"]
        if not rule.get("fast"):
            continue
        nets = [n for n in (r["id"], r["mate"]) if n]
        who = " || ".join(f"A.NetName == '{text(n)}'" for n in nets)
        by: dict[str, Piece] = {}
        for _, ps in _all(a, [r["id"]]):
            for p in ps:
                if p.line and (p.gap or not r["mate"]) and p.length > by.get(p.layer, Piece("", "", 0, [], 0)).length:
                    by[p.layer] = p
        for layer, p in sorted(by.items()):
            w = width(a, p, rule["z"], bool(r["mate"])) if rule.get("z") else None
            if w:
                out.append(f'(rule "{r["id"].replace(chr(34), "")} {rule["z"]:g} ohm on {layer}"\n  (layer "{layer}")\n  (condition "{who}")\n  (constraint track_width (min {w * 0.97:.3f}mm) (opt {w:.3f}mm) (max {w * 1.03:.3f}mm))'
                           + (f"\n  (constraint diff_pair_gap (opt {p.gap:.3f}mm))" if p.gap else "") + ")")
        if r["mate"] and rule.get("skew"):
            out.append(f'(rule "{r["id"].replace(chr(34), "")} skew"\n  (condition "{who}")\n  (constraint skew (max {rule["skew"]:g}mm)))')
    return "\n".join(out) + "\n"
