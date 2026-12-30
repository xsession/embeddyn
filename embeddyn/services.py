"""The outside tools embeddyn runs, installed next to it: ``embeddyn services list | install | remove | env``.

The Lab and the CLI start other programs: Renode, OpenOCD, GDB, the Arm compiler, Node.js and the web tools the
Lab frames (OpenHDL Designer, RouteCore, the UI designer, OpenOCD Studio, the openFPGALoader Control Center), the
pin configurator with its own Python, ngspice, SolidCraft and the OSS CAD Suite. Each release of embeddyn carries
one archive per tool and platform, built from the submodule (or the pinned upstream release) the release was made
with::

    embeddyn-service-<name>-<version>-<platform>.tar.gz      (Linux: linux-x86_64)
    embeddyn-service-<name>-<version>-<platform>.zip         (Windows: windows-x86_64)

``install`` downloads the archives of this version from the GitHub release (or takes them from a folder, for a
machine without internet), checks each one against the release's ``SHA256SUMS`` and unpacks it into
``<data folder>/services/<name>``. The installers run it for the tools ticked on their components page.

Installed tools are found by themselves: :func:`apply_env` sets the variables each one answers to (``RENODE_BIN``,
``OPENOCD_BIN``, ``OPENHDL_DESIGNER_HOME``…) and adds its ``bin`` folders to ``PATH``, but only where nothing else
chose already. An environment variable set before the start, and a path saved in Lab ▸ Settings ▸ Tools, still win.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import ssl
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable


__all__ = ["Service", "CATALOG", "BY_NAME", "platform_tag", "services_dir", "installed", "install", "remove",
           "apply_env", "provided", "archive_name", "version"]

RELEASES = "https://github.com/xsession/embeddyn/releases/download"
WINDOWS = os.name == "nt"


@dataclass(frozen=True)
class Service:
    name: str
    title: str
    purpose: str
    env: dict[str, str] = field(default_factory=dict)        # variable -> path in the service folder ({exe}, {py})
    path: tuple[str, ...] = ()                                # folders added to PATH
    needs: tuple[str, ...] = ()                               # other services it runs on
    recommended: bool = True                                  # ticked by default in the installers
    platforms: tuple[str, ...] = ("linux-x86_64", "windows-x86_64")
    windows_path: tuple[str, ...] = ()

    def path_entries(self, platform: str) -> tuple[str, ...]:
        return self.path + self.windows_path if platform.startswith("windows") else self.path


# paths in the catalog are written once for both platforms; expand() fills these in for one of them
TOKENS = {"windows": {"{exe}": ".exe", "{node}": "node.exe", "{nodedir}": ".", "{python}": "python/python.exe"},
          "linux": {"{exe}": "", "{node}": "bin/node", "{nodedir}": "bin", "{python}": "python/bin/python3"}}
NODE = "{node}"
PYTHON = "{python}"

CATALOG: tuple[Service, ...] = (
    Service("renode", "Renode (embeddyn build)", "emulates the boards: the fork with embeddyn's cores and platforms",
            {"RENODE_BIN": "renode{exe}"}),
    Service("openocd", "OpenOCD (embeddyn build)", "flashes and debugs real boards, dsPIC and C2000 included",
            {"OPENOCD_BIN": "bin/openocd{exe}", "OPENOCD_SCRIPTS": "share/openocd/scripts"}, ("bin",)),
    Service("arm-gcc", "Arm GNU toolchain", "arm-none-eabi-gcc and GDB: builds and debugs Cortex-M firmware",
            {"ARM_GCC": "bin/arm-none-eabi-gcc{exe}", "GDB_BIN": "bin/arm-none-eabi-gdb{exe}"}, ("bin",)),
    Service("gdb-mcu", "GDB for dsPIC, C28x and AVR", "pic30-elf-gdb, c28x-elf-gdb, avr-gdb with their objdump",
            {}, ("bin",)),
    Service("node", "Node.js", "runs the web tools the Lab shows in its workspaces",
            {"EMBEDDYN_NODE": NODE, "OPENHDL_NODE": NODE, "ROUTECORE_NODE": NODE, "ASTRO_UI_DESIGNER_NODE": NODE},
            ("{nodedir}",)),
    Service("pin-configurator", "Pin configurator", "the Pins workspace, with a Python of its own (Flask, pdfplumber)",
            {"PIN_CONFIGURATOR_HOME": "app", "PIN_CONFIGURATOR_PYTHON": PYTHON}),
    Service("openhdl", "OpenHDL Designer", "the HDL workspace", {"OPENHDL_DESIGNER_HOME": "."}, needs=("node",)),
    Service("routecore", "RouteCore harness editor", "the Harness workspace", {"ROUTECORE_STUDIO_HOME": "."},
            needs=("node",)),
    Service("uidesigner", "Universal UI Designer", "the UI workspace", {"ASTRO_UI_DESIGNER_HOME": "."},
            needs=("node",)),
    Service("openocd-studio", "OpenOCD Studio", "the Debug probe workspace", {"OPENOCD_GUI_HOME": "."},
            needs=("node", "openocd")),
    Service("openfpgaloader", "openFPGALoader and its Control Center", "programs FPGAs; the FPGA loader workspace",
            {"OPENFPGALOADER_EXECUTABLE": "bin/openFPGALoader{exe}", "OPENFPGALOADER_GUI_HOME": "gui"}, ("bin",),
            needs=("node",)),
    Service("pyontrust", "Test bench", "the Bench workspace: measures real boards, with a Python of its own (OpenCV, SciPy)",
            {"PYONTRUST_HOME": "app", "PYONTRUST_PYTHON": PYTHON}, recommended=False),
    # Linux: the distribution's libngspice0 (apt install libngspice0), which finds its scripts in /usr/share
    Service("ngspice", "ngspice 47", "the circuit simulator behind the analog parts",
            {"NGSPICE_LIBRARY": "Spice64_dll/dll-vs/ngspice.dll", "SPICE_SCRIPTS": "Spice64_dll/share/ngspice/scripts"},
            platforms=("windows-x86_64",)),
    Service("solidcraft", "SolidCraft", "the Mechanical and Fan workspaces: CAD, the flow solver and the fan model",
            {"SOLIDCRAFT_APP": "bin/solidcraft{exe}", "SOLIDCRAFT_CLI": "bin/solidcraft-cli{exe}",
             "SOLIDCRAFT_CFD_SOLVE": "bin/cfd-solve{exe}", "SOLIDCRAFT_BLOWER_TOOL": "bin/blower-tool{exe}"}, recommended=False),
    Service("system-monitor", "System Monitor", "the Computer workspace: sensors, health and tests of this computer",
            {"SYSTEM_MONITOR_BIN": "bin/system-monitor{exe}"}),
    Service("fpga-tools", "OSS CAD Suite", "Yosys, nextpnr and the FPGA build flow (about 1.5 GB unpacked)",
            {"OSS_CAD_SUITE_ROOT": "."}, ("bin",), recommended=False, windows_path=("lib",)),
)
BY_NAME = {s.name: s for s in CATALOG}

_provided: dict[str, str] = {}                               # variables apply_env set, and their values


class ServiceError(RuntimeError):
    pass


def platform_tag() -> str:
    if sys.platform.startswith("linux"):
        system = "linux"
    elif WINDOWS:
        system = "windows"
    else:
        system = sys.platform
    import platform
    machine = platform.machine().lower()
    return f"{system}-{ {'amd64': 'x86_64', 'x64': 'x86_64', 'aarch64': 'arm64'}.get(machine, machine) }"


def version() -> str:
    """This embeddyn's version: the pyproject.toml beside the package (a checkout, or the one the frozen builds carry),
    else the installed package's metadata (a wheel)."""
    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    if pyproject.is_file():
        for line in pyproject.read_text(encoding="utf-8").splitlines():
            if line.startswith("version"):
                return line.split("=", 1)[1].strip().strip('"')
    try:
        from importlib.metadata import version as package_version
        return package_version("embeddyn")
    except Exception as error:                              # noqa: BLE001 - neither: say how to go on
        raise ServiceError("cannot tell this embeddyn's version: pass --version") from error


