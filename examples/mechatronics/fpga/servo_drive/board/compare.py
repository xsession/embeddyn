#!/usr/bin/env python3
"""The decoded bitstream against the HDL it was made from: both models get the same random pins, and every change of an
output must come at the same nanosecond. Then the static timing of the decoded image.

    python board/compare.py [milliseconds]          after make model model-rtl
"""
import argparse
import ctypes
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PILOT = HERE.parents[3] / "externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot"


class Model:
    def __init__(self, path: Path) -> None:
        self.library = ctypes.CDLL(str(path))
        kinds = {"create": (ctypes.c_void_p, []), "run": (ctypes.c_uint32, [ctypes.c_void_p, ctypes.c_uint64]),
                 "time": (ctypes.c_uint64, [ctypes.c_void_p]), "outputs": (ctypes.c_uint64, [ctypes.c_void_p, ctypes.c_uint32]),
                 "drive": (ctypes.c_uint32, [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]),
                 "input_names": (ctypes.c_char_p, []), "output_names": (ctypes.c_char_p, [])}
        for name, (result, arguments) in kinds.items():
            function = getattr(self.library, f"fpga_{name}")
            function.restype, function.argtypes = result, arguments
            setattr(self, "c_" + name, function)
        self.model = self.c_create()
        self.inputs = self.c_input_names().decode().split()
        self.outputs = self.c_output_names().decode().split()
        self.changes, self.seconds = [], 0.0

    def note(self) -> None:
        word = self.c_outputs(self.model, 0)
        self.changes.append((self.c_time(self.model), tuple(name for k, name in enumerate(self.outputs) if word >> k & 1)))

    def drive(self, name: str, level: int) -> None:
        if self.c_drive(self.model, self.inputs.index(name), level):
            self.note()

    def run(self, until: int) -> None:
        began = time.perf_counter()
        while self.c_run(self.model, until):
            self.note()
        self.seconds += time.perf_counter() - began


def crc(words) -> int:
    value = 0xFFFF
    for word in words:
        for bit in range(15, -1, -1):
            value = (value << 1 ^ (0x1021 if (value >> 15 ^ word >> bit) & 1 else 0)) & 0xFFFF
    return value


def stimulus(end: int, seed: int = 1):
    """(time, pin, level): SPI transfers (one in eight spoiled), encoders, watchdogs, inputs, now and then an emergency stop."""
    pick = random.Random(seed)
    events = [(0, "SPI_CS_N", 1), (0, "ESTOP_N", 1), (1000, "RST_N", 1)]
    at = 3000
    while at < end - 40000:                                     # 7.5 MHz SPI
        words = [0xA55A, pick.getrandbits(16), 0x5C00 | pick.choice((3, 3, 3, 7, 11, 1)), pick.getrandbits(16), pick.getrandbits(16),
                 pick.getrandbits(15), pick.getrandbits(10), pick.getrandbits(1)] + [0] * 7
        words.append(crc(words) ^ (pick.randrange(8) == 0))
        events.append((at, "SPI_CS_N", 0))
        at += 101
        for word in words:
            for bit in range(15, -1, -1):
                events += [(at, "SPI_SCLK", 1), (at, "SPI_MOSI", word >> bit & 1), (at + 67, "SPI_SCLK", 0)]
                at += 133
        events.append((at, "SPI_CS_N", 1))
        at += pick.randrange(3000, 20000)
    for encoder in ("ENC1", "ENC2"):
        at, phase = 5000, 0
        while at < end:
            phase += pick.choice((1, 1, 1, -1))
            events += [(at, f"{encoder}_A", int(phase & 3 in (1, 2))), (at, f"{encoder}_B", phase >> 1 & 1), (at, f"{encoder}_Z", int(phase % 40 == 0))]
            at += pick.randrange(60, 3000)
    for name, low, high in (("WD0", 50000, 300000), ("WD1", 50000, 300000), ("DIN0", 1000, 90000), ("DIN3", 1000, 90000)):
        at, level = 2000, 0
        while at < end:
            level ^= 1
            events.append((at, name, level))
            at += pick.randrange(low, high)
    events += [e for t in range(1500000, end, 1700000) for e in ((t, "ESTOP_N", 0), (t + 20000, "ESTOP_N", 1))]
    return sorted(events, key=lambda e: e[0])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("milliseconds", type=float, nargs="?", default=5)
    parser.add_argument("--build", type=Path, default=HERE / "build", help="the folder with image/ and rtl/")
    given = parser.parse_args()
    end = int(given.milliseconds * 1e6)
    image, hdl = (Model((given.build / name / "fpga.so").resolve()) for name in ("image", "rtl"))
    for at, name, level in stimulus(end):
        for model in (image, hdl):
            model.run(at)
            model.drive(name, level)
    for name, model in (("image", image), ("HDL", hdl)):
        model.run(end)
        cycles = end * 80e6 / 1e9
        print(f"{name}: {len(model.changes)} output changes in {end / 1e6:g} ms, {cycles / model.seconds / 1e6:.2f} million clocks a second")
    order = lambda model: [(at, sorted(up)) for at, up in model.changes]
    first = next((k for k, pair in enumerate(zip(order(image), order(hdl))) if pair[0] != pair[1]), None)
    same = first is None and len(image.changes) == len(hdl.changes)
    print("identical at every nanosecond" if same else f"DIFFERENT from change {first}: {image.changes[first or 0]} and {hdl.changes[first or 0]}")
    try:
        sys.path.insert(0, str(PILOT))
        from xilinx import timing
        found = timing.analyse(given.build / "image", {"CLK": 100000000})
        for key, value in found.items():
            if key != "generated":
                print(f"{key}: {value}")
    except (ImportError, OSError, KeyError) as error:
        print(f"no timing: {error}")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main())
