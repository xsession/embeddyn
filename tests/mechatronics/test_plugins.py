"""Plugins (embeddyn/plugins.py): found, off until switched on, and everything they can add."""
import json
import math
import os
import shutil
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from embeddyn import plugins
from embeddyn.agents.workbench import Workbench
from embeddyn.mechatronics import drc, libraries
from embeddyn.mechatronics.gui.parts import part_library
from embeddyn.mechatronics.gui.session import RunSession


@pytest.fixture(autouse=True)
def own_data(tmp_path, monkeypatch):
    for name in ("LOCAL_DATA_DIR", "PARTS_DIR", "RUNS_DIR"):
        monkeypatch.setenv(f"EMBEDDYN_{name}", str(tmp_path / name.lower()))
    for name in ("EMBEDDYN_PLUGINS", "EMBEDDYN_LIBRARIES", "EMBEDDYN_NO_PLUGINS"):
        monkeypatch.delenv(name, raising=False)
    plugins.reload()
    yield
    monkeypatch.undo()
    monkeypatch.setenv("EMBEDDYN_NO_PLUGINS", "1")
    plugins.reload()
    monkeypatch.undo()
    plugins._active = None


def write(folder: Path, code: str = "", manifest: str = "", **files: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / plugins.MANIFEST).write_text(f"id: {folder.name}\nname: Test {folder.name}\n{manifest}")
    if code:
        (folder / "plugin.py").write_text(code)
    for name, text in files.items():
        (folder / f"{name}.py").write_text(text)
    return folder




def run_of(graph):
    session = RunSession(graph)
    session.start().join(60)
    assert session.status == "done", session.log
    return session


def meter_project(tmp_path, volts=12.0, amperes=2.0):
    from embeddyn.mechatronics.gui.document import load_graph
    file = tmp_path / "p.yaml"
    file.write_text(f"""name: p
duration_seconds: 2.0
step_seconds: 0.01
signals:
  supply.voltage: {{domain: electrical, unit: V, initial: {volts}}}
  supply.current: {{domain: electrical, unit: A, initial: {amperes}}}
  meter.power: {{domain: electrical, unit: W, initial: 0.0}}
  meter.energy: {{domain: electrical, unit: J, initial: 0.0}}
instances:
  meter:
    domain: electrical
    model: embeddyn_plugin_energy.parts:PowerMeter
    options: {{backend: python, inputs: {{voltage: supply.voltage, current: supply.current}}, outputs: {{power: meter.power, energy: meter.energy}}}}
""")
    return load_graph(file)


def test_nothing_of_a_plugin_runs_until_it_is_switched_on(tmp_path):
    mark = tmp_path / "ran"
    folder = write(tmp_path / "quiet", f"open({str(mark)!r}, 'a').write('x')\ndef setup(plugin): pass\n")
    one = plugins.add(folder)
    assert not one.on and plugins.active() == [] and "quiet" in [p["id"] for p in plugins.listing()]
    part_library(), drc.describe(), Workbench().tools()
    assert not mark.exists()
    assert plugins.switch("quiet", True).on and mark.read_text() == "x"
    assert not plugins.switch("quiet", False).on
    plugins.reload()
    assert mark.read_text() == "x" and [p for p in sys.modules if p.startswith("embeddyn_plugin_")] == []
    plugins.forget("quiet")
    assert folder.is_dir() and "quiet" not in [p["id"] for p in plugins.listing()]


