"""Multi-drop UART networks of emulated MCUs: many nodes, one firmware, one Renode, one monitor.

A network file (``uartnet.yaml``) puts N copies of a dev board in one Renode emulation, every node running the
same firmware, their UARTs on one shared line (Renode's ``UARTHub``: what a node transmits, every other node
receives, like RS-485). Each node gets its address in a configuration word written after loading (the
production-programmed word of a real product), so one binary serves the whole network::

    name: line
    board: lp_mspm0c1104                 # a dev board (python -m embeddyn.mechatronics.devboards list)
    nodes: 124                           # node001..node124 with ids 1..124; or a list of {name, id}
    firmware: build/lp_mspm0c1104.elf    # the one firmware for every node, relative to this file
    build: ./build.sh release            # what `deploy` runs first (in this file's folder)
    uart: sysbus.uart0                   # the node UART on the line
    baud: 115200
    node_id: {address: 0x3FF8, width: 4, count: true}   # each node's id word (omit: none); count: the node count
                                         # in the upper 16 bits (id | count << 16), so the firmware knows the size
    quantum: 0.0001                      # Renode global quantum [s]: at most one character time, see below
    line: {bit_flip_rate: 0, dropped_rate: 0, frame_error_rate: 0}   # UARTHub impairments
    monitor: {protocol: uartnet, topic: net}   # frame decoder: uartnet (0x7E dst src len .. crc8) or gap

**Timing.** Every node advances in lock-step quanta; a byte one node sends reaches the others at their next sync
point, so a quantum longer than a character time hands a receiver several bytes at once. The MSPM0 UART model
paces such bursts back to line speed, but with many nodes a quantum above one character time still garbles
frames: keep it at or below one character (87 us at 115200 8N1; 0.0001 is verified with 124 nodes), and enable
the UART FIFO in firmware, as on real hardware.

**Monitor.** A tap (Renode Python, ``hub.DataTransmitted``) writes every byte with its sender and virtual time
to ``.uartnet/<name>.tap``; `TapReader` and `FrameAssembler` turn it into frames, `frame_event` into Lab
analyzer events (UART, ``src``/``peer`` = node names), `NetworkStats` into per-node counters.

**Deploy.** ``python -m embeddyn.mechatronics.uartnet deploy uartnet.yaml`` builds the firmware and loads it into
every node of the running network (``run`` keeps Renode's monitor on a TCP port, its state in
``.uartnet/<name>.json``), then restarts them all: one command from a compiled change to all nodes. Without a
running network it only builds; ``run`` starts with the new firmware. In the Lab, a Renode instance with
``options.network: uartnet.yaml`` is the whole network (Run picks up the newest firmware).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import signal
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

import yaml

from ..proctree import signal_tree, terminate_tree
from . import devboards

SOF = 0x7E
CMD_NAMES = {0x01: "POLL", 0x02: "SUMMARY", 0x81: "STATUS"}
_PROMPT = re.compile(rb"\(([^()\r\n]+)\) ?$")


@dataclass(frozen=True)
class Node:
    name: str
    id: int


@dataclass
class NetworkSpec:
    path: Path
    name: str
    board: devboards.DevBoard
    nodes: list[Node]
    firmware: Path
    build: str | None = None
    uart: str = "sysbus.uart0"
    baud: int = 115200
    format: str = "8N1"
    node_id_address: int | None = None
    node_id_width: int = 4
    node_id_count: bool = False
    quantum: float = 0.0001
    line: dict[str, float] = field(default_factory=dict)
    protocol: str = "uartnet"
    topic: str = "net"
    hub: str = "net"
    warnings: list[str] = field(default_factory=list)
    servers: Any = None                  # `servers:` as written: the network split over several Renodes (uartnet_servers.py)
    listen: str | None = None            # where the servers reach the coordinator
    total_nodes: int | None = None       # a shard: the size of the whole network (for node_id.count)

    @property
    def folder(self) -> Path:
        return self.path.parent

    @property
    def state_dir(self) -> Path:
        return self.folder / ".uartnet"

    @property
    def tap_path(self) -> Path:
        return self.state_dir / f"{self.name}.tap"

    @property
    def run_state(self) -> Path:
        return self.state_dir / f"{self.name}.json"

    @property
    def char_seconds(self) -> float:
        bits, parity, stop = int(self.format[0]), self.format[1].upper(), float(self.format[2:] or 1)
        return (1 + bits + (parity != "N") + stop) / self.baud

    def node_by_name(self, name: str) -> Node | None:
        return next((n for n in self.nodes if n.name == name), None)

    def name_of(self, node_id: int) -> str:
        if node_id == 0xFF:
            return "all"
        return next((n.name for n in self.nodes if n.id == node_id), f"id{node_id}")


_LINE_KEYS = {"bit_flip_rate": "BitFlipRate", "dropped_rate": "DroppedCharacterRate",
              "frame_error_rate": "FrameErrorRate"}
_SAFE = re.compile(r"^[A-Za-z0-9_.:/@+\-]+$")


def _safe(value: str, what: str) -> str:
    if not _SAFE.match(value):
        raise ValueError(f"{what} must be plain (letters, digits, _ . : / @ + -): {value!r}")
    return value


def _peripheral(name: str) -> str:
    return name if "." in name else f"sysbus.{name}"


def load_spec(path: Path | str) -> NetworkSpec:
    path = Path(path).expanduser().resolve()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    board = devboards.board(str(raw.get("board") or ""))
    nodes_raw = raw.get("nodes", 2)
    if isinstance(nodes_raw, int):
        if not 1 <= nodes_raw <= 254:
            raise ValueError("nodes: 1..254 (one byte addresses, 0xFF is the broadcast)")
        width = max(3, len(str(nodes_raw)))
        nodes = [Node(f"node{i:0{width}d}", i) for i in range(1, nodes_raw + 1)]
    else:
        nodes = [Node(str(n["name"]), int(n["id"])) for n in nodes_raw]
    names = [n.name for n in nodes]
    if len(set(names)) != len(names) or len({n.id for n in nodes}) != len(nodes):
        raise ValueError("node names and ids must be unique")
    for n in nodes:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", n.name):
            raise ValueError(f"node name {n.name!r}: a letter, then letters, digits or _")
    monitor = raw.get("monitor") or {}
    node_id = raw.get("node_id") or {}
    firmware = Path(str(raw.get("firmware") or "build/firmware.elf")).expanduser()
    spec = NetworkSpec(
        path=path, name=str(raw.get("name") or path.stem), board=board, nodes=nodes,
        firmware=firmware if firmware.is_absolute() else (path.parent / firmware).resolve(),
        build=raw.get("build"), uart=_safe(_peripheral(str(raw.get("uart") or board.console)), "uart"),
        baud=int(raw.get("baud", 115200)), format=str(raw.get("format", "8N1")),
        node_id_address=int(str(node_id["address"]), 0) if node_id.get("address") is not None else None,
        node_id_width=int(node_id.get("width", 4)), node_id_count=bool(node_id.get("count", False)), quantum=float(raw.get("quantum", 0.0001)),
        line={k: float(v) for k, v in (raw.get("line") or {}).items()},
        protocol=str(monitor.get("protocol", "uartnet")), topic=str(monitor.get("topic", "net")),
        servers=raw.get("servers"), listen=raw.get("listen"))
    if not re.fullmatch(r"[A-Za-z0-9_-]+", spec.name):
        raise ValueError(f"name {spec.name!r}: letters, digits, _ or -")
    if spec.node_id_width not in (1, 2, 4):
        raise ValueError("node_id.width: 1, 2 or 4 bytes")
    if spec.node_id_count and spec.node_id_width != 4:
        raise ValueError("node_id.count needs width 4 (id | count << 16)")
    unknown = set(spec.line) - set(_LINE_KEYS)
    if unknown:
        raise ValueError(f"line: unknown {', '.join(sorted(unknown))} (known: {', '.join(_LINE_KEYS)})")
    if spec.protocol not in ("uartnet", "gap"):
        raise ValueError("monitor.protocol: uartnet or gap")
    if spec.quantum > 1.2 * spec.char_seconds:
        spec.warnings.append(f"quantum {spec.quantum:g} s is longer than a character ({spec.char_seconds * 1e6:.0f} us): "
                             "nodes may receive bytes out of order; 0.0001 is verified at 115200 baud")
    return spec


# --- the Renode script --------------------------------------------------------------------------------------

def _write_id(spec: NetworkSpec, node: Node) -> str:
    if spec.node_id_address is None:
        return ""
    op = {1: "WriteByte", 2: "WriteWord", 4: "WriteDoubleWord"}[spec.node_id_width]
    value = node.id | ((spec.total_nodes or len(spec.nodes)) << 16 if spec.node_id_count else 0)
    return f"sysbus {op} 0x{spec.node_id_address:X} 0x{value:X}\n"


def node_block(spec: NetworkSpec, node: Node) -> str:
    """Monitor lines that create one node, load the firmware ($bin), write its id and put its UART on the line."""
    b = spec.board
    shields = "".join(f"machine LoadPlatformDescription @platforms/boards/{s}.repl\n" for s in b.shields)
    extras = f"machine LoadPlatformDescription @{b.extras.resolve()}\n" if b.extras else ""
    before = "".join(line + "\n" for line in b.before)
    return (f'mach create "{node.name}"\n'
            f"machine LoadPlatformDescription @platforms/boards/{b.platform}.repl\n"
            f"{shields}{extras}{before}{b.load}\n{_write_id(spec, node)}"
            f"connector Connect {spec.uart} {spec.hub}\n")


def tap_script(spec: NetworkSpec, tap: Path) -> str:
    """Renode (IronPython) code: every byte on the line, as `<virtual us> <node> <byte>` lines in `tap`."""
    return f'''# The line's traffic for embeddyn (uartnet.py): one line per byte, flushed at once.
from Antmicro.Renode.Core import IExternal
from Antmicro.Renode.Time import TimeDomainsManager
_em = emulationManager.CurrentEmulation
_ok, _hub = _em.ExternalsManager.TryGetByName[IExternal]("{spec.hub}")
_out = open(r"{tap}", "w")
_names = {{}}
def _tx(uart, value):
    name = _names.get(uart)
    if name is None:
        ok, machine = _em.TryGetMachineForPeripheral(uart)
        name = _names[uart] = _em[machine] if ok else "?"
    _out.write("%d %s %d\\n" % (int(TimeDomainsManager.Instance.VirtualTimeStamp.TimeElapsed.TotalMicroseconds), name, int(value)))
    _out.flush()
_hub.DataTransmitted += _tx
'''


def network_script(spec: NetworkSpec, tap: Path | None = None, firmware: Path | None = None) -> str:
    firmware = (firmware or spec.firmware).resolve()
    _safe(str(firmware), "firmware path")
    lines = [f"# {spec.name}: {len(spec.nodes)} x {spec.board.name} on one UART line - generated by embeddyn "
             "uartnet.py, do not edit.",
             f"$bin=@{firmware}",
             f'emulation CreateUARTHub "{spec.hub}"',
             f'emulation SetGlobalQuantum "{spec.quantum:g}"']
    lines += [f"{spec.hub} {_LINE_KEYS[key]} {value:g}" for key, value in spec.line.items()]
    text = "\n".join(lines) + "\n" + "".join(node_block(spec, n) for n in spec.nodes) + "mach clear\nlogLevel 3\n"
    if tap is not None:
        py = Path(tap).with_suffix(".py")
        py.parent.mkdir(parents=True, exist_ok=True)
        py.write_text(tap_script(spec, Path(tap).resolve()), encoding="utf-8")
        text += f"include @{_safe(str(py.resolve()), 'tap path')}\n"
    return text


def write_script(spec: NetworkSpec, tap: bool = True, tag: str = "", firmware: Path | None = None) -> Path:
    """.uartnet/<name>[-tag].resc (and its tap script): the network for `run` (no tag) or the Lab ("lab")."""
    spec.state_dir.mkdir(parents=True, exist_ok=True)
    gitignore = spec.state_dir / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("*\n", encoding="utf-8")
    stem = f"{spec.name}-{tag}" if tag else spec.name
    path = spec.state_dir / f"{stem}.resc"
    tap_path = spec.state_dir / f"{stem}.tap"
    path.write_text(network_script(spec, tap_path if tap else None, firmware), encoding="utf-8")
    return path


# --- the monitor ----------------------------------------------------------------------------------------------

def crc8(data: Iterable[int]) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class TapReader:
    """Reads the tap file incrementally: (virtual seconds, node, byte) for every new complete line."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.offset = 0
        self.partial = b""

    def read(self) -> list[tuple[float, str, int]]:
        try:
            with open(self.path, "rb") as handle:
                handle.seek(self.offset)
                chunk = handle.read()
        except FileNotFoundError:
            return []
        self.offset += len(chunk)
        data = self.partial + chunk
        lines = data.split(b"\n")
        self.partial = lines.pop()
        out = []
        for line in lines:
            parts = line.split()
            if len(parts) == 3:
                out.append((int(parts[0]) / 1e6, parts[1].decode(), int(parts[2])))
        return out


