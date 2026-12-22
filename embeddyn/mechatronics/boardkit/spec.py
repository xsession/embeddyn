"""A board described in a file, turned into a dev board of the Lab.

``board.yaml`` says what is on a board; embeddyn builds the rest: the Renode platform with the parts' models and wiring,
the signals, and the picture of the board with its live LEDs, buttons, displays and motors.

    id: garden_controller
    name: Garden controller
    mcu: STM32F411CE
    console: usart2
    size: [80, 50]                 # millimetres
    firmware: build/app.elf        # optional: what it runs when nothing else is chosen
    parts:
      - {id: ok, kind: led, pin: PC13, active_low: true, color: green, at: [10, 8]}
      - {id: start, kind: button, pin: PA0, at: [10, 40]}
      - {id: screen, kind: oled, pins: {bus: i2c1}, address: 0x3C, at: [40, 20]}
      - {id: valve, kind: servo, pin: PB6}

``kinds.py`` lists the kinds of parts. A part without ``at`` gets a place of its own; one that cannot be emulated as
described is still drawn, and the reason is reported.
"""
from __future__ import annotations

import copy
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..devboards import DevBoard, extras_text, script_text
from .. import libraries
from . import chips
from . import displays
from .kinds import KINDS, PartError, PartView, Wiring

FILE = "board.yaml"
GREEN_PCB = "#12513c"
_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


class BoardError(ValueError):
    """The board file cannot be used at all; the message says what to fix."""


@dataclass
class Built:
    """A board file, ready for the Lab: the board and what is worth knowing about it."""
    board: DevBoard
    findings: list[dict[str, str]] = field(default_factory=list)    # {level: error | warning | info, part, message}

    @property
    def errors(self) -> list[dict[str, str]]:
        return [f for f in self.findings if f["level"] == "error"]


def identifier(text: str, fallback: str = "board") -> str:
    """A name usable for signals and Renode: "DS1 (power)" -> "ds1_power"."""
    name = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
    return name if re.match(r"^[a-z]", name) else f"{fallback}_{name}".strip("_")


def read(path: Path) -> dict[str, Any]:
    path = path / FILE if path.is_dir() else path
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise BoardError(f"{path}: {error}") from None
    if not isinstance(raw, dict):
        raise BoardError(f"{path}: not a board description")
    return raw


def dump(raw: dict[str, Any]) -> str:
    """The board file's text, with one line per part."""
    order = ("id", "name", "mcu", "platform", "console", "size", "shape", "corner", "color", "photo", "firmware", "notes")
    head = {key: raw[key] for key in order if raw.get(key) not in (None, "", [])}
    rest = {key: value for key, value in raw.items() if key not in order and key not in ("parts", "drawing", "connectors", "test_points", "test_access") and value not in (None, "", [])}

    def flow(value: Any) -> str:
        return yaml.safe_dump(value, default_flow_style=True, sort_keys=False, width=10_000, allow_unicode=True).strip()
    lines = ["# A board for embeddyn's Lab; the Lab's \"+ Board\" edits it too. Places and sizes are in millimetres from the",
             "# top left corner of the board.", ""]
    lines += [f"{key}: {flow(value).removesuffix('...').strip()}" for key, value in {**head, **rest}.items()]
    for key in ("parts", "drawing", "connectors", "test_points", "test_access"):   # connectors: see partsbom.py, test_*: drc/logic.py
        if raw.get(key):
            lines += ["", f"{key}:", *(f"  - {flow(item)}" for item in raw[key])]
    return "\n".join(lines) + "\n"


