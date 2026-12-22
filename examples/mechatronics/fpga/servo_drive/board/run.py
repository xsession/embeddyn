#!/usr/bin/env python3
"""Runs the drive in Renode and checks it: both processors with their firmware, the FPGA, two motors and a CANopen master.

    python board/run.py                 the FPGA's image (make model)
    python board/run.py --rtl           its HDL (make model-rtl)
    python board/run.py --trace pins.vcd    also all pins of the FPGA, in its own time, for GTKWave

Needs RENODE_BIN (embeddyn's Renode) or the build in externals/renode/output/embeddyn-renode.
"""
import argparse
import os
import re
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[3]
RENODE = ROOT / "externals/renode"


def monitor(model: Path, trace: str | None, log: Path) -> list[str]:
    """The run as monitor commands. `can0` is given frames directly, as from the bus; what it sends is printed."""
    def frame(identifier, data):
        return f"python \"give(0x{identifier:x}, '{data.hex()}')\""

    window = 0xF0901000
    show = lambda tag: [f"echo \"@{tag}\"", f"sysbus ReadDoubleWord {window}", f"sysbus ReadDoubleWord {window + 0x10}", "fpga ReadDoubleWord 4"]
    start, sync = frame(0, bytes([1, 0])), frame(0x80, b"")
    move = lambda um: frame(0x202, struct.pack("<iH", um, 0x000F))
    run = lambda ms: f'emulation RunFor "{ms / 1000}"'
    ask = lambda index: frame(0x602, bytes([0x40]) + struct.pack("<HB", index, 0) + bytes(4))
    commands = [f"$model=@{model}",
                f"include @{HERE / 'board/servo.resc'}", "logLevel 3", f"uart0 CreateFileBackend @{log.with_suffix('.uart')} true",
                f"python \"execfile('{HERE / 'board/can.py'}')\"", f'fpga LogTransfers "{log}"']
    commands += [run(4)] + ([f'fpga Trace "{trace}"'] if trace else [])
    commands += [ask(0x1000), run(0.5), start, run(0.5)]
    commands += [c for _ in range(4) for c in (move(0), run(0.5))]                          # through the states
    commands += show("enabled") + [move(400), run(32), sync, run(0.5)] + show("moved")
    commands += ["fpga StopTrace"] if trace else []
    commands += ['fpga Drive "ESTOP_N" false', run(1)] + show("stopped")
    commands += ['fpga Drive "ESTOP_N" true', run(1), move(400)] + show("latched")
    commands += ['fpga Drive "DIN0" true', run(1)] + [c for _ in range(4) for c in (move(400), run(0.5))] + show("again")
    return commands + [ask(0x2102), run(0.3), ask(0x2104), run(0.3), "quit"]


def crc(words):
    value = 0xFFFF
    for word in words:
        for bit in range(15, -1, -1):
            value = (value << 1 ^ (0x1021 if (value >> 15 ^ word >> bit) & 1 else 0)) & 0xFFFF
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rtl", action="store_true")
    parser.add_argument("--trace", metavar="VCD")
    parser.add_argument("--model", type=Path, help="another fpga.so; the log goes beside it")
    given = parser.parse_args()
    model = (given.model or HERE / "build" / ("rtl" if given.rtl else "image") / "fpga.so").resolve()
    if not model.is_file():
        raise SystemExit(f"no {model}: run make {'model-rtl' if given.rtl else 'model'} first")
    log = model.parent / "transfers.txt"
    script = log.with_suffix(".resc")
    script.write_text("\n".join(monitor(model, given.trace and str(Path(given.trace).resolve()), log)) + "\n")
    began = time.time()
    renode = os.environ.get("RENODE_BIN", str(RENODE / "output/embeddyn-renode/renode"))
    done = subprocess.run([renode, "--disable-xwt", "--console", "--plain", "-e", f"include @{script}"], cwd=RENODE,
                          capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)
    print(f"{'HDL' if given.rtl else 'image'} model, {time.time() - began:.0f} s")
    failed = []

    def check(name, good, detail=""):
        print(f"  {'ok  ' if good else 'FAIL'} {name}{': ' + str(detail) if detail != '' else ''}")
        failed.extend([] if good else [name])

    def state(tag):
        found = re.search(rf"@{tag}\s+(0x\w+)\s+(0x\w+)\s+(0x\w+)", done.stdout)
        if not found:
            raise SystemExit(f"no answer at '{tag}':\n{done.stdout[-3000:]}\n{done.stderr[-2000:]}")
        words = [int(w, 16) for w in found.groups()]
        return (*(struct.unpack("<f", struct.pack("<I", w))[0] for w in words[:2]), words[2])

    rows = []
    for line in log.read_text().splitlines():
        at, _, sent, back = re.match(r"(\S+) (sent) (.*) received (.*)", line).groups()
        rows.append((float(at), [int(w, 16) for w in sent.split()], [int(w, 16) for w in back.split()]))
    right = [r for r in rows if len(r[1]) == len(r[2]) == 16 and crc(r[1]) == 0 and crc(r[2]) == 0]
    check("transfers with right checksums both ways", len(rows) > 400 and len(right) == len(rows), f"{len(right)} of {len(rows)}")
    rate = (len(rows) - 1) / (rows[-1][0] - rows[0][0])
    check("a transfer for every TICK", abs(rate - 20000) < 100, f"{rate:.0f} a second")
    heard = [(int(i, 16), bytes.fromhex(d)) for i, d in re.findall(r"CAN ([0-9a-f]+) ([0-9a-f]*)", done.stdout)]
    check("boot-up message", (0x702, b"\0") in heard)
    check("device type over SDO", (0x582, bytes.fromhex("4300100092010200")) in heard)
    one, two, pins = state("moved")
    check("axis 1 at 0.4 mm", abs(one - 0.4) < 0.01, f"{one:.4f}")
    check("axis 2 follows at half the way", abs(two - 0.2) < 0.01, f"{two:.4f}")
    told = [struct.unpack("<Hi", d) for i, d in heard if i == 0x182]
    check("status and position on SYNC", bool(told) and told[-1][0] & 0x6F == 0x27 and abs(told[-1][1] - 400) < 10, told[-1:])
    header = (model.parent / "fpga_pins.h").read_text()
    names = re.search(r'OUTPUT_NAMES = "([^"]*)"', header).group(1).split()
    bridge = sum(1 << names.index(n) for n in names if n.startswith("M"))
    check("the bridges run", pins & bridge)
    pins = state("stopped")[2]
    check("emergency stop: all transistors off, FAULT_N low", not pins & bridge and not pins >> names.index("FAULT_N") & 1)
    check("emergency message", any(i == 0x82 and d[:2] == b"\x00\x90" for i, d in heard))
    check("the fault stays when the button is let go", not state("latched")[2] & bridge)
    check("reset button, then enabled again", state("again")[2] & bridge)
    counts = {struct.unpack_from("<H", d, 1)[0]: struct.unpack_from("<I", d, 4)[0] for i, d in heard if i == 0x582}
    check("the firmware counted no wrong transfer and no overrun", counts.get(0x2102) == 0 and counts.get(0x2104) == 0, counts)
    print("  UART0:", " | ".join(x for x in log.with_suffix(".uart").read_text().split("\r\n") if x))
    return len(failed) and print(done.stdout[-1500:], done.stderr[-1500:]) or len(failed)


if __name__ == "__main__":
    sys.exit(main())
