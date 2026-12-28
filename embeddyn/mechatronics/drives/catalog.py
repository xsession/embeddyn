"""The library parts of the actuators, drivers and power supplies, and the ready-wired sets of the three.

The numbers are typical ones: of the makers' data sheets where there is one, else of what shops write and hobbyists measure, which
differ by tens of percent for the same name. What nobody publishes (inertias, friction, thermal values, most inductances) is an estimate. A
part's parameters are there to be replaced by a measurement.
"""
from __future__ import annotations

import copy
from typing import Any

from ..motors import PRESETS as MOTORS

_M, _D, _S, _P, _B = (f"embeddyn.mechatronics.drives.{module}:" for module in ("movers", "drivers", "supplies", "programs", "belts"))
_PLANTS, _MOTORS = "embeddyn.mechatronics.plants:", "embeddyn.mechatronics.motors:"
ACTUATORS, DRIVERS, SUPPLIES, BELTS = "Actuators", "Drivers", "Power supplies", "Belts"


def _of(key: str, *drop: str, **more: Any) -> dict[str, Any]:
    return {**{k: v for k, v in MOTORS[key][3].items() if k not in drop}, **more}


# id: (class, name, category, base of the name on the schematic, what it is, parameters, step of the model in s)
PARTS: dict[str, tuple[str, str, str, str, str, dict[str, Any], float]] = {
    # -- actuators --
    "mover_dc_130": (_M + "BrushedMotor", "Toy DC motor, 130 size, 3 V", ACTUATORS, "motor", "8000 rpm, 0.15 A without load, 2.2 A when it is held.", _of("dc_130_3v", "voltage", thermal_resistance=30.0, heat_capacity=12.0), 5e-5),
    "mover_dc_385": (_M + "BrushedMotor", "DC motor, 385 size, 12 V", ACTUATORS, "motor", "6000 rpm, 0.3 A without load, 6 A when it is held.", _of("dc_385_12v", "voltage", thermal_resistance=12.0, heat_capacity=40.0), 5e-5),
    "mover_tt_gear": (_M + "BrushedMotor", "Yellow gear motor (TT), 48:1", ACTUATORS, "motor", "For 3 to 6 V: 250 rpm and 0.16 A without load, 1.5 A when it is held, and that sizes its driver.",
                      dict(resistance=4.0, inductance=1.2e-3, ke=0.00426, inertia=1.3e-7, friction=1e-8, coulomb=6.6e-4, gear_ratio=48.0, efficiency=0.27, thermal_resistance=30.0, heat_capacity=12.0), 5e-5),
    "mover_coreless_8520": (_M + "BrushedMotor", "Coreless motor 8520 with propeller, 3.7 V", ACTUATORS, "motor", "Of a palm-sized drone: no iron, so no inductance to speak of and little mass to warm. It takes about 2 A with its propeller, for minutes.",
                            dict(resistance=0.9, inductance=3e-5, ke=6.4e-4, inertia=1e-7, friction=1e-9, coulomb=4e-5, drag=2.1e-10, thermal_resistance=22.0, heat_capacity=2.0, hottest=120.0), 2e-5),
    "mover_vibration_coin": (_M + "BrushedMotor", "Vibration motor, coin of 10 mm, 3 V", ACTUATORS, "buzz", "A weight off its centre: 12000 rpm, 60 to 100 mA. A pin of a processor cannot feed it.",
                             _of("erm_coin_10mm_3v", "voltage", "kind", "mass", "radius", "body_mass", unbalance=2e-7, thermal_resistance=120.0, heat_capacity=0.5), 2e-5),
    "mover_servo_sg90": (_PLANTS + "RCServo", "Hobby servo SG90, 9 g", ACTUATORS, "servo", "1.8 kg·cm and 60 degrees in 0.1 s at 4.8 V; about 0.65 A when it is held.",
                         dict(supply=4.8, resistance=7.4, kt=0.00195, gear_ratio=220.0, gear_efficiency=0.63, motor_inertia=1.2e-8, load_inertia=5e-5, coulomb_friction=0.012), 1e-4),
    "mover_servo_mg996r": (_PLANTS + "RCServo", "Hobby servo MG996R, metal gears", ACTUATORS, "servo", "9.4 kg·cm at 4.8 V, 2.5 A when it is held at 6 V: never from the 5 V pin of a board.",
                           dict(supply=6.0, resistance=2.4, kt=0.00268, gear_ratio=270.0, gear_efficiency=0.636, motor_inertia=4e-8, load_inertia=3e-4, coulomb_friction=0.05), 1e-4),
    "mover_servo_fs90r": (_M + "ContinuousServo", "Continuous servo FS90R", ACTUATORS, "servo", "The pulse sets the speed, 130 rpm at 6 V. It creeps at 1.5 ms until its centre is trimmed.", {}, 1e-4),
    "mover_servo_bus": (_M + "BusServo", "Serial bus servo STS3215, 12 V", ACTUATORS, "servo", "30 kg·cm, 45 rpm, many on one wire, and it tells its position, load, voltage and temperature. Each needs a number of its own.", {}, 1e-4),
    "mover_bus_master": (_M + "BusServoMaster", "Program for serial bus servos", ACTUATORS, "servos", "What the processor does with the wire: it sends the goals and reads the servos back.", {}, 1e-3),
    "mover_stepper_28byj": (_M + "StepperMotor", "Geared stepper 28BYJ-48, 5 V", ACTUATORS, "stepper", "32 steps and gears of 63.684 to 1: 2037.9 steps a turn, not 2048. Its coils of 50 ohm are simply switched.",
                            dict(steps_per_turn=32, resistance=50.0, inductance=0.015, holding=0.002, rated_current=0.082, detent=1.2e-4, inertia=8e-8, friction=2.5e-6, coulomb=8e-5, gear_ratio=63.68395,
                                 efficiency=0.6, supply=5.0, thermal_resistance=60.0, heat_capacity=15.0), 1e-4),
    "mover_stepper_nema17": (_M + "StepperMotor", "Stepper NEMA 17, 1.7 A (17HS4401)", ACTUATORS, "stepper", "200 steps a turn, 0.4 N·m at rest. The faster it turns, the less torque is left; the supply's voltage decides from where.", {}, 2e-5),
    "mover_outrunner_2212": (_MOTORS + "BLDC", "Outrunner 2212, 920 KV, with a propeller", ACTUATORS, "motor", "920 rpm for each volt without load. With a 9.4-inch propeller on 3 cells about 10 A.",
                             dict(drive="six_step", voltage=11.1, pole_pairs=7, resistance=0.071, inductance=3e-5, ke=0.00519, inertia=4e-5, friction=1e-6, coulomb=0.004, drag=1.7e-7), 4e-5),
    "mover_gimbal_2804": (_MOTORS + "PMSM", "Gimbal motor GM2804", ACTUATORS, "motor", "14 poles, wound with thin wire for torque at standstill: slow, smooth, without gears.",
                          dict(drive="inverter", voltage=12.0, pole_pairs=7, resistance=2.8, ld=1.2e-3, lq=1.2e-3, flux=0.0052, inertia=8e-6, friction=1e-5, coulomb=0.002, max_current=2.0), 2e-5),
    "mover_linear_12v": (_M + "LinearActuator", "Linear actuator, 12 V, 100 mm", ACTUATORS, "actuator", "10 mm/s, up to about 1000 N, switches at both ends inside. Its screw holds the load without current.", {}, 1e-4),
    "mover_solenoid": (_M + "Solenoid", "Push-pull solenoid JF-0530B, 12 V", ACTUATORS, "solenoid", "10 mm, 5 N near its end. Shops write 0.3 A, buyers measure 0.9 A: this one has 13 ohm. Held on it overheats.", {}, 5e-5),
    "mover_pump": (_M + "Pump", "Water pump, 12 V, 240 L/h", ACTUATORS, "pump", "Lifts water 3 m at most. Without water nothing cools its seal.", {}, 1e-4),
    "mover_valve": (_M + "SolenoidValve", "Water valve 1/2 inch, 12 V, pilot operated", ACTUATORS, "valve", "Closed without current; 0.32 A. It needs 0.2 bar across it to open, and lets water through one way only.", {}, 1e-4),
    "mover_valve_direct": (_M + "SolenoidValve", "Water valve, 12 V, direct acting", ACTUATORS, "valve", "Opens without any pressure, for a tank that stands above it: a smaller hole and twice the current.",
                           dict(kind="direct", resistance=18.0, most=3.0, flow_factor=0.25), 1e-4),
    "mover_single_phase": (_M + "SinglePhaseMotor", "Single-phase motor, 0.55 kW, 230 V", ACTUATORS, "motor", "Two windings, a capacitor of 25 µF and one of 120 µF for the start, 4 poles. It starts with several times its running current.", {}, 5e-5),
    "mover_three_phase": (_MOTORS + "InductionMotor", "Three-phase motor, 0.75 kW, for a frequency converter", ACTUATORS, "motor", "4 poles: 1500 rpm of the field at 50 Hz, about 1400 under load.",
                          _of("induction_0_75kw_4p_400v", "drive", drive="vf", boost=20.0), 5e-5),
    "mover_servo_400w": (_MOTORS + "PMSM", "Industrial servo motor, 400 W", ACTUATORS, "motor", "3000 rpm, 1.27 N·m, for a drive that closes its loops.", _of("pmsm_servo_400w", "drive", drive="foc"), 5e-5),
    # -- belts --
    "belt_gt2": (_B + "BeltDrive", "Toothed belt GT2, 20 to 60 teeth", BELTS, "belt", "Two pulleys, 3:1, belt of 6 mm. It keeps its place until the pull is too much; then it jumps a tooth.", {}, 1e-4),
    "belt_flat": (_B + "BeltDrive", "Flat or round belt, 20 to 60 mm", BELTS, "belt", "Smooth: it slips when it is asked for too much, which protects the motor, and creeps a little always.",
                  dict(kind="smooth", pulley_in=0.02, pulley_out=0.06, centres=0.12, stiffness=3e3, tension=15.0, friction_factor=0.6, belt_mass=0.015, loss=0.003), 1e-4),
    "belt_v": (_B + "BeltDrive", "V-belt of a machine, 63 to 160 mm", BELTS, "belt", "Its groove wedges it in, so it holds about three times as much as a flat one. For a motor of 0.75 kW.",
               dict(kind="smooth", pulley_in=0.063, pulley_out=0.16, centres=0.35, stiffness=6e4, damping=60.0, tension=180.0, friction_factor=1.5, belt_mass=0.1, loss=0.06, motor_inertia=2.5e-3, load_inertia=0.03,
                    load_damping=2e-3, coulomb_friction=0.1), 1e-4),
    "belt_axis": (_B + "BeltAxis", "Belt axis with a carriage, GT2", BELTS, "axis", "A carriage on a loop of belt, as in a printer or laser cutter. It swings after a fast move, and more the further it is from the motor.", {}, 1e-4),
    # -- drivers --
    "driver_irfz44n": (_D + "LowSideSwitch", "MOSFET IRFZ44N", DRIVERS, "mosfet", "The one in every kit, made for 10 V at its gate: from a 3.3 V pin it is barely on, starves the motor and gets hot.",
                       dict(threshold=3.0, on_resistance=0.018, rated_gate=6.0, transconductance=7.2, breakdown=55.0), 1e-4),
    "driver_irlz44n": (_D + "LowSideSwitch", "MOSFET IRLZ44N, logic level", DRIVERS, "mosfet", "Opens from 1.5 V: on with a 3.3 V pin, though its maker promises nothing below 4 V.",
                       dict(threshold=1.5, on_resistance=0.025, rated_gate=5.0, transconductance=8.8, breakdown=55.0), 1e-4),
    "driver_ao3400": (_D + "LowSideSwitch", "MOSFET AO3400A, small", DRIVERS, "mosfet", "As large as a grain of rice, 24 mohm at 2.5 V: for loads of a few amperes.",
                      dict(threshold=1.05, on_resistance=0.024, rated_gate=2.5, transconductance=95.0, breakdown=30.0, thermal_resistance=125.0, heat_capacity=0.02, hottest=150.0), 1e-4),
    "driver_l298n": (_D + "HBridge", "H-bridge L298N", DRIVERS, "bridge", "Bipolar transistors: it keeps about 2 V for itself and turns them into heat.",
                     dict(drop=1.2, on_resistance=0.6, idle=0.03, lowest=5.0, peak=3.0, thermal_resistance=16.0, heat_capacity=20.0, hottest=140.0), 1e-4),
    "driver_tb6612": (_D + "HBridge", "H-bridge TB6612FNG", DRIVERS, "bridge", "0.5 ohm in all, 1.2 A for each motor, 3.2 A for a moment.", dict(on_resistance=0.5, peak=3.2, thermal_resistance=90.0, hottest=175.0), 1e-4),
    "driver_drv8833": (_D + "HBridge", "H-bridge DRV8833", DRIVERS, "bridge", "Up to 10.8 V and 1.5 A for each motor: for small robots on batteries.", dict(on_resistance=0.36, peak=3.0, lowest=2.7, thermal_resistance=80.0, hottest=150.0), 1e-4),
    "driver_drv8871": (_D + "HBridge", "H-bridge DRV8871", DRIVERS, "bridge", "6.5 to 45 V, limits the current by itself at 3.6 A or below.", dict(on_resistance=0.565, limit=3.0, lowest=6.5, thermal_resistance=41.0, hottest=175.0), 1e-4),
    "driver_bts7960": (_D + "HBridge", "H-bridge BTS7960, 43 A", DRIVERS, "bridge", "Two half-bridges of 16 mohm in all: for linear actuators, wipers and wheelchair motors.",
                       dict(on_resistance=0.016, limit=40.0, lowest=5.5, thermal_resistance=12.0, heat_capacity=15.0, hottest=150.0), 1e-4),
    "driver_uln2003": (_D + "StepperDriver", "Stepper driver ULN2003", DRIVERS, "driver", "Seven transistors that switch the coils of a 28BYJ-48. No current limit: the coils have to bear the supply.",
                       dict(kind="switches", microsteps=2, coil=50.0, drop=0.9, lowest=3.0, most=0.5, bare_current=0.5, on_resistance=2.0), 1e-4),
    "driver_a4988": (_D + "StepperDriver", "Stepper driver A4988", DRIVERS, "driver", "The screw sets the current: vref / (8 · 0.1 ohm). About 1 A without a heat sink; above that it switches off, hot. Too little and the motor loses steps.",
                     dict(vref=0.72, gain=8.0, sense=0.1, most=2.0, microsteps=16, on_resistance=0.64, bare_current=1.0, lowest=8.0), 1e-4),
    "driver_drv8825": (_D + "StepperDriver", "Stepper driver DRV8825", DRIVERS, "driver", "Current = 2 · vref on the usual board, about 1.5 A without a heat sink, up to 45 V and 1/32 steps.",
                       dict(vref=0.65, gain=5.0, sense=0.1, most=2.5, microsteps=32, on_resistance=0.4, bare_current=1.5, lowest=8.2, hottest=160.0), 1e-4),
    "driver_esc_30a": (_D + "SpeedController", "Brushless speed controller (ESC), 30 A", DRIVERS, "esc", "Takes the pulse of a servo. It arms only after a second of the stop pulse.", dict(limit=30.0, cutoff=9.0), 1e-4),
    "driver_simplefoc": (_D + "FocDriver", "Three-phase driver with SimpleFOC", DRIVERS, "foc", "Holds an angle, a speed or a torque of a gimbal motor, or gives a knob clicks that are only software.", {}, 1e-3),
    "driver_relay_5v": (_D + "Contact", "Relay module, 5 V, 10 A", DRIVERS, "relay", "For small loads. The inrush of a motor welds its contacts, and then the motor cannot be switched off.", dict(weld_current=15.0), 1e-4),
    "driver_contactor": (_D + "Contact", "Contactor, 230 V coil", DRIVERS, "contactor", "Made to switch motors. Its coil takes more than a pin gives: a relay switches the coil.",
                         dict(coil_voltage=230.0, coil_resistance=8000.0, delay=0.015, weld_current=120.0), 1e-4),
    "driver_overload": (_D + "OverloadRelay", "Motor overload relay", DRIVERS, "overload", "Warms up like the motor and opens the contactor before the motor burns. Set it to the current on the name plate.", {}, 1e-3),
    "driver_vfd": (_D + "FrequencyConverter", "Frequency converter (VFD), 0.75 kW, 400 V", DRIVERS, "vfd", "Ramps a three-phase motor to any speed; from pins, or over RS-485 with the registers of Delta's drives.", {}, 1e-3),
    "driver_vfd_master": (_D + "ConverterMaster", "Program for a frequency converter (Modbus)", DRIVERS, "program", "What the processor does on RS-485: run, stop, the frequency, and it reads back how the motor runs.", {}, 1e-3),
    "driver_servo_drive": (_D + "ServoDrive", "Industrial servo drive, 400 W", DRIVERS, "drive", "Takes steps as a stepper driver does, but watches the encoder: falls it too far behind, it stops with an alarm.", {}, 1e-3),
    "driver_direction": (_P + "DirectionPins", "Program: speed and direction for an H-bridge", DRIVERS, "program", "-1 to 1 as the two PWM pins of an H-bridge.", {}, 1e-3),
    "driver_ramp": (_P + "StepRamp", "Program: steps with a ramp", DRIVERS, "ramp", "A step rate that grows slowly, as AccelStepper gives it.", {}, 1e-3),
    "driver_pump_guard": (_P + "PumpProgram", "Program: pump with level switch and time limit", DRIVERS, "program", "Stops the pump before it runs dry.", {}, 1e-3),
    "mover_brake": (_P + "Brake", "Brake on a shaft", ACTUATORS, "brake", "A load that holds against the motion and gives none at rest: a saw, a conveyor, a hand.", {}, 1e-3),
    "mover_tank": (_P + "Tank", "Water tank", ACTUATORS, "tank", "An open tank: what comes in, what goes out, its level and the pressure at its bottom.", {}, 1e-3),
    # -- power supplies --
    "supply_bench": (_S + "PowerSupply", "Bench supply, 0 to 30 V, 5 A", SUPPLIES, "supply", "Set voltage and limit; at the limit it holds the current and the voltage falls.", {}, 1e-4),
    "supply_usb": (_S + "PowerSupply", "USB supply, 5 V, 2 A", SUPPLIES, "supply", "With a cable of 0.12 ohm. Too much current and it switches off and tries again.",
                   dict(voltage=5.1, limit=2.0, resistance=0.12, capacitance=4.7e-4, at_limit="hiccup"), 1e-4),
    "supply_wall_12v": (_S + "PowerSupply", "Wall adapter, 12 V, 2 A", SUPPLIES, "supply", "Too much current and it switches off and tries again every second.", dict(voltage=12.0, limit=2.4, resistance=0.08, capacitance=1e-3, at_limit="hiccup"), 1e-4),
    "supply_psu_24v": (_S + "PowerSupply", "Switching supply, 24 V, 10 A", SUPPLIES, "supply", "The metal box of a 3-D printer or a control cabinet.", dict(voltage=24.0, limit=11.0, resistance=0.02, capacitance=4.7e-3), 1e-4),
    "supply_lipo_3s": (_S + "Battery", "LiPo battery, 3 cells, 2200 mAh", SUPPLIES, "battery", "12.6 V when full, 24 mohm in all: it gives tens of amperes without a fuss, also into a short.", {}, 1e-4),
    "supply_lipo_1s": (_S + "Battery", "LiPo cell, 500 mAh", SUPPLIES, "battery", "3.7 V, the battery of a small drone; its protection opens at 3 V.", dict(cells=1, capacity=0.5, cell_resistance=0.04, cutoff=3.0, limit=10.0), 1e-4),
    "supply_18650_2s": (_S + "Battery", "Two 18650 cells in series", SUPPLIES, "battery", "8.4 V when full, 2.6 Ah, for robots on wheels.", dict(chemistry="li-ion", cells=2, capacity=2.6, cell_resistance=0.05, cutoff=2.5, limit=8.0), 1e-4),
    "supply_aa_4": (_S + "Battery", "Four AA cells, alkaline", SUPPLIES, "battery", "6.3 V when new; 0.15 ohm for each cell, more as they empty.", dict(chemistry="alkaline", cells=4, capacity=2.2, cell_resistance=0.15, slow=0.8), 1e-4),
    "supply_9v_block": (_S + "Battery", "9 V block", SUPPLIES, "battery", "Six tiny cells with 1.7 ohm in all: for a radio, not for a motor. Its voltage breaks down.",
                        dict(chemistry="alkaline", cells=6, capacity=0.5, cell_resistance=0.28, slow=1.0), 1e-4),
    "supply_lead_12v": (_S + "Battery", "Lead battery, 12 V, 7 Ah", SUPPLIES, "battery", "Six cells, 25 mohm in all.", dict(chemistry="lead", cells=6, capacity=7.0, cell_resistance=0.004), 1e-4),
    "supply_buck_5v": (_S + "Converter", "Step-down converter, 5 V, 3 A (LM2596)", SUPPLIES, "buck", "5 V for servos from a battery or 12 V, at about 80 %.", dict(efficiency=0.8, dropout=1.5, idle=0.008), 1e-4),
    "supply_7805": (_S + "Converter", "Linear regulator 7805, 5 V", SUPPLIES, "regulator", "Burns what is left over: 7 W for each ampere from 12 V. Without a heat sink it switches off.",
                    dict(kind="linear", limit=1.5, dropout=2.0, thermal_resistance=60.0, heat_capacity=1.5), 1e-4),
    "supply_mains_230": (_S + "Mains", "Socket, 230 V, with a breaker of 16 A", SUPPLIES, "mains", "One phase. Its breaker trips at once at a short, and slowly at too much load.", {}, 1e-3),
    "supply_mains_400": (_S + "Mains", "Three-phase connection, 400 V, 16 A", SUPPLIES, "mains", "Its breaker of type C lets motors start.", dict(voltage=400.0, magnetic=10.0), 1e-3),
    "supply_esp32": (_S + "BoardOnSupply", "ESP32 board on its supply", SUPPLIES, "board", "It restarts when its 5 V break down, and its pins float while it does. Wire the program's outputs through it.", {}, 1e-4),
}
WIRE, RS485 = "servo_wire", "rs485"            # the shared lines: parts that are put down together are on one
_TOPICS = {"BusServo": WIRE, "BusServoMaster": WIRE, "FrequencyConverter": RS485, "ConverterMaster": RS485}
_ICONS = {ACTUATORS: "gear", DRIVERS: "chip", SUPPLIES: "circuit", BELTS: "gear"}


