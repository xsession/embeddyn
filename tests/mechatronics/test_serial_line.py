"""UARTs of placed boards on one serial line (attach.serial_lines, the Renode adapter, gui/nodeform.py)."""
import copy
from pathlib import Path

import pytest

from embeddyn.mechatronics import attach
from embeddyn.mechatronics.boardkit import chips
from embeddyn.mechatronics.devboards import renode_executable
from embeddyn.mechatronics.gui import nodeform
from embeddyn.mechatronics.gui.document import instance_ports
from embeddyn.mechatronics.gui.parts import instantiate_part

pytestmark = pytest.mark.skipif(chips.platforms_root() is None, reason="no Renode: its platform files describe the chips")
ROOT = Path(__file__).resolve().parents[2]
FIRMWARE = ROOT / "examples/mechatronics/firmware/serial-link-f405.elf"
F4 = 'mach create "f4"\nmachine LoadPlatformDescription @platforms/cpus/st/stm32f405.repl\n'


def placed(node="n1"):
    spec = instantiate_part("devboard_nucleo_l476rg", node, ROOT, {})["node"]["spec"]
    return {"spec": spec, "root": str(ROOT), "node": node}


def put(body, **more):
    result = nodeform.attach({**body, **more})
    body["spec"]["options"] = result["options"]
    return result["options"]


def test_a_port_of_each_board_meets_on_the_same_line():
    a, b = placed("a"), placed("b")
    one, two = put(a, add={"kind": "serial", "port": "usart1"}), put(b, add={"kind": "serial", "port": "usart3"})
    assert one["serial"] == [{"port": "usart1", "publish": "serial", "subscribe": "serial", "name": "a", "baud": 115200}]
    assert two["serial"][0]["publish"] == "serial" and two["serial"][0]["name"] == "b"
    ports = {p["name"]: p["signal"] for p in instance_ports(a["spec"], ROOT, {}, [])}
    assert ports["serial:tx"] == ports["serial:rx"] == "serial"
    more = put(a, add={"kind": "serial", "port": "usart3"})["serial"]          # a second port: a line of its own
    assert more[1]["publish"] == "serial2" and more[1]["name"] == "a_usart3"
    assert len(put(a, remove={"serial": 0})["serial"]) == 1
    assert "serial" not in put(a, remove={"serial": 0})


@pytest.mark.parametrize("line, message", [
    ({"port": "usart77"}, "no serial port"), ({"port": "usart2", "baud": 3}, "bits per second"), ({"port": "usart2", "baud": "fast"}, "bits per second")])
def test_what_does_not_fit_is_refused(line, message):
    with pytest.raises(attach.AttachError, match=message):
        attach.serial_lines([line], F4)


def test_one_port_is_on_one_line():
    body = placed()
    put(body, add={"kind": "serial", "port": "usart1"})
    before = copy.deepcopy(body["spec"]["options"])
    with pytest.raises(ValueError, match="already"):
        put(body, add={"kind": "serial", "port": "usart1"})
    assert body["spec"]["options"] == before


def link(seconds):
    """The example: two boards with the same program, USART1 of each on the line. [(who, event)]."""
    from dataclasses import replace
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    project = replace(MechatronicProject.load(ROOT / "examples/mechatronics/serial-link.yaml"), duration_seconds=seconds)
    runtime = CoSimulationOrchestrator(project, build_adapters(project))
    runtime.run()
    return list(runtime._event_log)


@pytest.mark.skipif(renode_executable() is None or not FIRMWARE.exists(), reason="no Renode, or build it: make -C examples/mechatronics/firmware/serial-link-f405")
def test_two_boards_talk_byte_for_byte_and_the_same_every_time():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as pool:                      # starting Renode is what takes the time
        first, second = pool.map(link, [0.08, 0.08])
    sent = {name: [e for who, e in first if who == name and e.topic == "serial"] for name in ("left", "right")}
    for name, other in (("left", "right"), ("right", "left")):
        assert len(sent[name]) >= 3
        assert all(e.payload["src"] == name and e.payload["proto"] == "uart" for e in sent[name])
        data = b"".join(bytes.fromhex(e.payload["data"]) for e in sent[name])
        assert data[:10] == bytes([0, 0xFF, 0x0A, 0, 0xFF, 0, 0xFF, 0x0A, 1, 0xFE])
        got = [str(e.payload) for who, e in first if who == other and e.topic == f"{other}.console" and "got" in str(e.payload)]
        assert got[:2] == ["got 00 FF 0A 00 FF", "got 00 FF 0A 01 FE"], got
    times = lambda events: [(who, e.time_seconds, e.payload["data"]) for who, e in events if e.topic == "serial"]      # noqa: E731
    assert times(second) == times(first)


@pytest.mark.skipif(renode_executable() is None or not FIRMWARE.exists(), reason="no Renode, or build it: make -C examples/mechatronics/firmware/serial-link-f405")
def test_bytes_come_in_at_the_speed_of_the_line(tmp_path):
    from types import SimpleNamespace
    from embeddyn.mechatronics.adapters.renode import RenodeAdapter, _free_port
    (tmp_path / "f4.resc").write_text(F4 + "sysbus LoadELF $bin\n")
    adapter = RenodeAdapter(port=_free_port(), machine="f4", launch=True, script=str(tmp_path / "f4.resc"), firmware=str(FIRMWARE),
                            uarts=[{"name": "console", "peripheral": "sysbus.usart2"}],
                            serial=[{"port": "usart1", "publish": "a", "subscribe": ["b", "c"], "name": "n", "baud": 1000}])
    assert adapter.subscribed_topics == {"b", "c"}
    say = lambda topic, data, src="gps": SimpleNamespace(topic=topic, payload={"proto": "uart", "data": data, "src": src})      # noqa: E731
    told = []
    try:
        adapter.start({})
        for k in range(8):                                   # 5 characters of 10 bits at 1000 bit/s: 50 ms
            if k == 1:
                adapter.receive_events([say("b", "0102"), say("other", "EE"), say("b", "DD", "n"), say("c", "030405")])
            told.append(" ".join(str(e["payload"]) for e in adapter.step((k + 1) * 0.01, 0.01, {}).diagnostics["events"] if e["topic"] != "a"))
    finally:
        adapter.stop()
    assert "got" not in " ".join(told[:5]) and "got 01 02 03 04 05" in " ".join(told[5:]), told


def test_the_example_opens_in_the_lab_with_its_monitors():
    from embeddyn.mechatronics.gui.document import load_graph
    nodes = {n["id"]: n for n in load_graph(ROOT / "examples/mechatronics/serial-link.yaml")["nodes"]}
    assert nodes["bus_serial"]["protocol"] == "UART"
    assert nodes["left_console"]["settings"] == {} and nodes["left_console"]["ports"][0]["signal"] == "left.console"     # it has none in the file


def test_two_launched_boards_never_share_a_control_port():
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    boards = build_adapters(MechatronicProject.load(ROOT / "examples/mechatronics/serial-link.yaml"))
    ports = [adapter.port for adapter in boards.values()]
    assert len(ports) == 2 and len(set(ports)) == 2, ports
