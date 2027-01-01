"""The plate: what stands where, and with which settings. It is given to OrcaSlicer as a 3MF project of its own kind, so that the
places, the parts that only change settings (modifiers, blockers), what was painted on, and the settings of single objects all count.

A plate is a dict, as the Lab's page has it::

    {schema, printer: {maker, name, changes}, process: {name, changes}, filaments: [{name, color, changes}],
     objects: [{id, name, mesh, m: [9 numbers, row by row], at: [x, y, z], filament: 1.., settings: {}, off,
                parts: [{kind, mesh, m, at, settings, name, filament}], paint: {supports|seam|color: {triangle: state}},
                ranges: [{low, high, settings}]}],                     # other settings between two heights
     events: [{z, kind: pause|color|filament|code, text, filament}]}   # what happens when the layer at this height begins

``m`` and ``at`` bring a model onto the plate, those of a part bring it onto its object."""
from __future__ import annotations

import io
import json
import re
import math
import uuid
import zipfile
from typing import Any
from xml.sax.saxutils import escape, quoteattr

import numpy as np

from . import meshes, profiles

SCHEMA = "embeddyn.print/1"
PARTS = {"modifier": "modifier_part", "hole": "negative_part", "blocker": "support_blocker", "enforcer": "support_enforcer", "body": "normal_part"}
RUNS = ("post_process", "slicing_pipeline_plugin", "plugins")
PAINT = {"supports": "paint_supports", "seam": "paint_seam", "color": "paint_color"}
_CORE = 'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:BambuStudio="http://schemas.bambulab.com/package/2021"'


def _nine(value: Any) -> np.ndarray:
    m = np.array(value if value is not None else np.eye(3), dtype=np.float64).reshape(3, 3)
    if not np.isfinite(m).all() or abs(np.linalg.det(m)) < 1e-12:
        raise ValueError("an object is squeezed to nothing")
    return m


def _three(value: Any) -> np.ndarray:
    v = np.array(value if value is not None else [0, 0, 0], dtype=np.float64).reshape(3)
    if not np.isfinite(v).all():
        raise ValueError("an object is nowhere")
    return v


def placed(thing: dict[str, Any], store: meshes.Store) -> np.ndarray:
    """The triangles of an object where it stands."""
    return store.get(thing["mesh"]) @ _nine(thing.get("m")).T.astype(np.float32) + _three(thing.get("at")).astype(np.float32)


def _allowed(key: str, known: dict[str, Any]) -> None:
    if key not in known:
        raise ValueError(f"OrcaSlicer has no setting {key!r}")
    if key in RUNS:                                              # a plate can come from anybody
        raise ValueError(f"the Lab does not use {known[key].get('label') or key}: it would run a program that the plate names")


_RESET = re.compile(r"^[ \t]*G92[ \t]*E(0(\.0*)?|\.0+)[ \t]*(;.*)?$\n?", re.M | re.I)


def _mend(kind: str, whole: dict[str, Any]) -> None:
    """Some of OrcaSlicer's own profiles contradict themselves. Its window puts that right, its program without one refuses them."""
    for key in [k for k, v in whole.items() if k in RUNS or (v == [] and k != "compatible_printers") or (k == "filament_flush_temp" and "nil" in v)]:
        del whole[key]
    if kind != "machine":
        return
    if not whole.get("bed_exclude_area"):                        # else it takes a part of the plate that is not this printer's
        whole["bed_exclude_area"] = ["0x0"]
    pause, model = str(whole.get("machine_pause_gcode") or "").strip(), str(whole.get("printer_model") or whole.get("name") or "")
    if (not pause or pause == "M400 U1") and not model.startswith("Bambu"):     # only Bambu's printers know OrcaSlicer's usual word: all others would print on
        whole["machine_pause_gcode"] = "M601" if model.startswith("Prusa") else {"klipper": "PAUSE", "reprapfirmware": "M226"}.get(str(whole.get("gcode_flavor")), "M0")
    if str(whole.get("use_firmware_retraction")) == "1":
        whole["wipe"] = ["0"] * max(1, len(whole.get("wipe") or []))
    before, layer = (str(whole.get(k) or "") for k in ("before_layer_change_gcode", "layer_change_gcode"))
    if str(whole.get("use_relative_e_distances", "1")) == "0":
        whole["before_layer_change_gcode"], whole["layer_change_gcode"] = _RESET.sub("", before), _RESET.sub("", layer)
    elif not _RESET.search(before.replace("\\n", "\n")) and not _RESET.search(layer.replace("\\n", "\n")):
        whole["layer_change_gcode"] = f"{layer}\nG92 E0\n".lstrip("\n")