def parts(make: Any) -> list[dict[str, Any]]:
    """As library parts; ``make`` is parts._plant_part."""
    from ..adapters.python_model import load_plant_class
    out = []
    for ident, (reference, name, category, base, text, parameters, step) in PARTS.items():
        cls, topic = load_plant_class(reference), _TOPICS.get(reference.rpartition(":")[2])
        icon = "servo" if base == "servo" else _ICONS[category]
        part = make(reference, ident, name, category, "mechanical" if category == BELTS else "electrical", icon, text, {"tx": topic, "rx": topic} if topic else None)
        part["parameters"] = {**part["parameters"], **copy.deepcopy(parameters)}
        options = part["template"]["options"]
        options.update(parameters=copy.deepcopy(parameters), max_step=step, control=ident)       # document.py tells the part by it
        if hasattr(cls, "port_names"):
            ins, outs = cls.port_names(part["parameters"])
            part["ports"] = [p for p in part["ports"] if p.get("kind") == "event" or p["name"] in (*ins, *outs)]
        part["nodeBase"] = base
        out.append(part)
    return out


UNITS: dict[str, dict[str, str]] = {}


def _units() -> None:
    from . import belts, drivers, movers, programs, supplies
    for module in (movers, drivers, supplies, programs, belts):
        UNITS.update(module.UNITS)


