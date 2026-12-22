"""The emulated JTAG chain programmed by the real openFPGALoader, over the Xilinx Virtual Cable.

Opt-in: needs a Renode build with the JTAG models (``RENODE_BIN``) and the tool (``OPENFPGALOADER``, else the path).
The flash tests also need its bridge files (``OPENFPGALOADER_SOJ_DIR``, else beside the tool).
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from embeddyn.mechatronics.boardkit import kinds

RENODE = os.environ.get("RENODE_BIN")
LOADER = os.environ.get("OPENFPGALOADER") or shutil.which("openFPGALoader")
pytestmark = pytest.mark.skipif(not RENODE or not LOADER, reason="needs RENODE_BIN and openFPGALoader")
BRIDGES = Path(os.environ.get("OPENFPGALOADER_SOJ_DIR") or Path(LOADER or "/").resolve().parent.parent / "share" / "openFPGALoader")
FPGAS = json.loads(Path(kinds.__file__).with_name("fpgas.json").read_text(encoding="utf-8"))


class Bench:
    """One Renode with a chain per device list; keeps running, so that flash chips get their time."""

    def __init__(self, tmp: Path, chains: dict[str, list[tuple[str, str | None]]], include: tuple[str, ...] = ()) -> None:
        lines = []
        for name, devices in chains.items():
            lines += [f"{name}: Parts.Jtag.JtagChain @ sysbus", ""]
            for k, (part, flash) in enumerate(devices):
                lines += [f"{name}_{k}: Parts.Jtag.JtagDevice @ {name} {k}", f'    part: "{part}"', ""]
                if flash:
                    lines += [f"{name}_{k}_flash: Parts.SerialNorFlash @ {name}_{k}", f'    part: "{flash}"', ""]
        (tmp / "chains.repl").write_text("\n".join(lines))
        self.log = tmp / "renode.log"
        self.process = subprocess.Popen([RENODE, "--disable-gui", "--plain", "--console"], stdin=subprocess.PIPE, text=True,
                                        stdout=self.log.open("w"), stderr=subprocess.STDOUT)
        self.asked = 0
        self.ask(*(f"include @{path}" for path in include), "mach create", f"machine LoadPlatformDescription @{tmp}/chains.repl")
        self.ports = {name: int(re.findall(r"0x[0-9A-Fa-f]+", self.ask(f"sysbus.{name} Listen 0", f"sysbus.{name} Port"))[-1], 16)
                      for name in chains}
        self.ask("start")

    def ask(self, *commands: str) -> str:
        self.asked += 1
        before = len(self.log.read_text(errors="replace"))
        mark = f"answer-{self.asked}-ends"
        self.process.stdin.write("".join(c + "\n" for c in commands) + f'echo "{mark}"\n')
        self.process.stdin.flush()
        for _ in range(1200):
            said = self.log.read_text(errors="replace")[before:]
            if re.search(rf"^\W*{mark}", said, re.M):
                assert "There was an error" not in said and "Error E" not in said, said[-2000:]
                return said
            time.sleep(0.05)
        raise AssertionError(f"Renode does not answer: {self.log.read_text(errors='replace')[-2000:]}")

    def number(self, what: str) -> int:
        return int(re.findall(r"^\s*(0x[0-9A-Fa-f]+)\s*$", self.ask(f"sysbus.{what}"), re.M)[-1], 16)

    def true(self, what: str) -> bool:
        return re.findall(r"^\s*(True|False)\s*$", self.ask(f"sysbus.{what}"), re.M)[-1] == "True"

    def load(self, chain: str, *arguments: str, timeout: float = 120) -> subprocess.CompletedProcess:
        return subprocess.run([LOADER, "-c", "xvc-client", "--ip", "127.0.0.1", "--port", str(self.ports[chain]), *arguments],
                              capture_output=True, text=True, errors="replace", timeout=timeout,
                              env={**os.environ, "OPENFPGALOADER_SOJ_DIR": str(BRIDGES)})

    def close(self) -> None:
        self.process.stdin.write("quit\n")
        self.process.stdin.close()
        try:
            self.process.wait(20)
        except subprocess.TimeoutExpired:
            self.process.kill()


def detected(result: subprocess.CompletedProcess) -> list[int]:
    return [int(v, 16) for v in re.findall(r"idcode\s+(0x[0-9a-fA-F]+)", result.stdout)]


@pytest.fixture(scope="module")
def flashes(tmp_path_factory):
    if not (BRIDGES / "spiOverJtag_xc7a35tcpg236.bit.gz").is_file():
        pytest.skip(f"no bridge files in {BRIDGES}")
    bench = Bench(tmp_path_factory.mktemp("flashes"), {f"c{k}": [("xc7a35tcpg236", chip)] for k, chip in enumerate(kinds.FLASHES)})
    yield bench
    bench.close()


# chips the tool does not know by name: it is told to treat them as their smaller sibling
SIBLINGS = {"MT25QL01G": "0x20ba19", "MT25QL512": "0x20ba19", "W25Q256": "0xef4018", "W25Q512": "0xef4018"}


@pytest.mark.parametrize("chip", kinds.FLASHES)
def test_every_flash_chip_is_written_and_read_back(flashes, chip, tmp_path):
    chain = f"c{kinds.FLASHES.index(chip)}"
    data = random.Random(chip).randbytes(70000)
    (tmp_path / "data.bin").write_bytes(data)
    binary = ["--dump-format", "bin"] if "--dump-format" in subprocess.run([LOADER, "--help"], capture_output=True, text=True).stdout else []
    part = ["--fpga-part", "xc7a35tcpg236"] + (["--external-flash-type", SIBLINGS[chip]] if chip in SIBLINGS else [])
    done = flashes.load(chain, *part, "-f", "--unprotect-flash", "--verify", str(tmp_path / "data.bin"))
    if chip == "SST25VF040B":            # takes one byte for each program command; the tool sends whole pages
        assert "Verification failed" in done.stdout + done.stderr
        return
    assert done.returncode == 0, (done.stdout + done.stderr)[-1500:]
    done = flashes.load(chain, *part, "--dump-flash", *binary, "--file-size", str(len(data)), str(tmp_path / "back.bin"))
    assert done.returncode == 0 and (tmp_path / "back.bin").read_bytes() == data, (done.stdout + done.stderr)[-1500:]


PACKAGES = sorted({path.name.split("_", 1)[1].split(".")[0] for path in BRIDGES.glob("spiOverJtag_xc*")})


@pytest.fixture(scope="module")
def packages(tmp_path_factory):
    bench = Bench(tmp_path_factory.mktemp("packages"), {f"p{k}": [(name, "MT25QL256ABA")] for k, name in enumerate(PACKAGES)})
    # the Spartan-6 keeps the version it starts with: its bridge files know only the first protocol
    bench.ask(*(f"sysbus.p{k}.p{k}_0 BridgeVersion {2 if name.startswith('xcvu') else 1 + k % 2}" for k, name in enumerate(PACKAGES)
                if not name.startswith("xc6s")))
    yield bench
    bench.close()


@pytest.mark.parametrize("name", PACKAGES)
def test_every_bridge_file_reaches_the_flash(packages, name, tmp_path):
    """Both bridge protocols in turn; each bridge is the vendor's own bitstream with its part number and checksum."""
    chain = f"p{PACKAGES.index(name)}"
    data = random.Random(name).randbytes(20000)
    (tmp_path / "data.bin").write_bytes(data)
    done = packages.load(chain, "--fpga-part", name, "-f", "--verify", str(tmp_path / "data.bin"))
    if name.startswith("xc6v"):             # the tool sends eight of the Virtex-6's ten instruction bits
        assert not packages.true(f"{chain}.{chain}_0 Configured")
        return
    if name.startswith("xcvu") and done.returncode:
        pytest.skip("the tool has no USER4 instruction for these chips of several dies (1.1.11: map::at), and the 12-bit codes of the VU7P are the 18-bit ones cut off")
    assert done.returncode == 0, (done.stdout + done.stderr)[-1500:]


