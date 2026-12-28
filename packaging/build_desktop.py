#!/usr/bin/env python3
"""Build the desktop app's backend: the embeddyn Lab as one self-contained program (PyInstaller).

    python packaging/build_desktop.py --onedir --name embeddyn-studio-backend    # for the Electron app (packaging/electron)
    python packaging/build_desktop.py                                           # one file: dist/embeddyn-local-studio

The bundle carries the ``embeddyn`` package with its data files (the Lab's pages, catalogs, board scripts), the
mechatronics examples, and the pin configurator's application files. Paths inside the bundle mirror the checkout
(``examples/mechatronics``, ``externals/pin_configurator``), so the Lab finds them the same way.
"""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# not needed to run the pin configurator: its review screenshots, VS Code extension and TypeScript port
PIN_CONFIGURATOR_SKIP = {".git", "review_artifacts", "vscode-extension", "backend_ts", "tests", "node_modules",
                         "__pycache__", ".github"}


def stage_pin_configurator(stage: Path) -> Path | None:
    source = ROOT / "externals" / "pin_configurator"
    if not (source / "run.py").is_file():
        print("note: externals/pin_configurator is not checked out; the Pins workspace will ask for it", file=sys.stderr)
        return None
    target = stage / "pin_configurator"
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(source, target, ignore=lambda folder, names: [n for n in names if n in PIN_CONFIGURATOR_SKIP])
    return target


def bundle_data(stage: Path) -> list[tuple[Path, str]]:
    """(source, path in the bundle) of every resource folder the frozen Lab needs, laid out like the checkout.

    Shared by this script (the Electron backend) and the standalone build (tools/deploy.py, packaging/standalone).
    """
    stage.mkdir(parents=True, exist_ok=True)
    data = [(ROOT / "examples" / "mechatronics", "examples/mechatronics")]
    pins = stage_pin_configurator(stage)
    if pins:
        data.append((pins, "externals/pin_configurator"))
    chsm = ROOT / "externals" / "chsm" / "chsm"          # the States workspace: only the Python package
    if chsm.is_dir():
        data.append((chsm, "externals/chsm/chsm"))
    for source, _ in data:
        if not source.is_dir():
            raise FileNotFoundError(f"Required resource directory is missing: {source}")
    # sent as text to other computers over SSH (stations/client.py), so its source has to be there
    data.append((ROOT / "embeddyn/mechatronics/stations/agent.py", "embeddyn/mechatronics/stations"))
    found = importlib.util.find_spec("serial")
    if found:                                            # for a Windows computer that has none
        data.append((Path(found.origin).parent, "embeddyn/mechatronics/stations/serial"))
    return data


# what PyInstaller must collect beyond the imports it sees (the Lab imports many modules lazily, by name)
COLLECT_DATA = ["embeddyn"]                              # the Lab's static pages, catalogs, templates, board files
COLLECT_SUBMODULES = ["embeddyn.mechatronics", "embeddyn.local", "embeddyn.rf", "serial", "can", "uvicorn", "fastapi", "pydantic"]
# desktop toolkits a development environment may have; the Lab's GUI is the browser page
EXCLUDES = ["PyQt5", "PyQt6", "PySide6", "tkinter"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--onedir", action="store_true", help="Build an executable directory for packaging with Electron")
    parser.add_argument("--name", default="embeddyn-local-studio")
    args = parser.parse_args()
    entry = ROOT / "packaging" / "studio_entrypoint.py"
    separator = ";" if os.name == "nt" else ":"
    data = bundle_data(ROOT / "build" / "desktop-stage")

    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--onedir" if args.onedir else "--onefile", "--console",
        "--paths", str(ROOT),
        "--specpath", str(ROOT / "build"),
        "--name", args.name,
    ]
    for package in COLLECT_DATA:
        command += ["--collect-data", package]
    for package in COLLECT_SUBMODULES:
        command += ["--collect-submodules", package]
    for module in EXCLUDES:
        command += ["--exclude-module", module]
    if args.clean:
        command.append("--clean")
    for source, target in data:
        command.extend(["--add-data", f"{source}{separator}{target}"])
    command.extend(["--add-data", f"{ROOT / 'pyproject.toml'}{separator}."])   # its version: `embeddyn services`
    command.append(str(entry))
    subprocess.check_call(command, cwd=ROOT)
    output = ROOT / "dist"
    if args.onedir:
        output /= args.name
    print(output / (args.name + (".exe" if os.name == "nt" else "")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
