"""Designs to begin from. Their sizes are usual for such machines and not those of a product; what a maker keeps to itself is estimated."""
from __future__ import annotations

import copy
from typing import Any


def _pair(z: float, r: float, wide: float, long: float, turns: float, sign: int = 1) -> list[dict[str, Any]]:
    return [{"z": k * z, "r": r, "wide": wide, "long": long, "turns": turns, "sign": sign} for k in (-1, 1)]


# three pairs of coils and a pair around them that keeps the field in; their places were searched so that the field is even
MRI_COILS = _pair(95.4, 500, 40, 54.6, 764) + _pair(320.7, 500, 40, 81.5, 1141) + _pair(703.0, 500, 75, 120, 3150) + _pair(674.5, 850, 45, 120.9, 1904, -1)
MRI = {"wire": "nbti", "current": 400.0, "copper": 7.0, "fill": 0.75, "rrr": 100.0, "volume": 450.0, "protection": "heaters", "temperature": 4.22, "persistent": True, "coils": MRI_COILS}


def mri(little: bool = False) -> dict[str, Any]:
    cold = {"name": "helium", "title": "Helium vessel and coils" if not little else "Coils, cooled by contact", "shell": {"diameter": 1820, "length": 1560, "bore": 960, "wall": 6, "material": "ss304"}, "layers": 10,
            "mass": {"nbti_cu": 970, "al6061": 900}, "bath": "helium", "cooler": 2, "litres": 1500, "sensors": 6}
    if little:
        cold.update(mass={"nbti_cu": 970, "al6061": 650, "cu": 60}, shell={"diameter": 1800, "length": 1540, "bore": 970, "wall": 1.5, "material": "al1100"}, litres=7)
        cold.pop("bath")
    doc = {
        "name": "MRI magnet, 1.5 T, helium bath" if not little else "MRI magnet, 1.5 T, 7 litres of helium", "kind": "mri",
        "text": "A whole-body magnet as in a hospital: four pairs of NbTi coils in 1500 litres of helium. A cooler turns the vapour back into liquid, so nothing is refilled." if not little else
                "The same coils without a bath. The cooler cools them through copper and a few sealed litres of helium: no quench pipe, but no reserve when the power fails.",
        "stages": [{"name": "vessel", "title": "Vacuum vessel", "shell": {"diameter": 2000, "length": 1720, "bore": 880, "wall": 8, "material": "ss304"}},
                   {"name": "shield", "title": "Shield", "shell": {"diameter": 1910, "length": 1640, "bore": 920, "wall": 4, "material": "al1100"}, "layers": 40, "cooler": 1, "sensors": 2}, cold],
        "links": [{"name": "Glass epoxy straps", "from": "vessel", "to": "shield", "material": "g10", "area": 400, "length": 250, "count": 8},
                  {"name": "Glass epoxy straps to the coils", "from": "shield", "to": "helium", "material": "g10", "area": 500, "length": 300, "count": 8},
                  {"name": "Service neck", "from": "vessel", "to": "shield", "material": "ss304", "area": 190, "length": 220, "count": 1},
                  {"name": "Service neck to the coils", "from": "shield", "to": "helium", "material": "ss304", "area": 190, "length": 260, "count": 1}],
        "wires": [{"name": "Sensors and level probe", "type": "pair_phbronze", "count": 24, "length": 600, "to": "helium"}, {"name": "Heater of the switch, quench heaters", "type": "pair_copper", "count": 4, "length": 600, "to": "helium"}],
        "cooler": {"model": "gm15", "count": 1}, "vacuum": {"pressure": 1e-7}, "magnet": copy.deepcopy(MRI), "room": {"volume": 120, "changes": 6}}
    if little:
        doc["cooler"] = {"model": "pt18", "count": 1}
    return doc


