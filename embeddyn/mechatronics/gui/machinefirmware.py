"""The settings of a machine's own firmware, read so that an emulated controller can drive its digital twin.

* **Klipper**: ``printer.cfg``, with the files it includes. The axes, the extruder and the bed are taken over; the pins become those of the
  emulated STM32F407 (examples/mechatronics/renode/klipper-f407.*). :func:`klipper_config` writes the configuration it runs.
* **grblHAL / Grbl**: what ``$$`` lists. The settings go to the emulated STM32F446 as the first lines of the job.

Without a file the axes are as long as the CAD lets them be and the rest are usual values; ``guessed`` says which.
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

DRIVERS = {"x": ("PD0", "PD1"), "y": ("PD2", "PD3"), "z": ("PD4", "PD5"), "e": ("PD6", "PD7")}
ENDS = {"x": "PE0", "y": "PE1", "z": "PE2"}
MICROSTEPS = 16


def _sections(path: Path, seen: set[Path] | None = None) -> dict[str, dict[str, str]]:
    """The sections of a Klipper configuration; a later one adds to an earlier one, as in Klipper."""
    seen = set() if seen is None else seen
    path = path.resolve()
    if path in seen or len(seen) > 60:
        return {}
    seen.add(path)
    out: dict[str, dict[str, str]] = {}
    at: dict[str, str] | None = None
    key = ""
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("#*#"):                                 # what SAVE_CONFIG keeps at the end of the file
            line = line[3:].lstrip(" ") if line[3:].strip() else ""
        text = re.split(r"(?:^|\s)[#;]", line)[0].rstrip()
        if not text.strip():
            continue
        head = re.match(r"\[([^\]]+)\]", text)
        if head:
            name = head.group(1).strip()
            if name.startswith("include "):
                for file in sorted(path.parent.glob(name[8:].strip())) if not Path(name[8:].strip()).is_absolute() and ".." not in name else ():
                    if file.is_file():
                        for section, rows in _sections(file, seen).items():
                            out.setdefault(section, {}).update(rows)
                at = None
            else:
                at, key = out.setdefault(name, {}), ""
        elif at is not None:
            row = re.match(r"([^\s:=][^:=]*?)\s*[:=]\s*(.*)$", text)
            if row and not line[0].isspace():
                key = row.group(1).strip().lower()
                at[key] = row.group(2).strip()
            elif key:
                at[key] += "\n" + text.strip()
    return out


def _number(rows: dict[str, str], key: str, fallback: float) -> float:
    try:
        value = float(rows[key])
    except (KeyError, ValueError):
        return fallback
    return value if math.isfinite(value) else fallback


def _gear(text: str) -> float:
    out = 1.0
    for a, b in re.findall(r"([\d.]+)\s*:\s*([\d.]+)", text or ""):
        out *= float(a) / float(b) if float(b) else 1.0
    return out


def kind_of(path: Path) -> str:
    """"klipper", "grbl" or "" for a file that is neither."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")[:400_000]
    except OSError:
        return ""
    if re.search(r"^\[(printer|stepper_[xyz])\]", text, re.M):
        return "klipper"
    return "grbl" if len(re.findall(r"^\s*\$1[0-3][0-2]\s*=", text, re.M)) >= 2 else ""


def read(path: Path, mill: bool = False) -> dict[str, Any]:
    """``mill``: what it is if the list has no $32. {"kind", "axes": {x: {travel, low, end, per_turn, …}}, "kinematics", "notes", …} of a settings file."""
    kind = kind_of(path)
    if kind == "klipper":
        rows = _sections(path)
        mcus = [s[4:].strip() for s in rows if s.startswith("mcu ")]
        return {**_klipper(rows, path.name), "mcus": mcus, "places": _places(rows, mcus)}
    if kind == "grbl":
        return _grbl(path.read_text(encoding="utf-8", errors="replace"), path.name, mill)
    raise ValueError(f"{path.name} is neither a Klipper configuration nor the list that Grbl gives for $$")


