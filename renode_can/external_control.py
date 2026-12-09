from __future__ import annotations

import enum
import socket
import struct
from dataclasses import dataclass
from typing import Callable

PROTOCOL_VERSION = 0
CLIENT_INITIATED = 0x8000


class Command(enum.IntEnum):
    CHECK_VERSION = 0
    RUN_FOR = 1
    GET_TIME = 2
    GET_MACHINE = 3
    ADC = 4
    GPIO = 5
    SYSTEM_BUS = 6
    TIME_ELAPSED_CALLBACK = 7
    SPI = 8
    CAN_BUS = 9
    CUSTOM_COMMAND = 10
    EMULATION = 11


class Type(enum.IntEnum):
    REQUEST = 0
    EVENT_REQUEST = 1
    SUCCESS = 2
    INVALID_COMMAND = 3
    ERROR = 4


_CAN_SEND = 0
_CAN_REGISTER = 2


@dataclass(frozen=True)
class CanFrame:
    time_ns: int
    frame_id: int
    data: bytes


class RenodeApiError(Exception):
    pass


class ExternalControlClient:
    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self._next_id = 0
        self._machines: dict[str, int] = {}
        self._instances: dict[tuple[int, int, str], int] = {}
        self._handlers: list[Callable[[bytes], bytes | None]] = []

    @classmethod
    def connect(cls, host: str, port: int, timeout: float = 5.0) -> "ExternalControlClient":
        sock = socket.create_connection((host, port), timeout=timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client = cls(sock)
        try:
            client.request(Command.CHECK_VERSION, struct.pack("<I", PROTOCOL_VERSION))
        except BaseException:
            sock.close()
            raise
        sock.settimeout(None)
        return client

    def close(self) -> None:
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def _recv_exact(self, size: int) -> bytes:
        chunks = bytearray()
        while len(chunks) < size:
            try:
                chunk = self.sock.recv(size - len(chunks))
            except OSError as error:
                raise ConnectionError("Renode External Control connection failed") from error
            if not chunk:
                raise ConnectionError("Renode closed the External Control connection")
            chunks.extend(chunk)
        return bytes(chunks)

    def _send(self, message_id: int, command: int, kind: Type, data: bytes = b"") -> None:
        payload = struct.pack("<HB", int(command), int(kind)) + data
        try:
            self.sock.sendall(struct.pack("<Hi", message_id, len(payload)) + payload)
        except OSError as error:
            raise ConnectionError("Renode External Control connection failed") from error

    def _read(self) -> tuple[int, int, Type, bytes]:
        message_id, size = struct.unpack("<Hi", self._recv_exact(6))
        if size < 3:
            raise ConnectionError(f"malformed External Control message (payload size {size})")
        payload = self._recv_exact(size)
        command, kind = struct.unpack_from("<HB", payload)
        return message_id, command, Type(kind), payload[3:]

    def _serve(self, message_id: int, command: int, kind: Type, data: bytes) -> None:
        if kind is not Type.EVENT_REQUEST or len(data) < 4:
            self._send(message_id, command, Type.ERROR, b"renode_can serves event requests only")
            return
        (descriptor,) = struct.unpack_from("<i", data)
        handler = self._handlers[descriptor] if 0 <= descriptor < len(self._handlers) else None
        try:
            reply = handler(data[4:]) if handler else None
        except Exception as error:
            self._send(message_id, command, Type.ERROR, str(error).encode("utf-8", "replace"))
            return
        self._send(message_id, command, Type.SUCCESS, reply or b"")

    def request(self, command: Command, data: bytes = b"") -> bytes:
        message_id = CLIENT_INITIATED | self._next_id
        self._next_id = (self._next_id + 1) & 0x7FFF
        self._send(message_id, command, Type.REQUEST, data)
        while True:
            reply_id, reply_command, kind, reply = self._read()
            if kind in (Type.REQUEST, Type.EVENT_REQUEST):
                self._serve(reply_id, reply_command, kind, reply)
                continue
            if reply_id != message_id:
                raise RenodeApiError(f"response id {reply_id:#x} for request {message_id:#x}")
            if kind is Type.SUCCESS:
                return reply
            text = reply.decode("utf-8", "replace") or kind.name
            raise RenodeApiError(f"{Command(command).name}: {text}")

    def machine(self, name: str) -> int:
        if name not in self._machines:
            encoded = name.encode()
            (descriptor,) = struct.unpack("<i", self.request(Command.GET_MACHINE, struct.pack("<I", len(encoded)) + encoded))
            if descriptor < 0:
                raise RenodeApiError(f"no machine {name!r}")
            self._machines[name] = descriptor
        return self._machines[name]

    def _instance(self, command: Command, machine: str, name: str) -> int:
        key = (int(command), self.machine(machine), name)
        if key not in self._instances:
            encoded = name.encode()
            data = struct.pack("<iiI", -1, key[1], len(encoded)) + encoded
            (self._instances[key],) = struct.unpack("<i", self.request(command, data))
        return self._instances[key]

    def _register(self, handler: Callable[[bytes], bytes | None]) -> int:
        self._handlers.append(handler)
        return len(self._handlers) - 1

    def run_for(self, microseconds: int | float) -> None:
        if microseconds < 0:
            raise ValueError("cannot run for a negative time")
        self.request(Command.RUN_FOR, struct.pack("<Q", int(round(microseconds * 1000))))

    def get_time_us(self) -> int:
        (nanoseconds,) = struct.unpack("<Q", self.request(Command.GET_TIME, bytes(8)))
        return nanoseconds // 1000

    def can_send(self, machine: str, peripheral: str, frame_id: int, data: bytes) -> None:
        data = bytes(data)
        if len(data) > 64:
            raise ValueError("CAN frames carry at most 64 bytes")
        instance = self._instance(Command.CAN_BUS, machine, peripheral)
        self.request(Command.CAN_BUS, struct.pack("<ibiI", instance, _CAN_SEND, len(data), frame_id) + data)

    def can_subscribe(self, machine: str, peripheral: str, handler: Callable[[CanFrame], None]) -> int:
        instance = self._instance(Command.CAN_BUS, machine, peripheral)

        def on_frame(data: bytes) -> None:
            time_ns, length, frame_id = struct.unpack_from("<QiI", data)
            handler(CanFrame(time_ns, frame_id, bytes(data[16:16 + length])))

        descriptor = self._register(on_frame)
        self.request(Command.CAN_BUS, struct.pack("<ibi", instance, _CAN_REGISTER, descriptor))
        return descriptor
