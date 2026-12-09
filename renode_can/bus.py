from __future__ import annotations

import os
import queue
import threading
import time
from dataclasses import dataclass
from typing import Any

import can

from .external_control import CanFrame, ExternalControlClient, RenodeApiError

ENDPOINT_ENV = "CANUSB_RENODE"
ALT_ENDPOINT_ENV = "RENODE_CAN"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 21234
DEFAULT_PERIPHERAL = "extcan"
DEFAULT_TIME_QUANTUM_US = 20000


@dataclass(frozen=True)
class Endpoint:
    host: str
    port: int
    machine: str
    peripheral: str = DEFAULT_PERIPHERAL

    def describe(self) -> str:
        return f"{self.host}:{self.port}/{self.machine}/{self.peripheral}"


def _enabled(value: str | None) -> bool:
    return bool(value) and value.strip().lower() not in {"0", "false", "no", "off", "disabled"}


def configured_endpoint() -> str | None:
    value = os.environ.get(ENDPOINT_ENV) or os.environ.get(ALT_ENDPOINT_ENV)
    return value.strip() if _enabled(value) else None


def parse_endpoint(value: str | None = None, *, host: str | None = None, port: int | str | None = None,
                   machine: str | None = None, peripheral: str | None = None) -> Endpoint:
    text = (value or "").strip()
    hostpart = None
    path: list[str] = []
    if text and text not in {"1", "true", "yes", "on"}:
        if text.startswith("renode://"):
            text = text[len("renode://"):]
        elif text.startswith("tcp://"):
            text = text[len("tcp://"):]
        hostpart, *path = text.split("/")
    if hostpart:
        if hostpart.startswith("[") and "]:" in hostpart:
            end = hostpart.index("]:")
            host = hostpart[1:end]
            port = hostpart[end + 2:]
        elif ":" in hostpart:
            host, port_text = hostpart.rsplit(":", 1)
            port = port_text
        else:
            host = hostpart
    if path:
        machine = machine or (path[0] if len(path) >= 1 else None)
        peripheral = peripheral or (path[1] if len(path) >= 2 else None)
    host = host or os.environ.get("CANUSB_RENODE_HOST") or os.environ.get("RENODE_HOST") or DEFAULT_HOST
    port = int(port or os.environ.get("CANUSB_RENODE_PORT") or os.environ.get("RENODE_PORT") or DEFAULT_PORT)
    machine = machine or os.environ.get("CANUSB_RENODE_MACHINE") or os.environ.get("RENODE_MACHINE") or ""
    peripheral = peripheral or os.environ.get("CANUSB_RENODE_PERIPHERAL") or os.environ.get("RENODE_CAN_BUS") or DEFAULT_PERIPHERAL
    if not machine:
        raise ValueError(
            "Renode machine name is required. Set CANUSB_RENODE="
            f"{host}:{port}/<machine>/{peripheral} (for example {host}:{port}/l476/{peripheral})"
        )
    return Endpoint(str(host), int(port), str(machine), str(peripheral))