def config(kind: str, maker: str, chosen: dict[str, Any]) -> dict[str, Any]:
    """A whole profile with the user's changes, as OrcaSlicer reads it."""
    whole = profiles.resolve(maker, kind, str(chosen.get("name")))
    known = profiles.options()["options"]
    for key, value in (chosen.get("changes") or {}).items():
        _allowed(key, known)
        now = whole.get(key)
        if known[key].get("many"):
            value = value if isinstance(value, list) else [value] * max(1, len(now) if isinstance(now, list) else 1)
            whole[key] = [str(v) for v in value]
        else:
            whole[key] = str(value)
    _mend(kind, whole)
    whole["type"], whole["from"] = kind, "system"
    return whole


def _state(number: int) -> str:
    """How a whole triangle of a colour is written: 1 is "4", 2 is "8", from 3 on "0C", "1C" …"""
    if not 0 < number < 17:
        raise ValueError("a triangle can have the states 1 to 16")
    return {1: "4", 2: "8"}.get(number) or f"{number - 3:X}C"


def _numbers(rows: np.ndarray) -> list[list[str]]:
    return [[f"{v:.9g}" for v in row] for row in rows.tolist()]


def _mesh(number: int, body: np.ndarray, paint: dict[str, Any]) -> str:
    points, faces = meshes.welded(body)
    marks: dict[int, str] = {}
    for kind, states in paint.items():
        if kind in PAINT:
            for triangle, state in (states or {}).items():
                marks[int(triangle)] = marks.get(int(triangle), "") + f' {PAINT[kind]}="{_state(int(state))}"'
    out = io.StringIO()
    out.write(f'  <object id="{number}" p:UUID="{uuid.UUID(int=number << 64 | 1)}" type="model">\n   <mesh>\n    <vertices>\n')
    out.writelines(f'     <vertex x="{x}" y="{y}" z="{z}"/>\n' for x, y, z in _numbers(points))
    out.write("    </vertices>\n    <triangles>\n")
    out.writelines(f'     <triangle v1="{a}" v2="{b}" v3="{c}"{marks.get(n, "")}/>\n' for n, (a, b, c) in enumerate(faces.tolist()))
    out.write("    </triangles>\n   </mesh>\n  </object>\n")
    return out.getvalue()


def _twelve(m: np.ndarray, at: np.ndarray) -> str:
    """3MF writes the matrix for rows of points: turned over."""
    return " ".join(f"{v:.9g}" for v in [*m.T.ravel(), *at])


def _said(settings: dict[str, Any], known: dict[str, Any]) -> str:
    for key in settings:
        _allowed(key, known)
    return "".join(f'    <metadata key="{key}" value={quoteattr(str(value))}/>\n' for key, value in settings.items())


