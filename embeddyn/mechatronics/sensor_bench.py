"""Reads sensor models with CHSM's sensor drivers and compares: what is set in the model has to come out of the firmware.

``python -m embeddyn.mechatronics.sensor_bench [CHIP ...]`` runs ``examples/mechatronics/sensors`` (an STM32L476) in Renode once
for each chip, the driver from ``externals/chsm/languages/c/modules/devices/sensor`` on one side of the bus and the model on the
other. Both are written from the data sheet independently, so a wrong scale, register or bit order in one of them shows.

A channel of the driver belongs to the model's value of the same name (``acceleration_x`` to ``AccelerationX``). ``CASES`` has
what cannot be told from that: other names, tolerances and the range to try.

While a chip is being written: ``--with driver.c --with Model.cs --with cases.py [--renode TREE] CHIP`` builds a firmware with only
that driver file, lets Renode compile the model on the fly and takes the cases from a Python file with a dictionary ``CASES``.
"""
from __future__ import annotations

import argparse
import math
import os
import re
import runpy
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .boardkit import sensors

ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "examples" / "mechatronics" / "sensors-l476.elf"
MODULE = ROOT / "externals" / "chsm" / "languages" / "c" / "modules" / "devices" / "sensor"
TO_CHANNEL = {("Pa", "hPa"): 0.01, ("hPa", "Pa"): 100.0, ("G", "uT"): 100.0, ("uT", "G"): 0.01, ("mm", "cm"): 0.1, ("gauss", "uT"): 100.0,
              ("kPa", "hPa"): 10.0, ("psi", "hPa"): 68.9475729, ("mT", "uT"): 1000.0}


@dataclass
class Case:
    """How a chip is tried when the defaults do not fit."""
    chip: str = ""                                                  # the model's chip, when the driver serves several
    tolerance: float | dict[str, float] = 0.0                       # in the channel's unit; 0: 1 % of the value plus 0.5 % of the tried range
    names: dict[str, str] = field(default_factory=dict)             # channel: the model's value
    values: dict[str, tuple[float, float]] = field(default_factory=dict)    # the model's value: the two settings to try
    skip: tuple[str, ...] = ()                                      # channels that are only printed
    seconds: float = 1.5                                            # for the first values
    settle: float = 1.2                                             # for the second ones


def cases() -> dict[str, Case]:
    from .sensor_cases import CASES
    return CASES


def drivers(sources: list[Path] | None = None) -> list[str]:
    if sources:
        return [name for path in sources for name in re.findall(r"^const sensor_chip_tst sensor_(\w+)_st ", path.read_text(encoding="utf-8"), re.M)]
    text = (MODULE / "inc" / "sensor_chips.h").read_text(encoding="utf-8")
    return re.findall(r"\bX\((\w+)\)", re.search(r"#define SENSOR_CHIP_LIST.*?#endif", text, re.S)[0])


def two_values(name: str, row: list) -> tuple[float, float]:
    """Two settings inside the range, uneven ones, the first as far from a power-on value as from the ends."""
    _, unit, start, low, high, _ = row
    if unit == "degC":
        low, high = max(low, 5.0), min(high, 80.0)
    if unit == "g":
        low, high = max(low, -1.9), min(high, 1.9)
    if unit == "deg/s":
        low, high = max(low, -240.0), min(high, 240.0)
    if unit in ("lx", "ppm", "ppb"):
        high = min(high, 5000.0)
    share = sum(map(ord, name)) % 7 / 100                           # the axes differ, so that swapped ones show
    return tuple(float(f"{low + (high - low) * (part + share):.4g}") for part in (0.31, 0.72))


@dataclass
class Result:
    driver: str
    problems: list[str] = field(default_factory=list)
    rows: list[tuple[str, float, float, str]] = field(default_factory=list)     # channel, set, read, unit