def dilution(qubits: int = 24) -> dict[str, Any]:
    many = qubits > 60
    reads = max(1, round(qubits / 8))
    k = 1.55 if many else 1.0                            # wider plates
    db = {"four": 20, "plate": 20, "mix": 20}
    return {
        "name": f"Dilution refrigerator, {qubits} qubits", "kind": "dilution",
        "text": f"Five plates, each colder, down to about 10 mK, with the lines of {qubits} superconducting qubits: drive, flux, and one readout line for eight. A pulse tube makes 4 K without liquid helium; below, helium-3 dissolves in helium-4 and takes up heat.",
        "stages": [{"name": "vessel", "title": "Vacuum vessel", "shell": {"diameter": 560 * k, "length": 1500, "bore": 0, "wall": 6 if many else 5, "material": "al6061"}},
                   {"name": "fifty", "title": "50 K plate", "shell": {"diameter": 480 * k, "length": 1300, "bore": 0, "wall": 2, "material": "al1100"}, "mass": {"al6061": 14 * k * k}, "layers": 30, "cooler": 1, "sensors": 1},
                   {"name": "four", "title": "4 K plate", "shell": {"diameter": 430 * k, "length": 1080, "bore": 0, "wall": 2, "material": "al1100"}, "mass": {"cu": 18 * k * k}, "layers": 10, "cooler": 2, "sensors": 1, "load": 0.1 * (2 if many else 1)},
                   {"name": "still", "title": "Still", "shell": {"diameter": 380 * k, "length": 850, "bore": 0, "wall": 1.5, "material": "cu50"}, "mass": {"cu": 12 * k * k}, "surface": "polished", "by": "still", "load": 0.018 * (2 if many else 1), "sensors": 1},
                   {"name": "plate", "title": "Cold plate", "mass": {"cu": 9 * k * k}, "surface": "polished", "by": "plate", "sensors": 1},
                   {"name": "mix", "title": "Mixing chamber", "mass": {"cu": 14 * k * k}, "surface": "polished", "by": "mix", "sensors": 2}],
        "links": [{"name": "Posts 50 K", "from": "vessel", "to": "fifty", "material": "g10", "area": 150, "length": 180, "count": 6}, {"name": "Posts 4 K", "from": "fifty", "to": "four", "material": "g10", "area": 120, "length": 250, "count": 6},
                  {"name": "Posts still", "from": "four", "to": "still", "material": "cfrp", "area": 60, "length": 200, "count": 3}, {"name": "Posts cold plate", "from": "still", "to": "plate", "material": "cfrp", "area": 45, "length": 150, "count": 3},
                  {"name": "Posts mixing chamber", "from": "plate", "to": "mix", "material": "cfrp", "area": 45, "length": 150, "count": 3}, {"name": "Pumping tube", "from": "vessel", "to": "fifty", "material": "ss304", "area": 160, "length": 200, "count": 1},
                  {"name": "Pumping tube to 4 K", "from": "fifty", "to": "four", "material": "ss304", "area": 160, "length": 250, "count": 1}, {"name": "Pumping tube to the still", "from": "four", "to": "still", "material": "ss304", "area": 160, "length": 200, "count": 1}],
        "wires": [{"name": "Drive lines", "type": "coax_ss" if not many else "coax_cuni", "count": qubits, "length": 250, "to": "mix", "db": db, "level": -70, "duty": 0.33},
                  {"name": "Flux lines", "type": "coax_ss" if not many else "coax_cuni", "count": qubits, "length": 250, "to": "mix", "db": {"four": 20}, "level": -50, "duty": 0.5},
                  {"name": "Readout, in", "type": "coax_ss", "count": reads, "length": 250, "to": "mix", "db": {"four": 20, "plate": 20, "mix": 30}, "level": -90, "duty": 0.3},
                  {"name": "Readout, up to 4 K", "type": "coax_nbti", "count": reads, "length": 250, "from": "four", "to": "mix"}, {"name": "Readout, up to room", "type": "coax_cuni", "count": reads, "length": 250, "to": "four"},
                  {"name": "Supply of the amplifiers", "type": "pair_phbronze", "count": 2 * reads, "length": 500, "to": "four", "current": 0.01}, {"name": "Sensors and heaters", "type": "pair_phbronze", "count": 24, "length": 500, "to": "mix"}],
        "amplifiers": reads, "qubits": qubits, "cooler": {"model": "pt15" if not many else "pt18", "count": 1 if not many else 2}, "dilution": {"rated": 500 if not many else 1000, "base": 8}, "vacuum": {"pressure": 1e-8}, "signal": {"ghz": 6.0, "t1": 100.0, "chi": 0.5, "kappa": 1.0}}


