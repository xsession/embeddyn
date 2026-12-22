"""Emulated JTAG chains for real programming tools: FPGAs, CPLDs and configuration PROMs with their SPI flash.

    python -m embeddyn.mechatronics.jtag xc7a100tfgg484+MT25QL256ABA             one FPGA with its flash
    python -m embeddyn.mechatronics.jtag xc7s50csga324+W25Q128 xcf04s --port 3721       two devices, the first after TDI
    python -m embeddyn.mechatronics.jtag --list artix

Then, in another terminal, as with a real board:

    openFPGALoader -c xvc-client --ip 127.0.0.1 --port 3721 --detect

The parts are the ones openFPGALoader knows (Renode's Parts.Jtag). They take configuration files as the chips do, with
part number and checksum; the loaded design itself does not run here (embeddyn.mechatronics.fpga does that).

``program`` does the whole job for one file, on the route the file is for. A ``.bit`` goes into the configuration memory
of the FPGA and is gone with the power. A ``.mcs`` is for the flash beside it: openFPGALoader first loads a bridge design
into the FPGA, writes and verifies the flash through it, and the reset at the end lets the FPGA configure itself from it.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

TABLES = Path(__file__).resolve().parent / "boardkit"
NAME = re.compile(r"[A-Za-z0-9-]+\Z")


def parts() -> list[str]:
    """The programmable chips, as openFPGALoader names them; * is any one letter."""
    return json.loads((TABLES / "fpgas.json").read_text(encoding="utf-8"))


def flashes() -> list[str]:
    return json.loads((TABLES / "flashes.json").read_text(encoding="utf-8"))


def known(part: str) -> str | None:
    """The entry of the table a part number belongs to: xc7a100tfgg484 is the xc7a100."""
    def plain(text: str) -> str:
        return re.sub(r"[^A-Z0-9*]", "", text.upper())
    fits = [name for name in parts() if re.match(re.escape(plain(name)).replace(r"\*", "."), plain(part))]
    return max(fits, key=len, default=None)


def platform(devices: list[str], name: str = "jtag") -> str:
    """Renode platform lines of one chain; a device is PART or PART+FLASH."""
    lines = [f"{name}: Parts.Jtag.JtagChain @ sysbus", ""]
    for k, device in enumerate(devices):
        part, _, flash = device.partition("+")
        if not NAME.match(part) or known(part) is None:
            raise ValueError(f"no programmable chip {part!r}; --list shows them")
        if flash and not NAME.match(flash):
            raise ValueError(f"not a flash chip: {flash!r}")
        lines += [f"{name}_{k}: Parts.Jtag.JtagDevice @ {name} {k}", f'    part: "{part}"', ""]
        if flash:
            lines += [f"{name}_{k}_flash: Parts.SerialNorFlash @ {name}_{k}", f'    part: "{flash}"', ""]
    return "\n".join(lines)


class ProgramError(RuntimeError):
    pass


@dataclass(frozen=True)
class Programmed:
    """What the FPGA holds after a file was programmed."""

    route: str                          # "sram" or "flash"
    bridge: str                         # the design the flash was written through; empty for the SRAM route
    configuration: bytes                # as the chip took it: from the file, or read back from its flash at the reset
    log: str                            # what openFPGALoader said


def intel_hex(text: str) -> bytes:
    """The bytes of a .mcs file from address 0 on; gaps read FF, as in an erased flash."""
    data, base = bytearray(), 0
    for number, line in enumerate(text.split(), 1):
        try:
            record = bytes.fromhex(line[1:])
        except ValueError:
            record = b""
        if line[:1] != ":" or len(record) < 5 or len(record) != record[0] + 5 or sum(record) & 0xFF:
            raise ProgramError(f"line {number} is not an Intel HEX record: {line[:50]!r}")
        address, kind, content = int.from_bytes(record[1:3], "big"), record[3], record[4:-1]
        if kind == 1:
            return bytes(data)
        if kind in (2, 4):
            base = int.from_bytes(content, "big") << (16 if kind == 4 else 4)
        elif kind == 0:
            at = base + address
            data.extend(b"\xff" * (at + len(content) - len(data)))
            data[at:at + len(content)] = content
    raise ProgramError("the file ends without its end record")


def loader() -> str | None:
    """openFPGALoader: OPENFPGALOADER, the path, or the OSS CAD Suite."""
    suite = Path(os.environ.get("OSS_CAD_SUITE_ROOT", "/nonexistent")) / "bin" / "openFPGALoader"
    return os.environ.get("OPENFPGALOADER") or shutil.which("openFPGALoader") or (str(suite) if suite.is_file() else None)


def program(file: Path, part: str, flash: str | None = None, timeout: float = 300) -> Programmed:
    """Program ``file`` into an emulated ``part`` (package included: xc6slx9tqg144) with the real openFPGALoader."""
    from . import devboards
    file = Path(file).resolve()
    route = {".bit": "sram", ".mcs": "flash"}.get(file.suffix.lower())
    if route is None:
        raise ProgramError(f"{file.name}: a .bit is for the FPGA, a .mcs for its flash; nothing else says where it belongs")
    if route == "flash" and not flash:
        raise ProgramError(f"{file.name} is for the flash beside the FPGA: name the flash chip, for example M25P40")
    renode, tool = devboards.renode_executable(), loader()
    if renode is None or tool is None:
        raise ProgramError("programming needs Renode (RENODE_BIN) and openFPGALoader (OPENFPGALOADER)")
    device = f"{part}+{flash}" if flash else part
    with tempfile.TemporaryDirectory(prefix="jtag-") as name:
        folder, chip = Path(name), "sysbus.jtag.jtag_0"
        try:
            (folder / "chain.repl").write_text(platform([device]), encoding="utf-8")
        except ValueError as error:
            raise ProgramError(str(error)) from None
        said = folder / "renode.log"
        with said.open("w") as output:
            process = subprocess.Popen([str(renode), "--disable-gui", "--console", "--plain"], stdin=subprocess.PIPE,
                                       stdout=output, stderr=subprocess.STDOUT, text=True)

        asked = 0

        def ask(*commands: str) -> str:
            nonlocal asked
            asked += 1
            before, mark = len(said.read_text(errors="replace")), f"answer-{asked}-ends"
            process.stdin.write("".join(c + "\n" for c in commands) + f'echo "{mark}"\n')
            process.stdin.flush()
            limit = time.monotonic() + 60
            while time.monotonic() < limit and process.poll() is None:
                answer = said.read_text(errors="replace")[before:]
                if re.search(rf"^\W*{mark}", answer, re.M):
                    return answer
                time.sleep(0.05)
            raise ProgramError(f"Renode does not answer: {said.read_text(errors='replace')[-1500:]}")

        def true(what: str) -> bool:
            return "True" in re.findall(r"^\s*(True|False)\s*$", ask(f"{chip} {what}"), re.M)

        try:
            answer = ask('mach create "jtag"', f"machine LoadPlatformDescription @{(folder / 'chain.repl').as_posix()}",
                         "sysbus.jtag Listen 0", "sysbus.jtag Port", "start")
            ports = re.findall(r"^\s*(0x[0-9A-Fa-f]+)\s*$", answer, re.M)
            if not ports:
                raise ProgramError(f"the JTAG chain did not start: {answer[-1500:]}")
            command = [tool, "-c", "xvc-client", "--ip", "127.0.0.1", "--port", str(int(ports[-1], 16)), "--fpga-part", part,
                       *(("-f", "--verify") if route == "flash" else ()), str(file)]
            done = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=timeout)
            log = re.sub(r"[^\n]*\r(?!\n)", "", done.stdout + done.stderr)
            if done.returncode or not true("Configured"):
                problem = re.findall(r"^.*(?:refuses the configuration|WARNING).*$", said.read_text(errors="replace"), re.M)
                raise ProgramError("\n".join([f"{file.name} was not programmed", log[-1500:], *problem[-3:]]))
            bridge = re.findall(r"configured with \d+ bytes, (\S+)", said.read_text(errors="replace"))
            kept = folder / "configuration.bin"
            ask(f"{chip} SaveConfiguration @{kept.as_posix()}")
            return Programmed(route, bridge[0] if bridge else "", kept.read_bytes(), log)
        except subprocess.TimeoutExpired:
            raise ProgramError(f"openFPGALoader did not finish in {timeout:g} s") from None
        finally:
            try:
                process.stdin.write("quit\n")
                process.stdin.close()
                process.wait(20)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.jtag", description=__doc__.split("\n")[0])
    parser.add_argument("devices", nargs="*", metavar="PART[+FLASH]", help="the devices of the chain, the first after TDI first")
    parser.add_argument("--port", type=int, default=3721, help="port for the programming tool, on this computer only (default 3721)")
    parser.add_argument("--list", metavar="TEXT", nargs="?", const="", help="list the parts and flash chips (with this text)")
    args = parser.parse_args(argv)
    if args.list is not None:
        print("\n".join(n for n in [*parts(), *flashes()] if args.list.lower() in n.lower()))
        return 0
    if not args.devices:
        parser.error("name at least one device, e.g. xc7a100tfgg484+MT25QL256ABA")
    from . import devboards
    exe = devboards.renode_executable()
    if exe is None:
        print("Renode not found (set RENODE_BIN)", file=sys.stderr)
        return 1
    with tempfile.TemporaryDirectory(prefix="jtag-") as folder:
        board = Path(folder) / "chain.repl"
        try:
            board.write_text(platform(args.devices), encoding="utf-8")
        except ValueError as error:
            print(error, file=sys.stderr)
            return 1
        print(f"openFPGALoader -c xvc-client --ip 127.0.0.1 --port {args.port} --detect", flush=True)
        commands = f'mach create "jtag"; machine LoadPlatformDescription @{board.as_posix()}; sysbus.jtag Listen {args.port}; start'
        return subprocess.run([exe, "--disable-gui", "--console", "--plain", "-e", commands]).returncode


if __name__ == "__main__":
    raise SystemExit(main())
