#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a self-contained Embeddyn Local Studio executable")
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--onedir", action="store_true", help="Build an executable directory for packaging with Electron")
    parser.add_argument("--name", default="embeddyn-local-studio")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    entry = root / "packaging" / "studio_entrypoint.py"
    separator = ";" if os.name == "nt" else ":"
    data_args = [
        f"{root / 'embeddyn' / 'local' / 'static'}{separator}embeddyn/local/static",
        f"{root / 'embeddyn' / 'local' / 'assets'}{separator}embeddyn/local/assets",
    ]
    for source in (root / "embeddyn" / "local" / "static", root / "embeddyn" / "local" / "assets"):
        if not source.is_dir():
            raise FileNotFoundError(f"Required Studio resource directory is missing: {source}")
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--onedir" if args.onedir else "--onefile", "--console",
        "--paths", str(root),
        "--specpath", str(root / "build"),
        "--name", args.name,
        "--collect-submodules", "uvicorn",
        "--collect-submodules", "fastapi",
        "--collect-submodules", "pydantic",
    ]
    if args.clean:
        command.append("--clean")
    for item in data_args:
        command.extend(["--add-data", item])
    command.append(str(entry))
    subprocess.check_call(command, cwd=root)
    output = root / "dist"
    if args.onedir:
        output /= args.name
    print(output / (args.name + (".exe" if os.name == "nt" else "")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
