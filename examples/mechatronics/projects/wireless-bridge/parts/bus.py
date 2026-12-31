"""What is round the two boards: the computer's Modbus program on RS-232 and a drive on RS-485."""
from __future__ import annotations

from typing import Any, Mapping

from embeddyn.mechatronics.comms.serial import ModbusMaster, ModbusSlave


class _OnAWire:
    """The firmware's serial port gives its bytes step by step; here they become frames again, ended by a pause as in Modbus RTU."""

    pause = 0.004                                  # s; the bytes of one frame come in every step

    def _setup(self) -> None:
        self.buffer, self.last = b"", 0.0

    def receive(self, t: float, port: str, payload: Any) -> None:
        if isinstance(payload, Mapping) and payload.get("src") != self.name:
            self.buffer += bytes.fromhex(str(payload.get("data", "")))
            self.last = t

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        if self.buffer and t1 - self.last >= self.pause:
            frame, self.buffer = self.buffer, b""
            super().receive(t1, "rx", {"proto": "rs485", "data": frame.hex(), "src": "wire"})
        super().advance(t0, t1, u)

    def pop_events(self) -> list[tuple[float, str, Any]]:
        return [(t, port, {**payload, "proto": self.proto}) for t, port, payload in super().pop_events()]


class Computer(_OnAWire, ModbusMaster):
    """A program that asks the drive through its serial port as if a cable went there. ``answer`` is the time to the last answer."""

    proto = "uart"
    outputs = (*ModbusMaster.outputs, "answer")

    def __init__(self, unit: int = 1, period_ms: float = 200.0, baud: float = 115200, timeout_ms: float = 150.0) -> None:
        super().__init__(unit=unit, period_ms=period_ms, baud=baud, fmt="8N1", timeout_ms=timeout_ms, name="computer")
        self.next, self.answer, self.asked = 1.5, 0.0, 0.0          # the boards need a second to start
        self._setup()

    def advance(self, t0: float, t1: float, u: Mapping[str, float]) -> None:
        waiting, answered = self.pending, self.good + self.exceptions
        super().advance(t0, t1, u)
        if waiting is not None and self.good + self.exceptions > answered:
            self.answer = (self.last - self.asked) * 1000.0
        if self.pending is not None and self.pending is not waiting:
            self.asked = self._out[-1][0] if self._out else t1

    def output(self, t, x, u):
        return {**super().output(t, x, u), "answer": self.answer}


class Drive(_OnAWire, ModbusSlave):
    """The drive on the RS-485 pair: 19200 baud, unit 1. Registers 0 temperature, 1 pressure (always 1 bar), 10 set-point."""

    proto = "uart"
    inputs = ("temperature",)

    def __init__(self, unit: int = 1, baud: float = 19200) -> None:
        super().__init__(unit=unit, baud=baud, fmt="8E1", response_us=2500.0, name="drive")
        self._setup()
