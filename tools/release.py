#!/usr/bin/env python3
"""embeddyn releases: the version everywhere it is declared, and the release archives.

    python tools/release.py version                 print the version (pyproject.toml)
    python tools/release.py version 0.2.0           set it in pyproject.toml, the desktop app and the VS Code extension
    python tools/release.py version --check v0.2.0  fail unless a tag matches every declared version
    python tools/release.py server                  release/embeddyn-server-<version>.tar.gz: the Lab without the
                                                    desktop shell (embeddyn package, examples, launchers, installers)
    python tools/release.py wheel                   release/embeddyn-<version>-py3-none-any.whl

A release is a tag: `python tools/release.py version 0.2.0`, commit, `git tag v0.2.0`, push the tag. The Release
workflow (.github/workflows/release.yml) builds the installers, the VS Code extension, the server archive, the wheel
and the container image and publishes them. Tags with a suffix (v0.2.0-rc.1) become pre-releases.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
ELECTRON = ROOT / "packaging" / "electron"
SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(-[0-9A-Za-z.-]+)?$")
PROJECT_VERSION = re.compile(r'(?m)^(version\s*=\s*")([^"]+)(")', )

# what the server archive carries (paths relative to the checkout); externals/pin_configurator is added filtered
SERVER_ITEMS = ["embeddyn", "vsd", "examples/mechatronics", "packaging/icons", "packaging/requirements-studio.txt",
                "packaging/find-python-windows.ps1", "packaging/install-ngspice-windows.ps1",
                "packaging/install-renode-windows.ps1",
                "installers/server", "pyproject.toml", "README.md", "LICENSE", "run.sh", "run.ps1", "run.bat",
                "start.sh", "start.bat", "install-linux.sh", "install-windows.ps1", "install-windows.bat",
                "bootstrap.py", "bootstrap.sh", "bootstrap.ps1", "bootstrap.cmd", "embeddyn.yml", "embeddyn.lock.json",
                "Dockerfile", "docker-compose.yml"]
SKIP = {"__pycache__", ".pytest_cache", ".git", "node_modules"}
PIN_CONFIGURATOR_SKIP = {".git", "review_artifacts", "vscode-extension", "backend_ts", "tests", "node_modules",
                         "__pycache__", ".github"}


class ReleaseError(Exception):
    pass


def parse(value: str) -> str:
    match = SEMVER.match(value or "")
    if not match:
        raise ReleaseError(f"not a semantic version: {value!r}")
    return f"{match[1]}.{match[2]}.{match[3]}{match[4] or ''}"


def declared(root: Path = ROOT) -> dict[str, str]:
    """Every place that declares the product version."""
    found = {}
    project = PROJECT_VERSION.search((root / "pyproject.toml").read_text(encoding="utf-8"))
    if project:
        found["pyproject.toml"] = project[2]
    for package in ("electron", "vscode"):
        directory = root / "packaging" / package
        if (directory / "package.json").is_file():
            found[f"packaging/{package}/package.json"] = json.loads((directory / "package.json").read_text(encoding="utf-8"))["version"]
        if (directory / "package-lock.json").is_file():
            lock = json.loads((directory / "package-lock.json").read_text(encoding="utf-8"))
            found[f"packaging/{package}/package-lock.json"] = lock.get("packages", {}).get("", {}).get("version", lock.get("version"))
    return found


def current(root: Path = ROOT) -> str:
    return declared(root)["pyproject.toml"]


def set_version(value: str, root: Path = ROOT) -> str:
    version = parse(value)
    path = root / "pyproject.toml"
    text = path.read_text(encoding="utf-8")
    text, count = PROJECT_VERSION.subn(lambda m: f"{m[1]}{version}{m[3]}", text, count=1)
    if count != 1:
        raise ReleaseError("no version line in pyproject.toml")
    path.write_text(text, encoding="utf-8")
    for package in ("electron", "vscode"):
        directory = root / "packaging" / package
        for name in ("package.json", "package-lock.json"):
            file = directory / name
            if not file.is_file():
                continue
            data = json.loads(file.read_text(encoding="utf-8"))
            data["version"] = version
            if "" in data.get("packages", {}):
                data["packages"][""]["version"] = version
            file.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return version


def check(tag: str, root: Path = ROOT) -> str:
    version = parse(tag)
    wrong = {where: found for where, found in declared(root).items() if found != version}
    if wrong:
        raise ReleaseError(f"tag {tag} does not match: " + ", ".join(f"{w} has {v}" for w, v in wrong.items())
                           + f" (run: python tools/release.py version {version})")
    return version


def _tracked(repo: Path, paths: list[str]) -> list[str] | None:
    """The files git tracks under `paths` (None outside a git checkout): an archive never picks up local files."""
    try:
        out = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(repo), "ls-files", "-z", "--", *paths],
                             capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [name for name in out.decode().split("\0") if name]


def _walk(base: Path, skip: set[str]) -> list[str]:
    return sorted(str(p.relative_to(base)) for p in base.rglob("*")
                  if p.is_file() and not (skip & set(p.relative_to(base).parts)) and p.suffix != ".pyc")


def _files(repo: Path, items: list[str], skip: set[str]) -> list[str]:
    tracked = _tracked(repo, items)
    if tracked is None:
        tracked = [f"{item}/{name}" if (repo / item).is_dir() else item
                   for item in items if (repo / item).exists()
                   for name in (_walk(repo / item, skip) if (repo / item).is_dir() else [""])]
        tracked = [name.rstrip("/") for name in tracked]
    return [name for name in tracked if not (skip & set(Path(name).parts)) and (repo / name).is_file()]


def server_archive(root: Path = ROOT, output: Path | None = None) -> Path:
    version = current(root)
    name = f"embeddyn-server-{version}"
    output = output or root / "release"
    output.mkdir(parents=True, exist_ok=True)
    target = output / f"{name}.tar.gz"
    with tarfile.open(target, "w:gz") as archive:
        for file in _files(root, SERVER_ITEMS, SKIP):
            archive.add(root / file, arcname=f"{name}/{file}")
        pins = root / "externals" / "pin_configurator"
        if (pins / "run.py").is_file():
            for file in _files(pins, ["."], PIN_CONFIGURATOR_SKIP):
                archive.add(pins / file, arcname=f"{name}/externals/pin_configurator/{file}")
        else:
            print("note: externals/pin_configurator is not checked out; the archive has no pin configurator",
                  file=sys.stderr)
        chsm = root / "externals" / "chsm" / "chsm"      # the States workspace: only the Python package
        if chsm.is_dir():
            for file in _files(chsm, ["."], SKIP):
                archive.add(chsm / file, arcname=f"{name}/externals/chsm/chsm/{file}")
    return target


def wheel(root: Path = ROOT, output: Path | None = None) -> Path:
    output = output or root / "release"
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "--no-build-isolation", "-w", str(output), str(root)],
                   check=True)
    return max(output.glob(f"embeddyn-{current(root)}-*.whl"), key=lambda p: p.stat().st_mtime)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("version", help="print, set or check the version")
    p.add_argument("value", nargs="?")
    p.add_argument("--check", metavar="TAG")
    p.add_argument("--prerelease", action="store_true", help="print true/false: is the version a pre-release")
    sub.add_parser("server", help="the server archive")
    sub.add_parser("wheel", help="the Python wheel")
    args = parser.parse_args(argv)
    try:
        if args.command == "version":
            if args.check:
                print(f"version {check(args.check)} matches {args.check}")
            elif args.value:
                print(f"version set to {set_version(args.value)}")
            elif args.prerelease:
                print("true" if "-" in current() else "false")
            else:
                print(current())
        elif args.command == "server":
            print(server_archive().relative_to(ROOT))
        elif args.command == "wheel":
            print(wheel().relative_to(ROOT))
    except ReleaseError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