@dataclass
class Frame:
    time: float                 # virtual seconds at the first byte
    node: str                   # who transmitted
    data: bytes
    ok: bool = True
    src: int | None = None
    dst: int | None = None
    cmd: int | None = None
    payload: bytes = b""


class FrameAssembler:
    """Bytes per sender into frames: the uartnet layout (SOF, dst, src, len, len bytes, CRC-8), or plain gaps
    (a frame ends after `gap_chars` idle character times)."""

    def __init__(self, protocol: str = "uartnet", char_seconds: float = 87e-6, gap_chars: float = 3.0) -> None:
        self.protocol = protocol
        self.gap = char_seconds * gap_chars
        self.buffers: dict[str, list[tuple[float, int]]] = {}

    def feed(self, items: Iterable[tuple[float, str, int]]) -> list[Frame]:
        frames: list[Frame] = []
        for t, node, byte in items:
            buf = self.buffers.setdefault(node, [])
            if self.protocol == "gap" and buf and t - buf[-1][0] > self.gap:
                frames.append(self._plain(node, buf))
                buf.clear()
            buf.append((t, byte))
            if self.protocol == "uartnet":
                frames += self._parse(node, buf)
        frames.sort(key=lambda f: f.time)
        return frames

    def flush(self, now: float) -> list[Frame]:
        """Gap mode: frames whose line has been idle long enough by `now`."""
        out = []
        for node, buf in self.buffers.items():
            if buf and (self.protocol == "gap" and now - buf[-1][0] > self.gap):
                out.append(self._plain(node, buf))
                buf.clear()
        return out

    @staticmethod
    def _plain(node: str, buf: list[tuple[float, int]]) -> Frame:
        return Frame(buf[0][0], node, bytes(b for _, b in buf))

    @staticmethod
    def _parse(node: str, buf: list[tuple[float, int]]) -> list[Frame]:
        frames = []
        while buf:
            if buf[0][1] != SOF:                       # noise before a start of frame
                junk = []
                while buf and buf[0][1] != SOF:
                    junk.append(buf.pop(0))
                frames.append(Frame(junk[0][0], node, bytes(b for _, b in junk), ok=False))
                continue
            if len(buf) < 4:
                break
            length = buf[3][1]
            total = 4 + length + 1
            if length == 0 or length > 64:             # not a frame: drop the SOF and resync
                frames.append(Frame(buf[0][0], node, bytes([buf.pop(0)[1]]), ok=False))
                continue
            if len(buf) < total:
                break
            raw = bytes(b for _, b in buf[:total])
            t0 = buf[0][0]
            del buf[:total]
            body = raw[1:-1]
            frames.append(Frame(t0, node, raw, ok=crc8(body) == raw[-1], dst=body[0], src=body[1],
                                cmd=body[3], payload=body[4:]))
        return frames


