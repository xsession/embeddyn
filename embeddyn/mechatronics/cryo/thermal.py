"""A cryostat as stages of falling temperature: what warms each, what cools it, and where they settle.

A design is a dictionary (cryo/ready.py has whole ones):

* ``stages``, from warm to cold; the first is the vessel at room temperature. A stage has ``name``, ``title``, ``mass`` {material: kg}, ``load`` W of its
  own, a ``shell`` {diameter, length, bore, wall: mm, material} that surrounds everything colder, ``layers`` of insulation on its outside, its ``surface``
  (materials.EMISSIVITY), and one of these to cool it: ``cooler`` 1 or 2 (that stage of the machine), ``bath`` helium or nitrogen, ``by`` still, plate or mix
  (dilution). A stage with none of them floats.
* ``links``: supports, necks, bellows: {name, from, to, material, area mm2, length mm, count}.
* ``wires``: {name, type of lines.WIRES, count, current A, length mm of each span, to: the stage where they end, db: {stage: attenuation}, level dBm at the end, duty}.
  They are clamped at every stage they pass.
* ``cooler`` {model, count}, ``dilution`` {rated: micromol/s, base: mK}, ``vacuum`` {pressure: mbar of helium when cold}, ``fill`` litres of liquid.

Insulation: Lockheed's formula for double-aluminised film with net, times ``wrap`` = 2 for seams and holes. That gives 1 W/m2 from 300 K to 50 K with 30
layers and 0.04 W/m2 from 50 K to 4 K with 10, as CERN measured on the cryostats of the LHC (1 and 0.05)."""
from __future__ import annotations

import copy
import math
from typing import Any

from . import coolers, lines, materials

SIGMA = 5.670e-8
ROOM = 293.0
COOLS = {"still": "still", "plate": "cold plate", "mix": "mixing chamber"}


class CryoError(ValueError):
    pass


def _num(value: Any, what: str, low: float, high: float) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        raise CryoError(f"{what} is a number") from None
    if not (math.isfinite(out) and low <= out <= high):
        raise CryoError(f"{what}: {low:g} to {high:g}")
    return out


