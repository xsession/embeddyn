"""The cables of a machine as they were changed by hand on RouteCore's 3-D bench, taken back into its mechanism (leads.py).

jointcables.py puts the machine on the bench: its links as bodies, every cable from end to end over the clips that hold it. There a
person drags the clips and the ends, adds and removes clips, and gives a cable another length. :func:`compare` tells what is different and
what it means for the cable, :func:`take` writes it into the saved mechanism, :func:`put` brings the bench in line with it again.

RouteCore knows the length of a whole cable, the mechanism that of every piece between two clips. A cable slides through its clips there:
pieces that nothing moves take what they need, and the rest goes to the pieces over joints that were changed, or to all of them.
A row that stands for many cables is written out one by one when one of them becomes different: ``knee_lead_1`` … keep their names,
their formulas and their pins.
"""
from __future__ import annotations

import copy
import math
import re
from typing import Any

import numpy as np

from .. import leads, mechanism
from . import jointcables
from .builder import BuilderError

NEAR = 0.02                                                      # mm: closer than this is where it was
WORST = {"good": 0, "rule": 1, "tight": 2, "short": 3}


def _single(row: dict[str, Any]) -> bool:
    return row.get("count") in (None, "", 1)


def _own(doc: dict[str, Any], name: str) -> int:
    """The row of a cable of its own in ``doc``, with the row of many written out when it is one of those."""
    for number, row in enumerate(doc["leads"]):
        if _single(row) and row.get("name") == name:
            return number
        one = re.fullmatch(re.escape(str(row.get("name"))) + r"_(\d+)", name)
        if _single(row) or not one:
            continue
        from . import partmath
        names = {str(v["name"]): float(partmath.evaluate(v["value"], {}, str(v["name"]))) for v in doc.get("values") or [] if _number(v.get("value"))}
        many = partmath.count_of(row, names, name)
        if not 1 <= int(one[1]) <= many:
            continue
        groups = {str(link["name"]) for link in doc["links"] if not _single(link)}
        doc["leads"][number:number + 1] = [_instance(row, k, many, groups) for k in range(1, many + 1)]
        return number + int(one[1]) - 1
    raise BuilderError(f"the machine has no cable {name}")


def _number(value: Any) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _instance(row: dict[str, Any], k: int, many: int, groups: set[str]) -> dict[str, Any]:
    def said(value: Any) -> Any:
        if isinstance(value, list):
            return [said(v) for v in value]
        return re.sub(r"\bn\b", str(many), re.sub(r"\bi\b", str(k), value)) if isinstance(value, str) else value

    def link(name: Any) -> Any:
        return f"{name}_{k}" if name in groups else name
    out = {**{key: copy.deepcopy(v) for key, v in row.items() if key != "count"}, "name": f"{row['name']}_{k}"}
    for key in ("cores", "grip"):
        if key in out:
            out[key] = said(out[key])
    if out.get("feeds"):
        out["feeds"] = link(out["feeds"])
    out["path"] = [{**p, "link": link(p.get("link")), **{key: said(p[key]) for key in ("at", "way", "length") if key in p}} for p in row["path"]]
    return out


# -- what is on the bench --------------------------------------------------------------------------------------------------------------
def _turned(deg: dict[str, Any]) -> np.ndarray:
    return mechanism.rotation([float(deg.get(c) or 0) for c in "xyz"])


def _xyz(v: dict[str, Any]) -> np.ndarray:
    return np.array([float(v.get(c) or 0) for c in "xyz"])


def _bench(document: dict[str, Any]) -> dict[str, Any]:
    return (document.get("metadata") or {}).get("workbench") or {}


def _names(node: str, name: str) -> tuple[str, str, str]:
    """(the component where it begins, where it ends, its key on the bench)."""
    from .harness import _name
    first, last = (_name(c, "") for c in jointcables.ends_of({"node": node, "name": name}))
    return first, last, "|".join((f"{node}.{name}", *sorted((first, last))))


def _wires(document: dict[str, Any], node: str, name: str) -> list[dict[str, Any]]:
    return [w for w in (document.get("wires") or {}).values() if (w.get("metadata") or {}).get("bundle") == f"{node}.{name}"]