def _machine(driver: str, index: int, folder: Path, case: Case, row: dict, firmware: Path = FIRMWARE) -> tuple[list[str], list[dict[str, float]]]:
    """The Renode commands of one chip, and the values that are set, the first and the second ones."""
    address = f"i2c1 0x{row['address']:02X}" if row["address"] else "spi1"
    arguments = "".join(f"    {name}: {value if re.fullmatch(r'true|false|[-0-9.]+', value) else chr(34) + value + chr(34)}\n"
                        for name, value in row.get("arguments", {}).items())
    platform = 'using "platforms/cpus/st/stm32l476.repl"\n\nnvic:\n    systickFrequency: 4000000\n\n'
    if row["address"]:
        platform += f"chip: {row['model']} @ {address}\n{arguments}"
    else:
        platform += (f"select: SPI.SPIMultiplexer @ spi1\n    multipleSelection: true\n    init:\n        SetActiveLow 0\n\n"
                     f"gpioPortA:\n    4 -> select@0\n\nchip: {row['model']} @ select 0\n{arguments}")
    (folder / f"{driver}.repl").write_text(platform, encoding="utf-8")
    place = "sysbus.i2c1.chip" if row["address"] else "sysbus.spi1.select.chip"
    sets: list[dict[str, float]] = [{}, {}]
    for name, value in row["values"].items():
        for turn, setting in enumerate(case.values.get(name) or two_values(name, value)):
            sets[turn][name] = setting
    uart = folder / f"{driver}.txt"
    lines = ["Clear", f'mach create "{driver}"', f"machine LoadPlatformDescription @{folder}/{driver}.repl", f"sysbus LoadELF @{firmware}",
             "sysbus WriteDoubleWord 0x10000000 0x5E5051ED", f"sysbus WriteDoubleWord 0x10000004 {index}",
             "sysbus WriteDoubleWord 0x10000008 250", f"sysbus.usart2 CreateFileBackend @{uart} true", "logLevel 3"]
    lines += [f"{place} {row['values'][n][0]} {v!r}" for n, v in sets[0].items()]
    lines += [f'emulation RunFor "{case.seconds}"', f'echo "@@ {driver}"']
    lines += [f"{place} {row['values'][n][0]} {v!r}" for n, v in sets[1].items()]
    lines += [f'emulation RunFor "{case.settle}"']
    return lines, sets


def judge(driver: str, text: str, sets: list[dict[str, float]], row: dict, case: Case) -> Result:
    result = Result(driver)
    lines = [line for line in text.splitlines() if ": " in line]
    if not any(line.endswith(" online") for line in text.splitlines()):
        result.problems.append("the driver did not find the chip")
        return result
    if " offline" in text:
        result.problems.append("the chip went offline")
    if not lines:
        result.problems.append("no values")
        return result
    last = {}
    for part in lines[-1].partition(": ")[2].split(", "):
        name, number, *unit = part.split(" ")
        last[name] = (float(number) if number not in ("nan", "big") else math.nan, " ".join(unit))
    matched = 0
    for channel, (got, unit) in last.items():
        source = case.names.get(channel, channel)
        if source not in sets[1]:
            if channel not in case.skip:
                result.problems.append(f"{channel}: the model has no such value")
            result.rows.append((channel, math.nan, got, unit))
            continue
        scale = TO_CHANNEL.get((row["values"][source][1], unit), 1.0)
        wanted = [turn[source] * scale for turn in sets]
        allowed = case.tolerance.get(channel, 0.0) if isinstance(case.tolerance, dict) else case.tolerance
        allowed = allowed or abs(wanted[1]) * 0.01 + abs(wanted[1] - wanted[0]) * 0.005
        result.rows.append((channel, wanted[1], got, unit))
        if channel in case.skip:
            continue
        matched += 1
        if not abs(got - wanted[1]) <= allowed:
            result.problems.append(f"{channel}: set {wanted[1]:g}, read {got:g} {unit}")
    if not matched:
        result.problems.append("nothing was compared")
    return result


