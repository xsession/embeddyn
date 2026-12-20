"""Try a board in Renode: do its models load, does every part answer, and does its firmware start?"""
from __future__ import annotations

import os
import re
import signal
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from ..devboards import (BOARD_IO_BASE, GLOW_BASE, DevBoard, display_base, renode_executable, renode_root, script_text)

_NOISE = re.compile(r"^\s*$|^\(|\[INFO\]|\[DEBUG\]|\[NOISY\]|^Renode, version")


def _stop(process: subprocess.Popen) -> None:
    """End Renode and everything it was started through."""
    if hasattr(os, "killpg"):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    else:
        process.kill()


def run(board: DevBoard, firmware: Path | str | None = None, seconds: float = 1.0, timeout: float = 240.0) -> dict[str, Any]:
    """{ok, parts: {name: what it answered}, messages, console}: the board without the Lab around it.

    Without firmware only the hardware is tried; with it the program runs for ``seconds`` of virtual time."""
    exe = renode_executable()
    if exe is None:
        return {"ok": False, "error": "Renode not found (set RENODE_BIN)", "parts": {}, "messages": [], "console": []}
    image = Path(firmware).expanduser().resolve() if firmware else board.image
    if image is not None and not image.is_file():
        return {"ok": False, "error": f"{image}: no such file", "parts": {}, "messages": [], "console": []}
    started = time.time()
    with tempfile.TemporaryDirectory(prefix="board-check-") as tmp:
        folder, console = Path(tmp), Path(tmp) / "console.txt"
        from . import spec
        spec.write_scripts(board)
        script = script_text(board, directory=board.folder).replace("$ORIGIN/", f"@{board.folder}/")
        script = script.replace("logLevel 3", "logLevel 2")
        if image is None:
            script = script.replace(f"\n{board.load}\n", "\n")
        trial = folder / "board.resc"
        trial.write_text(script, encoding="utf-8")
        asks = [(d.name, f"sysbus ReadDoubleWord 0x{display_base(board, d):08X}") for d in board.displays]
        asks += [(t.name, f"sysbus ReadDoubleWord 0x{BOARD_IO_BASE + 4 * k:08X}") for k, t in enumerate(board.taps)]
        asks += [(led.name, f"sysbus ReadDoubleWord 0x{GLOW_BASE + 4 * k:08X}")
                 for k, led in enumerate(x for x in board.leds if x.glow)]
        lines = [f"$bin=@{image}" if image else "", f"include @{trial}", 'echo "@@loaded"']
        if image is not None:
            lines += [f"{board.console} CreateFileBackend @{console} true"] if board.console else []
            for k, knob in enumerate(board.knobs):         # what the Lab sets when it starts: each control's own value
                lines.append(f"sysbus WriteDoubleWord 0x{BOARD_IO_BASE + 0x800 + 4 * k:08X} 0x{struct.unpack('<I', struct.pack('<f', knob.initial))[0]:08X}")
            for button in board.buttons:
                lines.append(f"{button.gpio} OnGPIO {button.pin} {'true' if button.active_low else 'false'}")
            lines += [f'emulation RunFor "{seconds}"', 'echo "@@ran"']
        for k, knob in enumerate(board.knobs):
            bits = struct.unpack("<I", struct.pack("<f", knob.initial))[0]
            asks.append((knob.name, f"sysbus WriteDoubleWord 0x{BOARD_IO_BASE + 0x800 + 4 * k:08X} 0x{bits:08X}"))
        for button in board.buttons:
            level = "false" if button.active_low else "true"
            asks.append((button.name, f"{button.gpio} OnGPIO {button.pin} {level}"))
        for name, ask in asks:
            lines += [f'echo "@@part {name}"', ask]
        lines += ['echo "@@end"', "quit"]
        (folder / "try.resc").write_text("\n".join(line for line in lines if line) + "\n", encoding="utf-8")
        try:
            with subprocess.Popen([exe, "--disable-gui", "--console", "--plain", "-e", f"include @{folder / 'try.resc'}"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  cwd=renode_root(exe), start_new_session=True) as process:
                try:
                    output = "\n".join(process.communicate(timeout=timeout))
                except BaseException:
                    _stop(process)      # RENODE_BIN may be a script: the emulator is then its child
                    raise
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"no answer from Renode in {timeout:g} s", "parts": {}, "messages": [], "console": []}
        printed = console.read_text(errors="replace").splitlines()[-12:] if console.exists() else []
    sections: dict[str, list[str]] = {}
    current = "load"
    for line in output.splitlines():
        marker = re.match(r"^@@(?:part )?(\w+)$", line.strip())
        if marker:
            current = marker[1]
            sections.setdefault(current, [])
        elif not _NOISE.search(line):
            sections.setdefault(current, []).append(line.strip())
    reached = "end" in sections
    parts = {name: (sections.get(name) or [""])[0] for name, _ in asks if name in sections}
    trouble = [line for line in output.splitlines() if re.search(r"\[(WARNING|ERROR)\]|\bError\b|rror E\d+|xception", line)
               and "Tried to finish transmission" not in line]   # the chip selects before their parts exist
    messages = list(dict.fromkeys(re.sub(r"^\[?\d\d:\d\d:\d\d\.\d+\]?\s*|\s+\(\d+\)$", "", line.strip())[:300] for line in trouble))[:40]
    error = next((m for m in messages if "[ERROR]" in m and ("board " in m or "boardIO" in m)), "") if reached else ""
    if not reached:
        if "loaded" not in sections:
            lines = output.splitlines()
            first = next((k for k, line in enumerate(lines) if re.search(r"rror [EC]\w*\d+|There was an error", line)), None)
            error = " ".join(line.strip() for line in lines[first:first + 4] if line.strip()) if first is not None \
                else "the board's Renode files do not load"
        else:
            error = messages[-1] if messages else "Renode stopped early"
    return {"ok": reached and not error, "error": error, "parts": parts, "messages": messages, "console": printed,
            "firmware": str(image) if image else "", "seconds": round(time.time() - started, 1)}


