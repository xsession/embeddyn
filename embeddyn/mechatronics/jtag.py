"""Emulated JTAG chains for real programming tools: FPGAs, CPLDs and configuration PROMs with their SPI flash.

    python -m embeddyn.mechatronics.jtag xc7a100tfgg484+MT25QL256ABA             one FPGA with its flash
    python -m embeddyn.mechatronics.jtag xc7s50csga324+W25Q128 xcf04s --port 3721       two devices, the first after TDI
    python -m embeddyn.mechatronics.jtag --list artix

Then, in another terminal, as with a real board:

    openFPGALoader -c xvc-client --ip 127.0.0.1 --port 3721 --detect

The parts are the ones openFPGALoader knows (Renode's Parts.Jtag). They take configuration files as the chips do, with
part number and checksum; the loaded design itself does not run here (embeddyn.mechatronics.fpga does that).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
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
