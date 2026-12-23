"""Renode is found however the Lab is started: RENODE_BIN is what the run adapter and the Emulation sessions read."""
import os

import pytest

from embeddyn import services
from embeddyn.mechatronics import devboards


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("RENODE_BIN", "")                    # so that monkeypatch puts back what was there
    monkeypatch.delenv("RENODE_BIN")
    monkeypatch.delenv("RENODE", raising=False)
    monkeypatch.delenv("EMBEDDYN_RENODE", raising=False)
    monkeypatch.setenv("PATH", os.environ["PATH"])
    monkeypatch.setenv("EMBEDDYN_SERVICES_DIR", str(tmp_path / "services"))
    monkeypatch.setattr(services, "_provided", {})
    yield
    os.environ.pop("RENODE_BIN", None)


@pytest.fixture
def fork(monkeypatch, tmp_path):
    built = tmp_path / "renode"
    built.write_text("")
    monkeypatch.setattr(devboards, "fork_renode_build", lambda: built)
    return str(built)


def test_the_build_in_the_checkout_is_used(fork):
    services.apply_env()
    assert os.environ["RENODE_BIN"] == fork
    assert services.provided()["RENODE_BIN"] == fork         # Settings does not count it as set by the environment


def test_a_chosen_renode_stays(fork, monkeypatch, tmp_path):
    own = tmp_path / "own-renode"
    own.write_text("")
    monkeypatch.setenv("RENODE_BIN", str(own))
    services.apply_env()
    assert os.environ["RENODE_BIN"] == str(own)


def test_a_renode_that_is_gone_is_replaced(fork, monkeypatch, tmp_path):
    monkeypatch.setenv("RENODE_BIN", str(tmp_path / "gone"))
    services.apply_env()
    assert os.environ["RENODE_BIN"] == fork


def test_it_can_be_switched_off(fork, monkeypatch):
    monkeypatch.setenv("EMBEDDYN_RENODE", "0")
    services.apply_env()
    assert "RENODE_BIN" not in os.environ
