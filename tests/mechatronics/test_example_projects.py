"""The complete projects that come with embeddyn (examples/mechatronics/projects): complete, movable and in the Lab's Open menu."""
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics.devboards import EXAMPLES
from embeddyn.mechatronics.gui import server
from embeddyn.mechatronics.model import MechatronicProject

FOLDER = EXAMPLES / "projects"
PROJECTS = sorted(p for p in FOLDER.glob("*/*.yaml") if not p.name.endswith(".hall.yaml"))


def _files(node, key=""):
    """Every file the project names, relative to its folder."""
    if isinstance(node, dict):
        for name, value in node.items():
            yield from _files(value, name)
    elif isinstance(node, list):
        for value in node:
            yield from _files(value, key)
    elif isinstance(node, str) and node.startswith(("parts/", "models/", "renode/", "firmware/", "jobs/", "boards/")):
        yield node.rpartition(":")[0] if ".py:" in node else node


@pytest.mark.parametrize("path", PROJECTS, ids=lambda p: p.stem)
def test_a_project_has_all_its_files(path):
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert MechatronicProject.load(path).instances and raw["metadata"]["description"]
    missing = [name for name in set(_files(raw)) if not (path.parent / name).is_file()]
    assert not missing


def test_no_project_names_a_folder_of_one_computer():
    found = [p for p in FOLDER.rglob("*") if p.suffix in {".yaml", ".resc", ".repl", ".cfg", ".py", ".json", ".cir", ".md", ".txt"}
             and any(word in p.read_text(encoding="utf-8") for word in ("/media/", "/home/", "C:\\"))]
    assert not found


def test_the_scripts_find_embeddyn_beside_the_examples():
    lines = [(script, line) for script in FOLDER.rglob("*.resc") for line in script.read_text(encoding="utf-8").splitlines()
             if "/embeddyn/mechatronics/" in line]
    assert lines
    for script, line in lines:
        assert (script.parent / line.split("$ORIGIN/")[1].strip()).resolve().exists(), f"{script}: {line}"


def test_the_open_menu_lists_them_apart():
    listed = {Path(e["path"]) for e in server._examples() if e["group"] == "projects"}
    assert listed == {*PROJECTS, EXAMPLES / "laptop-cooling/laptop-cooling.yaml"}
    assert any(e["file"] == "rc-servo-lab.yaml" and not e["group"] for e in server._examples())
