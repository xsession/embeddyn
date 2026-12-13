"""uartnet split over several servers: the split, the coordinator's exchange, the shard's files."""
from __future__ import annotations

import json
import socket
import struct
import threading

import pytest
import yaml

from embeddyn.mechatronics import uartnet
from embeddyn.mechatronics import uartnet_servers as us


@pytest.fixture
def spec(tmp_path):
    path = tmp_path / "net.yaml"
    (tmp_path / "fw.elf").write_bytes(b"\x7fELF-firmware")
    path.write_text(yaml.safe_dump({"name": "bus", "board": "lp_mspm0c1104", "nodes": 10, "firmware": "fw.elf",
                                    "node_id": {"address": 0x3FF8, "width": 4, "count": True},
                                    "servers": [{"name": "a", "nodes": 4}, {"name": "b"}, {"name": "c"}]}))
    return uartnet.load_spec(path)


def test_servers_split_the_nodes_in_order(spec):
    servers = us.parse_servers(spec.servers, spec.nodes)
    assert [(s.name, [n.id for n in s.nodes]) for s in servers] == [("a", [1, 2, 3, 4]), ("b", [5, 6, 7]), ("c", [8, 9, 10])]
    assert [len(s.nodes) for s in us.parse_servers(3, spec.nodes)] == [4, 3, 3]
    assert us.parse_servers(None, spec.nodes) == []


@pytest.mark.parametrize("raw", [[{"name": "a", "nodes": 11}], [{"name": "a", "nodes": 4}], [{"name": "a"}, {"name": "a"}],
                                 [{"name": "a", "host": "x"}], 0, [{"name": "a", "ssh": "u@h; rm"}]])
def test_bad_servers_are_refused(spec, raw):
    with pytest.raises(ValueError):
        us.parse_servers(raw, spec.nodes)


def test_listen_address():
    assert us.parse_listen(None) == ("127.0.0.1", 0)
    assert us.parse_listen("192.168.1.10:47800") == ("192.168.1.10", 47800)


def test_agent_commands(spec):
    servers = us.parse_servers([{"name": "a", "nodes": 5}, {"name": "b", "ssh": "user@lab2", "python": "/opt/e/bin/python"}],
                               spec.nodes)
    local, remote = (us.agent_command(s, "10.0.0.1:47800") for s in servers)
    assert local[1:] == ["-m", "embeddyn.mechatronics.uartnet", "shard", "--connect", "10.0.0.1:47800", "--server", "a"]
    assert remote[:4] == ["ssh", "-o", "BatchMode=yes", "user@lab2"]
    assert remote[4] == "/opt/e/bin/python -m embeddyn.mechatronics.uartnet shard --connect 10.0.0.1:47800 --server b"


def test_shard_script_has_only_its_nodes_and_the_whole_count(spec, tmp_path):
    servers = us.parse_servers(spec.servers, spec.nodes)
    spec.total_nodes = len(spec.nodes)
    spec.nodes = servers[1].nodes
    script = us.shard_script(spec, tmp_path / "shard", "127.0.0.1", 4711, "b", "tok").read_text()
    assert script.count("mach create") == 3 and 'mach create "node005"' in script and "node001" not in script
    assert "sysbus WriteDoubleWord 0x3FF8 0xA0005" in script            # id 5, 10 nodes in the whole network
    bridge = (tmp_path / "shard" / "bridge.py").read_text()
    assert "SyncHook += _sync" in bridge and '"server": "b"' in bridge and "'node007': 7" in bridge
    compile(bridge, "bridge.py", "exec")


class FakeBridge:
    """What bridge.py does, from the test: one report per sync point, then the bytes of the others."""

    def __init__(self, coordinator, name):
        self.sock = socket.create_connection(("127.0.0.1", coordinator.port))
        self.sock.sendall(json.dumps({"role": "bridge", "server": name, "token": coordinator.token}).encode() + b"\n")

    def report(self, items):
        self.sock.sendall(struct.pack("<I", len(items)) + b"".join(us._ITEM.pack(*item) for item in items))

    def receive(self):
        count = struct.unpack("<I", us._read_exact(self.sock, 4))[0]
        return count if count == us.STOP else us._read_exact(self.sock, count)


def test_coordinator_hands_each_server_the_bytes_of_the_others(spec, tmp_path):
    servers = us.parse_servers(spec.servers, spec.nodes)
    coordinator = us.Coordinator(spec, servers)
    try:
        accept = threading.Thread(target=coordinator.accept_all, args=(10.0,))
        accept.start()
        a, b, c = (FakeBridge(coordinator, name) for name in "abc")
        accept.join(10)
        assert sorted(coordinator.bridges) == ["a", "b", "c"]
        a.report([(120, 1, 0x7E), (210, 1, 0x05)])
        b.report([(150, 5, 0x11)])
        c.report([])
        assert coordinator.step() == [(120, 1, 0x7E), (150, 5, 0x11), (210, 1, 0x05)]
        assert a.receive() == b"\x11" and b.receive() == b"\x7e\x05" and c.receive() == b"\x7e\x11\x05"

        stop, tap = threading.Event(), tmp_path / "bus.tap"
        stepper = threading.Thread(target=coordinator.run, args=(3 * spec.quantum, tap, stop))   # steps 2 and 3
        stepper.start()
        for t in (300, 400):
            a.report([(t, 2, 0x42)]); b.report([]); c.report([])
            assert (a.receive(), b.receive(), c.receive()) == (b"", b"\x42", b"\x42")
        stepper.join(10)
        assert coordinator.steps == 3 and coordinator.error is None
        assert tap.read_text() == "300 node002 66\n400 node002 66\n"
        assert uartnet.TapReader(tap).read() == [(0.0003, "node002", 66), (0.0004, "node002", 66)]
    finally:
        coordinator.close()
    assert a.receive() == us.STOP