def checked(doc: Any) -> dict[str, Any]:
    """The design with everything written out, or CryoError with what is wrong."""
    if not isinstance(doc, dict) or not isinstance(doc.get("stages"), list) or not 2 <= len(doc["stages"]) <= 12:
        raise CryoError("a cryostat needs 2 to 12 stages, from the vessel to the coldest")
    d = copy.deepcopy(doc)
    d.setdefault("name", "Cryostat")
    d["wrap"] = _num(d.get("wrap", 2.0), "Workmanship of the insulation", 0.5, 20)
    d["vacuum"] = {"pressure": _num((d.get("vacuum") or {}).get("pressure", 1e-7), "Helium in the vacuum, mbar", 0, 1000)}
    names: list[str] = []
    for n, s in enumerate(d["stages"]):
        if not isinstance(s, dict) or not str(s.get("name") or "").strip():
            raise CryoError(f"stage {n + 1} has no name")
        s["name"] = str(s["name"]).strip()
        if s["name"] in names:
            raise CryoError(f"two stages are called {s['name']}")
        names.append(s["name"])
        s["title"] = str(s.get("title") or s["name"])
        s["load"] = _num(s.get("load", 0), f"{s['title']}: heat of its own", 0, 1e5)
        s["layers"] = int(_num(s.get("layers", 0), f"{s['title']}: layers of insulation", 0, 200))
        s["surface"] = s.get("surface") or "clean"
        if s["surface"] not in materials.EMISSIVITY:
            raise CryoError(f"{s['title']}: its surface is {', '.join(materials.EMISSIVITY)}")
        s["mass"] = {m: _num(v, f"{s['title']}: mass of {m}", 0, 1e6) for m, v in (s.get("mass") or {}).items()}
        for m in s["mass"]:
            if m not in materials.MATERIALS:
                raise CryoError(f"{s['title']}: unknown material {m}")
        shell = s.get("shell")
        if shell:
            for key, low, high in (("diameter", 10, 2e4), ("length", 10, 5e4), ("wall", 0.1, 200)):
                shell[key] = _num(shell.get(key), f"{s['title']}: {key}, mm", low, high)
            shell["bore"] = _num(shell.get("bore") or 0, f"{s['title']}: bore, mm", 0, shell["diameter"] - 1)
            shell["material"] = shell.get("material") or "al1100"
            if shell["material"] not in materials.MATERIALS:
                raise CryoError(f"{s['title']}: unknown material {shell['material']}")
        if n and not (s.get("shell") or s["mass"]):
            raise CryoError(f"{s['title']} has neither a shell nor a mass")
        if s.get("cooler") not in (None, 0, 1, 2) or s.get("bath") not in (None, "", *coolers.FLUIDS) or s.get("by") not in (None, "", *COOLS):
            raise CryoError(f"{s['title']}: cooled by stage 1 or 2 of a cooler, a bath of helium or nitrogen, or still, plate or mix")
    d["stages"][0]["t"] = _num(d["stages"][0].get("t", ROOM), "Room temperature, K", 200, 330)
    if any(s.get("cooler") for s in d["stages"]):
        c = d.setdefault("cooler", {"model": "pt15"})
        if c.get("model") not in coolers.COOLERS:
            raise CryoError(f"the cooler is one of {', '.join(coolers.COOLERS)}")
        c["count"] = int(_num(c.get("count", 1), "Number of coolers", 1, 20))
        c["health"] = _num(c.get("health", 1.0), "Health of the cooler", 0.0, 1.2)
    if any(s.get("by") for s in d["stages"]):
        if [s["by"] for s in d["stages"] if s.get("by")] not in (["still", "plate", "mix"], ["still", "mix"]):
            raise CryoError("dilution needs a still, a cold plate if you like, and a mixing chamber, in this order")
        c = d.setdefault("dilution", {})
        c["rated"], c["base"] = _num(c.get("rated", 500), "Rated flow, µmol/s", 1, 1e5), _num(c.get("base", 9), "Lowest temperature, mK", 1, 100)
    for row in d.setdefault("links", []):
        row.setdefault("name", "link")
        for end in ("from", "to"):
            if row.get(end) not in names:
                raise CryoError(f"{row['name']}: there is no stage {row.get(end)!r}")
        if names.index(row["from"]) >= names.index(row["to"]):
            raise CryoError(f"{row['name']} goes from a warmer to a colder stage")
        if row.get("material") not in materials.MATERIALS:
            raise CryoError(f"{row['name']}: unknown material {row.get('material')!r}")
        row["area"], row["length"], row["count"] = _num(row.get("area"), f"{row['name']}: section, mm²", 0, 1e7), _num(row.get("length"), f"{row['name']}: length, mm", 0.1, 1e5), int(_num(row.get("count", 1), f"{row['name']}: how many", 0, 1e4))
    for row in d.setdefault("wires", []):
        row.setdefault("name", "wires")
        if row.get("type") not in lines.WIRES:
            raise CryoError(f"{row['name']}: unknown wire {row.get('type')!r}")
        row.setdefault("to", names[-1])
        row.setdefault("from", names[0])
        if row["to"] not in names or row["from"] not in names or names.index(row["from"]) >= names.index(row["to"]):
            raise CryoError(f"{row['name']}: they go from a warmer to a colder stage")
        row["count"], row["length"] = int(_num(row.get("count", 1), f"{row['name']}: how many", 0, 1e5)), _num(row.get("length", 250), f"{row['name']}: length of a span, mm", 1, 1e4)
        row["current"] = _num(row.get("current", 0), f"{row['name']}: current, A", 0, 1e5)
        row["db"] = {k: _num(v, f"{row['name']}: attenuation, dB", 0, 100) for k, v in (row.get("db") or {}).items() if v}
        for k in row["db"]:
            if k not in names:
                raise CryoError(f"{row['name']}: there is no stage {k!r}")
        row["level"], row["duty"] = _num(row.get("level", -200), f"{row['name']}: level at the end, dBm", -300, 60), _num(row.get("duty", 1), f"{row['name']}: duty", 0, 1)
    return d


def area(shell: dict[str, Any]) -> float:
    """m2 of the outside of a shell, with its bore and both ends."""
    d, length, bore = shell["diameter"] / 1000, shell["length"] / 1000, shell["bore"] / 1000
    return math.pi * (d + bore) * length + math.pi / 2 * (d * d - bore * bore)


