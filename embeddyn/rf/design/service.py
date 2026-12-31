"""What the Lab, the command line and scripts call: one function for each kind of work, with plain dictionaries in and out."""
from __future__ import annotations

import base64
import math
import re
from typing import Any, Mapping

import numpy as np

from . import amplifier, antennas, beamdesign, fabrication, layout, library, lines, nonlinear, ownantenna, section, synth, system, tune
from . import envelope as slow
from .circuit import PARTS, Circuit, DesignError, measure, touchstone
from .units import engineering, value


def plain(x: Any) -> Any:
    """Numbers JSON can carry: no NumPy types, and nothing for NaN and infinity."""
    if isinstance(x, Mapping):
        return {str(k): plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, np.ndarray):
        return plain(x.tolist())
    if isinstance(x, (np.floating, float)):
        return float(x) if math.isfinite(x) else None
    if isinstance(x, (np.integer, np.bool_)):
        return x.item()
    return x


def _get(args: Mapping[str, Any], key: str, default: Any = None) -> float:
    raw = args.get(key)
    if raw in (None, ""):
        if default is None:
            raise DesignError(f"{key} is missing")
        raw = default
    try:
        return value(raw)
    except ValueError as error:
        raise DesignError(f"{key}: {error}") from error


def _impedance(text: Any) -> complex:
    """``25-j10``, ``25-10j``, ``50``."""
    s = str(text).replace(" ", "").replace("Ω", "").replace("i", "j")
    s = re.sub(r"([-+]?)j(\d+\.?\d*)", lambda m: f"{m[1]}{m[2]}j", s)
    try:
        return complex(s)
    except ValueError as error:
        raise DesignError(f"{text!r} is not an impedance: write 25-j10") from error


