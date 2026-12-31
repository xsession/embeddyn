"""How to make a cryostat of the design: what to buy with sizes, weight and a rough price, the steps with their tests, and what can go wrong.

Wall thicknesses are checked with textbook formulas. They show whether a size is in the right region; a vessel under pressure, and everything with a
magnet that people stand beside, is calculated and accepted by those who are allowed to (EN 13458, EN 13445, ASME VIII)."""
from __future__ import annotations

import csv
import io
import math
from typing import Any

from . import coolers, lines, materials, thermal

YOUNG = {"ss304": 193e9, "al6061": 69e9, "al1100": 69e9, "cu": 117e9, "cu50": 117e9, "ti64": 114e9, "g10": 20e9}
AIR = 101325.0
WASTE = 1.35                                             # cut-offs of sheet and bar
FLUX = {True: 6e3, False: 38e3}                          # W/m2 into liquid helium when air rushes into the vacuum: with 10 layers of insulation, bare


def buckles(shell: dict[str, Any]) -> float:
    """Pa of outside pressure at which a tube of these sizes collapses (Windenburg and Trilling)."""
    e, x = YOUNG.get(shell["material"], 69e9), shell["wall"] / shell["diameter"]
    slim = shell["length"] / shell["diameter"] - 0.45 * math.sqrt(x)
    short = 2.42 * e / (1 - 0.09) ** 0.75 * x ** 2.5 / max(slim, 0.05)
    return max(short, 2 * e / (1 - 0.09) * x ** 3)


def wall_for_vacuum(shell: dict[str, Any], safety: float = 3.0) -> float:
    """mm of wall that stand the air's pressure with ``safety``."""
    low, high = 0.01, shell["diameter"] / 4
    for _ in range(40):
        mid = (low + high) / 2
        low, high = (low, mid) if buckles({**shell, "wall": mid}) > safety * AIR else (mid, high)
    return high


def lid(shell: dict[str, Any], pressure: float = AIR) -> float:
    """mm of a flat round lid, held at its edge."""
    r, stress = shell["diameter"] / 2000, materials.MATERIALS[shell["material"]]["stress"] * 1e6
    return math.sqrt(3 * 3.3 * pressure / (8 * stress)) * r * 1000


def relief(watts: float, bar: float = 0.5) -> dict[str, float]:
    """The hole that lets out what boils in liquid helium when ``watts`` come in, at ``bar`` above the air."""
    p = AIR + bar * 1e5
    kg_s = watts / 23e3                                  # J/kg to turn it into gas near the critical pressure, less what stays in the vessel
    t = 6.0
    choked = p * 0.7 * math.sqrt(1.667 / (2077 * t) * (2 / 2.667) ** 4.0)
    return {"kg_s": kg_s, "mm": math.sqrt(4 / math.pi * kg_s / choked) * 1000}


def oxygen(litres: float, room: float, seconds: float = 0.0, changes: float = 0.0) -> float:
    """Percent of oxygen in a room of ``room`` m3 after ``litres`` of liquid helium became gas in it."""
    gas = litres / 1000 * coolers.FLUIDS["helium"]["density"] / coolers.FLUIDS["helium"]["gas"]
    out = gas if seconds <= 0 else gas * min(1.0, 3600 / max(changes * seconds, 3600))
    return 20.9 * math.exp(-out / max(room, 1e-9))