def describe(frame: Frame) -> str:
    """One line: kind and fields of a uartnet frame (POLL/STATUS/SUMMARY decoded)."""
    if frame.cmd is None:
        return frame.data.hex(" ")
    kind = CMD_NAMES.get(frame.cmd, f"cmd 0x{frame.cmd:02X}")
    p = frame.payload
    if frame.cmd == 0x01 and len(p) >= 1:
        return f"{kind} seq {p[0]}"
    if frame.cmd == 0x81 and len(p) >= 7:
        return (f"{kind} seq {p[0]} v{p[1]} polls {p[2] | p[3] << 8} frames {p[4] | p[5] << 8} "
                f"crc_errors {p[6]}")
    if frame.cmd == 0x02 and len(p) >= 5:
        extra = f" retries {p[5]} master_crc_errors {p[6]}" if len(p) >= 7 else ""
        return f"{kind} round {p[0] | p[1] << 8} answered {p[2]} missing {p[3]} v{p[4]}{extra}"
    return f"{kind} {p.hex(' ')}"


def decode_frame(data: bytes) -> dict[str, Any]:
    """For the Lab analyzer (comms.analyzer, uart protocol "uartnet"): ok, type, summary, fields."""
    frames = FrameAssembler("uartnet").feed((0.0, "?", b) for b in data)
    frame = next((f for f in frames if f.cmd is not None), None)
    if frame is None:
        return {"ok": False, "type": "bytes", "summary": data.hex(" ")[:120], "fields": []}
    fields = [{"label": "dst", "value": "broadcast" if frame.dst == 0xFF else str(frame.dst), "bytes": [1, 2]},
              {"label": "src", "value": str(frame.src), "bytes": [2, 3]},
              {"label": "command", "value": CMD_NAMES.get(frame.cmd or 0, f"0x{frame.cmd:02X}"), "bytes": [4, 5]},
              {"label": "payload", "value": frame.payload.hex(" "), "bytes": [5, len(data) - 1]},
              {"label": "CRC-8", "value": "ok" if frame.ok else "bad", "bytes": [len(data) - 1, len(data)]}]
    return {"ok": frame.ok, "type": CMD_NAMES.get(frame.cmd or 0, "frame"), "summary": describe(frame), "fields": fields}