def test_the_example_adds_up_the_energy_of_a_run(tmp_path):
    with pytest.raises(ValueError, match="switched off"):
        from embeddyn.mechatronics.adapters.python_model import load_plant_class
        load_plant_class("embeddyn_plugin_energy.parts:PowerMeter")
    plugins.switch("energy", True)
    part = next(p for p in part_library() if p["id"] == "energy_powermeter")
    assert part["category"] == "Energy" and {p["name"]: p["unit"] for p in part["ports"]} == {"voltage": "V", "current": "A", "power": "W", "energy": "J", "charge": "C"}
    session = run_of(meter_project(tmp_path))
    # 12 V, 2 A for 2 s: 48 J. The first sample is taken before the meter has measured, so the sum lacks at most one step.
    assert session.metrics["energy.meter.power"] == pytest.approx(48, abs=0.25)
    assert session.rows[-1][1 + session.names.index("meter.energy")] == pytest.approx(48, abs=0.25)


def test_a_project_whose_plugin_is_missing_says_which(tmp_path):
    graph = meter_project(tmp_path)
    session = RunSession(graph)
    session.start().join(60)
    assert session.status == "error" and "needs the plugin energy" in session.error


def test_rules_tools_skills_and_settings_come_and_go(tmp_path):
    graph = {"name": "g", "nodes": [], "wires": [], "signals": {"motor.power": {"unit": "Nm"}}, "root": str(tmp_path),
             "extra": {"metadata": {"drc": {"rules": {"plugin.energy.unit": "error"}}}}}
    assert not any(f["rule"].startswith("plugin.") for f in drc.run(graph)["findings"])        # a setting of a plugin that is off does no harm
    assert drc.clean({"rules": {"plugin.energy.unit": "error"}})["rules"] == {"plugin.energy.unit": "error"}
    plugins.switch("energy", True)
    found = [f for f in drc.run(graph)["findings"] if f["rule"] == "plugin.energy.unit"]
    assert len(found) == 1 and found[0]["severity"] == "error" and found[0]["group"] == "Energy"
    bench = Workbench()
    assert "energy_of_run" in bench.tools() and "energy-budget" in bench.call("skill", {})["skills"]
    assert bench.call("energy_of_run", {})["error"] == "there is no run yet"
    assert plugins.find("energy").setting("battery_wh") == 10
    plugins.save_settings("energy", {"battery_wh": "20"})
    assert plugins.find("energy").setting("battery_wh") == 20
    for wrong in ({"battery_wh": "many"}, {"other": 1}, {"battery_wh": "inf"}):
        with pytest.raises(plugins.PluginError):
            plugins.save_settings("energy", wrong)
    plugins.switch("energy", False)
    assert "energy_of_run" not in Workbench().tools() and "plugin.energy.unit" not in drc.RULES
    assert "energy_powermeter" not in {p["id"] for p in part_library()}


@pytest.mark.parametrize("code, says", [
    ("def setup(plugin): raise RuntimeError('no licence')", "RuntimeError: no licence"), ("def setup(:", "SyntaxError"), ("import sys; sys.exit(3)", "SystemExit"),
    ("x = 1", "no function setup"), ("def setup(plugin): plugin.part('nothing', 'Part')", "file:Class")])
def test_a_broken_plugin_takes_nothing_along(tmp_path, code, says):
    plugins.switch("energy", True)
    plugins.add(write(tmp_path / "broken", code))
    one = plugins.switch("broken", True)
    assert says in one.problem and one.on
    assert [p.id for p in plugins.working()] == ["energy"] and "energy_powermeter" in {p["id"] for p in part_library()}


def test_a_manifest_is_checked(tmp_path):
    for text, says in (("id: Bad-Id", "lower case"), ("id: ok\napi: 9", "version 9"), ("id: ok\nextra: 1", "unknown: extra"), ("- a", "a mapping"), ("id: [", "embeddyn-plugin.yaml"),
                       ("id: ok\ncode: ../x.py", "not in the plugin"), ("id: ok\nworkspace: {page: ../../x.html}", "not in the plugin"),
                       ("id: ok\nsettings: [{key: a, kind: colour}]", "a setting has"), ("id: ok\nsettings: [{key: a, kind: number, default: x}]", "not a number")):
        (tmp_path / plugins.MANIFEST).write_text(text)
        with pytest.raises(plugins.PluginError, match=says):
            plugins.read(tmp_path)
    needs = write(tmp_path / "needs", "def setup(plugin): pass", "packages: [surely_not_there]\n")
    plugins.add(needs)
    assert "surely_not_there" in plugins.switch("needs", True).problem
    with pytest.raises(plugins.PluginError, match="has the id needs already"):
        other = write(tmp_path / "x" / "needs")
        plugins.add(other)


