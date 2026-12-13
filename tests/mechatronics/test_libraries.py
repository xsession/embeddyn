"""Private libraries: a company's boards, parts and designs in a folder outside embeddyn."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics import devboards, libraries
from embeddyn.mechatronics.boardkit import check, chips, library, spec
from embeddyn.mechatronics.gui import boards as lab
from embeddyn.mechatronics.gui import builder
from embeddyn.mechatronics.model import MechatronicProject

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "examples/mechatronics/boards/motion_panel"
MODEL = """using Antmicro.Renode.Core;
using Antmicro.Renode.Peripherals.I2C;
namespace Antmicro.Renode.Peripherals.Sensors
{
    public class AcmeGauge : II2CPeripheral
    {
        public decimal Level { get; set; }
        public void Write(byte[] data) { }
        public byte[] Read(int count = 1) { return new byte[] { (byte)Level }; }
        public void FinishTransmission() { }
        public void Reset() { }
    }
}
"""
GAUGE = {"id": "gauge", "kind": "sensor", "model": "Sensors.AcmeGauge", "pins": {"bus": "i2c1"}, "address": "0x40",
         "inputs": {"level": ["Level", "%", 50, 0, 100]}}
LED = {"id": "ok", "kind": "led", "pin": "PA5"}


@pytest.fixture
def data(tmp_path, monkeypatch):
    """Personal folders of its own, so nobody's real libraries are touched."""
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    for name in ("EMBEDDYN_LIBRARIES", "EMBEDDYN_BOARDS_DIR", "EMBEDDYN_PARTS_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(library, "_projects", [])
    library._cache.clear()
    yield tmp_path
    library._cache.clear()


@pytest.fixture
def renode_tree(data, monkeypatch):
    """A small platform tree instead of Renode's."""
    root = data / "renode" / "platforms"
    chip = root / "cpus/st/stm32f405.repl"
    chip.parent.mkdir(parents=True)
    chip.write_text("gpioPortA: GPIOPort.STM32_GPIOPort @ sysbus <0x40020000, +0x400>\nusart2: UART.STM32_UART @ sysbus 0x40004400\n"
                    "i2c1: I2C.STM32F4_I2C @ sysbus 0x40005400\n", encoding="utf-8")
    monkeypatch.setattr(chips, "platforms_root", lambda: root)
    return data


def board(*parts, **more):
    return {"id": "pump", "name": "Pump control", "mcu": "STM32F405RG", "parts": list(parts or [LED]), **more}


def test_a_library_is_a_folder_of_its_own(data):
    made = libraries.new(data / "acme", "Acme boards")
    assert made.id == "acme-boards" and [x.path for x in libraries.libraries()] == [made.path]
    assert all((made.path / folder).is_dir() for folder in libraries.FOLDERS)
    with pytest.raises(libraries.LibraryError, match="already is a library"):
        libraries.new(data / "acme")
    with pytest.raises(libraries.LibraryError, match="choose another name"):
        libraries.new(data / "other", "Acme boards")
    assert libraries.forget("acme-boards") == made.path and not libraries.libraries() and (made.path / libraries.MANIFEST).is_file()
    assert libraries.add(made.path).name == "Acme boards"


def test_a_library_may_not_be_inside_embeddyn(data, monkeypatch):
    with pytest.raises(libraries.LibraryError, match="inside embeddyn itself"):
        libraries.new(ROOT / "examples" / "private-boards")
    assert not (ROOT / "examples" / "private-boards").exists()


def test_libraries_from_the_environment_and_ones_that_are_gone(data, monkeypatch):
    made = libraries.new(data / "acme", "Acme")
    libraries.forget("acme")
    monkeypatch.setenv("EMBEDDYN_LIBRARIES", str(made.path))
    assert [x.id for x in libraries.libraries()] == ["acme"]
    with pytest.raises(libraries.LibraryError, match="EMBEDDYN_LIBRARIES"):
        libraries.forget("acme")
    monkeypatch.delenv("EMBEDDYN_LIBRARIES")
    libraries.add(made.path)
    shutil.rmtree(made.path)                               # a drive that is not plugged in
    assert libraries.libraries() == [] and "does not exist" in libraries.libraries(usable=False)[0].problem
    libraries.forget(str(made.path))
    assert libraries.libraries(usable=False) == []


def test_boards_are_saved_where_one_chooses(renode_tree):
    made = libraries.new(renode_tree / "acme", "Acme")
    assert library.home() == library.boards_dir()
    libraries.use("acme")
    assert library.home() == made.folder("boards") and library.home("") == library.boards_dir()
    folder, built = library.save(board())                  # the default library
    assert folder == made.folder("boards") / "pump" and library.owner_of(folder) == "acme"
    assert library.find("pump").name == "Pump control" and not list(library.boards_dir().glob("*"))
    row = next(r for r in library.listing() if r["id"] == "pump")
    assert row["library"] == "acme" and row["mine"]
    assert library.delete("pump", "acme") == "pump" and not folder.exists()
    with pytest.raises(KeyError):
        library.delete("..", "acme")


def test_a_companys_own_renode_model_is_compiled_for_the_board_that_uses_it(renode_tree):
    made = libraries.new(renode_tree / "acme", "Acme")
    (made.folder("models") / "AcmeGauge.cs").write_text(MODEL, encoding="utf-8")
    (made.folder("models") / "Unused.cs").write_text("namespace X { public class Unused { } }", encoding="utf-8")
    _, built = library.save(board(LED, GAUGE), library="acme")
    assert not built.errors and built.board.sources == (made.folder("models") / "AcmeGauge.cs",)
    script = built.board.script.read_text(encoding="utf-8")
    assert "?=$ORIGIN/../../models/AcmeGauge.cs" in script and "Unused" not in script
    assert script.index("include $acme_gauge") < script.index("mach create")


def test_a_companys_own_chip(renode_tree):
    made = libraries.new(renode_tree / "acme", "Acme")
    (made.folder("platforms") / "acme9000.repl").write_text('using "platforms/cpus/st/stm32f405.repl"\ngpioPortX: GPIOPort.STM32_GPIOPort @ sysbus <0x50000000, +0x400>\n', encoding="utf-8")
    assert chips.find("ACME9000") == ("library/acme/acme9000", True)
    _, built = library.save(board({"id": "ok", "kind": "led", "pin": "PX3"}, mcu="ACME9000"), library="acme")
    assert not built.errors and built.board.leds[0].gpio == "gpioPortX"
    assert "LoadPlatformDescription $ORIGIN/../../platforms/acme9000.repl" in built.board.script.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="no library has the platform"):
        chips.load("library/acme/../../secret")


