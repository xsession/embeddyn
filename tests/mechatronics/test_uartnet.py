"""uartnet: many emulated MCUs on one UART line, one firmware, a monitor of the line."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics import devboards, uartnet
from embeddyn.mechatronics.comms import analyzer

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "examples" / "mechatronics" / "firmware" / "mspm0c1104-uartnet"


def frame(dst: int, src: int, cmd: int, payload: bytes = b"") -> bytes:
    body = bytes([dst, src, len(payload) + 1, cmd]) + payload
    return bytes([uartnet.SOF]) + body + bytes([uartnet.crc8(body)])


@pytest.fixture
def spec(tmp_path):
    path = tmp_path / "net.yaml"
    (tmp_path / "fw.elf").write_bytes(b"\x7fELF")
    path.write_text(yaml.safe_dump({"name": "bus", "board": "lp_mspm0c1104", "nodes": 12, "firmware": "fw.elf",
                                    "node_id": {"address": 0x3FF8, "width": 4, "count": True},
                                    "line": {"bit_flip_rate": 1e-5}, "quantum": 0.0001}))
    return uartnet.load_spec(path)


def test_example_network_is_124_nodes_of_one_firmware():
    s = uartnet.load_spec(APP / "uartnet.yaml")
    assert len(s.nodes) == 124 and s.nodes[0].name == "node001" and s.nodes[-1].id == 124
    assert s.firmware == APP / "build" / "lp_mspm0c1104.elf" and s.board.id == "lp_mspm0c1104"
    assert s.quantum * 4 > s.char_seconds > 86e-6          # at 115200 8N1, a character is 86.8 us


def test_script_puts_every_node_on_one_hub(spec, tmp_path):
    text = uartnet.network_script(spec, tmp_path / "bus.tap")
    assert text.count('mach create "node') == 12 and text.count("connector Connect sysbus.uart0 net") == 12
    assert f"$bin=@{(tmp_path / 'fw.elf').resolve().as_posix()}" in text and text.count("sysbus LoadELF $bin") == 12
    assert "sysbus WriteDoubleWord 0x3FF8 0xC0001" in text and "sysbus WriteDoubleWord 0x3FF8 0xC000C" in text
    assert 'emulation CreateUARTHub "net"' in text and "net BitFlipRate 1e-05" in text
    assert text.rstrip().endswith(f"include @{(tmp_path / 'bus.py').resolve().as_posix()}")
    assert "DataTransmitted += _tx" in (tmp_path / "bus.py").read_text()


def test_spec_errors(tmp_path):
    path = tmp_path / "n.yaml"
    for raw, message in [({"board": "lp_mspm0c1104", "nodes": 300}, "1..254"),
                         ({"board": "lp_mspm0c1104", "line": {"noise": 1}}, "unknown noise"),
                         ({"board": "lp_mspm0c1104", "nodes": [{"name": "a", "id": 1}, {"name": "a", "id": 2}]}, "unique"),
                         ({"board": "lp_mspm0c1104", "uart": "sysbus.uart0; quit"}, "plain")]:
        path.write_text(yaml.safe_dump(raw))
        with pytest.raises(ValueError, match=message):
            uartnet.load_spec(path)


def test_a_long_quantum_warns(tmp_path):
    path = tmp_path / "n.yaml"
    path.write_text(yaml.safe_dump({"board": "lp_mspm0c1104", "quantum": 0.001}))
    assert "out of order" in uartnet.load_spec(path).warnings[0]
    path.write_text(yaml.safe_dump({"board": "lp_mspm0c1104"}))
    assert uartnet.load_spec(path).warnings == []


def test_frames_from_the_tap(tmp_path, spec):
    tap = tmp_path / "t.tap"
    poll, status = frame(5, 1, 0x01, b"\x07"), frame(1, 5, 0x81, bytes([7, 2, 3, 0, 9, 0, 0]))
    bad = bytearray(frame(1, 6, 0x81, bytes(7)))
    bad[-1] ^= 0xFF
    lines = [f"{100 + 87 * i} node001 {b}" for i, b in enumerate(poll)]
    lines += [f"{900 + 87 * i} node005 {b}" for i, b in enumerate(status)]
    lines += [f"{3000 + 87 * i} node006 {b}" for i, b in enumerate(bad)]
    text = "\n".join(lines) + "\n"
    tap.write_text(text[:57])                                # a partial last line waits for the rest
    reader, assembler = uartnet.TapReader(tap), uartnet.FrameAssembler("uartnet", spec.char_seconds)
    frames = assembler.feed(reader.read())
    tap.write_text(text)
    frames += assembler.feed(reader.read())
    assert [(f.node, f.cmd, f.ok) for f in frames] == [("node001", 1, True), ("node005", 0x81, True), ("node006", 0x81, False)]
    assert uartnet.describe(frames[1]) == "STATUS seq 7 v2 polls 3 frames 9 crc_errors 0"
    stats = uartnet.NetworkStats(spec)
    stats.add(frames)
    assert stats.versions == {"node005": 2} and stats.bad == {"node006": 1}
    assert "nodes heard 3/12" in stats.line(0.003)
    event = uartnet.frame_event(spec, frames[0], origin=0.0)
    assert event["topic"] == "net" and event["payload"]["src"] == "node001" and event["payload"]["peer"] == "node005"
    assert "errors" in uartnet.frame_event(spec, frames[2])["payload"]


def test_garbage_and_gap_mode():
    a = uartnet.FrameAssembler("uartnet")
    frames = a.feed([(0.0, "n", 0x00), (0.1, "n", 0x55)] + [(0.2, "n", b) for b in frame(2, 1, 1, b"\x01")])
    assert [f.ok for f in frames] == [False, False, True] and frames[1].data == b"\x55"
    g = uartnet.FrameAssembler("gap", char_seconds=1e-4, gap_chars=3)
    assert g.feed([(0.0, "a", 1), (0.0001, "a", 2), (0.01, "a", 3)])[0].data == b"\x01\x02"
    assert g.flush(0.02)[0].data == b"\x03"


def test_analyzer_decodes_the_network_protocol():
    data = frame(0xFF, 1, 0x02, bytes([3, 0, 123, 0, 2, 1, 0]))
    event = {"time_seconds": 0.5, "topic": "net",
             "payload": {"proto": "uart", "data": data.hex(), "baud": 115200, "src": "node001", "peer": "all"}}
    row = analyzer.decode_event(event, {"uart": {"protocol": "uartnet"}}, {})
    assert row["type"] == "SUMMARY" and row["source"] == "node001" and row["target"] == "all" and row["ok"]
    assert row["summary"] == "SUMMARY round 3 answered 123 missing 0 v2 retries 1 master_crc_errors 0"


def test_deploy_commands_reload_every_node(spec, tmp_path):
    commands = uartnet.deploy_commands(spec, tmp_path / "fw.elf")
    assert commands[0] == "pause" and commands[-1] == "start"
    assert commands.count("machine Reset") == 12 and commands.count("sysbus LoadELF $bin") == 12
    assert commands[commands.index('mach set "node003"') + 3] == "sysbus WriteDoubleWord 0x3FF8 0xC0003"


def test_deploy_without_a_running_network_only_builds(spec, capsys):
    spec.build = "echo built > built.txt"
    assert uartnet.deploy(spec) == {"deployed": 0}
    assert (spec.folder / "built.txt").read_text().strip() == "built"
    assert "no running network" in capsys.readouterr().out


def test_lab_adapter_runs_the_network(spec):
    from embeddyn.mechatronics.adapters.renode import RenodeAdapter
    adapter = RenodeAdapter(launch=True, network=str(spec.path), executable="renode", port=1234)
    assert adapter.machine == "node001"
    command = adapter.launch_command()
    script = Path(adapter.script)
    assert script.name == "bus-lab.resc" and f"include @{script}" in command[-1] and "$bin=" not in command[-1]
    assert script.read_text().count("mach create") == 12
    assert adapter.capabilities()["buses"]


def test_lab_project_of_the_example_checks():
    from embeddyn.mechatronics.integration import validate_integrations
    from embeddyn.mechatronics.model import MechatronicProject
    report = validate_integrations(MechatronicProject.load(APP / "lab.yaml"))
    line = next(c for c in report["checks"] if c["name"] == "line")
    assert not line["errors"], line


@pytest.mark.skipif(not devboards.renode_executable() or not (APP / "build" / "lp_mspm0c1104.elf").is_file(),
                    reason="needs Renode and the built mspm0c1104-uartnet firmware")
def test_eight_nodes_talk_on_the_line(tmp_path):
    """The example firmware on 8 nodes: every slave answers the master's polls, with no bad frame."""
    if os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("EMBEDDYN_SKIP_RENODE")
    raw = yaml.safe_load((APP / "uartnet.yaml").read_text())
    raw.update(name="t8", nodes=8, firmware=str(APP / "build" / "lp_mspm0c1104.elf"), build=None)
    path = tmp_path / "t8.yaml"
    path.write_text(yaml.safe_dump(raw))
    log = tmp_path / "frames.jsonl"
    stats = uartnet.run(uartnet.load_spec(path), seconds=0.3, log=log, quiet=True)
    assert len(stats.frames) == 8 and not stats.bad, stats.table()
    rows = [json.loads(line) for line in log.read_text().splitlines()]
    summaries = [r["text"] for r in rows if r["text"].startswith("SUMMARY")]
    assert summaries and all("answered 7 missing 0" in s for s in summaries), summaries
