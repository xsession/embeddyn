"""What can be programmed in a machine that is imported (machineimport.py): its boards with a microcontroller, and its FPGAs.

A machine often has more than one: the board that moves the axes, a small one on the tool head, a panel, an FPGA that reads encoders.
:func:`found` finds them in the CAD, by the names of boards (BOARDS) and of the chips on them; :func:`files` finds firmware and gateware
in the folder of the machine; :func:`matched` says which belongs to which, and :func:`emulations_of` makes an emulation of each
(boardkit/emulations.py), which the system then has as a member: a microcontroller runs in Renode, an FPGA as the compiled model of its HDL,
alone or on an SPI controller of a microcontroller. A person can say all of it otherwise:

    "programs": {id: {"kind": mcu | fpga | computer | none, "chip": "STM32G0B1", "runs": motion | own | nothing, "firmware": "tool.elf",
                      "load_address": 0x08000000, "design": "design.json, a Verilog file or a folder of them", "clock_hz": 25000000,
                      "beside": id of the microcontroller, "spi": "spi1", "select": "PA4", "wires": {"irq": "gpioPortB@0"},
                      "console": "usart2", "signals": [as in an emulation]}}

``runs: motion`` is the board that moves the axes: Klipper or grblHAL runs in its place. A new id adds a board that the CAD does not show.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

from ..boardkit import chips, emulations
from . import machinecad

_I = re.IGNORECASE
# boards by what is printed on them: (rule, kind, chip). The first that fits.
BOARDS: list[tuple[re.Pattern[str], str, str]] = [(re.compile(rule, _I), kind, chip) for rule, kind, chip in (
    (r"skr.?pico", "mcu", "RP2040"), (r"skr.?mini.?e3.?v?3", "mcu", "STM32G0B1"), (r"skr.?mini", "mcu", "STM32F103"), (r"skr.?(v?1\.[34])", "mcu", "LPC1769"), (r"skr.?(v?2|pro)", "mcu", "STM32F407"), (r"skr.?3", "mcu", "STM32H743"),
    (r"octopus.?max", "mcu", "STM32H723"), (r"octopus|spider", "mcu", "STM32F446"), (r"manta.?m8p", "mcu", "STM32G0B1"), (r"\bEBB.?(36|42)|\bSB.?22\d\d", "mcu", "STM32G0B1"), (r"\bSHT.?(36|42)", "mcu", "STM32F072"), (r"nitehawk", "mcu", "RP2040"),
    (r"\brambo\b|\bramps\b|arduino.?mega", "mcu", "ATmega2560"), (r"arduino.?(uno|nano)|\bcnc.?shield", "mcu", "ATmega328P"), (r"einsy", "mcu", "ATmega2560"), (r"duet.?3", "mcu", "SAME70"), (r"duet", "mcu", "SAM4E8E"),
    (r"nucleo.?([fghluw][\da-z]{3})", "mcu", "STM32{0}"), (r"blue.?pill", "mcu", "STM32F103"), (r"black.?pill", "mcu", "STM32F411"), (r"teensy.?4", "mcu", "IMXRT1062"), (r"esp32|\besp.?wroom", "mcu", "ESP32"),
    (r"(raspberry.{0,3}|\b)pi.?pico|\bpico.?w?\b", "mcu", "RP2040"), (r"raspberry|\brpi\b|orange.?pi|banana.?pi|\bCM[45]\b|jetson|beagle|\bCB1\b", "computer", ""),
    (r"icebreaker", "fpga", "iCE40UP5K"), (r"ice.?stick", "fpga", "iCE40HX1K"), (r"tinyfpga|ice.?zero", "fpga", "iCE40"), (r"colorlight|ulx3s|orange.?crab|ecp5", "fpga", "LFE5U"), (r"tang.?nano", "fpga", "GW1N"),
    (r"\barty\b.*s7", "fpga", "XC7S50"), (r"\barty\b|basys|cmod.?a7", "fpga", "XC7A35T"), (r"nexys", "fpga", "XC7A100T"), (r"pynq|zybo|zedboard|red.?pitaya", "fpga", "XC7Z020"), (r"de0.?nano|cyclone", "fpga", "EP4CE22"), (r"\bfpga\b", "fpga", ""))]
MCU = re.compile(r"\b(STM32[A-Z]+\d\w*|GD32[A-Z]\d\w*|RP2040|RP2350\w*|AT(?:mega|tiny|xmega)\d+\w*|AT?SAM[A-Z]?\d\w*|LPC\d{3,4}\w*|nRF5[23]\d+\w*|ESP32\w*|MK\d\dF\w+|TMS320\w+|MSPM0\w+|MSP430\w+|dsPIC\w+|PIC32\w+|CH32V\w+|EFM32\w+|IMXRT\d+\w*)", _I)
FPGA = re.compile(r"\b(XC(?:6S|7[ASKVZ]|KU|VU|AU)\w+|LFE5\w+|LCMXO\w+|LIFCL\w+|iCE40\w*|EP[234]C\w+|10(?:CL|M|AX)\d{2}\w+|5C[ES]\w+|GW\d\w+)", _I)
PROGRAMS = (".elf", ".axf", ".out", ".hex", ".ihex", ".bin")
HDL = (".v", ".sv")
KINDS = ("mcu", "fpga", "computer", "none")
RUNS = ("motion", "own", "nothing")
FLASH = (("stm32", 0x08000000), ("gd32", 0x08000000), ("rp2", 0x10000000), ("nrf", 0), ("lpc", 0), ("atmega", 0), ("sam4", 0x00400000), ("same70", 0x00400000), ("samd", 0), ("same5", 0))
_COMMON = {"board", "main", "mainboard", "firmware", "bin", "build", "release", "debug", "mcu", "fpga", "pcb", "pcba", "assembly", "control", "controller", "src", "top", "design", "hdl", "rtl", "gateware", "output", "electronics", "the", "and", "for"}


def _slug(text: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:24].strip("_")
    return out if out and out[0].isalpha() else f"board_{out}".strip("_")


def _board(name: str) -> tuple[str, str] | None:
    if machinecad.FIXING.search(name) or machinecad._HOLDS.search(name):
        return None
    for rule, kind, chip in BOARDS:
        got = rule.search(name)
        if got:
            return kind, chip.format(*(g or "" for g in got.groups())).upper() if "{0}" in chip else chip
    return None


def found(bodies: Sequence[machinecad.Body], draft: dict[str, Any]) -> list[dict[str, Any]]:
    """The boards of the CAD that take a program: [{id, name, path, link, kind, chip, size, middle, why}]"""
    groups: dict[str, dict[str, Any]] = {}
    for k, (name, points, *_rest) in enumerate(bodies):
        if not draft["all"][k]:
            continue
        way, held, chip = name.split("/"), None, None
        for n in range(3, len(way) + 1):
            tail = machinecad._clean(way[n - 1])
            said = _board(tail)
            if held is None and (said or machinecad._kind("/".join(way[:n])) == "board"):
                held = ("/".join(way[:n]), *(said or ("", "")), tail)
            on = MCU.search(tail.replace("_", " ")) or FPGA.search(tail.replace("_", " "))
            if on and not machinecad.FIXING.search(tail):
                chip = (on[1], "mcu" if MCU.search(tail.replace("_", " ")) else "fpga", n)
                break
        if chip and held is None:                                    # a chip on a board that is only called PCB
            above = "/".join(way[:max(3, chip[2] - 1)])
            held = (above, "", "", machinecad._clean(above.rsplit("/", 1)[1]))
        if held is None:
            continue
        row = groups.setdefault(held[0], {"path": held[0], "name": held[3], "kind": held[1], "chip": held[2], "rows": [], "by": "its name" if held[2] or held[1] == "computer" else "", "links": []})
        row["rows"].append(k)
        if chip and not row["by"].startswith("the chip"):
            row.update(chip=chip[0].upper() if chip[1] == "mcu" else chip[0], kind=chip[1], by=f"the chip {chip[0]} on it")
    matrix, out, taken = np.array(draft["turn"], dtype=float), [], set()
    for row in groups.values():
        corners = np.concatenate([bodies[k][1] for k in row["rows"]]) @ matrix.T - np.array(draft["zero"], dtype=float)
        low, high = corners.min(axis=0), corners.max(axis=0)
        if np.sort(high - low)[1] < 12 and not row["chip"]:          # a sensor's board, a plug
            continue
        links = [draft["all"][k] for k in row["rows"]]
        ident, k = _slug(row["name"]), 2
        while ident in taken:
            ident, k = f"{_slug(row['name'])}_{k}", k + 1
        taken.add(ident)
        out.append({"id": ident, "name": row["name"], "path": row["path"], "link": max(set(links), key=links.count), "kind": row["kind"] or "mcu", "chip": row["chip"], "size": [round(float(v), 1) for v in high - low],
                    "middle": [round(float(v), 1) for v in (low + high) / 2], "why": f"known by {row['by']}" if row["by"] else "its chip is not known"})
    return out


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+\d*[a-z]*\d*|\d{3,}", re.sub(r"[_\-./\\]+", " ", text.lower())) if len(w) > 2} - _COMMON


def files(folder: Path, every: Iterable[Path] | None = None) -> list[dict[str, Any]]:
    """Firmware and gateware in a folder: [{file, kind, words}]. HDL files of one folder are one design, and a design description goes before them."""
    every = [f for f in folder.rglob("*") if f.is_file() and not any(p.startswith(".") for p in f.relative_to(folder).parts)][:20_000] if every is None else list(every)
    out, described = [], set()
    for file in every:
        if file.suffix.lower() == ".json" and file.stat().st_size < 200_000:
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, ValueError, UnicodeDecodeError):
                continue
            if isinstance(data, dict) and data.get("top") and isinstance(data.get("clock"), dict):
                out.append({"file": str(file.resolve()), "kind": "fpga", "chip": str(data.get("part") or "")})
                described |= {(file.parent / str(q)).resolve() for q in data.get("hdl") or []} | {file.parent.resolve()}
    hdl: dict[Path, list[Path]] = {}
    for file in every:
        ending = file.suffix.lower()
        if ending in PROGRAMS and file.stat().st_size > 64 and (ending in (".hex", ".ihex", ".bin") or chips.is_elf(file)):
            out.append({"file": str(file.resolve()), "kind": "mcu", "chip": ""})
        elif ending in HDL and file.resolve() not in described and file.parent.resolve() not in described and not re.search(r"(^|_)(tb|test(bench)?)(_|$)", file.stem, _I) and not {"tb", "sim", "test"} & set(file.parts):
            hdl.setdefault(file.parent, []).append(file)
    out += [{"file": str(place.resolve()), "kind": "fpga", "chip": ""} for place in hdl]
    best: dict[tuple[str, str], dict[str, Any]] = {}                  # tool.elf, tool.hex and tool.bin are one program
    for q in out:
        path = Path(q["file"])
        key = (str(path.with_suffix("")), q["kind"]) if q["kind"] == "mcu" else (q["file"], "fpga")
        if key not in best or PROGRAMS.index(path.suffix.lower()) < PROGRAMS.index(Path(best[key]["file"]).suffix.lower()):
            best[key] = q
    for q in best.values():
        path = Path(q["file"])
        q["words"] = sorted((_words("/".join(path.relative_to(folder.resolve()).parts)) if folder.resolve() in path.parents else _words(path.name)) | _words(q["chip"]))
    return sorted(best.values(), key=lambda q: q["file"])


def matched(boards: list[dict[str, Any]], programs: list[dict[str, Any]], said: dict[str, Any], control: str, settings: dict[str, Any] | None, notes: list[str]) -> list[dict[str, Any]]:
    """Every programmable part with what it runs: the boards, and ``runs``, ``file`` and what a person said of them."""
    out = [{**b, "runs": "nothing", "file": ""} for b in boards]
    by = {q["id"]: q for q in out}
    for ident, words in said.items():
        if not isinstance(words, dict):
            raise ValueError(f"programs: {ident} is told with a mapping, e.g. {{\"firmware\": \"tool.elf\"}}")
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", ident):
            raise ValueError(f"programs: {ident!r} is not a name of small letters, digits and _")
        if words.get("kind", "mcu") not in KINDS or words.get("runs", "own") not in RUNS:
            raise ValueError(f"programs: {ident}: kind is one of {', '.join(KINDS)}, runs one of {', '.join(RUNS)}")
        if ident not in by:
            by[ident] = {"id": ident, "name": ident.replace("_", " "), "path": "", "link": "", "kind": "fpga" if words.get("design") else "mcu", "chip": "", "size": None, "middle": None, "why": "told by hand", "runs": "nothing", "file": ""}
            out.append(by[ident])
        row = by[ident]
        row.update({k: words[k] for k in ("kind", "chip", "link", "beside", "spi", "select", "wires", "console", "signals", "clock_hz", "load_address") if words.get(k) not in (None, "")})
        row["file"] = str(words.get("design") if row["kind"] == "fpga" else words.get("firmware") or "") or ""
        row["runs"] = words.get("runs") or ("own" if row["file"] else "nothing")
        row["told"] = True
    # which board moves the axes: the one that a person says, else the largest on the frame that nobody gave a program
    if control != "sweep" and not any(q["runs"] == "motion" for q in out):
        free = [q for q in out if q["kind"] == "mcu" and not q.get("told") and q["size"]]
        if free:
            main = max(free, key=lambda q: (q["link"] == "frame", float(np.prod(np.sort(q["size"])[1:]))))
            main["runs"] = "motion"
    if sum(q["runs"] == "motion" for q in out) > 1:
        raise ValueError("only one board can move the axes")
    # firmware by the words that a file and a board share
    left = [p for p in programs if p["file"] not in {str(Path(q["file"]).expanduser().resolve()) for q in out if q["file"]}]
    open_ = [q for q in out if q["runs"] == "nothing" and not q.get("told") and q["kind"] in ("mcu", "fpga")]
    pairs = sorted(((len(set(p["words"]) & (_words(q["name"]) | _words(q["path"].rsplit("/", 2)[-2] if q["path"].count("/") > 2 else "") | _words(q["chip"]))), k, j) for k, p in enumerate(left) for j, q in enumerate(open_) if p["kind"] == q["kind"]), key=lambda t: (-t[0], t[1], t[2]))
    used: set[int] = set()
    for score, k, j in pairs:
        alone = sum(p["kind"] == left[k]["kind"] for p in left) == 1 and sum(q["kind"] == open_[j]["kind"] for q in open_) == 1
        if k in used or open_[j]["file"] or (score == 0 and not alone):
            continue
        used.add(k)
        open_[j].update(file=left[k]["file"], runs="own")
        if score == 0:
            notes.append(f"{Path(left[k]['file']).name} was taken for {open_[j]['name']}: it is the only {'design' if left[k]['kind'] == 'fpga' else 'program'} and the only board left. Correct it if that is wrong.")
    over = [Path(p["file"]).name for k, p in enumerate(left) if k not in used]
    if over:
        notes.append(f"No board was found for {', '.join(over[:5])}{' …' if len(over) > 5 else ''}: say under Programmable parts where it runs.")
    for q in out:
        if q["runs"] == "motion":
            q["says"] = f"{'Klipper' if control == 'klipper' else 'grblHAL' if control == 'grbl' else 'nothing'} moves the axes in its place, on an emulated {'STM32F407' if control == 'klipper' else 'STM32F446'}"
        elif q["kind"] == "computer":
            q["says"] = "a computer with an operating system: it is not emulated" + ("; Klipper's host program runs beside the emulation" if control == "klipper" else "")
        elif q["runs"] == "own" and q["file"]:
            q["says"] = f"runs {Path(q['file']).name}"
        elif q["kind"] in ("mcu", "fpga"):
            q["runs"] = "nothing"
            q["says"] = "has no program yet: it is drawn, not emulated"
        else:
            q["says"] = "takes no program"
    for extra in (settings or {}).get("mcus") or []:
        does = [s.replace("_", " ") for s, b in (settings["places"]).items() if b == extra]
        notes.append(f"Klipper's board {extra} is emulated too, as an STM32F407: {', '.join(does)}." if does else f"The settings name a Klipper board {extra}, but nothing that is emulated hangs on it.")
    return out


def emulations_of(ref: str, name: str, rows: list[dict[str, Any]], folder: Path, notes: list[str]) -> list[dict[str, Any]]:
    """An emulation for each part with a program of its own: [{id, member, doc, files: {name: text}, console}]. An FPGA ``beside`` a
    microcontroller is part of that one's emulation. What cannot be run is said in ``notes`` and left out."""
    from .. import fpga
    out: dict[str, dict[str, Any]] = {}
    own = [q for q in rows if q["runs"] == "own" and q["file"]]
    for q in sorted(own, key=lambda q: q["kind"] == "fpga"):
        file = Path(q["file"]).expanduser()
        member = q["id"] if q["id"] not in MEMBERS else f"{q['id']}_board"
        try:
            if not file.exists():
                raise ValueError(f"there is no {file}")
            if q["kind"] == "mcu":
                at = chips.find(q["chip"]) if q["chip"] else None
                if at is None:
                    raise ValueError(f"which chip is on it? {q['chip'] + ' is not in the library of emulated chips' if q['chip'] else 'Say it under Programmable parts'}")
                chip = chips.load(at[0])
                serial = [u for u in chip.names("uart")]
                console = str(q.get("console") or "").removeprefix("sysbus.")
                if console and console not in serial:
                    raise ValueError(f"the chip has no {console} (it has {', '.join(serial)})")
                doc = {"id": f"{ref}_{q['id']}", "name": f"{name}: {q['name']}", "platform": at[0], "machine": "mcu", "firmware": str(file.resolve()), "signals": list(q.get("signals") or []),
                       "uarts": [{"name": "console", "peripheral": console}] if console else [], "text": f"{file.name} on an emulated {q['chip']}. Made by Machine from CAD."}
                if file.suffix.lower() == ".bin":
                    given = q.get("load_address")
                    start = int(str(given), 0) if given not in (None, "") else next((v for k, v in FLASH if k in q["chip"].lower()), None)
                    if start is None:
                        raise ValueError("a .bin file needs its load address")
                    doc["load_address"] = start
                    if given in (None, ""):
                        notes.append(f"{q['name']}: {file.name} was put at 0x{start:08X}, the start of the flash. With a boot loader it lies higher: use the .elf, or say the address.")
                if not at[1]:
                    notes.append(f"{q['name']}: there is no {q['chip']} among the emulated chips; {at[0].rsplit('/', 1)[1]} is its nearest relative.")
                out[q["id"]] = {"id": q["id"], "member": member, "doc": doc, "files": {}, "serial": serial}
                continue
            made: dict[str, str] = {}
            if file.suffix.lower() == ".json":
                design = fpga.load(file)
                path = str(file.resolve())
            else:
                sources = sorted(f for f in (file.iterdir() if file.is_dir() else [file]) if f.suffix.lower() in HDL and not re.search(r"(^|_)(tb|test(bench)?)(_|$)", f.stem, _I))
                if not sources:
                    raise ValueError(f"{file.name} is not Verilog or a design description. A bitstream alone does not say which pin is what: give the HDL, or a design.json that names both (docs/guides/fpga-mcu-spi.md)")
                data, guessed = fpga.from_sources(sources, q["id"], q["chip"], float(q["clock_hz"]) if q.get("clock_hz") else None)
                notes += guessed
                design = fpga.parse(data, file.parent)
                made = {f"{q['id']}.design.json": json.dumps(data, indent=2) + "\n"}
                path = str(folder / f"{q['id']}.design.json")
            missing = [tool for tool, place in fpga.tools(design).items() if not place]
            if missing:
                notes.append(f"{q['name']}: its model cannot be compiled yet, {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} not installed. The command `embeddyn services install fpga-tools` brings them; then start the Lab again. The machine does not run before that.")
            beside = out.get(str(q.get("beside") or ""))
            if q.get("beside") and beside is None:
                raise ValueError(f"{q['beside']} beside it has no program of its own, or is not there")
            if design.spi and beside is None and not design.uart:
                notes.append(f"{q['name']}: its SPI pins are free. Say beside which board it is, and on which SPI controller, to let that firmware talk to it.")
            if beside is not None:
                spi = str(q.get("spi") or "").removeprefix("sysbus.")
                there = chips.load(beside["doc"]["platform"]).names("spi")
                if design.spi and spi not in there:
                    raise ValueError(f"on which SPI controller of {q['beside']}? It has {', '.join(there) or 'none'}")
                before = [beside["doc"]["fpga"], *beside["doc"].get("fpga_more", [])] if beside["doc"].get("fpga") else []
                if design.spi and any(o["controller"] == spi for o in before):
                    raise ValueError(f"{spi} of {q['beside']} has an FPGA already: each needs an SPI controller of its own")
                row = {"design": path, "controller": spi, "wires": dict(q.get("wires") or {})}
                if q.get("select"):
                    chips.load(beside["doc"]["platform"]).pin(q["select"])          # says what is wrong with it
                    row["select"] = q["select"]
                elif design.spi:
                    notes.append(f"{q['name']}: which pin of {q['beside']} selects it (its chip select, such as PA4)? Without it the FPGA may take all transfers for one.")
                if before:
                    beside["doc"].setdefault("fpga_more", []).append(row)
                else:
                    beside["doc"]["fpga"] = row
                beside["doc"]["signals"] += emulations.fpga_signals(design, f"{q['id']}_", len(before))
                beside["files"].update(made)
                continue
            doc = {"id": f"{ref}_{q['id']}", "name": f"{name}: {q['name']}", "platform": "", "machine": "fpga", "firmware": "", "fpga": {"design": path}, "signals": emulations.fpga_signals(design),
                   "uarts": [{"name": "console", "peripheral": "fpga"}] if design.uart else [], "text": f"The FPGA design {design.top}{f' for {design.part}' if design.part else ''}, as a compiled model. Made by Machine from CAD."}
            out[q["id"]] = {"id": q["id"], "member": member, "doc": doc, "files": made, "serial": []}
        except (ValueError, OSError) as error:
            notes.append(f"{q['name']} does not run: {error}")
            q["says"] = f"does not run: {error}"
        except fpga.FpgaError as error:
            notes.append(f"{q['name']} does not run: {error}")
            q["says"] = f"does not run: {error}"
    return list(out.values())