def data_dir() -> Path:
    """embeddyn's data folder, the same one the Lab and Studio use."""
    configured = os.environ.get("EMBEDDYN_LOCAL_DATA_DIR")
    if configured:
        return Path(configured).expanduser()
    try:
        from platformdirs import user_data_path
        return Path(user_data_path("embeddyn", "CodeLayer"))
    except ImportError:                                  # the installer, before there are packages: the same folders by hand
        if os.name == "nt":
            return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "CodeLayer" / "embeddyn"
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "embeddyn"
        return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "embeddyn"


def system_python(name: str = "python3") -> str:
    """The computer's Python, to run other programs with. On Windows ``python3`` is mostly only a signpost to the Microsoft Store."""
    found = [path for known in (name, "python3", "python") if (path := shutil.which(known))]
    if os.name == "nt":
        if real := [path for path in found if "WindowsApps" not in path]:
            return real[0]
        own = Path(sys.executable).with_name("python.exe")                      # the Lab's own: it runs as pythonw.exe
        if not getattr(sys, "frozen", False) and own.is_file():
            return str(own)
    return found[0] if found else name


def services_dir() -> Path:
    configured = os.environ.get("EMBEDDYN_SERVICES_DIR")
    return Path(configured).expanduser() if configured else data_dir() / "services"