def wheel(folder: Path, name: str, module: str) -> None:
    """The smallest package that pip takes."""
    import zipfile
    folder.mkdir(exist_ok=True)
    info = f"{name}-1.0.dist-info"
    with zipfile.ZipFile(folder / f"{name}-1.0-py3-none-any.whl", "w") as file:
        for path, text in ((f"{module}.py", "SPEED = 7\n"), (f"{info}/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n"),
                           (f"{info}/WHEEL", "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n"), (f"{info}/RECORD", "")):
            file.writestr(path, text)


def test_packages_of_a_plugin_are_installed(tmp_path, monkeypatch):
    """Offline: pip gets the package from a folder and puts it into another one, not into the Python that runs the tests."""
    wheel(tmp_path / "index", "embeddyn_test_speeds", "speeds_of_a_test")
    target = tmp_path / "target"
    target.mkdir()
    for key, value in {"PIP_NO_INDEX": "1", "PIP_FIND_LINKS": str(tmp_path / "index"), "PIP_TARGET": str(target), "PIP_NO_CACHE_DIR": "1"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.syspath_prepend(str(target))
    plugins.add(write(tmp_path / "fast", "from speeds_of_a_test import SPEED\ndef setup(plugin): plugin.command('speed')(lambda: SPEED)",
                      "packages: [json, {speeds_of_a_test: 'embeddyn-test-speeds>=1.0,<2'}]\n"))
    one = plugins.switch("fast", True)
    assert one.missing() == ["embeddyn-test-speeds>=1.0,<2"] and "embeddyn-test-speeds" in one.problem
    said = []
    one = plugins.install("fast", said.append)
    assert not one.problem and not one.missing() and "speed" in one.commands and any("install the Python packages" in s for s in said)
    assert plugins.install("fast").path == one.path                       # nothing left to do
    plugins.add(write(tmp_path / "lost", "def setup(plugin): pass", "packages: [surely_not_there]\n"))
    with pytest.raises(plugins.PluginError, match="surely_not_there"):
        plugins.install("lost")


@pytest.mark.parametrize("row", ["--index-url=http://x", "{cv2: '-r file.txt'}", "{cv2: 'git+https://x.org/y'}", "{cv2: 'x @ https://x.org/y.whl'}", "{cv2: ../x.whl}", "a b", "{a: 'x; echo'}"])
def test_packages_are_names_only(tmp_path, row):
    with pytest.raises(plugins.PluginError, match="packages has the name"):
        plugins.read(write(tmp_path / "bad", "", f"packages: [{row}]\n"))


def test_boards_and_parts_of_a_plugin_are_used_but_not_written(tmp_path):
    pytest.importorskip("mujoco")
    from embeddyn.mechatronics.gui import machines, partkinds
    folder = write(tmp_path / "kit")
    start = next(s["doc"] for s in machines.starts()["mechanism"] if s["name"] == "My mechanism")
    partkinds.save({**start, "id": "kit_arm", "name": "Kit arm"}, folder / "parts")
    plugins.add(folder)
    assert "made_kit_arm" not in {p["id"] for p in part_library()}
    plugins.switch("kit", True)
    part = next(p for p in part_library() if p["id"] == "made_kit_arm")
    assert part["category"] == "Test kit"
    assert [x.id for x in libraries.libraries()] == ["plugin-kit"] and libraries.libraries(plugins=False) == []
    with pytest.raises(libraries.LibraryError, match="is a plugin"):
        libraries.find("plugin-kit")


def test_a_new_plugin_works_as_it_is(tmp_path):
    made = plugins.new(tmp_path / "mine", 'My "first" <plugin> 2')
    assert made.id == "my_first_plugin_2" and not made.on
    assert plugins.check(made.path) == []
    on = plugins.switch(made.id, True)
    assert not on.problem and on.as_dict()["has"][:4] == ["1 part", "1 check", "1 AI tool", "1 command"]
    assert plugins.answer("GET", f"{made.id}/status", {}) == {"limit": 1.0, "samples": 0}
    assert drc.run({"nodes": [], "wires": [], "signals": {}, "extra": {}})["findings"][0]["rule"] == f"plugin.{made.id}.empty"
    with pytest.raises(plugins.PluginError, match="not empty"):
        plugins.new(made.path)
    # changed code is used after loading again
    (made.path / "plugin.py").write_text("def setup(plugin):\n    plugin.get('status')(lambda query: {'new': True})\n")
    plugins.reload()
    assert plugins.answer("GET", f"{made.id}/status", {}) == {"new": True}


def test_check_finds_what_is_wrong(tmp_path):
    folder = write(tmp_path / "bad", "def setup(plugin):\n    plugin.part('parts:Gone', 'Gone')\n", parts="x = 1\n")
    (folder / "skills" / "s").mkdir(parents=True)
    (folder / "skills" / "s" / "SKILL.md").write_text("no head")
    wrong = plugins.check(folder)
    assert len(wrong) == 2 and "Gone" in wrong[0] and "SKILL.md" in wrong[1]
    assert plugins.check(Path(plugins._examples()[0])) == []


@pytest.mark.skipif(shutil.which("git") is None, reason="needs Git")
def test_from_git_and_from_the_environment(tmp_path, monkeypatch):
    source = write(tmp_path / "source" / "shared", "def setup(plugin): pass\n", "version: 1\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-C", str(source)]
    for words in (["init", "-q"], ["add", "."], ["commit", "-qm", "one"]):
        subprocess.run([*git, *words], check=True)
    one = plugins.clone(str(source))
    assert one.path == plugins.data_dir() / "plugins" / "shared" and not one.on
    (source / plugins.MANIFEST).write_text("id: shared\nversion: 2\n")
    subprocess.run([*git, "commit", "-qam", "two"], check=True)
    assert "version 2" in plugins.update("shared")
    plugins.forget("shared")
    monkeypatch.setenv("EMBEDDYN_PLUGINS", str(source))
    plugins.reload()
    assert [(p.id, p.on, p.source) for p in plugins.active()] == [("shared", True, "environment")]
    with pytest.raises(plugins.PluginError, match="EMBEDDYN_PLUGINS"):
        plugins.switch("shared", False)
    with pytest.raises(plugins.PluginError, match="not a repository"):
        plugins.clone("--upload-pack=x")


def test_an_installed_package_is_found(tmp_path, monkeypatch):
    package = write(tmp_path / "site" / "acme_rig", "def setup(plugin): pass\n")
    (package / "__init__.py").write_text("raise RuntimeError('finding it must not run it')\n")
    info = tmp_path / "site" / "acme_rig-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: acme-rig\nVersion: 1.0\n")
    (info / "entry_points.txt").write_text("[embeddyn.plugins]\nacme = acme_rig\n")
    monkeypatch.syspath_prepend(str(tmp_path / "site"))
    one = plugins.find("acme_rig")
    assert one.source == "package" and not one.on
    assert not plugins.switch("acme_rig", True).problem
    with pytest.raises(plugins.PluginError, match="pip uninstall"):
        plugins.forget("acme_rig")


