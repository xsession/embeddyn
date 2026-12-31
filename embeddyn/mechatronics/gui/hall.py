"""The Lab's Hall workspace (static/hall.js): halls as files, and their estimates, worked out in the background (mechatronics/hall/).

A hall is ``<name>.hall.yaml`` in ``$EMBEDDYN_HALLS_DIR``, else ``~/.local/share/embeddyn/halls``. Programs in it are paths, relative to that folder."""
from __future__ import annotations

import csv
import io
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import yaml

from .. import cutheat
from ..hall import plan as plans, ready, study

_jobs: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def folder() -> Path:
    given = os.environ.get("EMBEDDYN_HALLS_DIR")
    return Path(given) if given else Path.home() / ".local" / "share" / "embeddyn" / "halls"


def path_of(name: Any) -> Path:
    text = str(name or "").strip()
    if not re.fullmatch(r"[^\W_][\w .+-]{0,79}", text):
        raise ValueError("a hall needs a name of letters, digits, spaces and . + - _")
    return folder() / f"{text}.hall.yaml"


def names() -> list[str]:
    here = folder()
    return sorted((p.name.removesuffix(".hall.yaml") for p in here.glob("*.hall.yaml")), key=str.casefold) if here.is_dir() else []


def read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise LookupError(f"there is no hall {path.name.removesuffix('.hall.yaml')!r}")
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise ValueError(f"{path.name} is no hall")
    return doc


def _start(body: dict[str, Any]) -> dict[str, Any]:
    doc = body.get("hall")
    plans.written_out(doc)                                              # what is wrong is said at once
    with _lock:
        if any(j["state"] == "working" for j in _jobs.values()):
            raise ValueError("another hall is being worked out: wait for it, or stop it")
        for old in [k for k, j in _jobs.items()][:-3]:
            _jobs.pop(old)
        name = uuid.uuid4().hex[:12]
        job = _jobs[name] = {"id": name, "state": "working", "what": "reading the hall", "share": 0.0, "stop": False, "began": time.time()}

    def said(what: str, share: float) -> None:
        if job["stop"]:
            raise InterruptedError
        job.update(what=what, share=round(float(share), 3))

    def work() -> None:
        try:
            job["result"] = study.study(doc, folder(), said, compare=body.get("compare") is not False)
            job["state"] = "done"
        except InterruptedError:
            job["state"] = "stopped"
        except Exception as error:                                       # noqa: BLE001  (the page shows it)
            job.update(state="failed", error=str(error) or type(error).__name__)
        job["took"] = round(time.time() - job["began"], 1)
    threading.Thread(target=work, name=f"hall-{name}", daemon=True).start()
    return {"id": name}


def table(result: dict[str, Any]) -> str:
    """The estimate as CSV: machines, tools, orders and changes, one under the other."""
    out = io.StringIO()
    sheet, runs = csv.writer(out), result["runs"]
    sheet.writerow(["hall", result["plan"]["name"]])
    sheet.writerow(["ready after, days", "one in ten runs is faster", "middle", "one in ten runs is slower"])
    sheet.writerow(["", *(round(runs["days"][k], 3) for k in ("low", "middle", "high"))])
    sheet.writerow([])
    sheet.writerow(["machine", "count", "working h", *(f"{k} %" for k in study.STATES), "lots waiting", "failures"])
    for m in runs["machines"]:
        sheet.writerow([m["title"], m["count"], round(m["works_h"], 2), *(round(100 * m["states"][k], 2) for k in study.STATES), round(m["line"], 2), round(m["failed"], 2)])
    sheet.writerow([])
    sheet.writerow(["tool", "used (mean)", "low", "high", "worn out by the cutting alone", "broken", "cost"])
    for t in runs["tools"]:
        sheet.writerow([t["name"], *(round(t["used"][k], 2) for k in ("mean", "low", "high")), round(t["worn"], 2), round(t["broke"], 2), round(t["cost"], 2)])
    sheet.writerow([])
    sheet.writerow(["people", "count", "at work %", "hours", "cost", "walked km", "absent %", "set-ups done twice", "loads lost"])
    for p in runs["people"]:
        own = p["human"]
        sheet.writerow([p["name"], p["count"], round(100 * p["busy"], 1), round(p["hours"], 1), round(p["cost"], 2), *([round(own["km"], 2), round(100 * own["absent"], 1), round(own["errors"], 2), round(own["slips"], 2)] if own else [""] * 4)])
    sheet.writerow([])
    sheet.writerow(["order", "ordered", "good", "ready, days (middle)", "ready, days (high)", "due, day", "in time %"])
    for p in runs["products"]:
        sheet.writerow([p["title"], p["pieces"], round(p["good"], 1), *(round(p["days"][k], 3) if p["days"] else "" for k in ("middle", "high")), p["due"] or "", "" if p["in_time"] is None else round(100 * p["in_time"], 1)])
    if result["changes"]:
        sheet.writerow([])
        sheet.writerow(["change", "ready, days", "sooner, days (mean)", "more than chance", "tools", "tool cost", "broken tools", "scrap"])
        for c in result["changes"]:
            sheet.writerow([c["what"], round(c["days"], 3), round(c["sooner"], 3) if "sooner" in c else "", {True: "yes", False: "no"}.get(c.get("sure"), ""), *(round(c[k], 3) for k in ("tools", "cost", "broke", "scrap"))])
    return out.getvalue()


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "list":
        return {"halls": names(), "folder": str(folder()), "kinds": plans.KINDS, "rules": plans.RULES, "materials": {k: m["title"] for k, m in cutheat.MATERIALS.items()}, "coolants": list(cutheat.FLUIDS), "days": list(plans.DAYS),
                "usual": {"machines": plans.MACHINE, "programs": plans.PROGRAM, "tools": plans.TOOL, "products": plans.PRODUCT, "step": plans.STEP, "people": plans.GROUP, "carts": plans.CARTS, "cranes": plans.CRANES}, "ready": {k: v[0] for k, v in ready.READY.items()}}
    if what == "ready":
        return {"hall": ready.of(body.get("which"))}
    if what == "open":
        return {"hall": read(path_of(body.get("name")))}
    if what == "save":
        doc, path = body.get("hall"), path_of(body.get("name"))
        if not isinstance(doc, dict):
            raise ValueError("there is no hall to save")
        if path.exists() and not body.get("over"):
            return {"exists": True}
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}")
        part.write_text(yaml.safe_dump({"schema": "embeddyn.hall/1", **doc}, sort_keys=False, allow_unicode=True), encoding="utf-8")
        part.replace(path)
        return {"saved": str(path)}
    if what == "check":
        plans.written_out(body.get("hall"))
        return {}
    if what == "start":
        return _start(body)
    job = _jobs.get(str(body.get("id")))
    if job is None:
        raise LookupError("there is no such estimate any more")
    if what == "status":
        return {k: v for k, v in job.items() if k not in ("stop",)}
    if what == "stop":
        job["stop"] = True
        return {}
    if what == "csv":
        if "result" not in job:
            raise ValueError("the estimate is not ready")
        return {"text": table(job["result"])}
    raise ValueError(f"unknown: {what!r}")
