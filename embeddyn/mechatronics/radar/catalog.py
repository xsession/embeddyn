"""The library parts of the radar and the beam-forming array, and the ready-wired sets of them."""
from __future__ import annotations

import copy
from typing import Any

from ..drives.catalog import _knob

_R = "embeddyn.mechatronics.radar.plant:"
_A = "embeddyn.mechatronics.radar.antenna:ReadyAntenna"
CATEGORY = "Radar and antennas"
_TOPICS = {k: k for k in ("beam", "sky", "plots")}
_AIR = {"air": "air", "hears": "air"}                    # an antenna for radio leaves the radar's beam bus alone until one wires it

# id: (class, name, base of the name on the schematic, icon, what it is, parameters, step of the model in s)
PARTS: dict[str, tuple[str, str, str, str, str, dict[str, Any], float]] = {
    "radar_dish": (_R + "DishAntenna", "Rotating dish antenna", "dish", "dish", "A reflector on a turntable, 1.2 m wide and 0.3 m high, so its beam is narrow across and high. Its own drive follows rpm; with drive = shaft a motor of the schematic turns it.", {}, 2e-3),
    "radar_dish_round": (_R + "DishAntenna", "Round dish antenna", "dish", "dish", "A round dish of 1.2 m for following one target: a beam of 1.8 degrees in both directions.",
                         {"tall": 0.0, "blockage": 0.12, "mass": 25.0}, 2e-3),
    "phased_array": (_R + "PhasedArray", "Beam-forming array antenna", "array", "array", "A panel of 16 x 8 elements whose phases move the beam: tapers, phase shifter bits, dead elements and a null against a jammer.", {}, 5e-3),
    "radar": (_R + "Radar", "Radar transmitter and receiver", "radar", "radio", "A pulse radar for the antenna on the beam bus. It hears the echoes of the sky bus with noise, ground echoes, blind speeds and jammers, and finds what stands out.", {}, 5e-3),
    "radar_tracker": (_R + "Tracker", "Tracker", "tracker", "chip", "Joins the radar's plots to tracks with speed and course, and tells where the chosen one is.", {}, 5e-3),
    "radar_turn_program": (_R + "TurnProgram", "Program: turn the dish", "turner", "chip", "Round and round, to and fro over a sector, or after a track.", {}, 5e-3),
    "radar_beam_program": (_R + "BeamProgram", "Program: move the array's beam", "scanner", "chip", "Row by row over a sector, with looks at a track in between, or on the track alone.", {}, 5e-3),
    "radar_aircraft": (_R + "Target", "Aircraft", "aircraft", "aircraft", "A target for the radar that flies straight or in a circle. In the 3-D view 1 m is 2 km.", {}, 1e-2),
    "radar_ship": (_R + "Target", "Ship", "ship", "ship", "A large slow target on the water.", dict(name="S1", east=-5000.0, north=-6000.0, height=12.0, speed=9.0, course=70.0, rcs=800.0, steady=1), 1e-2),
    "radar_jammer": (_R + "Target", "Aircraft with a jammer", "jammer", "aircraft", "Sends noise at the radar: its direction and, through the side lobes, others as well go blind.",
                     dict(name="J1", east=9000.0, north=5000.0, height=1500.0, speed=60.0, course=330.0, rcs=5.0, jam=200.0), 1e-2),
    "antenna_dipole": (_A, "Dipole antenna", "dipole", "antenna", "A half-wave dipole for the frequency made_for. It hears every other antenna on the air bus; put power into it and they hear it.", {"shape": "dipole"}, 5e-3),
    "antenna_ground_plane": (_A, "Ground-plane antenna", "whip", "antenna", "A whip on four radials: even all around, with upright waves.", {"shape": "ground_plane"}, 5e-3),
    "antenna_yagi": (_A, "Yagi antenna", "yagi", "antenna", "Five rods: a beam of 10 dBi that is turned towards what it should hear. For one of your own sizes use the Antenna builder.", {"shape": "yagi"}, 5e-3),
    "antenna_helix": (_A, "Helix antenna", "helix", "antenna", "Six turns before a disc: round polarisation, right-hand.", {"shape": "helix"}, 5e-3),
    "antenna_patch": (_A, "Patch antenna", "patch", "antenna", "A rectangle of copper on 1.6 mm FR-4, for 2450 MHz.", {"shape": "patch", "made_for": 2450.0}, 5e-3),
}


def parts(make: Any) -> list[dict[str, Any]]:
    """As library parts; ``make`` is parts._plant_part."""
    out = []
    for ident, (reference, name, base, icon, text, parameters, step) in PARTS.items():
        part = make(reference, ident, name, CATEGORY, "firmware" if icon == "chip" else "environment" if "Target" in reference else "electrical", icon, text, _AIR if reference == _A else _TOPICS)
        part["parameters"] = {**part["parameters"], **copy.deepcopy(parameters)}
        part["template"]["options"].update(parameters=copy.deepcopy(parameters), max_step=step, control=ident)
        part["nodeBase"] = base
        out.append(part)
    return out


def _set(name: str, text: str, knobs: list[dict[str, Any]], members: dict[str, Any], wires: str, scope: str = "", step: float = 1e-3) -> dict[str, Any]:
    rows = [*knobs]
    for member, part in members.items():
        ident, values = part if isinstance(part, tuple) else (part, {})
        rows.append({"name": member, "part": ident, "set": values})
    pairs = [tuple(end.strip() for end in wire.split(">")) for wire in wires.split(",") if wire.strip()]
    if scope:
        rows.append({"name": "scope", "part": "oscilloscope"})
        pairs += [(pin, f"scope.{channel}") for pin, channel in zip(scope.split(), "ABCD")]
    return {"kind": "system", "name": name, "description": text, "step": step, "values": [], "members": rows, "wires": [{"a": a, "b": b} for a, b in pairs], "pins": []}