def _build(sources: list[Path], out: Path) -> None:
    done = subprocess.run(["make", "-B", "-C", str(FIRMWARE.with_name("sensors")), f"OUT={out}", "CHIPS=" + " ".join(map(str, sources))],
                          capture_output=True, text=True)
    if done.returncode or "warning" in done.stderr:
        print(done.stderr[-4000:], file=sys.stderr)
    if done.returncode:
        raise RuntimeError("the drivers do not build")


def run(names: list[str] | None = None, renode: str | None = None, timeout: int = 1800, extra: list[Path] | None = None,
        tree: Path | None = None) -> list[Result]:
    renode = renode or os.environ.get("RENODE_BIN")
    if not renode:
        raise RuntimeError("needs RENODE_BIN, a Renode build with embeddyn's sensor models")
    extra = [path.resolve() for path in extra or []]
    sources, models = [p for p in extra if p.suffix == ".c"], [p for p in extra if p.suffix == ".cs"]
    special = cases()
    for path in extra:
        if path.suffix == ".py":
            own = runpy.run_path(str(path), {"Case": Case})
            special = {**special, **own["CASES"]}
    known = {row["chip"]: row for row in sensors.generate(tree, models)} if tree or models else sensors.table()
    every = drivers(sources)
    by_name = {re.sub(r"[\W_]", "", chip).upper(): row for chip, row in known.items()}   # lidarlite_v3 finds LIDARLITE_V3
    results, script, waiting = [], [], []
    with tempfile.TemporaryDirectory(prefix="sensors") as temporary:
        folder, firmware = Path(temporary), FIRMWARE
        if sources:
            firmware = folder / "sensors.elf"
            _build(sources, firmware)
        script += [f"include @{path}" for path in models]
        for driver in names or every:
            case = special.get(driver, Case())
            row = known.get(case.chip) or by_name.get(driver.upper().replace("_", ""))
            if driver not in every or row is None:
                results.append(Result(driver, ["no driver of that name" if driver not in every else "no model of that name"]))
                continue
            lines, sets = _machine(driver, every.index(driver), folder, case, row, firmware)
            script += lines
            waiting.append((driver, sets, row, case))
        (folder / "run.resc").write_text("\n".join([*script, "quit", ""]), encoding="utf-8")
        done = subprocess.run([renode, "--disable-gui", "--plain", "--console", "-e", f"include @{folder}/run.resc"], timeout=timeout,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
        errors = [line for line in (done.stdout + done.stderr).splitlines() if re.search(r"There was an error|Error E\d|error (CS|E)\d|Could not|\[ERROR\]", line)]
        for driver, sets, row, case in waiting:
            path = folder / f"{driver}.txt"
            results.append(judge(driver, path.read_text(errors="replace") if path.is_file() else "", sets, row, case))
        if errors:
            results.append(Result("renode", errors[:8]))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("chips", nargs="*", help="drivers by the name in sensor_chips.h; all without one")
    parser.add_argument("-q", "--quiet", action="store_true", help="only what is wrong")
    parser.add_argument("--with", dest="extra", action="append", type=Path, default=[], metavar="FILE", help="a driver (.c), model (.cs) or CASES (.py) being written")
    parser.add_argument("--renode", type=Path, help="Renode's sources, for models that are not in sensors.json yet")
    options = parser.parse_args()
    results = run([name.lower() for name in options.chips], extra=options.extra, tree=options.renode)
    for result in results:
        if not options.quiet or result.problems:
            print(f"{result.driver}: " + ("ok" if not result.problems else "; ".join(result.problems)))
            for channel, wanted, got, unit in result.rows:
                print(f"    {channel:<22} set {wanted:>11.4f}   read {got:>11.4f} {unit}")
    bad = [r.driver for r in results if r.problems]
    print(f"{len(results) - len(bad)} of {len(results)} right" + (f"; not: {', '.join(bad)}" if bad else ""))
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
