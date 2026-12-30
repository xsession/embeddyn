# PyInstaller spec of the standalone embeddyn program: the Lab and the whole CLI, no Python needed.
# Build it through tools/deploy.py (`python tools/deploy.py build`), which sets the variables below:
#   EMBEDDYN_DEPLOY_STAGE    folder for staged resources (the filtered pin configurator)
#   EMBEDDYN_DEPLOY_ONEFILE  "1": one executable file instead of the one-folder build
# The bundle mirrors the checkout (embeddyn/, examples/mechatronics, externals/...), so the Lab finds its static
# pages, examples and catalogs the same way it does in a checkout.
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

HERE = Path(SPECPATH)                       # noqa: F821 - defined by PyInstaller
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "packaging"))
import build_desktop                        # noqa: E402 - the bundle contents, shared with the Electron backend

NAME = "embeddyn"
ONEFILE = os.environ.get("EMBEDDYN_DEPLOY_ONEFILE") == "1"
STAGE = Path(os.environ.get("EMBEDDYN_DEPLOY_STAGE") or ROOT / "build" / "standalone-stage")
ICON = ROOT / "packaging" / "icons" / "embeddyn.ico"

datas = [(str(source), target) for source, target in build_desktop.bundle_data(STAGE)]
datas.append((str(ROOT / "LICENSE"), "."))
datas.append((str(ROOT / "pyproject.toml"), "."))      # the version `embeddyn services` installs tools for
datas += copy_metadata("mujoco")                       # with its licence
binaries = [(str(source), target) for source, target in build_desktop.runtime_files()]
hiddenimports = build_desktop.hidden()
for package in build_desktop.COLLECT_DATA:
    datas += collect_data_files(package)
for package in build_desktop.COLLECT_SUBMODULES:
    hiddenimports += collect_submodules(package)

a = Analysis(                               # noqa: F821
    [str(HERE / "entry.py")],
    pathex=[str(ROOT)],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=build_desktop.EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)                           # noqa: F821

common = dict(name=NAME, debug=False, strip=False, upx=False, console=True,
              icon=str(ICON) if sys.platform == "win32" and ICON.is_file() else None)
if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], runtime_tmpdir=None, **common)   # noqa: F821
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **common)                      # noqa: F821
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=NAME)         # noqa: F821
