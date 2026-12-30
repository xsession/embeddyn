#!/usr/bin/env python3
"""Build one outside tool into its `embeddyn services` archive (the Services workflow runs one per tool and OS).

    python tools/services/build.py NAME --out DIR [--platform P] [--version V] [--work DIR] [--prebuilt DIR]

Tools from upstream releases (node, arm-gcc, fpga-tools, ngspice) are downloaded at the pinned version below and
checked against the SHA-256 their publisher gives (SHASUMS256.txt, the .sha file, or the GitHub release's asset
digest) before they are unpacked; they can be built for either platform from Linux. The others are built here from the
submodule this checkout pins, so build them on the OS they are for:

    renode, openocd (Windows: in Docker, from Linux), gdb-mcu, openfpgaloader, pin-configurator,
    openhdl, routecore, uidesigner, openocd-studio, solidcraft, system-monitor

--prebuilt DIR starts from a folder a step before made (on Windows the MSYS2 shell builds gdb-mcu and openFPGALoader
and copies their DLLs; this script then adds the rest and packs). The archive goes to --out (see pack.py).
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from embeddyn import services  # noqa: E402
import pack  # noqa: E402

NODE = "v24.24.0"                                           # LTS
ARM_GCC = "15.2.1-1.1"                                      # xPack GNU Arm Embedded GCC (with GDB)
OSS_CAD = "2026-12-20"                                      # YosysHQ OSS CAD Suite build
PYTHON = ("20261215", "3.12.16")                            # astral-sh python-build-standalone
NGSPICE = ("47", "5BF5EEC7DB989F74849CDB32F7DF62693F4F149CCEEEBCBD222EB35C2BB821EB")   # = install-ngspice-windows.ps1
NGSPICE_PROGRAM = "59225971BD68CDD1199443649AA4615A9E6D684933F205AB49006A3942518F5A"        # same version, the archive of the program

NGSPICE_NEEDS = ("sndfile.dll", "samplerate.dll")

EXTERNALS = ROOT / "externals"
WINDOWS_HOST = os.name == "nt"


def annotate(title: str, lines: list[str]) -> None:
    """In GitHub Actions: an error annotation with the output's last lines, which the public API shows without the
    sign-in the job logs need."""
    if os.environ.get("GITHUB_ACTIONS"):
        text = "\n".join(lines[-60:])[-6000:]
        text = text.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        print(f"::error title={title}::{text}", flush=True)


def run(command: list[str] | str, cwd: Path | None = None, env: dict | None = None, shell: bool = False) -> None:
    shown = command if isinstance(command, str) else " ".join(map(str, command))
    print("+", shown, flush=True)
    tail: collections.deque[str] = collections.deque(maxlen=80)
    process = subprocess.Popen(command, cwd=cwd, env={**os.environ, **(env or {})}, shell=shell, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    assert process.stdout is not None
    for line in process.stdout:
        sys.stdout.write(line)
        tail.append(line.rstrip("\n"))
    if process.wait() != 0:
        annotate(f"{shown[:120]} failed ({process.returncode})", list(tail))
        raise subprocess.CalledProcessError(process.returncode, command)


def tool(name: str) -> str:
    """A program on PATH (npm and corepack are .cmd files on Windows, which subprocess does not find by name)."""
    found = shutil.which(name) or shutil.which(f"{name}.cmd")
    if not found:
        raise SystemExit(f"{name} is not on PATH")
    return found


def bash() -> str:
    """Git Bash on Windows (a plain "bash" is WSL's, in System32, which comes first in the search), else bash."""
    if WINDOWS_HOST:
        roots = []
        git = shutil.which("git")
        if git:                                    # …\Git\cmd\git.exe, …\Git\bin\git.exe or …\Git\mingw64\bin\git.exe
            roots += list(Path(git).resolve().parents)[:3]
        roots += [Path(os.environ.get(v, "")) / "Git" for v in ("ProgramFiles", "ProgramW6432", "LOCALAPPDATA")]
        for root in roots:
            for candidate in (root / "bin" / "bash.exe", root / "usr" / "bin" / "bash.exe"):
                if candidate.is_file():
                    return str(candidate)
        raise SystemExit(f"Git Bash is needed: install Git for Windows (looked in {', '.join(map(str, roots))})")
    return "bash"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, target: Path) -> Path:
    print(f"downloading {url}", flush=True)
    request = urllib.request.Request(url, headers={"User-Agent": "embeddyn-services-build"})
    with urllib.request.urlopen(request, timeout=120, context=services.web_trust()) as response, target.open("wb") as out:
        shutil.copyfileobj(response, out, 1 << 20)
    return target


