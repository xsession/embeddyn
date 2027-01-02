"""What of embeddyn this computer has: ``embeddyn modules list | install | remove``.

embeddyn is large, and few need all of it. A *module* is one thing a person wants to do ("Emulate boards", "Wiring
harness", "Measure real boards") with all that it takes: the Lab's workspaces, the Python packages, the outside tools
(services.py) and the submodules of a checkout. The installers, the Lab's Modules window and this command show the same
list and keep the same choice, in ``modules.json`` in the data folder. Nothing chosen yet means everything, as before
there was a choice.

Two kinds of embeddyn carry a module out differently:

* a *finished program* (the packages of a release) has its Python packages inside and downloads the outside tools;
* a *Python* embeddyn (a checkout, or pip) installs the packages with pip. A checkout also fetches submodules, which the
  Lab builds when their workspace is first opened.

Only the standard library is used up here, because the installer imports this before anything is installed.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

from . import services, winruntime

__all__ = ["Module", "MODULES", "BY_ID", "PRESETS", "ModuleError", "chosen", "choose", "resolve", "apply", "status"]

ROOT = Path(__file__).resolve().parents[1]
FILE = "modules.json"


class ModuleError(ValueError):
    pass


@dataclass(frozen=True)
class Module:
    id: str
    title: str
    about: str
    group: str
    workspaces: tuple[str, ...] = ()        # data-ws in the Lab's activity bar
    extras: tuple[str, ...] = ()            # of pyproject.toml
    services: tuple[str, ...] = ()          # of services.CATALOG
    submodules: tuple[str, ...] = ()        # of a checkout; the Lab builds them
    starts: tuple[str, ...] = ()            # what the Lab starts in the background for it (LabState.workspace_services)
    needs: tuple[str, ...] = ()
    recommended: bool = False
    fixed: bool = False
    mb: int = 0                             # about how much a checkout downloads for it
    note: str = ""
    bundled: bool = True                    # the finished programs of a release have its Python packages inside


GROUPS = ("Lab", "Firmware", "FPGA", "Electronics and mechanics", "Test and measure", "Simulation", "Connections")

MODULES: tuple[Module, ...] = (
    Module("lab", "The Lab", "Draw a system, run it, look at the results; the catalogue and the component builder", "Lab",
           ("design", "catalog", "builder", "monitor", "logs", "settings"), extras=("studio", "boards"), recommended=True, fixed=True, mb=90),
    Module("emulation", "Emulate boards", "Runs real firmware on emulated chips (Renode), and shows where it spends its time", "Firmware",
           ("emulation", "performance", "firmware"), services=("renode",), recommended=True),
    Module("compiler", "Compile for Arm", "The Arm GNU toolchain with its GDB, for Cortex-M firmware", "Firmware", services=("arm-gcc",), recommended=True),
    Module("pins", "Pins and clocks", "The pin configurator, with devicetree and clock tree", "Firmware", ("pins",), extras=("pins",),
           services=("pin-configurator",), submodules=("externals/pin_configurator",), starts=("pins",), recommended=True, mb=70),
    Module("states", "State machines", "Draws state machines, checks them and writes their code (CHSM)", "Firmware", ("states",),
           submodules=("externals/chsm",), recommended=True, mb=60),
    Module("control", "Controllers", "Designs PID, LQR and Kalman controllers", "Firmware", ("control",), recommended=True),
    Module("leds", "LED effects", "Effects and playlists for addressable LEDs", "Firmware", ("leds",)),
    Module("screens", "Operator screens", "The visual designer for panels and displays", "Firmware", ("uidesign",), services=("node", "uidesigner"),
           submodules=("externals/astro_ui_designer",), starts=("uidesign",), mb=30),
    Module("debug", "Flash and debug real boards", "OpenOCD and its Studio, for JTAG and SWD probes", "Firmware", ("probe",),
           services=("node", "openocd", "openocd-studio"), submodules=("externals/openocd",), starts=("probe",)),
    Module("gdb", "GDB for dsPIC, C28x and AVR", "Debuggers for chips that are not Arm", "Firmware", services=("gdb-mcu",)),
    Module("fpga", "FPGA design", "OpenHDL Designer: diagrams, registers, simulation, and a debugger for the emulated FPGA", "FPGA", ("hdl", "fpgadebug"), services=("node", "openhdl"),
           submodules=("externals/openhdl-designer",), starts=("hdl",), mb=5),
    Module("fpga-build", "FPGA build tools", "Yosys, nextpnr and friends (OSS CAD Suite). About 1.5 GB when unpacked", "FPGA", services=("fpga-tools",)),
    Module("fpga-loader", "Program FPGAs", "openFPGALoader and its Control Center", "FPGA", ("loader",), services=("node", "openfpgaloader"),
           submodules=("externals/openFPGALoader",), starts=("loader",), mb=30),
    Module("harness", "Wiring harness", "Cables, connectors and their lengths (RouteCore)", "Electronics and mechanics", ("harness",),
           services=("node", "routecore"), submodules=("externals/route_core",), starts=("harness",), mb=25),
    Module("analog", "Analog circuits", "The ngspice circuit simulator", "Electronics and mechanics", services=("ngspice",),
           note="On Linux and macOS it uses the system's ngspice library: apt install libngspice0, pacman -S ngspice, or brew install libngspice"),
    Module("rf", "Radio and EMC", "Filters, matching, antennas and limits", "Electronics and mechanics", ("rf",), extras=("rf",), mb=60),
    Module("mechanical", "3-D CAD and physics", "SolidCraft: parts, assemblies, flow, heat and strength", "Electronics and mechanics", ("mechanical",),
           services=("solidcraft",), submodules=("externals/solidcraft",), starts=("mechanical",), mb=400, note="A checkout builds it with Rust, which takes long and much memory"),
    Module("fan", "Fan design", "Shapes quiet blowers and searches for better ones", "Electronics and mechanics", ("fan",),
           services=("solidcraft",), submodules=("externals/solidcraft",)),
    Module("gears", "Gears and pulleys", "Designs gears, racks, planetary sets and belt pulleys that run together, and writes their files", "Electronics and mechanics", ("gears",), extras=("laser",), mb=150),
    Module("watch", "Mechanical watch", "Designs a mechanical watch, shows it running, and measures its rate, amplitude and power reserve", "Electronics and mechanics", ("watch",), extras=("laser",), mb=150),
    Module("laser", "Laser cutter and engraver", "Draws, opens and prepares what a laser cuts, and runs the machine", "Electronics and mechanics", ("laser",), extras=("laser",), mb=150),
    Module("slicer", "3-D printing", "Slices models for 3-D printers with OrcaSlicer, which it downloads at the first use", "Electronics and mechanics", ("slicer",), extras=("laser",), mb=150),
    Module("bench", "Measure real boards", "The test bench, and the HackRF radio (pyontrust)", "Test and measure", ("bench", "sdr"), extras=("bench",),
           services=("pyontrust",), submodules=("externals/pyontrust",), starts=("bench",), mb=600),
    Module("hardware", "Real hardware in a run", "Real sensors and motors beside the simulated ones", "Test and measure", ("realparts",), recommended=True),
    Module("computer", "This computer", "Temperatures, load, disks, drivers and tests (System Monitor)", "Test and measure", ("computer",),
           services=("system-monitor",), submodules=("externals/system_monitor",), starts=("computer",), mb=15),
    Module("mechanisms", "Moving mechanisms", "Bodies, joints and contacts (MuJoCo)", "Simulation", extras=("mujoco",), recommended=True, mb=20),
    Module("power", "Power use", "Where, when and for what a machine needs power", "Simulation", ("power",), recommended=True),
    Module("hall", "Production hall", "When orders are ready, tool wear and bottlenecks", "Simulation", ("hall",)),
    Module("cryo", "Cryogenics", "Designs cryostats for MRI magnets, quantum computers and labs", "Simulation", ("cryo",)),
    Module("drone", "Drones", "Fly, race and build FPV drones", "Simulation", ("drone",)),
    Module("discs", "Discs and floppies", "Emulated disc writer and floppy drive", "Simulation", ("disc", "floppy")),
    Module("fmi", "Exchange models (FMI)", "Models from and for other simulators", "Connections", extras=("fmi",), mb=40, bundled=False),
    Module("cluster", "One run on several computers", "Splits a simulation over the network", "Connections", extras=("cluster",), mb=15, bundled=False),
    Module("storage", "Large recordings", "Saves results as Parquet files", "Connections", extras=("mechatronics-storage",), mb=45, bundled=False),
    Module("lorawan", "Read LoRaWAN", "Checks and decodes LoRaWAN messages", "Connections", extras=("comms",), mb=5, bundled=False),
)
BY_ID = {m.id: m for m in MODULES}

PRESETS: dict[str, tuple[str, tuple[str, ...]]] = {
    "recommended": ("Recommended", tuple(m.id for m in MODULES if m.recommended)),
    "small": ("Only the Lab", ("lab",)),
    "firmware": ("Firmware", ("emulation", "compiler", "pins", "states", "control", "debug", "power", "hardware")),
    "fpga": ("FPGA", ("fpga", "fpga-build", "fpga-loader", "emulation")),
    "electronics": ("Electronics", ("pins", "harness", "analog", "rf", "bench", "power")),
    "mechanics": ("Machines and robots", ("emulation", "mechanisms", "mechanical", "control", "harness", "power", "fan", "cryo", "gears", "watch", "laser", "slicer", "hall", "hardware")),
    "all": ("Everything", tuple(m.id for m in MODULES)),
}

# A module that has to be importable for a set of Python packages to count as there.
PROBES = {"studio": ("fastapi", "numpy", "markdown", "serial", "can", "certifi"), "boards": ("pdfplumber", "PIL", "scipy"), "pins": ("flask", "pdfplumber"), "rf": ("skrf", "scipy"),
          "bench": ("flask", "scipy", "matplotlib", "pandas", "serial", "can", "cv2"), "mujoco": ("mujoco",), "fmi": ("fmpy", "pythonfmu3"),
          "cluster": ("grpc",), "mechatronics-storage": ("pyarrow",), "comms": ("cryptography",),
          "laser": ("shapely", "numpy", "scipy", "PIL", "cv2", "fontTools", "pypdfium2", "serial")}


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def checkout() -> bool:
    return not frozen() and (ROOT / "pyproject.toml").is_file() and (ROOT / ".gitmodules").is_file()


# -- the choice -----------------------------------------------------------------------------------------------------------
def path() -> Path:
    return services.data_dir() / FILE


def _read() -> dict[str, Any]:
    try:
        held = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return held if isinstance(held, dict) else {}


def chosen() -> list[str] | None:
    """The modules chosen on this computer, or None when nobody chose: then all of them are in use."""
    try:
        held = _read()["modules"]
    except KeyError:
        return None
    if not isinstance(held, list):
        return None
    known = _read().get("known")                         # modules that came with a newer embeddyn: the recommended ones join
    fresh = [m.id for m in MODULES if m.recommended and m.id not in known] if isinstance(known, list) else []
    return resolve([m for m in held if m in BY_ID] + fresh)


def choose(ids: Iterable[str] | None) -> list[str]:
    """Keep a choice; None forgets it."""
    file = path()
    if ids is None:
        file.unlink(missing_ok=True)
        return [m.id for m in MODULES]
    ids = resolve(ids)
    file.parent.mkdir(parents=True, exist_ok=True)
    fresh = file.with_name(f"{file.name}.{os.getpid()}.new")
    fresh.write_text(json.dumps({"modules": ids, "known": [m.id for m in MODULES]}, indent=1) + "\n", encoding="utf-8")
    fresh.replace(file)
    return ids


def resolve(names: Iterable[str]) -> list[str]:
    """The modules named, those they need and those that are always there, in the order of the list. A preset is a name too."""
    wanted = {m.id for m in MODULES if m.fixed}
    for name in names:
        name = name.strip()
        if name in BY_ID:
            wanted.add(name)
        elif name in PRESETS:
            wanted |= set(PRESETS[name][1])
        elif name:
            raise ModuleError(f"no module {name!r}. Modules: {', '.join(BY_ID)}. Sets: {', '.join(PRESETS)}")
    while more := {need for name in wanted for need in BY_ID[name].needs} - wanted:
        wanted |= more
    return [m.id for m in MODULES if m.id in wanted]


def absent_workspaces() -> list[str]:
    """The workspaces that belong only to modules that were not chosen."""
    ids = chosen()
    if ids is None:
        return []
    used = {ws for name in ids for ws in BY_ID[name].workspaces}
    return sorted({ws for m in MODULES for ws in m.workspaces} - used)


def starts(name: str) -> bool:
    """Whether the Lab should start a workspace's program in the background."""
    ids = chosen()
    owners = [m.id for m in MODULES if name in m.starts]
    return ids is None or not owners or any(owner in ids for owner in owners)