def arrange(raw: dict[str, Any]) -> dict[str, Any]:
    """Give every part a place: the ones without are set in rows on the board, or beside it when the board's own
    parts have theirs (a servo hangs on a cable)."""
    displays.register()                                  # the display modules, as part kinds
    raw = copy.deepcopy(raw)
    parts = [p for p in raw.get("parts") or [] if isinstance(p, dict) and p.get("kind") in KINDS]
    missing = [p for p in parts if not p.get("at")]
    placed = [p for p in parts if p.get("at")]
    if not missing:
        raw.setdefault("size", [80.0, 50.0])
        return raw
    size_of = lambda p: tuple(p.get("size") or KINDS[p["kind"]].size)          # noqa: E731
    free = [p for p in missing if not (KINDS[p["kind"]].offboard or placed)]
    beside = [p for p in missing if p not in free]
    order = {"Displays": 0, "Touch": 0, "Other": 1, "Sensors": 2, "Sound": 3, "Actuators": 4, "Indicators": 5, "Controls": 6}
    free.sort(key=lambda p: order.get(KINDS[p["kind"]].group, 1))
    width = float((raw.get("size") or [80.0, 0])[0])
    width = max([width if raw.get("size") else 80.0, *(size_of(p)[0] + 10 for p in free)])
    x, y, row, group = 6.0, 6.0, 0.0, None
    for part in free:
        w, h = size_of(part)
        if x + w > width - 4 or (group is not None and KINDS[part["kind"]].group != group and row > 0):
            x, y, row = 6.0, y + row + 8.0, 0.0
        part["at"] = [round(x + w / 2, 1), round(y + h / 2, 1)]
        x, row, group = x + w + 6.0, max(row, h), KINDS[part["kind"]].group
    if free and not (raw.get("size") and y + row + 5 <= raw["size"][1]):
        raw["size"] = [width, round(max(y + row + 7.0, 25.0), 1)]
    raw.setdefault("size", [80.0, 50.0])
    left, top, column = float(raw["size"][0]) + 8.0, 2.0, 0.0
    for part in beside:
        w, h = size_of(part)
        if top > 2.0 and top + h > max(float(raw["size"][1]), 40.0):
            left, top, column = left + column + 6.0, 2.0, 0.0
        part["at"] = [round(left + w / 2, 1), round(top + h / 2, 1)]
        top, column = top + h + 8.0, max(column, w)
    return raw


def _models(wiring: Wiring) -> tuple[str, dict[str, str]]:
    """The parts as platform text, and where each bus device ended up."""
    paths: dict[str, str] = {}
    text = "\n\n".join(wiring.models)
    for bus, devices in wiring.selects.items():
        # SERCOM takes the SPI slave at 0; the AVR SPI registers slaves by their chip select pin, -1 = always selected
        slot = " 0" if bus.lower().startswith("sercom") else " -1" if re.search(r"\bAVR\w*_SPI$", wiring.chip.peripherals.get(bus, "")) else ""
        if len(devices) == 1 and devices[0][2] is None:    # with a chip select the part also sees where a transfer ends
            name = devices[0][0]
            text = text.replace(f"<{bus}:{name}>", f"{bus}{slot}")
            paths[name] = f"sysbus.{bus}.{name}"
            continue
        mux = [f"// {bus}: chip selects, active low", f"{bus}Select: SPI.SPIMultiplexer @ {bus}{slot}", "    multipleSelection: true",
               "    init:", *(f"        SetActiveLow {k}" for k in range(len(devices)))]
        for k, (name, _, select) in enumerate(devices):
            text = text.replace(f"<{bus}:{name}>", f"{bus}Select {k}")
            paths[name] = f"sysbus.{bus}.{bus}Select.{name}"
            if select is None:
                raise PartError(f"{name}: shares {bus} with another part, so it needs its chip select pin")
            wiring.wire(select, f"{bus}Select@{k}")
        text = "\n".join(mux) + "\n\n" + text
    for match in re.finditer(r"^(\w+): [\w.]+ @ (\w+) 0x[0-9A-Fa-f]+$", text, re.M):
        paths.setdefault(match[1], f"sysbus.{match[2]}.{match[1]}")
    for gpio, outputs in sorted(wiring.wires.items()):
        text += f"\n\n{gpio}:" + "".join(f"\n    {pin} -> {' | '.join(receivers)}" for pin, receivers in sorted(outputs.items()))
    return text.strip(), paths