# what a pin of the configuration is for: (its section, its key) -> the signals of the emulation that go with it
PLACES = {("stepper_x", "step_pin"): ("a",), ("stepper_y", "step_pin"): ("b",), ("stepper_z", "step_pin"): ("z",), ("stepper_x", "endstop_pin"): ("x_end",), ("stepper_y", "endstop_pin"): ("y_end",),
          ("stepper_z", "endstop_pin"): ("z_end",), ("extruder", "step_pin"): ("feed",), ("extruder", "heater_pin"): ("hotend_heater",), ("extruder", "sensor_pin"): ("hotend_level",),
          ("heater_bed", "heater_pin"): ("bed_heater",), ("heater_bed", "sensor_pin"): ("bed_level",), ("fan", "pin"): ("part_fan",), ("heater_fan", "pin"): ("hotend_fan",)}


def _places(rows: dict[str, dict[str, str]], mcus: list[str]) -> dict[str, str]:
    """Which signals are on another board than the main one: {signal: name of the board}. ``extruder: step_pin = toolhead: PD0``"""
    out: dict[str, str] = {}
    for section, q in rows.items():
        for key, value in q.items():
            on = re.match(r"^[\^~!\s]*([\w-]+)\s*:", value)
            for signal in PLACES.get((section.split()[0], key), ()):
                if on and on[1] in mcus:
                    out.setdefault(signal, on[1])
    return out


def _klipper(rows: dict[str, dict[str, str]], name: str) -> dict[str, Any]:
    notes: list[str] = []
    printer = rows.get("printer", {})
    kinematics = printer.get("kinematics", "cartesian").strip().lower()
    if kinematics not in ("corexy", "cartesian"):
        raise ValueError(f"{name}: kinematics {kinematics}. The importer drives corexy and cartesian printers")
    axes: dict[str, dict[str, Any]] = {}
    for axis in "xyz":
        q = rows.get(f"stepper_{axis}")
        if q is None:
            continue
        high = _number(q, "position_max", 200)
        low = min(0.0, _number(q, "position_min", 0))
        end = _number(q, "position_endstop", math.nan)
        if math.isnan(end):
            end = 0.0                                             # a probe finds it
            notes.append(f"{axis} finds its zero with a probe: here an end switch at 0 stands for it.")
        up = q.get("homing_positive_dir", "").lower() == "true" or ("homing_positive_dir" not in q and end > (low + high) / 2)
        axes[axis] = {"high": high, "low": low, "end": end, "up": up, "speed": min(_number(q, "homing_speed", 20), 60 if axis != "z" else 25),
                      "turn": _number(q, "rotation_distance", 40 if axis != "z" else 8) / _gear(q.get("gear_ratio", "")), "steps": int(_number(q, "full_steps_per_rotation", 200))}
    if set(axes) != {"x", "y", "z"}:
        raise ValueError(f"{name}: there is no [stepper_{next(a for a in 'xyz' if a not in axes)}]")
    more = sorted(q for q in rows if re.fullmatch(r"stepper_z\d", q))
    if more:
        notes.append(f"{len(more) + 1} motors move z: one stands for all.")
    e = rows.get("extruder", {})
    out = {"kind": "klipper", "file": name, "kinematics": kinematics, "axes": axes, "speed": _number(printer, "max_velocity", 200), "accel": _number(printer, "max_accel", 3000),
           "z_speed": _number(printer, "max_z_velocity", 15), "z_accel": _number(printer, "max_z_accel", 200),
           "extruder": {"turn": _number(e, "rotation_distance", 22.68 * 5) / _gear(e.get("gear_ratio", "" if e else "50:10")), "steps": int(_number(e, "full_steps_per_rotation", 200)), "nozzle": _number(e, "nozzle_diameter", 0.4),
                        "filament": _number(e, "filament_diameter", 1.75), "hottest": _number(e, "max_temp", 280)},
           "bed": "heater_bed" in rows, "notes": notes, "guessed": []}
    left = sorted({re.split(r"\s", q)[0] for q in rows if re.match(r"tmc|bltouch|probe|bed_mesh|quad_gantry|z_tilt|input_shaper|adxl|neopixel|display|filament_switch|homing_override|safe_z", q)})
    if left:
        notes.append(f"Not taken over from {name}: {', '.join(left)}.")
    return out