# -- what is there --------------------------------------------------------------------------------------------------------
def _have(extra: str) -> bool:
    try:
        return all(importlib.util.find_spec(name) is not None for name in PROBES.get(extra, ()))
    except (ImportError, ValueError):
        return False


def _there(folder: str) -> bool:
    try:
        return any((ROOT / folder).iterdir())
    except OSError:
        return False


# what a checkout builds from its own submodules, so that it needs no ready-made copy
BUILT = {"pin-configurator", "openhdl", "routecore", "uidesigner", "openocd-studio", "pyontrust", "solidcraft", "system-monitor"}
# how to get a tool where no release has one for the system (macOS)
BY_HAND = {"renode": "from renode.io", "openocd": "brew install open-ocd", "arm-gcc": "brew install --cask gcc-arm-embedded",
           "node": "brew install node", "openfpgaloader": "brew install openfpgaloader"}


def _needed_services(module: Module) -> list[str]:
    names = services.resolve(module.services) if module.services else []
    return [n for n in names if n not in BUILT] if checkout() else names


def _wanted_services(module: Module) -> list[str]:
    """The outside tools to download: those for this system that the submodules of a checkout do not give."""
    platform = services.platform_tag()
    return [n for n in _needed_services(module) if platform in services.BY_NAME[n].platforms]