def frame_event(spec: NetworkSpec, frame: Frame, origin: float = 0.0) -> dict[str, Any]:
    """A Lab event (analyzer UART row) for a frame."""
    peer = spec.name_of(frame.dst) if frame.dst is not None else "line"
    return {"time_seconds": frame.time - origin, "topic": spec.topic,
            "payload": {"proto": "uart", "data": frame.data.hex(), "baud": spec.baud, "format": spec.format,
                        "src": frame.node, "peer": peer, **({} if frame.ok else {"errors": [
                            {"i": len(frame.data) - 1, "kind": "noise"}]})}}


class NetworkStats:
    """Per node: frames and bytes sent, bad frames, last heard; the master's latest SUMMARY."""

    def __init__(self, spec: NetworkSpec) -> None:
        self.spec = spec
        self.frames: dict[str, int] = {}
        self.bad: dict[str, int] = {}
        self.bytes: dict[str, int] = {}
        self.last: dict[str, float] = {}
        self.versions: dict[str, int] = {}
        self.summary: str = ""
        self.total = 0

    def add(self, frames: Iterable[Frame]) -> None:
        for f in frames:
            self.total += 1
            self.frames[f.node] = self.frames.get(f.node, 0) + 1
            self.bytes[f.node] = self.bytes.get(f.node, 0) + len(f.data)
            self.last[f.node] = f.time
            if not f.ok:
                self.bad[f.node] = self.bad.get(f.node, 0) + 1
            if f.ok and f.cmd == 0x81 and len(f.payload) >= 2:
                self.versions[f.node] = f.payload[1]
            if f.ok and f.cmd == 0x02:
                self.summary = describe(f)
                if len(f.payload) >= 5:
                    self.versions[f.node] = f.payload[4]

    def line(self, now: float) -> str:
        heard = len(self.frames)
        silent = [n.name for n in self.spec.nodes if n.name not in self.frames]
        versions = sorted(set(self.versions.values()))
        bad = sum(self.bad.values())
        text = (f"t={now:8.3f} s  frames {self.total}  nodes heard {heard}/{len(self.spec.nodes)}  bad {bad}  "
                f"firmware v{','.join(map(str, versions)) or '?'}")
        if silent and len(silent) <= 5:
            text += f"  silent: {', '.join(silent)}"
        if self.summary:
            text += f"  | {self.summary}"
        return text

    def table(self) -> list[dict[str, Any]]:
        return [{"node": n.name, "id": n.id, "frames": self.frames.get(n.name, 0), "bytes": self.bytes.get(n.name, 0),
                 "bad": self.bad.get(n.name, 0), "last_s": self.last.get(n.name), "version": self.versions.get(n.name)}
                for n in self.spec.nodes]


