"""A design synthesised by Yosys for the netlist model, and what the debugger needs to find its signals and memories in it.

Synthesis keeps most registers and ports by their names; other nets disappear into LUTs. For the debugger the nets of a processor
(and those the description lists as ``"keep": ["tick"]``) are marked before, so they stay; the logic around them is then mapped to
other LUTs than in a usual build, but it is the same function.

An array of the HDL is spread over the bits of RAM cells. Which bit is where is asked of Yosys itself: the memories are mapped again
with marked contents, once for each bit of the number of a memory bit, and the cells' ``INIT`` then spells out the numbers. The result
is a file of pieces (:func:`memories`, read by runtime/debug.h), and the array has its name and its words back. The same file says which
flip-flops are behind a net: a register is written there, since the net only follows them.
"""
from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import RUNTIME, Design, FpgaError

BLOCK = {"RAMB18E1": (64, 8), "RAMB36E1": (128, 16)}        # INIT_xx and INITP_xx of 256 bits each
MARK = "_copy"
FLOP = re.compile(r"FD[RSCP]E(_1)?")
LARGEST = 1 << 20                                           # bits of a memory that is still followed into its cells
Run = Callable[[list[str], Path, Path, float], None]


def _leaf(name: str) -> str:
    return name.rpartition(".")[2].partition("[")[0]


def kept(design: Design) -> list[str]:
    """The nets that stay for the debugger, by the last part of their names."""
    from .processor import CORES, signals_of
    names = {_leaf(str(n)) for n in design.keep}
    for core in ([design.processor] if (design.processor or {}).get("pc") else CORES.values()):
        names |= {_leaf(n) for n in signals_of(core)}
    return sorted(n for n in names if re.fullmatch(r"[A-Za-z_]\w*", n))


def synthesise(design: Design, work: Path, log: Path, timeout: float, run: Run, yosys: str, data: str, debug: bool) -> tuple[list[Path], list[str], Path | None]:
    """([Verilog files], names for the debugger, the file of pieces)."""
    reads = "; ".join(f"read_verilog -sv {json.dumps(str(source))}" for source in design.sources)
    netlist, synth = work / "netlist.v", f"synth_xilinx -family {design.family} -top {design.top} -iopad"
    if debug:
        marks = "".join(f"setattr -set keep 1 */w:{name}\n" for name in kept(design))
        (work / "netlist.ys").write_text(
            "\n".join(reads.split("; ")) + f"\nhierarchy -check -top {design.top}\n{marks}{synth} -run begin:map_memory\n"
            "design -save coarse\ndelete =A:whitebox =A:blackbox\nwrite_json coarse.json\ndelete */c:* */t:$mem_v2 %d\nwrite_rtlil memories.il\n"
            f"design -load coarse\n{synth} -run map_memory:\nrename -enumerate -pattern _ff%_ t:FD*\n"
            f"write_verilog -noattr {netlist.name}\ndelete =A:whitebox =A:blackbox\nwrite_json final.json\n")
        run([yosys, "-q", "-l", str(work / "yosys.log"), "-s", "netlist.ys"], work, log, timeout)
    else:
        run([yosys, "-q", "-l", str(work / "yosys.log"), "-p", f"{reads}; {synth}; write_verilog -noattr {netlist.name}"], work, log, timeout)
    library = Path(data) / "xilinx" / "cells_sim.v"
    if not library.is_file():
        raise FpgaError(f"the Yosys Xilinx cell models are missing at {library}")
    cells = work / "xilinx_cells_sim.v"
    text = re.sub(r"^`timescale.*$", "", library.read_text(), flags=re.M)
    cells.write_text(re.sub(r"^module RAMB(?:18|36)E1 \(.*?^endmodule$", "", text, flags=re.M | re.S))   # empty there
    sources = [netlist, cells, RUNTIME / "xilinx_block_ram.v"]
    if not debug:
        return sources, [], None
    nets = named(netlist.read_text())
    return sources, sorted({name for of in nets.values() for name in of}), memories(design, work, log, timeout, run, yosys, nets)


def named(netlist: str) -> dict[str, dict[str, int]]:
    """{module: {net: bits}} of a netlist, for the nets that have a name of the HDL. Yosys calls its own ``_0123_``."""
    out: dict[str, dict[str, int]] = {}
    for module in re.finditer(r"^module (?:\\(\S+)|(\w+)).*?^endmodule", netlist, re.M | re.S):
        found = re.findall(r"^  (?:input|output|wire|reg) (?:signed )?(?:\[(\d+):(\d+)\] )?(?:\\(\S+)|(\w+)) ?[;=]", module[0], re.M)
        out[module[1] or module[2]] = {escaped or plain: abs(int(high or 0) - int(low or 0)) + 1 for high, low, escaped, plain in found
                                       if not re.fullmatch(r"_\d+_", plain) and "$" not in escaped}
    return out