def needs_runtime(module: Module) -> bool:
    """Whether a module does not work here before Microsoft's Visual C++ runtime is installed (winruntime.py)."""
    return "mujoco" in module.extras and not frozen() and winruntime.missing()


def by_hand(module: Module) -> list[str]:
    """Tools a person has to get, because no release has them for this system."""
    platform = services.platform_tag()
    return [f"{services.BY_NAME[n].title}: {BY_HAND[n]}" for n in _needed_services(module)
            if platform not in services.BY_NAME[n].platforms and n in BY_HAND and not _elsewhere(n)]


def missing(module: Module, bare: bool = False) -> list[str]:
    """What still has to be fetched for a module, in words. ``bare``: before embeddyn has a Python of its own."""
    have = services.installed()
    out = [] if frozen() else [f"Python packages ({extra})" for extra in module.extras if bare or not _have(extra)]
    out += [services.BY_NAME[n].title for n in _wanted_services(module) if n not in have and not _elsewhere(n)]
    if checkout():
        out += [Path(folder).name for folder in module.submodules if not _there(folder)]
    return out + ([winruntime.TITLE] if needs_runtime(module) else [])


def _elsewhere(name: str) -> bool:
    """Whether the computer already has a tool from somewhere else."""
    programs = {"renode": ("RENODE_BIN", "renode"), "openocd": ("OPENOCD_BIN", "openocd"), "arm-gcc": ("ARM_GCC", "arm-none-eabi-gcc"),
                "node": ("EMBEDDYN_NODE", "node"), "gdb-mcu": ("", "gdb-multiarch"), "fpga-tools": ("", "nextpnr-ice40"),
                "openfpgaloader": ("OPENFPGALOADER_EXECUTABLE", "")}
    variable, program = programs.get(name, ("", ""))
    held = os.environ.get(variable, "") if variable else ""
    return bool((held and Path(held).expanduser().exists()) or (program and shutil.which(program)))