_units()


# -- ready-wired sets ----------------------------------------------------------------------------------------------------------
def _knob(name: str, low: float, high: float, value: float, unit: str = "", step: float = 0) -> dict[str, Any]:
    return {"name": name, "part": "slider", "set": {"minimum": low, "maximum": high, "value": value, "unit": unit, "step": step}}


def _set(name: str, text: str, knobs: list[dict[str, Any]], members: dict[str, Any], wires: str, scope: str, step: float = 5e-4) -> dict[str, Any]:
    """``wires``: "a.x > b.y, …"; ``scope``: the pins of its four channels. An actuator brings its 3-D body along."""
    rows = [*knobs]
    for member, part in members.items():
        ident, values = part if isinstance(part, tuple) else (part, {})
        rows.append({"name": member, "part": ident, "set": values})
    pairs = [tuple(end.strip() for end in wire.split(">")) for wire in wires.split(",") if wire.strip()]
    rows.append({"name": "scope", "part": "oscilloscope"})
    pairs += [(pin, f"scope.{channel}") for pin, channel in zip(scope.split(), "ABCD")]
    return {"kind": "system", "name": name, "description": text, "step": step, "values": [], "members": rows, "wires": [{"a": a, "b": b} for a, b in pairs], "pins": []}


_COIL = "supply.voltage > driver.supply, driver.voltage > load.voltage, driver.conducts > load.conducts, load.current > driver.current, driver.supply_current > supply.load1"