def seen(document: dict[str, Any], node: str, lead: dict[str, Any], guides: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    """How a cable lies on the bench: ``{length, places: [{was, link, at, way, moved, new}]}``, or None when it is not there."""
    bench, (first, last, key) = _bench(document), _names(node, lead["name"])
    bodies = {b["id"]: b for b in bench.get("bodies") or []}
    prefix = f"body:{node}:"
    mounts, own, wires = bench.get("mounts") or {}, (bench.get("cables") or {}).get(key) or {}, _wires(document, node, lead["name"])
    if first not in mounts or last not in mounts or not wires:
        return None
    clips = list(own.get("clips") or [])
    if sorted((first, last))[0] == last:                 # RouteCore reads them from the other end
        clips.reverse()
    drawn = {f"{node}.{lead['name']}.{g['after'] + 1}~{n}": g for after in {g["after"] for g in guides or ()} for n, g in enumerate((g for g in guides or () if g["after"] == after), 1)}
    dragged = any(c["id"] in drawn and float(np.abs(_xyz(c["position"]) - np.array(drawn[c["id"]]["at"])).max()) > NEAR for c in clips)
    clips = [c for c in clips if not re.fullmatch(re.escape(f"{node}.{lead['name']}.") + r"\d+~\d+", str(c["id"]))]      # they show the shape of a free loop and hold nothing

    def room(body: str | None, at: np.ndarray) -> np.ndarray:
        b = bodies.get(body or "")
        return at if b is None else _xyz(b["position"]) + _turned(b["rotationDeg"]) @ at
    raw = [{"was": 0, "body": mounts[first].get("bodyId"), "at": _xyz(mounts[first]["position"]), "way": _xyz(mounts[first]["axis"])}]
    for clip in clips:
        found = re.fullmatch(re.escape(f"{node}.{lead['name']}.") + r"(\d+)", str(clip["id"]))
        raw.append({"was": int(found[1]) - 1 if found and int(found[1]) <= len(lead["path"]) else None, "body": clip.get("bodyId"), "at": _xyz(clip["position"]), "way": None})
    raw.append({"was": len(lead["path"]) - 1, "body": mounts[last].get("bodyId"), "at": _xyz(mounts[last]["position"]), "way": -_xyz(mounts[last]["axis"])})
    for p in raw:
        p["room"] = room(p["body"], p["at"])
        p["held"] = str(p["body"] or "").startswith(prefix) and p["body"] in bodies
    notes = ["how the free loop hangs follows from its length and its two ends: that you dragged it is not kept"] if dragged else []
    for k, p in enumerate(raw):
        if p["held"]:
            continue
        near = [q for q in raw if q["held"]]             # in the air: the part that the next place along the cable is on holds it
        if not near:
            return None
        host = min(near, key=lambda q: float(np.linalg.norm(q["room"] - p["room"])))
        body = bodies[host["body"]]
        p.update(body=host["body"], at=_turned(body["rotationDeg"]).T @ (p["room"] - _xyz(body["position"])), way=None if 0 < k < len(raw) - 1 else p["way"])
        notes.append(f"place {k + 1} hangs in the air: taken as held by {str(host['body'])[len(prefix):]}")
    places = []
    for p in raw:
        link, old = str(p["body"])[len(prefix):], lead["path"][p["was"]] if p["was"] is not None else None
        same = old is not None and old["link"] == link
        moved = not same or bool(np.abs(p["at"] - np.array(old["at"], dtype=float)).max() > NEAR)
        way = p["way"]
        if way is not None and same and any(old["way"]):
            was = np.array(old["way"], dtype=float)
            if float(way @ was) / (float(np.linalg.norm(way) * np.linalg.norm(was)) or 1) > 0.9998:
                way = None                               # as it was
        elif way is not None and same and not any(old["way"]):
            way = None
        places.append({"was": p["was"], "link": link, "at": [round(float(v), 2) + 0.0 for v in p["at"]], "room": p["room"], "moved": moved, "same": same,
                       "way": None if way is None else [round(float(v), 4) + 0.0 for v in way / (float(np.linalg.norm(way)) or 1)]})
    length = own.get("lengthMm") or next((w["metadata"]["lengthMm"] for w in wires if (w.get("metadata") or {}).get("lengthMm")), 0)
    return {"length": float(length or 0), "places": places, "notes": notes}


def differs(lead: dict[str, Any], now: dict[str, Any]) -> list[str]:
    """In words, what was changed by hand; nothing when it lies as the mechanism says."""
    out, order = [], [p["was"] for p in now["places"] if p["was"] is not None]
    new, gone = sum(p["was"] is None for p in now["places"]), len(lead["path"]) - len(order)
    if new:
        out.append(f"{new} clip{'s' if new > 1 else ''} more")
    if gone > 0:
        out.append(f"{gone} clip{'s' if gone > 1 else ''} fewer")
    if order != sorted(order):
        out.append("the clips in another order")
    for p in now["places"]:
        if p["was"] is None:
            continue
        old, what = lead["path"][p["was"]], "its start" if p["was"] == 0 else "its end" if p["was"] == len(lead["path"]) - 1 else f"clip {p['was'] + 1}"
        if not p["same"]:
            out.append(f"{what} from {old['link']} to {p['link']}")
        elif p["moved"]:
            out.append(f"{what} moved {float(np.linalg.norm(np.array(p['at']) - np.array(old['at'], dtype=float))):.1f} mm")
        elif p["way"] is not None:
            out.append(f"{what} turned")
    before = jointcables.whole(lead)
    if now["length"] and abs(now["length"] - before) >= 0.5:
        out.append(f"{now['length']:g} mm long instead of {before:g} mm")
    return out


# -- into the mechanism ----------------------------------------------------------------------------------------------------------------
def changed(doc: dict[str, Any], given: dict[str, float], lead: dict[str, Any], now: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(the mechanism with this cable as it lies on the bench, the same in numbers). ``lead`` is the cable as it was."""
    doc = copy.deepcopy(doc)
    row = doc["leads"][_own(doc, lead["name"])]
    places, old = now["places"], row["path"]
    if len(places) < 2:
        raise BuilderError(f"{lead['name']}: a cable needs two places that hold it, at least")
    path, kept = [], []
    for k, p in enumerate(places):
        one = dict(old[p["was"]]) if p["was"] is not None else {}
        one.pop("length", None)
        if p["moved"]:
            one.update(link=p["link"], at=list(p["at"]))
        if p["way"] is not None:
            one["way"] = p["way"]
        elif not p["same"]:                              # which way a clip holds it: from the place before to the one after
            one["way"] = None
        path.append(one)
        after = places[k + 1] if k + 1 < len(places) else None
        still = after is not None and p["was"] is not None and after["was"] == p["was"] + 1 and not (p["moved"] or after["moved"] or p["way"] or after["way"])
        kept.append(still)
        if still and "length" in old[p["was"]]:
            one["length"] = old[p["was"]]["length"]
    row["path"] = path
    guessed = [k for k, p in enumerate(path) if p.get("way") is None]
    stand = jointcables.stand(mechanism.written_out({**doc, "leads": []}, given))

    def ways(without: int | None) -> None:
        for k in guessed:
            along = places[min(k + 1, len(places) - 1)]["room"] - places[max(k - 1, 0)]["room"]
            way = stand[places[k]["link"]][0].T @ along if places[k]["link"] in stand else along
            if without is not None:
                way[without] = 0.0
            size = float(np.linalg.norm(way))
            path[k]["way"] = [round(float(v) / size, 4) + 0.0 for v in way] if size > 1e-6 else [0, 1, 0]
    for tried in (None, 0, 1, 2):                        # a clip beside a joint holds the cable across its axis
        ways(tried)
        try:
            plan = mechanism.written_out(doc, given)
            break
        except BuilderError:
            if not guessed or tried == 2:
                raise
    sections = _lead(plan, lead["name"])["sections"]
    want, total = now["length"], sum(s["length"] for s in sections)
    if want and abs(want - total) >= 0.5:
        over = [k for k, s in enumerate(sections) if s["joint"]]
        mine = [k for k in over if not kept[k]] or over
        rest = want - (total - sum(sections[k]["length"] for k in mine))
        if mine:
            whole = sum(sections[k]["length"] for k in mine)
            for k in mine:
                path[k]["length"] = max(1.0, round(rest * sections[k]["length"] / whole, 1))
        else:
            # nothing moves: between two places it may lie as straight as it likes, but no shorter than the way
            far = [float(np.linalg.norm(b["room"] - a["room"])) for a, b in zip(places, places[1:])]
            if want < sum(far):
                raise BuilderError(f"{lead['name']} is {want:g} mm, but its way is {sum(far):.0f} mm")
            if want < total:
                slack = (want - sum(far)) / (total - sum(far))
                for k, s in enumerate(sections):
                    path[k]["length"] = math.ceil(10 * (far[k] + (s["length"] - far[k]) * slack)) / 10
            else:
                k = max(range(len(sections)), key=lambda q: sections[q]["length"])
                path[k]["length"] = round(sections[k]["length"] + want - total, 1)
        plan = mechanism.written_out(doc, given)
    return doc, plan


def _lead(plan: dict[str, Any], name: str) -> dict[str, Any]:
    return next(c for c in plan["leads"] if c["name"] == name)


def _alike(plan: dict[str, Any], lead: dict[str, Any], now: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """The same change for the other cables of its row, mirrored as they are: [(cable, how it would lie)]."""
    base = lead["row"] if lead["row"] != lead["name"] else re.sub(r"_\d+$", "", lead["name"])
    mine = re.search(r"_(\d+)$", lead["name"])
    out = []
    for other in plan["leads"]:
        theirs = re.fullmatch(re.escape(base) + r"_(\d+)", other["name"])
        if mine is None or theirs is None or other["name"] == lead["name"] or len(other["path"]) != len(lead["path"]):
            continue
        signs: dict[str, np.ndarray] = {}
        for p, q in zip(lead["path"], other["path"]):
            sign = signs.setdefault(re.sub(r"_\d+$", "", p["link"]), np.zeros(3))
            for key in ("at", "way"):
                for c in range(3):
                    a, b = float(p[key][c]), float(q[key][c])
                    if not sign[c] and abs(a) > 1e-3 and abs(abs(a) - abs(b)) < 1e-3:
                        sign[c] = 1.0 if a * b > 0 else -1.0

        def link(name: str) -> str:
            return re.sub(r"_\d+$", f"_{theirs[1]}", name) if name.endswith(f"_{mine[1]}") else name      # noqa: B023
        places = []
        for p in now["places"]:
            sign = signs.get(re.sub(r"_\d+$", "", p["link"]), np.ones(3))
            sign = np.where(sign == 0, 1.0, sign)
            old, start = (lead["path"][p["was"]], other["path"][p["was"]]) if p["was"] is not None and p["same"] else (None, None)
            at = np.array(start["at"], dtype=float) + sign * (np.array(p["at"]) - np.array(old["at"], dtype=float)) if old else sign * np.array(p["at"])
            places.append({**p, "link": link(p["link"]), "at": [round(float(v), 2) + 0.0 for v in at], "way": None if p["way"] is None else [round(float(v), 4) + 0.0 for v in sign * np.array(p["way"])]})
        stand = jointcables.stand(plan)
        for p in places:
            turn, at = stand[p["link"]]
            p["room"] = at + turn @ np.array(p["at"])
        out.append((other, {**now, "places": places}))
    return out


def _judged(plan: dict[str, Any], name: str) -> dict[str, Any]:
    """The worst piece of a cable: ``{state, said, hours, good}``; ``good`` is the whole length with which it lasts."""
    lead = _lead(plan, name)
    items = leads.report({**plan, "leads": [lead]})
    if not items:
        return {"state": "still", "said": "", "hours": None, "good": None, "radius": None}
    worst = max(items, key=lambda item: (WORST[item["state"]], -item["cycles"][1]))
    lasts = [item["hours"][0] for item in items if item["hours"]]
    radii = [item["radius"] for item in items if item["radius"] is not None]
    good = sum(s["length"] for s in lead["sections"]) + sum(item["good"] - item["length"] for item in items)
    return {"state": worst["state"], "said": f"over {worst['joint']}: {worst['said']}" if worst["said"] else "", "hours": min(lasts) if lasts else None, "good": round(good), "radius": min(radii) if radii else None}


def compare(graph: dict[str, Any], document: dict[str, Any]) -> list[dict[str, Any]]:
    """Every cable of the machines: how it is, what was changed on the bench, and what it would be then."""
    out = []
    for node, plan in jointcables.plans(graph):
        doc, given, ident = jointcables.found(node)[0], jointcables.given(node), str(node["id"])
        for lead in plan["leads"]:
            item = {"key": f"{ident}/{lead['name']}", "node": ident, "name": lead["name"], "feeds": lead["feeds"], "end": lead["end"], "length": jointcables.whole(lead), "wire": f"{ident}_{lead['name']}_1", "bench": _names(ident, lead["name"])[2],
                    "clips": len(lead["path"]) - 2, "now": _judged(plan, lead["name"]), "changes": [], "notes": [], "then": None, "error": "", "others": len(_alike(plan, lead, {"places": [], "length": 0}))}
            lies = seen(document, ident, lead, jointcables.guides(plan, lead))
            if lies is None:
                item["error"] = "it is not on the bench: make the harness from the schematic again"
            else:
                item.update(changes=differs(lead, lies), notes=lies["notes"])
                if item["changes"]:
                    try:
                        after = changed(doc, given, lead, lies)[1]
                        item["then"] = {**_judged(after, lead["name"]), "length": jointcables.whole(_lead(after, lead["name"]))}
                    except BuilderError as error:
                        item["error"] = str(error)
            out.append(item)
    return out


def take(graph: dict[str, Any], document: dict[str, Any], keys: list[str], alike: list[str]) -> dict[str, Any]:
    """The changes of the cables ``keys`` written into the saved mechanisms; those in ``alike`` for all the cables of their row.
    Gives the project with its 3-D bodies as they are now: ``{graph, taken, notes}``."""
    from . import partkinds
    graph, taken, notes = copy.deepcopy(graph), [], []
    done: dict[str, list[str]] = {}
    for node, plan in jointcables.plans(graph):
        doc, folder = jointcables.found(node)
        ident, given, before = str(node["id"]), jointcables.given(node), {o["name"] for o in mechanism.outputs(plan)}
        mine = [c for c in plan["leads"] if f"{ident}/{c['name']}" in keys]
        if not mine:
            continue
        if doc["id"] in done:
            raise BuilderError(f"{ident} and {done[doc['id']][0]} are the same part: take the cables of one of them")
        names: list[str] = []
        for lead in mine:
            lies = seen(document, ident, lead)
            if lies is None or not differs(lead, lies):
                continue
            for cable, there in [(lead, lies), *(_alike(plan, lead, lies) if f"{ident}/{lead['name']}" in alike else [])]:
                if cable["name"] in names:
                    continue
                doc = changed(doc, given, cable, there)[0]
                names.append(cable["name"])
        if not names:
            continue
        partkinds.save(doc, folder)
        done[doc["id"]] = [ident]
        taken += [f"{ident}/{name}" for name in names]
        after = mechanism.written_out(doc, given)
        if {o["name"] for o in mechanism.outputs(after)} != before:
            notes.append(f"{ident} has other pins now, for its cables go over other joints: place it again to wire them")
        for other in graph["nodes"]:                     # every machine made of this part
            if other.get("part") == node.get("part"):
                for body in graph["nodes"]:
                    if body["id"] == f"{other['id']}_body" and "model" in (body.get("settings") or {}):
                        body["settings"]["model"] = mechanism.body(mechanism.written_out(doc, jointcables.given(other)))
    return {"graph": graph, "taken": taken, "notes": notes}


def put(graph: dict[str, Any], document: dict[str, Any], keys: list[str]) -> bool:
    """The bench as the mechanisms say it now, for the cables ``keys``. Changes the document; False when there was nothing to change."""
    bench = _bench(document)
    any_of_them = False
    for cable in jointcables.cables(graph):
        first, last, key = _names(cable["node"], cable["name"])
        if f"{cable['node']}/{cable['name']}" not in keys or first not in (bench.get("mounts") or {}):
            continue
        any_of_them = True
        vec = lambda v: {"x": float(v[0]), "y": float(v[1]), "z": float(v[2])}                                     # noqa: E731
        for ident, end in ((first, False), (last, True)):
            mount = jointcables._mount(cable, end)
            bench["mounts"][ident] = {**{k: v for k, v in bench["mounts"][ident].items() if k in ("rollDeg",)}, "bodyId": f"body:{mount['body']}", "position": vec(mount["at"]), "axis": vec(mount["axis"]), "plugMm": 0}
        clips = [{"id": c["id"], "bodyId": f"body:{c['body']}", "position": vec(c["at"])} for c in jointcables.dressed(cable)["clips"]]
        own = bench.setdefault("cables", {}).setdefault(key, {})
        own.pop("lengthMm", None)
        own["clips"] = clips[::-1] if sorted((first, last))[0] == last else clips
        for wire in _wires(document, cable["node"], cable["name"]):
            wire["metadata"]["lengthMm"] = cable["length_mm"]
    return any_of_them