def problem(module: Module) -> str:
    """Why this embeddyn cannot have a module on this computer; empty when it can."""
    platform = services.platform_tag()
    if frozen() and not module.bundled and any(not _have(extra) for extra in module.extras):
        return "Not in this finished program. Install embeddyn from its source to have it"
    if checkout() or not module.services or module.note:
        return ""
    if not any(platform in services.BY_NAME[n].platforms for n in module.services):
        return f"There is no ready-made tool for {platform}"
    return ""


def _free_mb() -> int | None:
    folder = services.data_dir()
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    try:
        return shutil.disk_usage(folder).free // 1_000_000
    except OSError:
        return None


def status(bare: bool = False) -> dict[str, Any]:
    """All that a page or a terminal needs to let a person choose."""
    ids = chosen()
    rows = []
    for m in MODULES:
        needed, why, hand = missing(m, bare), problem(m), by_hand(m)
        rows.append({"id": m.id, "title": m.title, "about": m.about, "group": m.group, "fixed": m.fixed, "recommended": m.recommended,
                     "chosen": ids is None or m.id in ids, "missing": needed, "ready": not needed and not why and not hand, "problem": why,
                     "note": ". ".join([*([m.note] if m.note else []), *([winruntime.LICENCE] if needs_runtime(m) else []), *([f"Get it yourself: {', '.join(hand)}"] if hand else [])]),
                     "needs": list(m.needs), "mb": m.mb if needed and not frozen() else 0, "background": bool(m.starts), "workspaces": list(m.workspaces)})
    return {"modules": rows, "groups": list(GROUPS), "presets": [{"id": k, "title": t, "modules": resolve([k])} for k, (t, _) in PRESETS.items()],
            "asked": ids is not None, "ask": ids is None and frozen(), "kind": "program" if frozen() else "checkout" if checkout() else "python",
            "platform": services.platform_tag(), "folder": str(services.data_dir()), "free_mb": _free_mb(), "work": work.seen()}