def outline(raw: dict[str, Any]) -> list[list[float]] | None:
    """The board's edge as points in mm, None for a rectangle. ``shape``: round (a circle, or an ellipse when the size is
    not square) or rounded (corners of ``corner`` mm) follow the size; else ``outline`` lists the points."""
    shape = raw.get("shape") or ""
    width, height = (float(v) for v in raw.get("size") or (80, 50))
    if shape == "round":
        return [[round(width / 2 * (1 + math.cos(a)), 3), round(height / 2 * (1 + math.sin(a)), 3)]
                for a in (2 * math.pi * k / 72 for k in range(72))]
    if shape == "rounded":
        r = max(0.0, min(float(raw.get("corner") or 3), width / 2, height / 2))
        middles = ((width - r, height - r), (r, height - r), (r, r), (width - r, r))
        return [[round(x + r * math.cos(a), 3), round(y + r * math.sin(a), 3)] for n, (x, y) in enumerate(middles)
                for a in (math.pi / 2 * (n + k / 9) for k in range(10))]
    if shape:
        raise BoardError(f"the board's shape {shape!r}: round, rounded, or leave it out and give an outline")
    points = raw.get("outline")
    if not points:
        return None
    try:
        points = [[float(x), float(y)] for x, y in points]
    except (TypeError, ValueError):
        raise BoardError("the board's outline: a list of points [x, y] in mm") from None
    if len(points) < 3 or not all(math.isfinite(v) for p in points for v in p):
        raise BoardError("the board's outline needs three points or more")
    return points


def plain(raw: dict[str, Any]) -> dict[str, Any]:
    """A picture of a board whose chip is not known yet: every part where it sits, as a box."""
    displays.register()                                  # the display modules, as part kinds
    shapes = list(raw.get("drawing") or [])
    for part in raw.get("parts") or []:
        kind = KINDS.get(part.get("kind"))
        if kind is None or not part.get("at"):
            continue
        w, h = part.get("size") or kind.size
        shapes.append({"type": "body", "x": part["at"][0], "y": part["at"][1], "w": w, "h": h, "part": part.get("id"),
                       "label": part.get("label") or part.get("id"), "style": part.get("look", "chip"), "dead": kind.id != "picture",
                       **({"turn": part["turn"]} if part.get("turn") else {})})
    width, height = raw["size"]
    edge = outline(raw)
    extent = [(s["x"] + s.get("w", 0) / 2, s["y"] + s.get("h", 0) / 2) for s in shapes if "x" in s]
    return {"name": raw.get("name") or "", "width": max([width, *(x + 2 for x, _ in extent)]), "height": max([height, *(y + 2 for _, y in extent)]),
            "board": [width, height], "color": raw.get("color") or GREEN_PCB, "shapes": shapes,
            **({"outline": edge} if edge else {})}