def _of_registers(nets: dict[str, int]) -> list[dict[str, Any]]:
    """Arrays that became registers: name[0], name[1] ... without a gap and equally wide."""
    arrays: dict[str, dict[int, int]] = {}
    for net, bits in nets.items():
        if match := re.fullmatch(r"(.+)\[(\d+)\]", net):
            arrays.setdefault(match[1], {})[int(match[2])] = bits
    return [{"name": name, "words": len(words), "width": width, "first": min(words),
             "where": {(word - min(words), bit): [(f"{name}[{word}]", 0, bit)] for word in words for bit in range(width)}}
            for name, words in arrays.items() if name not in nets and len(words) == max(words) - min(words) + 1 and len(set(words.values())) == 1 and (width := words[min(words)]) <= 64]


def _bits(value: Any) -> str:
    return value if isinstance(value, str) else f"{int(value):b}"


def _instances(modules: dict[str, Any], top: str) -> dict[str, list[str]]:
    """Where each module of the design is: {module: [place, ...]}."""
    places: dict[str, list[str]] = {}

    def go(module: str, place: str) -> None:
        places.setdefault(module, []).append(place)
        for name, cell in modules[module]["cells"].items():
            if cell["type"] in modules:
                go(cell["type"], f"{place}.{name}" if place else name)
    go(top, "")
    return places


