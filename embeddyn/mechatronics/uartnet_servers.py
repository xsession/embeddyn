"""A uartnet network split over several servers: one Renode per server, lock-stepped over TCP.

One Renode process stops scaling at some node count (every node is a host thread that has to meet all the others
at each sync point). ``servers:`` in ``uartnet.yaml`` splits the nodes into shards, one Renode each, on this
machine or on others::

    listen: 192.168.1.10:47800           # where the shards reach this machine (default 127.0.0.1, a free port)
    servers:                             # or just `servers: 4` for four local shards
      - {name: a, nodes: 62}             # a local Renode with the first 62 nodes
      - {name: b, nodes: 62, ssh: user@lab2, python: /opt/embeddyn/bin/python}
      - {name: c, manual: true}          # the rest; started by hand with the command `run` prints

``run`` is then the coordinator. Each shard is an agent (``python -m embeddyn.mechatronics.uartnet shard``) that
fetches the network description and the firmware from the coordinator, starts Renode with its nodes on a local
UART hub, and bridges that hub to the coordinator:

* at every sync point (one quantum) a shard sends the bytes its nodes transmitted in that quantum and waits;
* when all shards have reported, the coordinator hands every shard the bytes of the others, which the shard
  feeds to its UARTs before the next quantum.

So no shard runs ahead of another by more than a quantum, and a byte reaches a node on another server at the
same sync point as a node on its own: the timing of one big Renode, whatever the hosts' speeds. The coordinator
writes the merged traffic to the usual tap file, so the monitor, the Lab and the statistics work unchanged.

Limits: line impairments (``line:``) act inside a shard only; ``deploy`` into a running split network is not
supported (stop, then run). The link is plain TCP with a per-run token: use a trusted network or an SSH tunnel.
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import shlex
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ..proctree import terminate_tree
from . import uartnet

STOP = 0xFFFFFFFF
_ITEM = struct.Struct("<QHB")            # virtual time [us], node id, byte


@dataclass
class Server:
    name: str
    nodes: list[uartnet.Node] = field(default_factory=list)
    ssh: str | None = None               # ssh target: the agent is started there
    python: str = "python3"              # the remote python with embeddyn (and RENODE_BIN in its environment)
    manual: bool = False                 # started by hand: `run` prints the command and waits


def parse_servers(raw: Any, nodes: list[uartnet.Node]) -> list[Server]:
    """The `servers:` key: a count of local shards, or a list of {name, nodes, ssh, python, manual}."""
    if raw is None:
        return []
    if isinstance(raw, int):
        if raw < 1:
            raise ValueError("servers: at least 1")
        raw = [{"name": f"s{i + 1}"} for i in range(raw)]
    if not isinstance(raw, list) or not raw:
        raise ValueError("servers: a count, or a list of {name, nodes, ssh, python, manual}")
    servers, sized = [], 0
    for i, item in enumerate(raw):
        item = dict(item or {})
        unknown = set(item) - {"name", "nodes", "ssh", "python", "manual"}
        if unknown:
            raise ValueError(f"servers: unknown {', '.join(sorted(unknown))}")
        name = str(item.get("name") or f"s{i + 1}")
        uartnet._safe(name, "server name")
        if item.get("ssh"):
            uartnet._safe(str(item["ssh"]), "ssh target")
        servers.append((Server(name, [], str(item["ssh"]) if item.get("ssh") else None,
                               str(item.get("python") or "python3"), bool(item.get("manual"))), item.get("nodes")))
        sized += int(item["nodes"]) if item.get("nodes") is not None else 0
    if len({s.name for s, _ in servers}) != len(servers):
        raise ValueError("servers: names must be unique")
    unsized = [s for s, n in servers if n is None]
    rest = len(nodes) - sized
    if rest < 0 or (rest and not unsized):
        raise ValueError(f"servers: their nodes add up to {sized}, the network has {len(nodes)}")
    position = 0
    for server, count in servers:
        if count is None:
            index = unsized.index(server)
            count = rest // len(unsized) + (1 if index < rest % len(unsized) else 0)
        server.nodes = nodes[position:position + int(count)]
        position += int(count)
        if not server.nodes:
            raise ValueError(f"servers: {server.name} has no nodes")
    return [s for s, _ in servers]


def parse_listen(raw: Any) -> tuple[str, int]:
    if not raw:
        return "127.0.0.1", 0
    host, _, port = str(raw).rpartition(":")
    if not host:
        host, port = str(raw), "0"
    return host, int(port)


# --- the bridge inside Renode -----------------------------------------------------------------------------------

def bridge_script(spec: uartnet.NetworkSpec, host: str, port: int, server: str, token: str) -> str:
    """Renode (IronPython) code: the local hub's traffic to the coordinator, the others' bytes to the local UARTs."""
    hello = json.dumps({"role": "bridge", "server": server, "token": token})
    ids = {n.name: n.id for n in spec.nodes}
    return f'''# uartnet shard {server}: bridges the local line to the coordinator at every sync point (uartnet_servers.py).
import clr
for _assembly in ("System.Net.Sockets", "System.Net.Primitives", "System.Collections.Concurrent"):
    clr.AddReference(_assembly)
from System import Byte, UInt16, UInt32, UInt64
from System.IO import BinaryReader, BinaryWriter, BufferedStream
from System.Net.Sockets import TcpClient
from System.Text import Encoding
from System.Collections.Concurrent import ConcurrentQueue
from Antmicro.Renode.Time import TimeDomainsManager
_em = emulationManager.CurrentEmulation
_ids = {ids!r}
_sent = ConcurrentQueue[object]()
def _tx_of(node):
    # on the node's CPU thread, when its UART sends: the hub's own event comes a sync point later
    def _tx(value):
        _sent.Enqueue((int(TimeDomainsManager.Instance.VirtualTimeStamp.TimeElapsed.TotalMicroseconds), node, int(value)))
    return _tx
_uarts = []
for _name in sorted(_ids):
    _uart = _em[_name]["{spec.uart}"]
    _uarts.append(_uart)
    _uart.CharReceived += _tx_of(_ids[_name])
_client = TcpClient()
_client.NoDelay = True
_client.Connect("{host}", {port})
_stream = _client.GetStream()
_w = BinaryWriter(BufferedStream(_stream, 65536))
_r = BinaryReader(_stream)
_w.Write(Encoding.UTF8.GetBytes({hello + chr(10)!r}))
_w.Flush()
_state = {{"on": True}}
def _sync(now):
    if not _state["on"]:
        return
    try:
        items = []
        while True:
            ok, item = _sent.TryDequeue()
            if not ok:
                break
            items.append(item)
        _w.Write(UInt32(len(items)))
        for t, node, value in items:
            _w.Write(UInt64(t)); _w.Write(UInt16(node)); _w.Write(Byte(value))
        _w.Flush()
        count = _r.ReadUInt32()
        if count == {STOP}:
            _state["on"] = False
            return
        for value in _r.ReadBytes(count):
            for uart in _uarts:
                uart.WriteChar(value)
    except Exception as e:
        _state["on"] = False
        print("uartnet bridge: link lost: %s" % e)
_em.MasterTimeSource.SyncHook += _sync
'''


def shard_script(spec: uartnet.NetworkSpec, folder: Path, host: str, port: int, server: str, token: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    bridge = folder / "bridge.py"
    bridge.write_text(bridge_script(spec, host, port, server, token), encoding="utf-8")
    try:
        bridge.chmod(0o600)                  # it holds the run's token
    except OSError:
        pass
    script = folder / "shard.resc"
    script.write_text(uartnet.network_script(spec) + f"include @{uartnet._safe(bridge.resolve().as_posix(), 'bridge path')}\n",
                      encoding="utf-8")
    return script


# --- the agent: one shard -----------------------------------------------------------------------------------------

def _read_line(sock: socket.socket, limit: int = 1 << 20) -> bytes:
    data = bytearray()
    while not data.endswith(b"\n"):
        chunk = sock.recv(1)
        if not chunk:
            raise ConnectionError("connection closed")
        data += chunk
        if len(data) > limit:
            raise ConnectionError("line too long")
    return bytes(data[:-1])


def _read_exact(sock: socket.socket, count: int) -> bytes:
    data = bytearray()
    while len(data) < count:
        chunk = sock.recv(min(1 << 16, count - len(data)))
        if not chunk:
            raise ConnectionError("connection closed")
        data += chunk
    return bytes(data)


def shard(connect: str, server: str, workdir: Path | None = None, token: str | None = None) -> int:
    """Run one shard: fetch the network and the firmware from the coordinator, run Renode until it hangs up."""
    token = token or os.environ.get("EMBEDDYN_UARTNET_TOKEN") or sys.stdin.readline().strip()
    host, port = parse_listen(connect)
    sock = socket.create_connection((host, port), timeout=30)
    sock.sendall(json.dumps({"role": "agent", "server": server, "token": token}).encode() + b"\n")
    header = json.loads(_read_line(sock))
    if header.get("error"):
        raise SystemExit(f"coordinator: {header['error']}")
    firmware = _read_exact(sock, int(header["firmware_size"]))
    own_folder = None if workdir else Path(tempfile.mkdtemp(prefix=f"uartnet-shard-{server}-"))
    folder = Path(workdir) if workdir else own_folder
    folder.mkdir(parents=True, exist_ok=True)
    (folder / header["firmware_name"]).write_bytes(firmware)
    raw = dict(header["spec"])
    raw["firmware"] = header["firmware_name"]
    (folder / "net.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    spec = uartnet.load_spec(folder / "net.yaml")
    mine = set(header["nodes"])
    spec.total_nodes = len(spec.nodes)
    spec.nodes = [n for n in spec.nodes if n.name in mine]
    script = shard_script(spec, folder, host, port, server, token)
    log = open(folder / "renode.log", "wb")
    process = subprocess.Popen(uartnet.renode_command(spec, script, uartnet._free_port(), None), stdin=subprocess.PIPE,
                               stdout=log, stderr=subprocess.STDOUT, start_new_session=os.name == "posix")
    print(f"shard {server}: {len(spec.nodes)} nodes, Renode pid {process.pid}, files in {folder}", flush=True)
    sock.settimeout(1.0)
    failed = None
    try:
        while process.poll() is None:
            failed = script_error(folder / "renode.log")
            if failed:
                break
            try:
                if not sock.recv(64):                    # the coordinator hung up: the run is over
                    break
            except socket.timeout:
                continue
            except OSError:
                break
    except KeyboardInterrupt:
        pass
    finally:
        if process.poll() is None:
            uartnet.stop_process(process)
        log.close()
        sock.close()
    if failed:
        print(f"shard {server}: Renode could not run the network script: {failed}", file=sys.stderr, flush=True)
        return 1
    if own_folder is not None:
        shutil.rmtree(own_folder, ignore_errors=True)       # the temporary folder made above; kept after a failure
    return 0


def script_error(log: Path) -> str | None:
    """The monitor's error for a line of the shard's script, if Renode's output has one."""
    try:
        text = log.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    at = text.find("There was an error executing command")
    return " ".join(text[at:at + 400].split()) if at >= 0 else None


