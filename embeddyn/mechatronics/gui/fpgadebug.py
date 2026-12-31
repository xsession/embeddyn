"""The FPGA debug workspace (static/fpgadebug.js): the design in an emulated FPGA, held at a clock edge while the whole run waits.

``POST /api/fpgadebug``: ``{do: parts, graph}`` lists the parts of a project that have an FPGA. A run is started for the debugger with
``POST /api/run {graph, debug: <part>, debug_model: rtl | netlist | image}``; everything else is about such a run: ``{do: look | <an action>, session, ...}``. An action
answers with what ``look`` says afterwards.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import fpga
from ..fpga.debug import WHY, number, vcd
from ..fpga.gdb import commands, vscode
from ..fpga.processor import NAMES

SHOWN = 24                  # watched signals at most
RECORD = 2000               # clocks of their record
MODELS = {"rtl": ("HDL", ""), "netlist": ("Netlist", "What synthesis made of the HDL. Signals that it needed no more are gone, and the design runs far slower."),
          "image": ("Bitstream", "The logic read back from the configuration image: its pins have names, the rest are logic cells.")}


def parts(graph: dict[str, Any]) -> dict[str, Any]:
    root, found = Path(graph.get("root") or ".").expanduser(), []
    for node in graph.get("nodes") or []:
        options = (node.get("spec") or {}).get("options") or {}
        slot = options.get("fpga") or {}
        if node.get("kind") != "instance" or options.get("backend") != "renode" or not slot.get("design"):
            continue
        path = Path(str(slot["design"])).expanduser()
        row = {"id": node["id"], "label": node.get("label") or node["id"], "design": path.stem, "part": "", "model": "", "models": [], "note": ""}
        try:
            design = fpga.load(path if path.is_absolute() else root / path)
            row.update(design=design.name, part=design.part, model=str(slot.get("model") or design.model))
            row["models"] = [{"id": m, "title": MODELS[m][0], "note": MODELS[m][1]} for m in fpga.debug_models(design)]
        except fpga.FpgaError as error:
            row["note"] = str(error)
        found.append(row)
    return {"parts": found}


def do(lab: Any, body: dict[str, Any]) -> dict[str, Any]:
    what = str(body.get("do") or "")
    if what == "parts":
        return parts(body["graph"])
    session = lab.session(str(body.get("session") or ""))
    at = session.fpga()
    if at is None or session.finished:
        if what != "look":
            raise ValueError("the run has ended" if session.finished else "the run is still starting")
        return {"ready": False, "status": session.status, "error": session.error}
    if what == "source":
        program = _program(at)
        n = int(body["file"])
        return {"name": program.files[n]["name"], "path": program.files[n]["path"], "text": program.text(n), "code": program.code_lines(n)}
    if what == "hdl":
        path = at.design.sources[int(body["file"])]
        return {"name": path.name, "path": str(path), "text": path.read_text(encoding="utf-8", errors="replace")}
    if what == "vcd":
        return {"text": vcd(at.debugger.wave(), at.clock_hz), "name": f"{at.design.name}.vcd"}
    if what == "gdb":
        port = at.gdb(int(body.get("port") or 0))
        elf = at.processor.program.path.resolve() if at.processor.program else Path("program.elf")
        return {"port": port, "command": commands(str(elf), port), "vscode": vscode(str(elf), port)}
    if what == "pause":                                  # not behind a step that still runs
        _pause(at)
    elif what != "look":
        with at.lock:
            _act(at, what, body)
    return look(session, at, body)


def _pause(at: Any) -> None:
    if at.processor:
        at.processor.pause()
    else:
        at.debugger.pause()


def _program(at: Any) -> Any:
    if at.processor is None or at.processor.program is None:
        raise ValueError("no program is open")
    return at.processor.program


def _act(at: Any, what: str, body: dict[str, Any]) -> None:
    d, p = at.debugger, at.processor
    if what in ("step", "line", "over", "out", "stop-add", "stop-remove", "open", "load", "restart") and p is None:
        raise ValueError(at.note or "the debugger knows no processor in this design")
    if what == "run":
        d.run()
    elif what == "clocks":
        d.clocks(int(body.get("count") or 1), 3)
    elif what in ("step", "line", "over", "out"):
        if not d.status()["stopped"]:
            raise ValueError("the design runs: pause it first")
        {"step": lambda: p.step(3), "line": lambda: p.line(False, 3), "over": lambda: p.line(True, 3), "out": lambda: p.out(3)}[what]()
    elif what == "reset":
        if p:
            p.reset()
        else:
            d.reset()
    elif what == "stop-add":
        p.add_stop(str(body.get("where") or ""), body.get("file"), body.get("line"))
    elif what == "stop-remove":
        p.remove_stop(int(body["id"]))
    elif what == "break-add":
        d.add_break(str(body.get("text") or ""))
    elif what == "break-remove":
        d.remove_break(int(body["id"]))
    elif what == "watch":
        names = [str(n) for n in body.get("names") or []]
        if len(names) > SHOWN:
            raise ValueError(f"at most {SHOWN} signals")
        d.read(*names)                                   # each of them is there
        narrow = [n for n in names if _bits(d, n) <= 64]
        d.capture(narrow, RECORD)
        at.watched = names
    elif what == "look-at":
        at.look_at(str(body.get("clock") or ""))
        d.capture([n for n in at.watched or [] if _bits(d, n) <= 64], RECORD)
    elif what == "write":
        d.write(str(body["name"]), number(str(body["value"])))
    elif what in ("open", "load"):
        path = str(body.get("path") or "")
        if what == "load":
            p.load(path or None)
        else:
            p.open(path)
        at.note, at.differs = "", p.differs()
    else:
        raise ValueError(f"unknown action {what!r}")


def _bits(debugger: Any, name: str) -> int:
    return debugger.by_name.get(name, debugger.by_name.get(name.rpartition("[")[0], {"bits": 1}))["bits"]


def look(session: Any, at: Any, body: dict[str, Any]) -> dict[str, Any]:
    d, p = at.debugger, at.processor
    status = d.status()
    watched = at.watched or []
    values = d.read(*watched)
    out: dict[str, Any] = {"ready": True, "status": session.status, **status, "clock_hz": at.clock_hz, "at_clock": at.clock, "note": at.note,
                           "why_text": WHY.get(status.get("why", ""), ""), "breaks": list(d.breaks.values()),
                           "watched": [{"name": n, "bits": _bits(d, n), "value": f"{v:x}"} for n, v in zip(watched, values)],
                           "gdb": {"port": at.server.port, "connected": at.server.connected} if at.server else None}
    if body.get("about"):
        out["about"] = {**at.told(), "hdl": [path.name for path in at.design.sources]}
    if status["stopped"]:
        wave = d.wave()
        out["wave"] = {**wave, "signals": [{**s, "changes": [[at_, f"{v:x}"] for at_, v in s["changes"]]} for s in wave["signals"]]}
    if p:
        program = p.program
        out["processor"] = {"stops": list(p.stops.values()), "differs": at.differs,
                            "program": {"path": str(program.path), "name": program.path.name, "files": program.files, "functions": [f[2] for f in program.functions]} if program else None}
        if status["stopped"]:
            values = p.registers()
            out["processor"].update(registers=[[n, f"{v:08x}"] for n, v in zip((*NAMES, "pc"), values)], stack=p.stack())
            if body.get("memory"):
                try:
                    start = number(str(body["memory"])) & ~15
                    out["processor"]["memory"] = {"address": start, "data": p.read(start, min(256, max(16, int(body.get("bytes") or 128)))).hex()}
                except fpga.FpgaError as error:
                    out["processor"]["memory"] = {"error": str(error)}
    return out
