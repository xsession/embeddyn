"""The Lab's settings (gui/labsettings.py): the file, the environment it sets, and New using its defaults."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from embeddyn.mechatronics.gui import labsettings


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    for field in labsettings.FIELDS:
        if field.get("env"):
            monkeypatch.delenv(field["env"], raising=False)
    labsettings._ours.clear()
    yield tmp_path
    for env in list(labsettings._ours):
        os.environ.pop(env, None)
    labsettings._ours.clear()


def test_saved_settings_set_the_environment_and_go_back_to_the_default(data):
    boards = data / "my-boards"
    result = labsettings.save({"boards_dir": str(boards), "step_seconds": "0.0005", "mock": True, "autostart": False})
    assert (data / "data" / labsettings.FILE).is_file()
    assert os.environ["EMBEDDYN_BOARDS_DIR"] == str(boards) and os.environ["EMBEDDYN_AUTOSTART_SERVICES"] == "0"
    assert set(result["changed"]) == {"EMBEDDYN_BOARDS_DIR", "EMBEDDYN_AUTOSTART_SERVICES"}
    assert result["values"]["step_seconds"] == 0.0005 and result["values"]["mock"] is True
    from embeddyn.mechatronics.boardkit.library import boards_dir
    assert boards_dir() == boards                                  # what reads the variable goes by it
    labsettings.save({"boards_dir": ""})
    assert "EMBEDDYN_BOARDS_DIR" not in os.environ and "boards_dir" not in labsettings.stored()
    assert labsettings.stored()["step_seconds"] == 0.0005          # the rest stays


def test_the_environment_wins_over_the_file(data, monkeypatch):
    renode = data / "renode"
    renode.write_text("")                                 # one that is not there gives way to the one built here
    monkeypatch.setenv("RENODE_BIN", str(renode))
    labsettings.save({"renode": "/elsewhere/renode"})
    assert os.environ["RENODE_BIN"] == str(renode)
    row = next(f for f in labsettings.status()["fields"] if f["key"] == "renode")
    assert row["environment"] == str(renode) and Path(row["value"]) == Path("/elsewhere/renode")


def test_bad_values_are_refused(data):
    with pytest.raises(labsettings.SettingsError, match="not a number"):
        labsettings.save({"duration_seconds": "long"})
    with pytest.raises(labsettings.SettingsError, match="at least"):
        labsettings.save({"step_seconds": 0})
    with pytest.raises(labsettings.SettingsError, match="no setting"):
        labsettings.save({"colour": "red"})
    assert not (data / "data" / labsettings.FILE).exists()


def test_a_new_project_takes_the_defaults_and_folder(data):
    from embeddyn.mechatronics.gui.server import serve
    projects = data / "projects"
    projects.mkdir()
    labsettings.save({"projects_dir": str(projects), "step_seconds": 0.002, "duration_seconds": 5})
    server = serve(port=0)
    try:
        handler = server.RequestHandlerClass
        graph = handler._post_new(object.__new__(handler), {"name": "fresh"})
    finally:
        server.server_close()
    assert graph["step_seconds"] == 0.002 and graph["duration_seconds"] == 5.0 and graph["root"] == str(projects.resolve())
