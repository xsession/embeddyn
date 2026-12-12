"""ATmega (AVR 8-bit) profiles: profile checks, build-and-run in Renode, and an avr-gdb session against Renode's GDB server.

The run tests need AVR_BIN (a directory with avr-gcc/avr-nm and avr-libc), RENODE_BIN, RENODE_ROOT (the Renode tree with
tools/avr/baremetal and platforms/cpus/microchip/atmega*.repl) and dotnet; the debug test also needs AVR_GDB (an avr-gdb,
e.g. GDB 15 from tools/gdb-mcu/build.sh with TARGETS=avr; the Arduino toolchain's avr-gdb 7.8 aborts on
"continue" against Renode).
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
from pathlib import Path

import pytest

from embeddyn.agents.mcu_emu import tools

PARTS = ["atmega328p", "atmega32u4", "atmega2560", "atmega644p", "atmega1284p", "atmega16", "atmega32", "atmega4809"]


@pytest.mark.parametrize("name", PARTS)
def test_atmega_profiles(monkeypatch, name):
    monkeypatch.setenv("RENODE_ROOT", "/r")
    monkeypatch.setenv("AVR_BIN", "/avr/bin")
    p = tools.load_profile(name)
    assert p["toolchain"]["cc"] == "/avr/bin/avr-gcc"
    assert f"-mmcu={name}" in p["toolchain"]["cflags"]
    assert "-I/r/tools/avr/baremetal" in p["toolchain"]["cflags"]
    assert p["renode"]["platform"] == f"platforms/cpus/microchip/{name}.repl"
    assert p["image"]["loader"] == "sysbus LoadELF @{elf}"
    assert int(p["memory"]["sram"][0], 16) >= 0x800000
    assert "avr-gdb" in p["debug"]["gdb"] and "Not hardware-verified" in p["debug"]["hardware"]
    assert name in [x["name"] for x in tools.mcu_profile_list()["profiles"]]


def _have_avr() -> bool:
    b = os.environ.get("AVR_BIN")
    return bool(b and (Path(b) / "avr-gcc").exists() and os.environ.get("RENODE_BIN") and os.environ.get("RENODE_ROOT")
                and shutil.which("dotnet"))


needs_avr = pytest.mark.skipif(not _have_avr(), reason="AVR_BIN (avr-gcc + avr-libc), RENODE_BIN, RENODE_ROOT and dotnet needed")
needs_avr_gdb = pytest.mark.skipif(not (_have_avr() and os.environ.get("AVR_GDB")), reason="AVR_GDB (avr-gdb) needed as well")


def _symbols(elf: str) -> dict:
    nm = subprocess.run([str(Path(os.environ["AVR_BIN"]) / "avr-nm"), "-S", elf], capture_output=True, text=True).stdout
    return {m.group(2): int(m.group(1), 16) for m in re.finditer(r"^([0-9a-f]+) [0-9a-f]+ [bBdD] (\w+)$", nm, re.M)}


def _data(elf: str, name: str) -> str:
    # avr-nm prints data symbols at 0x800000 + address, the same address the Renode system bus uses
    return f"0x{0x800000 | (_symbols(elf)[name] & 0xFFFF):X}"


@needs_avr
@pytest.mark.parametrize("name", ["atmega328p", "atmega16", "atmega4809"])
def test_build_and_run_atmega(tmp_path, name):
    """One part from each register family: blink toggles the LED ten times in 0.1 s and prints a line."""
    root = Path(os.environ["RENODE_ROOT"])
    b = tools.build_firmware(name, str(root / "tools/avr/baremetal/blink.c"), out_dir=str(tmp_path))
    assert b["ok"], b
    p = tools.load_profile(name)
    r = tools.renode_run(p["renode"]["platform"], [{"file": b["elf"], "kind": "elf"}], run_for="0.1005",
                         reads=[f"{_data(b['elf'], 'toggles')}:8"], uart=[p["renode"]["uart"]])
    assert r["ok"], r
    assert abs(int(r["reads"][f"{_data(b['elf'], 'toggles')}:8"], 0) - 10) <= 1, r
    assert r["uart"][p["renode"]["uart"]].replace("\r", "").startswith("blink\n"), r


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@needs_avr_gdb
def test_avr_gdb_session(tmp_path):
    """avr-gdb against Renode: breakpoints in main and in an ISR, a watchpoint, registers, memory, stepping, writes."""
    root = Path(os.environ["RENODE_ROOT"])
    b = tools.build_firmware("atmega328p", str(root / "tools/avr/baremetal/timer_irq.c"), out_dir=str(tmp_path))
    assert b["ok"], b
    port = _free_port()
    script = tmp_path / "gdb.resc"
    script.write_text('mach create "m"\nmachine LoadPlatformDescription @platforms/cpus/microchip/atmega328p.repl\n'
                      f"sysbus LoadELF @{b['elf']}\n"
                      # hold the core at the reset vector until avr-gdb attaches; the server starts the emulation then
                      f"cpu ExecutionMode SingleStep\nmachine StartGdbServer {port} true\n")
    renode = subprocess.Popen([os.environ["RENODE_BIN"], "--disable-xwt", "--console", "--plain", "-e", f"include @{script}"],
                              cwd=root, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        # no probe of the port before avr-gdb: any connection counts as the debugger and starts the emulation;
        # avr-gdb retries the connection itself until Renode listens
        cmds = ["set tcp auto-retry on", "set tcp connect-timeout 120", f"target remote :{port}", "break main", "continue", "info registers pc", "next", "next",
                "break __vector_11", "continue", "print ticks", "delete", "watch ticks", "continue", "delete",
                "print/x $sp", "info registers SREG", "x/1xb 0x800025", "stepi", "x/2i $pc",
                "set var ticks = 1234", "print ticks", "detach"]
        g = subprocess.run([os.environ["AVR_GDB"], "-nx", "-batch", "-ex", "set confirm off", "-ex", "set pagination off"]
                           + [x for c in cmds for x in ("-ex", c)] + [b["elf"]],
                           capture_output=True, text=True, timeout=180)
        out = g.stdout + g.stderr
    finally:
        try:
            renode.communicate(b"quit\n", timeout=30)
        except subprocess.TimeoutExpired:
            renode.kill()
    assert re.search(r"Breakpoint 1, main \(\)", out), out
    assert re.search(r"Breakpoint 2, __vector_11 \(\)", out), out
    assert "$1 = 0" in out, out                               # the first tick has not been counted yet
    assert re.search(r"Old value = 0\s+New value = 1", out), out  # the watchpoint stops on the store, in the ISR
    assert re.search(r"\$2 = 0x8[0-9a-f]{2}", out), out       # SP in SRAM (0x100..0x8FF)
    assert re.search(r"0x800025.*?:\s+0x[0-9a-f]{2}", out), out  # PORTB
    assert "$3 = 1234" in out, out
