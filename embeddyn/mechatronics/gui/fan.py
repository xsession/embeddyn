"""The Lab's Fan workspace (static/fan.js): blower studies as folders, their fans, runs and search (mechatronics/fans/)."""
from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

from .. import fans
from ..fans import search

_build: dict[str, Any] = {"state": "", "log": []}
_kept: dict[str, tuple[Any, Any]] = {}                       # what was worked out of a study's runs, and for which runs
_lock = threading.Lock()


def build() -> None:
    """Build SolidCraft's fan model and flow solver, in the background."""
    from . import mechanical, provision
    home = mechanical.home()
    with _lock:
        if _build["state"] == "working":
            return
        if home is None and not provision.fetch_submodule("externals/solidcraft"):
            raise ValueError("SolidCraft's source is not here: externals/solidcraft")
        _build.update(state="working", log=[], error="")

    def work() -> None:
        try:
            if home is None:
                provision.run("fan", "SolidCraft", provision.fetch_submodule("externals/solidcraft"), _build["log"])
            at = mechanical.home()
            cargo = provision.cargo_build(at, ["solidcraft-multiphysics"])
            if at is None or not cargo:
                raise ValueError("Rust's cargo is needed to build the fan model: https://rustup.rs")
            program, steps = cargo[0].command[0], []
            if fans.tool() is None:
                steps.append(provision.Step("build the fan model", (program, "build", "--release", "--locked", "-p", "solidcraft-multiphysics", "--bin", "blower-tool", "--target-dir", "target-gpu"), at))
            if fans.solver() is None:
                steps.append(provision.Step("build the flow solver", (program, *mechanical.BUILD_SOLVER.split()[1:]), at))
            provision.run("fan", "Fan model", steps, _build["log"])
            _build["state"] = "done"
        except Exception as error:                               # noqa: BLE001  (the page shows it)
            _build.update(state="failed", error=str(error) or type(error).__name__)
    threading.Thread(target=work, name="fan-build", daemon=True).start()


