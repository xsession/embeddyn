"""What the X-ray detector designer of the Lab asks for (static/detectordesign.js): the modules, and a design worked out with its picture."""
from __future__ import annotations

import base64
from typing import Any

from ..imaging import ctbody, deetee, detectors, pictures

OBJECTS = {"suitcase": "a suitcase", "food": "packs of meat with things in them", "accreditation": "the CT accreditation phantom", "chest": "a chest", "water": "a cylinder of water", "inserts": "a cylinder with five tissues"}


def modules() -> dict[str, Any]:
    rows = [{"id": k, "url": deetee.page(k), "start": detectors.start(k), **{key: m.get(key) for key in ("name", "group", "kind", "text", "pitches", "lengths", "range", "lacks", "dual")}} for k, m in deetee.MODULES.items()]
    return {"modules": rows, "lacks": detectors.LACKS, "objects": [{"id": k, "name": v} for k, v in OBJECTS.items() if k in ctbody.KINDS], "read": deetee.READ, "site": deetee.SITE}


def look(ask: dict[str, Any]) -> dict[str, Any]:
    """Facts, checks, where the modules stand, and a picture (`picture`: False leaves it out)."""
    design = dict(ask.get("detector") or {})
    try:
        b = detectors.build(design)
    except detectors.DetectorError as error:
        return {"wrong": str(error)}
    each = b.places.reshape(b.design["across"], b.columns, 2)
    out = {"facts": detectors.facts(b), "checks": detectors.checks(b), "kind": b.kind, "fan": b.fan, "field": b.field, "object": detectors.reach(b.design["body"]), "outline": detectors.outline(b.design["body"]), "design": {k: b.design[k] for k in ("distance", "object")},
           "modules": [[*map(float, one[0]), *map(float, one[-1])] for one in each]}
    if ask.get("picture", True) and b.design["kv"] <= detectors.TOP_KV:
        out["picture"] = "data:image/png;base64," + base64.b64encode(pictures.png(detectors.picture(b, float(ask.get("angle") or 0.0)))).decode()
    return out