def _grbl(text: str, name: str, mill: bool = False) -> dict[str, Any]:
    said = {int(k): float(v) for k, v in re.findall(r"^\s*\$(\d+)\s*=\s*(-?[\d.]+)", text, re.M)}
    axes = {axis: {"high": said.get(130 + k, 200.0), "low": 0.0, "steps_mm": said.get(100 + k, 80.0), "rate": said.get(110 + k, 6000.0), "accel": said.get(120 + k, 500.0)} for k, axis in enumerate("xyz") if 100 + k in said or 130 + k in said}
    if not {"x", "y"} <= set(axes):
        raise ValueError(f"{name}: $100, $101 and $130, $131 say how the axes are; they are not there")
    return {"kind": "grbl", "file": name, "axes": axes, "power": said.get(30, 1000.0), "laser": said.get(32, 0 if mill else 1) == 1, "notes": [], "guessed": []}


def usual(kind: str, travel: dict[str, float], crossed: bool, down: bool, mill: bool = False) -> dict[str, Any]:
    """Settings for a machine whose own are not known: the axes as long as given (mm), belts of 40 mm a turn, a screw of 8 mm."""
    note = "There are no settings of its firmware: speeds, belts and screws are usual values. Give printer.cfg or the list of $$ for the true ones."
    if kind == "grbl":
        return {"kind": "grbl", "file": "", "axes": {a: {"high": float(v), "low": 0.0, "steps_mm": 80.0 if a != "z" else 400.0, "rate": 12000.0 if a != "z" else 1000.0, "accel": 1000.0 if a != "z" else 100.0} for a, v in travel.items()},
                "power": 24000.0 if mill else 1000.0, "laser": not mill, "notes": [note], "guessed": ["steps", "speeds"]}
    axes = {a: {"high": float(v), "low": -1.0 if a == "z" else 0.0, "end": float(v) if a != "z" or down else 0.0, "up": a != "z" or down, "speed": 40.0 if a != "z" else 15.0, "turn": 40.0 if a != "z" else 8.0, "steps": 200} for a, v in travel.items()}
    return {"kind": "klipper", "file": "", "kinematics": "corexy" if crossed else "cartesian", "axes": axes, "speed": 200.0, "accel": 3000.0, "z_speed": 15.0, "z_accel": 200.0,
            "extruder": {"turn": 22.68 / 5, "steps": 200, "nozzle": 0.4, "filament": 1.75, "hottest": 280.0}, "bed": True, "notes": [note], "guessed": ["belts", "speeds", "extruder"]}


def scales(settings: dict[str, Any]) -> dict[str, float]:
    """How many mm one step is."""
    if settings["kind"] == "grbl":
        return {a: 1 / q["steps_mm"] for a, q in settings["axes"].items()}
    return {**{a: q["turn"] / (q["steps"] * MICROSTEPS) for a, q in settings["axes"].items()}, "e": settings["extruder"]["turn"] / (settings["extruder"]["steps"] * MICROSTEPS)}


def boards_of(settings: dict[str, Any]) -> list[str]:
    """The boards beside the main one that Klipper drives something on."""
    used = set((settings.get("places") or {}).values())
    return [b for b in settings.get("mcus") or [] if b in used]