class Bus(can.bus.BusABC):
    channel_info = "Renode CAN (CANUSB-compatible)"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        endpoint_text = kwargs.pop("renode", None)
        if endpoint_text is None:
            endpoint_text = kwargs.pop("renode_endpoint", None)
        else:
            kwargs.pop("renode_endpoint", None)
        if endpoint_text is None:
            endpoint_text = configured_endpoint()
        if endpoint_text is None and args and args[0] is not None:
            endpoint_text = str(args[0])
        if endpoint_text is None and not any(k in kwargs for k in ("machine", "renode_machine")):
            raise can.CanInitializationError(
                f"Renode endpoint is not configured. Set {ENDPOINT_ENV}=host:port/machine/peripheral, "
                f"for example {ENDPOINT_ENV}=127.0.0.1:21234/l476/extcan"
            )
        endpoint = parse_endpoint(
            endpoint_text,
            host=kwargs.pop("renode_host", None) or kwargs.pop("host", None),
            port=kwargs.pop("renode_port", None) or kwargs.pop("port", None),
            machine=kwargs.pop("renode_machine", None) or kwargs.pop("machine", None),
            peripheral=kwargs.pop("renode_peripheral", None) or kwargs.pop("canbus", None) or kwargs.pop("peripheral", None),
        )
        self.endpoint = endpoint
        self.net = int(kwargs.pop("net", 0) or 0)
        rate = int(kwargs.pop("baudrate", kwargs.pop("bitrate", 500)) or 500)
        self.baudrate = rate // 1000 if rate > 10000 and rate % 1000 == 0 else rate
        if self.baudrate not in {1000, 800, 500, 250, 125, 100, 50, 20, 10}:
            raise can.CanInitializationError(f"baud rate invalid: {self.baudrate}")
        self.rx_timeout = float(kwargs.pop("rx_timeout", 1000) or 1000) / 1000.0
        self.speed = max(float(kwargs.pop("speed", os.environ.get("CANUSB_RENODE_SPEED", 1.0)) or 1.0), 1e-6)
        drive_time = kwargs.pop("drive_time", os.environ.get("CANUSB_RENODE_DRIVE_TIME", "1"))
        self.drive_time = str(drive_time).strip().lower() not in {"0", "false", "no", "off"}
        self.time_quantum_us = int(kwargs.pop(
            "time_quantum_us", kwargs.pop("quantum_us", os.environ.get("CANUSB_RENODE_QUANTUM_US", DEFAULT_TIME_QUANTUM_US))) or DEFAULT_TIME_QUANTUM_US)
        if self.time_quantum_us <= 0:
            raise ValueError("time_quantum_us must be positive")
        connect_timeout = float(kwargs.pop("connect_timeout", 5.0) or 5.0)
        kwargs.pop("start_receiving", None)

        self.errors = {
            "rx_timeout_cnt": 0,
            "tx_timeout_cnt": 0,
            "pending_write_cnt": 0,
            "invalid_parameter_cnt": 0,
            "read_recoverable_cnt": 0,
        }
        self._rx_queue: queue.Queue[can.Message | BaseException] = queue.Queue()
        self._io_lock = threading.Lock()
        self._tx_lock = threading.Lock()
        self._next_tx_wall = 0.0
        self._stop = threading.Event()
        self._closed = False
        self._client: ExternalControlClient | None = None
        self._pump: threading.Thread | None = None

        try:
            client = ExternalControlClient.connect(endpoint.host, endpoint.port, connect_timeout)
        except OSError as error:
            raise can.CanInitializationError(
                f"cannot connect to Renode External Control at {endpoint.host}:{endpoint.port}: {error}"
            ) from error
        try:
            client.can_subscribe(endpoint.machine, endpoint.peripheral, self._on_frame)
        except Exception as error:
            client.close()
            raise can.CanInitializationError(
                f"cannot open CAN peripheral {endpoint.peripheral!r} on Renode machine {endpoint.machine!r}: {error}"
            ) from error
        self._client = client
        self._pump = threading.Thread(target=self._pump_time, name=f"renode-can-{endpoint.machine}", daemon=True)
        self._pump.start()
        super().__init__(channel=endpoint.describe(), can_filters=kwargs.pop("can_filters", None), **kwargs)

    def _pump_time(self) -> None:
        quantum_seconds = self.time_quantum_us / 1_000_000.0
        next_tick = time.monotonic()
        while not self._stop.is_set():
            try:
                with self._io_lock:
                    if self.drive_time:
                        self._request_locked(lambda client: client.run_for(self.time_quantum_us))
                    else:
                        self._request_locked(lambda client: client.get_time_us())
            except Exception as error:
                if not self._stop.is_set():
                    self._rx_queue.put(error)
                return
            next_tick += quantum_seconds / self.speed
            delay = next_tick - time.monotonic()
            if delay > 0:
                self._stop.wait(min(delay, 0.1))
            else:
                next_tick = time.monotonic()

    def _request_locked(self, operation):
        client = self._client
        if client is None or self._closed:
            raise can.CanError("Renode CAN bus is closed")
        return operation(client)

    def _on_frame(self, frame: CanFrame) -> None:
        data = bytes(frame.data)
        timestamp = time.time()
        is_fd = len(data) > 8
        try:
            message = can.Message(
                timestamp=timestamp,
                arbitration_id=frame.frame_id,
                data=data,
                is_extended_id=frame.frame_id > 0x7FF,
                is_fd=is_fd,
                is_remote_frame=False,
                is_error_frame=False,
            )
        except Exception as error:
            self._rx_queue.put(error)
            return
        self._rx_queue.put(message)

    def _recv_internal(self, timeout):
        if self._closed:
            return None, False
        wait = self.rx_timeout if timeout is None else max(float(timeout or 0), 0.0)
        try:
            item = self._rx_queue.get(timeout=wait)
        except queue.Empty:
            self.errors["rx_timeout_cnt"] += 1
            return None, False
        if isinstance(item, BaseException):
            if self._closed or self._stop.is_set():
                return None, False
            raise can.CanError(f"Renode CAN connection failed: {item}")
        return item, False

    def send(self, msg, timeout=None):
        if self._closed:
            raise can.CanError("Renode CAN bus is closed")
        if msg.is_remote_frame:
            raise can.CanError("Renode External Control CAN does not encode remote frames")
        data = bytes(msg.data or b"")
        if len(data) > 8:
            raise can.CanError("the CANUSB-compatible Renode backend supports classic CAN frames up to 8 bytes")
        bits = 64 + 8 * len(data) + (20 if msg.is_extended_id else 0)
        frame_seconds = bits / (self.baudrate * 1000.0) / self.speed
        try:
            with self._tx_lock:
                delay = self._next_tx_wall - time.monotonic()
                if delay > 0 and self._stop.wait(delay):
                    raise can.CanError("Renode CAN bus is closed")
                self._next_tx_wall = max(self._next_tx_wall, time.monotonic()) + frame_seconds
                with self._io_lock:
                    self._request_locked(lambda client: client.can_send(
                        self.endpoint.machine, self.endpoint.peripheral, int(msg.arbitration_id), data))
        except (OSError, ConnectionError, RenodeApiError, ValueError) as error:
            self.errors["tx_timeout_cnt"] += 1
            raise can.CanError(f"CAN write error: {error}") from error

    def get_error_counters(self):
        return self.errors

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self._stop.set()
        if self._pump is not None and self._pump.is_alive() and threading.current_thread() is not self._pump:
            self._pump.join(1.0)
        client = self._client
        self._client = None
        if client is not None:
            client.close()
        if self._pump is not None and self._pump.is_alive() and threading.current_thread() is not self._pump:
            self._pump.join(1.0)
        try:
            super().shutdown()
        except Exception:
            pass

    def __del__(self):
        try:
            self.shutdown()
        except Exception:
            pass
