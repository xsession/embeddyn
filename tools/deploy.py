#!/usr/bin/env python3
"""embeddyn standalone builds: the Lab and the CLI as one program that needs no Python, for Linux and Windows.

    python tools/deploy.py build [--target linux|windows] [--onefile] [--package] [--out DIR] [--work DIR] [--clean]
    python tools/deploy.py check                    the spec, installer script, desktop entry and workflow are valid
    python tools/deploy.py smoke PROGRAM            start a built program: CLI, interpreter forms, the Lab over HTTP

`build` freezes packaging/standalone/entry.py with PyInstaller (packaging/standalone/embeddyn.spec) into
OUT/embeddyn/ (a folder with the `embeddyn` executable), and with --onefile also OUT/embeddyn-onefile[.exe].
--package then makes what users install:
  linux    OUT/embeddyn-<version>-linux-x86_64.tar.gz  (unpack, ./install.sh: per user, menu entry)
           OUT/embeddyn-<version>-linux-x86_64.AppImage (when appimagetool is on PATH or in $APPIMAGETOOL)
  windows  OUT/embeddyn-<version>-windows-x64-setup.exe (Inno Setup: iscc on PATH, in $ISCC or the default folder)
           OUT/embeddyn-<version>-windows-x64.zip       (the portable folder)
PyInstaller does not cross-compile: build each target on its own OS (.github/workflows/standalone.yml does).
Renode, OpenOCD, GDB, toolchains and Node.js are not bundled: the Lab finds them through PATH, their environment
variables (RENODE_BIN, OPENOCD_BIN, GDB_BIN, ARM_GCC, EMBEDDYN_NODE, ...) or Lab Settings > Tools.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "packaging" / "standalone"
SPEC = STANDALONE / "embeddyn.spec"
ISS = STANDALONE / "windows" / "embeddyn.iss"
DESKTOP = STANDALONE / "linux" / "embeddyn.desktop"
WORKFLOW = ROOT / ".github" / "workflows" / "standalone.yml"
ICONS = ROOT / "packaging" / "icons"
NAME = "embeddyn"

sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(1, str(ROOT))
import release  # noqa: E402 - the version, declared in pyproject.toml


class DeployError(Exception):
    pass


def host_target() -> str:
    return {"win32": "windows", "linux": "linux"}.get(sys.platform, sys.platform)


def executable(folder: Path, target: str) -> Path:
    return folder / (NAME + (".exe" if target == "windows" else ""))


def freeze(out: Path, work: Path, onefile: bool, clean: bool) -> Path:
    """Run PyInstaller on the spec; returns the built program (or folder program when not onefile)."""
    env = {**os.environ, "EMBEDDYN_DEPLOY_STAGE": str(work / "stage"), "EMBEDDYN_DEPLOY_ONEFILE": "1" if onefile else "0"}
    dist = out if not onefile else work / "onefile-dist"
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", str(dist),
               "--workpath", str(work / ("pyi-onefile" if onefile else "pyi")), str(SPEC)]
    if clean:
        command.append("--clean")
    subprocess.check_call(command, cwd=ROOT, env=env)
    target = host_target()
    if not onefile:
        return executable(out / NAME, target)
    built = executable(dist, target)
    final = out / (NAME + "-onefile" + (".exe" if target == "windows" else ""))
    shutil.move(str(built), final)
    shutil.rmtree(dist, ignore_errors=True)
    return final


def _share(folder: Path) -> None:
    share = folder / "share"
    share.mkdir(exist_ok=True)
    shutil.copy2(DESKTOP, share / "embeddyn.desktop")
    shutil.copy2(ICONS / "512x512.png", share / "embeddyn.png")
    shutil.copy2(ROOT / "packaging" / "linux-packages.sh", share)
    shutil.copy2(ICONS / "embeddyn.svg", share / "embeddyn.svg")


def package_linux(out: Path, work: Path, version: str) -> list[Path]:
    folder = out / NAME
    _share(folder)
    shutil.copy2(STANDALONE / "linux" / "install.sh", folder / "install.sh")
    os.chmod(folder / "install.sh", 0o755)
    machine = platform.machine() or "x86_64"
    stem = f"{NAME}-{version}-linux-{machine}"
    archive = out / f"{stem}.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(folder, arcname=stem)
    made = [archive]

    tool = os.environ.get("APPIMAGETOOL") or shutil.which("appimagetool") or shutil.which("appimagetool-x86_64.AppImage")
    if not tool:
        print("note: appimagetool not found (PATH or $APPIMAGETOOL): no AppImage", file=sys.stderr)
        return made
    appdir = work / "AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    (appdir / "usr" / "lib").mkdir(parents=True)
    shutil.copytree(folder, appdir / "usr" / "lib" / NAME, symlinks=True,
                    ignore=shutil.ignore_patterns("install.sh"))
    shutil.copy2(STANDALONE / "linux" / "AppRun", appdir / "AppRun")
    os.chmod(appdir / "AppRun", 0o755)
    shutil.copy2(DESKTOP, appdir / "embeddyn.desktop")
    shutil.copy2(ICONS / "512x512.png", appdir / "embeddyn.png")
    icons = appdir / "usr" / "share" / "icons" / "hicolor" / "512x512" / "apps"
    icons.mkdir(parents=True)
    shutil.copy2(ICONS / "512x512.png", icons / "embeddyn.png")
    image = out / f"{stem}.AppImage"
    env = {**os.environ, "ARCH": machine, "VERSION": version}
    subprocess.check_call([tool, "--no-appstream", str(appdir), str(image)], env=env)
    shutil.rmtree(appdir, ignore_errors=True)
    return made + [image]


def find_iscc() -> str | None:
    found = os.environ.get("ISCC") or shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        for sub in ("Inno Setup 6", r"Programs\Inno Setup 6"):
            candidate = Path(base or "-") / sub / "ISCC.exe"
            if candidate.is_file():
                return str(candidate)
    return None


def package_windows(out: Path, version: str) -> list[Path]:
    folder = out / NAME
    stem = f"{NAME}-{version}-windows-x64"
    archive = out / f"{stem}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zipped:
        for path in sorted(folder.rglob("*")):
            zipped.write(path, Path(stem) / path.relative_to(folder))
    made = [archive]
    iscc = find_iscc()
    if not iscc:
        print("note: Inno Setup (iscc) not found: no installer; install it or set $ISCC", file=sys.stderr)
        return made
    numeric = re.match(r"\d+\.\d+\.\d+", version)[0]
    subprocess.check_call([iscc, f"/DAppVersion={version}", f"/DAppNumericVersion={numeric}", f"/DSourceDir={folder}",
                           f"/DOutputDir={out}", f"/DRepoDir={ROOT}", str(ISS)])
    return made + [out / f"{stem}-setup.exe"]


def window(folder: Path) -> Path:
    """The Lab's own window (Electron) beside the program; on Windows with embeddyn's icon and name on it."""
    from embeddyn import desktopwindow
    program = desktopwindow.place(folder / "desktop")
    if host_target() != "windows":
        return program                                        # its icon is the menu entry's
    import pefile
    from PyInstaller.compat import win32api
    from PyInstaller.utils.win32 import icon, versioninfo
    icon.CopyIcons_FromIco(str(program), [str(ICONS / "embeddyn.ico")])
    number = tuple(int(n) for n in re.match(r"(\d+)\.(\d+)\.(\d+)", release.current()).groups()) + (0,)
    says = {"CompanyName": "Embeddyn", "FileDescription": "Embeddyn Lab", "FileVersion": release.current(), "InternalName": program.stem,
            "OriginalFilename": program.name, "ProductName": "Embeddyn", "ProductVersion": release.current()}
    text = versioninfo.VSVersionInfo(
        ffi=versioninfo.FixedFileInfo(filevers=number, prodvers=number),
        kids=[versioninfo.StringFileInfo([versioninfo.StringTable("040904B0", [versioninfo.StringStruct(k, v) for k, v in says.items()])]),
              versioninfo.VarFileInfo([versioninfo.VarStruct("Translation", [1033, 1200])])])
    # in English (1033), where Electron keeps its own: PyInstaller's function would add a second one that Windows does not show
    handle = win32api.BeginUpdateResource(str(program), 0)
    win32api.UpdateResource(handle, pefile.RESOURCE_TYPE["RT_VERSION"], 1, text.toRaw(), 1033)
    win32api.EndUpdateResource(handle, 0)
    return program


def build(target: str, out: Path, work: Path, onefile: bool, package: bool, clean: bool) -> list[Path]:
    if target != host_target():
        raise DeployError(f"PyInstaller builds for the OS it runs on: build --target {target} on {target} "
                          f"(this is {host_target()}); CI does both (.github/workflows/standalone.yml)")
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out / NAME, ignore_errors=True)
    made = [freeze(out, work, onefile=False, clean=clean)]
    if onefile:
        made.append(freeze(out, work, onefile=True, clean=False))
    print(f"the Lab's window: {window(out / NAME)}", flush=True)
    if package:
        version = release.current()
        made += package_linux(out, work, version) if target == "linux" else package_windows(out, version)
    return made


# ---------------------------------------------------------------------------------------------------------- check

def windows_modules() -> dict[str, list]:
    """The modules the Windows installer offers, by group: those the finished program can have there."""
    from embeddyn import modules, services
    offered: dict[str, list] = {}
    for m in modules.MODULES:
        there = not m.services or any("windows-x86_64" in services.BY_NAME[n].platforms for n in m.services)
        if m.bundled and there and not m.fixed:
            offered.setdefault(m.group, []).append(m)
    return offered


def components(iss: str) -> str:
    """The installer script with its component list and its list of ticked modules made anew from embeddyn/modules.py."""
    slug = lambda text: re.sub(r"\W+", "_", text.split(" ")[0].lower())      # noqa: E731
    page, ticked = [], []
    for group, members in windows_modules().items():
        page.append(f'Name: "{slug(group)}"; Description: "{group}"; Types: {"full everything custom" if any(m.recommended for m in members) else "everything"}')
        for m in members:
            name = f"{slug(group)}\\{m.id.replace('-', '_')}"
            kind = "Types: full everything custom" if m.recommended else "Types: everything; Flags: dontinheritcheck"
            page.append(f'Name: "{name}"; Description: "{m.title}: {m.about}"; {kind}')
            ticked.append(f"  if WizardIsComponentSelected('{name}') then Result := Result + ' {m.id}';")
    for mark, lines in (("components", page), ("ticked", ticked)):
        begin, end = f"modules.py: {mark}\n", f"modules.py: end of {mark}\n"
        head, rest = iss.split(begin, 1)
        middle, tail = rest.split(end, 1)
        comment = middle[middle.rfind("\n") + 1:]                         # the "; " or "// " before the end mark
        iss = head + begin + "\n".join(lines) + "\n" + comment + end + tail
    return iss


def check() -> list[str]:
    """Problems with the deploy files that can be found without building ([] when all is well)."""
    problems = []
    try:
        compile(SPEC.read_text(encoding="utf-8"), str(SPEC), "exec")
    except SyntaxError as error:
        problems.append(f"{SPEC.name}: {error}")
    compile((STANDALONE / "entry.py").read_text(encoding="utf-8"), "entry.py", "exec")

    iss = ISS.read_text(encoding="utf-8")
    sections = set(re.findall(r"(?m)^\[(\w+)\]", iss))
    for needed in ("Setup", "Files", "Icons", "Tasks", "Code"):
        if needed not in sections:
            problems.append(f"{ISS.name}: no [{needed}] section")
    for setting in ("PrivilegesRequired=lowest", r"DefaultDirName={localappdata}\Programs\Embeddyn",
                    "{uninstallexe}", "{group}\\Embeddyn Lab"):
        if setting not in iss:
            problems.append(f"{ISS.name}: missing {setting}")
    if components(iss) != iss:
        problems.append(f"{ISS.name}: its modules are not those of embeddyn/modules.py: run `python tools/deploy.py components`")
    for define in re.findall(r"\{#(\w+)\}", iss):
        if not re.search(rf"(?m)^\s*#(ifndef|define)\s+{define}\b", iss):
            problems.append(f"{ISS.name}: {{#{define}}} is never defined")
    code = iss.split("[Code]", 1)[-1]
    if len(re.findall(r"\bbegin\b", code)) != len(re.findall(r"\bend;", code)):
        problems.append(f"{ISS.name}: unbalanced begin/end in [Code]")
    iscc = find_iscc()
    if iscc and not problems:                         # on Windows (or with $ISCC): a real compile, output thrown away
        import tempfile
        with tempfile.TemporaryDirectory() as empty:
            (Path(empty) / "embeddyn.exe").write_bytes(b"")
            result = subprocess.run([iscc, "/Q", f"/DSourceDir={empty}", f"/DOutputDir={empty}", f"/DRepoDir={ROOT}",
                                     str(ISS)], capture_output=True, text=True)
            if result.returncode:
                problems.append(f"{ISS.name}: iscc failed: {result.stdout}{result.stderr}")

    desktop = DESKTOP.read_text(encoding="utf-8")
    for key in ("Type=Application", "Exec=embeddyn", "Icon=embeddyn", "Name="):
        if key not in desktop:
            problems.append(f"{DESKTOP.name}: missing {key}")
    validator = shutil.which("desktop-file-validate")
    if validator:
        result = subprocess.run([validator, str(DESKTOP)], capture_output=True, text=True)
        if result.returncode or result.stdout.strip():
            problems.append(f"{DESKTOP.name}: {result.stdout.strip() or result.stderr.strip()}")
    for script in (STANDALONE / "linux" / "install.sh", STANDALONE / "linux" / "AppRun"):
        if not os.access(script, os.X_OK) and os.name != "nt":
            problems.append(f"{script.name} is not executable")
        if shutil.which("sh") and subprocess.run(["sh", "-n", str(script)]).returncode:
            problems.append(f"{script.name}: shell syntax error")

    try:
        import yaml
        flow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        jobs = flow.get("jobs", {})
        runners = json.dumps(jobs)
        if "windows" not in runners or "ubuntu" not in runners:
            problems.append(f"{WORKFLOW.name}: needs a Linux and a Windows runner")
        if "tools/deploy.py build" not in runners or "tools/deploy.py smoke" not in runners:
            problems.append(f"{WORKFLOW.name}: must build and smoke-test with tools/deploy.py")
    except ImportError:
        pass
    for path in (ICONS / "512x512.png", ICONS / "embeddyn.svg", ICONS / "embeddyn.ico", ROOT / "LICENSE"):
        if not path.is_file():
            problems.append(f"missing {path.relative_to(ROOT)}")
    return problems


# ---------------------------------------------------------------------------------------------------------- smoke

def _run(program: Path, *args: str, timeout: float = 120, env: dict | None = None) -> str:
    result = subprocess.run([str(program), *args], capture_output=True, text=True, timeout=timeout, env=env,
                            stdin=subprocess.DEVNULL)
    if result.returncode:
        raise DeployError(f"{program.name} {' '.join(args)} exited {result.returncode}:\n{result.stdout}{result.stderr}")
    return result.stdout


# On Windows the C++ runtime in use has to be the bundled one: the computer that tests has its own, a user's may have none.
MECHANISM = """
import os, sys, mujoco
model = mujoco.MjModel.from_xml_string('<mujoco><worldbody><body><joint type="hinge" axis="0 1 0"/><geom size=".1" pos=".5 0 0"/></body></worldbody></mujoco>')
data = mujoco.MjData(model)
for _ in range(50): mujoco.mj_step(model, data)
assert data.qpos[0] != 0
if os.name == 'nt':
    import ctypes
    kernel, name = ctypes.WinDLL('kernel32'), ctypes.create_unicode_buffer(1024)
    kernel.GetModuleHandleW.restype, kernel.GetModuleFileNameW.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
    kernel.GetModuleFileNameW(kernel.GetModuleHandleW('msvcp140.dll'), name, 1024)
    assert os.path.normcase(os.path.realpath(name.value)).startswith(os.path.normcase(os.path.realpath(sys._MEIPASS))), 'the C++ runtime comes from ' + name.value