def pack(plate: dict[str, Any], store: meshes.Store, more: dict[str, bytes] | None = None) -> bytes:
    """The plate as a 3MF project that OrcaSlicer opens."""
    known = profiles.options()["options"]
    shown = [o for o in plate.get("objects") or [] if not o.get("off")]
    if not shown:
        raise ValueError("there is nothing on the plate to print")
    bodies, tops, items, config_rows, links, instances, number = {}, [], [], [], [], [], 1
    for index, thing in enumerate(shown, 1):
        name, parts, inside = str(thing.get("name") or f"object {index}"), [], []
        file = f"/3D/Objects/object_{index}.model"
        whole = [{**thing, "kind": "body", "m": None, "at": None, "settings": {}}, *(thing.get("parts") or [])]
        text = []
        for part in whole:
            if part.get("kind") not in PARTS:
                raise ValueError(f"unknown kind of part {part.get('kind')!r}")
            m, at = _nine(part.get("m")), _three(part.get("at"))
            text.append(_mesh(number, store.get(part["mesh"]), part.get("paint") or {}))
            inside.append(f'    <component p:path="{file}" objectid="{number}" p:UUID="{uuid.uuid4()}" transform="{_twelve(m, at)}"/>\n')
            four = np.eye(4)
            four[:3, :3], four[:3, 3] = m, at
            filament = int(part.get("filament") or thing.get("filament") or 1)
            parts.append(f'   <part id="{number}" subtype="{PARTS[part["kind"]]}">\n    <metadata key="name" value={quoteattr(str(part.get("name") or name))}/>\n'
                         f'    <metadata key="matrix" value="{" ".join(f"{v:.9g}" for v in four.ravel())}"/>\n'
                         + (f'    <metadata key="extruder" value="{filament}"/>\n' if part["kind"] in ("body", "modifier") else "")
                         + _said(part.get("settings") or {}, known) + "   </part>\n")
            number += 1
        top = number
        number += 1
        bodies[file] = "".join(text)
        tops.append(f'  <object id="{top}" p:UUID="{uuid.uuid4()}" type="model">\n   <components>\n{"".join(inside)}   </components>\n  </object>\n')
        items.append(f'  <item objectid="{top}" p:UUID="{uuid.uuid4()}" transform="{_twelve(_nine(thing.get("m")), _three(thing.get("at")))}" printable="1"/>\n')
        config_rows.append(f'  <object id="{top}">\n    <metadata key="name" value={quoteattr(name)}/>\n    <metadata key="extruder" value="{int(thing.get("filament") or 1)}"/>\n'
                           + _said(thing.get("settings") or {}, known) + "".join(parts) + "  </object>\n")
        links.append(f' <Relationship Target="{file}" Id="rel-{index}" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n')
        instances.append(f'    <model_instance>\n      <metadata key="object_id" value="{top}"/>\n      <metadata key="instance_id" value="0"/>\n'
                         f'      <metadata key="identify_id" value="{100 + index}"/>\n    </model_instance>\n')
    head = '<?xml version="1.0" encoding="UTF-8"?>\n'
    model = f'{head}<model unit="millimeter" xml:lang="en-US" {_CORE} xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n'
    marks = ' <metadata name="Application">BambuStudio-02.08.01.55</metadata>\n <metadata name="BambuStudio:3mfVersion">1</metadata>\n'       # the kind of 3MF this is: OrcaSlicer writes the same line
    relations = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as held:
        held.writestr("[Content_Types].xml", head + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
                      ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n <Default Extension="png" ContentType="image/png"/>\n</Types>')
        held.writestr("_rels/.rels", head + relations + ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>')
        held.writestr("3D/3dmodel.model", f'{model}{marks} <resources>\n{"".join(tops)} </resources>\n <build p:UUID="{uuid.uuid4()}">\n{"".join(items)} </build>\n</model>')
        held.writestr("3D/_rels/3dmodel.model.rels", head + relations + "".join(links) + "</Relationships>")
        for file, text in bodies.items():
            held.writestr(file.lstrip("/"), f"{model} <resources>\n{text} </resources>\n <build/>\n</model>")
        held.writestr("Metadata/model_settings.config", f'{head}<config>\n{"".join(config_rows)}  <plate>\n    <metadata key="plater_id" value="1"/>\n    <metadata key="plater_name" value=""/>\n'
                      f'    <metadata key="locked" value="false"/>\n{"".join(instances)}  </plate>\n</config>')
        if ranges := _ranges(shown, known):
            held.writestr("Metadata/layer_config_ranges.xml", head + ranges)
        if plate.get("events"):
            held.writestr("Metadata/custom_gcode_per_layer.xml", head + _events(plate))
        for name, data in (more or {}).items():
            held.writestr(name, data)
    return out.getvalue()


def _ranges(shown: list[dict[str, Any]], known: dict[str, Any]) -> str:
    rows = []
    for index, thing in enumerate(shown, 1):
        made, last = [], 0.0
        for row in sorted(thing.get("ranges") or [], key=lambda r: float(r["low"])):
            low, high = float(row["low"]), float(row["high"])
            if low < last - 1e-9 or high <= low:
                raise ValueError(f"{thing.get('name')}: the height ranges overlap or are empty")
            last = high
            for key in row.get("settings") or {}:
                _allowed(key, known)
            if row.get("settings"):
                # a range needs a layer height and a filament of its own, 0 for that of the object
                own = {"extruder": 0, **row["settings"]}
                made.append(f'  <range min_z="{low:g}" max_z="{high:g}">\n' + "".join(f"   <option opt_key={quoteattr(k)}>{escape(str(v))}</option>\n" for k, v in own.items()) + "  </range>\n")
        if made:
            rows.append(f' <object id="{index}">\n{"".join(made)} </object>\n')
    return f"<objects>\n{''.join(rows)}</objects>" if rows else ""


def _events(plate: dict[str, Any]) -> str:
    kinds = {"pause": 1, "color": 4, "filament": 2, "code": 4}
    machine = config("machine", str(plate["printer"]["maker"]), plate["printer"])
    pause = str(machine.get("machine_pause_gcode") or "M0")
    # to change the spool by hand: M600 is Marlin's word for it. Klipper knows it only where somebody wrote a macro, so there it is a pause
    change = pause if machine.get("gcode_flavor") == "klipper" else "M600"
    rows = []
    for row in sorted(plate["events"], key=lambda r: float(r["z"])):
        if row.get("kind") not in kinds:
            raise ValueError("at a height there can be a pause, a change of color or filament, or G-code")
        text = change if row["kind"] == "color" else str(row.get("text") or "")
        code = {"pause": pause, "filament": "tool_change"}.get(row["kind"], text)
        rows.append(f'<layer top_z="{float(row["z"]):g}" type="{kinds[row["kind"]]}" extruder="{int(row.get("filament") or 1)}" color="" extra={quoteattr(text)} gcode={quoteattr(code)}/>\n')
    mode = "MultiExtruder" if len(plate.get("filaments") or []) > 1 else "SingleExtruder"
    return f'<custom_gcodes_per_layer>\n<plate>\n<plate_info id="1"/>\n{"".join(rows)}<mode value="{mode}"/>\n</plate>\n</custom_gcodes_per_layer>'


def whole_settings(plate: dict[str, Any], machine: dict[str, Any], process: dict[str, Any], filaments: list[dict[str, Any]]) -> dict[str, Any]:
    """The settings of a project in one piece. Without them OrcaSlicer takes the project for one of a bed of 200 x 200 mm and moves everything."""
    own = ("type", "instantiation", "setting_id", "description", "filament_id", "compatible_printers", "compatible_prints", "compatible_printers_condition", "compatible_prints_condition")
    made = {k: v for row in (process, machine) for k, v in row.items() if k not in own}
    for key in {k for row in filaments for k in row if k not in own}:
        values = [row.get(key) for row in filaments]
        one = [v[0] if isinstance(v, list) and v else v if v is not None and not isinstance(v, list) else None for v in values]
        known = next((v for v in one if v is not None), "")
        made[key] = [known if v is None else v for v in one]
    x, y = tower(plate, machine)
    made.update({"name": "project_settings", "from": "project", "version": "2.5.5.0", "printer_settings_id": machine["name"], "print_settings_id": process["name"],
                 "filament_settings_id": [f["name"] for f in filaments], "wipe_tower_x": [f"{x:g}"], "wipe_tower_y": [f"{y:g}"]})
    return made


def tower(plate: dict[str, Any], machine: dict[str, Any]) -> tuple[float, float]:
    """Where the prime tower stands (its corner at the front left): where the user put it, else at the back on the right."""
    plane = profiles.bed(machine)
    if plate.get("tower"):
        x, y = (float(v) for v in plate["tower"])
        return x, y
    round_bed = len(plane["outline"]) > 4
    return plane["low"][0] + plane["size"][0] * (0.6 if round_bed else 0.7), plane["low"][1] + plane["size"][1] * (0.65 if round_bed else 0.7)


def checks(plate: dict[str, Any], store: meshes.Store) -> list[dict[str, Any]]:
    """What would go wrong, before it is sliced: [{level, text, object}]."""
    machine = profiles.resolve(plate["printer"]["maker"], "machine", plate["printer"]["name"])
    plane, tall = profiles.bed(machine), float(profiles._number(machine.get("printable_height"), 200))
    said: list[dict[str, Any]] = []
    boxes = []
    for thing in plate.get("objects") or []:
        if thing.get("off"):
            continue
        points = placed(thing, store).reshape(-1, 3)
        low, high = points.min(0), points.max(0)
        name = thing.get("name") or "an object"

        def say(level: str, text: str) -> None:
            said.append({"level": level, "text": f"{name}: {text}", "object": thing.get("id")})
        over = [low[k] < plane["low"][k] - 0.01 or high[k] > plane["low"][k] + plane["size"][k] + 0.01 for k in (0, 1)]
        if any(over):
            say("error", "stands over the edge of the plate")
        elif not _convex_holds(plane["outline"], points[:, :2]):
            say("error", "stands outside the round of the plate")
        if high[2] > tall + 0.01:
            say("error", f"is {high[2]:.1f} mm high, the printer does {tall:g} mm")
        if low[2] > 0.05:
            say("warning", f"floats {low[2]:.2f} mm above the plate")
        if low[2] < -0.05:
            say("note", f"{-low[2]:.2f} mm of it are below the plate and are not printed")
        row = meshes.facts(store.get(thing["mesh"]))
        if row["open_edges"] or row["odd_edges"]:
            say("warning", f"its surface is not closed ({row['open_edges'] + row['odd_edges']} edges). OrcaSlicer closes small gaps; look at the layers")
        boxes.append((thing, low, high))
    for n, (a, low, high) in enumerate(boxes):
        for b, low2, high2 in boxes[n + 1:]:
            if (low[:2] < high2[:2] - 0.01).all() and (low2[:2] < high[:2] - 0.01).all() and _touch(placed(a, store), placed(b, store)):
                said.append({"level": "error", "text": f"{a.get('name')} and {b.get('name')} stand in each other", "object": a.get("id")})
    return said


def _hull(points: np.ndarray) -> np.ndarray:
    points = np.unique(points.round(4), axis=0)
    if len(points) < 3:
        return points

    def half(rows: Any) -> list[np.ndarray]:
        made: list[np.ndarray] = []
        for p in rows:
            while len(made) > 1 and (made[-1][0] - made[-2][0]) * (p[1] - made[-2][1]) - (made[-1][1] - made[-2][1]) * (p[0] - made[-2][0]) <= 0:
                made.pop()
            made.append(p)
        return made[:-1]
    return np.array(half(points) + half(points[::-1]))


def _convex_holds(outline: list[list[float]], points: np.ndarray) -> bool:
    if len(outline) <= 4:
        return True
    edge = _hull(np.array(outline, dtype=np.float64))
    nxt = np.roll(edge, -1, axis=0)
    hull = _hull(points.astype(np.float64))
    return all((((b - a)[0] * (hull[:, 1] - a[1]) - (b - a)[1] * (hull[:, 0] - a[0])) >= -0.05 * max(1e-9, float(np.hypot(*(b - a))))).all() for a, b in zip(edge, nxt))


def _touch(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether the shadows of two bodies on the plate overlap (their hulls: a body may reach over another without touching it)."""
    p, q = (_hull(x.reshape(-1, 3)[:, :2].astype(np.float64)) for x in (a, b))
    if len(p) < 3 or len(q) < 3:
        return False
    for hull in (p, q):
        edges = np.roll(hull, -1, axis=0) - hull
        for n in np.c_[-edges[:, 1], edges[:, 0]]:
            u, v = p @ n, q @ n
            if u.max() <= v.min() + 1e-6 or v.max() <= u.min() + 1e-6:
                return False
    return True


def arranged(plate: dict[str, Any], store: meshes.Store, gap: float = 5.0) -> list[dict[str, Any]]:
    """New places [{id, at}] side by side around the middle of the plate; what does not fit keeps its place and is marked."""
    machine = profiles.resolve(plate["printer"]["maker"], "machine", plate["printer"]["name"])
    plane = profiles.bed(machine)
    width, depth = plane["size"]
    step = max(1.0, max(width, depth) / 150)
    nx, ny = max(1, int(width / step)), max(1, int(depth / step))
    taken = np.zeros((ny, nx), dtype=bool)
    yy, xx = np.mgrid[0:ny, 0:nx]
    middle = np.hypot((xx + 0.5) * step - width / 2, (yy + 0.5) * step - depth / 2)
    if len(plane["outline"]) > 4:
        taken |= middle + step > min(width, depth) / 2
    rows = []
    for thing in plate.get("objects") or []:
        if not thing.get("off"):
            points = placed(thing, store).reshape(-1, 3)
            rows.append((thing, points.min(0), points.max(0)))
    found = []
    for thing, low, high in sorted(rows, key=lambda r: -float((r[2] - r[1])[:2].prod())):
        w, h = (max(1, math.ceil((high[k] - low[k] + gap) / step)) for k in (0, 1))
        best = None
        if w <= nx + math.ceil(gap / step) and h <= ny + math.ceil(gap / step):
            w, h = min(w, nx), min(h, ny)
            total = np.pad(np.cumsum(np.cumsum(taken, 0), 1), ((1, 0), (1, 0)))
            full = total[h:, w:] - total[:-h, w:] - total[h:, :-w] + total[:-h, :-w]
            free = np.argwhere(full == 0)
            if len(free):
                best = free[np.argmin(np.hypot((free[:, 1] + w / 2) * step - width / 2, (free[:, 0] + h / 2) * step - depth / 2))]
        if best is None:
            found.append({"id": thing.get("id"), "at": list(thing.get("at") or [0, 0, 0]), "no_room": True})
            continue
        j, i = (int(v) for v in best)
        taken[j:j + h, i:i + w] = True
        centre = np.array([plane["low"][0] + (i + w / 2) * step, plane["low"][1] + (j + h / 2) * step])
        at = _three(thing.get("at"))
        at[:2] += centre - (low[:2] + high[:2]) / 2
        found.append({"id": thing.get("id"), "at": [float(v) for v in at]})
    return found


def saved(plate: dict[str, Any], store: meshes.Store) -> bytes:
    """A project that OrcaSlicer opens, and that the Lab opens again as it was: the models are in it as the Lab keeps them."""
    maker = str(plate["printer"]["maker"])
    machine, process = config("machine", maker, plate["printer"]), config("process", maker, plate["process"])
    whole = whole_settings(plate, machine, process, [config("filament", maker, f) for f in plate["filaments"]])
    used = {q["mesh"] for o in plate.get("objects") or [] for q in (o, *(o.get("parts") or []))}
    return pack(plate, store, {"Metadata/project_settings.config": json.dumps(whole).encode(), "Metadata/embeddyn.json": json.dumps({**plate, "schema": SCHEMA}).encode(),
                               **{f"Metadata/embeddyn/{name}.mesh": store.path(name).read_bytes() for name in used}})


def opened(data: bytes, store: meshes.Store) -> dict[str, Any] | None:
    """The Lab's own plate out of a project that the Lab saved, else None."""
    with zipfile.ZipFile(io.BytesIO(data)) as held:
        names = held.namelist()
        if "Metadata/embeddyn.json" not in names:
            return None
        doc = json.loads(held.read("Metadata/embeddyn.json"))
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            return None
        for name in names:
            if name.startswith("Metadata/embeddyn/") and name.endswith(".mesh"):
                store.put(np.frombuffer(held.read(name), dtype="<f4").reshape(-1, 3, 3))
    return doc
