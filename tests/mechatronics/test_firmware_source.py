"""The source of a firmware part: found, opened in an editor, given to the pin configurator (gui/firmwaresource.py), and in the examples."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics.gui import firmwaresource, pinlink

PROJECTS = Path(__file__).parents[2] / "examples/mechatronics/projects"


def _graph(root, node="mcu", metadata=None, **options):
    return {"graph": {"root": str(root), "extra": {"metadata": metadata or {}},
                      "nodes": [{"id": node, "spec": {"options": {"backend": "renode", **options}}}]}, "node": node}


def _parts():
    for file in sorted(PROJECTS.glob("*/*.yaml")):
        document = yaml.safe_load(file.read_text(encoding="utf-8"))
        rows = document.get("instances") if isinstance(document, dict) else None
        for name, spec in rows.items() if isinstance(rows, dict) else [(r.get("name") or r.get("id"), r) for r in rows or []]:
            if (spec.get("options") or {}).get("backend") == "renode":
                yield pytest.param(file, name, spec, id=f"{file.stem}-{name}"[:60])


@pytest.mark.parametrize("file, name, spec", _parts())
def test_every_example_has_its_source_and_build_script(file, name, spec):
    seen = firmwaresource.look({"graph": {"root": str(file.parent), "nodes": [{"id": name, "spec": spec}]}, "node": name})
    assert seen["programs"] and all(p["folder"] and p["main"] for p in seen["programs"])
    assert Path(seen["folder"]) == file.parent / "firmware" and "build.sh" in seen["scripts"]


def test_the_copied_sources_are_those_of_the_originals():
    done = subprocess.run([sys.executable, str(PROJECTS / "copy_sources.py"), "--check"], capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stdout + done.stderr


def test_source_beside_the_program_above_a_build_folder_and_chosen(tmp_path):
    (tmp_path / "fw/blink_led").mkdir(parents=True)
    (tmp_path / "fw/blink_led/main.c").write_text("int main(void) {}\n")
    (tmp_path / "fw/blink-led.elf").write_bytes(b"no elf")
    seen = firmwaresource.look(_graph(tmp_path, firmware="fw/blink-led.elf"))
    assert seen["folder"] == str(tmp_path / "fw/blink_led") and seen["programs"][0]["main"].endswith("main.c")
    app = tmp_path / "app"
    (app / "build/zephyr").mkdir(parents=True)
    (app / "src").mkdir()
    (app / "pins").mkdir()
    (app / "CMakeLists.txt").write_text("")
    (app / "src/main.c").write_text("")
    (app / "pins/board.zpinproj").write_text("{}")
    (app / "build/zephyr/zephyr.elf").write_bytes(b"")
    seen = firmwaresource.look(_graph(tmp_path, firmware="app/build/zephyr/zephyr.elf"))
    assert seen["folder"] == str(app) and [p["name"] for p in seen["plans"]] == ["board"]
    seen = firmwaresource.look(_graph(tmp_path, metadata={"sources": {"mcu": "app"}}, firmware="fw/blink-led.elf"))
    assert seen["chosen"] and seen["folder"] == str(app)


def test_editor_gets_the_folder_and_the_main_file(tmp_path, monkeypatch):
    (tmp_path / "blink").mkdir()
    (tmp_path / "blink/main.c").write_text("")
    (tmp_path / "blink.elf").write_bytes(b"")
    code = tmp_path / "code"
    code.write_text(f"#!{sys.executable}\nimport json, os, sys\njson.dump([sys.argv[1:], [k for k in os.environ if k.startswith('ELECTRON_')]], open({str(tmp_path / 'said')!r}, 'w'))\n")
    code.chmod(0o755)
    monkeypatch.setenv("ELECTRON_RUN_AS_NODE", "1")        # of the desktop app: VS Code would start as a bare Node.js with it
    monkeypatch.setenv("EMBEDDYN_EDITOR", str(code))
    if os.name == "nt":
        pytest.skip("the stand-in is a script")
    firmwaresource.edit(_graph(tmp_path, firmware="blink.elf"))
    said, electron = json.loads((tmp_path / "said").read_text())
    assert said == [str(tmp_path / "blink"), "--goto", str(tmp_path / "blink/main.c")] and electron == []
    with pytest.raises(LookupError, match="choose its folder"):
        firmwaresource.edit(_graph(tmp_path / "blink", firmware="nothing.elf"))
    with pytest.raises(LookupError):
        firmwaresource.edit({"graph": {"root": str(tmp_path), "nodes": []}, "node": "mcu"})
    monkeypatch.setattr(firmwaresource, "editor", lambda: [])
    with pytest.raises(LookupError, match="VS Code was not found"):
        firmwaresource.edit(_graph(tmp_path, firmware="blink.elf"))


@pytest.mark.parametrize("project, script, machine, chip", [
    ("lora-gps-tracker", "network/lora.resc", "base", "esp32"), ("ble-range-test", "network/range.resc", "receiver", "nrf52840"),
    ("mixed-mesh", "network/mesh.resc", "esp8266_2", "esp8266"), ("laser-cutter", "renode/grblhal-f446.resc", "f446", "stm32f446")])
def test_the_chip_of_one_board_among_several(project, script, machine, chip):
    assert pinlink._mcu({"script": script, "machine": machine}, PROJECTS / project)[0] == chip
