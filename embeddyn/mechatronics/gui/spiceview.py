"""The Lab's analysis view: runs of the circuit on the sheet, their waveforms, and LTspice drawings."""
from __future__ import annotations

import itertools
import re
import threading
from pathlib import Path
from typing import Any

import numpy as np

from ..importer import ltspice, spice_lab
from . import breadboard

KEEP = 6                                                # runs held for looking at


class SpiceView:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.numbers = itertools.count(1)
        self.results: dict[str, spice_lab.Result] = {}
        self.job: spice_lab.Job | None = None

    @staticmethod
    def netlist(body: dict[str, Any], path: Path) -> str:
        original = path.read_text(encoding="utf-8", errors="replace") if path.exists() else None
        text = breadboard.export_netlist(body["board"], original) if body.get("board") else original or ""
        values = body.get("values") or {}
        text = re.sub(r"\{\{\s*([\w.]+)\s*\}\}", lambda m: format(float(values.get(m[1], 0.0)), ".9g"), text)
        return re.sub(r"(?im)^(\s*[vi]\S*\s.*?)\bexternal\b", r"\1", text)

    def run(self, body: dict[str, Any], path: Path) -> dict[str, Any]:
        spread = None
        if body.get("spread"):
            asked = body["spread"]
            spread = spice_lab.Spread(runs=int(asked.get("runs") or 100), percent={k: float(v) for k, v in (asked.get("percent") or {}).items() if v not in ("", None)},
                                      worst=bool(asked.get("worst")), normal=bool(asked.get("normal")), seed=int(asked.get("seed") or 1))
        with self.lock:
            if self.job:
                raise ValueError("An analysis is running already.")
            job = self.job = spice_lab.Job()
        try:
            result = spice_lab.run(self.netlist(body, path), str(body.get("analysis") or ""), str(body.get("directives") or "").splitlines(), folder=path.parent, spread=spread,
                                   timeout=float(body.get("timeout") or 120), job=job)
        finally:
            with self.lock:
                self.job = None
        with self.lock:
            name = f"run{next(self.numbers)}"
            self.results[name] = result
            for old in list(self.results)[:-KEEP]:
                del self.results[old]
        return {"run": name, **result.summary()}

    def progress(self) -> dict[str, Any]:
        job = self.job
        return {"running": bool(job), "done": job.done if job else 0, "total": job.total if job else 0}

    def stop(self) -> dict[str, Any]:
        job = self.job
        if job:
            job.stop()
        return {"stopped": bool(job)}

    def result(self, body: dict[str, Any]) -> spice_lab.Result:
        with self.lock:
            found = self.results.get(str(body.get("run")))
        if not found:
            raise ValueError("This run is no longer held; run the analysis again.")
        return found

    def traces(self, body: dict[str, Any]) -> dict[str, Any]:
        """Curves for the screen: ``{expr: {"curves": [{step, x, y[, phase]}], "figures"}}`` or ``{"error"}``."""
        result = self.result(body)
        steps = [i for i, d in enumerate(result.data) if d is not None and i in set(body.get("steps") or range(len(result.data)))]
        shown = steps if len(steps) <= 200 else steps[::-(-len(steps) // 200)]
        pixels = max(100, min(4000, int(body.get("pixels") or 1000)))
        if len(shown) > 8:
            pixels = min(pixels, 400)
        low, high, fft = body.get("from"), body.get("to"), body.get("fft")
        out: dict[str, Any] = {}
        for text in body.get("expressions") or []:
            curves, figures = [], None
            try:
                for step in shown:
                    if fft:
                        x, y = spice_lab.spectrum(result, text, step, fft.get("window") or "hann", fft.get("from"), fft.get("to"), int(fft.get("points") or 65536))
                        x, y = x[1:], y[1:]
                    else:
                        x, y = result.trace(text, step)
                        y = y if np.iscomplexobj(y) else np.asarray(y, dtype=float)
                    logarithmic = bool(fft) or (result.kind in ("ac", "noise") and len(x) > 1 and x[0] > 0)
                    if figures is None and np.iscomplexobj(y):
                        figures = spice_lab.figures(x, y)
                    if low is not None or high is not None:             # one point more on each side, so lines reach the edge
                        a = max(0, int(np.searchsorted(x, low if low is not None else x[0])) - 1)
                        b = min(len(x), int(np.searchsorted(x, high if high is not None else x[-1], "right")) + 1)
                        x, y = x[a:b], y[a:b]
                    curve: dict[str, Any] = {"step": step}
                    if np.iscomplexobj(y):
                        phase = np.degrees(np.unwrap(np.angle(y)))
                        curve["x"], curve["y"] = _plain(*spice_lab.thin(x, np.abs(y), pixels, logarithmic))
                        curve["px"], curve["phase"] = _plain(*spice_lab.thin(x, phase, pixels, logarithmic))
                    else:
                        curve["x"], curve["y"] = _plain(*spice_lab.thin(x, y, pixels, logarithmic))
                    curves.append(curve)
                out[text] = {"curves": curves, "unit": unit(text, result, bool(fft)), **({"figures": figures} if figures else {})}
            except spice_lab.LabError as error:
                out[text] = {"error": str(error)}
        return {"traces": out, "shown": len(shown), "steps": len(steps)}

    def at(self, body: dict[str, Any]) -> dict[str, Any]:
        """Exact values under a cursor, for every expression and step asked."""
        result, x = self.result(body), float(body["x"])
        out = {}
        for text in body.get("expressions") or []:
            try:
                axis, y = result.trace(text, int(body.get("step") or 0))
                real, imag = float(np.interp(x, axis, np.real(y))), float(np.interp(x, axis, np.imag(y))) if np.iscomplexobj(y) else None
                out[text] = real if imag is None else [real, imag]
            except spice_lab.LabError:
                out[text] = None
        return {"values": out}


def _plain(x: np.ndarray, y: np.ndarray) -> tuple[list[float], list[float | None]]:
    return [float(f"{v:.9g}") for v in x], [float(f"{v:.7g}") if np.isfinite(v) else None for v in y]


def unit(text: str, result: spice_lab.Result, fft: bool = False) -> str:
    """The unit of a plain probe; of an expression only where it is plain what it is."""
    clean = re.sub(r"\s+", "", text)
    one = r"(v|i[xcbedgs]?|p)\([^()]*\)"
    found = re.fullmatch(rf"-?{one}(?:[-+]{one})*", clean, re.I)
    kinds = {m[0].lower() for m in re.findall(r"(?i)\b(v|i|p)[xcbedgs]?\(", clean)}
    if found and len(kinds) == 1:
        base = {"v": "V", "i": "A", "p": "W"}[kinds.pop()]
        return base + "/√Hz" if result.kind == "noise" else base
    if re.fullmatch(rf"-?{one}\*{one}", clean, re.I) and kinds == {"v", "i"}:
        return "W"
    if re.match(r"(?i)(ph)\(", clean):
        return "°"
    return ""


def import_asc(path: Path, target: Path | None) -> dict[str, Any]:
    target = target or path.with_suffix(".cir")
    made = ltspice.netlist(path, target.parent)
    if target.exists():
        raise FileExistsError(f"{target} exists already: choose another name")
    target.write_text(made.text, encoding="utf-8")
    return {"path": str(target), "notes": made.notes, "parts": len(made.places)}