def frame(board: DevBoard, firmware: Path | str, display: int = 0, size: tuple[int, int] = (0, 0), grey: bool = False,
          seconds: float = 2.0, touches: list[tuple[float, float]] | None = None, timeout: float = 600.0) -> dict[str, Any]:
    """The picture on a display of the board after the firmware ran ``seconds`` of virtual time.

    ``size`` and ``grey`` are the panel's (its DisplayFrame keeps 1 byte a pixel when grey, else 3); ``touches`` are
    (time, finger) pairs for the board's touch knob: u*4096+v with u and v 0..4095, -1 lifts the finger.
    Returns {ok, width, height, rgb (bytes, 3 a pixel), error, messages}."""
    exe = renode_executable()
    if exe is None:
        return {"ok": False, "error": "Renode not found (set RENODE_BIN)", "messages": []}
    image = Path(firmware).expanduser().resolve()
    if not image.is_file():
        return {"ok": False, "error": f"{image}: no such file", "messages": []}
    if display >= len(board.displays):
        return {"ok": False, "error": "the board has no such display", "messages": []}
    width, height = size
    bpp = 1 if grey else 3
    total = width * height * bpp
    base = display_base(board, board.displays[display])
    finger = next((k for k, knob in enumerate(board.knobs) if knob.name.endswith("_finger")), None)
    with tempfile.TemporaryDirectory(prefix="board-frame-") as tmp:
        folder = Path(tmp)
        from . import spec
        spec.write_scripts(board)
        script = script_text(board, directory=board.folder).replace("$ORIGIN/", f"@{board.folder}/").replace("logLevel 3", "logLevel 2")
        (folder / "board.resc").write_text(script, encoding="utf-8")
        word = lambda value: f"0x{struct.unpack('<I', struct.pack('<f', float(value)))[0]:08X}"
        lines = [f"$bin=@{image}", f"include @{folder / 'board.resc'}", 'echo "@@loaded"']
        for k, knob in enumerate(board.knobs):
            lines.append(f"sysbus WriteDoubleWord 0x{BOARD_IO_BASE + 0x800 + 4 * k:08X} {word(knob.initial)}")
        now = 0.0
        for at, value in sorted(touches or []) if finger is not None else []:
            if at > now:
                lines.append(f'emulation RunFor "{at - now:g}"')
                now = at
            lines.append(f"sysbus WriteDoubleWord 0x{BOARD_IO_BASE + 0x800 + 4 * finger:08X} {word(value)}")
        lines.append(f'emulation RunFor "{max(0.0, seconds - now):g}"')
        lines += [f"sysbus ReadDoubleWord 0x{base + 0x10:08X}"]           # reading the counter brings the frame up to date
        for key, offset in (("w", 4), ("h", 8)):
            lines += [f'echo "@@{key}"', f"sysbus ReadDoubleWord 0x{base + offset:08X}"]
        for offset in range(0, total, 4096):
            lines += [f'echo "@@c{offset}"', f"sysbus ReadBytes 0x{base + 0x20 + offset:08X} {min(4096, total - offset)}"]
        lines += ['echo "@@end"', "quit"]
        (folder / "frame.resc").write_text("\n".join(lines) + "\n", encoding="utf-8")
        try:
            with subprocess.Popen([exe, "--disable-gui", "--console", "--plain", "-e", f"include @{folder / 'frame.resc'}"],
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                  cwd=renode_root(exe), start_new_session=True) as process:
                try:
                    output = "\n".join(process.communicate(timeout=timeout))
                except BaseException:
                    _stop(process)
                    raise
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"no answer from Renode in {timeout:g} s", "messages": []}
    trouble = [line.strip()[:300] for line in output.splitlines() if re.search(r"\[ERROR\]|xception", line)][:20]
    if "@@end" not in output:
        return {"ok": False, "error": trouble[-1] if trouble else "Renode stopped early", "messages": trouble}
    found = {key: re.search(rf"@@{key}\s*\n(?:\([^)]*\)\s*)?(0x[0-9A-Fa-f]+)", output) for key in "wh"}
    shown = tuple(int(m[1], 16) if m else 0 for m in (found["w"], found["h"]))
    if shown != (width, height):
        return {"ok": False, "error": f"the display shows {shown[0]} x {shown[1]} pixels, not {width} x {height}: "
                                      "the firmware did not set it up", "messages": trouble}
    data = bytearray()
    for chunk in re.split(r"@@c\d+", output.split("@@end")[0])[1:]:
        data += bytes(int(n, 16) for n in re.findall(r"\b0x([0-9A-Fa-f]{2})\b", chunk))
    if len(data) < total:
        return {"ok": False, "error": f"read {len(data)} of {total} bytes of the frame", "messages": trouble}
    data = bytes(data[:total])
    rgb = bytes(v for b in data for v in (b, b, b)) if grey else data
    return {"ok": True, "width": width, "height": height, "rgb": rgb, "error": "", "messages": trouble}