# -- carrying it out ------------------------------------------------------------------------------------------------------
def requirements(extras: Iterable[str]) -> list[str]:
    """The packages behind extras of pyproject.toml, as pip takes them."""
    wanted = list(dict.fromkeys(extras))
    if (ROOT / "pyproject.toml").is_file():
        try:
            import tomllib
            table = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["optional-dependencies"]
            return list(dict.fromkeys(r for extra in wanted for r in table[extra]))
        except ImportError:                              # Python 3.10: what pip wrote down when it installed embeddyn
            pass
    from importlib import metadata
    out = []
    for line in metadata.requires("embeddyn") or []:
        requirement, _, marker = line.partition(";")
        if any(marker.replace("'", '"').strip() == f'extra == "{extra}"' for extra in wanted):
            out.append(requirement.strip())
    return list(dict.fromkeys(out))


def plan(ids: Iterable[str]) -> list[tuple[str, list[str]]]:
    """What :func:`apply` does for these modules: ("packages", extras), ("submodules", folders), ("tools", services),
    ("system", what Windows itself lacks)."""
    picked = [BY_ID[name] for name in resolve(ids)]
    have = services.installed()
    steps = []
    if not frozen() and (extras := list(dict.fromkeys(e for m in picked for e in m.extras if not _have(e)))):
        steps.append(("packages", extras))
    if checkout() and (folders := list(dict.fromkeys(f for m in picked for f in m.submodules if not _there(f)))):
        steps.append(("submodules", folders))
    if tools := [n for n in services.BY_NAME if any(n in _wanted_services(m) for m in picked) and n not in have and not _elsewhere(n)]:
        steps.append(("tools", tools))
    if any(needs_runtime(m) for m in picked):
        steps.append(("system", [winruntime.TITLE]))
    return steps