def build(raw: dict[str, Any], folder: Path) -> Built:
    """The dev board a description stands for. ``folder`` is where its scripts go (and its photo and firmware are)."""
    displays.register()                                  # the display modules, as part kinds
    raw = arrange(raw)
    findings: list[dict[str, str]] = []

    def note(level: str, message: str, part: str = "") -> None:
        findings.append({"level": level, "part": part, "message": message})

    board_id = str(raw.get("id") or "")
    if not _ID.match(board_id):
        raise BoardError(f"the board's id {board_id!r}: use letters, digits and _, starting with a letter")
    name = str(raw.get("name") or board_id)
    mcu = str(raw.get("mcu") or "")
    platform = str(raw.get("platform") or "").removesuffix(".repl").removeprefix("platforms/")
    if not platform:
        if chips.platforms_root() is None:
            raise BoardError("Renode not found (set RENODE_BIN): its platform files describe the chips")
        found = chips.find(mcu) if mcu else None
        if found is None:
            raise BoardError(f"Renode has no chip called {mcu!r}: choose the closest one as the platform" if mcu
                             else "which microcontroller is on the board?")
        platform = found[0]
        if not found[1]:
            note("warning", f"Renode has no {mcu}; {platform.split('/')[-1]} from the same family stands in for it")
    try:
        chip = chips.load(platform)
    except (ValueError, FileNotFoundError) as error:
        raise BoardError(str(error)) from None
    consoles = chip.names("uart")
    try:
        console = chip.peripheral("uart", str(raw["console"])) if raw.get("console") else (consoles[0] if consoles else "")
    except ValueError as error:
        raise BoardError(str(error)) from None
    if not console:
        note("info", f"{platform} has no serial port, so there is no console")

    # each part on its own first, so one that cannot work leaves the others alone
    good, names = Wiring(chip), set()
    shapes: list[dict[str, Any]] = []
    for position, part in enumerate(raw.get("parts") or []):
        if not isinstance(part, dict) or part.get("kind") not in KINDS:
            note("error", f"part {position + 1}: unknown kind {part.get('kind') if isinstance(part, dict) else part!r}", str((part or {}).get("id", "") if isinstance(part, dict) else ""))
            continue
        kind, part_id = KINDS[part["kind"]], str(part.get("id") or "")
        if not _ID.match(part_id):
            note("error", f"part {position + 1} ({kind.title}): its id {part_id!r} must be letters, digits and _", part_id)
            continue
        view = PartView(part, kind, chip, folder)
        try:
            if part_id in names:
                raise PartError(f"{part_id}: two parts have this id")
            if part.get("emulate") is False:
                raise PartError("")
            trial = copy.deepcopy(good)
            trial.chip = chip
            kind.build(trial, view)
            made = [m.split(":")[0] for m in trial.models[len(good.models):]]
            if any(name in chip.peripherals for name in made):
                raise PartError(f"{part_id}: the chip has a peripheral of this name; call the part something else")
            _models(copy.deepcopy(trial))                    # chip selects that clash show here
        except (PartError, ValueError, TypeError) as error:
            if str(error):
                note("error" if kind.id != "picture" else "info", str(error), part_id)
            shapes.append(view.place(type="body", label=view.label, style="chip", dead=True))
            names.add(part_id)
            continue
        names.add(part_id)
        shapes += trial.shapes[len(good.shapes):]
        good = trial
    models, paths = _models(good)
    if good.leds or good.wires or good.speakers:           # something an output pin drives
        wired, routes = chips.timer_wiring(chip)
        if routes:
            models = f"{models}\n\n// the timers' outputs, which this platform leaves open\n{routes}".strip()
        elif not wired:
            note("info", f"Renode's {platform} does not connect the timers to the pins: parts react to pins the program switches "
                         "itself, not to hardware PWM")
    knobs = tuple(k if "<" not in k.target else type(k)(**{**k.__dict__, "target": re.sub(r"<(\w+)>", lambda m: paths[m[1]], k.target)})
                  for k in good.knobs)

    used: dict[tuple[str, int], list[str]] = {}
    for led in good.leds:
        used.setdefault((led.gpio, led.pin), []).append(led.name)
    for button in good.buttons:
        used.setdefault((button.gpio, button.pin), []).append(button.name)
    for (gpio, pin), owners in used.items():
        if len(owners) > 1:
            note("warning", f"{gpio} {pin} is used by {' and '.join(owners)}", owners[0])

    image = (folder / str(raw["firmware"])).resolve() if raw.get("firmware") else None
    if image is not None and not image.is_file():
        note("warning", f"firmware {raw['firmware']}: no such file; choose one on the board in the Lab")
        image = None
    shapes = _touch_on_screens(shapes, note)
    width, height = (float(v) for v in raw["size"])
    extent = [(s["x"] + s["w"] / 2, s["y"] + s["h"] / 2) for s in shapes]
    picture = {"name": name, "width": round(max([width, *(x + 2 for x, _ in extent)]), 2),
               "height": round(max([height, *(y + 2 for _, y in extent)]), 2), "board": [width, height],
               "color": str(raw.get("color") or GREEN_PCB), "shapes": [*(raw.get("drawing") or []), *shapes]}
    picture["labels"] = bool(raw.get("labels", not raw.get("photo") and not raw.get("drawing")))
    edge = outline(raw)
    if edge:
        picture["outline"] = edge
    if raw.get("photo"):
        photo = (folder / str(raw["photo"])).resolve()
        if photo.is_file():
            picture["photo"] = f"/api/board-photo?board={board_id}&v={int(photo.stat().st_mtime)}"
        else:
            note("warning", f"photo {raw['photo']}: no such file")
    own_chip = libraries.platform_files().get(platform)
    sources = libraries.models_for(models + ("\n" + own_chip.read_text(encoding="utf-8", errors="replace") if own_chip else ""), folder)
    for extra in raw.get("include") or ():
        path = (folder / str(extra)).resolve()
        if path.is_file():
            sources += [path] if path not in sources else []
        else:
            note("error", f"include {extra}: no such file")
    board = DevBoard(
        board_id, name, mcu or platform.split("/")[-1], platform, board_id[:24], console, tuple(good.leds), tuple(good.buttons),
        tuple(good.displays), demo=False, notes=str(raw.get("notes") or ""), load=str(raw.get("load") or chip.load_command(image)),
        before=tuple(raw.get("setup") or ()), reset="RESET", speakers=tuple(good.speakers), microphones=tuple(good.microphones),
        can=_can(chip, raw, note), knobs=knobs, taps=tuple(good.taps), models=models, embedded=tuple(sorted(good.peripherals)),
        folder=folder, picture=picture, image=image, sources=tuple(sources))
    return Built(board, findings)


