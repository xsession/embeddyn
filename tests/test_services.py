"""`embeddyn services`: the outside tools packed per release, installed into the data folder and found by the Lab."""
from __future__ import annotations

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

from embeddyn import services

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "tools" / "services" / "pack.py"
PLATFORM = services.platform_tag()
EXE = ".exe" if os.name == "nt" else ""


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("EMBEDDYN_SERVICES_DIR", raising=False)
    for variable in ("OPENOCD_BIN", "OPENOCD_SCRIPTS", "RENODE_BIN"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(services, "_provided", {})
    return tmp_path / "data"


def tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o755)
    return root


def pack(name: str, folder: Path, out: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(PACK), name, str(folder), "--out", str(out), "--version", "9.9.9",
                           "--source", "test", *extra], capture_output=True, text=True, cwd=ROOT)


def sums(folder: Path) -> None:
    lines = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in sorted(folder.iterdir())
             if p.name != "SHA256SUMS"]
    (folder / "SHA256SUMS").write_text("\n".join(lines) + "\n")


def openocd_tree(tmp_path: Path) -> Path:
    return tree(tmp_path / "build-openocd", {f"bin/openocd{EXE}": "#!/bin/sh\necho openocd\n",
                                            "share/openocd/scripts/target/stm32l4x.cfg": "# cfg\n",
                                            "node_modules/.cache/junk": "x", ".git/HEAD": "x"})


def test_the_catalog_names_what_the_lab_reads():
    names = [s.name for s in services.CATALOG]
    assert len(names) == len(set(names))
    for service in services.CATALOG:
        assert set(service.needs) <= set(names)
        assert service.env or service.path, service.name
    variables = {v for s in services.CATALOG for v in s.env}
    source = "".join((ROOT / "embeddyn").joinpath(*p.split("/")).read_text(encoding="utf-8") for p in (
        "mechatronics/gui/labsettings.py", "mechatronics/gui/hdl.py", "mechatronics/gui/harness.py",
        "mechatronics/gui/uidesign.py", "mechatronics/gui/programmers.py", "mechatronics/gui/pins.py",
        "mechatronics/gui/mechanical.py", "mechatronics/gui/testbench.py", "mechatronics/adapters/ngspice_shared.py", "mechatronics/fpga/__init__.py"))
    unread = sorted(v for v in variables - {"SPICE_SCRIPTS"} if v not in source)   # SPICE_SCRIPTS: ngspice's own
    assert unread == []                                        # every variable a service sets is one the Lab reads
    assert services.resolve(["openocd-studio"]) == ["openocd", "node", "openocd-studio"]
    assert "solidcraft" not in services.resolve(["recommended"])
    with pytest.raises(services.ServiceError, match="no service"):
        services.resolve(["nope"])


def test_pack_refuses_a_tree_without_the_promised_program(tmp_path):
    empty = tree(tmp_path / "x", {"README": "x"})
    result = pack("openocd", empty, tmp_path / "out")
    assert result.returncode != 0 and "lacks bin/openocd" in result.stderr


def test_pack_install_and_the_lab_finds_it(tmp_path, data, monkeypatch):
    out = tmp_path / "release"
    result = pack("openocd", openocd_tree(tmp_path), out)
    assert result.returncode == 0, result.stderr
    archive = out / services.archive_name("openocd", "9.9.9")
    names = zipfile.ZipFile(archive).namelist() if archive.suffix == ".zip" else tarfile.open(archive).getnames()
    assert "service.json" in names and f"bin/openocd{EXE}" in names
    assert not any(n.startswith((".git", "node_modules")) for n in names)   # build leftovers stay out
    sums(out)
    said = []
    assert services.install(["openocd"], source=str(out), release="9.9.9", progress=said.append) == ["openocd"]
    folder = data / "services" / "openocd"
    meta = json.loads((folder / "service.json").read_text())
    assert meta["version"] == "9.9.9" and meta["source"] == "test" and meta["platform"] == PLATFORM
    if os.name != "nt":
        assert os.access(folder / "bin" / "openocd", os.X_OK)                  # modes survive the archive
    assert services.install(["openocd"], source=str(out), release="9.9.9", progress=said.append) == []
    assert any("is installed" in s for s in said)

    monkeypatch.setenv("PATH", "/usr/bin")
    given = services.apply_env()
    assert given["OPENOCD_BIN"] == str((folder / "bin" / f"openocd{EXE}").resolve())
    assert os.environ["OPENOCD_SCRIPTS"].endswith(os.path.join("share", "openocd", "scripts"))
    assert os.environ["PATH"].split(os.pathsep)[-1] == str((folder / "bin").resolve())
    assert services.provided()["OPENOCD_BIN"] == given["OPENOCD_BIN"]

    from embeddyn.mechatronics.gui import labsettings
    field = labsettings.BY_KEY["openocd"]
    assert labsettings.from_environment(field) is False           # a saved setting may still replace it
    monkeypatch.setenv("OPENOCD_BIN", "/elsewhere/openocd")       # the environment wins over a service
    services.apply_env()
    assert os.environ["OPENOCD_BIN"] == "/elsewhere/openocd" and "OPENOCD_BIN" not in services.provided()

    assert services.remove(["openocd"]) == ["openocd"] and not folder.exists()