@pytest.fixture(scope="module")
def parts(tmp_path_factory):
    chains = {f"d{k}": [(name.replace("*", "A"), None)] for k, name in enumerate(FPGAS)}
    chains["three"] = [("xc7a100tfgg484", "MT25QL256ABA"), ("xcf04s", None), ("xc7s50csga324", "W25Q128")]
    bench = Bench(tmp_path_factory.mktemp("parts"), chains)
    yield bench
    bench.close()


@pytest.mark.parametrize("name", FPGAS)
def test_every_part_is_recognised(parts, name):
    done = parts.load(f"d{FPGAS.index(name)}", "--detect")
    known = re.sub(r"\W", "", done.stdout.lower())
    assert done.returncode == 0 and detected(done), (done.stdout + done.stderr)[-800:]
    wanted = parts.number(f"d{FPGAS.index(name)}.d{FPGAS.index(name)}_0 IdCode")
    assert wanted & 0x0FFFFFFF in [code & 0x0FFFFFFF for code in detected(done)], done.stdout[-800:]
    assert "unknown" not in known


def test_a_chain_of_three_devices(parts):
    done = parts.load("three", "--detect")
    assert [code & 0x0FFFFFFF for code in detected(done)] == [0x03631093, 0x05046093, 0x0362F093], done.stdout