def _cell_bits(kind: str, parameters: dict[str, Any]) -> dict[tuple[str, int, int], str]:
    """{(variable of the cell's model, word, bit): content} of a RAM cell; a bit of the content is 0, 1 or x."""
    out: dict[tuple[str, int, int], str] = {}
    if kind in BLOCK:
        for prefix, count, variable in (("INIT_", BLOCK[kind][0], "ram.mem"), ("INITP_", BLOCK[kind][1], "ram.par")):
            for n in range(count):
                for bit, value in enumerate(reversed(_bits(parameters.get(f"{prefix}{n:02X}", "")))):
                    at = 256 * n + bit
                    out[(variable, at // 8, at % 8) if variable == "ram.mem" else (variable, at, 0)] = value
    else:                                                   # RAM32M: INIT_A is mem_a; RAM64X1D: INIT is mem
        for name, value in parameters.items():
            if match := re.fullmatch(r"INIT(?:_([A-H]))?", name):
                for bit, digit in enumerate(reversed(_bits(value))):
                    out["mem" + (f"_{match[1].lower()}" if match[1] else ""), 0, bit] = digit
    return out


def memories(design: Design, work: Path, log: Path, timeout: float, run: Run, yosys: str, nets: dict[str, dict[str, int]]) -> Path | None:
    """The file of pieces: every array of the HDL as the bits of its RAM cells, or of the registers it became."""
    modules = json.loads((work / "coarse.json").read_text())["modules"]
    places, found = _instances(modules, design.top), []
    for module in places:
        for cell, body in modules[module]["cells"].items():
            if body["type"] == "$mem_v2":
                p = {k: int(_bits(body["parameters"][k]), 2) for k in ("SIZE", "WIDTH", "OFFSET")}
                if p["WIDTH"] <= 64 and p["SIZE"] * p["WIDTH"] <= LARGEST:
                    found.append({"module": module, "cell": cell, "name": _bits(body["parameters"]["MEMID"]).lstrip("\\"), "words": p["SIZE"], "width": p["WIDTH"], "first": p["OFFSET"], "where": {}})
    marked: dict[str, Any] = {}
    digits = max((m["words"] * m["width"] for m in found), default=0).bit_length()
    if found:
        _run_marked(design, work, digits, lambda command: run(command, work, log, timeout), yosys)
        marked = json.loads((work / "marked.json").read_text())["modules"]
    for m in found:
        cells = marked[m["module"]]["cells"]
        for copy, body in cells.items():
            if not copy.startswith(f"{m['name']}{MARK}{digits}.") or body["type"].startswith("$"):
                continue
            rest = copy.partition(f"{MARK}{digits}.")[2]
            name, used = f"{m['name']}.{rest}", _cell_bits(body["type"], body["parameters"])
            spelled = [_cell_bits(body["type"], cells[f"{m['name']}{MARK}{d}.{rest}"]["parameters"]) for d in range(digits)]
            for at, value in used.items():
                if value == "1":
                    n = sum((spelled[d][at] == "1") << d for d in range(digits))
                    m["where"].setdefault(divmod(n, m["width"]), []).append((f"{name}.{at[0]}", at[1], at[2]))
    lines: list[str] = []
    for m in [m for m in found if m["where"]] + [{**m, "module": module} for module in places for m in _of_registers(nets.get(module, {}))]:
        if len(m["where"]) != m["words"] * m["width"]:      # a part of it is gone: better not there than wrong
            continue
        for place in places[m["module"]]:
            before = f"{place}." if place else ""
            lines.append(f"@ {before}{m['name']} {m['width']} {m['first']} {m['words']}")
            for (word, bit), homes in sorted(m["where"].items()):
                lines += [f"{word} {bit} 1 {before}{signal} {element} {offset}" for signal, element, offset in homes]
    lines += _registers(json.loads((work / "final.json").read_text())["modules"], places, nets)
    if not lines:
        return None
    target = work / "names.txt"
    target.write_text("\n".join(_joined(lines)) + "\n")
    return target


def _registers(modules: dict[str, Any], places: dict[str, list[str]], nets: dict[str, dict[str, int]]) -> list[str]:
    """Which flip-flop is behind each bit of a named net, so that a value written to the net goes there."""
    lines: list[str] = []
    for module, found in places.items():
        body = modules.get(module) or {"cells": {}, "netnames": {}}
        flops = {cell["connections"]["Q"][0]: name for name, cell in body["cells"].items() if FLOP.fullmatch(cell["type"]) and cell["connections"].get("Q")}
        for net, about in body["netnames"].items():
            driven = [(n, flops[bit]) for n, bit in enumerate(about["bits"]) if bit in flops]
            if driven and len(about["bits"]) <= 64 and net in nets.get(module, {}):
                for before in (f"{place}." if place else "" for place in found):
                    lines += [f"= {before}{net}", *(f"0 {bit} 1 {before}{cell}.Q 0 0" for bit, cell in driven)]
    return lines


def _run_marked(design: Design, work: Path, digits: int, run: Callable[[list[str]], None], yosys: str) -> None:
    """marked.json: the RAM cells of each memory ``digits`` + 1 times, the contents of copy d being digit d of each bit's number, those of
    the last one all 1: they mark the bits that are used at all."""
    text = (work / "memories.il").read_text()

    def copies(match: re.Match[str]) -> str:
        block, out = match[0], []
        size, width = (int(_constant(re.search(rf"parameter (?:signed )?\\{k} (\S+)", block)[1])) for k in ("SIZE", "WIDTH"))
        if size * width > LARGEST or width > 64:
            return ""
        for digit in range(digits + 1):
            pattern = "".join("1" if digit == digits else str(n >> digit & 1) for n in range(size * width - 1, -1, -1))
            one = re.sub(r"(parameter (?:signed )?\\INIT )\S+", lambda m: f"{m[1]}{size * width}'{pattern}", block)
            one = re.sub(r'(parameter (?:signed )?\\MEMID ")([^"]*)"', lambda m: f'{m[1]}{m[2]}{MARK}{digit}"', one)
            name = re.search(r'parameter (?:signed )?\\MEMID "(?:\\\\)?([^"]*)"', one)[1]
            out.append(re.sub(r"\A  cell \$mem_v2 .*", lambda _: f"  cell $mem_v2 \\{name}", one))
        return "".join(out)
    (work / "marked.il").write_text(re.sub(r"^  cell \$mem_v2 .*?^  end\n", copies, text, flags=re.M | re.S))
    run([yosys, "-q", "-l", str(work / "memories.log"), "-p", f"read_rtlil marked.il; synth_xilinx -family {design.family} -top {design.top} -run map_memory:map_ffram; write_json marked.json"])


def _constant(text: str) -> int:
    width, quote, digits = text.partition("'")
    return int(digits, 2) if quote else int(width)


def _joined(lines: list[str]) -> list[str]:
    """Neighbouring bits of one word that are neighbours in the cell too, as one piece."""
    out: list[str] = []
    last: dict[tuple[str, str, str], tuple[int, int, int, int]] = {}         # (word, signal, element): line, to, bits, from
    for line in lines:
        if line.startswith(("@", "=")):
            last = {}
            out.append(line)
            continue
        word, bit, _, signal, element, offset = line.split(" ")
        key, before = (word, signal, element), last.get((word, signal, element))
        if before and before[1] + before[2] == int(bit) and before[3] + before[2] == int(offset):
            last[key] = (before[0], before[1], before[2] + 1, before[3])
        else:
            out.append("")
            last[key] = (len(out) - 1, int(bit), 1, int(offset))
        at, to, bits, start = last[key]
        out[at] = f"{word} {to} {bits} {signal} {element} {start}"
    return out


def exposed(names: list[str], memory: bool) -> str:
    """A Verilator configuration that keeps these signals in reach (all of them without names)."""
    lines = ["`verilator_config"]
    lines += [f'public_flat_rd -module "*" -var "{re.sub(r"[^A-Za-z0-9_]", "*", name)}"' for name in names] or ['public_flat_rd -module "*" -var "*"']
    if memory:
        lines += ['public_flat_rd -module "RAM*" -var "mem*"', 'public_flat_rd -module "embeddyn_block_ram" -var "mem"', 'public_flat_rd -module "embeddyn_block_ram" -var "par"',
                  'public_flat_rd -module "FD*" -var "Q"']
    return "\n".join(lines) + "\n"


def datdir(yosys_config: str, environment: dict[str, str]) -> str:
    return subprocess.run([yosys_config, "--datdir"], capture_output=True, text=True, env=environment, timeout=60).stdout.strip()