def test_a_wrong_checksum_installs_nothing(tmp_path, data):
    out = tmp_path / "release"
    assert pack("openocd", openocd_tree(tmp_path), out).returncode == 0
    sums(out)
    archive = out / services.archive_name("openocd", "9.9.9")
    archive.write_bytes(archive.read_bytes() + b"tampered")
    with pytest.raises(services.ServiceError, match="does not match"):
        services.install(["openocd"], source=str(out), release="9.9.9", progress=lambda _: None)
    assert not (data / "services" / "openocd").exists()


@pytest.mark.parametrize("member", ["../evil", "/abs/evil"])
def test_an_archive_that_writes_outside_its_folder_is_refused(tmp_path, data, member):
    out = tmp_path / "release"
    out.mkdir()
    archive = out / services.archive_name("openocd", "9.9.9")
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr(member, "x")
    else:
        with tarfile.open(archive, "w:gz") as t:
            info = tarfile.TarInfo(member)
            info.size = 1
            t.addfile(info, io.BytesIO(b"x"))
    sums(out)
    with pytest.raises(services.ServiceError, match="refused"):
        services.install(["openocd"], source=str(out), release="9.9.9", progress=lambda _: None)
    assert not (tmp_path / "evil").exists()


def test_the_command_lists_installs_and_prints_the_environment(tmp_path, data):
    out = tmp_path / "release"
    assert pack("openocd", openocd_tree(tmp_path), out).returncode == 0
    sums(out)
    env = {**os.environ, "EMBEDDYN_LOCAL_DATA_DIR": str(data), "PYTHONPATH": str(ROOT)}
    run = lambda *a: subprocess.run([sys.executable, "-m", "embeddyn", "services", *a], capture_output=True,  # noqa: E731
                                    text=True, env=env, cwd=tmp_path)
    listed = json.loads(run("list", "--json").stdout)
    assert listed["folder"] == str(data / "services") and len(listed["services"]) == len(services.CATALOG)
    done = run("install", "openocd", "--from", str(out), "--version", "9.9.9")
    assert done.returncode == 0, done.stderr
    assert "OPENOCD_BIN=" in run("env").stdout
    assert run("install", "nope", "--from", str(out)).returncode == 1


def test_the_installers_offer_the_catalog():
    iss = (ROOT / "packaging" / "standalone" / "windows" / "embeddyn.iss").read_text(encoding="utf-8")
    offered = {s.name for s in services.CATALOG if "windows-x86_64" in s.platforms}
    components = set(__import__("re").findall(r'^Name: "tools\\(\w+)"', iss, flags=__import__("re").M))
    assert components == {n.replace("-", "_") for n in offered}
    for name in offered:
        assert f"Result := Result + ' {name}'" in iss               # ticked → named to `embeddyn services install`
    for service in services.CATALOG:                                 # recommended ones are ticked in the full install
        line = next(l for l in iss.splitlines() if l.startswith(f'Name: "tools\\{service.name.replace("-", "_")}"')) \
            if service.name in offered else ""
        assert ("Types: full" in line) == service.recommended or not line
    install_sh = (ROOT / "packaging" / "standalone" / "linux" / "install.sh").read_text(encoding="utf-8")
    assert '"$target/embeddyn" services install' in install_sh and "services remove all" in install_sh
    workflow = (ROOT / ".github" / "workflows" / "services.yml").read_text(encoding="utf-8")
    built = set(__import__("re").findall(r"name: ([a-z-]+)[,}]", workflow)) | {"node", "arm-gcc", "fpga-tools", "ngspice"}
    assert {s.name for s in services.CATALOG} <= built                # every service has a job that builds it


@pytest.mark.parametrize(("platform", "entries"), [
    ("windows-x86_64", ["bin", "lib"]),
    ("linux-x86_64", ["bin"]),
])
def test_fpga_suite_search_path(tmp_path, monkeypatch, platform, entries):
    for directory in ("bin", "lib"):
        (tmp_path / directory).mkdir()
    monkeypatch.setattr(services, "platform_tag", lambda: platform)
    values, folders = services.environment({"fpga-tools": {"folder": str(tmp_path)}})
    assert values["OSS_CAD_SUITE_ROOT"] == str(tmp_path)
    assert folders == [str(tmp_path / entry) for entry in entries]