def leftover(ids: Iterable[str]) -> list[str]:
    """Outside tools that were downloaded and that no chosen module uses."""
    used = {n for name in resolve(ids) for n in (services.resolve(BY_ID[name].services) if BY_ID[name].services else [])}
    return [n for n in services.installed() if n not in used]


def apply(ids: Iterable[str], note: Callable[[str], None] = print, remove: bool = False, source: str | None = None) -> list[str]:
    """Keep the choice and get what it takes. One part that fails does not stop the others; returns what went wrong."""
    ids = choose(ids)
    wrong: list[str] = []
    for what, names in plan(ids):
        try:
            if what == "tools":
                for name in names:                       # one by one, so that one missing archive does not cost the rest
                    try:
                        services.install([name], source=source, progress=note)
                    except (services.ServiceError, OSError) as error:
                        wrong.append(f"{services.BY_NAME[name].title}: {_plain(error)}")
                        note(wrong[-1])
            elif what == "system":
                winruntime.install(note)
            else:
                _python_side(what, names, note)
        except Exception as error:                       # noqa: BLE001 - told to the user, and the next part is tried
            wrong.append(str(error))
            note(wrong[-1])
    if remove and (gone := leftover(ids)):
        note(f"removing {', '.join(gone)}")
        services.remove(gone)
    services.apply_env()
    importlib.invalidate_caches()
    return wrong


def _plain(error: Exception) -> str:
    code = getattr(error, "code", None)
    if code == 404:
        return f"release {services.version()} has no ready-made copy to download"
    return str(getattr(error, "reason", None) or error)


def _python_side(what: str, names: list[str], note: Callable[[str], None]) -> None:
    from .mechatronics.gui import provision
    if what == "packages":
        steps, title = provision.pip_install(sys.executable, requirements(names)), "Python packages"
    else:
        steps, title = [s for folder in names for s in provision.fetch_submodule(folder)], "Parts of the checkout"
        if not steps:
            raise ModuleError(f"{', '.join(names)}: not there, and only a Git checkout can fetch them")
    provision.run(f"modules-{what}", title, steps, _Lines(note), lambda text: None)


class _Lines(list):
    """provision.run writes its log to a list; this one passes each line on."""

    def __init__(self, note: Callable[[str], None]) -> None:
        super().__init__()
        self.note = note

    def append(self, line: str) -> None:
        super().append(line)
        self.note(line)


class Work:
    """One choice being carried out in the background, for the pages that show it."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running = False
        self.lines: list[str] = []
        self.wrong: list[str] = []
        self.done = False

    def seen(self) -> dict[str, Any]:
        with self.lock:
            return {"running": self.running, "done": self.done, "lines": self.lines[-60:], "wrong": list(self.wrong)}

    def note(self, line: str) -> None:
        with self.lock:
            self.lines.append(line)
            del self.lines[:-400]

    def start(self, job: Callable[[Callable[[str], None]], list[str]]) -> None:
        with self.lock:
            if self.running:
                raise ModuleError("modules are being installed already")
            self.running, self.done, self.lines, self.wrong = True, False, [], []

        def go() -> None:
            try:
                wrong = job(self.note)
            except Exception as error:                   # noqa: BLE001 - shown on the page
                wrong = [f"{type(error).__name__}: {error}"]
            with self.lock:
                self.running, self.done, self.wrong = False, True, wrong
        threading.Thread(target=go, name="modules", daemon=True).start()


work = Work()


if __name__ == "__main__":                               # `python -m embeddyn.modules LIST`: the extras an installer gives to pip
    try:
        print(",".join(dict.fromkeys(e for name in resolve(",".join(sys.argv[1:]).split(",")) for e in BY_ID[name].extras)))
    except ModuleError as error:
        sys.exit(str(error))