# --- running Renode and deploying ------------------------------------------------------------------------------

def renode_command(spec: NetworkSpec, script: Path, monitor_port: int, seconds: float | None) -> list[str]:
    exe = devboards.renode_executable()
    if not exe:
        raise RuntimeError("Renode not found: set RENODE_BIN (python -m embeddyn.mechatronics.devboards user-env)")
    run = f'emulation RunFor "{seconds:g}"; quit' if seconds else "start"
    command = [exe, "--disable-gui", "--plain", "-P", str(monitor_port), "-e", f"include @{script}; {run}"]
    renode_env = os.environ.get("RENODE_ENV")
    if renode_env and Path(renode_env).is_file() and not os.environ.get("DOTNET_ROOT"):
        return ["bash", "-c", f". {shlex.quote(renode_env)}; exec " + " ".join(shlex.quote(c) for c in command)]
    return command


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Monitor:
    """Renode's monitor on its TCP port (-P): send a command, read until the prompt."""

    def __init__(self, port: int, host: str = "127.0.0.1", timeout: float = 30.0) -> None:
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.timeout = timeout
        self._read()                                  # banner and first prompt

    def _read(self) -> str:
        data = b""
        end = time.time() + self.timeout
        while time.time() < end:
            try:
                chunk = self.sock.recv(65536)
            except socket.timeout:
                break
            if not chunk:
                break
            data += chunk
            clean = re.sub(rb"\x1b\[[0-9;]*[A-Za-z]", b"", data).rstrip(b" \r\n\x00")
            if _PROMPT.search(clean):
                break
        return re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", data.decode("utf-8", "replace"))

    def run(self, command: str) -> str:
        self.sock.sendall(command.encode() + b"\n")
        return self._read()

    def close(self) -> None:
        self.sock.close()


