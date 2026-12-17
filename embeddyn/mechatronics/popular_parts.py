"""The 1000 most popular microcontrollers, sensors, displays and actuators, and which of them embeddyn emulates.

``boardkit/popular_parts.json`` holds the ranked list: 300 microcontrollers, 350 sensors, 150 displays and 200 actuators and
their driver chips, ranked by their presence on development boards and maker modules, in libraries (Arduino, PlatformIO,
ESPHome, Tasmota, TFT_eSPI, u8g2, Klipper) and in developer surveys, each row with its evidence and sources. ``overall`` mixes
the four lists by their relative rank. The ranks past the first few dozen of each list are coarse.

``python -m embeddyn.mechatronics.popular_parts refresh [RENODE_TREE]`` sets each row's status from the trees:

* ``supported``: a chip file of that part (microcontrollers), or a sensor model or driver, a board part kind or a catalog part
  with an electrical model (``arduino_parts``) of that name;
* ``relative``: only a chip file of a relative (another member of the family) - ``target new`` starts from it;
* ``unfinished``: a chip file marked ``// UNFINISHED``;
* ``in tree``: a Renode model of that name that embeddyn does not offer yet;
* ``missing``.

Rows the research matched to a generic model (``supported_by``: DHT22 to ``DHT``, TMC2209 to ``StepDirDriver``) keep that.
``python -m embeddyn.mechatronics.popular_parts doc`` writes ``docs/reference/popular-parts.md``; ``gaps [N] [CATEGORY]``
prints the most popular parts that are not supported.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

TABLE = Path(__file__).with_name("boardkit") / "popular_parts.json"
DOC = Path(__file__).resolve().parents[2] / "docs" / "reference" / "popular-parts.md"
CATEGORIES = ("mcu", "sensor", "display", "actuator")
_MODELS = Path("src") / "Infrastructure" / "src" / "Emulator" / "Peripherals" / "Peripherals"


def rows() -> list[dict[str, Any]]:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _key(part: str) -> str:
    return _norm(re.split(r"[ /(]", part.strip())[0]) or _norm(part)


def known_names(tree: Path | None) -> dict[str, str]:
    """Normalised name -> where: Renode model classes and [Chip] names, sensor drivers, board part kinds, catalog parts."""
    found: dict[str, str] = {}
    if tree is not None and (tree / _MODELS).is_dir():
        for path in (tree / _MODELS).rglob("*.cs"):
            text = path.read_text(encoding="utf-8", errors="replace")
            for name in re.findall(r"\bclass\s+(\w+)", text):
                found.setdefault(_norm(name), f"{path.parent.name}.{name}")
            for name in re.findall(r'\[Chip\("([^"]+)"', text):
                found.setdefault(_norm(name), f"{path.parent.name}.{name}")
    from .boardkit import sensors
    for name in sensors.table():
        found[_norm(name)] = f"sensor {name}"
    module = Path(__file__).resolve().parents[2] / "externals" / "chsm" / "languages" / "c" / "modules" / "devices" / "sensor" / "src" / "chips"
    for path in module.glob("*.c"):
        for name in re.findall(r"^const sensor_chip_tst sensor_(\w+)_st", path.read_text(encoding="utf-8", errors="replace"), re.M):
            found.setdefault(_norm(name), f"driver {name}")
    def offered(name: str, where: str) -> None:            # a kind or catalog part outranks a bare Renode model of that name
        if not found.get(name, "").startswith(("sensor ", "driver ", "kind ", "catalog ")):
            found[name] = where
    from .boardkit.kinds import KINDS
    for name in KINDS:
        offered(_norm(name), f"kind {name}")
    from .arduino_parts import parts
    for part in parts():                                    # catalog modules with an electrical model (MQ-2 as AnalogSensor)
        if part.get("renode_class") and part["kind"] != "devboard":
            for name in {part["id"], part["model"].split()[0], part["id"].split("-")[0], part["renode_class"].split(".")[-1]}:
                if name == part["id"] or len(_norm(name)) >= 4:
                    offered(_norm(name), f"catalog {part['id']} ({part['renode_class']})")
    return found


def chip_files(base: Path | None) -> dict[str, tuple[str, bool]]:
    """Normalised file name -> (platform, unfinished) of the chip files."""
    out: dict[str, tuple[str, bool]] = {}
    if base is None:
        return out
    for path in (base / "cpus").rglob("*.repl"):
        first = path.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0]
        out[_norm(path.stem)] = (path.relative_to(base).with_suffix("").as_posix(), first.startswith("// UNFINISHED"))
    return out


def status(row: dict[str, Any], names: dict[str, str], files: dict[str, tuple[str, bool]], base: Path | None = None) -> tuple[str, str | None]:
    """(status, where) of one row."""
    key = _key(row["part"])
    if row["category"] == "mcu":
        def other_die(stem: str) -> bool:                   # atmega16 is not the atmega168, esp32 not the esp32s3
            rest = key[len(stem):]
            return bool(re.match(r"[0-9]", rest) or stem.startswith("esp32") and re.match(r"[schp][0-9]", rest))
        exact = [(stem, value) for stem, value in files.items() if len(stem) >= 5 and key.startswith(stem) and not other_die(stem)]
        if exact:
            stem, (platform, unfinished) = max(exact, key=lambda item: len(item[0]))
            return ("unfinished" if unfinished else "supported"), platform
        if row.get("supported_by"):
            return "supported", row["supported_by"]
        if base is not None:
            from .targetkit import relatives
            near = relatives(key, base, most=1)
            if near:
                return "relative", near[0]
        return "missing", None
    if key in names and names[key].startswith(("sensor ", "driver ", "kind ", "catalog ")):
        return "supported", names[key]
    if row.get("supported_by"):
        return "supported", row["supported_by"]
    if key in names:
        return "in tree", names[key]
    return "missing", None


def refresh(tree: Path | None = None) -> Counter[str]:
    """Recompute every row's status; returns the counts."""
    if tree is None:
        from .sensorkit import renode_tree
        tree = renode_tree()
    names = known_names(tree)
    base = tree / "platforms" if tree else None
    files = chip_files(base)
    table = rows()
    for row in table:
        row["status"], row["found_in_tree"] = status(row, names, files, base)
    TABLE.write_text(json.dumps(table, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return Counter(row["status"] for row in table)


def gaps(count: int = 40, category: str | None = None) -> list[dict[str, Any]]:
    return [row for row in rows() if row["status"] != "supported" and (category is None or row["category"] == category)][:count]


def _cell(text: Any) -> str:
    return " ".join(str(text or "").split()).replace("|", "/")


def doc() -> str:
    table = rows()
    counts = Counter((row["category"], row["status"]) for row in table)
    lines = ["# The 1000 most popular parts", "",
             "Microcontrollers, sensors, displays and actuators ranked by how much embedded developers and makers use them, and "
             "whether embeddyn emulates each. Generated by `python -m embeddyn.mechatronics.popular_parts doc` from "
             "`embeddyn/mechatronics/boardkit/popular_parts.json`, which also holds each part's evidence and sources.", "",
             "How they were ranked: presence on development boards and maker modules (Arduino, Adafruit, SparkFun, Seeed, "
             "Waveshare, Pololu, Nucleo, the Zephyr and PlatformIO board lists), in libraries (Arduino and PlatformIO registries, "
             "ESPHome, Tasmota, TFT_eSPI, u8g2, LovyanGFX, Klipper, SimpleFOC) and developer surveys (JetBrains State of "
             "Embedded 2025). The first few dozen of each list are ordered with care; further down, neighbours a few dozen "
             "places apart are not meaningfully ordered. `overall` interleaves the four lists by relative rank.", "",
             "| Category | Parts | Supported | Relative only | Unfinished | Model not offered yet | Missing |", "|---|---|---|---|---|---|---|"]
    for category in CATEGORIES:
        total = sum(n for (c, _), n in counts.items() if c == category)
        lines.append(f"| {category} | {total} | {counts[(category, 'supported')]} | {counts[(category, 'relative')]} | "
                     f"{counts[(category, 'unfinished')]} | {counts[(category, 'in tree')]} | {counts[(category, 'missing')]} |")
    lines += ["", "Status: *supported* - a chip file of the part, or a model, driver or board part kind that runs it (some through a "
              "generic model, as the DHT22 through `DHT` or a TMC2209's step and direction through `StepDirDriver`); *relative* - "
              "a chip file of another member of the family, from which `embeddyn mechatronics target new` starts; *in tree* - "
              "Renode has a model, embeddyn does not offer it yet.", ""]
    names = {"mcu": "Microcontrollers", "sensor": "Sensors", "display": "Displays", "actuator": "Actuators and their drivers"}
    for category in CATEGORIES:
        lines += [f"## {names[category]}", "", "| # | Part | Maker | Kind | Interfaces | Status | Where |", "|---|---|---|---|---|---|---|"]
        for row in (r for r in table if r["category"] == category):
            where = row.get("found_in_tree") or row.get("supported_by") or ""
            lines.append(f"| {row['rank']} | {_cell(row['part'])} | {_cell(row.get('maker'))} | {_cell(row.get('subcategory'))} | "
                         f"{_cell(row.get('interfaces'))} | {row['status']} | {_cell(where)} |")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    command = argv[0] if argv else "gaps"
    if command == "refresh":
        print(dict(refresh(Path(argv[1]) if len(argv) > 1 else None)))
    elif command == "doc":
        DOC.write_text(doc(), encoding="utf-8")
        print(DOC)
    elif command == "gaps":
        count = int(argv[1]) if len(argv) > 1 else 40
        for row in gaps(count, argv[2] if len(argv) > 2 else None):
            print(f"{row['overall']:4} {row['category']:8} {row['part'][:30]:30} {row['status']:10} {row.get('found_in_tree') or ''}")
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
