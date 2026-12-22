"""Typing into a running session, a raw image at its address, a reset that loads it again."""

import asyncio
import os
import shutil
import struct
import sys
import time

import pytest

from embeddyn.local.emulation import EmulationManager, _starts_with_vectors
from embeddyn.local.store import LocalStore
from embeddyn.local.telemetry import TelemetryHub

RENODE = os.environ.get("RENODE_BIN") or shutil.which("renode")
PLATFORM = """
nvic: IRQControllers.NVIC @ sysbus 0xE000E000 { IRQ -> cpu@0 }
cpu: CPU.CortexM @ sysbus { cpuType: "cortex-m4"; nvic: nvic }
flash: Memory.MappedMemory @ sysbus 0x08000000 { size: 0x10000 }
ram: Memory.MappedMemory @ sysbus 0x20000000 { size: 0x10000 }
"""


@pytest.fixture
def manager(tmp_path):
    store = LocalStore(tmp_path / "data")
    return EmulationManager(store, TelemetryHub(store))


async def until(manager, session, text, start=0, seconds=30):
    """Waits for a line with ``text`` after the log line ``start``; returns the id of that line."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        for row in reversed(manager.store.query_logs(session_id=session, after_id=start)):
            if text in row["message"]:
                return row["id"]
        await asyncio.sleep(0.1)
    raise AssertionError(f"{text!r} never came: " + "\n".join(r["message"] for r in manager.store.query_logs(session_id=session)[:15]))


def test_a_program_gets_the_typed_line_and_bad_lines_are_refused(manager):
    async def run():
        code = "import sys\nfor line in sys.stdin: print('got', line.strip(), flush=True)"
        session = await manager.start(target="custom", custom_command=[sys.executable, "-c", code])
        await manager.send(session, "hello")
        await until(manager, session, "got hello")
        for line in ("", "two\nlines", "x" * 2001):
            with pytest.raises(ValueError, match="one line"):
                await manager.send(session, line)
        await manager.stop(session)
        with pytest.raises(ValueError, match="not running"):
            await manager.send(session, "hello")
    asyncio.run(run())


def firmware(tmp_path):
    path = tmp_path / "loop.bin"
    path.write_bytes(struct.pack("<II", 0x20001000, 0x08000041) + b"\0" * 56 + struct.pack("<H", 0xE7FE) * 8)     # at 0x40: b .
    return path


def test_the_command_of_a_raw_image(manager, tmp_path):
    manager.toolchain.renode = "renode"
    (tmp_path / "m4.repl").write_text(PLATFORM)
    common = dict(target="renode", platform=tmp_path / "m4.repl", script=None, extra_args=(), custom_command=None)
    line = manager._build_command(firmware=firmware(tmp_path), load_address=0x08000000, gdb_port=3333, **common)[-1]
    assert "loop.bin 0x8000000; sysbus.cpu VectorTableOffset 0x8000000; macro reset" in line
    assert line.endswith("machine StartGdbServer 3333; start")
    other = tmp_path / "data.bin"
    other.write_bytes(bytes(range(64)))
    assert not _starts_with_vectors(other)
    assert "VectorTableOffset" not in manager._build_command(firmware=other, load_address=0x08000000, **common)[-1]


@pytest.mark.skipif(not RENODE, reason="Renode not installed (RENODE_BIN)")
def test_renode_pauses_resets_and_loads_the_image_again(manager, tmp_path):
    (tmp_path / "m4.repl").write_text(PLATFORM)

    async def run():
        session = await manager.start(target="renode", platform=tmp_path / "m4.repl", firmware=firmware(tmp_path), load_address=0x08000000)
        try:
            await until(manager, session, "Machine started")
            await manager.send(session, "pause")
            seen = await until(manager, session, "Machine paused")
            await manager.send(session, "sysbus.cpu PC")
            seen = await until(manager, session, "0x8000040", seen)
            await manager.send(session, "machine Reset")
            await manager.send(session, "sysbus ReadDoubleWord 0x08000000")
            await until(manager, session, "0x20001000", seen)
        finally:
            await manager.stop(session)
    asyncio.run(run())