def shell_mass(shell: dict[str, Any]) -> float:
    return area(shell) * shell["wall"] / 1000 * materials.MATERIALS[shell["material"]]["density"]


def masses(stage: dict[str, Any]) -> dict[str, float]:
    out = dict(stage["mass"])
    if stage.get("shell"):
        m = stage["shell"]["material"]
        out[m] = out.get(m, 0.0) + shell_mass(stage["shell"])
    return out


def surface(stage: dict[str, Any]) -> float:
    """m2: of its shell, or of its mass as a plate would have it."""
    if stage.get("shell"):
        return area(stage["shell"])
    return sum(kg / materials.MATERIALS[m]["density"] / 0.006 for m, kg in stage["mass"].items())


def radiation(warm: float, cold: float, m2: float, layers: int, look: str, wrap: float = 2.0) -> float:
    """W onto a surface of ``m2``, bare or wrapped in ``layers``."""
    if warm <= cold:
        return 0.0
    if layers:
        dense = 20.0                                     # layers in a centimetre
        rest = 8.95e-8 * dense ** 2.56 * (warm + cold) / 2 * (warm - cold) / (layers + 1)
        shine = 5.39e-10 * 0.031 * (warm ** 4.67 - cold ** 4.67) / layers
        return (rest + shine) * wrap * m2
    e = materials.EMISSIVITY[look][0]
    return SIGMA * (warm ** 4 - cold ** 4) * m2 / (2 / e - 1)


def gas(warm: float, cold: float, m2: float, mbar: float, layers: int) -> float:
    """W carried by gas in the vacuum. The layers stop free molecules; thick gas goes through them as if they were not there."""
    if warm <= cold or mbar <= 0 or warm < 2.0:          # below 2 K helium sticks to the walls as well
        return 0.0
    free = 2.1 * 0.5 * mbar * 100 * (warm - cold) / (layers + 1)        # W/m2 of free molecules, half of them take up the wall's temperature
    still = 0.08 * ((warm + cold) / 600) ** 0.7 * (warm - cold) / 0.03          # and no more than still gas over 3 cm
    still += 1.3 * min(1.0, mbar / 1013) ** (2 / 3) * (warm - cold) ** (4 / 3)          # dense gas also circulates
    return min(free, still) * m2


def heats(d: dict[str, Any], t: list[float]) -> list[list[dict[str, Any]]]:
    """For each stage what comes to it from the warmer ones and of its own: [{what, kind, watts}]."""
    names = [s["name"] for s in d["stages"]]
    out: list[list[dict[str, Any]]] = [[] for _ in names]

    def add(n: int, what: str, kind: str, watts: float) -> None:
        if abs(watts) > 0:
            out[n].append({"what": what, "kind": kind, "watts": watts})
    around = 0
    for n, s in enumerate(d["stages"]):
        if n:
            m2 = surface(s)
            shine = radiation(t[around], t[n], m2, s["layers"], s["surface"], d["wrap"])
            carried = gas(t[around], t[n], m2, d["vacuum"]["pressure"], s["layers"])
            add(n, "Radiation", "radiation", shine)
            add(n, "Gas left in the vacuum", "gas", carried)
            add(around, f"Radiation to {s['title']}", "through", -shine - carried)
        if s.get("shell"):
            around = n
        add(n, "Heat of its own", "own", s["load"])
    for row in d["links"]:
        a, b = names.index(row["from"]), names.index(row["to"])
        watts = materials.integral(row["material"], t[b], t[a]) * row["area"] * 1e-6 / (row["length"] / 1000) * row["count"] if t[a] > t[b] else 0.0
        add(b, row["name"], "support", watts)
        add(a, f"{row['name']}, on to {d['stages'][b]['title']}", "through", -watts)
    for row in d["wires"]:
        a, b = names.index(row["from"]), names.index(row["to"])
        rf = lines.WIRES[row["type"]].get("rf")
        for n in range(a + 1, b + 1):
            watts = lines.heat(row["type"], t[n - 1], t[n], row["length"] / 1000, row["current"]) * row["count"]
            add(n, row["name"], "wires", watts)
            add(n - 1, f"{row['name']}, on to {d['stages'][n]['title']}", "through", -watts)
        if rf and row["level"] > -200:                   # what the attenuators turn into heat
            power = 10 ** (row["level"] / 10) / 1000 * row["duty"] * row["count"]
            for n in range(b, a, -1):
                above = power * 10 ** (row["db"].get(names[n], 0) / 10)
                add(n, f"{row['name']}, signal", "signal", above - power)
                power = above
    return out


