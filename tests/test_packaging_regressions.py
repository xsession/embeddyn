import re
from importlib.resources import files
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:          # Python 3.10: pytest brings tomli
    import tomli as tomllib


ROOT = Path(__file__).resolve().parents[1]


def test_embeddyn_resource_packages_and_branding_paths_exist():
    assert files("embeddyn.templates").joinpath("run.resc").is_file()
    assert files("embeddyn.spec_mods").joinpath("interactive.json").is_file()
    assert "files('vsd.templates')" not in (ROOT / "embeddyn" / "build.py").read_text(encoding="utf-8")
    assert "files('vsd.spec_mods')" not in (ROOT / "embeddyn" / "backend.py").read_text(encoding="utf-8")


def test_studio_extra_and_desktop_resource_paths_are_valid():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert "studio" in project["optional-dependencies"]
    desktop = (ROOT / "packaging" / "build_desktop.py").read_text(encoding="utf-8")
    assert '"--collect-data", package' in desktop and re.search(r'^COLLECT_DATA.*"embeddyn"', desktop, re.M)      # the Lab's pages, catalogs and templates
    for page in ("index.html", "studio.js", "studio.css"):
        assert (ROOT / "embeddyn" / "mechatronics" / "gui" / "static" / page).is_file()
    assert "root / 'vsd' / 'local'" not in desktop
