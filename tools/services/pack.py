#!/usr/bin/env python3
"""Pack a built tool into the archive `embeddyn services install` takes (see embeddyn/services.py).

    python tools/services/pack.py NAME FOLDER --out DIR [--version V] [--platform P] [--source TEXT] [--skip GLOB]

FOLDER is laid out as the service's folder will be once installed: the paths the catalog names for the service
(``bin/openocd``, ``renode``, ``apps/server/dist/index.js``…) must be in it, and the packing stops if one is not, so a
release never ships an archive the Lab cannot use. A ``service.json`` with the name, version, platform and
``--source`` (what it was built from) is added. Linux archives are tar.gz (modes and links kept), Windows ones zip.
"""
from __future__ import annotations

import argparse
import fnmatch
import io
import json
import os
import sys
import tarfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from embeddyn import services  # noqa: E402

# what a built tree carries that an installed one does not need
SKIP = [".git", ".github", "*.pyc", "__pycache__", ".cache", ".turbo", "node_modules/.cache", "*.map.gz",
        "node_modules/electron/dist", "node_modules/.pnpm/electron@*/node_modules/electron/dist"]


# what each web tool's Lab class starts or serves (gui/hdl.py, harness.py, uidesign.py, programmers.py, pins.py)
MARKERS = {
    "openhdl": ["apps/server/dist/index.js", "apps/web/dist/index.html", "pnpm-workspace.yaml", "apps/server/package.json"],
    "routecore": ["apps/studio/server/main.mjs", "packages/harness-editor-core/dist/index.js", "apps/studio/public/js/main.js"],
    "uidesigner": ["launch-designer.mjs", "standalone/index.html"],
    "openocd-studio": ["dist-electron/server.mjs", "dist/index.html"],
    "openfpgaloader": ["gui/dist/electron-backend/server.mjs", "gui/dist/public/index.html"],
    "pin-configurator": ["app/run.py"],
    "fpga-tools": ["bin/yosys{exe}", "bin/nextpnr-ice40{exe}"],
}


def expected(name: str, platform: str) -> list[str]:
    """The paths the catalog promises for this service on this platform."""
    service = services.BY_NAME[name]
    exe = ".exe" if platform.startswith("windows") else ""
    windows = platform.startswith("windows")
    fixed = {"EMBEDDYN_NODE": "node.exe" if windows else "bin/node",
             "PIN_CONFIGURATOR_PYTHON": "python/python.exe" if windows else "python/bin/python3",
             }
    paths = []
    for variable, relative in service.env.items():
        if relative == ".":
            continue
        for key, value in fixed.items():                         # the catalog is written for the running OS
            if variable == key or (key == "EMBEDDYN_NODE" and variable.endswith("_NODE")):
                relative = value
        paths.append(relative.replace("{exe}", exe))
    paths += [p for p in service.path if p != "."]
    paths += [m.replace("{exe}", exe) for m in MARKERS.get(name, [])]
    return paths


def skipped(relative: str, patterns: list[str]) -> bool:
    parts = relative.split("/")
    for pattern in patterns:
        if "/" in pattern:
            if fnmatch.fnmatch(relative, pattern) or fnmatch.fnmatch(relative, f"*/{pattern}") or \
                    any(fnmatch.fnmatch("/".join(parts[:i]), pattern) or fnmatch.fnmatch("/".join(parts[:i]), f"*/{pattern}")
                        for i in range(1, len(parts) + 1)):
                return True
        elif any(fnmatch.fnmatch(part, pattern) for part in parts):
            return True
    return False


def walk(folder: Path, patterns: list[str]):
    for directory, dirs, files in os.walk(folder, followlinks=False):
        here = Path(directory)
        rel_dir = here.relative_to(folder).as_posix()
        keep = []
        for d in sorted(dirs):
            rel = d if rel_dir == "." else f"{rel_dir}/{d}"
            if skipped(rel, patterns):
                continue
            if (here / d).is_symlink():
                yield rel, here / d
            else:
                keep.append(d)
        dirs[:] = keep
        for f in sorted(files):
            rel = f if rel_dir == "." else f"{rel_dir}/{f}"
            if not skipped(rel, patterns):
                yield rel, here / f


def pack(name: str, folder: Path, out: Path, release: str, platform: str, source: str, patterns: list[str]) -> Path:
    if name not in services.BY_NAME:
        raise SystemExit(f"no service {name!r}: {', '.join(services.BY_NAME)}")
    missing = [p for p in expected(name, platform) if not (folder / p).exists()]
    if missing:
        raise SystemExit(f"{name}: {folder} lacks {', '.join(missing)}: the Lab would not find the tool")
    meta = json.dumps({"name": name, "version": release, "platform": platform, "source": source,
                       "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1).encode() + b"\n"
    out.mkdir(parents=True, exist_ok=True)
    target = out / services.archive_name(name, release, platform)
    count = 0
    if target.suffix == ".zip":
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for rel, path in walk(folder, patterns):
                if path.is_symlink():
                    path = path.resolve()
                    if path.is_dir():
                        continue
                z.write(path, rel)
                count += 1
            z.writestr("service.json", meta)
    else:
        with tarfile.open(target, "w:gz", compresslevel=6) as t:
            for rel, path in walk(folder, patterns):
                info = t.gettarinfo(str(path), rel)
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                if info.isreg():
                    with path.open("rb") as f:
                        t.addfile(info, f)
                else:
                    t.addfile(info)
                count += 1
            info = tarfile.TarInfo("service.json")
            info.size, info.mtime, info.mode = len(meta), int(time.time()), 0o644
            t.addfile(info, io.BytesIO(meta))
    print(f"{target}  {count} files, {target.stat().st_size >> 20} MB")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--version", default=None, help="default: this checkout's")
    parser.add_argument("--platform", default=None, help="linux-x86_64 or windows-x86_64 (default: this machine)")
    parser.add_argument("--source", default="", help="what it was built from, kept in service.json")
    parser.add_argument("--skip", action="append", default=[], help="another glob to leave out")
    a = parser.parse_args()
    pack(a.name, a.folder.resolve(), a.out, a.version or services.version(), a.platform or services.platform_tag(),
         a.source, SKIP + a.skip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