def checked(path: Path, expected: str) -> Path:
    got = sha256(path)
    if got.lower() != expected.lower():
        raise SystemExit(f"{path.name}: SHA-256 {got} is not the published {expected}")
    print(f"{path.name}: SHA-256 checked", flush=True)
    return path


def github_digest(repo: str, tag: str, name: str) -> str:
    """The SHA-256 GitHub keeps for a release asset."""
    request = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/tags/{tag}",
                                     headers={"User-Agent": "embeddyn-services-build", "Accept": "application/vnd.github+json",
                                              **({"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}
                                                 if os.environ.get("GITHUB_TOKEN") else {})})
    with urllib.request.urlopen(request, timeout=60, context=services.web_trust()) as response:
        release = json.load(response)
    for asset in release["assets"]:
        if asset["name"] == name:
            digest = asset.get("digest") or ""
            if not digest.startswith("sha256:"):
                raise SystemExit(f"{repo} {tag}: {name} has no SHA-256 digest")
            return digest.split(":", 1)[1]
    raise SystemExit(f"{repo} {tag}: no asset {name}")


def unpack(archive: Path, target: Path) -> Path:
    """Unpack and return the one folder inside, if there is just one."""
    target.mkdir(parents=True, exist_ok=True)
    name = archive.name
    if name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            z.extractall(target)
    elif name.endswith((".tar.gz", ".tgz", ".tar.xz")):
        with tarfile.open(archive) as t:
            t.extractall(target, **({"filter": "tar"} if hasattr(tarfile, "data_filter") else {}))
    elif name.endswith(".7z"):
        run(["7z", "x", "-y", f"-o{target}", str(archive)])
    else:
        raise SystemExit(f"cannot unpack {name}")
    inside = list(target.iterdir())
    return inside[0] if len(inside) == 1 and inside[0].is_dir() else target


def bundle_libs(binaries: list[Path], lib: Path) -> None:
    """Linux: copy the shared libraries the programs need beyond the C library into lib/ and point them there, so they
    run on a desktop without the -dev packages (libusb, hidapi, libftdi, gmp, mpfr…)."""
    system = ("linux-vdso", "ld-linux", "libc.so", "libm.so", "libdl.so", "libpthread.so", "librt.so", "libgcc_s.so",
              "libstdc++.so", "libudev.so")                  # libudev must match the running udev
    lib.mkdir(parents=True, exist_ok=True)
    binaries = [b for b in binaries if b.read_bytes()[:4] == b"\x7fELF"]      # not the shell and Python scripts
    for binary in binaries:
        listing = subprocess.run(["ldd", str(binary)], capture_output=True, text=True).stdout
        if "not a dynamic executable" in listing or not listing:
            continue
        for line in listing.splitlines():
            parts = line.split("=>")
            if len(parts) != 2 or not parts[1].strip().startswith("/"):
                continue
            path = Path(parts[1].split("(")[0].strip())
            if not path.name.startswith(system):
                shutil.copy2(path, lib / path.name)
        relative = os.path.relpath(lib, binary.parent)
        run(["patchelf", "--set-rpath", f"$ORIGIN/{relative}", str(binary)])
    for library in lib.iterdir():                                 # what we copied: an install's lib/ has more (udev rules)
        if library.is_file() and ".so" in library.name and library.read_bytes()[:4] == b"\x7fELF":
            run(["patchelf", "--set-rpath", "$ORIGIN", str(library)])


