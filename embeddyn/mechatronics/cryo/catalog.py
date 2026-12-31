"""The library parts of cryogenics and their ready-wired sets."""
from __future__ import annotations

import copy
from typing import Any

from ..drives.catalog import _knob
from ..radar.catalog import _set

_P = "embeddyn.mechatronics.cryo.plant:"
CATEGORY = "Cryogenics"
# id: (class, name, base of the name on the schematic, icon, what it is, parameters, step of the model in s)
PARTS: dict[str, tuple[str, str, str, str, str, dict[str, Any], float]] = {
    "cryo_cooler": (_P + "Cryocooler", "Cryocooler, two stages", "cooler", "cryocooler", "A pulse tube or Gifford-McMahon cooler with a shield at 30 to 50 K and a plate at 3 to 4 K. It needs a vacuum (pressure below 1e-4 mbar) and cooling water below 35 °C.", {}, 0.02),
    "cryo_plate": (_P + "ColdPlate", "Cold plate on a strap", "plate", "coldplate", "A sample or a stage that hangs on something colder. A heater warms it, a strap of copper cools it.", {}, 0.02),
    "cryo_link": (_P + "HeatLink", "Support, neck or strap", "link", "strap", "The heat that comes through a piece of steel, glass epoxy, copper… between two temperatures.", {}, 0.02),
    "cryo_sensor": (_P + "CryoSensor", "Cryogenic thermometer", "thermometer", "cryosensor", "Silicon diode, thin-film resistor, ruthenium oxide or Pt100, with the volts that a microcontroller's ADC sees.", {}, 0.02),
    "cryo_control": (_P + "TemperatureController", "Temperature controller for a cryostat", "control", "chip", "Holds a temperature with a heater. In its place your own firmware can read the thermometer and drive the heater.", {}, 0.02),
    "cryo_dilution": (_P + "DilutionUnit", "Dilution unit", "dilution", "dilution", "Still, cold plate and mixing chamber, to 8 mK. Give the still 10 to 20 mW: that drives the helium-3 round.", {}, 0.02),
    "cryo_vacuum": (_P + "VacuumChamber", "Vacuum vessel with pumps", "vacuum", "vacuum", "From air to 1e-6 mbar: fore pump, turbo pump, water from the walls, leaks, and the gauge's volts.", {}, 0.02),
    "cryo_helium": (_P + "HeliumVessel", "Helium vessel", "helium", "dewar", "Level, pressure and boil-off of liquid helium, with a relief valve and a burst disc.", {}, 0.01),
    "cryo_magnet": (_P + "SuperconductingMagnet", "Superconducting magnet", "magnet", "mrimagnet", "The 1.5 T magnet of an MRI scanner with its supply and persistent switch. Too warm, too much current or a kick, and it quenches.", {}, 0.005),
    "cryo_room": (_P + "RoomAir", "Air of the room", "room", "oxygen", "How much oxygen is left when helium comes out.", {}, 0.02),
    "cryo_line": (_P + "QubitLine", "Signal line to a qubit", "line", "circuit", "A coaxial line with attenuators: the noise photons that reach the qubit.", {}, 0.02),
    "cryo_qubit": (_P + "Transmon", "Superconducting qubit", "qubit", "chip", "A transmon that is driven with a pulse and measured: coherence times and errors from its temperature and the noise on its line.", {}, 0.02),
    "cryo_spins": (_P + "SpinEcho", "Sample in an MRI magnet", "sample", "phantom", "The signal of the protons: decay and echo, and how it turns when the field is not right.", {}, 2e-4),
}


def parts(make: Any) -> list[dict[str, Any]]:
    """As library parts; ``make`` is parts._plant_part."""
    out = []
    for ident, (reference, name, base, icon, text, parameters, step) in PARTS.items():
        part = make(reference, ident, name, CATEGORY, "firmware" if icon == "chip" else "thermal", icon, text)
        part["parameters"] = {**part["parameters"], **copy.deepcopy(parameters)}
        part["template"]["options"].update(parameters=copy.deepcopy(parameters), max_step=step)
        part["nodeBase"] = base
        out.append(part)
    return out