# --- the coordinator ------------------------------------------------------------------------------------------------

def agent_command(server: Server, address: str) -> list[str]:
    """What starts a server's agent; the token goes to its standard input."""
    tail = ["-m", "embeddyn.mechatronics.uartnet", "shard", "--connect", address, "--server", server.name]
    if server.ssh:
        return ["ssh", "-o", "BatchMode=yes", server.ssh, " ".join(shlex.quote(c) for c in [server.python] + tail)]
    return [sys.executable] + tail


class Coordinator:
    """Accepts the shards, hands out the network, then exchanges the line's bytes once per quantum."""

    def __init__(self, spec: uartnet.NetworkSpec, servers: list[Server], listen: tuple[str, int] = ("127.0.0.1", 0)) -> None:
        self.spec, self.servers = spec, servers
        self.token = secrets.token_hex(16)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(listen)
        self.listener.listen(2 * len(servers))
        self.host, self.port = listen[0], self.listener.getsockname()[1]
        self.agents: dict[str, socket.socket] = {}
        self.bridges: dict[str, socket.socket] = {}
        self.processes: list[subprocess.Popen] = []
        self.names = {n.id: n.name for n in spec.nodes}
        self.steps = 0
        self.latest: dict[int, int] = {}                     # node -> time of its last byte
        self.error: str | None = None

    @property
    def address(self) -> str:
        return f"{self.host}:{self.port}"

    def header(self, server: Server) -> dict[str, Any]:
        raw = yaml.safe_load(self.spec.path.read_text(encoding="utf-8")) or {}
        for key in ("servers", "listen", "build"):
            raw.pop(key, None)
        raw["board"] = self.spec.board.id
        raw["name"] = self.spec.name
        return {"spec": raw, "nodes": [n.name for n in server.nodes], "firmware_name": self.spec.firmware.name,
                "firmware_size": self.spec.firmware.stat().st_size}

    def start_agents(self) -> None:
        for server in self.servers:
            command = agent_command(server, self.address)
            if server.manual:
                print(f"server {server.name}: start it with\n  EMBEDDYN_UARTNET_TOKEN={self.token} "
                      + " ".join(shlex.quote(c) for c in ([server.python] + command[1:] if not server.ssh else command)),
                      flush=True)
                continue
            log = open(self.spec.state_dir / f"{self.spec.name}.{server.name}.agent.log", "wb")
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                                       start_new_session=os.name == "posix")
            process.stdin.write(self.token.encode() + b"\n")
            process.stdin.flush()
            self.processes.append(process)

    def accept_all(self, timeout: float = 300.0) -> None:
        """Until every server's agent and bridge are connected."""
        known = {s.name: s for s in self.servers}
        deadline = time.time() + timeout
        self.listener.settimeout(1.0)
        while len(self.bridges) < len(self.servers):
            if time.time() > deadline:
                missing = sorted(set(known) - set(self.bridges))
                raise RuntimeError(f"servers not connected after {timeout:g} s: {', '.join(missing)}")
            for process in self.processes:
                if process.poll() not in (None, 0):
                    logs = sorted(self.spec.state_dir.glob(f"{self.spec.name}.*.agent.log"))
                    tails = [t for t in (log.read_text(errors="replace").strip().splitlines()[-1:] for log in logs) if t]
                    raise RuntimeError(f"a server's agent ended with code {process.returncode}: "
                                       + "; ".join(t[0][:300] for t in tails))
            try:
                sock, _ = self.listener.accept()
            except socket.timeout:
                continue
            try:
                sock.settimeout(30.0)
                hello = json.loads(_read_line(sock, 4096))
                server = known.get(str(hello.get("server")))
                if server is None or not hmac.compare_digest(str(hello.get("token", "")), self.token):
                    sock.sendall(b'{"error": "unknown server or wrong token"}\n')
                    sock.close()
                    continue
                if hello.get("role") == "agent":
                    sock.sendall(json.dumps(self.header(server)).encode() + b"\n" + self.spec.firmware.read_bytes())
                    self.agents[server.name] = sock
                elif hello.get("role") == "bridge":
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    sock.settimeout(120.0)
                    self.bridges[server.name] = sock
                else:
                    sock.close()
            except (OSError, ValueError):
                sock.close()

    def _in_order(self, at: int, node: int, value: int) -> tuple[int, int, int]:
        """A node's bytes arrive in the order it sent them, but one sent right at a sync point can carry a time a few
        microseconds after the next one's: its time never runs backwards, or sorting by time would swap the two."""
        at = self.latest[node] = max(at, self.latest.get(node, 0))
        return at, node, value

    def step(self) -> list[tuple[int, int, int]]:
        """One quantum: every shard's bytes in, the others' bytes out. Returns the quantum's bytes, in time order."""
        per_server: list[list[tuple[int, int, int]]] = []
        for server in self.servers:
            sock = self.bridges[server.name]
            count = struct.unpack("<I", _read_exact(sock, 4))[0]
            data = _read_exact(sock, count * _ITEM.size) if count else b""
            per_server.append([self._in_order(*_ITEM.unpack_from(data, i * _ITEM.size)) for i in range(count)])
        for index, server in enumerate(self.servers):
            others = sorted((item for j, items in enumerate(per_server) if j != index for item in items),
                            key=lambda item: item[0])
            self.bridges[server.name].sendall(struct.pack("<I", len(others)) + bytes(item[2] for item in others))
        self.steps += 1
        return sorted((item for items in per_server for item in items), key=lambda item: item[0])

    def run(self, seconds: float | None, tap: Path, stop: threading.Event) -> None:
        """Step until `seconds` of virtual time (or `stop`), writing the merged traffic to `tap`."""
        limit = int(round(seconds / self.spec.quantum)) if seconds else None
        try:
            with open(tap, "w", encoding="utf-8") as out:
                while not stop.is_set() and (limit is None or self.steps < limit):
                    items = self.step()
                    if items:
                        out.write("".join(f"{t} {self.names.get(node, '?')} {value}\n" for t, node, value in items))
                        out.flush()
        except (OSError, ConnectionError, struct.error) as e:
            self.error = f"a server was lost after {self.steps * self.spec.quantum:.4f} s: {e}"

    def close(self) -> None:
        for sock in self.bridges.values():
            try:
                sock.sendall(struct.pack("<I", STOP))
            except OSError:
                pass
        for sock in list(self.bridges.values()) + list(self.agents.values()) + [self.listener]:
            try:
                sock.close()
            except OSError:
                pass
        for process in self.processes:
            try:
                process.wait(15)
            except subprocess.TimeoutExpired:
                terminate_tree(process.pid)