def test_the_lab_serves_plugins(tmp_path):
    from embeddyn.mechatronics.gui.server import serve
    server = serve(None, "127.0.0.1", 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"

    def ask(path, body=None, headers=None):
        request = urllib.request.Request(base + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                return answer.status, answer.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()
    try:
        assert b'data-ws="plugin-energy"' not in ask("/")[1] and ask("/plugin/energy/index.html")[0] == 404 and ask("/api/plugin/energy/summary")[0] == 404
        assert ask("/api/plugins", {"do": "on", "plugin": "energy"}, {"Origin": "http://elsewhere.example"})[0] == 403
        code, answer = ask("/api/plugins", {"do": "on", "plugin": "energy"})
        assert code == 200 and "energy_powermeter" in {p["id"] for p in json.loads(answer)["parts"]}
        page = ask("/")[1].decode()
        assert page.index('data-ws="logs"') < page.index('data-ws="plugin-energy"') < page.index('data-ws="settings"') and 'id="ws-plugin-energy"' in page
        assert ask("/plugin/energy/index.html")[0] == 200
        for path in ("/plugin/energy/../plugin.py", "/plugin/energy/%2e%2e/plugin.py", "/plugin/energy//etc/passwd", "/plugin/energy/", "/plugin/nobody/index.html"):
            assert ask(path)[0] == 404, path
        assert json.loads(ask("/api/plugin/energy/summary")[1])["run"] is None
        assert ask("/api/plugin/energy/summary", {})[0] == 404                # it is a GET
        state = server.lab_state
        session = RunSession(meter_project(tmp_path))
        state.new_session(session)
        session.join(60)
        rows = json.loads(ask("/api/plugin/energy/summary")[1])["rows"]
        assert rows[0]["signal"] == "meter.power" and rows[0]["peak_w"] == 24 and rows[0]["battery_hours"] == pytest.approx(10 / rows[0]["average_w"])
        assert ask("/api/plugins", {"do": "remove", "plugin": "energy"})[0] == 400
    finally:
        server.shutdown()
        server.server_close()


def test_the_command_line(tmp_path):
    def call(*words):
        return subprocess.run([sys.executable, "-m", "embeddyn", *words], capture_output=True, text=True, env=dict(os.environ), timeout=100)
    assert "energy" in call("plugin", "list").stdout
    assert call("energy", "report").returncode == 2                           # off: there is no such command
    assert call("plugin", "on", "energy").returncode == 0
    done = call("energy", "report")
    assert done.returncode == 1 and "there is no run yet" in done.stderr
    write(tmp_path / "broken", "raise ValueError('x')")
    assert call("plugin", "add", str(tmp_path / "broken"), "--on").returncode == 0
    assert "Energy" in call("plugin", "list").stdout and call("energy", "--help").returncode == 0
    assert call("plugin", "remove", "broken").returncode == 0


# -- simulators (adapters/engine.py) -----------------------------------------------------------------------------------
PROGRAM = Path(__file__).parents[2] / "examples" / "mechatronics" / "plugins" / "program"


def program(folder, command, takes="power [W]", gives="temperature [degC]", until=1.0, **more):
    """A project in `folder` with one program."""
    from embeddyn.mechatronics.gui.document import graph_from_raw
    names = [[w.split()[0] for w in text.split(",")] for text in (takes, gives)]
    return graph_from_raw({"name": "p", "duration_seconds": until, "step_seconds": 0.1,
                           "signals": {**{f"in.{n}": {"domain": "electrical", "initial": 10.0} for n in names[0]}, **{f"out.{n}": {"domain": "thermal"} for n in names[1]}},
                           "instances": {"it": {"domain": "thermal", "model": "embeddyn_plugin_program.engine:Program", "options": {
                               "backend": "python", "parameters": {"command": command, "takes": takes, "gives": gives},
                               "inputs": {n: f"in.{n}" for n in names[0]}, "outputs": {n: f"out.{n}" for n in names[1]}, **more}}}}, folder)


def ended(graph):
    session = RunSession(graph)
    session.start().join(60)
    return session


def test_a_program_of_its_own_simulates_a_cooling_fin():
    from embeddyn.mechatronics.gui.document import load_graph
    plugins.switch("program", True)
    assert plugins.find("program").as_dict()["has"] == ["1 simulator"]
    graph = load_graph(PROGRAM / "demo" / "fin.yaml")
    assert [(p["name"], p["direction"], p["unit"]) for p in graph["nodes"][0]["ports"]] == [("power", "in", "W"), ("hot_end", "out", "degC"), ("cold_end", "out", "degC")]
    session = run_of(graph)
    hot, cold = (session.rows[-1][1 + session.names.index(f"fin.{end}")] for end in ("hot_end", "cold_end"))
    # a fin with an insulated tip: P / (sqrt(h p k A) tanh(m L)) at the hot end, 1 / cosh(m L) of it at the cold one
    h, p, k, a, length = 200, 0.024, 205, 2e-5, 0.06
    m = (h * p / (k * a)) ** 0.5
    rise = 10 / ((h * p * k * a) ** 0.5 * math.tanh(m * length))
    assert hot - 25 == pytest.approx(rise, rel=0.02) and cold - 25 == pytest.approx(rise / math.cosh(m * length), rel=0.02)


@pytest.mark.skipif(not shutil.which("cc"), reason="no C compiler")
def test_a_program_in_c(tmp_path):
    plugins.switch("program", True)
    subprocess.run(["cc", str(PROGRAM / "demo" / "lag.c"), "-o", str(tmp_path / "lag"), "-lm"], check=True)
    session = run_of(program(tmp_path, "lag", "x", "y"))
    assert session.rows[-1][1 + session.names.index("out.y")] == pytest.approx(10 * (1 - math.exp(-session.rows[-1][0] / 0.5)), rel=1e-9)


@pytest.mark.parametrize("code, says", [
    ("raise SystemExit('no licence')", "no licence"), ("input(); print('hello', flush=True)", 'answered "hello"'), ("input(); print('1 2', flush=True)", "1 numbers are expected"),
    ("input(); print('nan', flush=True); input(); print('nan', flush=True); input()", "temperature is nan"), ("import time; time.sleep(30)", "no answer"), (None, "does not start"), ("", "no command")])
def test_a_program_that_goes_wrong_is_named_and_ended(tmp_path, code, says):
    plugins.switch("program", True)
    plugins.save_settings("program", {"patience": 1})
    (tmp_path / "bad.py").write_text(code or "")
    session = ended(program(tmp_path, "" if code == "" else "not_there_at_all" if code is None else f'"{sys.executable}" bad.py'))
    assert session.status == "error" and says in session.error, session.error
    if not shutil.which("pgrep"):
        return
    left = subprocess.run(["pgrep", "-f", f"{sys.executable} bad.py"], capture_output=True, text=True).stdout.split()
    assert [p for p in left if os.path.realpath(f"/proc/{p}/cwd") == str(tmp_path)] == []


ENGINE = """from embeddyn.mechatronics.adapters.engine import Engine
import os
import shutil
class Count(Engine):
    outputs = ("steps", "process")
    own_process = OWN
    @classmethod
    def port_names(cls, settings):
        return (), (*cls.outputs, *(cls.folder / settings.get("file", "")).read_text().split())      # pins from a file of the project
    def __init__(self, file: str = ""):
        self.n = 0
    def start(self, values):
        if (self.folder / "fail").exists(): raise ValueError("no start")
    def step(self, now, until, values):
        self.n += 1
        return {"steps": self.n, "process": os.getpid(), "more": until}
    def stop(self):
        with open(self.folder / "stopped", "a") as f: f.write("x")
    def save(self): return self.n
    def load(self, value): self.n = value
"""


@pytest.mark.parametrize("own", [False, True])
def test_a_simulator_with_pins_from_a_file_in_its_own_process(tmp_path, own):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.gui.document import graph_from_raw, project_from_graph
    from embeddyn.mechatronics.integration import validate_integrations
    folder = write(tmp_path / "counter", "def setup(plugin): plugin.backend('count:Count', 'Counter')\n", count=ENGINE.replace("OWN", str(own)))
    plugins.add(folder)
    assert not plugins.switch("counter", True).problem
    home = tmp_path / "home"
    home.mkdir()
    (home / "pins.txt").write_text("more")
    outputs = {"steps": "o.steps", "process": "o.process", "more": "o.more"}
    graph = graph_from_raw({"name": "p", "duration_seconds": 0.5, "step_seconds": 0.1, "signals": {s: {"domain": "thermal"} for s in outputs.values()}, "instances": {
        "it": {"domain": "thermal", "model": "embeddyn_plugin_counter.count:Count", "options": {"backend": "python", "parameters": {"file": "pins.txt"}, "outputs": outputs}}}}, home)
    assert [p["name"] for p in graph["nodes"][0]["ports"]] == ["steps", "process", "more"]
    assert validate_integrations(project_from_graph(graph))["valid"]
    session = run_of(graph)
    last = dict(zip(session.names, session.rows[-1][1:]))
    assert last["o.steps"] >= 5 and (last["o.process"] == os.getpid()) is not own and (home / "stopped").read_text() == "x"
    for isolate in (False, True):                          # a checkpoint goes on where it was, also in another process
        one = build_adapters(project_from_graph(graph), isolate=isolate)["it"]
        assert one.capabilities()["checkpoint"]
        one.start({})
        one.step(0.1, 0.1, {})
        kept = one.checkpoint()
        one.step(0.2, 0.1, {})
        one.restore(kept)
        assert one.step(0.2, 0.1, {}).outputs["o.steps"] == 2
        one.stop()
    (home / "fail").write_text("")
    session = ended(graph)
    assert session.status == "error" and "no start" in session.error


def test_pins_follow_the_settings():
    from embeddyn.mechatronics.adapters.engine import pins
    plugins.switch("program", True)
    model = "embeddyn_plugin_program.engine:Program"
    assert pins(model, {}, Path(".")) == {"inputs": {"power": "W"}, "outputs": {"temperature": "degC"}}
    assert pins(model, {"takes": "a, b [V]", "gives": "c [1/min]"}, Path(".")) == {"inputs": {"a": "", "b": "V"}, "outputs": {"c": "1/min"}}
    assert pins("embeddyn.mechatronics.plants:ThermalRC", {}, Path(".")) is None
    with pytest.raises(ValueError, match="there twice"):
        pins(model, {"gives": "a, a"}, Path("."))


def test_the_simulator_of_the_guide(tmp_path):
    text = (Path(__file__).parents[2] / "docs" / "guides" / "plugins.md").read_text()
    code = next(block for block in text.split("```python\n")[1:] if "class Solver" in block).split("```")[0]
    (tmp_path / "solver.py").write_text(code)
    from embeddyn.mechatronics.gui.document import graph_from_raw
    session = run_of(graph_from_raw({"name": "p", "duration_seconds": 1.0, "step_seconds": 0.1, "signals": {"p": {"domain": "electrical", "initial": 50.0}, "t": {"domain": "thermal"}},
        "instances": {"it": {"domain": "thermal", "model": "solver.py:Solver", "options": {"backend": "python", "inputs": {"power": "p"}, "outputs": {"temperature": "t"}}}}}, tmp_path))
    assert session.rows[-1][1 + session.names.index("t")] == pytest.approx(25 + session.rows[-1][0], abs=0.11)


def test_check_of_a_simulator(tmp_path):
    wrong = plugins.check(write(tmp_path / "half", "def setup(plugin): plugin.backend('x:Half', 'Half')\n", x="class Half:\n    pass\n"))
    assert len(wrong) == 1 and "Engine" in wrong[0]
    assert plugins.check(PROGRAM) == []