MEMBERS = {"run", "controller", "door", "stop", "plate", "part", "wiring", "machine", "says", "motion", "cables", "warm", "heat", "tour", "cutting"}      # the names that machineimport.system gives


def listened(doc: dict[str, Any], serial: list[str], say: Any = lambda text: None) -> str:
    """The serial port on which a program writes something that can be read, by letting it run for a moment; the first one if there is none."""
    say(f"{doc['name']}: listening where it talks")
    heard = emulations.trial({**doc, "signals": [], "uarts": [{"name": port, "peripheral": port} for port in serial]}, 0.5, 60.0)

    def text(port: str) -> int:
        lines = "".join(heard.get("consoles", {}).get(port) or [])
        plain = sum(c.isascii() and c.isprintable() for c in lines)
        return plain if plain > 0.8 * len(lines) else 0
    return max(serial, key=text) if serial else ""


def members(rows: list[dict[str, Any]], ref: str, extra: Any = ()) -> tuple[list[dict[str, Any]], list[tuple[str, str]]]:
    """The members and wires that a system gets for them: each emulation, a monitor on its serial port, and the wires a person told."""
    out, wires = [], []
    for q in rows:
        out.append({"name": q["member"], "part": f"{'emulation_'}{q['doc']['id']}"})
        if q["doc"]["uarts"]:
            out.append({"name": f"{q['member']}_says", "part": "serial_monitor"})
            wires.append((f"{q['member']}.uart:{q['doc']['uarts'][0]['name']}", f"{q['member']}_says.A"))
    for pair in extra or ():
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2 and all(isinstance(p, str) and "." in p for p in pair)):
            raise ValueError('wires are pairs of pins, e.g. ["tool.usart1", "panel.usart1"]')
        wires.append((pair[0], pair[1]))
    return out, wires