def klipper_config(settings: dict[str, Any], name: str) -> str:
    """The configuration for the emulated controller."""
    places = settings.get("places") or {}

    def on(signal: str) -> str:
        return f"{places[signal]}:" if signal in places else ""
    rows = [f"# {name}, for the emulated STM32F407 of embeddyn; made from {settings['file'] or 'its CAD and usual values'}. The pins are those of the emulation.",
            "[mcu]", "serial: /tmp/klipper_host_mcu", "", *(line for b in boards_of(settings) for line in (f"[mcu {b}]", f"serial: /tmp/klipper_host_mcu/{b}", "")), "[printer]", f"kinematics: {settings['kinematics']}", f"max_velocity: {settings['speed']:g}", f"max_accel: {settings['accel']:g}",
            f"max_z_velocity: {settings['z_speed']:g}", f"max_z_accel: {settings['z_accel']:g}", ""]
    for axis, q in settings["axes"].items():
        step, way = DRIVERS[axis]
        at = on({"x": "a", "y": "b", "z": "z"}[axis])
        # measured: the switch of a slow z is heard a little late
        room = 0.1 if axis == "z" and q["up"] else 0.0
        rows += [f"[stepper_{axis}]", f"step_pin: {at}{step}", f"dir_pin: {at}{way}", *([f"enable_pin: !{at}PD8"] if axis == "x" else []), f"rotation_distance: {q['turn']:.6g}", f"microsteps: {MICROSTEPS}", f"full_steps_per_rotation: {q['steps']}",
                 f"endstop_pin: {on(axis + '_end')}{ENDS[axis]}", f"position_endstop: {q['end'] + (0.08 if room else 0):g}", f"position_max: {max(q['high'], q['end']) + room:g}", f"position_min: {min(q['low'], q['end'], -1 if axis == 'z' else 0):g}",
                 f"homing_speed: {q['speed']:g}", "homing_retract_dist: 3", f"homing_positive_dir: {str(q['up']).lower()}", ""]
    e = settings["extruder"]
    rows += ["[thermistor ntc100k]", "temperature1: 25", "resistance1: 100000", "beta: 3950", "", "[extruder]", f"step_pin: {on('feed')}{DRIVERS['e'][0]}", f"dir_pin: {on('feed')}{DRIVERS['e'][1]}", f"rotation_distance: {e['turn']:.6g}", f"microsteps: {MICROSTEPS}",
             f"full_steps_per_rotation: {e['steps']}", f"nozzle_diameter: {e['nozzle']:g}", f"filament_diameter: {e['filament']:g}", f"heater_pin: {on('hotend_heater')}PE8", "sensor_type: ntc100k", f"sensor_pin: {on('hotend_level')}PA0", "control: pid",
             "pid_Kp: 26", "pid_Ki: 2", "pid_Kd: 6", "min_temp: 0", f"max_temp: {min(e['hottest'], 300):g}", "",
             "[heater_bed]", f"heater_pin: {on('bed_heater')}PE9", "sensor_type: ntc100k", f"sensor_pin: {on('bed_level')}PA1", "control: watermark", "max_delta: 1.0", "min_temp: 0", "max_temp: 120", "",
             "[heater_fan hotend_fan]", f"pin: {on('hotend_fan')}PE10", "heater: extruder", "heater_temp: 50.0", "", "[fan]", f"pin: {on('part_fan')}PE11", "", "[virtual_sdcard]", "path: .", "", "[pause_resume]", "",
             "[gcode_macro CANCEL_PRINT]", "rename_existing: BASE_CANCEL_PRINT", "gcode:", "  TURN_OFF_HEATERS", "  BASE_CANCEL_PRINT", ""]
    return "\n".join(rows)


def grbl_lines(settings: dict[str, Any]) -> list[str]:
    """The settings as lines that go out before the job. It looks for its zero at the low end of x and y, as the emulated program does;
    a milling machine first lifts its spindle to the high end of z."""
    out = []
    for k, axis in enumerate("xyz"):
        if axis in settings["axes"]:
            q = settings["axes"][axis]
            out += [f"${100 + k}={q['steps_mm']:g}", f"${110 + k}={q['rate']:g}", f"${120 + k}={q['accel']:g}", f"${130 + k}={q['high']:g}"]
    if mills(settings):
        # it looks for the switch at a third of what its z can do, or it would run past it
        out += ["$32=0", "$31=0", "$23=3", "$44=4", "$45=3", f"$25={min(3000.0, 0.8 * min(q['rate'] for q in settings['axes'].values())):g}", f"$24={min(300.0, 0.3 * settings['axes']['z']['rate']):g}"]
    return [*out, f"$30={settings['power']:g}"]


def mills(settings: dict[str, Any] | None) -> bool:
    return bool(settings) and settings["kind"] == "grbl" and not settings["laser"] and "z" in settings["axes"]