def archive_name(name: str, release: str, platform: str | None = None) -> str:
    platform = platform or platform_tag()
    return f"embeddyn-service-{name}-{release}-{platform}.{'zip' if platform.startswith('windows') else 'tar.gz'}"


def expand(relative: str, platform: str | None = None) -> str:
    """A catalog path for a platform (default: this one): node.exe on Windows, bin/node on Linux…"""
    tokens = TOKENS["windows" if (platform or platform_tag()).startswith("windows") else "linux"]
    for token, value in tokens.items():
        relative = relative.replace(token, value)
    return relative


def installed() -> dict[str, dict]:
    """name -> the service.json of each installed tool (with its folder)."""
    found = {}
    root = services_dir()
    for service in CATALOG:
        meta = root / service.name / "service.json"
        if meta.is_file():
            try:
                found[service.name] = {**json.loads(meta.read_text(encoding="utf-8")), "folder": str(meta.parent)}
            except (OSError, ValueError):
                continue
    return found


def resolve(names: Iterable[str]) -> list[str]:
    """The services asked for plus the ones they run on, in catalog order. 'all' and 'recommended' are names too."""
    wanted: set[str] = set()
    for name in names:
        if name == "all":
            wanted |= set(BY_NAME)
        elif name == "recommended":
            wanted |= {s.name for s in CATALOG if s.recommended}
        elif name in BY_NAME:
            wanted.add(name)
        else:
            raise ServiceError(f"no service {name!r}: {', '.join(BY_NAME)}")
    grow = True
    while grow:
        more = {need for name in wanted for need in BY_NAME[name].needs} - wanted
        wanted |= more
        grow = bool(more)
    return [s.name for s in CATALOG if s.name in wanted]


def _sums(text: str) -> dict[str, str]:
    sums = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2:
            sums[parts[1].lstrip("*")] = parts[0].lower()
    return sums


def web_trust() -> ssl.SSLContext:
    """How downloads check who they talk to: the certificates this system trusts, and Mozilla's list (certifi) beside
    them. A new Windows has only a few and fetches the others when one of its own programs needs them, which Python
    does not make it do: a download then fails with CERTIFICATE_VERIFY_FAILED."""
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    return context