def sets() -> list[dict[str, Any]]:
    ready = [
        _set("4 K cryostat with temperature control", "4 K cryostat with temperature control. A second is ten minutes. The pumps and the cooler start together; after about 15 s it is cold. The controller holds the sample at the temperature you set. Open the leak and see how gas carries heat; let the cooling water get warm and the compressor stops.",
             [_knob("pump", 0, 1, 1, "", 1), _knob("cooler_on", 0, 1, 1, "", 1), _knob("target", 0, 100, 10, "K"), _knob("leak", 0, 0.1, 0, "mbar*l/s"), _knob("water", 10, 45, 20, "degC")],
             {"vacuum": "cryo_vacuum", "cooler": ("cryo_cooler", {"mass1": 6.0, "mass2": 4.0, "area1": 0.6, "area2": 0.3}), "sample": ("cryo_plate", {"mass": 0.5}), "thermometer": "cryo_sensor", "control": "cryo_control", "display": "multimeter"},
             "pump.value > vacuum.pump, leak.value > vacuum.leak, cooler.second > vacuum.coldest, cooler_on.value > cooler.on, water.value > cooler.water, vacuum.pressure > cooler.pressure, cooler.second > sample.cold, sample.heat > cooler.heat2, "
             "sample.temperature > thermometer.temperature, thermometer.reading > control.measured, target.value > control.target, control.heater > sample.heater, thermometer.reading > display.A",
             "cooler.first cooler.second sample.temperature control.heater", 0.02),
        _set("Dilution refrigerator with a qubit", "Dilution refrigerator with a qubit. A second is ten minutes; after about 45 s of the run it is at 8 mK. Then set the pulse and see the qubit turn: 50 ns flips it. Take heat away from the still and the cold dies; heat the mixing chamber and the qubit loses its memory.",
             [_knob("circulate", 0, 1, 1, "", 1), _knob("still_heat", 0, 40, 15, "mW"), _knob("mix_heat", 0, 1000, 0, "uW"), _knob("pulse", 0, 500, 50, "ns")],
             {"cooler": ("cryo_cooler", {"mass1": 20.0, "mass2": 18.0}), "dilution": ("cryo_dilution", {"mass": 5.0}), "line": "cryo_line", "qubit": "cryo_qubit", "display": "multimeter"},
             "cooler.second > dilution.four, dilution.four_heat > cooler.heat2, circulate.value > dilution.circulate, still_heat.value > dilution.still_heat, mix_heat.value > dilution.mix_heat, cooler.second > line.four, dilution.plate > line.plate, dilution.mixing > line.mixing, "
             "dilution.mixing > qubit.mixing, line.photons > qubit.photons, pulse.value > qubit.pulse, dilution.mixing > display.A",
             "cooler.second dilution.mixing qubit.excited qubit.t2", 0.02),
        _set("MRI magnet that can quench", "MRI magnet that can quench. A second is twenty. The current rises to 400 A (40 s). Then set the switch heater to 0 so that the current goes round by itself, then bring the target to 0: the field stays. A kick starts a quench: 4.5 MJ boil the helium, the burst disc opens, and without a quench pipe the oxygen in the room is gone.",
             [_knob("target", 0, 450, 400, "A"), _knob("switch_heater", 0, 1, 1, "", 1), _knob("kick", 0, 1, 0, "", 1), _knob("cooler_power", 0, 2, 1.5, "W"), _knob("fan", 0, 1, 0, "", 1)],
             {"magnet": "cryo_magnet", "helium": "cryo_helium", "room": "cryo_room", "sample": "cryo_spins", "display": "multimeter", "echo": "oscilloscope"},
             "target.value > magnet.target, switch_heater.value > magnet.switch_heater, kick.value > magnet.kick, helium.temperature > magnet.temperature, magnet.heat > helium.heat, cooler_power.value > helium.cooler, helium.gas > room.gas, fan.value > room.fan, "
             "magnet.field > sample.field, magnet.field > display.A, sample.real > echo.A, sample.signal > echo.B",
             "magnet.current magnet.hottest helium.level room.oxygen", 0.005),
    ]
    for one in ready:                                    # a cold machine takes a minute of the run: the scope shows that much
        next(m for m in one["members"] if m["name"] == "scope")["set"] = {"timebase": 60.0}
    return ready