def simulate(design: Mapping[str, Any], f: float | None = None) -> dict[str, Any]:
    """S-parameters and all that follows from them over the sweep; the circles at ``f``."""
    c = Circuit(design)
    r = c.solve(c.sweep())
    out: dict[str, Any] = {"f": r.f, "ports": r.ports, "z": r.z, "s": {f"s{i + 1}{j + 1}": [r.s[:, i, j].real, r.s[:, i, j].imag] for i in range(r.ports) for j in range(r.ports)}}
    if r.ports == 2:
        out["delay_ns"] = measure(r, "gd21_ns")
        table = r.two_port()
        out |= {"k": np.clip(table["k"], -10, 1e3), "mu": table["mu"], "gmax_db": table["gmax_db"], "stability": amplifier.stability_factor_everywhere(r)}
        noise = r.noise()
        if noise:
            out |= {"nf_db": noise["nf_db"], "fmin_db": noise["fmin_db"]}
        here = f if f else float(r.f[len(r.f) // 2])
        out["circles"] = amplifier.circles(r, here)
    if c.nonlinear:
        op = c.operating_point()
        out["bias"] = {k: op[k] for k in ("devices", "nodes", "supply")}
        out["bias"]["nodes"] = {k: v for k, v in op["nodes"].items() if "#" not in k}
    out["goals"] = tune.check(design)
    out["values"] = c.variables
    out["warnings"] = [*c.warnings, *_loose(c)]
    return plain(out)


def _loose(c: Circuit) -> list[str]:
    floating = [n for n in c.nodes if sum(n in p["nodes"] for p in c.parts) == 1 and c.index[n] not in [i for i, _ in c.ports]
                and next(p["type"] for p in c.parts if n in p["nodes"]) not in ("CLIN", "MCLIN", "SNP")]
    return [f"Node {n} has one part only: is something not connected?" for n in floating[:5]]


def _filter(a: Mapping[str, Any]) -> dict[str, Any]:
    kind, shape = str(a.get("kind") or "lumped"), str(a.get("shape") or "chebyshev")
    f1, f2, z0 = _get(a, "f1"), _get(a, "f2", 0), _get(a, "z0", 50)
    ripple, stop = _get(a, "ripple", 0.1), _get(a, "stop", 40)
    band = str(a.get("band") or "lowpass")
    if a.get("order") in (None, "", 0, "0"):
        stop_f = _get(a, "stop_f")
        if band in ("bandpass", "bandstop"):
            f0 = math.sqrt(f1 * f2)
            ratio = abs(stop_f / f0 - f0 / stop_f) * f0 / (f2 - f1)
            ratio = ratio if band == "bandpass" else 1 / max(ratio, 1e-9)
        else:
            ratio = stop_f / f1 if band == "lowpass" else f1 / stop_f
        n = synth.order_for(shape, ripple, stop, ratio)
        if shape == "chebyshev" and n % 2 == 0 and kind in ("lumped", "stepped") and n < 15:
            n += 1                                                                          # an even one would need another load
    else:
        n = int(_get(a, "order"))
    sub = Circuit({"substrate": a.get("substrate") or {}, "parts": []}).substrate
    if kind == "lumped":
        out = synth.lumped_filter(band, shape, n, f1, f2, z0, ripple, stop, str(a.get("first") or "shunt"), _get(a, "ql", 0), _get(a, "qc", 0))
        if a.get("series"):
            out["parts"] = synth.to_series(out["parts"], str(a["series"]))
            out["notes"].append(f"Values from the {a['series']} series.")
    elif kind == "stepped":
        out = synth.stepped_lowpass(shape, n, f1, sub, z0, ripple, _get(a, "low", 20), _get(a, "high", 110))
    elif kind == "coupled":
        out = synth.coupled_bandpass(shape, n, f1, f2, sub if a.get("microstrip") else None, z0, ripple)
    elif kind == "stubs":
        out = synth.stub_bandpass(shape, n, f1, f2, z0, ripple)
        if a.get("microstrip"):
            out["parts"] = synth.to_microstrip(out["parts"], sub)
    else:
        raise DesignError("a filter is lumped, stepped, coupled or stubs")
    return {**out, "order": n}


def _line(a: Mapping[str, Any]) -> dict[str, Any]:
    """The line calculator: from sizes to impedance, or from the impedance to the width; and the length for an angle."""
    kind, f = str(a.get("kind") or "microstrip"), _get(a, "f", "1G")
    sub = Circuit({"substrate": a.get("substrate") or {}, "parts": []}).substrate
    if f <= 0:
        raise DesignError("the frequency must be above 0")
    gap = _get(a, "gap", "0.2mm")
    if kind == "waveguide":
        return plain(lines.waveguide(_get(a, "w"), _get(a, "b"), f, _get(a, "er", 1)))
    if kind == "coupled":
        if a.get("ze") not in (None, "") and a.get("zo") not in (None, ""):
            w, gap = lines.coupled_for(_get(a, "ze"), _get(a, "zo"), sub, f)
        else:
            w = _get(a, "w")
        even, odd = lines.coupled_microstrip(w, gap, sub, f)
        ze, zo = float(even.z0[0]), float(odd.z0[0])
        return plain({"w": w, "gap": gap, "ze": ze, "zo": zo, "zdiff": 2 * zo, "zcommon": ze / 2, "coupling_db": 20 * math.log10((ze - zo) / (ze + zo)), "eeff": float((even.eeff[0] + odd.eeff[0]) / 2),
                      "quarter": lines.C0 / (4 * f * math.sqrt(float((even.eeff[0] + odd.eeff[0]) / 2)))})
    if kind == "coax":
        w, line = _get(a, "w"), lines.coax(_get(a, "w"), _get(a, "b"), sub.er, f, sub.tand)
    else:
        w = _get(a, "w") if a.get("z") in (None, "") else lines.width_for(_get(a, "z"), kind, sub, f, gap)
        line = {"microstrip": lambda: lines.microstrip(w, sub, f), "stripline": lambda: lines.stripline(w, sub, f), "cpwg": lambda: lines.coplanar(w, gap, sub, f),
                "cpw": lambda: lines.coplanar(w, gap, sub, f, ground=False)}.get(kind, lambda: None)()
        if line is None:
            raise DesignError(f"there is no line {kind!r}")
    e = float(line.eeff[0])
    wave = lines.C0 / (f * math.sqrt(e))
    return plain({"w": w, "gap": gap if kind.startswith("cpw") else None, "z": float(line.z0[0]), "eeff": e, "loss_db_per_m": float(line.alpha[0]) * lines.NEPER, "wavelength": wave, "quarter": wave / 4,
                  "length": wave * _get(a, "deg", 90) / 360, "delay_ps_per_mm": 1e9 * math.sqrt(e) / lines.C0})


def _match(a: Mapping[str, Any]) -> dict[str, Any]:
    f, z0 = _get(a, "f"), _get(a, "z0", 50)
    zs, zl = _impedance(a.get("zs") or "50"), _impedance(a.get("zl"))
    found = synth.match(zs, zl, f, z0, _get(a, "q", 0))
    if not found:
        raise DesignError("no network of these kinds matches them")
    series = a.get("series")
    fs = f * np.linspace(0.5, 1.5, 101)
    for m in found:
        if series:
            m["parts"] = synth.to_series(m["parts"], str(series))
        z = synth._input(m["parts"], zl, fs)
        g = np.abs((z - np.conj(zs)) / (z + zs))
        m["curve"] = 20 * np.log10(np.maximum(g, 1e-6))
        m["return_loss_db"] = -float(m["curve"][50])
        m["values"] = ", ".join(f"{p['id']} {p.get('l') or p.get('c') or p.get('r') or str(p.get('z')) + ' Ω ' + str(p.get('deg')) + '°'}" for p in m["parts"])
    return plain({"networks": found, "f": fs})


def _ports(c: Circuit, a: Mapping[str, Any]) -> tuple[int, int]:
    return int(_get(a, "source", 1)) - 1, int(_get(a, "load", 2)) - 1


def _power(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    c = Circuit(design)
    src, load = _ports(c, a)
    low, high, step = _get(a, "from", -30), _get(a, "to", 10), _get(a, "step", 1)
    if step <= 0 or high < low or (high - low) / step > 199:
        raise DesignError("the power goes up in at most 200 steps")
    f = _get(a, "f")
    out = nonlinear.power_sweep(c, f, list(np.arange(low, high + step / 2, step)), int(_get(a, "order", 7)), src, load)
    waves = out.pop("waves")
    names = [n for n in (c.nodes[c.ports[load][0]], *(p["nodes"][0] for p in c.nonlinear)) if n in c.index]
    out["waves"] = {n: waves.wave(n) for n in dict.fromkeys(names)}
    out["spectrum"] = waves.spectrum(load)
    if a.get("tones"):
        spacing = _get(a, "spacing", "1M")
        level = _get(a, "tone_dbm", low)
        out["two_tone"] = nonlinear.two_tone(c, f, f + spacing, level, int(_get(a, "order2", 5)), src, load)
    return plain(out | {"warnings": c.warnings})


def _load_pull(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    c = Circuit(design)
    src, load = _ports(c, a)
    harmonics = {n: _impedance(a[k]) for n, k in ((2, "z2"), (3, "z3")) if a.get(k) not in (None, "")}
    if any(z.real < 0 for z in harmonics.values()):
        raise DesignError("a harmonic termination has no negative resistance")
    harmonics = {n: z if abs(z) > 1e-3 else 1e-3 + 0j for n, z in harmonics.items()}
    return plain(nonlinear.load_pull(c, _get(a, "f"), _get(a, "pin", 0), int(_get(a, "order", 5)), src, load, int(_get(a, "rings", 13)), _get(a, "radius", 0.9), harmonics, str(a.get("side") or "load")) | {"warnings": c.warnings})


def _mixer(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    ports = tuple(int(_get(a, k, d)) - 1 for k, d in (("lo_port", 1), ("rf_port", 2), ("if_port", 3)))
    return plain(nonlinear.mixer(Circuit(design), _get(a, "lo"), _get(a, "rf"), _get(a, "lo_dbm", 7), _get(a, "rf_dbm", -30), int(_get(a, "order", 7)), ports))


def _modulated(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    curve = None
    if a.get("circuit"):                                                                    # the amplifier is the design itself
        c = Circuit(design)
        src, load = _ports(c, a)
        pin = _get(a, "pin", -10)
        curve = nonlinear.power_sweep(c, _get(a, "f"), list(np.arange(pin - 24, pin + 12.1, 1.5)), 7, src, load)["rows"]
    return plain(system.modulated(a, curve))


def _export(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    c, name = Circuit(design), str(design.get("id") or design.get("name") or "rf_design")
    base, kind = layout._safe(name), str(a.get("format"))
    if kind == "touchstone":
        r = c.solve(c.sweep(), noise=False)
        return {"file": f"{base}.s{r.ports}p", "text": touchstone(r, name), "notes": c.warnings}
    if kind == "spice":
        return {"file": f"{base}.cir", "text": layout.spice(c, name), "notes": []}
    shape = layout.build(c)
    if kind == "odb":
        return {"file": f"{base}_odb.tgz", "base64": base64.b64encode(fabrication.odb(shape, name)).decode(), "notes": shape["notes"]}
    makers = {"ipc2581": ("_ipc2581.xml", lambda: fabrication.ipc2581(shape, base)), "kicad": (".kicad_mod", lambda: layout.kicad_footprint(shape, name)), "dxf": (".dxf", lambda: layout.dxf(shape)), "gerber": ("-F_Cu.gbr", lambda: layout.gerber(shape)),
              "drill": (".drl", lambda: layout.drill(shape)), "openems": ("_openems.py", lambda: layout.openems(c, shape, name))}
    if kind not in makers:
        raise DesignError("a file is touchstone, spice, kicad, dxf, gerber, drill, ipc2581, odb or openems")
    return {"file": base + makers[kind][0], "text": makers[kind][1](), "notes": shape["notes"]}


def _file(a: Mapping[str, Any]) -> dict[str, Any]:
    """An S-parameter file by itself: its ports, and its curves to compare a design with (a measurement, a field simulation)."""
    name = str(a.get("name") or "")
    ports = re.search(r"\.s(\d)p$", name.lower())
    if not ports:
        raise DesignError("an S-parameter file ends with .s1p to .s8p")
    nodes = [f"p{i + 1}" for i in range(int(ports[1]))]
    c = Circuit({"parts": [{"id": name, "type": "SNP", "nodes": nodes, "file": name}], "ports": [{"node": n} for n in nodes], "files": {name: str(a.get("text") or "")}})
    from .circuit import _touchstone
    f, s, z0, noise = _touchstone(name, str(a.get("text") or ""))
    keep = slice(None, None, max(1, len(f) // 2000))
    return {"name": name, "ports": len(c.ports), "f": f[keep], "z0": z0, "noise": noise is not None,
            "s": {f"s{i + 1}{j + 1}": [s[keep, i, j].real, s[keep, i, j].imag] for i in range(s.shape[1]) for j in range(s.shape[1])}}


def _to_microstrip(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    c = Circuit(design)
    numbers = {p["id"]: p for p in c.parts}
    parts = [{**p, **{k: numbers[p["id"]][k] for k in ("z", "deg", "f0", "ze", "zo") if k in p and p.get("id") in numbers}} for p in design.get("parts") or []]
    return {"parts": synth.to_microstrip(parts, c.substrate)}


def _envelope(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    c = Circuit(design)
    src, load = _ports(c, a)
    out = slow.envelope(c, _get(a, "f"), _get(a, "pin", 0), str(a.get("signal") or "pulse"), _get(a, "rate", "1M"), int(_get(a, "symbols", 32)), _get(a, "duty", 50) / 100, int(_get(a, "order", 5)), src, load)
    return out | {"warnings": c.warnings}


def _volterra(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    c = Circuit(design)
    src, load = _ports(c, a)
    f = _get(a, "f")
    return slow.volterra(c, f, f + _get(a, "spacing", "1M"), _get(a, "pin", -40), src, load) | {"warnings": c.warnings}


def _realise(design: Mapping[str, Any], a: Mapping[str, Any]) -> dict[str, Any]:
    f = _get(a, "f", 0) or float(np.median(Circuit(design).sweep()))
    return library.realise(design, str(a.get("size") or "0402"), str(a.get("coils") or "wound"), str(a.get("series") or ""), f)


def _section(a: Mapping[str, Any]) -> dict[str, Any]:
    """``layers``: h, er, tand from the ground up; ``strips``: w, gap to the one before, layer, ground."""
    layers = [{k: _get(q, k, d) for k, d in (("h", None), ("er", 4.3), ("tand", 0.02))} for q in a.get("layers") or []]
    x, strips = {}, []
    t = _get(a, "t", "35u")
    for i, s in enumerate(a.get("strips") or []):
        k, w = int(_get(s, "layer", len(layers))), _get(s, "w")
        left = (x[k] + _get(s, "gap", "0.2m")) if k in x else _get(s, "x", 0)
        strips.append({"x": left, "w": w, "layer": k, "t": t, "ground": bool(s.get("ground"))})
        x[k] = left + w
    out = section.analyse(layers, strips, _get(a, "f", "1G"), _get(a, "cover", 0), _get(a, "length", 0), _get(a, "sigma", 5.8e7))
    return out | {"layers": layers, "strips": strips}


def _antenna(a: Mapping[str, Any]) -> dict[str, Any]:
    return antennas.design(str(a.get("kind") or "dipole"), antenna_args(a))


def antenna_args(a: Mapping[str, Any]) -> dict[str, float]:
    return {k: _get(a, k, d) for k, d in (("f", None), ("w", "1m"), ("er", 4.3), ("h", "1.6m"), ("tand", 0.02), ("height", "6m"), ("turns", 8), ("gain", 15), ("a", "86.4m"), ("b", "43.2m"), ("board_w", "40m"), ("board_l", "80m"))}


#: Work on a design: name → function(design, arguments)
ACTIONS = {
    "optimise": lambda d, a: tune.optimise(d, int(_get(a, "effort", 1))),
    "yield": lambda d, a: tune.yield_analysis(d, int(_get(a, "runs", 200)), int(_get(a, "seed", 1)), str(a.get("plot") or "s21_db")),
    "sensitivity": lambda d, a: {"rows": tune.sensitivity(d, str(a.get("measure") or "s21_db"), _get(a, "f"))},
    "power": _power, "loadpull": _load_pull, "mixer": _mixer, "modulated": _modulated, "envelope": _envelope, "volterra": _volterra, "realise": _realise, "standard": lambda d, a: library.check(d, a, _modulated),
    "layout": lambda d, a: layout.build(Circuit(d)), "export": _export, "microstrip": _to_microstrip,
}
#: Calculators and synthesis: name → function(arguments)
TOOLS = {
    "filter": _filter, "match": _match, "line": _line, "section": _section, "antenna": _antenna,
    "passive": lambda a: synth.passive(str(a.get("kind")), _get(a, "f", "1G"), _get(a, "z0", 50), _get(a, "value", 3)),
    "transformer": lambda a: synth.transformer(_get(a, "z1", 50), _get(a, "z2"), _get(a, "f"), int(_get(a, "sections", 2)), _get(a, "ripple", 0)),
    "file": _file, "budget": system.budget, "link": system.link, "radar": system.radar, "array": system.array,
    "spurs": lambda a: system.spurs(*(_get(a, k) for k in ("rf_low", "rf_high", "lo_low", "lo_high", "if_low", "if_high")), int(_get(a, "order", 7))),
    **beamdesign.TOOLS, **ownantenna.TOOLS,
}


def act(name: str, design: Mapping[str, Any], args: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if name not in ACTIONS:
        raise DesignError(f"there is no action {name!r}")
    return plain(_guard(lambda: ACTIONS[name](design, args or {})))


def tool(name: str, args: Mapping[str, Any]) -> dict[str, Any]:
    if name not in TOOLS:
        raise DesignError(f"there is no tool {name!r}")
    return plain(_guard(lambda: TOOLS[name](args)))


def _guard(work: Any) -> Any:
    try:
        return work()
    except DesignError:
        raise
    except (KeyError, IndexError, AttributeError) as error:
        raise DesignError(f"something is missing or of the wrong kind in the input: {error}") from error
    except (ValueError, TypeError, OverflowError, ZeroDivisionError, RuntimeError, np.linalg.LinAlgError) as error:
        raise DesignError(str(error)) from error


__all__ = ["ACTIONS", "PARTS", "TOOLS", "Circuit", "DesignError", "act", "engineering", "plain", "simulate", "tool"]