def block_of(settings: dict[str, Any]) -> dict[str, float]:
    """The block that the test job mills, in the middle of the table: {x, y, wide, deep, thick, tool} in mm; x and y are its corner."""
    far = {a: q["high"] for a, q in settings["axes"].items()}
    asked = settings.get("block") or {}                             # {side, thick, tool}: a ready machine has its own
    side = min(asked.get("side", 100.0), 0.8 * far["x"], 0.8 * far["y"])
    return {"x": (far["x"] - side) / 2, "y": (far["y"] - side) / 2, "wide": side, "deep": side, "thick": min(asked.get("thick", 12.0), 0.3 * far["z"]), "tool": asked["tool"] if "tool" in asked else 6.0 if side >= 50 else 0.1 * side}


def milling_job(settings: dict[str, Any]) -> str:
    """A round plate from the block: a pocket in its middle, four holes, and a rim cut through. The zero of the job is the middle of the block's
    upper side; the program gets it as G54, counted from where the machine found its ends."""
    b, z = block_of(settings), settings["axes"]["z"]
    size, thick, tool = b["wide"] / 100, b["thick"], b["tool"]
    feed, dive = min(3000.0, 0.6 * settings["axes"]["x"]["rate"]), min(600.0, 0.6 * z["rate"])
    safe, rim, step = min(3.0, 0.1 * z["high"]), 40 * size + tool / 2, thick / 3
    rows = ["; A round plate: a pocket, four holes and a rim, milled from a block in the middle of the table. Zero is the middle of its upper side.", "$H", "G21 G90 G17 G54",
            f"G10 L2 P1 X{b['x'] + b['wide'] / 2:.3f} Y{b['y'] + b['deep'] / 2:.3f} Z{thick - z['high']:.3f}", f"M3 S{0.75 * settings['power']:.0f}", "G4 P0.5", f"G0 X0 Y0 Z{safe:.2f}"]          # from its upper end down and across in one go
    wide = 16 * size                                                 # the pocket: rings from the middle outwards, half a cutter apart
    for depth in (thick / 6, thick / 3):
        rows.append(f"G1 Z{-depth:.2f} F{dive:.0f}")
        r = 0.0
        while r < wide - 1e-6:
            r = min(wide, r + tool / 2)
            rows += [f"G1 X{r:.2f} Y0 F{feed:.0f}", f"G2 X{r:.2f} Y0 I{-r:.2f} J0"]
        rows.append(f"G1 X0 Y0")
    rows.append(f"G0 Z{safe:.2f}")
    for x, y in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
        rows += [f"G0 X{x * 20 * size:.2f} Y{y * 20 * size:.2f}", f"G1 Z{-thick - 0.3:.2f} F{dive:.0f}", f"G0 Z{safe:.2f}"]
    rows.append(f"G0 X{rim:.2f} Y0")
    for k in (1, 2, 3):
        rows += [f"G1 Z{-(k * step + (0.3 if k == 3 else 0)):.2f} F{dive:.0f}", f"G2 X{rim:.2f} Y0 I{-rim:.2f} J0 F{feed:.0f}"]
    return "\n".join([*rows, f"G0 Z{safe:.2f}", "M5", "G53 G0 Z-1", "M2", ""])


def moved_job(text: str, over: tuple[float, float], size: float = 1.0) -> str:
    """A job shifted and scaled in x and y, so that it lies on another table."""
    def one(match: re.Match[str]) -> str:
        axis, value = match.group(1), float(match.group(2))
        return f"{axis}{value * size + over['XY'.index(axis)]:.2f}"
    return "\n".join(line if line.lstrip().startswith((";", "$")) else re.sub(r"([XY])(-?[\d.]+)", one, line) for line in text.splitlines()) + "\n"


def reach_of(text: str) -> tuple[list[float], list[float]]:
    """(lowest, highest) x and y of a job."""
    spots = [[float(v) for v in re.findall(rf"^G[01]\b[^;\n]*?{axis}(-?[\d.]+)", text, re.M)] for axis in "XY"]
    return [min(q, default=0.0) for q in spots], [max(q, default=0.0) for q in spots]