def _touch_on_screens(shapes: list[dict[str, Any]], note: Any) -> list[dict[str, Any]]:
    """A touch panel's mark goes onto the display it lies on: the Lab's clicks on that screen become touches."""
    screens = [s for s in shapes if s.get("type") == "display"]
    for touch in [s for s in shapes if s.get("type") == "touch"]:
        wanted = touch.get("screen") or ""
        under = [s for s in screens if s.get("part") == wanted] if wanted else screens if len(screens) == 1 else []
        if under:
            under[0]["touch"] = touch["signal"]
        else:
            note("warning", f"{touch['part']}: which display does it lie on? (its screen option)" if not wanted
                 else f"{touch['part']}: there is no display {wanted!r}", touch["part"])
    return [s for s in shapes if s.get("type") != "touch"]


def _can(chip: chips.Chip, raw: dict[str, Any], note: Any) -> str:
    if not raw.get("can"):
        return ""
    try:
        return chip.peripheral("can", str(raw["can"]))
    except ValueError as error:
        note("error", str(error))
        return ""


def write_scripts(board: DevBoard) -> list[Path]:
    """The board's Renode files, beside its board.yaml; only touched when they change."""
    board.folder.mkdir(parents=True, exist_ok=True)
    script = script_text(board, directory=board.folder)
    if board.image is None:                                # the Lab (or the user) names the program
        script = script.replace(f"\n{board.load}\n", "\n")
        script = script.replace("# No demo firmware for this board: the Lab passes the firmware you choose as $bin.\n",
                                f"$bin?=\"\"\n# The Lab passes the firmware you choose as $bin.\n{board.load}\n")
    script = re.sub(r"@((?:/|[A-Za-z]:[\\/])[^\s;]+)", lambda m: _relative(m[1], board.folder), script)
    written = []
    for path, text in ((board.script, script), (board.extras, extras_text(board))):
        if path is None:
            continue
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            temporary = path.with_suffix(path.suffix + ".new")
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, path)
            written.append(path)
    return written


def _relative(path: str, folder: Path) -> str:
    """Files of the same checkout or library by relative path, so the board's folder can be moved with it."""
    root = Path(__file__).resolve().parents[3]
    inside = libraries.around(folder)
    if inside and inside.path in Path(path).resolve().parents:
        root = inside.path
    if root in Path(path).resolve().parents and root in folder.resolve().parents:
        return f"$ORIGIN/{os.path.relpath(path, folder.resolve()).replace(os.sep, '/')}"
    return f"@{Path(path).as_posix()}"