def cards() -> list[str]:
    program = fans.solver()
    try:
        found = json.loads(subprocess.run([program or "", "cards", "--json"], capture_output=True, text=True, timeout=30, check=False).stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    return [c["name"] for c in found if c.get("kind") != "processor"]


def results(path: Path) -> dict[str, Any]:
    """The runs that are finished and what they say. Kept, as reading them all takes a while."""
    doc = fans.load(path)
    done = sorted(p.parent.name for p in (path / "runs").glob("*/manifest.json"))
    key = json.dumps([done, doc["fans"], doc["search"], doc["run"]])
    kept = _kept.get(str(path))
    if kept and kept[0] == key:
        return kept[1]
    found = fans.rows(path)
    out = {"compare": fans.compare(doc, found), "rows": found, "effects": search.effects(doc, found) if len(found) >= 3 else []}
    for one in out["compare"]["fans"].values():
        one["cost"] = search.cost(one, doc["search"])
    _kept[str(path)] = (key, out)
    return out


def shown(path: Path) -> dict[str, Any]:
    doc = fans.load(path)
    return {"study": {**doc, "usual": search.default_vary(doc["fans"][0]["design"]), "fans": [{**f, "fixed": fans.cased(path, f["id"])} for f in doc["fans"]]}, "progress": fans.progress(path, doc), "path": str(path)}


def _design(given: Any) -> dict[str, Any]:
    if not isinstance(given, dict):
        raise ValueError("give the fan's measures")
    return given


def _changed(path: Path, body: dict[str, Any]) -> str:
    """Change a fan's measures. One that has a run stays as it is, and the change becomes a new fan."""
    changes = {k: v for k, v in _design(body.get("changes")).items() if k in fans.FIELDS}
    with fans.changing(path) as doc:
        old = fans.fan(doc, str(body["fan"]))
        design = {**old["design"], **changes}
        look = fans.ask(do="look", design=design)
        if look["problem"]:
            raise ValueError(look["problem"])
        if not fans.cased(path, old["id"]) and not any(q["fan"] == old["id"] for q in doc["queue"]):
            old["design"] = look["design"]
            return str(old["id"])
        name = " and ".join(fans.FIELDS[k][1] + (f" {v:g}" if isinstance(v, (int, float)) else f" {v}") for k, v in changes.items())
        key = fans.new_id(doc, name)
        doc["fans"].append({"id": key, "name": name if old["id"] == doc["fans"][0]["id"] else f"{old['name']}, {name[0].lower()}{name[1:]}", "basis": f"Changed by hand from {old['name']}.", "design": look["design"], "by": "hand"})
        return key


def _search(doc: dict[str, Any], given: Any) -> None:
    plan, known = doc["search"], search.default_vary(doc["fans"][0]["design"])
    given = _design(given)
    if "on" in given:
        plan["on"] = bool(given["on"])
    if "runs" in given:
        plan["runs"] = max(1, min(200, int(given["runs"])))
    if given.get("goal") in ("user", "mean"):
        plan["goal"] = given["goal"]
    for key, low, high in (("least_flow", 0.5, 1.2), ("most_power", 0.8, 3.0)):
        if key in given:
            plan[key] = min(high, max(low, float(given[key])))
    if "vary" in given:
        vary = {k: [float(v[0]), float(v[1])] for k, v in _design(given["vary"]).items() if k in known}
        if any(b < a for a, b in vary.values()) or not vary:
            raise ValueError("each range goes from its lowest to its highest value, and there must be one")
        plan["vary"] = vary


def do(body: dict[str, Any]) -> dict[str, Any]:
    what = body.get("do")
    if what == "list":
        ready = bool(fans.tool() and fans.solver())
        return {"studies": fans.names(), "folder": str(fans.folder()), "ready": ready, "build": {**_build, "log": _build["log"][-6:]}, "cards": cards() if fans.solver() else [],
                "fields": {k: dict(zip(("group", "label", "unit", "step", "hint", "basis"), v)) for k, v in fans.FIELDS.items()}, "groups": fans.GROUPS, "least_cells": fans.LEAST_CELLS,
                "starts": {k: v[0] for k, v in fans.STARTS.items()}, "documented": [fans.DOCUMENTED, fans.MAKER, fans.ASSUMED]}
    if what == "build":
        build()
        return {}
    if what == "create":
        start = fans.STARTS.get(str(body.get("start")))
        if start is None:
            raise ValueError("begin from one of the fans that are offered")
        return shown(fans.create(str(body.get("name")), start[1]))
    if what == "look":
        return fans.ask(do="look", design=_design(body.get("design")), run=body.get("run") or {}, outline=bool(body.get("outline")), mesh=bool(body.get("mesh")))
    path = fans.path_of(body.get("name"))
    if what == "open":
        return shown(path)
    if what == "status":
        return {"progress": fans.progress(path), "fans": len(fans.load(path)["fans"])}
    if what == "results":
        return results(path)
    if what == "change":
        return {"fan": _changed(path, body), **shown(path)}
    if what == "singles":                                        # every quietening change by itself
        with fans.changing(path) as doc:
            have = {f["id"] for f in doc["fans"]}
            for v in fans.ask(do="start", design=doc["fans"][0]["design"])["variants"]:
                if v["id"] not in have:
                    doc["fans"].append({**v, "by": "ready"})
        return shown(path)
    if what == "rename":
        with fans.changing(path) as doc:
            fans.fan(doc, str(body["fan"]))["name"] = str(body.get("title") or "").strip()[:80] or str(body["fan"])
        return shown(path)
    if what == "remove":
        key = str(body["fan"])
        with fans.changing(path) as doc:
            if doc["fans"][0]["id"] == key:
                raise ValueError("the first fan stays: the others are held against it")
            if fans.cased(path, key):
                raise ValueError("the fan has runs and stays")
            fans.fan(doc, key)
            doc["fans"] = [f for f in doc["fans"] if f["id"] != key]
            doc["queue"] = [q for q in doc["queue"] if q["fan"] != key]
            fans.sync(path, doc)
        return shown(path)
    if what in ("queue", "unqueue"):
        keys = [str(k) for k in body.get("fans") or []]
        with fans.changing(path) as doc:
            if what == "queue":
                for k in keys:
                    fans.queue(doc, k, str(body.get("kind") or "noise"), fin_loss=body.get("fin_loss"), rpm=body.get("rpm"), blockage=body.get("blockage"))
            else:                                                # only what has not begun
                begun = {r["name"] for r in fans.progress(path)["runs"] if r["state"] != "waits"}
                names = {r["name"]: q for r, q in zip(fans.sync(path, doc), doc["queue"])}
                doc["queue"] = [q for n, q in names.items() if q["fan"] not in keys or n in begun]
            fans.sync(path, doc)
        return shown(path)
    if what == "retry":
        for f in (path / "runs").glob("*.failed"):
            f.unlink()
        return shown(path)
    if what == "settings":
        with fans.changing(path) as doc:
            if "card" in body:
                doc["card"] = str(body["card"] or "")
            if "search" in body:
                _search(doc, body["search"])
            if "run" in body:
                if any((path / "runs").glob("*_noise")):
                    raise ValueError("there are runs already, and runs that differ in this cannot be compared: begin a new study")
                new = {**doc["run"], **{k: float(v) for k, v in _design(body["run"]).items() if k in fans.RUN}}
                base = doc["fans"][0]["id"]
                doc["run"] = new
                with tempfile.TemporaryDirectory() as trial:              # the solver's own word on whether it is a case
                    fans.sync(Path(trial), {**doc, "queue": [{"fan": base, "kind": "noise"}]})
        return shown(path)
    if what == "start":
        with fans.changing(path) as doc:
            if not doc["queue"] and not doc["search"]["on"]:
                raise ValueError("nothing is waiting: queue a fan, or turn the search on")
            fans.sync(path, doc)
        fans.start(path)
        return shown(path)
    if what == "stop":
        fans.stop(path)
        until = time.monotonic() + 5.0
        while fans.working(path) and time.monotonic() < until:
            time.sleep(0.1)
        return shown(path)
    if what == "export":
        key = str(body["fan"])
        out = path / "export"
        out.mkdir(exist_ok=True)
        stl, script = out / f"{key}.stl", out / f"{key}.solidcraft.json"
        fans.ask(do="export", design=fans.fan(fans.load(path), key)["design"], stl=str(stl), script=str(script))
        return {"stl": str(stl), "script": str(script)}
    if what == "report":
        out = path / "report.html"
        fans.ask(do="report", folder=str(path), out=str(out))
        return {"text": out.read_text(encoding="utf-8"), "path": str(out)}
    if what == "laptop":                                         # into the file of a cooling system (mechatronics/cooling.py)
        entry, key = fans.laptop_fan(path, str(body["fan"])), str(body["fan"])
        to = Path(str(body.get("file") or "")).expanduser()
        if not to.is_absolute() or to.suffix != ".json" or not to.is_file():
            raise ValueError("give the cooling system's file, laptop.json, with its whole path")
        doc = json.loads(to.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or not isinstance(doc.get("fans"), dict) or "left" not in doc:
            raise ValueError(f"{to.name} describes no cooling system")
        doc["fans"][key] = entry
        doc.update(left=key, right=key)
        fans.write(to, doc)
        return {"file": str(to), "entry": entry}
    raise ValueError(f"unknown: {what!r}")