def dry() -> dict[str, Any]:
    return {
        "name": "4 K cryostat for a lab bench", "kind": "dry", "text": "The simplest closed one: a cooler, one shield, a copper plate at 3 to 4 K for samples, detectors and sensors. A good first cryostat to build.",
        "stages": [{"name": "vessel", "title": "Vacuum vessel", "shell": {"diameter": 320, "length": 620, "bore": 0, "wall": 5, "material": "al6061"}},
                   {"name": "shield", "title": "Shield", "shell": {"diameter": 260, "length": 480, "bore": 0, "wall": 1.5, "material": "al1100"}, "mass": {"al6061": 2.5}, "layers": 30, "cooler": 1, "sensors": 1},
                   {"name": "plate", "title": "4 K plate", "mass": {"cu": 3.5}, "surface": "polished", "cooler": 2, "load": 0.1, "sensors": 2}],
        "links": [{"name": "Posts", "from": "vessel", "to": "shield", "material": "g10", "area": 60, "length": 60, "count": 3}, {"name": "Posts of the plate", "from": "shield", "to": "plate", "material": "g10", "area": 40, "length": 70, "count": 3}],
        "wires": [{"name": "Sensors and heaters", "type": "pair_phbronze", "count": 12, "length": 500, "to": "plate"}, {"name": "Signal lines", "type": "coax_ss", "count": 4, "length": 300, "to": "plate"}],
        "cooler": {"model": "pt10", "count": 1}, "vacuum": {"pressure": 1e-7}}


def bath() -> dict[str, Any]:
    return {
        "name": "7 T sample magnet in a helium bath", "kind": "bath", "text": "A laboratory magnet of one coil in 60 litres of helium, with a jacket of liquid nitrogen. No cooler: it is refilled every few days.",
        "stages": [{"name": "vessel", "title": "Vacuum vessel", "shell": {"diameter": 520, "length": 1250, "bore": 0, "wall": 4, "material": "ss304"}},
                   {"name": "nitrogen", "title": "Nitrogen jacket", "shell": {"diameter": 460, "length": 1100, "bore": 0, "wall": 3, "material": "ss304"}, "layers": 30, "bath": "nitrogen", "litres": 45, "sensors": 1},
                   {"name": "helium", "title": "Helium vessel and coil", "shell": {"diameter": 340, "length": 950, "bore": 0, "wall": 2, "material": "ss304"}, "mass": {"nbti_cu": 22, "al6061": 4}, "layers": 10, "bath": "helium", "litres": 60, "sensors": 3}],
        "links": [{"name": "Neck", "from": "vessel", "to": "nitrogen", "material": "ss304", "area": 250, "length": 150, "count": 1}, {"name": "Neck to the helium", "from": "nitrogen", "to": "helium", "material": "ss304", "area": 160, "length": 250, "count": 1}],
        "wires": [{"name": "Current leads", "type": "lead", "count": 2, "length": 400, "to": "helium", "current": 80}, {"name": "Sensors and level probe", "type": "pair_phbronze", "count": 12, "length": 500, "to": "helium"}],
        "vacuum": {"pressure": 1e-7}, "room": {"volume": 80, "changes": 4},
        "magnet": {"wire": "nbti", "current": 80.0, "copper": 1.5, "fill": 0.7, "rrr": 100.0, "volume": 10.0, "protection": "dump", "dump": 2.0, "temperature": 4.22, "persistent": True, "coils": [{"z": 0, "r": 30, "wide": 42, "long": 200, "turns": 15600, "sign": 1}]}}


def nitrogen() -> dict[str, Any]:
    return {
        "name": "Nitrogen dewar, 30 litres", "kind": "dewar", "text": "Two vessels and a neck: the place to learn welding, wrapping and leak testing before helium.",
        "stages": [{"name": "vessel", "title": "Outer vessel", "shell": {"diameter": 430, "length": 640, "bore": 0, "wall": 2, "material": "ss304"}},
                   {"name": "inner", "title": "Inner vessel", "shell": {"diameter": 340, "length": 380, "bore": 0, "wall": 1.5, "material": "ss304"}, "layers": 30, "bath": "nitrogen", "litres": 30, "sensors": 1}],
        "links": [{"name": "Neck", "from": "vessel", "to": "inner", "material": "g10", "area": 420, "length": 180, "count": 1}], "wires": [{"name": "Level sensor", "type": "pair_phbronze", "count": 2, "length": 400, "to": "inner"}],
        "vacuum": {"pressure": 1e-7}, "room": {"volume": 40, "changes": 3}}


READY = {"mri": mri, "mri_little": lambda: mri(True), "dilution": dilution, "dilution_big": lambda: dilution(100), "dry": dry, "bath": bath, "nitrogen": nitrogen}


def design(key: str) -> dict[str, Any]:
    if key not in READY:
        raise ValueError(f"unknown design {key!r}: one of {', '.join(READY)}")
    return READY[key]()


def cards() -> list[dict[str, str]]:
    return [{"id": k, "name": d["name"], "text": d["text"]} for k, d in ((k, f()) for k, f in READY.items())]