print('mechanism moves')
"""


# Hall estimates, tuning and tolerance studies work in helper processes, which are this program again.
HELPERS = """
import math, multiprocessing
from concurrent.futures import ProcessPoolExecutor
with ProcessPoolExecutor(2, mp_context=multiprocessing.get_context('spawn')) as pool:
    print('helpers', sum(pool.map(math.sqrt, [4, 9, 16])))
"""


def smoke(program: Path, data_dir: Path | None = None, timeout: float = 180) -> dict:
    """Start the built program the ways users and the Lab do; raise DeployError on the first failure."""
    program = program.resolve()
    if not program.is_file():
        raise DeployError(f"no program at {program}")
    import tempfile
    scratch = Path(data_dir or tempfile.mkdtemp(prefix="embeddyn-smoke-"))
    env = {**os.environ, "EMBEDDYN_LOCAL_DATA_DIR": str(scratch / "data"), "EMBEDDYN_PARTS_DIR": str(scratch / "parts"),
           "EMBEDDYN_AUTOSTART_SERVICES": "0", "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1"}
    report = {}
    started = time.monotonic()
    helped = _run(program, "--help", env=env, timeout=timeout)
    if "lab" not in helped or "mechatronics" not in helped:
        raise DeployError(f"--help lists no lab/mechatronics command:\n{helped}")
    report["cli_seconds"] = round(time.monotonic() - started, 1)
    out = _run(program, "-c", "import embeddyn.mechatronics.gui.server as s, sys; print('frozen', getattr(sys, 'frozen', False))",
               env=env, timeout=timeout)
    if "frozen True" not in out:
        raise DeployError(f"-c did not run inside the bundle: {out!r}")
    _run(program, "-m", "embeddyn", "lab", "--help", env=env, timeout=timeout)
    out = _run(program, "-c", MECHANISM, env=env, timeout=timeout)
    if "mechanism moves" not in out:
        raise DeployError(f"MuJoCo does not work inside the bundle: {out!r}")
    if os.name != "nt" and "libraries None" not in (out := _run(program, "-c", "import os; print('libraries', os.environ.get('LD_LIBRARY_PATH'))",
                                                               env={k: v for k, v in env.items() if k != "LD_LIBRARY_PATH"}, timeout=timeout)):
        raise DeployError(f"other programs would get the libraries of the bundle: {out!r}")
    if "helpers 9.0" not in (out := _run(program, "-c", HELPERS, env=env, timeout=timeout)):
        raise DeployError(f"helper processes do not work inside the bundle: {out!r}")

    process = subprocess.Popen([str(program), "lab", "--port", "0", "--no-services"], env=env, text=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        url, seen = None, []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and url is None:
            line = process.stdout.readline()
            if not line:
                break
            seen.append(line)
            match = re.search(r"Lab on (http://\S+?/)", line)
            url = match[1] if match else None
        if not url:
            raise DeployError("the Lab printed no address:\n" + "".join(seen))
        with urllib.request.urlopen(url + "api/health", timeout=30) as response:
            health = json.load(response)
        if health.get("app") != "embeddyn-lab":
            raise DeployError(f"/api/health: {health}")
        with urllib.request.urlopen(url, timeout=30) as response:
            page = response.read().decode("utf-8", "replace")
        if "<html" not in page.lower() or "studio.css" not in page:
            raise DeployError("the Lab page is not the Lab's index.html")
        for asset in ("app.js", "studio.css"):
            with urllib.request.urlopen(url + asset, timeout=30) as response:
                if response.status != 200 or not response.read(64):
                    raise DeployError(f"{asset} was not served")
        with urllib.request.urlopen(url + "api/state", timeout=60) as response:
            state = json.load(response)
        report.update(url=url, health=health, examples=len(state.get("examples", [])) if isinstance(state, dict) else None,
                      lab_seconds=round(time.monotonic() - started, 1))
    finally:
        process.terminate()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
        if not data_dir:
            shutil.rmtree(scratch, ignore_errors=True)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    b = commands.add_parser("build", help="freeze (and package) the standalone program")
    b.add_argument("--target", choices=["linux", "windows"], default=host_target())
    b.add_argument("--out", type=Path, default=ROOT / "dist" / "standalone")
    b.add_argument("--work", type=Path, default=ROOT / "build" / "standalone")
    b.add_argument("--onefile", action="store_true", help="also one self-extracting executable")
    b.add_argument("--package", action="store_true", help="also the tar.gz/AppImage or zip/installer")
    b.add_argument("--installer", dest="package", action="store_true", help=argparse.SUPPRESS)
    b.add_argument("--clean", action="store_true", help="drop PyInstaller's cache first")
    b.add_argument("--keep-work", action="store_true", help="keep the work folder (PyInstaller's analysis)")
    commands.add_parser("check", help="validate the deploy files without building")
    commands.add_parser("components", help="write the modules of embeddyn/modules.py into the Windows installer script")
    s = commands.add_parser("smoke", help="start a built program and talk to its Lab")
    s.add_argument("program", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            made = build(args.target, args.out.resolve(), args.work.resolve(), args.onefile, args.package, args.clean)
            if not args.keep_work:
                shutil.rmtree(args.work, ignore_errors=True)
            for path in made:
                print(path)
        elif args.command == "components":
            ISS.write_text(components(ISS.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
        elif args.command == "check":
            problems = check()
            for problem in problems:
                print(problem, file=sys.stderr)
            if problems:
                return 1
            print("deploy files OK")
        else:
            print(json.dumps(smoke(args.program), indent=2))
    except (DeployError, subprocess.CalledProcessError) as error:
        print(f"deploy: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