def test_parts_of_the_builder_in_a_library(data):
    libraries.new(data / "acme", "Acme")
    part = {**builder.TEMPLATES[0], "id": "acme_probe", "name": "Acme probe"}
    builder.save(part, builder.home("acme"))
    assert (data / "acme/parts/acme_probe.py").is_file() and not builder.saved()
    assert next(p for p in builder.all_saved() if p["id"] == "acme_probe")["library"] == "acme"
    assert "user_acme_probe" in {p["id"] for p in builder.library_parts()}
    assert libraries.check(libraries.find("acme")) == []
    assert builder.delete("acme_probe", builder.home("acme"))


def test_a_design_brings_everything_it_uses(renode_tree):
    """Copied into the library, the project runs without the computer it was made on."""
    personal, _ = library.save(board(firmware="app.elf"), {"app.elf": _file(renode_tree / "app.elf", b"\x7fELF")})
    builder.save({**builder.TEMPLATES[0], "id": "probe", "name": "Probe"})
    source = renode_tree / "work" / "bench.yaml"
    other = _file(renode_tree / "work" / "extra.elf", b"\x7fELF2")
    source.write_text(yaml.safe_dump({"name": "bench", "signals": {}, "instances": {
        "mcu": {"domain": "firmware", "options": {"backend": "renode", "board": "pump", "script": str(personal / "pump.resc"), "firmware": str(personal / "app.elf")}},
        "second": {"domain": "firmware", "options": {"backend": "renode", "script": str(personal / "pump.resc"), "firmware": "extra.elf"}},
        "probe": {"domain": "electrical", "model": f"{builder.parts_dir() / 'probe.py'}:Part_probe", "options": {"backend": "python"}}}}), encoding="utf-8")
    made = libraries.new(renode_tree / "acme", "Acme")
    design = libraries.put(str(source), made)
    raw = yaml.safe_load(design.read_text(encoding="utf-8"))["instances"]
    assert raw["mcu"]["options"]["script"] == "../boards/pump/pump.resc" and raw["mcu"]["options"]["firmware"] == "../boards/pump/app.elf"
    assert raw["second"]["options"]["firmware"] == "bench/extra.elf" and raw["probe"]["model"] == "../parts/probe.py:Part_probe"
    assert other.read_bytes() == (design.parent / "bench/extra.elf").read_bytes()
    assert not list(made.path.rglob("*.resc"))             # written for this computer, so not copied
    MechatronicProject.load(design)
    assert (made.path / "boards/pump/pump.resc").is_file()      # loading the project makes it
    assert [f for f in libraries.check(made) if f["level"] == "error"] == []
    with pytest.raises(libraries.LibraryError, match="already has a design"):
        libraries.put(str(source), made)


