"""The ways to real hardware that carry bytes: a serial port, a network connection.

An address is what one has: ``/dev/ttyACM0``, ``COM3``, ``usb:066AFF53`` (a serial port by the serial number of its USB device, which stays the
same when the port's number does not), ``tcp://192.168.1.20:3333``, ``udp://192.168.1.20:3333``, ``station://lab/usb:066AFF53`` (a port of
another computer, see stations/). A thread listens and notes when each piece came; ``send`` never waits long.
"""
from __future__ import annotations

import os
import socket
import threading
import time
from collections import deque
from typing import Any
from urllib.parse import urlsplit

KEPT = 4096                                              # pieces that wait to be taken


class WireError(RuntimeError):
    """The hardware could not be reached: the reason in words."""


class Wire:
    """One connection. ``error`` is set when it broke."""

    def __init__(self) -> None:
        self.error = ""
        self.came: deque[tuple[float, bytes]] = deque(maxlen=KEPT)
        self.received = self.sent = 0
        self._ends = threading.Event()
        self._thread = threading.Thread(target=self._listen, name="hardware-wire", daemon=True)

    def _begin(self) -> None:
        self._thread.start()

    def _listen(self) -> None:
        while not self._ends.is_set():
            try:
                piece = self._read()
            except Exception as error:                   # noqa: BLE001 - pyserial raises TypeError and others when a port vanishes
                if not self._ends.is_set():
                    self.error = f"the connection broke: {error or type(error).__name__}"
                return
            if piece:
                self.received += len(piece)
                self.came.append((time.monotonic(), piece))

    def take(self) -> list[tuple[float, bytes]]:
        out = []
        while self.came:
            out.append(self.came.popleft())
        return out

    def send(self, data: bytes) -> None:
        if self.error:
            raise WireError(self.error)
        try:
            self._write(data)
        except Exception as error:                       # noqa: BLE001
            self.error = f"nothing can be sent: {error or type(error).__name__}"
            raise WireError(self.error) from error
        self.sent += len(data)

    def close(self) -> None:
        self._ends.set()
        self._shut()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(1.0)

    def _read(self) -> bytes: raise NotImplementedError                      # noqa: E704 - waits a moment at most
    def _write(self, data: bytes) -> None: raise NotImplementedError         # noqa: E704
    def _shut(self) -> None: raise NotImplementedError                       # noqa: E704


class SerialWire(Wire):
    def __init__(self, port: str, baud: int) -> None:
        super().__init__()
        import serial
        try:
            if port.startswith("station://"):
                from ..stations.protocol_station import Serial
                self.port = Serial(port, baud, timeout=0.02, write_timeout=0.2)
            else:
                self.port = serial.Serial(port, baud, timeout=0.02, write_timeout=0.2, exclusive=True)
        except (serial.SerialException, ValueError, OSError) as error:
            text = str(error)
            if port.startswith("station://"):
                raise WireError(text) from error                 # the station says it in words already
            if os.name == "nt" and ("ermission" in text or "denied" in text):         # Windows says so when somebody has the port already
                text = f"{port} is in use by another program (a serial monitor?)"
            elif "ermission" in text:
                text = f"this user may not open {port}. On Linux: sudo usermod -aG dialout $USER, then log in again"
            elif "exclusively lock" in text or "busy" in text.lower():
                text = f"{port} is in use by another program (a serial monitor?)"
            raise WireError(text) from error
        self._begin()

    def _read(self) -> bytes:
        return self.port.read(max(1, self.port.in_waiting))

    def _write(self, data: bytes) -> None:
        self.port.write(data)

    def last_words(self, data: bytes, silent: float) -> None:
        """At a station: what the hardware gets when this computer is gone. A port of this computer has no one to send it."""
        if hasattr(self.port, "last_words"):
            try:
                self.port.last_words(data, silent)
            except OSError as error:
                raise WireError(str(error)) from error

    def _shut(self) -> None:
        try:                                             # the safe values are the last that is sent; flush() could wait for ever
            latest = time.monotonic() + 0.3
            while self.port.out_waiting and time.monotonic() < latest:
                time.sleep(0.005)
        except Exception:                                # noqa: BLE001
            pass
        self.port.close()


class NetWire(Wire):
    def __init__(self, host: str, port: int, datagrams: bool) -> None:
        super().__init__()
        try:
            if datagrams:
                self.socket = socket.socket(socket.getaddrinfo(host, port)[0][0], socket.SOCK_DGRAM)
                self.socket.connect((host, port))
            else:
                self.socket = socket.create_connection((host, port), timeout=3)
                self.socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError as error:
            raise WireError(f"{host}:{port} does not answer: {error}") from error
        self.datagrams = datagrams
        self.socket.settimeout(0.05)
        self._begin()

    def _read(self) -> bytes:
        try:
            piece = self.socket.recv(65536)
        except TimeoutError:
            return b""
        except ConnectionRefusedError:                   # nobody there yet: datagrams do not mind
            if self.datagrams:
                time.sleep(0.05)
                return b""
            raise
        if not piece and not self.datagrams:
            raise OSError("the other side closed it")
        return piece

    def _write(self, data: bytes) -> None:
        self.socket.sendall(data)

    def _shut(self) -> None:
        self.socket.close()


def port_of(address: str) -> str:
    """The port of ``usb:SERIAL``; another address as it is."""
    if not address.lower().startswith("usb:"):
        return address
    wanted = address[4:].strip().lower()
    from serial.tools import list_ports
    fits = [p for p in list_ports.comports() if wanted and (p.serial_number or "").lower().startswith(wanted)]
    if not fits:
        raise WireError(f"no serial port of a USB device with the serial number {address[4:]} is plugged in")
    if len({p.serial_number for p in fits}) > 1:
        raise WireError(f"more than one USB device has a serial number that begins with {address[4:]}")
    return sorted(p.device for p in fits)[0]


def connect(address: str, baud: Any = 115200) -> Wire:
    address = str(address or "").strip()
    if not address:
        raise WireError("say where the hardware is: a serial port, or tcp://address:port")
    if address.startswith(("tcp://", "udp://")):
        parts = urlsplit(address)
        try:
            host, port = parts.hostname, parts.port
        except ValueError:
            host, port = None, None
        if not host or not port:
            raise WireError(f"{address}: write it as tcp://192.168.1.20:3333")
        return NetWire(host, port, parts.scheme == "udp")
    try:
        speed = int(float(baud))
    except (TypeError, ValueError):
        raise WireError(f"the speed of a serial port is a number, not {baud!r}") from None
    return SerialWire(port_of(address), speed)
