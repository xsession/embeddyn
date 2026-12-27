"""What is plugged into this computer that a run can use: serial ports, CAN adapters, debug probes. Looking opens nothing."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from . import names
from .wires import connect

# what the maker's number of a USB device says about it
MAKERS = {0x2341: "Arduino", 0x2A03: "Arduino", 0x1A86: "CH340 USB serial (many Arduino and ESP boards)", 0x10C4: "CP210x USB serial (many ESP32 boards)", 0x0403: "FTDI USB serial",
          0x303A: "Espressif board", 0x2E8A: "Raspberry Pi Pico", 0x16C0: "Teensy", 0x239A: "Adafruit board", 0x1366: "SEGGER J-Link", 0x1915: "Nordic board"}
KNOWN = {(0x1915, 0xC00A): ("Nordic Power Profiler Kit II", "measures current; it has a protocol of its own, not lines of text")}


def serial_ports() -> list[dict[str, Any]]:
    from serial.tools import list_ports
    out = []
    for p in sorted(list_ports.comports(), key=lambda p: p.device):
        if p.vid is None and p.device.startswith("/dev/ttyS"):
            continue                                     # the ports of the chipset, nearly always without a plug
        what, note = KNOWN.get((p.vid, p.pid), ("", ""))
        probe = p.vid == 0x0483 and "STLink" in (p.product or p.description or "").replace("-", "")
        out.append({"kind": "serial", "address": f"usb:{p.serial_number}" if p.serial_number and sum(q.serial_number == p.serial_number for q in list_ports.comports()) == 1 else p.device,
                    "port": p.device, "name": what or p.product or MAKERS.get(p.vid or 0) or p.description or p.device, "maker": MAKERS.get(p.vid or 0, p.manufacturer or ""),
                    "serial": p.serial_number or "", "usb": f"{p.vid:04x}:{p.pid:04x}" if p.vid is not None else "",
                    "note": note or ("the serial line of the board behind the ST-LINK" if probe else "")})
    return out


def can_adapters(base: Path = Path("/sys/class/net")) -> list[dict[str, Any]]:
    out = []
    for item in sorted(base.iterdir()) if base.is_dir() else []:
        try:
            if (item / "type").read_text().strip() != "280":        # ARPHRD_CAN
                continue
            up = int((item / "flags").read_text().strip(), 16) & 1
        except (OSError, ValueError):
            continue
        out.append({"kind": "can", "address": item.name, "name": f"CAN adapter {item.name}", "up": bool(up),
                    "note": "" if up else f"it is off: sudo ip link set {item.name} up type can bitrate 500000"})
    return out


def probes() -> list[dict[str, Any]]:
    from ..stm32debug import probes as stlinks
    return [{"kind": "probe", "address": p["serial"], "serial": p["serial"], "name": p["model"], "note": "reads and writes the variables of a running STM32"} for p in stlinks()]


def devices() -> list[dict[str, Any]]:
    return [*probes(), *serial_ports(), *can_adapters()]


def listen(address: str, baud: Any = 115200, seconds: float = 1.5) -> dict[str, Any]:
    """What a serial or network device says by itself, and the numbers in it. Nothing is sent. Opening a port restarts many Arduino boards."""
    wire = connect(address, baud)
    try:
        time.sleep(max(0.05, min(float(seconds), 10.0)))
        data = b"".join(piece for _, piece in wire.take())
        error = wire.error
    finally:
        wire.close()
    lines = [line.strip() for line in data.decode("utf-8", "replace").splitlines()]
    whole = [line for line in lines[1 if len(lines) > 2 else 0:] if line]                 # the first one may have begun before
    numbers: dict[str, float] = {}
    for line in whole:
        numbers.update(names.heard(line))
    numbers.pop("pong", None)
    readable = sum(32 <= b < 127 or b in (9, 10, 13) for b in data) >= 0.9 * len(data) if data else True
    return {"bytes": len(data), "lines": whole[-20:], "numbers": numbers, "readable": readable, "error": error,
            "hint": "" if data and readable else "Bytes, but no text: is the speed (baud) right?" if data else "It said nothing."}