def cooling(d: dict[str, Any], n: int, t: list[float], n3: float) -> float:
    """W that is taken from stage ``n`` at the temperatures ``t``; for a bath only what a cooler takes."""
    s, out = d["stages"][n], 0.0
    if s.get("cooler"):
        c = d["cooler"]
        first = next((t[k] for k, q in enumerate(d["stages"]) if q.get("cooler") == 1), None)
        out += coolers.capacity(c["model"], int(s["cooler"]), t[n], first if s["cooler"] == 2 else None, c["health"]) * c["count"]
    if s.get("by") == "plate":
        out += coolers.plate(n3, t[n])
    if s.get("by") == "mix":
        out += coolers.mixing(n3, t[n], d["dilution"]["base"] / 1000)
    return out


def balance(doc: dict[str, Any]) -> dict[str, Any]:
    """Where the temperatures settle, and all heat loads."""
    d = checked(doc)
    stages = d["stages"]
    t = [stages[0]["t"]]
    for s in stages[1:]:
        t.append(coolers.FLUIDS[s["bath"]]["t"] if s.get("bath") else min(t[-1] * 0.8, {1: 45.0, 2: 4.0}.get(s.get("cooler") or 0, {"still": 0.8, "plate": 0.12, "mix": 0.015}.get(s.get("by") or "", 1e9))))
    n3 = 0.0
    for turn in range(60):
        before = list(t)
        for n in range(1, len(stages)):
            s = stages[n]
            if s.get("bath"):
                continue
            if s.get("by") == "still":
                watts = sum(q["watts"] for q in heats(d, t)[n])
                n3 = coolers.flow(watts)
                t[n] = coolers.still_temperature(n3, d["dilution"]["rated"] * 1e-6)
                continue
            low, high = 0.004, stages[0]["t"]
            for _ in range(46):                          # the one temperature at which as much goes as comes
                t[n] = math.sqrt(low * high)
                more = sum(q["watts"] for q in heats(d, t)[n]) - cooling(d, n, t, n3)
                low, high = (t[n], high) if more > 0 else (low, t[n])
        if max(abs(a - b) / b for a, b in zip(t, before)) < 1e-5:
            break
    rows, all_heats = [], heats(d, t)
    for n, s in enumerate(stages):
        into = sum(q["watts"] for q in all_heats[n])
        row: dict[str, Any] = {"name": s["name"], "title": s["title"], "t": t[n], "heats": sorted(all_heats[n], key=lambda q: -abs(q["watts"])), "watts": into, "area": surface(s), "kg": sum(masses(s).values())}
        if s.get("bath"):
            spare = cooling(d, n, t, n3) - into if s.get("cooler") else None
            row["boils"] = coolers.boils(s["bath"], into if spare is None else -spare)
            row["spare"], row["fluid"] = spare, s["bath"]
        elif s.get("cooler"):
            goal = {1: 65.0, 2: 4.2}[s["cooler"]]
            at = list(t)
            at[n] = goal
            row["goal"], row["can"] = goal, cooling(d, n, at, n3)
            row["spare"] = row["can"] - sum(q["watts"] for q in heats(d, at)[n])
        elif s.get("by") in ("plate", "mix"):
            goal = {"plate": 0.2, "mix": 0.02}[s["by"]]
            at = list(t)
            at[n] = goal
            row["goal"], row["can"] = goal, cooling(d, n, at, n3)
            row["spare"] = row["can"] - sum(q["watts"] for q in heats(d, at)[n])
        rows.append(row)
    out: dict[str, Any] = {"stages": rows, "flow": n3 * 1e6}
    if d.get("cooler") and any(s.get("cooler") for s in stages):
        c = coolers.COOLERS[d["cooler"]["model"]]
        out["power"] = c["kw"] * d["cooler"]["count"]
        out["curve"] = coolers.curve(d["cooler"]["model"])
    out["remarks"] = _remarks(d, out)
    return out


