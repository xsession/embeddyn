"""``station://lab/usb:066AFF53`` for ``serial.serial_for_url`` (pyserial finds this module by its name, see :func:`register`)."""
from __future__ import annotations

import os
import socket
import struct
import threading
import time
from typing import Any

import serial
from serial.serialutil import PortNotOpenError, SerialBase, SerialException, Timeout

from .client import StationError, ask, open_stream, split


def register() -> None:
    if __package__ not in serial.protocol_handler_packages:
        serial.protocol_handler_packages.append(__package__)


class Serial(SerialBase):
    """A serial port of a station."""
    BAUDRATES = SerialBase.BAUDRATES

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self._sock: Any = None
        self._came = bytearray()
        self._news = threading.Condition()
        self._broke = ""
        self._session = self._station = ""
        super().__init__(*args, **kwargs)

    def open(self) -> None:
        if self.is_open:
            raise SerialException("Port is already open.")
        try:
            self._station, device = split(str(self._port))
            self._sock, file, answer = open_stream(self._station, {"do": "serial", "address": device, "baud": self._baudrate})
        except StationError as error:
            raise SerialException(str(error)) from error
        self._sock.settimeout(None)
        if self._write_timeout:                          # a network that stands still does not hold up the run
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDTIMEO, struct.pack("L", 1000) if os.name == "nt" else struct.pack("ll", 1, 0))
        self._session, self._broke = answer["session"], ""
        self._came.clear()
        self.is_open = True
        threading.Thread(target=self._listen, args=(file, self._sock), name="station-serial", daemon=True).start()
        if (self._bytesize, self._parity, self._stopbits) != (8, "N", 1):
            self._reconfigure_port()

    def _listen(self, file: Any, sock: Any) -> None:
        why = "the station ended the connection: the device was unplugged, or the station was stopped"
        try:
            while data := file.read1(65536):
                with self._news:
                    self._came += data
                    del self._came[:-(1 << 22)]          # nobody reads: the newest 4 MiB stay
                    self._news.notify_all()
        except (OSError, ValueError) as error:
            why = f"the connection to the station broke: {error}"
        with self._news:
            if self._sock is sock:
                self._broke = why
            self._news.notify_all()

    def close(self) -> None:
        if self.is_open:
            self.is_open = False
            from .agent import end
            sock, self._sock = self._sock, None
            end(sock)
            with self._news:
                self._news.notify_all()

    def _line(self, **values: Any) -> None:
        if not self.is_open:
            return
        try:
            ask(self._station, "line", session=self._session, set=values)
        except StationError as error:
            raise SerialException(str(error)) from error

    def last_words(self, data: bytes, silent: float) -> None:
        """What the station sends to the device when this computer is gone, or sends nothing for ``silent`` seconds."""
        try:
            ask(self._station, "line", session=self._session, last=data.hex(), silent=silent)
        except StationError as error:
            raise SerialException(str(error)) from error

    def _reconfigure_port(self) -> None:
        self._line(baudrate=self._baudrate, bytesize=self._bytesize, parity=self._parity, stopbits=self._stopbits)

    def _update_dtr_state(self) -> None: self._line(dtr=self._dtr_state)                       # noqa: E704
    def _update_rts_state(self) -> None: self._line(rts=self._rts_state)                       # noqa: E704
    def _update_break_state(self) -> None: self._line(break_condition=self._break_state)       # noqa: E704

    @property
    def in_waiting(self) -> int:
        if not self.is_open:
            raise PortNotOpenError()
        return len(self._came)

    out_waiting = 0

    def read(self, size: int = 1) -> bytes:
        if not self.is_open:
            raise PortNotOpenError()
        timeout = Timeout(self._timeout)
        with self._news:
            while len(self._came) < size and not self._broke and self.is_open and not timeout.expired():
                self._news.wait(timeout.time_left())
            if self._broke and not self._came:
                raise SerialException(self._broke)
            out = bytes(self._came[:size])
            del self._came[:size]
        return out

    def write(self, data: Any) -> int:
        if not self.is_open:
            raise PortNotOpenError()
        data = serial.to_bytes(data)
        try:
            self._sock.sendall(data)
        except OSError as error:
            raise SerialException(f"the connection to the station broke: {error}") from error
        return len(data)

    def flush(self) -> None:
        time.sleep(0)

    def reset_input_buffer(self) -> None:
        with self._news:
            self._came.clear()

    def reset_output_buffer(self) -> None:
        pass

    # a station does not report these lines: a program that waits for them goes on
    cts = dsr = property(lambda self: True)
    ri = cd = property(lambda self: False)