def test_coordinator_refuses_a_wrong_token_and_serves_the_agent(spec):
    servers = us.parse_servers(spec.servers, spec.nodes)
    coordinator = us.Coordinator(spec, servers)
    accept = threading.Thread(target=coordinator.accept_all, args=(10.0,))
    accept.start()
    try:
        bad = socket.create_connection(("127.0.0.1", coordinator.port))
        bad.sendall(json.dumps({"role": "agent", "server": "a", "token": "nope"}).encode() + b"\n")
        assert "error" in json.loads(us._read_line(bad))
        agent = socket.create_connection(("127.0.0.1", coordinator.port))
        agent.sendall(json.dumps({"role": "agent", "server": "b", "token": coordinator.token}).encode() + b"\n")
        header = json.loads(us._read_line(agent))
        assert header["nodes"] == ["node005", "node006", "node007"] and "servers" not in header["spec"]
        assert us._read_exact(agent, header["firmware_size"]) == b"\x7fELF-firmware"
    finally:
        for name in "abc":
            FakeBridge(coordinator, name)
        accept.join(10)
        coordinator.close()


def test_a_lost_server_ends_the_run_with_an_error(spec, tmp_path):
    servers = us.parse_servers([{"name": "a"}, {"name": "b"}], spec.nodes)
    coordinator = us.Coordinator(spec, servers)
    accept = threading.Thread(target=coordinator.accept_all, args=(10.0,))
    accept.start()
    a, b = FakeBridge(coordinator, "a"), FakeBridge(coordinator, "b")
    accept.join(10)
    a.report([])
    b.sock.close()
    coordinator.run(1.0, tmp_path / "t.tap", threading.Event())
    coordinator.close()
    assert coordinator.error and "lost" in coordinator.error


APP = uartnet.Path(__file__).resolve().parents[2] / "examples" / "mechatronics" / "firmware" / "mspm0c1104-uartnet"


def test_bytes_of_a_node_keep_their_order_when_their_times_do_not(spec):
    """Renode stamps a byte sent right at a sync point later than the one after it."""
    servers = us.parse_servers([{"name": "a", "nodes": 3}, {"name": "b"}], spec.nodes)
    coordinator = us.Coordinator(spec, servers)
    ends = {s.name: socket.socketpair() for s in servers}
    try:
        coordinator.bridges = {name: pair[0] for name, pair in ends.items()}
        items = [(124900, 1, 0x7E), (124895, 1, 0x04), (124987, 1, 0x01)]
        ends["a"][1].sendall(struct.pack("<I", len(items)) + b"".join(us._ITEM.pack(*i) for i in items))
        ends["b"][1].sendall(struct.pack("<I", 0))
        assert [value for _, _, value in coordinator.step()] == [0x7E, 0x04, 0x01]
        assert ends["b"][1].recv(64) == struct.pack("<I", 3) + b"\x7e\x04\x01"
    finally:
        coordinator.listener.close()
        for pair in ends.values():
            for end in pair:
                end.close()


@pytest.mark.skipif(not uartnet.devboards.renode_executable() or not (APP / "build" / "lp_mspm0c1104.elf").is_file(),
                    reason="needs Renode and the built mspm0c1104-uartnet firmware")
def test_eight_nodes_on_two_servers_talk_like_on_one(tmp_path):
    """The example firmware on 8 nodes in two Renodes: the master (server a) polls slaves on both servers."""
    import os
    if os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("EMBEDDYN_SKIP_RENODE")
    raw = yaml.safe_load((APP / "uartnet.yaml").read_text())
    raw.update(name="s8", nodes=8, firmware=str(APP / "build" / "lp_mspm0c1104.elf"), build=None,
               servers=[{"name": "a", "nodes": 3}, {"name": "b"}])
    path = tmp_path / "s8.yaml"
    path.write_text(yaml.safe_dump(raw))
    log = tmp_path / "frames.jsonl"
    spec = uartnet.load_spec(path)
    stats = us.run(spec, us.parse_servers(spec.servers, spec.nodes), us.parse_listen(spec.listen), seconds=0.3,
                   log=log, quiet=True)
    assert len(stats.frames) == 8 and not stats.bad, stats.table()
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    summaries = [r["text"] for r in rows if r["text"].startswith("SUMMARY")]
    assert summaries and all("answered 7 missing 0" in s for s in summaries), summaries
    assert not uartnet.running(spec)