_SCREEN = "radar.uart:video > screen.A, tracker.uart:tracks > screen.B"
_SKY = {"one": "radar_aircraft", "two": ("radar_aircraft", {"name": "T2", "east": -9000.0, "north": 3000.0, "height": 900.0, "speed": 210.0, "course": 60.0, "rcs": 20.0})}


def sets() -> list[dict[str, Any]]:
    return [
        _set("Rotating dish radar", "Rotating dish radar. The dish turns, the screen shows what it hears, the tracker makes tracks. mode 1 sweeps a sector, 2 follows the track that select names. Tilt it down and the aircraft are gone; turn it too fast and too few pulses meet each target.",
             [_knob("mode", 0, 2, 0, "", 1), _knob("rpm", 2, 60, 24, "rpm"), _knob("tilt", -5, 30, 3, "deg"), _knob("wind", 0, 40, 0, "m/s"), _knob("select", 0, 9, 0, "", 1)],
             {"program": "radar_turn_program", "dish": "radar_dish", "radar": ("radar", {"measure": "monopulse"}), "tracker": "radar_tracker", **_SKY, "ship": "radar_ship", "screen": "radar_view", "beam": "beam_view"},
             "mode.value > program.mode, rpm.value > program.rpm, tracker.found > program.found, tracker.bearing > program.bearing, dish.azimuth > program.azimuth, program.speed > dish.rpm, tilt.value > dish.tilt, wind.value > dish.wind, "
             f"dish.azimuth > radar.azimuth, dish.elevation > radar.elevation, select.value > tracker.select, dish.uart:pattern > beam.A, {_SCREEN}", "dish.speed dish.torque tracker.speed radar.snr"),
        _set("Beam-forming array radar", "Beam-forming array radar. Nothing turns: phases move the beam within milliseconds, and mode 1 looks at the track in between. A jammer of 200 W for each MHz raises the noise through the side lobes and a target is lost; set null_on to 1 and the array is deaf in its direction: the target comes back.",
             [_knob("mode", 0, 2, 1, "", 1), _knob("null_on", 0, 1, 0, "", 1), _knob("turn", -180, 180, 0, "deg")],
             {"program": ("radar_beam_program", {"step": 4.0, "dwell": 0.03, "elevation": 5.0}), "array": "phased_array", "radar": ("radar", {"power": 40000.0, "pulse": 2.0, "pulses": 15, "measure": "monopulse"}), "tracker": ("radar_tracker", {"forget": 5.0}),
              "one": ("radar_aircraft", {"east": 1000.0, "north": 8000.0}), "two": ("radar_aircraft", {"name": "T2", "east": -5000.0, "north": 6000.0, "height": 700.0, "speed": 150.0, "course": 80.0, "rcs": 20.0}), "jammer": "radar_jammer",
              "screen": "radar_view", "beam": "beam_view"},
             "mode.value > program.mode, tracker.found > program.found, tracker.bearing > program.bearing, array.panel_azimuth > program.panel, program.azimuth > array.azimuth, program.elevation > array.elevation, turn.value > array.turn, "
             f"null_on.value > array.null_on, jammer.bearing > array.null_azimuth, array.panel_azimuth > radar.azimuth, array.panel_elevation > radar.elevation, array.uart:pattern > beam.A, {_SCREEN}",
             "array.beam_azimuth array.gain radar.noise tracker.count"),
        _set("Dish on a stepper motor", "Dish on a stepper motor. A small dish of 0.4 m on a NEMA 17 with a gear of 20 to 1. Too fast, or in a strong wind, and the motor loses steps: the dish is then not where the program thinks it is.",
             [_knob("rate", -40000, 40000, 16000, "1/s"), _knob("wind", 0, 40, 0, "m/s")],
             {"supply": "supply_wall_12v", "ramp": "driver_ramp", "driver": "driver_a4988", "motor": "mover_stepper_nema17",
              "dish": ("radar_dish", {"drive": "shaft", "gear": 20.0, "diameter": 0.4, "tall": 0.2, "blockage": 0.03, "mass": 2.0, "friction": 0.1, "frequency": 24.0, "stiffness": 6.0}), "beam": "beam_view"},
             "rate.value > ramp.wish, ramp.rate > driver.rate, supply.voltage > driver.supply, driver.a > motor.a, driver.b > motor.b, driver.motor_supply > motor.motor_supply, motor.power > driver.motor_power, driver.supply_current > supply.load1, "
             "motor.angle > dish.shaft, dish.load > motor.load, wind.value > dish.wind, dish.uart:pattern > beam.A", "dish.speed dish.torque motor.lost motor.rpm", 1e-4),
        _set("Radio link with a Yagi", "Radio link with a Yagi. A dipole 3 km away in the north-east sends; turn the Yagi until it hears it best, at 30 degrees. From the side it hears nothing, from behind a little. Away from 433 MHz both antennas take in less.",
             [_knob("turn", -180, 180, 0, "deg", 1), _knob("power", 0, 10, 1, "W"), _knob("frequency", 380, 490, 433, "MHz")],
             {"yagi": "antenna_yagi", "sender": ("antenna_dipole", {"east": 1500.0, "north": 2600.0}), "beam": "beam_view", "level": "multimeter"},
             "turn.value > yagi.turn, power.value > sender.power, frequency.value > sender.frequency, yagi.uart:pattern > beam.A, yagi.received > level.A", "yagi.received yagi.angle sender.swr sender.radiated"),
    ]