def _fetch(url: str, target: Path, progress: Callable[[str], None]) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "embeddyn-services"})
    with urllib.request.urlopen(request, timeout=60, context=web_trust()) as response, target.open("wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done, shown = 0, -1
        while chunk := response.read(1 << 20):
            out.write(chunk)
            done += len(chunk)
            percent = done * 100 // total if total else -1
            if total and percent // 10 != shown:
                shown = percent // 10
                progress(f"  {done >> 20} of {total >> 20} MB")


def _safe_members(names: Iterable[str]) -> None:
    for name in names:
        parts = PurePosixPath(name.replace("\\", "/")).parts
        if name.startswith(("/", "\\")) or ".." in parts or (parts and ":" in parts[0]):
            raise ServiceError(f"refused: the archive holds {name!r}, outside its folder")


def long_path(path: Path) -> Path:
    """The path in the form Windows takes at any length: without the prefix it refuses more than 260 characters, which
    the packages inside some web tools reach in a user's folder. Elsewhere the path itself."""
    text = str(path)
    if not WINDOWS or text.startswith("\\\\?\\"):
        return path
    text = os.path.abspath(text)
    return Path("\\\\?\\UNC\\" + text[2:] if text.startswith("\\\\") else "\\\\?\\" + text)


def _unpack(archive: Path, target: Path, note: Callable[[str], None] = lambda _: None) -> None:
    target = long_path(target)

    def told(members: list) -> Iterable:
        """The members, with a word every 10 seconds: a virus scanner can make a big tool take minutes."""
        last = time.monotonic()
        for i, m in enumerate(members):
            if time.monotonic() - last > 10:
                last = time.monotonic()
                note(f"unpacking, {100 * i // len(members)} %")
            yield m
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            _safe_members(z.namelist())
            z.extractall(target, members=told(z.namelist()))
            for info in z.infolist():                          # zip keeps the unix mode in the high bits
                mode = info.external_attr >> 16
                if mode & 0o111 and not WINDOWS:
                    (target / info.filename).chmod(mode & 0o777)
    else:
        with tarfile.open(archive) as t:
            members = t.getmembers()
            _safe_members(m.name for m in members)
            for m in members:
                if m.isdev() or m.isfifo():
                    raise ServiceError(f"refused: {m.name} is a device or pipe")
                if m.issym() and (m.linkname.startswith("/") or not _inside(PurePosixPath(m.name).parent / m.linkname)):
                    raise ServiceError(f"refused: the link {m.name} points outside its folder")
                if m.islnk() and (m.linkname.startswith("/") or not _inside(PurePosixPath(m.linkname))):
                    raise ServiceError(f"refused: the link {m.name} points outside its folder")
            if hasattr(tarfile, "data_filter"):
                t.extractall(target, members=told(members), filter="data")
            else:
                t.extractall(target, members=told(members))


def _inside(path: PurePosixPath) -> bool:
    depth = 0
    for part in path.parts:
        depth += -1 if part == ".." else (0 if part == "." else 1)
        if depth < 0:
            return False
    return True


def install(names: Iterable[str], source: str | None = None, release: str | None = None,
            progress: Callable[[str], None] = print, force: bool = False) -> list[str]:
    """Install the named services (and what they need). ``source``: a folder with the archives and SHA256SUMS, or a
    base URL; by default the GitHub release of this version. Returns the names installed."""
    release = release or version()
    platform = platform_tag()
    chosen = resolve(names)
    unsupported = [n for n in chosen if platform not in BY_NAME[n].platforms]
    if unsupported:
        progress(f"not for {platform}: {', '.join(unsupported)}")
        chosen = [n for n in chosen if n not in unsupported]
    have = installed()
    todo = [n for n in chosen if force or have.get(n, {}).get("version") != release]
    for name in set(chosen) - set(todo):
        progress(f"{name}: {release} is installed")
    if not todo:
        return []
    root = services_dir()
    root.mkdir(parents=True, exist_ok=True)
    local = Path(source).expanduser() if source and "://" not in source else None
    base = (source.rstrip("/") if source and local is None else f"{RELEASES}/v{release}")
    with tempfile.TemporaryDirectory(dir=root, prefix=".download-") as temp:
        temp_path = Path(temp)
        if local is not None:
            sums_file = local / "SHA256SUMS"
        else:
            sums_file = temp_path / "SHA256SUMS"
            _fetch(f"{base}/SHA256SUMS", sums_file, lambda _: None)
        if not sums_file.is_file():
            raise ServiceError(f"no SHA256SUMS in {local}")
        sums = _sums(sums_file.read_text(encoding="utf-8"))
        done = []
        for name in todo:
            file = archive_name(name, release, platform)
            if file not in sums:
                if not BY_NAME[name].recommended:          # an optional tool the release could not build: go on
                    progress(f"{name}: not in this release, skipped")
                    continue
                raise ServiceError(f"not there for this system in {'this folder' if local else 'this release'} ({file})")
            if local is not None:
                archive = local / file
                if not archive.is_file():
                    raise ServiceError(f"{archive} is missing")
            else:
                archive = temp_path / file
                progress(f"{name}: downloading {file}")
                _fetch(f"{base}/{file}", archive, progress)
            digest = hashlib.sha256()
            with archive.open("rb") as f:
                while chunk := f.read(1 << 20):
                    digest.update(chunk)
            if digest.hexdigest() != sums[file]:
                raise ServiceError(f"{file}: the SHA-256 does not match SHA256SUMS; nothing installed from it")
            progress(f"{name}: unpacking")
            fresh = root / f".{name}.new"
            shutil.rmtree(long_path(fresh), ignore_errors=True)
            _unpack(archive, fresh, lambda text, name=name: progress(f"{name}: {text}"))
            meta = {"name": name, "version": release, "platform": platform, "archive": file, "sha256": sums[file]}
            built = fresh / "service.json"
            if built.is_file():                                   # what the build wrote: its sources and commits
                try:
                    meta = {**json.loads(built.read_text(encoding="utf-8")), **meta}
                except ValueError:
                    pass
            built.write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
            _settle(name, fresh, root / name)
            old = root / name
            if old.exists():
                gone = root / f".{name}.old"
                shutil.rmtree(long_path(gone), ignore_errors=True)
                old.rename(gone)
                shutil.rmtree(long_path(gone), ignore_errors=True)
            fresh.rename(old)
            if archive.parent == temp_path:
                archive.unlink()
            progress(f"{name}: installed in {old}")
            done.append(name)
    return done


def _settle(name: str, fresh: Path, final: Path) -> None:
    """What an unpacked tool needs to know about the folder it ends up in."""
    if name == "ngspice":                    # its spinit names C:/Spice64; point it at the code models here
        spinit = fresh / "Spice64_dll" / "share" / "ngspice" / "scripts" / "spinit"
        if spinit.is_file():
            models = (final / "Spice64_dll" / "lib" / "ngspice").as_posix()
            spinit.write_text(spinit.read_text(encoding="utf-8", errors="replace")
                              .replace("C:/Spice64/lib/ngspice", models), encoding="utf-8")


def remove(names: Iterable[str]) -> list[str]:
    gone = []
    for name in names:
        if name not in BY_NAME:
            raise ServiceError(f"no service {name!r}")
        folder = services_dir() / name
        if folder.exists():
            shutil.rmtree(long_path(folder))
            gone.append(name)
    return gone


def environment(found: dict[str, dict] | None = None) -> tuple[dict[str, str], list[str]]:
    """The variables and PATH folders the installed services give, whether or not they are in use."""
    found = installed() if found is None else found
    values: dict[str, str] = {}
    folders: list[str] = []
    libraries: list[str] = []            # first: Yosys and nextpnr do not start with the libstdc++ that lies in the Arm toolchain's folder
    for service in CATALOG:
        if service.name not in found:
            continue
        folder = Path(found[service.name]["folder"])
        for variable, relative in service.env.items():
            path = (folder / expand(relative)).resolve() if relative != "." else folder.resolve()
            if path.exists():
                values.setdefault(variable, str(path))
        for relative in service.path_entries(platform_tag()):
            path = folder / expand(relative)
            if path.is_dir():
                (libraries if relative in service.windows_path else folders).append(str(path.resolve()))
    return values, libraries + folders


def apply_env() -> dict[str, str]:
    """Point this process at the installed services where nothing else chose: a variable already set (by the
    environment or Lab ▸ Settings) is left alone, PATH gets the services' folders at its end."""
    values, folders = environment()
    for variable, value in values.items():
        if variable in _provided and os.environ.get(variable) == _provided[variable]:
            continue
        if variable not in os.environ:
            os.environ[variable] = value
            _provided[variable] = value
    _find_renode()
    paths = os.environ.get("PATH", "").split(os.pathsep)
    extra = [f for f in folders if f not in paths]
    if extra:
        os.environ["PATH"] = os.pathsep.join([*filter(None, paths), *extra])
    return dict(_provided)


def _find_renode() -> None:
    """RENODE_BIN for whoever reads it (the run adapter, Emulation sessions, the Lab's own check): the fork built in this
    checkout (tools/renode/build-embeddyn.sh), or the computer's Renode. ``run.sh`` used to be the only one to look, so a
    Lab started any other way had no Renode although it was there. A variable that names a missing file counts as unset;
    EMBEDDYN_RENODE=0 leaves it alone."""
    if os.environ.get("EMBEDDYN_RENODE", "1").strip() == "0":
        return
    current = os.environ.get("RENODE_BIN")
    if current and (Path(current).expanduser().is_file() or shutil.which(current)):
        return
    try:
        from embeddyn.mechatronics.devboards import renode_executable
    except ImportError:                                     # a slim installation without the boards
        return
    found = renode_executable()
    if found:
        os.environ["RENODE_BIN"] = _provided["RENODE_BIN"] = found


def provided() -> dict[str, str]:
    """The variables apply_env set (Lab ▸ Settings does not count them as set by the environment)."""
    return {k: v for k, v in _provided.items() if os.environ.get(k) == v}
