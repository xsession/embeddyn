"""State machines: CHSM (the ``externals/chsm`` submodule) as the States workspace of the Lab, and its drawings as parts.

* ``library()``: the Python package ``chsm``, from ``$CHSM_HOME``, else the submodule, else as it is installed;
* ``plant``: a drawing as an instance of a co-simulation, ``model: statecharts/oven.html``;
* ``live``: what a run of the Lab tells the editor about the state of a machine, real firmware in an emulator included.

Drawings are kept in ``$EMBEDDYN_STATES_HOME``, else ``~/.local/share/embeddyn/states``.
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path
from types import ModuleType

SUBMODULE = Path(__file__).resolve().parents[3] / "externals" / "chsm"
NEEDED = ("drawing", "live", "project", "service", "simulate", "convert")


class Missing(RuntimeError):
    """CHSM is not there."""


def home() -> Path | None:
    configured = os.environ.get("CHSM_HOME")
    for path in ([Path(configured).expanduser()] if configured else []) + [SUBMODULE]:
        if (path / "chsm" / "service.py").is_file():
            return path.resolve()
    return None


def library() -> ModuleType:
    """The package ``chsm`` with the modules in ``NEEDED`` loaded."""
    path = home()
    if path is not None and str(path) not in sys.path:
        sys.path.insert(0, str(path))
    try:
        for name in NEEDED:
            importlib.import_module(f"chsm.{name}")
    except ImportError as error:
        raise Missing(f"CHSM was not found ({error}); fetch it: git submodule update --init externals/chsm, or set CHSM_HOME") from error
    return sys.modules["chsm"]


def data_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_STATES_HOME")
    if configured:
        return Path(configured).expanduser()
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "embeddyn" / "states"


def read(path: str | Path) -> dict:
    """The machine in a drawing (.html) or a QModel file."""
    chsm, path = library(), Path(path)
    if path.suffix == ".qmodel":
        return chsm.convert.from_qmodel(path.read_text(encoding="utf-8"))[0]
    return chsm.drawing.read(path)
