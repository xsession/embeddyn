"""Finds trains: teeth for a beat and a power reserve. The centre wheel turns once an hour, the fourth wheel once a minute."""
from __future__ import annotations

from typing import Any

from .design import BY, Watch, Wrong, checked, fitted

BEATS = (18000, 19800, 21600, 25200, 28800, 36000)


def plans(ask: dict[str, Any], settings: dict[str, Any] | None = None, most: int = 12) -> list[dict[str, Any]]:
    """``ask``: beats (an hour), reserve (h, at least), leaves (of the thinnest pinion, at least). The other settings stay as they are."""
    try:
        beats, reserve, leaves = float(ask.get("beats") or 28800), float(ask.get("reserve") or 0), int(float(ask.get("leaves") or 7))
    except (TypeError, ValueError):
        raise ValueError("the beat, the reserve and the leaves are numbers") from None
    if not (3600 <= beats <= 72000 and 0 <= reserve <= 1000 and 6 <= leaves <= 16):
        raise ValueError("the beat lies between 3600 and 72 000 an hour, the reserve below 1000 h, the leaves between 6 and 16")
    settings = dict(settings or {})
    settings.pop("wound", None)
    turns = Watch({"settings": settings}).spring["turns"]
    last = []
    for e in (15, 20, 21, 18, 16):
        for z in range(max(leaves, 6), 13):
            wheel = beats / (2 * e * 60) * z                     # teeth of the fourth wheel
            if abs(wheel - round(wheel)) < 1e-9 and 54 <= wheel <= 130:
                last.append((e, z, round(wheel)))
    middle = [(a, p, b, q) for p in range(max(leaves, 7), 13) for q in range(max(leaves, 7), 13) for a in range(56, 97) for b in range(54, a + 1) if a * b == 60 * p * q and a / p >= b / q]
    first = [(a, p) for p in range(max(leaves, 8), 17) for a in range(64, 101) if turns * a / p >= reserve]
    if not last:
        raise ValueError(f"no whole teeth give {beats:g} beats an hour with pinions of {leaves} leaves or more")
    if not first:
        raise ValueError(f"this mainspring gives {turns:.1f} turns, too few for {reserve:g} hours: make it longer and thinner, or its barrel larger")
    worth = lambda a, p: abs(a / p - 8) / 8 + 0.35 * max(0, 9 - p)                                    # noqa: E731
    middle.sort(key=lambda q: (worth(q[0], q[1]) + worth(q[2], q[3]) + abs(q[0] - 80) / 80 + abs(q[2] - 75) / 75))
    last.sort(key=lambda q: abs(q[1] - 8) * 0.2 + abs(q[2] - 90) / 60 + (0 if (q[0] == 15) == (beats < 25200) else 0.3) + (0.2 if q[0] in (18, 16) else 0))
    first.sort(key=lambda q: (abs(turns * q[0] / q[1] - max(reserve, 40)) / 40 + abs(q[0] - 80) / 80 + 0.1 * abs(q[1] - 12)))
    made, p = [], checked({"settings": settings})
    for n, (e, z, w) in enumerate(last[:4]):
        for a, pa, b, pb in middle[:3]:
            zb, zc = first[0]
            s = {**settings, "z_barrel": zb, "z_center_p": zc, "z_center": a, "z_third_p": pa, "z_third": b, "z_fourth_p": pb, "z_fourth": w, "z_escape_p": z, "z_escape": e}
            for m, wheel in (("m_barrel", "z_barrel"), ("m_center", "z_center"), ("m_third", "z_third"), ("m_fourth", "z_fourth")):        # the wheels keep their size
                s[m] = round(min(BY[m]["high"], max(BY[m]["low"], p[m] * p[wheel] / s[wheel])), 4)
            found = None
            for k, r in ((1, 1), (0.93, 1), (0.86, 1), (0.8, 1), (0.74, 1), (1.07, 1), (1.14, 1), (1, 1.14), (0.86, 1.14), (1, 1.25), (0.86, 1.25)):        # a thinner or thicker mainspring, or a larger balance, where its rim alone cannot take up the power
                try:
                    one = {**s, "s_thick": round(p["s_thick"] * k, 4), **({"b_r": round(p["b_r"] * r, 3), "pin": round(p["pin"] * r, 4)} if r != 1 else {})}
                    one.update(fitted(one))
                    found = Watch({"settings": one})
                except Wrong:
                    continue
                hours = found.reserve()["hours"]
                if hours >= reserve:
                    s = one
                    break
                found = None
            if found is None:
                continue
            made.append({"title": f"{zb}/{zc} · {a}/{pa} · {b}/{pb} · {w}/{z} · {e}", "beats": round(found.train["beats"], 3), "hours": hours, "spring": s["s_thick"], "leaves": min(zc, pa, pb, z), "escape": e, "settings": s, "order": n})
    if not made:
        raise ValueError("trains exist, but none of them drives this balance well: ask for a shorter reserve, or change the balance's radius or the mainspring first")
    return sorted(made, key=lambda q: (-min(q["leaves"], 9), q["order"]))[:most]


__all__ = ["BEATS", "plans"]