def test_check_finds_what_ties_a_library_to_one_computer(renode_tree):
    made = libraries.new(renode_tree / "acme", "Acme")
    library.save(board(), library="acme")
    secret = _file(renode_tree / "outside.elf", b"\x7fELF")
    (made.folder("designs") / "bad.yaml").write_text(yaml.safe_dump({"instances": {
        "a": {"domain": "firmware", "options": {"backend": "renode", "script": "gone.resc", "firmware": str(secret)}}}, "notes": "see /home/someone/plans"}), encoding="utf-8")
    broken = made.folder("boards") / "broken"
    broken.mkdir()
    (broken / spec.FILE).write_text("id: broken\nmcu: NOSUCHCHIP123\n", encoding="utf-8")
    said = {(f["level"], f["item"]): f["message"] for f in libraries.check(made)}
    text = json.dumps(libraries.check(made))
    assert ("error", "boards/broken") in said and "outside the library" in text and "gone.resc is missing" in text and "/home/someone/plans" in text
    assert ("error", "boards/pump") not in said


def test_a_project_finds_embeddyns_own_boards_on_any_computer(data):
    board = next(b for b in devboards.BOARDS if b.firmware)
    raw = {"instances": {"mcu": {"domain": "firmware", "options": {"backend": "renode", "board": board.id, "script": f"../elsewhere/{board.id}.resc",
                                                                   "firmware": f"../elsewhere/{board.firmware.name}"}}}}
    project = MechatronicProject.from_mapping(raw, data)
    options = project.instances["mcu"].options
    assert Path(options["script"]) == board.script and Path(options["firmware"]) == board.firmware
    assert raw["instances"]["mcu"]["options"]["script"].startswith("../elsewhere")      # the document stays as written


def test_the_lab_manages_libraries(renode_tree):
    done = lab.library_change({"do": "new", "path": str(renode_tree / "acme"), "name": "Acme"})
    assert done["libraries"][0]["id"] == "acme" and lab.library_change({"do": "use", "library": "acme"})["libraries"][0]["default"]
    saved = lab.save({"board": board(), "library": "acme"})
    assert Path(saved["folder"]).parent == renode_tree / "acme/boards"
    opened = lab.open_board("pump")
    assert opened["mine"] and opened["library"] == "acme"
    assert Path(lab.save({"board": board(id="own"), "library": ""})["folder"]).parent == library.boards_dir()
    assert lab.library_change({"do": "check", "library": "acme"})["findings"] == []
    with pytest.raises(ValueError, match="enter the folder"):
        lab.library_change({"do": "new"})


@pytest.mark.skipif(not shutil.which("git"), reason="git not installed")
def test_a_library_is_shared_through_git(renode_tree, monkeypatch):
    for name, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}.items():
        monkeypatch.setenv(name, value)
    made = libraries.new(renode_tree / "acme", "Acme")
    library.save(board(), library="acme")
    assert libraries.state(made)["git"]
    git = lambda *a: subprocess.run(["git", "-C", str(made.path), *a], check=True, capture_output=True, text=True).stdout      # noqa: E731
    git("add", "-A")
    assert "board.yaml" in git("diff", "--cached", "--name-only") and ".resc" not in git("diff", "--cached", "--name-only")
    git("commit", "-q", "-m", "first")
    libraries.forget("acme")
    copy = libraries.clone(str(made.path), renode_tree / "colleague")
    assert copy.as_dict()["boards"] == 1 and library.find("pump") is not None
    (made.path / "README.md").write_text("new\n", encoding="utf-8")
    git("commit", "-aqm", "second")
    libraries.update(copy)
    assert (copy.path / "README.md").read_text(encoding="utf-8") == "new\n"
    with pytest.raises(libraries.LibraryError, match="not a repository address"):
        libraries.clone("--upload-pack=x")


def test_on_the_command_line(renode_tree):
    from typer.testing import CliRunner
    from embeddyn.mechatronics.cli import mechatronics_app
    run = lambda *a: CliRunner().invoke(mechatronics_app, [str(x) for x in a])          # noqa: E731
    assert "no library yet" in run("library", "list").output
    assert run("library", "new", renode_tree / "acme", "--name", "Acme", "--default").exit_code == 0
    assert run("board", "new", "STM32F405RG", "--name", "Pump").exit_code == 0
    assert (renode_tree / "acme/boards/pump/board.yaml").is_file()
    assert "1 boards" in run("library", "list").output and run("library", "check", "acme").exit_code == 0
    assert run("library", "check", "nothing").exit_code == 1
    assert run("library", "new", ROOT / "private").exit_code == 1


@pytest.mark.skipif(not devboards.renode_executable(), reason="Renode not installed (RENODE_BIN)")
def test_own_model_and_own_chip_run_in_renode(data):
    made = libraries.new(data / "acme", "Acme")
    (made.folder("models") / "AcmeGauge.cs").write_text(MODEL, encoding="utf-8")
    (made.folder("platforms") / "acme9000.repl").write_text('using "platforms/cpus/st/stm32f405.repl"\n', encoding="utf-8")
    _, built = library.save(board(LED, GAUGE, mcu="ACME9000"), library="acme")
    result = check.run(built.board, timeout=120)
    assert result["ok"], result["error"] or result["messages"]
    assert "gauge_level" in result["parts"]


def _file(path: Path, content: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path