def _remarks(d: dict[str, Any], found: dict[str, Any]) -> list[dict[str, str]]:
    say: list[dict[str, str]] = []

    def tell(level: str, text: str) -> None:
        say.append({"level": level, "text": text})
    for s, row in zip(d["stages"], found["stages"]):
        if row.get("boils"):
            f = coolers.FLUIDS[s["bath"]]
            fill = float(s.get("litres") or 0)
            tell("warn" if s.get("cooler") else "info", f"{s['title']} boils off {row['boils']:.3g} litres of {f['title']} an hour" + (f": {fill / row['boils'] / 24:.3g} days for its {fill:g} litres" if fill else "") + (". The cooler is too weak to give it back." if s.get("cooler") else "."))
        elif s.get("bath") and s.get("cooler"):
            tell("good", f"Nothing boils off: the cooler has {row['spare'] * 1000:.3g} mW to spare. A heater must take them, or the pressure falls below the air's.")
        if s.get("cooler") == 1 and row["t"] > 70:
            tell("warn", f"{s['title']} is at {row['t']:.0f} K. Above 70 K the leads and the 4 K stage suffer.")
        if s.get("cooler") == 2 and not s.get("bath") and row["t"] > 4.6:
            tell("warn", f"{s['title']} is at {row['t']:.2f} K: too warm for " + ("helium-3 to condense." if found["flow"] else "NbTi and for helium to condense."))
        if s.get("by") == "still" and not 0.6 <= row["t"] <= 0.95:
            tell("warn", f"The still is at {row['t']:.2f} K, with {found['flow']:.0f} µmol/s of helium-3. " + ("Give it more heat: little flows." if row["t"] < 0.6 else "Take heat away: helium-4 goes round as well."))
        if s.get("by") == "mix" and row["t"] > 0.03:
            tell("warn", f"{s['title']} is at {row['t'] * 1000:.0f} mK. A qubit of 5 GHz wants 20 mK or less.")
        big = [q for q in row["heats"] if q["watts"] > 0]
        whole = sum(q["watts"] for q in big)
        if len(big) > 1 and big[0]["watts"] > 0.6 * whole and row.get("spare") is not None and row["spare"] < 0:
            tell("info", f"{s['title']}: {100 * big[0]['watts'] / whole:.0f} % of its heat is {big[0]['what'].lower()}. Begin there.")
    if d["vacuum"]["pressure"] > 1e-5:
        tell("warn", "The vacuum is worse than 1e-5 mbar of helium: its gas carries heat. Look for a leak.")
    return say


