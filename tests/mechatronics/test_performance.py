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
        "instructions": 6, "files": [str(EXAMPLES / "firmware/rc-servo-l476.elf")], "blocks": [[start, 3, 2]], "edges": [], "interrupts": [], "history": []}]}))
    return SimpleNamespace(id="abc123", status=status, meters={"mcu": meter})


def test_questions_of_the_page():
    page = performance.Performance(State(measured()))
    source = page.get("sources", {})["sources"][0]["id"]
    assert source == "run:abc123:mcu"
    heat, made = page.get("heat", {"source": source}), page.get("map", {"source": source})
    assert heat["cores"] == [{"name": "cpu", "machine": "l476", "model": "cortex-m4f"}] and heat["key"] == made["key"]
    assert heat["heat"][0][:2] == [0, 6]
    text = page.get("source", {"source": source, "file": made["functions"][0]["source"]})
    assert sum(n for _, n in text["heat"]) == 6
    for wrong in ({"source": "run:abc123:other"}, {"source": "run:gone:mcu"}, {"source": source, "core": "4"}):
        with pytest.raises(LookupError):
            page.get("heat", wrong)
    with pytest.raises(ValueError):
        page.do(source, "measure")


def test_a_run_that_is_not_measured_is_not_offered():
    page = performance.Performance(State(SimpleNamespace(id="x", status="done", meters={})))
    assert page.get("sources", {}) == {"sources": []}


def test_the_adapter_counts_only_when_asked():
    adapter = RenodeAdapter(launch=True, script="x.resc", machine="m", executable="renode")
    assert "CodeHeat" not in adapter.launch_command()[-1]
    adapter.measure_code()
    command = adapter.launch_command()[-1]
    assert command.index("include @") < command.index("CodeHeatStart") < command.index("CreateExternalControlServer")
    assert RenodeAdapter(launch=False, machine="m", executable="renode").measure_code() is None


def test_page_has_what_its_script_uses():
    html, script = (STATIC / "index.html").read_text(encoding="utf-8"), (STATIC / "performance.js").read_text(encoding="utf-8")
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