def run(spec: uartnet.NetworkSpec, servers: list[Server], listen: tuple[str, int], seconds: float | None = None,
        log: Path | None = None, quiet: bool = False) -> uartnet.NetworkStats:
    """`uartnet run` for a split network: start the shards, lock-step them, follow the merged line."""
    if not spec.firmware.is_file():
        raise SystemExit(f"no firmware at {spec.firmware}: build it first (deploy builds)")
    if uartnet.running(spec):
        raise SystemExit(f"{spec.name} is already running: stop it first")
    if any(s.ssh or s.manual for s in servers) and listen[0] in ("127.0.0.1", "localhost"):
        raise SystemExit("listen: give this machine's address (host:port) that the other servers can reach")
    spec.state_dir.mkdir(parents=True, exist_ok=True)
    spec.tap_path.unlink(missing_ok=True)
    coordinator = Coordinator(spec, servers, listen)
    spec.run_state.write_text(json.dumps({"pid": os.getpid(), "tap": str(spec.tap_path), "started": time.time(),
                                          "servers": [s.name for s in servers]}), encoding="utf-8")
    stop = threading.Event()
    stats = uartnet.NetworkStats(spec)
    try:
        coordinator.start_agents()
        print(f"{spec.name}: {len(spec.nodes)} x {spec.board.name} on {len(servers)} servers ("
              + ", ".join(f"{s.name}: {len(s.nodes)}{' @' + s.ssh if s.ssh else ''}" for s in servers)
              + f"); coordinator on {coordinator.address}", flush=True)
        coordinator.accept_all()
        stepper = threading.Thread(target=coordinator.run, args=(seconds, spec.tap_path, stop), daemon=True)
        stepper.start()
        stats = uartnet.follow_run(spec, stepper.is_alive, log, quiet)
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        coordinator.close()
        spec.run_state.unlink(missing_ok=True)
    if coordinator.error:
        raise SystemExit(coordinator.error)
    return stats