def cooldown(doc: dict[str, Any], settled: dict[str, Any] | None = None, limit: float = 60 * 86400.0) -> dict[str, Any]:
    """From room temperature to cold. With a bath: how much liquid it takes. With coolers: the temperatures over time.

    The colder plates hang on the 4 K stage through their heat switches until 10 K; then the mixture is condensed and the dilution begins."""
    d = checked(doc)
    end = settled or balance(d)
    stages, room = d["stages"], d["stages"][0]["t"]
    out: dict[str, Any] = {"rows": [], "names": [s["title"] for s in stages[1:]], "fluids": []}
    for s in stages[1:]:
        if s.get("bath") == "nitrogen" or s.get("bath") == "helium":
            m = masses(s)
            first = sum(kg * materials.heat(k, 77.35, room) for k, kg in m.items())
            n2, he = coolers.FLUIDS["nitrogen"], coolers.FLUIDS["helium"]
            row = {"stage": s["title"], "kg": sum(m.values()), "nitrogen": first / (n2["latent"] + 0.5 * 1.04e3 * (room - 77)) / n2["density"] * 1000}
            if s["bath"] == "helium":
                rest = sum(kg * materials.heat(k, 4.22, 77.35) for k, kg in m.items())
                # the cold gas takes up to 18 times the latent heat with it, if it leaves slowly; half of that is good work
                row.update(helium_best=rest / (he["latent"] + 0.5 * 5.2e3 * 73) / he["density"] * 1000, helium_worst=rest / he["latent"] / he["density"] * 1000,
                           helium_only=(rest + first) / (he["latent"] + 0.5 * 5.2e3 * 150) / he["density"] * 1000)
            out["fluids"].append(row)
    if not any(s.get("cooler") and not s.get("bath") for s in stages):
        return out
    goal = [row["t"] for row in end["stages"]]
    t = [room if not s.get("bath") else coolers.FLUIDS[s["bath"]]["t"] for s in stages]
    second = next((n for n, s in enumerate(stages) if s.get("cooler") == 2), None)
    m = [masses(s) for s in stages]
    time, seen, condensed = 0.0, -1.0, None
    while time < limit:
        if time >= seen:
            out["rows"].append([time, *t[1:]])
            seen = time * 1.012 + 20
        n3 = 0.0
        if condensed is not None and time > condensed + 2 * 3600:
            n3 = d["dilution"]["rated"] * 1e-6
        load = heats(d, t)
        net, cap = [0.0] * len(t), [1.0] * len(t)
        for n in range(1, len(t)):
            cap[n] = max(1e-9, sum(kg * materials.capacity(k, t[n]) for k, kg in m[n].items()))
            net[n] += sum(q["watts"] for q in load[n])
            s = stages[n]
            if s.get("bath"):
                continue
            if s.get("cooler"):
                net[n] -= max(cooling(d, n, t, 0.0), -5.0)
            elif s.get("by") and n3:
                net[n] -= max(cooling(d, n, t, n3), 0.0) if s["by"] != "still" else 30 * n3 * max(0.0, t[n] - goal[n]) / max(goal[n], 0.1) + net[n]
            elif second is not None and n > second:      # the heat switch
                g = 0.6 * sum(m[n].values()) ** 0.5 * min(1.0, (t[n] / 20.0))
                through = g * (t[n] - t[second])
                net[n] -= through
                net[second] += through
        step = 1800.0
        for n in range(1, len(t)):
            if not stages[n].get("bath"):
                rate = abs(net[n]) / cap[n]
                step = min(step, max(0.5, 0.04 * t[n] / max(rate, 1e-12)))
        for n in range(1, len(t)):
            if not stages[n].get("bath"):
                change = net[n] / cap[n] * step
                t[n] = max(t[n] + max(-0.15 * t[n], min(0.15 * t[n], change)), goal[n] * 0.98)
        time += step
        if condensed is None and any(s.get("by") for s in stages) and all(t[n] < 10 for n in range(1, len(t)) if stages[n].get("by")) and second is not None and t[second] < 4.8:
            condensed = time
        if all(abs(t[n] - goal[n]) < 0.05 * goal[n] for n in range(1, len(t)) if not stages[n].get("bath")):
            break
    out["rows"].append([time, *t[1:]])
    out["seconds"], out["reached"], out["condensed"] = time, time < limit, condensed
    return out


def signal_lines(doc: dict[str, Any], t: list[float], ghz: float = 6.0) -> list[dict[str, Any]]:
    """For each coaxial line with attenuators: the noise after every stage, and what is left of it for a qubit."""
    d = checked(doc)
    names, out = [s["name"] for s in d["stages"]], []
    for row in d["wires"]:
        w = lines.WIRES[row["type"]]
        if not w.get("rf") or not row["db"]:
            continue
        a, b = names.index(row["from"]), names.index(row["to"])
        loss = w["loss"] * math.sqrt(ghz / 6.0) * row["length"] / 1000
        chain = []
        for n in range(a + 1, b + 1):                    # the cable's own loss counts as if it sat half way
            chain += [(math.sqrt(t[n - 1] * t[n]), loss), (t[n], row["db"].get(names[n], 0.0))]
        n_photons = lines.noise(chain, ghz, t[a])
        out.append({"name": row["name"], "db": sum(row["db"].values()), "loss": loss * (b - a), "stages": [{"title": d["stages"][n]["title"], "photons": n_photons[2 * (n - a) - 1], "t": lines.temperature_of(n_photons[2 * (n - a) - 1], ghz), "db": row["db"].get(names[n], 0.0)} for n in range(a + 1, b + 1)],
                    "photons": n_photons[-1], "t": lines.temperature_of(n_photons[-1], ghz)})
    return out