def commit(path: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def copy_tree(source: Path, target: Path, skip: tuple[str, ...] = (".git",)) -> None:
    shutil.copytree(services.long_path(source), services.long_path(target), symlinks=True, ignore=shutil.ignore_patterns(*skip), dirs_exist_ok=True)


# -- the recipes: each fills `stage` (the service folder) and returns what it was built from ----------------------
def node(stage: Path, platform: str, work: Path) -> str:
    file = f"node-{NODE}-{'win-x64.zip' if platform.startswith('windows') else 'linux-x64.tar.xz'}"
    sums = fetch(f"https://nodejs.org/dist/{NODE}/SHASUMS256.txt", work / "SHASUMS256.txt").read_text()
    expected = next(line.split()[0] for line in sums.splitlines() if line.endswith(f"  {file}"))
    folder = unpack(checked(fetch(f"https://nodejs.org/dist/{NODE}/{file}", work / file), expected), work / "node")
    copy_tree(folder, stage)
    return f"Node.js {NODE} ({file})"


def arm_gcc(stage: Path, platform: str, work: Path) -> str:
    file = f"xpack-arm-none-eabi-gcc-{ARM_GCC}-{'win32-x64.zip' if platform.startswith('windows') else 'linux-x64.tar.gz'}"
    base = f"https://github.com/xpack-dev-tools/arm-none-eabi-gcc-xpack/releases/download/v{ARM_GCC}"
    expected = fetch(f"{base}/{file}.sha", work / f"{file}.sha").read_text().split()[0]
    copy_tree(unpack(checked(fetch(f"{base}/{file}", work / file), expected), work / "gcc"), stage)
    return f"xPack GNU Arm Embedded GCC {ARM_GCC}"


def fpga_tools(stage: Path, platform: str, work: Path) -> str:
    stamp = OSS_CAD.replace("-", "")
    file = f"oss-cad-suite-{'windows-x64' if platform.startswith('windows') else 'linux-x64'}-{stamp}.tgz"
    url = f"https://github.com/YosysHQ/oss-cad-suite-build/releases/download/{OSS_CAD}/{file}"
    archive = checked(fetch(url, work / file), github_digest("YosysHQ/oss-cad-suite-build", OSS_CAD, file))
    copy_tree(unpack(archive, work / "suite"), stage)
    return f"YosysHQ OSS CAD Suite {OSS_CAD}"


def ngspice(stage: Path, platform: str, work: Path) -> str:
    if not platform.startswith("windows"):
        raise SystemExit("ngspice is packed for Windows only: on Linux it is the distribution's libngspice0")
    version, expected = NGSPICE
    file, program = f"ngspice-{version}_dll_64.7z", f"ngspice-{version}_64.7z"
    source = f"https://downloads.sourceforge.net/project/ngspice/ng-spice-rework/{version}"
    archive = checked(fetch(f"{source}/{file}", work / file), expected)
    folder = work / "ngspice"
    unpack(archive, folder)
    # ngspice.dll does not load without these two, which only the archive of the program has
    archive = checked(fetch(f"{source}/{program}", work / program), NGSPICE_PROGRAM)
    run(["7z", "e", "-y", f"-o{folder / 'Spice64_dll' / 'dll-vs'}", str(archive), *(f"Spice64/bin/{name}" for name in NGSPICE_NEEDS)])
    copy_tree(folder, stage)
    return f"ngspice {version} ({file}, {program})"


def own_python(stage: Path, platform: str, work: Path) -> tuple[Path, str]:
    """A Python of the service's own in stage/python, and its version."""
    release, version = PYTHON
    triple = "x86_64-pc-windows-msvc" if platform.startswith("windows") else "x86_64-unknown-linux-gnu"
    file = f"cpython-{version}+{release}-{triple}-install_only.tar.gz"
    url = f"https://github.com/astral-sh/python-build-standalone/releases/download/{release}/{file}"
    archive = checked(fetch(url, work / file), github_digest("astral-sh/python-build-standalone", release, file))
    unpack(archive, stage)                                       # → stage/python
    return stage / ("python/python.exe" if platform.startswith("windows") else "python/bin/python3"), f"Python {version} ({release})"


def pip_install(python: Path, *what: str) -> None:
    run([str(python), "-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check", *what])


def committed(source: Path, target: Path, work: Path, *paths: str) -> None:
    """The committed files of a submodule (only ``paths``, when given) in ``target``."""
    tar = work / "source.tar"
    run(["git", "-C", str(source), "archive", "--format=tar", "-o", str(tar), "HEAD", *paths])
    with tarfile.open(tar) as t:
        t.extractall(target, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def pin_configurator(stage: Path, platform: str, work: Path) -> str:
    python, version = own_python(stage, platform, work)
    source = EXTERNALS / "pin_configurator"
    pip_install(python, "-r", str(source / "requirements.txt"))
    committed(source, stage / "app", work)
    return f"pin_configurator {commit(source)}, {version}"


def pyontrust(stage: Path, platform: str, work: Path) -> str:
    python, version = own_python(stage, platform, work)
    source = EXTERNALS / "pyontrust"
    pip_install(python, "flask>=3.1", "numpy>=2.0", "scipy>=1.13", "pandas>=2.2", "matplotlib>=3.9", "pyserial>=3.5",
                "python-can>=4.4", "opencv-python-headless>=4.10", "scikit-image>=0.24")
    # not its vendor packages (WaveForms, datasheets): 200 MB that are not ours to pass on
    committed(source, stage / "app", work, "src", "tools/lab_bench", "data", "pyproject.toml", "README.md")
    return f"pyontrust {commit(source)}, {version}"


def renode(stage: Path, platform: str, work: Path) -> str:
    run([bash(), str(ROOT / "tools" / "renode" / "build-embeddyn.sh")])
    built = EXTERNALS / "renode" / "output" / "embeddyn-renode"
    copy_tree(built, stage)
    return f"embeddyn Renode fork {commit(EXTERNALS / 'renode')}"


def openocd(stage: Path, platform: str, work: Path) -> str:
    source = EXTERNALS / "openocd"
    if platform.startswith("windows"):                       # the fork's own static MinGW build, in Docker
        run(["docker", "buildx", "bake", "-f", "docker/docker-bake.hcl", "windows-x86_64"], cwd=source)
        copy_tree(unpack(source / "artifacts" / "windows" / "openocd-windows-x86_64.zip", work / "ocd"), stage)
        return f"embeddyn OpenOCD fork {commit(source)} (MinGW, static)"
    src = subprocess.run(["sh", str(source / "docker" / "scripts" / "prepare-openocd-source.sh"), str(source)],
                         capture_output=True, text=True, check=True).stdout.strip().splitlines()[-1]
    build = work / "build"
    run(["cmake", "-S", src, "-B", str(build), "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_INSTALL_PREFIX={stage}"])
    run(["cmake", "--build", str(build), "--parallel", str(os.cpu_count() or 2)])
    run(["cmake", "--install", str(build)])
    bundle_libs([stage / "bin" / "openocd"], stage / "lib")
    run([str(stage / "bin" / "openocd"), "--version"])
    return f"embeddyn OpenOCD fork {commit(source)}"


def gdb_mcu(stage: Path, platform: str, work: Path) -> str:
    run([bash(), str(ROOT / "tools" / "gdb-mcu" / "build.sh"), str(work / "gdb")])
    copy_tree(work / "gdb" / "inst", stage)
    bundle_libs(sorted(p for p in (stage / "bin").iterdir() if p.is_file() and not p.is_symlink()), stage / "lib")
    return f"binutils-gdb with externals/patches/binutils-gdb ({commit(ROOT)})"


def node_build(folder: Path, *commands: list[str], env: dict | None = None) -> None:
    for command in commands:
        run(command, cwd=folder, env={"ELECTRON_SKIP_BINARY_DOWNLOAD": "1", "PUPPETEER_SKIP_DOWNLOAD": "1", **(env or {})})


def openfpgaloader(stage: Path, platform: str, work: Path) -> str:
    source = EXTERNALS / "openFPGALoader"
    if not (stage / "bin").is_dir():                           # Linux; on Windows MSYS2 built it into --prebuilt
        build = work / "build"
        run(["cmake", "-S", str(source), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release", "-DENABLE_OPTIM=ON",
             f"-DCMAKE_INSTALL_PREFIX={stage}"])
        run(["cmake", "--build", str(build), "--parallel", str(os.cpu_count() or 2)])
        run(["cmake", "--install", str(build)])
        bundle_libs([stage / "bin" / "openFPGALoader"], stage / "lib")
    gui = source / "gui"
    node_build(gui, [tool("npm"), "ci"], [tool("npm"), "run", "build"])
    copy_tree(gui, stage / "gui", skip=(".git", "tests", "uploads"))
    return f"embeddyn openFPGALoader fork {commit(source)}"


def openhdl(stage: Path, platform: str, work: Path) -> str:
    source = EXTERNALS / "openhdl-designer"
    pnpm, env = [tool("corepack"), "pnpm"], {"COREPACK_ENABLE_DOWNLOAD_PROMPT": "0", "CI": "true"}
    node_build(source, [*pnpm, "install", "--frozen-lockfile"], [*pnpm, "build"], env=env)
    copy_tree(source, stage, skip=(".git", "tests", "docs", "node_modules"))
    # The archive gets only what the server runs with, in one flat folder: pnpm's own layout is made of links, which on
    # Windows an archive holds as copies (70 000 files, over 260 characters deep, and packages that miss each other).
    node_build(stage, [*pnpm, "--filter", "@openhdl/server...", "install", "--prod", "--frozen-lockfile", "--offline"],
               env={**env, "npm_config_node_linker": "hoisted"})
    return f"OpenHDL Designer {commit(source)}"


def routecore(stage: Path, platform: str, work: Path) -> str:
    source = EXTERNALS / "route_core"
    run(["git", "submodule", "update", "--init", "--depth", "1", "references/editor-core"], cwd=source)
    node_build(source, [tool("npm"), "ci"], [tool("npm"), "run", "build"])
    copy_tree(source, stage, skip=(".git", "tests", "docs"))
    return f"RouteCore {commit(source)}"


def uidesigner(stage: Path, platform: str, work: Path) -> str:
    source = EXTERNALS / "astro_ui_designer"                  # plain files, no build and no dependencies
    copy_tree(source, stage, skip=(".git", "tests", "docs", "electron"))      # its server uses vscode-extension/lib
    return f"Universal UI Designer {commit(source)}"


def openocd_studio(stage: Path, platform: str, work: Path) -> str:
    gui = EXTERNALS / "openocd" / "gui"
    node_build(gui, [tool("npm"), "ci"], [tool("npx"), "vite", "build"], [tool("node"), "scripts/build-electron.mjs"])
    copy_tree(gui, stage, skip=(".git", "tests", "uploads"))
    return f"OpenOCD Studio {commit(EXTERNALS / 'openocd')}"


def solidcraft(stage: Path, platform: str, work: Path) -> str:
    source = EXTERNALS / "solidcraft"
    exe = ".exe" if platform.startswith("windows") else ""
    run(["cargo", "build", "--release", "-p", "solidcraft", "-p", "solidcraft-cli"], cwd=source)
    run(["cargo", "build", "--release", "-p", "solidcraft-multiphysics", "--bin", "blower-tool"], cwd=source)
    solver = source / "companion" / "cfd-solvers-rs"
    run(["cargo", "build", "--release", "--locked", "--target-dir", "target"], cwd=solver)
    (stage / "bin").mkdir(parents=True, exist_ok=True)
    for built in (source / "target" / "release" / f"solidcraft{exe}", source / "target" / "release" / f"solidcraft-cli{exe}",
                  source / "target" / "release" / f"blower-tool{exe}",
                  solver / "target" / "release" / f"cfd-solve{exe}"):
        shutil.copy2(built, stage / "bin" / built.name)
    return f"SolidCraft {commit(source)}"


def system_monitor(stage: Path, platform: str, work: Path) -> str:
    source = EXTERNALS / "system_monitor"
    exe = ".exe" if platform.startswith("windows") else ""
    run(["cargo", "build", "--release", "--locked", "--target-dir", str(work / "target")], cwd=source)
    (stage / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "target" / "release" / f"system-monitor{exe}", stage / "bin")
    return f"System Monitor {commit(source)}"


RECIPES = {"node": node, "arm-gcc": arm_gcc, "fpga-tools": fpga_tools, "ngspice": ngspice,
           "pin-configurator": pin_configurator, "pyontrust": pyontrust, "renode": renode, "openocd": openocd, "gdb-mcu": gdb_mcu,
           "openfpgaloader": openfpgaloader, "openhdl": openhdl, "routecore": routecore, "uidesigner": uidesigner,
           "openocd-studio": openocd_studio, "solidcraft": solidcraft, "system-monitor": system_monitor}
CROSS = {"node", "arm-gcc", "fpga-tools", "ngspice"}            # downloaded: any host can pack them for any platform


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("name", choices=sorted(RECIPES))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--platform", default=None)
    parser.add_argument("--version", default=None)
    parser.add_argument("--work", type=Path, default=None, help="scratch folder (default: a temporary one)")
    parser.add_argument("--prebuilt", type=Path, default=None, help="start the service folder from this one")
    a = parser.parse_args()
    platform = a.platform or services.platform_tag()
    if a.name not in CROSS and platform != services.platform_tag() and not (a.name == "openocd" and platform.startswith("windows")):
        raise SystemExit(f"{a.name} is built on the OS it is for: run this on {platform}")
    assert set(RECIPES) == set(services.BY_NAME), "a service without a recipe"
    work = a.work or Path(tempfile.mkdtemp(prefix=f"svc-{a.name}-"))
    work.mkdir(parents=True, exist_ok=True)
    stage = work / "stage"
    shutil.rmtree(stage, ignore_errors=True)
    if a.prebuilt:
        copy_tree(a.prebuilt, stage)
    stage.mkdir(parents=True, exist_ok=True)
    try:
        source = RECIPES[a.name](stage, platform, work)
    except subprocess.CalledProcessError:
        raise                                                    # run() annotated it with the output
    except (SystemExit, Exception) as error:                     # noqa: BLE001 - say why in the annotation, then fail
        import traceback
        annotate(f"{a.name}: {error}"[:120], traceback.format_exc().splitlines())
        raise
    pack.pack(a.name, stage, a.out, a.version or services.version(), platform, source, pack.SKIP)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