def parts(doc: dict[str, Any], found: dict[str, Any] | None = None, magnet: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """What to buy: [{group, what, material, size, amount, unit, kg, price, why}]. Prices are for orientation, in EUR of 2026, without work."""
    d = thermal.checked(doc)
    out: list[dict[str, Any]] = []

    def add(group: str, what: str, amount: float, unit: str, price: float, material: str = "", size: str = "", kg: float = 0.0, why: str = "") -> None:
        out.append({"group": group, "what": what, "material": materials.MATERIALS[material]["title"] if material else "", "size": size, "amount": amount, "unit": unit, "kg": kg, "price": price, "why": why})
    for n, s in enumerate(d["stages"]):
        shell = s.get("shell")
        if shell:
            kg = thermal.shell_mass(shell)
            m = materials.MATERIALS[shell["material"]]
            size = f"Ø {shell['diameter']:g} x {shell['length']:g}, wall {shell['wall']:g} mm" + (f", bore Ø {shell['bore']:g}" if shell["bore"] else "")
            add("Vessels and shields", s["title"], 1, "", kg * WASTE * m["price"] * (4 if n == 0 or s.get("bath") else 2.5), shell["material"], size, kg, m["use"])
        for name, kg in s["mass"].items():
            m = materials.MATERIALS[name]
            add("Plates and cold mass", f"{s['title']}: " + ("winding" if name in ("nbti_cu", "nb3sn") else "plate, formers, straps"), 1, "", kg * (1.05 if name in ("nbti_cu", "nb3sn") else WASTE) * m["price"], name, "", kg, m["use"])
        if s["layers"]:
            m2 = thermal.surface(s) * s["layers"] * 1.15
            add("Insulation", f"Insulation of {s['title']}, {s['layers']} layers", round(m2), "m²", m2 * 1.6, "", "polyester film 6 µm, aluminium on both sides, with polyester net", m2 * 0.012, "Reflects the heat radiation, layer by layer.")
        sensors = int(s.get("sensors") or 0)
        if sensors:
            cold = found["stages"][n]["t"] if found else 4.0
            kind, price = ("ruthenium oxide", 450) if cold < 1.2 else ("Cernox or silicon diode", 350) if cold < 60 else ("platinum Pt100", 40)
            add("Sensors", f"{s['title']}: {kind}", sensors, "", sensors * price, size="four wires each", why="One more than needed: an open wire cannot be reached any more.")
        if n and (s.get("cooler") or s.get("by") or s.get("bath")):
            add("Sensors", f"{s['title']}: heater", 1, "", 60, size="50 Ω, 25 W to 100 W", why="To control the temperature, and to warm up again.")
    for r in d["links"]:
        m = materials.MATERIALS[r["material"]]
        kg = r["area"] * 1e-6 * r["length"] / 1000 * r["count"] * m["density"]
        add("Supports", r["name"], r["count"], "", max(20 * r["count"], kg * m["price"] * 6), r["material"], f"{r['area']:g} mm² x {r['length']:g} mm", kg, m["use"])
    names = [s["name"] for s in d["stages"]]
    for r in d["wires"]:
        w = lines.WIRES[r["type"]]
        spans = names.index(r["to"]) - names.index(r["from"])
        metres = r["count"] * r["length"] / 1000 * spans
        add("Wires", r["name"], r["count"], "", r["count"] * w["price"] * (spans if w.get("rf") or w.get("lead") else metres / r["count"]), size=f"{w['title']}, {metres:.3g} m in all", why=w["text"])
        if r["db"]:
            add("Wires", f"{r['name']}: attenuators", r["count"] * len(r["db"]), "", r["count"] * len(r["db"]) * 110, size=", ".join(f"{v:g} dB at {d['stages'][names.index(k)]['title']}" for k, v in r["db"].items()), why="Cryogenic ones, with a chip on a substrate that takes its heat away.")
    if d.get("amplifiers"):
        k = int(d["amplifiers"])
        add("Wires", "Low-noise amplifier at 4 K (HEMT)", k, "", k * 5500, size="4 to 8 GHz, 2 K noise, 10 mW each")
        add("Wires", "Circulators and isolators", 3 * k, "", 3 * k * 2200, size="4 to 8 GHz, at the mixing chamber", why="Keep the amplifier's noise away from the qubits.")
    if d.get("cooler"):
        c = coolers.COOLERS[d["cooler"]["model"]]
        k = d["cooler"]["count"]
        add("Cold", c["title"], k, "", k * c["price"], size=f"with compressor, {c['kw']:g} kW each, cooling water", why=c["basis"][0].upper() + c["basis"][1:])
    if d.get("dilution"):
        n3 = d["dilution"]["rated"]
        litres = 12 + n3 * 0.012
        add("Cold", "Dilution unit with still, heat exchangers and mixing chamber", 1, "", 150000 + 60 * n3, size=f"{n3:g} µmol/s", why="The one part hardly anybody makes: sintered silver heat exchangers.")
        add("Cold", "Helium-3", round(litres), "litres of gas", litres * 2500, why="Rare and dear. A leak that loses it ends the project: helium-tight first, helium-3 last.")
        add("Cold", "Gas handling: turbo pump, sealed scroll pump, compressor, cold trap, tanks", 1, "", 45000)
    for s in d["stages"]:
        if s.get("bath") and s.get("litres"):
            f = coolers.FLUIDS[s["bath"]]
            add("Cold", f["title"].capitalize(), s["litres"], "litres", s["litres"] * f["price"], size=f"first fill of {s['title']}, without what the cool-down takes")
            add("Safety", f"{s['title']}: safety valve and burst disc", 2, "", 700, why="Two, independent, on a line that ice cannot close.")
            if s["bath"] == "helium":
                add("Sensors", f"{s['title']}: level probe, superconducting", 1, "", 900)
    if magnet:
        add("Magnet", "Superconducting wire", round(magnet["km"], 1), "km", 0, size=f"{magnet['wire']}, {d['magnet']['copper']:g} parts of copper", why="Its price is in the winding above.")
        add("Magnet", "Persistent switch, quench heaters or dump resistor, detection", 1, "", 4000 + 0.002 * magnet["energy"])
        add("Magnet", "Current supply", 1, "", 6000 + 25 * d["magnet"]["current"], size=f"{d['magnet']['current']:g} A, 10 V")
    outer = d["stages"][0].get("shell")
    if outer:
        ring = math.pi * outer["diameter"] / 1000 * 2
        add("Vacuum", "Seals: O-rings outside, indium wire 1 mm on cold flanges", round(ring * 1.5, 1), "m", 40 + ring * 60, why="Rubber turns to glass when cold. Indium is squeezed and seals even at 10 mK.")
        big = outer["diameter"] > 800
        add("Vacuum", "Pumping stand: turbo pump and dry fore pump", 1, "", 14000 if big else 7000, size="DN 160, 700 l/s" if big else "DN 63, 80 l/s")
        add("Vacuum", "Gauge, Pirani and cold cathode in one", 1, "", 900)
        add("Safety", "Relief flap of the vacuum vessel", 1, "", 150, why="If a cold vessel leaks into the vacuum, its gas must get out.")
    if any(s.get("bath") for s in d["stages"]):
        add("Safety", "Oxygen monitor with alarm, gloves, face shield", 1, "", 900)
    return out


def checks(doc: dict[str, Any], magnet: dict[str, Any] | None = None, quench: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Strength, pressure and room: what a size must be, and whether it is."""
    d = thermal.checked(doc)
    out: list[dict[str, str]] = []

    def say(level: str, what: str, text: str) -> None:
        out.append({"level": level, "what": what, "text": text})
    outer = d["stages"][0].get("shell")
    if outer:
        need, flat = wall_for_vacuum(outer), lid(outer)
        ok = outer["wall"] >= need
        say("good" if ok else "bad", "The vacuum vessel does not collapse", f"{outer['wall']:g} mm of wall; {need:.1f} mm hold the air with a safety of 3, without stiffening rings. " + ("" if ok else "Make it thicker or weld rings on it. ") + (f"A flat lid needs {flat:.0f} mm." if not outer["bore"] else "The end rings need ribs or a domed shape."))
        if outer["bore"]:
            bore = {**outer, "diameter": outer["bore"]}
            need_in = AIR * 3 * bore["diameter"] / 2 / 1000 / (materials.MATERIALS[outer["material"]]["stress"] * 1e6) * 1000
            say("good" if outer["wall"] >= need_in else "bad", "The bore tube holds the air's pressure", f"It is pulled apart, not crushed: {need_in:.1f} mm are enough.")
    for n, s in enumerate(d["stages"]):
        shell = s.get("shell")
        if not s.get("bath") or not shell:
            continue
        m = materials.MATERIALS[shell["material"]]
        bar = 1.5 if s["bath"] == "helium" else 1.0
        need = (bar * 1e5 + AIR) * shell["diameter"] / 2000 / (m["stress"] * 1e6 * 0.7) * 1000
        say("good" if shell["wall"] >= need else "bad", f"{s['title']} holds its pressure", f"{shell['wall']:g} mm of wall; {need:.1f} mm for {bar:g} bar above the air with vacuum outside, welds counted at 70 %." + ("" if shell["wall"] >= need else " Make it thicker, or let the safety valve open earlier."))
        if s["bath"] == "helium":
            m2 = thermal.area(shell)
            hole = relief(FLUX[s["layers"] >= 10] * m2)
            say("info", "If air gets into the vacuum", f"{FLUX[s['layers'] >= 10] * m2 / 1000:.0f} kW boil {hole['kg_s']:.1f} kg of helium a second: the way out needs a clear width of {hole['mm']:.0f} mm for 0.5 bar. This is the case that sizes the safety valve.")
    room = d.get("room") or {}
    litres = sum(float(s.get("litres") or 0) for s in d["stages"] if s.get("bath") == "helium")
    if litres and room.get("volume"):
        lost = litres
        if quench and magnet:
            boiled = quench["joule"] / coolers.FLUIDS["helium"]["latent"] / coolers.FLUIDS["helium"]["density"] * 1000
            lost = min(litres, boiled)
            say("info", "A quench", f"{quench['joule'] / 1e6:.2g} MJ become heat within {quench['seconds']:.0f} s: enough to boil {boiled:.0f} litres, and {litres:g} are there. The hottest place reaches {quench['hot']:.0f} K.")
        left = oxygen(lost, float(room["volume"]))
        say("good" if left > 19.5 else "warn" if left > 17 else "bad", "The air in the room", f"{lost:.0f} litres become {lost * 0.751:.0f} m³ of gas. If they come into the room of {float(room['volume']):g} m³, {left:.1f} % of oxygen are left" + (". That is safe." if left > 19.5 else ". Air the room, and hang up an oxygen monitor." if left > 17 else ": people faint without a warning. A quench pipe to the outside, an oxygen monitor and a door that opens outwards are a must."))
    if d.get("magnet") and magnet:
        margin = magnet["margin"]
        say("good" if margin["load_line"] < 0.8 else "warn" if margin["load_line"] < 0.95 else "bad", "The wire stays superconducting", f"{100 * margin['load_line']:.0f} % of the way to its limit, {margin['kelvin']:.2f} K to spare at {magnet['peak']:.2f} T on the wire.")
        stress = max(c["hoop"] for c in magnet["coils"])
        say("good" if stress < 200 else "warn" if stress < 350 else "bad", "The winding holds its own force", f"{stress:.0f} MPa along the wire if nothing else holds it. Above 200 MPa an outer band of steel or aluminium takes part of it.")
        if magnet["stray_axis"]:
            say("info", "The field around it", f"0.5 mT, where a pacemaker may switch, is {magnet['stray_axis']:.1f} m from the middle along the axis" + (f" and {magnet['stray_side']:.1f} m beside it" if magnet["stray_side"] else "") + ". Mark this line. Iron tools fly from about 3 mT on.")
        if quench:
            say(quench["verdict"].replace("watch", "warn"), "A quench does not destroy it", f"{quench['hot']:.0f} K at the hottest place and {quench['volts']:.0f} V inside the winding. Below 150 K and 1500 V nothing happens to it; above 300 K the epoxy cracks.")
    gap = [(a, b) for a, b in zip([s for s in d["stages"] if s.get("shell")], [s for s in d["stages"] if s.get("shell")][1:])]
    for a, b in gap:
        room_mm = (a["shell"]["diameter"] - b["shell"]["diameter"]) / 2 - a["shell"]["wall"]
        need = b["layers"] * 0.5 + 5
        if room_mm < need or b["shell"]["length"] >= a["shell"]["length"] or (a["shell"]["bore"] and b["shell"]["bore"] <= a["shell"]["bore"]):
            say("bad", f"{b['title']} fits into {a['title']}", f"{room_mm:.0f} mm between them; {need:.0f} mm for {b['layers']} layers and 5 mm so that nothing touches." if room_mm < need else "It is longer than what is around it, or its bore is narrower than the one inside it.")
    return out


def steps(doc: dict[str, Any], cooldown: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """In which order, with the test that ends each step."""
    d = thermal.checked(doc)
    bath, mix = any(s.get("bath") for s in d["stages"]), bool(d.get("dilution"))
    magnet, cooled = d.get("magnet"), bool(d.get("cooler"))
    helium = any(s.get("bath") == "helium" for s in d["stages"])
    out: list[dict[str, Any]] = []

    def step(title: str, do: list[str], test: str) -> None:
        out.append({"title": title, "do": do, "test": test})
    step("Plan", ["Fix the heat budget first: each stage with a third to spare.", "Decide what must come out again for a repair, and put flanges there.", "Have the pressure vessels and the safety valves calculated by somebody who is allowed to." if bath else "Let nothing be able to lock up liquid or gas, not even between two valves."], "The heat loads, the walls and the way out of the gas are on paper, and a second person has gone through them.")
    if magnet:
        step("Wind the magnet", ["Turn formers that shrink less than the winding, or clamp it from outside.", "Wind with 50 to 100 MPa of tension, turn beside turn; insulate between the layers.", "Joints of the wire: 10 cm or more side by side, soldered, or cold-welded filaments where the current must stay for years: below 1e-11 Ω for persistent magnets.", "Impregnate in vacuum with epoxy, cure slowly. A crack that opens later makes heat, and heat makes a quench."], "Insulation against the former holds 1 kV. The resistance and inductance are as calculated: no turn is shorted.")
    step("Vessels and shields", ["Cut, roll and weld. TIG with argon on both sides, one continuous seam on the vacuum side, no closed gap behind it.", "Take 316L near fields. Aluminium vessels are milled or welded and sealed with O-rings.", "Shields from pure aluminium or copper: they must carry the heat of their far end to the cooler with only a few kelvin."] + (["Slit the shields along their length: otherwise a quench drives thousands of amperes through them."] if magnet else []), "Each vessel alone with a helium leak detector: below 1e-9 mbar·l/s. Dip cold seams three times into liquid nitrogen and test again.")
    step("Clean", ["Degrease with alkaline cleaner, rinse with deionised water, then isopropanol.", "From here on with gloves. A fingerprint gives off gas for weeks."], "A white cloth stays white.")
    step("Hang the stages into each other", ["Supports of glass epoxy: roughen, glue into cups with a cryogenic epoxy, add a pin.", "Leave room for shrinking: 3 mm/m for steel, 4 for aluminium, 7 across glass epoxy.", "Copper joints: flat within 10 µm, gold plated or with a film of Apiezon N, brass screws with spring washers. The force counts, not the area."] + (["Below 1 K no grease: gold on copper, M4 and larger at full torque."] if mix else []), "Nothing touches when you push it by hand. Measure with an ohmmeter between insulated stages.")
    if cooled:
        step("Mount the cooler", ["Braided copper or foil straps between the cooler and the plates: they carry heat, not vibration.", "Rotary valve and compressor on the floor or the ceiling, away from the frame; helium hoses with a wide bend." ], "The cooler alone reaches less than 3.5 K at its second stage within two hours.")
    step("Wires", ["Clamp every wire at every stage: 10 to 20 cm wound on a copper post and glued with GE varnish.", "Twist pairs. Heaters apart from sensors.", "Write a list of every pin, and measure every wire warm."] + (["Coaxial lines with a bend for shrinking; attenuators bolted to the plate, not hanging in the line.", "Infrared filters at the mixing chamber, a lightproof can of copper with absorber around the chip, and one of mu-metal around that."] if mix else []), "All wires are there, none touches the frame: above 100 MΩ.")
    step("Wrap the insulation", ["Blankets of ten layers with net between them. Do not press: 20 layers in a centimetre.", "Join layer by layer, warm to warm and cold to cold. Tape one blanket over the seam of the one below.", "Close every hole that sees room temperature: one square centimetre at 300 K shines 46 mW onto what is behind it."], "No metal film touches both a warm and a cold part.")
    step("Close and pump", ["Fore pump to 0.1 mbar, then the turbo pump. Warm the vessel to 60 °C for a day.", "Flush twice with dry nitrogen: water is what comes off longest."], "Below 1e-5 mbar while warm, and with the pump shut off less than 1e-4 mbar after ten minutes. Leak test of the whole: below 1e-8 mbar·l/s.")
    cool = ["Watch every sensor. The pressure in the vacuum falls by itself from about 100 K on: the cold walls pump."]
    if helium:
        cool = ["Fill the inner vessel with nitrogen, wait until all is at 77 K, then blow out every drop: frozen nitrogen under helium takes ten times its helium to cool.", "Flush with helium gas, then fill liquid slowly from the bottom so that the cold gas cools the mass on its way out."]
    elif bath:
        cool = ["Fill slowly: the first litres boil at once and spit.", "Never close the neck tightly. A plug of ice does the same: look for it."]
    if mix:
        cool += ["Run the mixture through the pre-cooling loop until the plates are below 10 K.", "Pump that loop empty, condense the mixture slowly, start the still pump, then give heat to the still."]
    when = ""
    if cooldown and cooldown.get("reached"):
        when = f" The model says about {cooldown['seconds'] / 3600:.0f} hours" + (", with the condensing of the mixture." if mix else ".")
    step("Cool down", cool, "Temperatures are within a tenth of the calculated ones." + when + " If one stage is too warm, compare its heats: a touching shield shows as one that is too cold on its neighbour.")
    if magnet:
        step("First current", ["Test quench detection and heaters or dump at a tenth of the current.", "Ramp slowly, wait at each quarter. New magnets quench a few times earlier than calculated and get better: training.", "Persistent: heater on, ramp, heater off, wait, then bring the leads to zero slowly."] + (["Shim: map the field on the sphere, put iron pieces into the bore trays, map again, until it is below 10 ppm."] if d.get("kind") == "mri" else []), "Full current for a day. The field falls by less than 0.1 ppm an hour when persistent.")
    if mix:
        step("Below 0.1 K", ["Turn the still heat up in steps: more flow gives more power but at last a higher base temperature.", "Measure cooling power with the heater of the mixing chamber at 100 mK.", "Check a sensor against a fixed point or a noise thermometer: resistance thermometers follow their own electrons, not the plate."], "Base temperature and the power at 100 mK are as calculated, for a week.")
    step("Warm up", ["Heaters off when the plates are at 290 K; open the vacuum only then: water condenses on everything that is colder.", "Never close a valve on a cold volume." if bath else "Vent with dry nitrogen."], "It can be opened, repaired and cooled again. Plan on doing that several times.")
    return out


def as_csv(rows: list[dict[str, Any]]) -> str:
    out = io.StringIO()
    sheet = csv.writer(out)
    sheet.writerow(["group", "part", "material", "size", "amount", "unit", "kg", "about EUR", "why"])
    for r in rows:
        sheet.writerow([r["group"], r["what"], r["material"], r["size"], r["amount"], r["unit"], round(r["kg"], 3), round(r["price"]), r["why"]])
    sheet.writerow(["", "sum", "", "", "", "", round(sum(r["kg"] for r in rows), 1), round(sum(r["price"] for r in rows)), ""])
    return out.getvalue()