def deploy_commands(spec: NetworkSpec, firmware: Path) -> list[str]:
    """Load `firmware` into every node of a running network and restart them all at the same instant."""
    _safe(str(firmware.resolve()), "firmware path")
    commands = ["pause", f"$bin=@{firmware.resolve()}"]
    for node in spec.nodes:
        commands += [f'mach set "{node.name}"', "machine Reset", spec.board.load,
                     *[line for line in _write_id(spec, node).splitlines() if line]]
    commands += ["mach clear", "start"]
    return commands


def build(spec: NetworkSpec) -> None:
    if not spec.build:
        return
    print(f"build: {spec.build}", flush=True)
    result = subprocess.run(spec.build, shell=True, cwd=spec.folder)
    if result.returncode:
        raise SystemExit(f"build failed ({result.returncode}): nothing deployed")


def running(spec: NetworkSpec) -> dict[str, Any] | None:
    try:
        state = json.loads(spec.run_state.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    try:
        os.kill(int(state["pid"]), 0)
    except (OSError, KeyError, ValueError):
        return None
    return state


def deploy(spec: NetworkSpec, do_build: bool = True) -> dict[str, Any]:
    if do_build:
        build(spec)
    if not spec.firmware.is_file():
        raise SystemExit(f"no firmware at {spec.firmware}")
    state = running(spec)
    if state is None:
        print(f"built {spec.firmware.name}; no running network: `run {spec.path.name}` starts it with this firmware")
        return {"deployed": 0}
    if state.get("servers"):
        raise SystemExit("deploy into a running multi-server network is not supported: stop it, then run again")
    t0 = time.time()
    monitor = Monitor(int(state["monitor_port"]), timeout=120.0)
    errors = []
    try:
        for command in deploy_commands(spec, spec.firmware):
            reply = monitor.run(command)
            if "error" in reply.lower() or "There was an error" in reply:
                errors.append(f"{command}: {reply.strip()[-300:]}")
    finally:
        monitor.close()
    if errors:
        raise SystemExit("deploy failed:\n" + "\n".join(errors[:5]))
    print(f"deployed {spec.firmware.name} to {len(spec.nodes)} nodes in {time.time() - t0:.1f} s; all restarted")
    return {"deployed": len(spec.nodes)}


def run(spec: NetworkSpec, seconds: float | None = None, log: Path | None = None, quiet: bool = False,
        status_every: float = 1.0) -> NetworkStats:
    """Start the network, follow its traffic until Renode ends (with `seconds`) or Ctrl+C."""
    if not spec.firmware.is_file():
        raise SystemExit(f"no firmware at {spec.firmware}: build it first (deploy builds)")
    if running(spec):
        raise SystemExit(f"{spec.name} is already running (pid {running(spec)['pid']}): use deploy, or stop it")
    script = write_script(spec)
    spec.tap_path.unlink(missing_ok=True)
    port = _free_port()
    renode_log = spec.state_dir / f"{spec.name}.renode.log"
    with open(renode_log, "wb") as handle:
        process = subprocess.Popen(renode_command(spec, script, port, seconds), stdin=subprocess.PIPE,
                                   stdout=handle, stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
    spec.run_state.write_text(json.dumps({"pid": process.pid, "monitor_port": port, "tap": str(spec.tap_path),
                                          "script": str(script), "started": time.time()}), encoding="utf-8")
    print(f"{spec.name}: {len(spec.nodes)} x {spec.board.name}, firmware {spec.firmware.name}; Renode monitor on "
          f"port {port}; log {renode_log}", flush=True)
    try:
        return follow_run(spec, lambda: process.poll() is None, log, quiet, status_every)
    finally:
        if process.poll() is None:
            stop_process(process)
        spec.run_state.unlink(missing_ok=True)


def follow_run(spec: NetworkSpec, alive, log: Path | None = None, quiet: bool = False,
               status_every: float = 1.0) -> NetworkStats:
    """Follow the tap of a network this process runs until `alive()` is false and the tap is read out."""
    reader, assembler, stats = TapReader(spec.tap_path), FrameAssembler(spec.protocol, spec.char_seconds), NetworkStats(spec)
    log_handle = open(log, "w", encoding="utf-8") if log else None
    last = 0.0
    now = 0.0
    try:
        while True:
            ended = not alive()
            items = reader.read()
            if items:
                now = max(now, items[-1][0])
            frames = assembler.feed(items) + assembler.flush(now)
            stats.add(frames)
            if log_handle:
                for f in frames:
                    log_handle.write(json.dumps({"t": round(f.time, 6), "node": f.node, "data": f.data.hex(),
                                                 "ok": f.ok, "text": describe(f)}) + "\n")
            if not quiet and time.time() - last >= status_every:
                print(stats.line(now), flush=True)
                last = time.time()
            if ended and not items:
                break
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        if log_handle:
            log_handle.close()
    print(stats.line(now), flush=True)
    return stats


def stop_process(process: subprocess.Popen) -> None:
    if os.name != "posix":
        terminate_tree(process.pid)              # Renode's children too, not only the leader
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(10)
    except (OSError, subprocess.TimeoutExpired):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            pass


def stop(spec: NetworkSpec) -> bool:
    state = running(spec)
    if not state:
        return False
    try:
        signal_tree(int(state["pid"]))
    except OSError:
        return False
    return True


def follow(path: Path, spec: NetworkSpec) -> Iterator[Frame]:
    """Frames of a tap file as it grows (another process runs the network)."""
    reader, assembler = TapReader(path), FrameAssembler(spec.protocol, spec.char_seconds)
    while True:
        items = reader.read()
        yield from assembler.feed(items)
        if not items:
            time.sleep(0.1)


# --- command line ----------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m embeddyn.mechatronics.uartnet",
                                     description="Multi-drop UART networks of emulated MCUs: one firmware, many nodes.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("run", help="start the network in Renode and monitor the line (Ctrl+C stops)")
    p.add_argument("spec")
    p.add_argument("--seconds", type=float, help="virtual seconds, then stop (default: until Ctrl+C)")
    p.add_argument("--log", help="write every frame as JSON lines")
    p.add_argument("--quiet", action="store_true")
    p = sub.add_parser("deploy", help="build, then load the firmware into every node of the running network")
    p.add_argument("spec")
    p.add_argument("--no-build", action="store_true", help="deploy the ELF as it is")
    p = sub.add_parser("monitor", help="follow the line of a network another process runs")
    p.add_argument("spec")
    p.add_argument("--all", action="store_true", help="every frame, not only a status line per second")
    p = sub.add_parser("script", help="write the Renode script (.uartnet/<name>.resc) without running it")
    p.add_argument("spec")
    p = sub.add_parser("stop", help="stop the running network")
    p.add_argument("spec")
    p = sub.add_parser("shard", help="one server of a split network: started by `run` (see servers: in uartnet_servers.py)")
    p.add_argument("--connect", required=True, help="the coordinator, host:port")
    p.add_argument("--server", required=True, help="this server's name in servers:")
    p.add_argument("--workdir", help="where to keep the shard's files (default: a temporary folder)")
    args = parser.parse_args(argv)
    if args.command == "shard":
        from . import uartnet_servers
        return uartnet_servers.shard(args.connect, args.server, Path(args.workdir) if args.workdir else None)
    spec = load_spec(args.spec)
    for warning in spec.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.command == "run" and spec.servers:
        from . import uartnet_servers
        uartnet_servers.run(spec, uartnet_servers.parse_servers(spec.servers, spec.nodes),
                            uartnet_servers.parse_listen(spec.listen), args.seconds,
                            Path(args.log) if args.log else None, args.quiet)
    elif args.command == "run":
        run(spec, args.seconds, Path(args.log) if args.log else None, args.quiet)
    elif args.command == "deploy":
        deploy(spec, not args.no_build)
    elif args.command == "script":
        print(write_script(spec))
    elif args.command == "stop":
        print("stopped" if stop(spec) else "not running")
    else:
        state = running(spec)
        if not state:
            raise SystemExit(f"{spec.name} is not running")
        stats, last = NetworkStats(spec), 0.0
        try:
            for frame in follow(Path(state["tap"]), spec):
                stats.add([frame])
                if args.all:
                    print(f"{frame.time:10.6f} {frame.node:>8} -> {spec.name_of(frame.dst) if frame.dst is not None else '?':>8} "
                          f"{describe(frame)}{'' if frame.ok else '  BAD'}")
                elif time.time() - last >= 1.0:
                    print(stats.line(frame.time), flush=True)
                    last = time.time()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
