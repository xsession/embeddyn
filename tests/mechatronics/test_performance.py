"""The Performance workspace's server side (gui/performance.py), its page, and a measured run."""
import json
import os
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from embeddyn.local import codeheat
from embeddyn.mechatronics.adapters.renode import RenodeAdapter
from embeddyn.mechatronics.gui import performance
from embeddyn.mechatronics.gui.document import load_graph
from embeddyn.mechatronics.gui.session import RunSession

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples/mechatronics"
needs_firmware = pytest.mark.skipif(not (EXAMPLES / "firmware/rc-servo-l476.elf").is_file(), reason="build it: make -C examples/mechatronics/firmware/rc-servo-l476")
STATIC = Path(performance.__file__).parent / "static"


class State:
    def __init__(self, *runs):
        self.lock, self._studio, self.sessions = threading.RLock(), None, {run.id: run for run in runs}

    def session(self, name):
        if name not in self.sessions:
            raise LookupError(name)
        return self.sessions[name]


def measured(status="done"):
    meter = codeheat.Meter()
    code = codeheat.code_map([str(EXAMPLES / "firmware/rc-servo-l476.elf")], "arm-m")
    start = code.functions[0]["address"]
    meter.path.write_text(json.dumps({"version": 1, "skipped": [], "cores": [{
        "machine": "l476", "name": "sysbus.cpu", "model": "cortex-m4f", "architecture": "arm-m", "mips": 100, "start_us": 0, "now_us": 1000,
        "instructions": 6, "files": [str(EXAMPLES / "firmware/rc-servo-l476.elf")], "blocks": [[start, 3, 2]], "edges": [], "interrupts": [], "history": [], "nodes": [[-1, 1, 0, 0, 0, 0, 0, 0, 0, 0], [0, 0, start, 6, 2, 9, 5, 5, 1, 6]], "loops": [], "task_variable": "", "tasks": [],
        "memory_state": "off", "memory": [], "devices": []}]}))
    meter.path.with_name(meter.path.name + ".time").write_text(json.dumps({"cores": [{"now_ns": 9, "moments_lost": False, "changes_lost": False, "moments": [[1, 1]], "changes": [[1, 0]]}]}))
    return SimpleNamespace(id="abc123", status=status, meters={"mcu": meter})


@needs_firmware
def test_questions_of_the_page():
    page = performance.Performance(State(measured()))
    source = page.get("sources", {})["sources"][0]["id"]
    assert source == "run:abc123:mcu"
    heat, made = page.get("heat", {"source": source}), page.get("map", {"source": source})
    assert heat["cores"] == [{"name": "cpu", "machine": "l476", "model": "cortex-m4f"}] and heat["key"] == made["key"]
    assert heat["heat"][0][:2] == [0, 6]
    text = page.get("source", {"source": source, "file": made["functions"][0]["source"]})
    assert sum(n for _, n in text["heat"]) == 6
    assert page.get("tree", {"source": source})["nodes"][1][3:6] == [made["functions"][0]["name"], 6, 6]
    assert page.get("timeline", {"source": source})["moments"] == [[1, 1]]
    assert page.get("timing", {"source": source})["rows"][0]["count"] == 2 and page.get("memory", {"source": source})["state"] == "off"
    assert "main.c" in page.get("history", {"source": source})["files"]
    assert page.get("export", {"source": source, "as": "folded"}) == {"name": "l476-cpu.folded", "text": f"main program;{made['functions'][0]['name']} 6\n"}
    for wrong in ({"source": "run:abc123:other"}, {"source": "run:gone:mcu"}, {"source": source, "core": "4"}):
        with pytest.raises(LookupError):
            page.get("heat", wrong)
    with pytest.raises(ValueError):
        page.do(source, "measure")


@needs_firmware
def test_a_kept_copy_stays_as_it_was():
    run = measured("running")
    page = performance.Performance(State(run))
    source = "run:abc123:mcu"
    kept = page.do(source, "keep")["source"]
    assert [s["id"] for s in page.get("sources", {})["sources"]] == [source, kept]
    data = json.loads(run.meters["mcu"].path.read_text())
    data["cores"][0]["blocks"][0][2], data["cores"][0]["instructions"] = 20, 60
    run.meters["mcu"].path.write_text(json.dumps(data))
    os.utime(run.meters["mcu"].path, (1, 1))
    assert (page.get("heat", {"source": source})["instructions"], page.get("heat", {"source": kept})["instructions"]) == (60, 6)
    for what in ("clear", "memory", "stop"):
        with pytest.raises(ValueError):
            page.do(kept, what)


def test_what_is_wrong_with_a_real_chip_is_told(tmp_path, monkeypatch):
    page = performance.Performance(State())
    text = tmp_path / "a.txt"
    text.write_text("no firmware")
    for more, words in (({"port": 0, "serial": ""}, "probe"), ({"port": 70000}, "port"), ({"port": "6666"}, "port"), ({"config": str(tmp_path / "gone.cfg")}, "no file"), ({"serial": "1; exec x"}, "probe"),
                        ({"port": 9}, "OpenOCD|refused|port"), ({"port": 9, "firmware": str(tmp_path / "gone.elf")}, "no file"), ({"port": 9, "firmware": str(text)}, "ELF")):
        with pytest.raises(ValueError, match=words):
            page.do("", "connect", more)
    monkeypatch.setattr("embeddyn.mechatronics.stm32debug.openocd", lambda: "")
    text.with_suffix(".cfg").write_text("")
    with pytest.raises(ValueError, match="OpenOCD was not found"):
        page.do("", "connect", {"config": str(text.with_suffix(".cfg"))})
    assert page.get("sources", {}) == {"sources": []}
    page.close()


def test_a_run_that_is_not_measured_is_not_offered():
    page = performance.Performance(State(SimpleNamespace(id="x", status="done", meters={})))
    assert page.get("sources", {}) == {"sources": []}


def test_the_adapter_counts_only_when_asked():
    adapter = RenodeAdapter(launch=True, script="x.resc", machine="m", executable="renode")
    assert "CodeHeat" not in adapter.launch_command()[-1]
    adapter.measure_code()
    command = adapter.launch_command()[-1]
    assert "CodeHeatMemory" not in command
    adapter.measure_code(memory=True)
    assert "CodeHeatMemory" in adapter.launch_command()[-1]
    assert command.index("include @") < command.index("CodeHeatStart") < command.index("CreateExternalControlServer")
    assert RenodeAdapter(launch=False, machine="m", executable="renode").measure_code() is None


def test_page_has_what_its_script_uses():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    script = "".join((STATIC / name).read_text(encoding="utf-8") for name in ("performance.js", "performance-views.js"))
    for name in set(re.findall(r"\$\('([\w-]+)'\)", script)):
        assert f'id="{name}"' in html, name
    assert 'data-ws="performance"' in html and "'performance'" in (STATIC / "studio.js").read_text(encoding="utf-8")


@pytest.mark.skipif(not os.environ.get("RENODE_BIN"), reason="RENODE_BIN needed")
def test_a_measured_run_keeps_its_counts():
    session = RunSession(load_graph(EXAMPLES / "rc-servo-l476.yaml"), duration=0.1, measure=True).start()
    session.join(120)
    assert session.status == "done", session.error
    page = performance.Performance(State(session))
    heat = page.get("heat", {"source": page.get("sources", {})["sources"][0]["id"]})
    assert heat["seconds"] == pytest.approx(0.1, abs=0.01)         # to the end of the run, not to the last half second
    assert sum(row[1] for row in heat["heat"]) == heat["instructions"] > 60_000