def test_the_flash_configures_the_fpga_and_a_wrong_file_is_refused(parts, tmp_path):
    """A design written to the flash through the bridge is in the FPGA after the reset that follows."""
    import gzip
    cases = Path(__file__).resolve().parents[2] / "externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot/cases"
    image = cases / "artix7-100t-selftest" / "a100t.bit.gz"
    if not image.is_file() or not (BRIDGES / "spiOverJtag_xc7a100tfgg484.bit.gz").is_file():
        pytest.skip("needs the fpga_emulator submodule and the bridge files")
    design = tmp_path / "design.bit"
    design.write_bytes(gzip.decompress(image.read_bytes()))
    at = ("--fpga-part", "xc7a100tfgg484", "--index-chain", "0")
    if parts.load("three", *at, str(design)).returncode < 0:
        pytest.skip("this openFPGALoader crashes with more than one device in the chain (seen in 1.1.11)")
    done = parts.load("three", *at, str(design))
    assert done.returncode == 0 and "done 1" in done.stdout and parts.true("three.three_0 Configured")
    wrong = tmp_path / "wrong.bit"
    wrong.write_bytes(gzip.decompress((cases / "spartan7-50-selftest" / "s50.bit.gz").read_bytes()))
    parts.load("three", *at, str(wrong))
    assert not parts.true("three.three_0 Configured") and "another part" in parts.ask("sysbus.three.three_0 Problem")
    damaged = bytearray(gzip.decompress((BRIDGES / "spiOverJtag_xc7a100tfgg484.bit.gz").read_bytes()))    # has a checksum
    damaged[len(damaged) // 2] ^= 1
    wrong.write_bytes(damaged)
    parts.load("three", *at, str(wrong))
    assert not parts.true("three.three_0 Configured") and "checksum" in parts.ask("sysbus.three.three_0 Problem")
    done = parts.load("three", *at, "-f", str(design))
    assert done.returncode == 0, (done.stdout + done.stderr)[-1500:]
    assert parts.true("three.three_0 Configured") and parts.number("three.three_0 ConfigurationBytes") > 2_000_000


def intel_hex_file(data: bytes) -> str:
    def record(address: int, kind: int, content: bytes) -> str:
        body = bytes([len(content), *address.to_bytes(2, "big"), kind]) + content
        return f":{(body + bytes([-sum(body) & 0xFF])).hex().upper()}\n"
    lines = []
    for at in range(0, len(data), 16):
        if at & 0xFFFF == 0:
            lines.append(record(0, 4, (at >> 16).to_bytes(2, "big")))
        lines.append(record(at & 0xFFFF, 0, data[at:at + 16]))
    return "".join(lines) + record(0, 1, b"")


@pytest.mark.parametrize("kind", ["bit", "mcs"])
def test_a_bit_goes_into_the_fpga_and_a_mcs_through_a_bridge_into_the_flash(kind, tmp_path):
    from embeddyn.mechatronics import jtag
    image = (Path(__file__).resolve().parents[2] / "externals/renode/tools/fpga_emulator/FPGA-Emulation-Pilot/cases"
             / "spartan-chaser/knightrider.bit")
    if not image.is_file() or not (BRIDGES / "spiOverJtag_xc6slx9tqg144.bit.gz").is_file():
        pytest.skip("needs the fpga_emulator submodule and the bridge files")
    sync = bytes.fromhex("aa995566")
    design = image.read_bytes()
    design = design[design.index(sync):]
    if kind == "bit":
        held = jtag.program(image, "xc6slx9tqg144")
        assert (held.route, held.bridge) == ("sram", "")
    else:
        file = tmp_path / "design.mcs"
        file.write_text(intel_hex_file(b"\xff" * 16 + design))
        with pytest.raises(jtag.ProgramError, match="name the flash chip"):
            jtag.program(file, "xc6slx9tqg144")
        held = jtag.program(file, "xc6slx9tqg144", "M25P40")
        assert (held.route, held.bridge) == ("flash", "spiOverJtag_xc6slx9tqg144")
    loaded = held.configuration[held.configuration.index(sync):]
    assert len(loaded) > 300_000 and design.startswith(loaded.rstrip(b"\xff\x00")[:300_000])
