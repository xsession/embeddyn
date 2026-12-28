"""The guided identifier: what to measure on each kind of actuator, and what follows from it.

``KINDS`` holds the steps as the Lab shows them. ``work_out(kind, answers)`` gives every value of the library's model, each with
where it comes from: ``measured`` (with an error, from how well such instruments read), or ``estimated`` (from the library's part,
made larger or smaller with what is known). ``answers``: {step: {field: number}} or {step: {"rows": [{column: number}, ...]}}.
"""
from __future__ import annotations

import math
from typing import Any, Callable

TAU = 2 * math.pi
GRAM = 9.80665e-3                                            # N that a scale calls one gram
COPPER = 0.0039                                              # 1/K


class IdentifyError(ValueError):
    pass


def field(ident: str, label: str, unit: str = "", error: float = 0.02, hint: str = "", choices: list[list[str]] | None = None, zero: bool = False) -> dict[str, Any]:
    """``error``: how far such a reading is off, as a share of it (about one standard deviation)."""
    return {"id": ident, "label": label, "unit": unit, "error": error, "hint": hint, "choices": choices, "zero": zero}


def step(ident: str, title: str, picture: str, needs: str, how: list[str], fields: list[dict[str, Any]], gives: str, rows: int = 0, need: bool = False) -> dict[str, Any]:
    """``rows``: how many lines the table of measurements starts with; 0: single values. ``need``: without it there is no result."""
    return {"id": ident, "title": title, "picture": picture, "needs": needs, "how": how, "fields": fields, "gives": gives, "rows": rows, "need": need}


VOLT, AMP = field("volts", "Voltage", "V", 0.01), field("amps", "Current", "A", 0.02)
LEVER = [field("lever", "Lever, shaft to scale", "mm", 0.02), field("grams", "Scale shows", "g", 0.03)]
HEAT = step("heat", "How warm it gets", "heat", "supply, multimeter",
            ["Measure the winding cold.", "Let it work with a steady current for 20 minutes or more.", "Disconnect it and measure the winding again within some seconds."],
            [field("cold", "Winding, cold", "Ω", 0.01), field("warm", "Winding, warm", "Ω", 0.01), AMP], "thermal resistance")
OHMS = step("ohms", "Resistance of the winding", "ohm", "multimeter",
            ["Nothing else is connected to the motor.", "Touch the two probes together: that is what the leads have.",
             "Measure between the motor's wires. Turn the shaft a little and measure again, three to five times: the brushes make a difference."],
            [field("ohms", "Resistance", "Ω", 0.03), field("leads", "Leads alone", "Ω", 0.05, zero=True)], "winding resistance", rows=3)
HELD = step("held", "Current with the shaft held", "held", "supply with a current limit, multimeter",
            ["Hold the shaft so that it cannot turn, with pliers or a clamp. Use a low voltage: a tenth to a third of the usual one.",
             "Read voltage at the motor and current within two seconds, then switch off: it gets hot fast.", "Do it at two or three voltages."],
            [VOLT, AMP], "winding resistance with its brushes, better than with the multimeter", rows=2)
RUNDOWN = step("inertia", "How fast it stops or starts", "rundown", "phone (slow motion or a recording of the sound)",
               ["Let it run free, then open one wire (do not short it) and take the time until it stands still. A slow-motion video or the pitch in a sound recording shows it.",
                "Or take the time from switching on until it has 63 % of its final speed. One of the two is enough."],
               [field("stop", "Runs on for", "ms", 0.08, "from the free speed of the step before, at the highest voltage"), field("start", "To 63 % of its speed", "ms", 0.08)], "inertia")
COIL = step("coil", "Inductance of the winding", "coil", "LCR meter, or an oscilloscope",
            ["Set the LCR meter to 1 kHz and hold the shaft still.", "Or: switch a voltage on with the shaft held and take the time until the current is at 63 % of its end value."],
            [field("henry", "Inductance", "mH", 0.05), field("tau", "Current to 63 %", "ms", 0.08)], "inductance")
GEAR = step("gear", "Gear ratio", "turns", "a pen",
            ["Mark the motor's own shaft (often open at the back) and the output shaft.", "Turn the output shaft by hand a known number of turns and count those of the motor.",
             "If you cannot see the motor's shaft leave this open: motor and gears are then one motor, seen from the output."],
            [field("motor", "Turns of the motor", "", 0.004), field("output", "Turns of the output", "", 0.0)], "gear ratio")

TENSION = step("tension", "Tension of the belt", "belt", "phone with a tuner app, scale",
               ["Pluck the free span like a string, with everything standing still, and read its tone with a tuner app near it.",
                "Weigh a piece of the same belt, or take its weight for a metre from the data sheet (a GT2 belt of 6 mm has about 8 g)."],
               [field("hertz", "Tone of the span", "Hz", 0.02), field("weight", "A metre of belt weighs", "g", 0.05), field("span", "Length of the plucked span, if it is another one", "mm", 0.01)], "tension")
