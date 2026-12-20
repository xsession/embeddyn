"""The lecture series' projects (examples/lectures/NN-name/): each example's scenarios pass, each homework starter's
fail and each solution's pass, so a change to embeddyn that breaks a lecture shows here.

A project whose ``metadata.lecture.needs`` names a tool (renode, ngspice, mujoco, verilator) runs with ``--mock``
unless ``metadata.lecture.mock`` is false; ``metadata.lecture.skip_unless`` names an environment variable that must
be set for it to run at all (a tool with no mock).

A lecture about a tool that edits a file rather than runs a system grades its homework with ``homework/check.py``:
``python check.py ANSWER`` exits 0 when the answer is right. Then every ``homework/answer*`` file is a starter that
must fail and every ``homework/solution/answer*`` must pass (other files are the task's material); its example need
not be a project.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
LECTURES = ROOT / "examples" / "lectures"


def _checked(folder: Path) -> bool:
    return (folder / "homework" / "check.py").is_file()


def _answers(kind: str) -> list[Path]:
    """The starters ("starter") or solutions ("solution") of the lectures graded by homework/check.py."""
    found = []
    for folder in sorted(p for p in LECTURES.glob("[0-9][0-9]-*") if p.is_dir() and _checked(p)):
        where = folder / "homework" / ("solution" if kind == "solution" else "")
        found += sorted(f for f in where.glob("answer*") if f.is_file())
    return found


def _projects(kind: str) -> list[Path]:
    found = []
    for folder in sorted(p for p in LECTURES.glob("[0-9][0-9]-*") if p.is_dir()):
        if kind != "example" and _checked(folder):
            continue
        if kind == "example":
            found += sorted(folder.glob("*.yaml"))
        elif kind == "starter":
            found += sorted((folder / "homework").glob("*.yaml"))
        else:
            found += sorted((folder / "homework" / "solution").glob("*.yaml"))
    return found


def _lecture(project: Path) -> dict:
    data = yaml.safe_load(project.read_text(encoding="utf-8")) or {}
    return ((data.get("metadata") or {}).get("lecture") or {}) if isinstance(data, dict) else {}


def _has_scenarios(project: Path) -> bool:
    data = yaml.safe_load(project.read_text(encoding="utf-8")) or {}
    return bool(((data.get("verification") or {}).get("scenarios")))


def _verify(project: Path, tmp_path: Path) -> subprocess.CompletedProcess:
    lecture = _lecture(project)
    gate = lecture.get("skip_unless")
    if gate and not os.environ.get(gate):
        pytest.skip(f"{project.name}: needs {gate}")
    command = [sys.executable, "-m", "embeddyn", "mechatronics", "verify", str(project), "--check", "scenarios",
               "-o", str(tmp_path / "report.json")]
    if lecture.get("needs") and lecture.get("mock", True):
        command.append("--mock")
    env = {**os.environ, "EMBEDDYN_LOCAL_DATA_DIR": str(tmp_path / "data"), "PYTHONPATH": str(ROOT)}
    return subprocess.run(command, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=900)


def _ids(paths: list[Path]) -> list[str]:
    return [str(p.relative_to(LECTURES)) for p in paths]


def test_every_lecture_has_an_example_a_starter_and_a_solution():
    folders = sorted(p for p in LECTURES.glob("[0-9][0-9]-*") if p.is_dir())
    assert folders, "no lectures"
    for folder in folders:
        assert (folder / "homework" / "README.md").is_file(), f"{folder.name}: no homework/README.md"
        if _checked(folder):
            assert [f for f in folder.iterdir() if f.is_file()], f"{folder.name}: no example"
            assert any(a.parent.parent == folder for a in _answers("starter")), f"{folder.name}: no homework starter"
            assert any(a.parent.parent.parent == folder for a in _answers("solution")), f"{folder.name}: no solution"
        else:
            assert list(folder.glob("*.yaml")), f"{folder.name}: no example project"
            assert list((folder / "homework").glob("*.yaml")), f"{folder.name}: no homework starter"
            assert list((folder / "homework" / "solution").glob("*.yaml")), f"{folder.name}: no solution"
        docs = ROOT / "docs" / "lectures" / folder.name
        assert (docs / "index.md").is_file() and (docs / "slides.md").is_file(), f"{folder.name}: no lecture page or slides"


@pytest.mark.parametrize("project", _projects("example"), ids=_ids(_projects("example")))
def test_example_runs_and_its_scenarios_pass(project, tmp_path):
    result = _verify(project, tmp_path)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]


@pytest.mark.parametrize("project", _projects("starter"), ids=_ids(_projects("starter")))
def test_homework_starter_fails_its_checks(project, tmp_path):
    assert _has_scenarios(project), f"{project.name}: a starter needs scenarios to fail"
    result = _verify(project, tmp_path)
    assert result.returncode == 1, result.stdout[-3000:] + result.stderr[-3000:]


@pytest.mark.parametrize("project", _projects("solution"), ids=_ids(_projects("solution")))
def test_homework_solution_passes(project, tmp_path):
    result = _verify(project, tmp_path)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]


def _check(answer: Path, tmp_path: Path) -> subprocess.CompletedProcess:
    folder = answer.parent if answer.parent.name == "homework" else answer.parent.parent
    env = {**os.environ, "EMBEDDYN_LOCAL_DATA_DIR": str(tmp_path / "data"), "PYTHONPATH": str(ROOT)}
    return subprocess.run([sys.executable, str(folder / "check.py"), str(answer)], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=600)


@pytest.mark.parametrize("answer", _answers("starter"), ids=_ids(_answers("starter")))
def test_checked_homework_starter_fails(answer, tmp_path):
    result = _check(answer, tmp_path)
    assert result.returncode == 1, result.stdout[-3000:] + result.stderr[-3000:]


@pytest.mark.parametrize("answer", _answers("solution"), ids=_ids(_answers("solution")))
def test_checked_homework_solution_passes(answer, tmp_path):
    result = _check(answer, tmp_path)
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-3000:]