def sets() -> list[dict[str, Any]]:
    """The eighteen actuators of "18 Motors & Actuators Explained" (Technifyi, 2026), each with a driver and a supply that fit, and what goes wrong when they do not."""
    return [
        _set("DC motor set", "Brushed DC motor. MOSFET with a flyback diode, 12 V. An IRFZ44N in its place is barely on at 3.3 V: hold the shaft with it and it stalls. Take the diode away (diode 0) and hold the shaft: the MOSFET dies, and then the motor cannot be switched off.",
             [_knob("speed", 0, 1, 0.6), _knob("hold", 0, 0.05, 0, "N*m")], {"supply": "supply_wall_12v", "driver": "driver_irlz44n", "load": "mover_dc_385"},
             f"speed.value > driver.duty, hold.value > load.brake, {_COIL}", "load.rpm load.current driver.temperature supply.voltage"),
        _set("Gear motor set", "Geared motor. H-bridge TB6612FNG on two 18650 cells. The slider goes both ways; hold the wheel with load and watch the current that sizes the driver.",
             [_knob("speed", -1, 1, 0.7), _knob("hold", 0, 0.12, 0, "N*m")], {"supply": "supply_18650_2s", "sign": "driver_direction", "driver": "driver_tb6612", "load": "mover_tt_gear"},
             f"speed.value > sign.value, sign.forwards > driver.in1, sign.backwards > driver.in2, hold.value > load.brake, {_COIL}", "load.rpm load.current driver.temperature driver.fault"),
        _set("Drone motor set", "Coreless drone motor. A small MOSFET at 20 kHz on one LiPo cell. The motor warms within a minute: it has no iron that takes the heat.",
             [_knob("speed", 0, 1, 0.8)], {"supply": "supply_lipo_1s", "driver": ("driver_ao3400", {"frequency": 20000}), "load": "mover_coreless_8520"},
             f"speed.value > driver.duty, {_COIL}", "load.rpm load.current load.temperature supply.voltage"),
        _set("Vibration set", "Vibration motor. Too much for a pin, so a small MOSFET switches it from 3.3 V.",
             [_knob("strength", 0, 1, 1)], {"supply": ("supply_bench", {"voltage": 3.3, "limit": 0.5}), "driver": "driver_ao3400", "load": "mover_vibration_coin"},
             f"strength.value > driver.duty, {_COIL}", "load.force load.rpm load.current supply.voltage"),
        _set("Servo set", "Hobby servo on the board's 5 V. An MG996R on the same USB supply as the ESP32, over a long thin cable (1.2 ohm). Move the slider quickly: the voltage breaks down, the board restarts and its pulse is gone. A supply of its own for the servo ends that.",
             [_knob("angle", 600, 2400, 1500, "us")], {"supply": ("supply_usb", {"resistance": 1.2}), "board": ("supply_esp32", {"takes": 0.24}), "servo": "mover_servo_mg996r"},
             "angle.value > board.pulse, board.pulse_out > servo.pulse_width, supply.voltage > board.supply, supply.voltage > servo.supply, board.current > supply.load1, servo.supply_current > supply.load2",
             "servo.angle_deg supply.voltage board.restarts servo.supply_current"),
        _set("Endless servo set", "Continuous servo. The pulse is a speed. At 1500 µs it creeps: move the slider until it stands, that is its trim.",
             [_knob("pulse", 1000, 2000, 1500, "us")], {"supply": ("supply_usb", {}), "servo": "mover_servo_fs90r"},
             "pulse.value > servo.pulse, supply.voltage > servo.supply, servo.current > supply.load1", "servo.rpm servo.current supply.voltage servo.angle"),
        _set("Bus servo set", "Three serial bus servos. One wire for three servos, each with its number. Give two of them the same unit and nobody understands them any more: garbled counts.",
             [_knob("first", -90, 90, 40, "deg"), _knob("second", -90, 90, -30, "deg"), _knob("third", -90, 90, 60, "deg")],
             {"supply": ("supply_bench", {"voltage": 12, "limit": 8}), "program": "mover_bus_master", "one": ("mover_servo_bus", {"unit": 1}), "two": ("mover_servo_bus", {"unit": 2}), "three": ("mover_servo_bus", {"unit": 3})},
             "first.value > program.goal1, second.value > program.goal2, third.value > program.goal3, supply.voltage > one.supply, supply.voltage > two.supply, supply.voltage > three.supply, "
             "one.current > supply.load1, two.current > supply.load2, three.current > supply.load3", "program.position1 program.position2 program.position3 program.garbled", 1e-3),
        _set("Geared stepper set", "Geared stepper 28BYJ-48. ULN2003 and 5 V. Faster than about 800 half steps a second it only hums, and lost counts what nobody would notice.",
             [_knob("rate", -1500, 1500, 600, "1/s")], {"supply": "supply_usb", "driver": "driver_uln2003", "motor": "mover_stepper_28byj"},
             "rate.value > driver.rate, supply.voltage > driver.supply, driver.a > motor.a, driver.b > motor.b, driver.motor_supply > motor.motor_supply, motor.power > driver.motor_power, driver.supply_current > supply.load1",
             "motor.rpm motor.lost motor.ia supply.voltage", 2e-4),
        _set("NEMA 17 set", "Stepper NEMA 17. A4988 on 12 V. vref is the screw: 0.72 V are 0.9 A. Too low and the load wins, too high and the driver switches off, hot.",
             [_knob("rate", -40000, 40000, 6400, "1/s"), _knob("vref", 0.1, 1.6, 0.72, "V"), _knob("load", 0, 0.4, 0.05, "N*m")],
             {"supply": "supply_wall_12v", "driver": "driver_a4988", "ramp": "driver_ramp", "motor": "mover_stepper_nema17"},
             "rate.value > ramp.wish, ramp.rate > driver.rate, vref.value > driver.vref, load.value > motor.brake, supply.voltage > driver.supply, driver.a > motor.a, driver.b > motor.b, driver.motor_supply > motor.motor_supply, "
             "motor.power > driver.motor_power, driver.supply_current > supply.load1", "motor.rpm motor.lost driver.temperature motor.ia", 1e-4),
        _set("Brushless set", "Brushless motor with a speed controller. A 920 KV outrunner with its propeller on 3 LiPo cells. Start with the throttle above 1000 µs and the controller does not arm: pull it down for a second first.",
             [_knob("throttle", 1000, 2000, 1000, "us")], {"battery": "supply_lipo_3s", "esc": "driver_esc_30a", "motor": "mover_outrunner_2212"},
             "throttle.value > esc.pulse, battery.voltage > esc.supply, esc.duty > motor.duty, esc.voltage > motor.supply, motor.current > esc.current, esc.supply_current > battery.load1",
             "motor.rpm esc.supply_current battery.voltage esc.armed", 2e-4),
        _set("Haptic knob set", "Gimbal motor as a knob with clicks. Field-oriented control as SimpleFOC does it. The hand turns the motor, and it gives twelve clicks a turn that are only software. Other modes: angle, speed, torque.",
             [_knob("hand", -0.2, 0.2, 0, "N*m")], {"supply": "supply_wall_12v", "driver": ("driver_simplefoc", {"mode": "knob"}), "fingers": "mover_brake", "motor": "mover_gimbal_2804"},
             "hand.value > fingers.push, motor.speed > fingers.speed, fingers.load > motor.load, supply.voltage > driver.supply, supply.voltage > motor.supply, driver.a > motor.a, driver.b > motor.b, driver.c > motor.c, motor.angle > driver.angle, "
             "motor.power > driver.motor_power, driver.supply_current > supply.load1", "motor.angle motor.torque driver.voltage supply.voltage", 2e-4),
        _set("Linear actuator set", "Linear actuator. BTS7960 on a 12 V lead battery. It stops at its own end switches; the current falls to nothing there, and that is all that the driver knows.",
             [_knob("move", -1, 1, 1), _knob("force", 0, 1500, 300, "N")], {"supply": "supply_lead_12v", "sign": "driver_direction", "driver": "driver_bts7960", "load": "mover_linear_12v"},
             f"move.value > sign.value, sign.forwards > driver.in1, sign.backwards > driver.in2, force.value > load.force, {_COIL}", "load.position load.current load.at_end supply.voltage"),
        _set("Solenoid set", "Solenoid. MOSFET with a diode, 12 V. Leave it on and watch the temperature; 0.4 of the duty is enough to hold it once it is in.",
             [_knob("pull", 0, 1, 1)], {"supply": "supply_wall_12v", "driver": "driver_irlz44n", "load": "mover_solenoid"},
             f"pull.value > driver.duty, {_COIL}", "load.position load.current load.temperature load.force", 2e-4),
        _set("Pump set", "Water pump with a tank. The pump empties a tank of 5 L into a higher one. When the tank is empty it runs dry, its seal gets hot, and it is stuck for good: the level switch has to stop it.",
             [_knob("run", 0, 1, 1), _knob("guard", 0, 1, 0, "", 1)], {"supply": "supply_wall_12v", "tank": "mover_tank", "program": "driver_pump_guard", "driver": "driver_irlz44n", "load": "mover_pump"},
             f"run.value > program.run, guard.value > program.guard, tank.level > program.level, program.duty > driver.duty, load.flow > tank.out, tank.level > load.level, {_COIL}",
             "load.flow tank.level load.seal_temperature load.current"),
        _set("Valve set", "Water valve. A pilot valve needs 0.2 bar: from the tap it opens, from a tank on the table (pressure 0.05) it only clicks.",
             [_knob("open", 0, 1, 1, "", 1), _knob("pressure", 0, 6, 3, "bar")], {"supply": "supply_wall_12v", "driver": "driver_irlz44n", "load": "mover_valve"},
             f"open.value > driver.duty, pressure.value > load.pressure, {_COIL}", "load.flow load.current load.opening load.temperature"),
        _set("Mains motor set", "Single-phase motor with relay, contactor and overload. The pin switches a relay, the relay the coil of a contactor, the contactor the motor. Put the motor on the small relay alone and its inrush welds the contacts.",
             [_knob("run", 0, 1, 1, "", 1), _knob("load", 0, 8, 2, "N*m")],
             {"mains": "supply_mains_230", "five": "supply_usb", "relay": "driver_relay_5v", "overload": ("driver_overload", {"setting": 4.5}), "contactor": "driver_contactor", "motor": "mover_single_phase"},
             "run.value > overload.command, overload.allowed > relay.command, five.voltage > relay.coil_supply, relay.coil_current > five.load1, mains.voltage > relay.line, relay.voltage > contactor.coil_supply, relay.closed > contactor.command, "
             "contactor.coil_current > relay.current, mains.voltage > contactor.line, contactor.voltage > motor.voltage, motor.current > contactor.current, motor.current > overload.current, contactor.line_current > mains.load1, "
             "relay.line_current > mains.load2, load.value > motor.brake",
             "motor.rpm motor.current overload.heat motor.temperature"),
        _set("Three-phase set", "Three-phase motor on a frequency converter. Modbus over RS-485: the program writes run and the frequency and reads back. 1500 rpm of the field at 50 Hz, and the motor stays behind it under load.",
             [_knob("run", 0, 1, 1, "", 1), _knob("frequency", 0, 60, 50, "Hz"), _knob("load", 0, 8, 3, "N*m")],
             {"mains": "supply_mains_400", "program": "driver_vfd_master", "vfd": ("driver_vfd", {"control": "modbus"}), "brake": "mover_brake", "motor": "mover_three_phase"},
             "run.value > program.run, frequency.value > program.wish, mains.voltage > vfd.supply, vfd.frequency > motor.frequency, motor.current > vfd.motor_current, motor.power > vfd.motor_power, vfd.supply_current > mains.load1, "
             "load.value > brake.torque, motor.speed > brake.speed, brake.load > motor.load", "motor.rpm vfd.frequency motor.current program.fault"),
        _set("Servo drive set", "Industrial servo. Steps in, as for a stepper, but the drive watches the encoder. Too much load and it does not lose steps: it stops with an alarm.",
             [_knob("rate", -500000, 500000, 100000, "1/s"), _knob("load", 0, 6, 0.6, "N*m")], {"mains": "supply_mains_230", "ramp": ("driver_ramp", {"ramp": 2000000}), "drive": "driver_servo_drive", "brake": ("mover_brake", {"slow": 60}), "motor": "mover_servo_400w"},
             "rate.value > ramp.wish, ramp.rate > drive.rate, load.value > brake.torque, motor.speed > brake.speed, brake.load > motor.load, mains.voltage > drive.supply, drive.iq_ref > motor.iq_ref, drive.bus > motor.supply, motor.angle > drive.angle, motor.speed > drive.speed, "
             "motor.power > drive.motor_power, drive.supply_current > mains.load1", "motor.rpm drive.position_error motor.iq drive.alarm", 2.5e-4),
    ]