KINDS: dict[str, dict[str, Any]] = {
    "brushed": {
        "name": "DC motor, with or without gears", "about": "Two wires, turns when you give it a voltage. Also a gear motor.", "base": "mover_dc_385", "look": "mover_dc_385",
        "steps": [
            GEAR, OHMS, HELD,
            step("free", "Running free", "free", "supply, multimeter, tachometer or phone",
                 ["Nothing on the shaft. Give it its usual voltage, wait some seconds.", "Read voltage at the motor, current, and the speed of the output shaft (tachometer, strobe app, or count in slow motion).",
                  "Repeat at half the voltage or less: two different speeds tell the two kinds of friction apart."],
                 [VOLT, AMP, field("rpm", "Speed of the output", "rpm", 0.02)], "motor constant and friction", rows=2, need=True),
            step("load", "Torque with a lever", "lever", "lever, kitchen scale, supply, multimeter",
                 ["Fix a lever to the output shaft and let its end press on a kitchen scale.", "Give it a low voltage, read the current and the scale, and switch off."],
                 [AMP, *LEVER], "efficiency of the gears; without gears it checks the motor constant", rows=2),
            RUNDOWN, COIL, HEAT]},
    "linear": {
        "name": "Linear actuator", "about": "A motor with a screw that pushes a rod.", "base": "mover_linear_12v", "look": "mover_linear_12v",
        "steps": [
            step("stroke", "Its way", "stroke", "ruler", ["Measure how far the rod comes out from one end to the other.",
                 "If you know the screw: its pitch, and how often the motor turns for one turn of it. Otherwise leave it open."],
                 [field("stroke", "Stroke", "mm", 0.005), field("pitch", "Pitch of the screw", "mm a turn", 0.01), field("ratio", "Motor turns for a turn of the screw", "", 0.01)], "stroke, travel for a motor turn", need=True),
            OHMS, HELD,
            step("free", "Moving without a load", "free", "supply, multimeter, stopwatch",
                 ["Let it run its whole way with nothing on it.", "Read voltage and current on the way and take the time. Repeat at a lower voltage."],
                 [VOLT, AMP, field("time", "Time for the whole way", "s", 0.02)], "motor constant and friction", rows=2, need=True),
            step("load", "Lifting a weight", "weight", "a known weight, supply, multimeter, stopwatch",
                 ["Stand it upright and let it lift a weight.", "Read voltage and current while it lifts, and take the time for the whole way."],
                 [VOLT, AMP, field("kilos", "Weight", "kg", 0.02)], "efficiency of the screw", rows=1), COIL, HEAT]},
    "servo": {
        "name": "Hobby servo", "about": "Three wires; the length of a pulse says the angle.", "base": "mover_servo_sg90", "look": "mover_servo_sg90",
        "steps": [
            step("angles", "Pulse and angle", "protractor", "servo tester or a board, protractor",
                 ["Give it pulses of some lengths and read the angle of the horn. Count from the middle: one side negative.", "Two points are enough, five show whether it is straight."],
                 [field("pulse", "Pulse", "µs", 0.002), field("angle", "Angle", "°", 0.01, zero=True)], "centre and pulse for an angle", rows=3, need=True),
            step("speed", "Speed", "free", "supply, phone in slow motion",
                 ["Without a load let it swing over a large angle, for example 120°.", "Count the pictures of a slow-motion video from start to end."],
                 [VOLT, field("angle", "Angle", "°", 0.02), field("time", "Time", "ms", 0.05)], "motor constant", need=True),
            step("stall", "Strength", "lever", "lever, kitchen scale, multimeter",
                 ["Let the horn press on a kitchen scale and command an angle far behind it.", "Read scale and current within two seconds, then switch off."],
                 [VOLT, AMP, *LEVER], "torque, winding resistance, efficiency", need=True),
            step("band", "Smallest step", "protractor", "servo tester or a board",
                 ["Change the pulse in steps of 1 µs until the horn moves.", "That change is its dead band."], [field("band", "Change until it moves", "µs", 0.1)], "dead band"),
            step("ends", "How far it goes", "protractor", "protractor", ["Turn it to its mechanical end without force, on both sides."],
                 [field("range", "From end to end", "°", 0.02)], "end stops")]},
    "stepper": {
        "name": "Stepper motor", "about": "Four to six wires; it goes in steps.", "base": "mover_stepper_nema17", "look": "mover_stepper_nema17",
        "steps": [
            step("steps", "Steps for a turn", "turns", "driver, a pen",
                 ["Give full steps until the output has made exactly one turn (or ten, and divide).", "With a gearbox also write what the motor inside has: 32 for a 28BYJ-48, usually 200 for others."],
                 [field("output", "Full steps for a turn of the output", "", 0.0005), field("rotor", "Full steps of the motor inside", "", 0.0)], "steps and gear ratio", need=True),
            step("coils", "The two coils", "ohm", "multimeter, LCR meter if you have one",
                 ["Find the pairs of wires that have contact and measure each.", "The rated current is on the label. If it is missing: the current at which it gets hand-warm to hot (about 60 °C)."],
                 [field("ohms", "One coil", "Ω", 0.02), field("henry", "Inductance of a coil", "mH", 0.05), field("rated", "Rated current of a coil", "A", 0.02)], "winding", need=True),
            step("holding", "Strength at rest", "lever", "lever, kitchen scale, driver",
                 ["Give both coils current and let a lever press on the scale. Press more until it jumps a step: the largest number counts.", "Then the same without current: that is the detent torque, small and optional."],
                 [field("amps", "Current of each coil", "A", 0.02), field("lever", "Lever, shaft to scale", "mm", 0.02), field("grams", "Scale at most", "g", 0.04), field("loose", "Scale at most, no current", "g", 0.1, zero=True)],
                 "holding torque, detent torque", need=True),
            step("ring", "How it swings", "rundown", "phone in slow motion, or a microphone",
                 ["With current on, pluck the lever or a pointer on the shaft: it swings around its place.", "Count the swings in a second. If something heavy hangs on the shaft say what the inertia of it is."],
                 [field("hertz", "Swings", "1/s", 0.03), field("extra", "Inertia of what hangs on it", "g·cm²", 0.05, zero=True)], "inertia of the rotor"), HEAT]},
    "brushless": {
        "name": "Brushless motor", "about": "Three thick wires, magnets that turn. Outrunner, gimbal or hub motor.", "base": "mover_outrunner_2212", "look": "mover_outrunner_2212",
        "steps": [
            step("poles", "Magnets and drive", "turns", "eyes",
                 ["Count the magnets in the bell (14 is common) and write the number.", "Say what drives it: a speed controller for models (six steps), or a field-oriented driver as SimpleFOC."],
                 [field("magnets", "Magnets", "", 0.0), field("drive", "Driver", choices=[["esc", "Speed controller (ESC)"], ["foc", "Field-oriented (FOC)"]])], "pole pairs", need=True),
            step("coils", "Two of its wires", "ohm", "milliohm meter or supply and multimeter",
                 ["Measure between any two of the three wires. Below 1 Ω a multimeter is too coarse: send 1 A through and measure the voltage.", "The inductance between two wires, if you have an LCR meter."],
                 [field("ohms", "Between two wires", "Ω", 0.03), field("henry", "Between two wires", "mH", 0.05)], "winding", need=True),
            step("drill", "Turned by a drill", "free", "drill, multimeter on AC, tachometer",
                 ["Turn the motor with a drill, its three wires open.", "Read the AC voltage between two wires and the speed."],
                 [field("volts", "Between two wires (AC)", "V", 0.02), field("rpm", "Speed", "rpm", 0.02)], "motor constant (kV)", rows=2),
            step("free", "Running free", "free", "supply, multimeter, tachometer",
                 ["With an ESC at full throttle and without a propeller: voltage and current of the supply, and the speed.", "Repeat at a lower supply voltage."],
                 [VOLT, AMP, field("rpm", "Speed", "rpm", 0.02)], "friction, and the motor constant if there was no drill", rows=2),
            step("prop", "With its propeller", "free", "supply, multimeter, tachometer",
                 ["Full throttle with the propeller on. Fix the motor well and stay out of its plane."], [VOLT, AMP, field("rpm", "Speed", "rpm", 0.02)], "drag of the propeller"),
            RUNDOWN]},
    "solenoid": {
        "name": "Solenoid", "about": "A coil that pulls a plunger in.", "base": "mover_solenoid", "look": "mover_solenoid",
        "steps": [
            step("coil", "The coil", "ohm", "multimeter", ["Measure the cold coil.", "Its rated voltage is on the label."],
                 [field("ohms", "Resistance", "Ω", 0.02), field("rated", "Rated voltage", "V", 0.0)], "winding", need=True),
            step("way", "The plunger", "stroke", "ruler, scale", ["Measure how far the plunger goes and weigh it."],
                 [field("stroke", "Stroke", "mm", 0.02), field("mass", "Plunger", "g", 0.02)], "stroke and mass", need=True),
            step("spring", "Its spring", "weight", "kitchen scale", ["Press the plunger on the scale, without current: as it just starts to move, and all the way in."],
                 [field("out", "At the start", "g", 0.05, zero=True), field("in", "All the way in", "g", 0.05)], "spring"),
            step("pull", "How it pulls", "weight", "weights or a luggage scale, paper or washers",
                 ["Hold it at its rated voltage and pull the plunger out until it lets go: read the force.", "Put paper or a washer of known thickness behind the plunger so that a gap stays, and pull again. Two or three gaps show how fast the force falls."],
                 [field("gap", "Gap that stays", "mm", 0.03, zero=True), field("grams", "Lets go at", "g", 0.05), VOLT], "force", rows=2, need=True), HEAT]},
    "gearbox": {
        "name": "Gearbox", "about": "Gears alone: ratio, play, stiffness, losses.", "base": "drivetrain", "look": "gear",
        "steps": [
            step("gear", "Ratio", "turns", "a pen", ["Turn the output a known number of turns and count those of the input."],
                 [field("motor", "Turns of the input", "", 0.004), field("output", "Turns of the output", "", 0.0)], "gear ratio", need=True),
            step("play", "Play and stiffness", "lever", "lever, kitchen scale, dial gauge or a long pointer",
                 ["Lock the input shaft.", "Turn the output lightly one way and the other: the angle in which nothing holds is the play.", "Then load it with a lever and read how far it turns from the middle of the play."],
                 [field("lever", "Lever, shaft to scale", "mm", 0.02), field("grams", "Load", "g", 0.03), field("angle", "Turned by", "°", 0.03)], "stiffness and backlash", rows=3),
            step("backlash", "Play alone", "protractor", "pointer", ["The angle of the output in which nothing holds, from one side to the other."], [field("angle", "Play", "°", 0.05, zero=True)], "backlash"),
            step("load", "Losses", "weight", "two levers, weights, scale",
                 ["Hang a weight on a lever at the output and find the force on a lever at the input that just turns it, slowly and evenly."],
                 [field("lever", "Lever at the output", "mm", 0.02), field("grams", "Weight there", "g", 0.02), field("lever_in", "Lever at the input", "mm", 0.02), field("grams_in", "Force there", "g", 0.04)], "efficiency", rows=2),
            step("drag", "Friction", "lever", "lever, scale", ["The input is free. Turn the output slowly with a lever and read the force."], LEVER, "friction"),
            step("masses", "What turns", "disc", "scale, ruler", ["Take what sits on the input (the motor's rotor) and on the output (a wheel) as discs: weigh them and measure their diameters."],
                 [field("rotor", "Input disc", "g", 0.05), field("rotor_d", "Its diameter", "mm", 0.03), field("wheel", "Output disc", "g", 0.05), field("wheel_d", "Its diameter", "mm", 0.03)], "inertias")]},
    "belt": {
        "name": "Belt drive", "about": "Two pulleys with a toothed, flat, round or V-belt: ratio, stretch, slip, losses.", "base": "belt_gt2", "look": "belt_gt2",
        "steps": [
            step("pulleys", "Belt and pulleys", "belt", "ruler or caliper",
                 ["Say which belt it is.", "Toothed: count the teeth of both pulleys and measure the pitch, from tooth to tooth (measure ten, divide by ten).",
                  "Smooth or V-belt: the diameters where the belt runs. For a V-belt that is a little inside the rim. Better still: mark both and count turns.",
                  "Measure from the middle of one shaft to the middle of the other."],
                 [field("kind", "Belt", choices=[["toothed", "Toothed"], ["smooth", "Flat or round"], ["vee", "V-belt or ribbed"]]), field("teeth_in", "Teeth of the driving pulley", "", 0.0), field("teeth_out", "Teeth of the driven pulley", "", 0.0),
                  field("pitch", "Pitch of the teeth", "mm", 0.002), field("d_in", "Driving pulley (no teeth)", "mm", 0.01), field("d_out", "Driven pulley (no teeth)", "mm", 0.01), field("centres", "Shaft to shaft", "mm", 0.01)],
                 "ratio and geometry", need=True),
            TENSION,
            step("stretch", "How much it gives", "lever", "lever, kitchen scale, dial gauge or a long pointer",
                 ["Lock the driving pulley.", "Turn the driven one with a lever on a scale and read by how much it turns. Two or three loads, all below the one where the belt gives way.",
                  "Do it after the tension is set: a loose belt is softer."],
                 [*LEVER, field("angle", "Turned by", "°", 0.04)], "stiffness of the belt, play of the teeth", rows=3),
            step("slip", "Where it slips or jumps", "lever", "lever, kitchen scale",
                 ["Lock the driven pulley.", "Turn the driving one with a lever, slowly, until the belt slips or jumps a tooth. The largest number of the scale counts."],
                 [field("lever", "Lever at the driving pulley", "mm", 0.02), field("grams", "Scale at most", "g", 0.05)], "largest pull, friction of a smooth belt"),
            step("turning", "Losses", "lever", "lever, scale",
                 ["With nothing on the driven side turn the driving pulley slowly and evenly with a lever and read the force.", "If you can, take the belt off and do the same at the driven pulley."],
                 [field("lever", "Lever at the driving pulley", "mm", 0.02), field("grams", "Force there", "g", 0.05), field("lever_out", "Lever at the driven one, no belt", "mm", 0.02), field("grams_out", "Force there", "g", 0.05)], "losses in belt and bearings"),
            step("masses", "What turns", "disc", "scale, ruler", ["Take pulley and rotor on the driving side, and pulley and wheel on the driven side, as discs: weigh them and measure their diameters."],
                 [field("rotor", "Driving side", "g", 0.05), field("rotor_d", "Its diameter", "mm", 0.03), field("wheel", "Driven side", "g", 0.05), field("wheel_d", "Its diameter", "mm", 0.03)], "inertias")]},
    "belt_axis": {
        "name": "Belt axis", "about": "A carriage on a loop of toothed belt, as in a printer or laser cutter.", "base": "belt_axis", "look": "belt_axis",
        "steps": [
            step("pulleys", "Belt and way", "belt", "ruler", ["Count the teeth of the motor's pulley and measure the pitch of the belt.", "Measure from the motor's shaft to the idler, and from the motor's shaft to the carriage where it stands at its zero."],
                 [field("teeth", "Teeth of the pulley", "", 0.0), field("pitch", "Pitch of the teeth", "mm", 0.002), field("length", "Motor to idler", "mm", 0.01), field("start", "Motor to the carriage at zero", "mm", 0.02)], "travel for a turn", need=True),
            TENSION,
            step("stretch", "How much it gives", "belt", "luggage scale, dial gauge",
                 ["Lock the motor (hold its shaft; the holding current alone gives, too).", "Pull the carriage with a luggage scale and read how far it moves. Two or three forces.", "Write where the carriage stands: the belt is stiffer near the motor."],
                 [field("grams", "Pull", "g", 0.03), field("moved", "Moved by", "mm", 0.05), field("at", "Position of the carriage", "mm", 0.02, zero=True)], "stiffness of the belt, play of the teeth", rows=3),
            step("slip", "Where it jumps", "belt", "luggage scale", ["Pull harder until the belt jumps a tooth. Only if it may."], [field("grams", "Pull at most", "g", 0.05)], "largest pull"),
            step("turning", "Friction", "belt", "luggage scale", ["Switch the motor off and pull the carriage slowly and evenly.", "The same at the motor's shaft with the belt off, if you can."],
                 [field("grams", "Pull", "g", 0.05), field("lever", "Lever at the motor, no belt", "mm", 0.02), field("grams_in", "Force there", "g", 0.05)], "friction"),
            step("masses", "What moves", "disc", "scale, ruler", ["Weigh the carriage with all that rides on it.", "The motor's rotor and its pulley as a disc; or take the inertia of the rotor from the data sheet."],
                 [field("kilos", "Carriage", "kg", 0.02), field("rotor", "Rotor and pulley", "g", 0.05), field("rotor_d", "Diameter", "mm", 0.03), field("inertia", "Or inertia from the data sheet", "g·cm²", 0.05)], "masses", need=True)]},
}


# -- answers -------------------------------------------------------------------------------------------------------------

def _numbers(kind: str, answers: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """{step: rows}: only what was filled in; a line of a table counts when all that it needs is there."""
    out: dict[str, list[dict[str, Any]]] = {}
    for s in KINDS[kind]["steps"]:
        given = (answers or {}).get(s["id"]) or {}
        rows = given.get("rows") if s["rows"] else [given]
        kept = []
        for row in rows or []:
            line: dict[str, Any] = {}
            for f in s["fields"]:
                value = (row or {}).get(f["id"])
                if value is None or value == "":
                    continue
                if f["choices"]:
                    if value not in [c[0] for c in f["choices"]]:
                        raise IdentifyError(f"{s['title']}: choose {f['label'].lower()}")
                    line[f["id"]] = value
                    continue
                try:
                    number = float(str(value).replace(",", "."))
                except ValueError:
                    raise IdentifyError(f"{s['title']}: {value!r} is not a number") from None
                if not math.isfinite(number) or (number <= 0 and not f["zero"]):
                    raise IdentifyError(f"{s['title']}: {f['label'].lower()} must be above 0")
                line[f["id"]] = number
            if line:
                kept.append(line)
        if kept:
            out[s["id"]] = kept
    return out


def _full(data: dict[str, Any], ident: str, *names: str) -> list[dict[str, Any]]:
    return [row for row in data.get(ident, []) if all(n in row for n in names)]


def _one(data: dict[str, Any], ident: str, name: str) -> float | None:
    rows = _full(data, ident, name)
    return rows[0][name] if rows else None


def _slope(pairs: list[tuple[float, float]]) -> float:
    """y = a·x, least squares."""
    return sum(x * y for x, y in pairs) / sum(x * x for x, _ in pairs)


def _line(pairs: list[tuple[float, float]]) -> tuple[float, float]:
    """y = a + b·x, least squares."""
    n, sx, sy = len(pairs), sum(x for x, _ in pairs), sum(y for _, y in pairs)
    sxx, sxy = sum(x * x for x, _ in pairs), sum(x * y for x, y in pairs)
    b = (n * sxy - sx * sy) / (n * sxx - sx * sx)
    return (sy - b * sx) / n, b


def _median(values: list[float]) -> float:
    v = sorted(values)
    return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2


class _Work:
    """What is known so far."""

    def __init__(self, base: dict[str, Any]) -> None:
        self.base, self.values, self.how, self.notes, self.compare = base, {}, {}, [], []

    def got(self, name: str, value: float, how: str) -> float:
        self.values[name], self.how[name] = value, ("measured", how)
        return value

    def guess(self, name: str, value: float, how: str) -> float:
        self.values[name], self.how[name] = value, ("estimated", how)
        return value

    def note(self, level: str, text: str) -> None:
        self.notes.append({"level": level, "text": text})

    def against(self, what: str, unit: str, measured: float, model: float) -> None:
        self.compare.append({"what": what, "unit": unit, "measured": measured, "model": model})


def _resistance(w: _Work, data: dict[str, Any]) -> float | None:
    """From the shaft held, else from the multimeter."""
    held, ohms = _full(data, "held", "volts", "amps"), _full(data, "ohms", "ohms")
    meter = None
    if ohms:
        leads = next((r["leads"] for r in ohms if "leads" in r), 0.0)
        meter = _median([r["ohms"] for r in ohms]) - leads
        if meter <= 0:
            raise IdentifyError("Resistance of the winding: the leads alone have more than the motor. Measure again")
    if held:
        r = _slope([(x["amps"], x["volts"]) for x in held])
        if meter and not 0.7 < r / meter < 1.4:
            w.note("warning", f"The held shaft gives {r:.3g} Ω, the multimeter {meter:.3g} Ω. The held shaft counts; a large difference comes from brushes, thin leads or a shaft that did turn.")
        return w.got("resistance", r, "voltage and current with the shaft held")
    return w.got("resistance", meter, "multimeter" + (", without its leads" if any(r.get("leads") for r in ohms) else "")) if meter else None


def _constant(w: _Work, rows: list[tuple[float, float, float]], r: float | None) -> tuple[float, float]:
    """(ke, R) from (volts, amps, rad/s) without a load."""
    if r is None:
        if len(rows) < 2:
            raise IdentifyError("measure the resistance of the winding, or run it free at two voltages")
        # V = R·I + ke·w
        sii, siw, sww = sum(i * i for _, i, _ in rows), sum(i * s for _, i, s in rows), sum(s * s for *_, s in rows)
        svi, svw = sum(v * i for v, i, _ in rows), sum(v * s for v, _, s in rows)
        det = sii * sww - siw * siw
        r = (svi * sww - svw * siw) / det if det > 1e-9 * sii * sww else -1.0
        if r <= 0:
            raise IdentifyError("the free runs alone do not give the resistance of the winding: measure it")
        w.got("resistance", r, "the free runs (coarse: hold the shaft for a better value)")
        w.note("warning", "The resistance comes from the free runs alone. That is coarse; the step with the held shaft is much better.")
    ke = _slope([(s, v - r * i) for v, i, s in rows])
    if ke <= 0 or any(v <= r * i for v, i, _ in rows):
        raise IdentifyError("Running free: this current through this resistance would need more than the voltage given. Check voltage, current and resistance")
    return ke, r


def _friction(w: _Work, points: list[tuple[float, float]], names: tuple[str, str] = ("coulomb", "friction")) -> tuple[float, float]:
    """(dry, per rad/s) from (rad/s, N·m)."""
    speeds = [s for s, _ in points]
    if len(points) > 1 and max(speeds) > 1.4 * min(speeds):
        dry, slope = _line(points)
        if slope < 0:
            dry, slope = sum(t for _, t in points) / len(points), 0.0
        elif dry < 0:
            dry, slope = 0.0, _slope(points)
        return w.got(names[0], dry, "current of the free runs at several speeds"), w.got(names[1], slope, "current of the free runs at several speeds")
    torque = sum(t for _, t in points) / len(points)
    w.note("info", "One speed cannot tell dry friction from the kind that grows with speed: 80 % is taken as dry. A second free run at half the voltage settles it.")
    return w.guess(names[0], 0.8 * torque, "one free run: 80 % of its friction"), w.guess(names[1], 0.2 * torque / _median(speeds), "one free run: 20 % of its friction")


def _inertia(w: _Work, data: dict[str, Any], speed: float, dry: float, slope: float, damping: float, like: float) -> None:
    """``damping``: what the winding adds at a fixed voltage, ke²/R. ``like``: how much larger this motor is than the library's."""
    stop, start = _one(data, "inertia", "stop"), _one(data, "inertia", "start")
    if start:
        w.got("inertia", start * 1e-3 * (slope + damping), "how fast it starts")
    elif stop and dry + slope * speed > 0:
        tau = stop * 1e-3
        w.got("inertia", tau * dry / speed if slope * speed < 1e-3 * dry else tau * slope / math.log(1 + slope * speed / dry) if dry > 0 else tau * slope / 4.6, "how long it runs on")
    else:
        w.guess("inertia", w.base["inertia"] * like, "like the library's part, made as large as this one")


def _coil(w: _Work, data: dict[str, Any], r: float) -> None:
    henry, tau = _one(data, "coil", "henry"), _one(data, "coil", "tau")
    if henry:
        w.got("inductance", henry * 1e-3, "LCR meter")
    elif tau:
        w.got("inductance", tau * 1e-3 * r, "how fast the current rises")
    else:
        w.guess("inductance", w.base["inductance"] / w.base["resistance"] * r, "the time constant of the library's part")


def _heat(w: _Work, data: dict[str, Any]) -> None:
    rows = _full(data, "heat", "cold", "warm", "amps")
    if rows:
        row = rows[0]
        rise = (row["warm"] / row["cold"] - 1) / COPPER
        if rise <= 0:
            raise IdentifyError("How warm it gets: the warm winding must have more resistance than the cold one")
        w.got("thermal_resistance", rise / (row["amps"] ** 2 * row["warm"]), f"winding {rise:.0f} K warmer")


def _torque(row: dict[str, float], lever: str = "lever", grams: str = "grams") -> float:
    return row[lever] * 1e-3 * row[grams] * GRAM


# -- the kinds -----------------------------------------------------------------------------------------------------------

def _brushed(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    turns = _full(data, "gear", "motor", "output")
    n = w.got("gear_ratio", turns[0]["motor"] / turns[0]["output"], "turns counted") if turns else w.guess("gear_ratio", 1.0, "seen from the output shaft: motor and gears as one motor")
    free = [(r["volts"], r["amps"], r["rpm"] * TAU / 60 * n) for r in _full(data, "free", "volts", "amps", "rpm")]
    if not free:
        raise IdentifyError("Running free: voltage, current and speed are needed")
    r = _resistance(w, data)
    ke, r = _constant(w, free, r)
    w.got("ke", ke, "speed at a voltage")
    dry, slope = _friction(w, [(s, ke * i) for _, i, s in free])
    like = (ke / w.base["ke"]) ** 2 / (r / w.base["resistance"])
    load = [(ke * x["amps"] - dry, _torque(x)) for x in _full(data, "load", "amps", "lever", "grams")]
    if any(t <= 0 for t, _ in load):
        raise IdentifyError("Torque with a lever: this current is not above the one it needs running free. Check it")
    if turns and load:
        eff = _slope([(t * n, out) for t, out in load])
        if eff > 1.0:
            w.note("warning", f"The lever gives {eff:.0%} of what the motor can: more than there is. Check the length of the lever, the gear ratio and the current.")
        w.got("efficiency", min(eff, 1.0), "torque at the lever")
    elif load:
        w.guess("efficiency", 1.0, "no gears counted")
        seen = _slope([(t, out) for t, out in load])
        if not 0.75 < seen < 1.25:
            w.note("warning", f"The lever gives {seen:.0%} of the torque that speed and voltage promise. Check the lever, or there are gears inside with losses.")
    elif turns and n > 1.5:
        w.guess("efficiency", max(0.35, 0.9 ** max(1.0, math.log(n) / math.log(4))), "usual for gears of this ratio")
    else:
        w.guess("efficiency", 1.0, "no gears")
    _inertia(w, data, max(s for *_, s in free), dry, slope, ke * ke / r, max(like, 1e-3))
    _coil(w, data, r)
    _heat(w, data)
    w.values["drag"], w.how["drag"] = 0.0, ("estimated", "nothing on the shaft that moves air")
    w.values["unbalance"], w.how["unbalance"] = 0.0, ("estimated", "turns true")
    eff = w.values["efficiency"]

    def runs(volts: float, torque: float = 0.0) -> tuple[float, float]:
        s = max((volts * ke / r - dry - torque / (n * eff)) / (slope + ke * ke / r), 0.0)
        return s, (volts - ke * s) / r
    for k, (v, i, s) in enumerate(free):
        speed, amps = runs(v)
        w.against(f"Free at {v:g} V", "rpm", s / n * 60 / TAU, speed / n * 60 / TAU)
        w.against(f"Free at {v:g} V", "A", i, amps)
    for x, (t, out) in zip(_full(data, "load", "amps", "lever", "grams"), load):
        w.against(f"Lever at {x['amps']:g} A", "N·m", out, t * n * eff)
    volts = max(v for v, *_ in free)
    most = max((volts / r * ke - dry) * n * eff, 1e-9)
    return _curve(volts, most, lambda t: (runs(volts, t)[0] / n * 60 / TAU, runs(volts, t)[1]))


def _curve(volts: float, most: float, at: Callable[[float], tuple[float, float]]) -> dict[str, Any]:
    """What it does at its voltage, from no load to standstill."""
    torque = [most * k / 40 for k in range(41)]
    pairs = [at(t) for t in torque]
    out = [t * s * TAU / 60 for t, (s, _) in zip(torque, pairs)]
    return {"volts": volts, "torque": torque, "rpm": [s for s, _ in pairs], "current": [i for _, i in pairs], "power": out,
            "efficiency": [p / (volts * i) if i > 0 else 0.0 for p, (_, i) in zip(out, pairs)]}


def _linear(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    way = _full(data, "stroke", "stroke")
    if not way:
        raise IdentifyError("Its way: the stroke is needed")
    stroke = w.got("stroke", way[0]["stroke"] * 1e-3, "ruler")
    if way[0].get("pitch"):
        travel = w.got("travel", way[0]["pitch"] * 1e-3 / way[0].get("ratio", 1.0), "pitch of the screw" + (" and gears" if way[0].get("ratio") else ""))
    else:
        travel = w.guess("travel", w.base["travel"], "like the library's: speed and force are right all the same")
    k = travel / TAU
    free = [(r["volts"], r["amps"], stroke / r["time"] / k) for r in _full(data, "free", "volts", "amps", "time")]
    if not free:
        raise IdentifyError("Moving without a load: voltage, current and time are needed")
    ke, r = _constant(w, free, _resistance(w, data))
    w.got("ke", ke, "speed at a voltage")
    dry, slope = _friction(w, [(s, ke * i) for _, i, s in free])
    load = _full(data, "load", "volts", "amps", "kilos")
    if load:
        shares = []
        for row in load:
            torque = ke * row["amps"] - dry - slope * (row["volts"] - r * row["amps"]) / ke
            if torque <= 0:
                raise IdentifyError("Lifting a weight: it takes no more current than without one. Take a heavier weight")
            shares.append(row["kilos"] * 1000 * GRAM * k / torque)
        eff = sum(shares) / len(shares)
        if eff > 1:
            w.note("warning", f"The weight needs only {1 / eff:.0%} of what it must: check weight and currents.")
        w.got("efficiency", min(eff, 1.0), "current with a weight")
        for row in load:
            w.against(f"Lifting {row['kilos']:g} kg", "A", row["amps"], (row["kilos"] * 1000 * GRAM * k / min(eff, 1.0) + dry + slope * (row["volts"] - r * row["amps"]) / ke) / ke)
    else:
        w.guess("efficiency", w.base["efficiency"], "like the library's part")
    w.guess("inertia", w.base["inertia"] * max((ke / w.base["ke"]) ** 2 / (r / w.base["resistance"]), 1e-3), "like the library's part, made as large as this one")
    _coil(w, data, r)
    _heat(w, data)
    for v, i, s in free:
        speed = max((v * ke / r - dry) / (slope + ke * ke / r), 0.0)
        w.against(f"Without load at {v:g} V", "mm/s", s * k * 1e3, speed * k * 1e3)
        w.against(f"Without load at {v:g} V", "A", i, (v - ke * speed) / r)
    return None


def _servo(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    points = [(math.radians(r["angle"]), r["pulse"] * 1e-6) for r in _full(data, "angles", "pulse", "angle")]
    if len(points) < 2 or max(a for a, _ in points) - min(a for a, _ in points) < math.radians(10):
        raise IdentifyError("Pulse and angle: two pulses with clearly different angles are needed")
    center, per = _line(points)
    if per < 0:
        raise IdentifyError("Pulse and angle: a longer pulse must give a larger angle. Swap the signs of the angles")
    w.got("pulse_center", center, "pulses and angles")
    w.got("pulse_per_rad", per, "pulses and angles")
    for a, p in points:
        w.against(f"Pulse of {p * 1e6:.0f} µs", "°", math.degrees(a), math.degrees((p - center) / per))
    off = max(abs(math.degrees((p - center) / per - a)) for a, p in points)
    if off > 4:
        w.note("warning", f"The angles are up to {off:.0f}° off a straight line. Check them, or the servo is not even.")
    fast, stall = _full(data, "speed", "volts", "angle", "time"), _full(data, "stall", "volts", "amps", "lever", "grams")
    if not fast or not stall:
        raise IdentifyError("speed and strength are needed")
    x, s = stall[0], fast[0]
    torque, r = _torque(x), w.got("resistance", x["volts"] / x["amps"], "voltage and current when it is held")
    like = torque / (w.base["gear_efficiency"] * w.base["gear_ratio"] * w.base["kt"] * w.base["supply"] / w.base["resistance"])
    coulomb = w.guess("coulomb_friction", w.base["coulomb_friction"] * like, "like the library's part, made as strong as this one")
    viscous = w.guess("viscous_friction", w.base["viscous_friction"] * like, "like the library's part, made as strong as this one")
    speed = math.radians(s["angle"]) / (s["time"] * 1e-3)
    # torque per ampere of the whole servo is known: what is left of the voltage at full speed gives K = kt · ratio
    whole = (s["volts"] - r * (viscous * speed + coulomb) * x["amps"] / torque) / speed
    if whole <= 0:
        raise IdentifyError("Speed: with this voltage it cannot be this fast. Check angle and time")
    eta = torque / x["amps"] / whole
    if eta > 1:
        w.note("warning", f"Speed and strength together need {eta:.0%} of the power that goes in. Check the lever, the current and the time.")
    ratio = w.guess("gear_ratio", w.base["gear_ratio"], "like the library's: only its product with the motor constant matters")
    w.got("kt", whole / ratio, "speed at a voltage")
    w.got("gear_efficiency", min(eta, 1.0), "torque, current and speed")
    w.got("supply", s["volts"], "the voltage it was measured with")
    w.guess("motor_inertia", w.base["motor_inertia"] * like, "like the library's part, made as strong as this one")
    band, ends = _one(data, "band", "band"), _one(data, "ends", "range")
    if band:
        w.got("deadband", band * 1e-6 / per / 2, "smallest step that moves it")
    if ends:
        w.got("travel_limit", math.radians(ends) / 2, "from end to end")
    w.against("Held", "N·m", torque, min(eta, 1.0) * whole * x["volts"] / r)
    w.against("60 degrees in", "s", math.radians(60) / speed, math.radians(60) / ((s["volts"] - r * (viscous * speed + coulomb) / (min(eta, 1.0) * whole)) / whole))
    return None


def _stepper(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    steps, coils, hold = _full(data, "steps", "output"), _full(data, "coils", "ohms", "rated"), _full(data, "holding", "amps", "lever", "grams")
    if not steps:
        raise IdentifyError("Steps for a turn: the full steps are needed")
    if not coils:
        raise IdentifyError("The two coils: resistance and rated current are needed")
    if not hold:
        raise IdentifyError("Strength at rest: current, lever and scale are needed")
    rotor = w.got("steps_per_turn", steps[0].get("rotor") or steps[0]["output"], "steps counted")
    ratio = w.got("gear_ratio", steps[0]["output"] / rotor, "steps counted")
    if abs(rotor / 4 - round(rotor / 4)) > 1e-6:
        w.note("warning", f"{rotor:g} steps a turn are unusual: two-phase motors have a multiple of 4 (200, 400, 48, 32).")
    c, h = coils[0], hold[0]
    r, rated = w.got("resistance", c["ohms"], "multimeter"), w.got("rated_current", c["rated"], "label")
    if c.get("henry"):
        w.got("inductance", c["henry"] * 1e-3, "LCR meter")
    else:
        w.guess("inductance", w.base["inductance"] / w.base["resistance"] * r, "the time constant of the library's part")
    eff = w.guess("efficiency", 1.0 if ratio < 1.5 else max(0.35, 0.9 ** max(1.0, math.log(ratio) / math.log(4))), "no gears" if ratio < 1.5 else "usual for gears of this ratio")
    holding = w.got("holding", _torque(h) / (ratio * eff) * rated / h["amps"], "lever and scale")
    if h["amps"] > 1.3 * rated:
        w.note("warning", "It was measured with more than its rated current: iron saturates, so the holding torque at the rated current is higher than this says.")
    like = holding / w.base["holding"]
    if h.get("loose") is not None:
        w.got("detent", h["loose"] * GRAM * h["lever"] * 1e-3 / (ratio * eff), "lever and scale without current")
    else:
        w.guess("detent", w.base["detent"] * like, "like the library's part, made as strong as this one")
    ring = _full(data, "ring", "hertz")
    if ring:
        at = holding * h["amps"] / rated                                      # the spring that the field is: holding torque times pole pairs
        total = at * rotor / 4 / (TAU * ring[0]["hertz"]) ** 2
        extra = ring[0].get("extra", 0.0) * 1e-7 / ratio ** 2
        if total <= extra:
            raise IdentifyError("How it swings: what hangs on the shaft alone would swing slower than this. Check its inertia")
        w.got("inertia", total - extra, "how fast it swings")
    else:
        w.guess("inertia", w.base["inertia"] * like, "like the library's part, made as strong as this one")
    for name in ("coulomb", "friction"):
        w.guess(name, w.base[name] * like, "like the library's part, made as strong as this one")
    _heat(w, data)
    w.against(f"Held with {h['amps']:g} A", "N·m", _torque(h), holding * h["amps"] / rated * ratio * eff)
    return None


def _brushless(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    magnets, foc = _one(data, "poles", "magnets"), next((r["drive"] for r in data.get("poles", []) if "drive" in r), "esc") == "foc"
    coils = _full(data, "coils", "ohms")
    if not magnets or not coils:
        raise IdentifyError("the number of magnets and the resistance between two wires are needed")
    if magnets % 2:
        raise IdentifyError("Magnets: there are always as many north as south poles, so their number is even")
    pairs = w.got("pole_pairs", int(magnets // 2), "magnets counted")
    r = w.got("resistance", coils[0]["ohms"] / 2, "between two wires, half of it")
    half = coils[0]["henry"] * 1e-3 / 2 if coils[0].get("henry") else None
    free = [(x["volts"], x["amps"], x["rpm"] * TAU / 60) for x in _full(data, "free", "volts", "amps", "rpm")]
    drill = [(x["rpm"] * TAU / 60, x["volts"] * math.sqrt(2)) for x in _full(data, "drill", "volts", "rpm")]
    if drill:
        top = _slope(drill)                                                    # V between two wires at the top, for 1 rad/s
        how = "voltage when a drill turns it"
    elif free:
        top, _ = _constant(w, free, 2 * r)
        how = "speed at a voltage"
    else:
        raise IdentifyError("turn it with a drill, or let it run free")
    w.values["resistance"], w.how["resistance"] = r, ("measured", "between two wires, half of it")
    lossy = [(s, top * i) for _, i, s in free]
    size = max((top / (2 * w.base["ke"] if not foc else math.sqrt(3) * w.base["pole_pairs"] * w.base["flux"])) ** 2 / (r / w.base["resistance"]), 1e-3)
    if lossy:
        dry, slope = _friction(w, lossy)
    else:
        dry, slope = (w.guess(k, w.base[k] * size, "like the library's part, made as large as this one") for k in ("coulomb", "friction"))
    if foc:
        w.got("flux", top / math.sqrt(3) / pairs, how)
        for name in ("ld", "lq"):
            if half:
                w.got(name, half, "LCR meter, half of it")
            else:
                w.guess(name, w.base[name] / w.base["resistance"] * r, "the time constant of the library's part")
        w.guess("max_current", w.base["max_current"] * math.sqrt(w.base["resistance"] / r * size), "as warm as the library's part")
    else:
        w.got("ke", top / 2, how)
        if half:
            w.got("inductance", half, "LCR meter, half of it")
        else:
            w.guess("inductance", w.base["inductance"] / w.base["resistance"] * r, "the time constant of the library's part")
    prop = _full(data, "prop", "volts", "amps", "rpm")
    if prop:
        s = prop[0]["rpm"] * TAU / 60
        left = top * prop[0]["amps"] - dry - slope * s
        if left <= 0:
            raise IdentifyError("With its propeller: it takes no more current than without. Check it")
        w.got("drag", left / s ** 2, "current with the propeller")
        w.against("Torque of the propeller", "N·m", left, w.values["drag"] * s ** 2)
    else:
        w.guess("drag", 0.0, "no propeller")
    _inertia(w, data, max((s for *_, s in free), default=0.0), dry, slope, top * top / (2 * r), size)
    for v, i, s in free:
        speed = max((v * top / (2 * r) - dry) / (slope + top * top / (2 * r)), 0.0)
        w.against(f"Free at {v:g} V", "rpm", s * 60 / TAU, speed * 60 / TAU)
        w.against(f"Free at {v:g} V", "A", i, (v - top * speed) / (2 * r))
    w.note("info", f"That is {60 / TAU / top:.0f} rpm for each volt (kV).")
    if not free:
        return None
    volts = max(v for v, *_ in free)
    w.got("voltage", volts, "the voltage it was measured with")

    def at(t: float) -> tuple[float, float]:
        s = max((volts * top / (2 * r) - dry - t) / (slope + top * top / (2 * r)), 0.0)
        return s * 60 / TAU, (volts - top * s) / (2 * r)
    return _curve(volts, max(volts * top / (2 * r) - dry, 1e-9), at)


def _solenoid(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    coil, way, pull = _full(data, "coil", "ohms", "rated"), _full(data, "way", "stroke", "mass"), _full(data, "pull", "grams", "volts")
    if not coil or not way or not pull:
        raise IdentifyError("coil, plunger and pull are needed")
    r, rated = w.got("resistance", coil[0]["ohms"], "multimeter"), w.got("rated_voltage", coil[0]["rated"], "label")
    stroke, _ = w.got("stroke", way[0]["stroke"] * 1e-3, "ruler"), w.got("mass", way[0]["mass"] * 1e-3, "scale")
    spring = _full(data, "spring", "out", "in")
    if spring:
        pre = w.got("preload", spring[0]["out"] * GRAM, "scale")
        stiff = w.got("spring", max(spring[0]["in"] - spring[0]["out"], 0.0) * GRAM / stroke, "scale")
    else:
        pre, stiff = w.guess("preload", 0.0, "no spring measured"), w.guess("spring", 0.0, "no spring measured")
    # the magnet holds the pull and the spring; at the rated voltage it would be stronger by the square of the current
    points = sorted((x.get("gap", 0.0) * 1e-3, (x["grams"] * GRAM + pre + stiff * (stroke - x.get("gap", 0.0) * 1e-3)) * (rated / x["volts"]) ** 2) for x in pull)
    if points[-1][0] - points[0][0] > 2e-4:
        a, b = _line([(g, 1 / math.sqrt(f)) for g, f in points])               # 1/sqrt(F) grows evenly with the gap
        if a <= 0 or b <= 0:
            raise IdentifyError("How it pulls: with a larger gap the force must be smaller. Check the gaps")
        rest = w.got("rest_gap", a / b, "force at several gaps")
        gap = w.got("force_gap", points[0][0], "smallest gap measured")
        w.got("force", 1 / (a + b * gap) ** 2, "force at several gaps")
    else:
        rest = w.guess("rest_gap", w.base["rest_gap"], "like the library's part: a second gap would tell")
        gap = w.got("force_gap", points[0][0], "the gap measured")
        w.got("force", sum(f for _, f in points) / len(points), "force measured")
    for g, f in points:
        w.against(f"Magnet with a gap of {g * 1e3:g} mm", "N", f, w.values["force"] * ((gap + rest) / (g + rest)) ** 2)
    w.guess("damping", w.base["damping"] * w.values["mass"] / w.base["mass"], "like the library's part, for this plunger")
    start = w.values["force"] * ((gap + rest) / (stroke + rest)) ** 2
    if start < pre:
        w.note("warning", f"With the plunger all the way out it would pull {start:.2g} N, less than the spring holds: it would not start. Check the forces.")
    _heat(w, data)
    return None


def _gearbox(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    turns = _full(data, "gear", "motor", "output")
    if not turns:
        raise IdentifyError("Ratio: the turns are needed")
    n = w.got("gear_ratio", turns[0]["motor"] / turns[0]["output"], "turns counted")
    rows, play = [(_torque(x), math.radians(x["angle"])) for x in _full(data, "play", "lever", "grams", "angle")], _one(data, "backlash", "angle")
    gap = None
    if len(rows) > 1 and max(t for t, _ in rows) > 1.2 * min(t for t, _ in rows):
        a, b = _line(rows)
        if b <= 0:
            raise IdentifyError("Play and stiffness: more load must turn it further")
        w.got("shaft_stiffness", 1 / b, "angle under load")
        gap = max(2 * a, 0.0)
        for t, angle in rows:
            w.against(f"Loaded with {t:.3g} N·m", "°", math.degrees(angle), math.degrees(a + b * t))
    elif rows and play is not None:
        left = rows[0][1] - math.radians(play) / 2
        if left <= 0:
            raise IdentifyError("Play and stiffness: loaded it must turn further than half its play")
        w.got("shaft_stiffness", rows[0][0] / left, "angle under load")
    else:
        w.guess("shaft_stiffness", w.base["shaft_stiffness"], "like the library's part")
    if play is not None:
        w.got("backlash", math.radians(play), "play measured")
    elif gap is not None:
        w.got("backlash", gap, "angle under load, drawn back to no load")
    else:
        w.guess("backlash", 0.0, "not measured")
    load = _full(data, "load", "lever", "grams", "lever_in", "grams_in")
    drag = _full(data, "drag", "lever", "grams")
    friction = w.got("coulomb_friction", _torque(drag[0]), "lever and scale") if drag else w.guess("coulomb_friction", 0.0, "not measured: it is in the efficiency")
    if load:
        eta = _slope([(_torque(x, "lever_in", "grams_in") * n, _torque(x) + friction) for x in load])
        if eta > 1:
            w.note("warning", f"More comes out than goes in ({eta:.0%}). Check the levers and the ratio.")
        w.got("gear_efficiency", min(eta, 1.0), "weights on both sides")
        for x in load:
            w.against(f"Lifting {_torque(x):.3g} N·m needs", "N·m", _torque(x, "lever_in", "grams_in"), (_torque(x) + friction) / (n * min(eta, 1.0)))
    else:
        w.guess("gear_efficiency", max(0.35, 0.9 ** max(1.0, math.log(max(n, 1.01)) / math.log(4))), "usual for gears of this ratio")
    for name, mass, wide, where in (("motor_inertia", "rotor", "rotor_d", "input"), ("load_inertia", "wheel", "wheel_d", "output")):
        disc = _full(data, "masses", mass, wide)
        if disc:
            w.got(name, disc[0][mass] * 1e-3 * (disc[0][wide] * 1e-3) ** 2 / 8, f"disc on the {where}")
        else:
            w.guess(name, w.base[name], "like the library's part")
    reduced = 1 / (1 / w.values["load_inertia"] + 1 / (w.values["motor_inertia"] * n * n))
    w.guess("shaft_damping", 0.04 * math.sqrt(w.values["shaft_stiffness"] * reduced), "2 % of critical, usual for steel")
    return None


def _tension(w: _Work, data: dict[str, Any], span: float) -> None:
    weight, tone = _one(data, "tension", "weight"), _one(data, "tension", "hertz")
    mass = w.got("belt_mass", weight * 1e-3, "scale") if weight else w.guess("belt_mass", w.base["belt_mass"], "like the library's belt")
    if tone:
        length = (_one(data, "tension", "span") or span * 1e3) * 1e-3
        tension = 4 * mass * (length * tone) ** 2                             # a string: f = sqrt(T/m) / 2L
        (w.got if weight else w.guess)("tension", tension, "tone of the span" + ("" if weight else ", with the library's weight of a belt"))
    else:
        w.guess("tension", w.base["tension"], "like the library's belt")


def _gives(w: _Work, rows: list[tuple[float, float, float]]) -> None:
    """``rows``: (pull N, way m, the N/m that 1 N of stiffness gives there). Stiffness and play of the belt."""
    if not rows:
        w.guess("stiffness", w.base["stiffness"], "like the library's belt")
        w.guess("backlash", w.base["backlash"], "like the library's belt")
        return
    slack = w.values["tension"]
    if any(pull > 2 * slack for pull, *_ in rows) and w.how["tension"][0] == "measured":
        w.note("warning", "Some of these loads are more than twice the tension: one span then hangs loose and the belt seems softer than it is. Use smaller loads.")
    pairs = [(pull / share, way) for pull, way, share in rows]
    a, b = _line(pairs) if len(pairs) > 1 and max(p for p, _ in pairs) > 1.2 * min(p for p, _ in pairs) else (0.0, _slope(pairs))
    if b <= 0:
        raise IdentifyError("How much it gives: more load must move it further")
    if a < 0:
        a, b = 0.0, _slope(pairs)
    w.got("stiffness", 1 / b, "way under load")
    if w.values.get("kind") == "smooth":
        w.guess("backlash", 0.0, "a smooth belt has no play")
    else:
        w.got("backlash", 2 * a, "way under load, drawn back to no load")
    for (pull, way, share), (x, _) in zip(rows, pairs):
        w.against(f"Pulled with {pull:.3g} N", "mm", way * 1e3, (a + b * x) * 1e3)


def _disc(data: dict[str, Any], mass: str, wide: str) -> float | None:
    rows = _full(data, "masses", mass, wide)
    return rows[0][mass] * 1e-3 * (rows[0][wide] * 1e-3) ** 2 / 8 if rows else None


def _belt(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    row = (data.get("pulleys") or [{}])[0]
    kind, centres = row.get("kind", "toothed"), row.get("centres")
    toothed = kind == "toothed"
    if not centres:
        raise IdentifyError("Belt and pulleys: the distance of the shafts is needed")
    if toothed:
        if not all(k in row for k in ("teeth_in", "teeth_out", "pitch")):
            raise IdentifyError("Belt and pulleys: the teeth of both pulleys and the pitch are needed")
        pitch = w.got("pitch", row["pitch"] * 1e-3, "ruler")
        d1, d2 = (row[k] * pitch / math.pi for k in ("teeth_in", "teeth_out"))
        how = "teeth counted"
    else:
        if not all(k in row for k in ("d_in", "d_out")):
            raise IdentifyError("Belt and pulleys: the diameters of both pulleys are needed")
        d1, d2, how = row["d_in"] * 1e-3, row["d_out"] * 1e-3, "caliper"
        w.guess("pitch", w.base["pitch"], "it has no teeth")
    w.values["kind"], w.how["kind"] = "toothed" if toothed else "smooth", ("measured", "as you say")
    w.got("pulley_in", d1, how)
    w.got("pulley_out", d2, how)
    c = w.got("centres", centres * 1e-3, "ruler")
    if c <= (d1 + d2) / 2:
        raise IdentifyError("Belt and pulleys: with these diameters the pulleys would touch. Check the distance of the shafts")
    span, wrap = math.sqrt(c * c - (d2 - d1) ** 2 / 4), math.pi - 2 * math.asin(abs(d2 - d1) / 2 / c)
    w.note("info", f"Ratio {d2 / d1:.3g} to 1. The belt holds {math.degrees(wrap):.0f}° of the smaller pulley" + (f", {row[min('teeth_in', 'teeth_out', key=row.get)] * wrap / TAU:.0f} teeth." if toothed else "."))
    _tension(w, data, span)
    tension = w.values["tension"]
    _gives(w, [(_torque(x) / (d2 / 2), math.radians(x["angle"]) * d2 / 2, 2 / span) for x in _full(data, "stretch", "lever", "grams", "angle")])
    slip = _full(data, "slip", "lever", "grams")
    most = _torque(slip[0]) / (d1 / 2) if slip else None
    if toothed:
        w.got("skip_force", most, "lever at the driving pulley") if most else w.guess("skip_force", 3 * tension, "three times the tension: jump it once to know")
        w.guess("friction_factor", w.base["friction_factor"], "not used: teeth hold it")
    else:
        w.guess("skip_force", w.base["skip_force"], "not used: it has no teeth")
        usual = 0.5 if kind == "smooth" else 1.5
        if most and most < 2 * tension * 0.999:
            w.got("friction_factor", 2 * math.atanh(most / (2 * tension)) / wrap, "where it slips, with its tension")
        else:
            w.guess("friction_factor", usual, "usual for rubber on metal" + (", wedged in its groove" if kind == "vee" else ""))
            if most:
                w.note("warning", "It held more than twice its tension, which no smooth belt can: the tension or the lever is not right.")
        w.against("Slips at", "N", most, 2 * tension * math.tanh(w.values["friction_factor"] * wrap / 2)) if most else None
    turning, bare = _full(data, "turning", "lever", "grams"), _full(data, "turning", "lever_out", "grams_out")
    out = w.got("coulomb_friction", _torque(bare[0], "lever_out", "grams_out"), "lever at the driven pulley, no belt") if bare else w.guess("coulomb_friction", 0.0, "it is in the losses of the belt")
    if turning:
        w.got("loss", max(_torque(turning[0]) - out * d1 / d2, 0.0), "lever at the driving pulley")
    else:
        w.guess("loss", w.base["loss"] * tension / w.base["tension"] * d1 / w.base["pulley_in"], "like the library's belt, for this tension")
    for name, mass, wide in (("motor_inertia", "rotor", "rotor_d"), ("load_inertia", "wheel", "wheel_d")):
        disc = _disc(data, mass, wide)
        w.got(name, disc, "weight and diameter") if disc else w.guess(name, w.base[name], "like the library's part")
    k = 2 * w.values["stiffness"] / span
    moving = 1 / ((d1 / 2) ** 2 / w.values["motor_inertia"] + (d2 / 2) ** 2 / w.values["load_inertia"])
    w.guess("damping", 0.06 * math.sqrt(k * moving), "3 % of critical, usual for rubber")
    w.note("info", f"It swings by itself at about {math.sqrt(k / moving) / TAU:.0f} Hz.")
    return None


def _belt_axis(w: _Work, data: dict[str, Any]) -> dict[str, Any] | None:
    row = (_full(data, "pulleys", "teeth", "pitch", "length", "start") or [None])[0]
    if not row:
        raise IdentifyError("Belt and way: teeth, pitch and both distances are needed")
    pitch = w.got("pitch", row["pitch"] * 1e-3, "ruler")
    d = w.got("pulley", row["teeth"] * pitch / math.pi, "teeth counted")
    length, start = w.got("length", row["length"] * 1e-3, "ruler"), w.got("start", row["start"] * 1e-3, "ruler")
    if start >= length:
        raise IdentifyError("Belt and way: the carriage stands between the motor and the idler")
    w.note("info", f"One turn of the motor moves it {math.pi * d * 1e3:.4g} mm.")
    _tension(w, data, length)
    tension = w.values["tension"]
    rows = []
    for x in _full(data, "stretch", "grams", "moved"):
        near = start + x.get("at", 0.0) * 1e-3
        if near >= length:
            raise IdentifyError("How much it gives: this position is beyond the idler")
        rows.append((x["grams"] * GRAM, x["moved"] * 1e-3, 1 / near + 1 / (2 * length - near)))
    _gives(w, rows)
    most = _one(data, "slip", "grams")
    w.got("skip_force", most * GRAM, "pulled until it jumped") if most else w.guess("skip_force", 3 * tension, "three times the tension: not tried")
    alone = _full(data, "turning", "lever", "grams_in")
    loss = w.got("loss", _torque(alone[0], "lever", "grams_in"), "lever at the motor, no belt") if alone else w.guess("loss", w.base["loss"], "like the library's part")
    drag = _one(data, "turning", "grams")
    w.got("coulomb_friction", max(drag * GRAM - loss / (d / 2), 0.0), "pulled by hand") if drag else w.guess("coulomb_friction", w.base["coulomb_friction"], "like the library's part")
    mass = _one(data, "masses", "kilos")
    if not mass:
        raise IdentifyError("What moves: the weight of the carriage is needed")
    w.got("carriage", mass, "scale")
    sheet, disc = _one(data, "masses", "inertia"), _disc(data, "rotor", "rotor_d")
    if sheet or disc:
        w.got("motor_inertia", sheet * 1e-7 if sheet else disc, "data sheet" if sheet else "weight and diameter")
    else:
        w.guess("motor_inertia", w.base["motor_inertia"], "like the library's part")
    far = w.values["stiffness"] * (1 / length + 1 / length)
    w.guess("damping", 0.06 * math.sqrt(far * mass), "3 % of critical, usual for rubber")
    w.note("info", f"With the motor held the carriage swings at {math.sqrt(far / mass) / TAU:.0f} Hz far from the motor and at {math.sqrt(w.values['stiffness'] * (1 / start + 1 / (2 * length - start)) / mass) / TAU:.0f} Hz near it.")
    return None


_KIND: dict[str, Callable[[_Work, dict[str, Any]], dict[str, Any] | None]] = {
    "brushed": _brushed, "linear": _linear, "servo": _servo, "stepper": _stepper, "brushless": _brushless, "solenoid": _solenoid, "gearbox": _gearbox, "belt": _belt, "belt_axis": _belt_axis}


def base_of(kind: str, answers: dict[str, Any]) -> str:
    """The part of the library whose model is taken."""
    if kind == "brushless" and ((answers or {}).get("poles") or {}).get("drive") == "foc":
        return "mover_gimbal_2804"
    return KINDS[kind]["base"]


def _solve(kind: str, data: dict[str, Any], base: dict[str, Any]) -> tuple[_Work, dict[str, Any] | None]:
    work = _Work(base)
    try:
        return work, _KIND[kind](work, data)
    except (ZeroDivisionError, OverflowError) as error:
        raise IdentifyError("these numbers do not fit together: check them") from error


def work_out(kind: str, answers: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """``base``: the values of the library's part (``base_of``). {values, table, compare, notes, curve}."""
    if kind not in KINDS:
        raise IdentifyError(f"there is no kind {kind!r}")
    data = _numbers(kind, answers)
    work, curve = _solve(kind, data, base)
    # each reading moved by its error: how far the results go
    spread = {name: 0.0 for name in work.values}
    for s in KINDS[kind]["steps"]:
        for k, row in enumerate(data.get(s["id"], [])):
            for f in s["fields"]:
                value = row.get(f["id"])
                if not f["error"] or not isinstance(value, float) or value == 0:
                    continue
                moved = {**data, s["id"]: [{**r, f["id"]: value * (1 + f["error"])} if j == k else r for j, r in enumerate(data[s["id"]])]}
                try:
                    other = _solve(kind, moved, base)[0].values
                except IdentifyError:
                    continue
                for name in spread:
                    if isinstance(work.values[name], str):
                        continue
                    spread[name] += (other.get(name, work.values[name]) - work.values[name]) ** 2
    table = []
    for name, value in work.values.items():
        how, words = work.how[name]
        table.append({"name": name, "value": value, "error": math.sqrt(spread[name]) if how == "measured" and not isinstance(value, str) else None, "how": how, "from": words, "library": base.get(name)})
    for row in work.compare:
        off = abs(row["model"] - row["measured"]) / max(abs(row["measured"]), 1e-12)
        row["off"] = off if abs(row["measured"]) > 1e-9 else None
    poor = [r for r in work.compare if r["unit"] != "A" and (r["off"] or 0) > 0.12]
    if poor:
        work.note("warning", f"{poor[0]['what']}: the model is {poor[0]['off']:.0%} off your reading. One of the readings of this step may be wrong.")
    return {"base": base_of(kind, answers), "values": work.values, "table": table, "compare": work.compare, "notes": work.notes, "curve": curve,
            "done": sorted(data)}
