"""Native debugging of STM32 microcontrollers on real hardware: OpenOCD over an ST-LINK, GDB and cortex-debug.

The OpenOCD fork in ``externals/openocd`` carries the target files and flash drivers; this module picks the right
ones for a part number, finds the ST-LINK probes on the USB bus, writes an OpenOCD configuration and a cortex-debug
launch entry, and checks a probe read-only: it connects and reads the chip's DBGMCU_IDCODE without halting the core
and without writing anything.

    python -m embeddyn.mechatronics.stm32debug table             # every family: target file, flash driver, ID
    python -m embeddyn.mechatronics.stm32debug probes            # the ST-LINKs and what each one is wired to
    python -m embeddyn.mechatronics.stm32debug config STM32L476RG [--serial S]
    python -m embeddyn.mechatronics.stm32debug launch STM32L476RG build/app.elf [--serial S] [--write DIR]

The same commands are ``embeddyn mechatronics stm32 ...``.

Sources: the families' reference manuals (DBGMCU section: the IDCODE address and DEV_ID values) and the target and
flash-driver files of OpenOCD itself.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SUBMODULE = ROOT / "externals" / "openocd"

# ST-LINK USB product ids (ST's own list, the same as OpenOCD's interface/stlink.cfg)
STLINK_PIDS = {"3744": "ST-LINK/V1", "3748": "ST-LINK/V2", "374b": "ST-LINK/V2-1", "374d": "STLINK-V3MINI",
               "374e": "STLINK-V3E", "374f": "STLINK-V3", "3752": "ST-LINK/V2-1", "3753": "STLINK-V3",
               "3754": "STLINK-V3", "3755": "STLINK-V3PWR", "3757": "STLINK-V3PWR"}

QUIET = "gdb port disabled; tcl port disabled; telnet port disabled"   # a check opens no server ports

DBGMCU_A = 0xE0042000      # Cortex-M3/M4/M7 parts: F1 F2 F3 F4 F7 L1 L4 G4 WB WL
DBGMCU_B = 0x40015800      # Cortex-M0/M0+ parts: F0 G0 L0 C0 U0
DBGMCU_C = 0xE0044000      # Armv8-M parts: L5 U5 U3 WBA
DBGMCU_H5 = 0x44024000     # H5 (RM0481/RM0492)
DBGMCU_H7 = 0x5C001000     # H7 (and H7R/S): in the D3 domain, read through the system bus


@dataclass(frozen=True)
class Family:
    key: str
    pattern: str            # regular expression on the lower-case part number, after "stm32"
    target: str             # OpenOCD target file, relative to its scripts folder ("" = none yet)
    flash: str              # OpenOCD flash driver ("" = none)
    core: str
    idcode: int             # DBGMCU_IDCODE address (0: not read)
    note: str = ""


# Order matters: the first match wins, so special cases (XL density, dual bank) come before their family.
FAMILIES: tuple[Family, ...] = (
    Family("c0", r"c0", "target/stm32c0x.cfg", "stm32l4x", "Cortex-M0+", DBGMCU_B),
    Family("f0", r"f0", "target/stm32f0x.cfg", "stm32f1x", "Cortex-M0", DBGMCU_B),
    Family("f1-xl", r"f10[13].[fg]", "target/stm32xl.cfg", "stm32f1x", "Cortex-M3", DBGMCU_A,
           "XL density (768K/1M, two banks)"),
    Family("f1", r"f1", "target/stm32f1x.cfg", "stm32f1x", "Cortex-M3", DBGMCU_A),
    Family("f2", r"f2", "target/stm32f2x.cfg", "stm32f2x", "Cortex-M3", DBGMCU_A),
    Family("f3", r"f3", "target/stm32f3x.cfg", "stm32f1x", "Cortex-M4", DBGMCU_A),
    Family("f4", r"f4", "target/stm32f4x.cfg", "stm32f2x", "Cortex-M4", DBGMCU_A),
    Family("f7", r"f7", "target/stm32f7x.cfg", "stm32f2x", "Cortex-M7", DBGMCU_A),
    Family("g0", r"g0", "target/stm32g0x.cfg", "stm32l4x", "Cortex-M0+", DBGMCU_B),
    Family("g4", r"g4", "target/stm32g4x.cfg", "stm32l4x", "Cortex-M4", DBGMCU_A),
    Family("h5", r"h5", "target/stm32h5x.cfg", "stm32h5x", "Cortex-M33", DBGMCU_H5,
           "core behind access port 1; needs an openocd built from the fork (the stm32h5x driver)"),
    Family("h7rs", r"h7[rs]", "target/stm32h7rsx.cfg", "stm32h7x", "Cortex-M7", DBGMCU_H7),
    Family("h7-dual", r"h7(?:4[2357]|5[0357]|a3|b3).[gi]", "target/stm32h7x_dual_bank.cfg", "stm32h7x", "Cortex-M7",
           DBGMCU_H7, "two flash banks (H742/743/745/747/753/755/757, H7A3/7B3 with 1M or 2M)"),
    Family("h7", r"h7", "target/stm32h7x.cfg", "stm32h7x", "Cortex-M7", DBGMCU_H7,
           "dual-core H745/747/755/757 also have a Cortex-M4 (target stm32h7x_dual_bank.cfg, DUAL_CORE 1)"),
    Family("l0-dual", r"l0[78]..z", "target/stm32l0_dual_bank.cfg", "stm32lx", "Cortex-M0+", DBGMCU_B,
           "192K parts: two banks"),
    Family("l0", r"l0", "target/stm32l0.cfg", "stm32lx", "Cortex-M0+", DBGMCU_B),
    Family("l1-dual", r"l1.{3}[de]", "target/stm32l1x_dual_bank.cfg", "stm32lx", "Cortex-M3", DBGMCU_A,
           "384K/512K parts: two banks"),
    Family("l1", r"l1", "target/stm32l1.cfg", "stm32lx", "Cortex-M3", DBGMCU_A),
    Family("l4", r"l4", "target/stm32l4x.cfg", "stm32l4x", "Cortex-M4", DBGMCU_A, "L4 and L4+"),
    Family("l5", r"l5", "target/stm32l5x.cfg", "stm32l4x", "Cortex-M33", DBGMCU_C),
    Family("u0", r"u0", "target/stm32u0x.cfg", "stm32l4x", "Cortex-M0+", DBGMCU_B),
    Family("u3", r"u3", "target/stm32u3x.cfg", "stm32l4x", "Cortex-M33", DBGMCU_C),
    Family("u5", r"u5", "target/stm32u5x.cfg", "stm32l4x", "Cortex-M33", DBGMCU_C),
    Family("wba2", r"wba2", "target/stm32wba2x.cfg", "stm32l4x", "Cortex-M33", DBGMCU_C),
    Family("wba6", r"wba6", "target/stm32wba6x.cfg", "stm32l4x", "Cortex-M33", DBGMCU_C),
    Family("wba5", r"wba", "target/stm32wba5x.cfg", "stm32l4x", "Cortex-M33", DBGMCU_C),
    Family("wb0", r"wb0", "", "", "Cortex-M0+", 0, "no target file in the OpenOCD fork yet"),
    Family("wb", r"wb", "target/stm32wbx.cfg", "stm32l4x", "Cortex-M4", DBGMCU_A, "the Cortex-M0+ radio core is not debuggable"),
    Family("wl", r"wl", "target/stm32wlx.cfg", "stm32l4x", "Cortex-M4", DBGMCU_A,
           "dual-core WL5x: the Cortex-M0+ is the second target (DUAL_CORE 1)"),
    Family("n6", r"n6", "target/stm32n6x.cfg", "", "Cortex-M55", 0, "no internal flash: code runs from RAM or external memory"),
    Family("mp13", r"mp13", "target/st/stm32mp13x.cfg", "", "Cortex-A7", 0, "Linux-class: no internal flash"),
    Family("mp15", r"mp15", "target/st/stm32mp15x.cfg", "", "Cortex-A7 + Cortex-M4", 0, "Linux-class: no internal flash"),
    Family("mp21", r"mp21", "target/st/stm32mp21x.cfg", "", "Cortex-A35 + Cortex-M33", 0, "Linux-class: no internal flash"),
    Family("mp23", r"mp23", "target/st/stm32mp23x.cfg", "", "Cortex-A35 + Cortex-M33", 0, "Linux-class: no internal flash"),
    Family("mp25", r"mp25", "target/st/stm32mp25x.cfg", "", "Cortex-A35 + Cortex-M33", 0, "Linux-class: no internal flash"),
    Family("w108", r"w108", "target/stm32w108xx.cfg", "em357", "Cortex-M3", 0),
)

# DBGMCU_IDCODE DEV_ID (bits 11:0) -> the line it identifies (reference manuals; names as OpenOCD's drivers print them)
DEV_IDS = {
    0x410: "STM32F10x medium density", 0x412: "STM32F10x low density", 0x414: "STM32F10x high density",
    0x418: "STM32F105/107", 0x420: "STM32F100 low/medium density", 0x428: "STM32F100 high density",
    0x430: "STM32F10x XL density", 0x411: "STM32F2xx", 0x413: "STM32F405/407/415/417",
    0x419: "STM32F42x/43x", 0x421: "STM32F446", 0x423: "STM32F401xB/C", 0x433: "STM32F401xD/E",
    0x431: "STM32F411", 0x441: "STM32F412", 0x463: "STM32F413/423", 0x434: "STM32F469/479", 0x458: "STM32F410",
    0x449: "STM32F74x/75x", 0x451: "STM32F76x/77x", 0x452: "STM32F72x/73x",
    0x440: "STM32F030x8/F05x", 0x444: "STM32F03x", 0x445: "STM32F04x", 0x448: "STM32F07x", 0x442: "STM32F09x",
    0x422: "STM32F30x/F358", 0x432: "STM32F37x", 0x438: "STM32F303x6/8/F334", 0x439: "STM32F301/F318",
    0x446: "STM32F303xD/E/F398",
    0x460: "STM32G07x/G08x", 0x466: "STM32G03x/G04x", 0x456: "STM32G05x/G06x", 0x467: "STM32G0Bx/G0Cx",
    0x468: "STM32G431/G441", 0x469: "STM32G47x/G48x", 0x479: "STM32G491/G4A1",
    0x450: "STM32H74x/H75x", 0x480: "STM32H7Ax/H7Bx", 0x483: "STM32H72x/H73x", 0x485: "STM32H7Rx/H7Sx",
    0x484: "STM32H56x/H57x", 0x474: "STM32H503", 0x478: "STM32H52x/H53x",
    0x415: "STM32L47x/L48x", 0x435: "STM32L43x/L44x", 0x462: "STM32L45x/L46x", 0x464: "STM32L41x/L42x",
    0x461: "STM32L496/L4A6", 0x470: "STM32L4Rx/L4Sx", 0x471: "STM32L4P5/L4Q5", 0x472: "STM32L55x/L56x",
    0x482: "STM32U57x/U58x", 0x481: "STM32U59x/U5Ax", 0x476: "STM32U5Fx/U5Gx", 0x455: "STM32U535/U545",
    0x417: "STM32L05x/L06x", 0x425: "STM32L03x/L04x", 0x447: "STM32L07x/L08x", 0x457: "STM32L01x/L02x",
    0x416: "STM32L1 cat.1", 0x429: "STM32L1 cat.2", 0x427: "STM32L1 cat.3", 0x436: "STM32L1 cat.4/cat.3",
    0x437: "STM32L1 cat.5/cat.6",
    0x495: "STM32WB5x/WB3x", 0x497: "STM32WLE/WL5x", 0x492: "STM32WBA5x",
    0x443: "STM32C011", 0x453: "STM32C031", 0x44C: "STM32C051", 0x493: "STM32C071", 0x44D: "STM32C091/C092",
    0x459: "STM32U031", 0x489: "STM32U073/U083",
}


def _part(part: str) -> str:
    text = part.strip().lower()
    return text[5:] if text.startswith("stm32") else text


def family(part: str) -> Family | None:
    """The family a part number belongs to (STM32L476RG, stm32h743zi, L476 ...), or None."""
    rest = _part(part)
    for f in FAMILIES:
        if re.match(f.pattern, rest):
            return f
    return None


def scripts() -> Path | None:
    """OpenOCD's scripts folder: $OPENOCD_SCRIPTS, else the submodule's tcl (None when neither exists)."""
    configured = os.environ.get("OPENOCD_SCRIPTS")
    if configured and Path(configured).is_dir():
        return Path(configured)
    tcl = SUBMODULE / "tcl"
    return tcl if tcl.is_dir() else None


def openocd() -> str | None:
    value = os.environ.get("OPENOCD_BIN")
    if value and Path(value).is_file():
        return value
    return shutil.which("openocd")


def config_text(part: str | None, serial: str | None = None, speed: int | None = None,
                reset: str = "srst_only srst_nogate") -> str:
    """An OpenOCD configuration: ST-LINK over SWD, the part's target file, the probe chosen by serial number.

    ``part`` None gives a bare Cortex-M target that only reads the ID (``probes --identify``).
    The serial can also come later: ``-c "set STLINK_SERIAL <s>"`` before ``-f``, or the environment variable.
    """
    lines = ["# Generated by embeddyn (stm32debug.py): ST-LINK, SWD.",
             "source [find interface/stlink.cfg]",
             "transport select swd"]
    if serial:
        lines.append(f"adapter serial {serial}")
    else:
        lines += ["if { [info exists STLINK_SERIAL] } {", "\tadapter serial $STLINK_SERIAL",
                  "} elseif { [info exists ::env(STLINK_SERIAL)] } {", "\tadapter serial $::env(STLINK_SERIAL)", "}"]
    if speed:
        lines.append(f"adapter speed {speed}")
    if part is None:
        # AP 0 holds the core on every STM32 but the H5 (AP 1): a MEM-AP on AP 1, examined only when asked
        lines += ["swd newdap stm32 cpu -enable", "dap create stm32.dap -chain-position stm32.cpu",
                  "target create stm32.cpu cortex_m -dap stm32.dap",
                  "target create stm32.ap1 mem_ap -dap stm32.dap -ap-num 1 -defer-examine"]
        return "\n".join(lines) + "\n"
    f = family(part)
    if f is None:
        raise ValueError(f"{part}: not an STM32 part number embeddyn knows")
    if not f.target:
        raise ValueError(f"{part}: {f.note}")
    lines.append(f"source [find {f.target}]")
    if reset:
        lines.append(f"reset_config {reset}")
    return "\n".join(lines) + "\n"


def launch(part: str, executable: str, config: str, svd: str | None = None, serial: str | None = None,
           name: str | None = None, gdb: str | None = None) -> dict[str, Any]:
    """A cortex-debug launch entry that starts OpenOCD with ``config`` and flashes ``executable``."""
    f = family(part)
    entry: dict[str, Any] = {
        "name": name or f"{part.upper()} (ST-LINK)",
        "type": "cortex-debug",
        "request": "launch",
        "servertype": "openocd",
        "cwd": "${workspaceFolder}",
        "executable": executable,
        "configFiles": [config],
        "device": part.upper(),
        "runToEntryPoint": "main",
        "liveWatch": {"enabled": True, "samplesPerSecond": 4},
        "showDevDebugOutput": "none",
    }
    if scripts() is not None and os.environ.get("OPENOCD_SCRIPTS"):
        entry["searchDir"] = [os.environ["OPENOCD_SCRIPTS"]]
    if serial:
        # cortex-debug's serialNumber does not reach OpenOCD: set the variable the configuration reads
        entry["openOCDPreConfigLaunchCommands"] = [f"set STLINK_SERIAL {serial}"]
    if svd:
        entry["svdFile"] = svd
    if gdb:
        entry["gdbPath"] = gdb
    if f and f.core.startswith("Cortex-A"):
        entry["runToEntryPoint"] = ""
    return entry


def probes() -> list[dict[str, str]]:
    """The ST-LINKs on the USB bus: serial, model, bus path (Linux sysfs; other systems: OpenOCD finds them itself)."""
    found = []
    base = Path("/sys/bus/usb/devices")
    if not base.is_dir():
        return found
    for device in sorted(base.iterdir()):
        try:
            vendor = (device / "idVendor").read_text().strip()
            product = (device / "idProduct").read_text().strip()
        except OSError:
            continue
        if vendor != "0483" or product not in STLINK_PIDS:
            continue
        def read(name: str) -> str:
            try:
                return (device / name).read_text(errors="replace").strip()
            except OSError:
                return ""
        found.append({"serial": read("serial"), "model": STLINK_PIDS[product], "pid": product,
                      "product": read("product"), "usb": device.name})
    return found


def describe(idcode: int) -> str:
    return DEV_IDS.get(idcode & 0xFFF, f"unknown DEV_ID 0x{idcode & 0xFFF:03X}")


def _run(config: str, commands: str, timeout: float) -> tuple[int, str]:
    exe = openocd()
    if not exe:
        raise FileNotFoundError("OpenOCD was not found: set OPENOCD_BIN or put openocd on the path")
    import tempfile
    with tempfile.TemporaryDirectory(prefix="stm32dbg") as tmp:
        path = Path(tmp) / "probe.cfg"
        path.write_text(config, encoding="utf-8")
        command = [exe]
        tcl = scripts()
        if tcl is not None:
            command += ["-s", str(tcl)]
        command += ["-f", str(path), "-c", f"{QUIET}; {commands}"]
        try:
            done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, f"Error: OpenOCD did not finish in {timeout:g} s"
        return done.returncode, done.stdout + done.stderr


def identify(serial: str | None = None, timeout: float = 20.0) -> dict[str, Any]:
    """Read-only: connect to the chip behind a probe and read DBGMCU_IDCODE at each family's address.

    The core keeps running (no halt, no reset, nothing written); the first address that holds a known DEV_ID wins.
    """
    addresses = [DBGMCU_A, DBGMCU_B, DBGMCU_C, DBGMCU_H7, DBGMCU_H5]
    reads = "; ".join(f"catch {{echo \"IDCODE 0x{a:08X} [stm32.cpu read_memory 0x{a:08X} 32 1]\"}}"
                      for a in addresses if a != DBGMCU_H5)
    reads += (f"; catch {{stm32.ap1 arp_examine; echo \"IDCODE 0x{DBGMCU_H5:08X} "
              f"[stm32.ap1 read_memory 0x{DBGMCU_H5:08X} 32 1]\"}}")
    code, output = _run(config_text(None, serial, 1000), f"init; {reads}; shutdown", timeout)
    values = {int(m[1], 16): int(m[2], 16) for m in re.finditer(r"IDCODE 0x([0-9A-F]{8}) (0x[0-9a-fA-F]+)", output)}
    for address in addresses:
        value = values.get(address)
        if value and (value & 0xFFF) in DEV_IDS:
            return {"ok": True, "address": f"0x{address:08X}", "idcode": f"0x{value:08X}",
                    "dev_id": f"0x{value & 0xFFF:03X}", "rev_id": f"0x{value >> 16:04X}", "chip": describe(value)}
    return {"ok": False, "error": _first_problem(output) or "no known DEV_ID at the DBGMCU addresses", "output": output[-2000:]}


def check(part: str, serial: str | None = None, timeout: float = 30.0) -> dict[str, Any]:
    """Read-only check with the part's own target file: connect, probe the flash bank, report the device line.

    Nothing is halted, erased or written: OpenOCD's flash probe only reads the ID and size registers.
    """
    code, output = _run(config_text(part, serial), "init; catch {flash probe 0}; catch {flash list}; shutdown", timeout)
    result: dict[str, Any] = {"ok": False, "part": part.upper(), "target": family(part).target}
    match = re.search(r"(?:device id|idcode|device idcode)\s*=\s*(0x[0-9a-fA-F]+)", output, re.I)
    if match:
        value = int(match[1], 16)
        result.update(idcode=f"0x{value:08X}", chip=describe(value), ok=True)
    size = re.search(r"flash size\s*=\s*([0-9.]+\s*[KM]i?B)", output, re.I)
    if size:
        result["flash"] = size[1]
    device = re.search(r"Device:\s*(.+)", output)
    if device:
        result["device"] = device[1].strip()
    if not result["ok"]:
        result["error"] = _first_problem(output) or "no device id in OpenOCD's output"
        result["output"] = output[-2000:]
    return result


def _first_problem(output: str) -> str:
    for line in output.splitlines():
        if line.startswith("Error:"):
            return line[6:].strip()
    return ""


def table() -> list[dict[str, Any]]:
    """Every family with its OpenOCD files and whether the scripts folder has them."""
    tcl = scripts()
    rows = []
    for f in FAMILIES:
        present = bool(f.target) and (tcl is None or (tcl / f.target).is_file())
        rows.append({"family": f.key, "core": f.core, "target": f.target or "-", "flash": f.flash or "-",
                     "idcode": f"0x{f.idcode:08X}" if f.idcode else "-", "present": present, "note": f.note})
    return rows


BUILD_TASK = "build"


def build_command(directory: Path) -> str | None:
    """How the project in ``directory`` builds, from the files it has (None: nothing recognised).

    build.sh first (the project's own script), then CMake, STM32CubeIDE's generated Debug/makefile, a Makefile.
    """
    if (directory / "build.sh").is_file():
        return "./build.sh"
    if (directory / "CMakePresets.json").is_file():
        return "cmake --preset Debug && cmake --build --preset Debug"
    if (directory / "CMakeLists.txt").is_file():
        return "cmake -S . -B build -DCMAKE_BUILD_TYPE=Debug && cmake --build build"
    if (directory / "Debug" / "makefile").is_file():
        return "make -C Debug all"
    if (directory / "Makefile").is_file() or (directory / "makefile").is_file():
        return "make"
    return None


def build_task(command: str) -> dict[str, Any]:
    """The VS Code task the launch runs first (also VS Code's default build task)."""
    return {"label": BUILD_TASK, "type": "shell", "command": command,
            "group": {"kind": "build", "isDefault": True},
            "presentation": {"reveal": "silent", "revealProblems": "onProblem", "clear": True},
            "problemMatcher": {"base": "$gcc", "fileLocation": ["autoDetect", "${workspaceFolder}"]}}


def merge_task(path: Path, task: dict[str, Any]) -> None:
    """Add or replace ``task`` (matched by label) in a .vscode/tasks.json; other tasks stay."""
    data: dict[str, Any] = {"version": "2.0.0", "tasks": []}
    if path.is_file():
        text = re.sub(r"^\s*//.*$", "", path.read_text(encoding="utf-8-sig"), flags=re.M)
        try:
            data = json.loads(text or "{}") or data
        except ValueError as error:
            raise ValueError(f"{path} is not plain JSON; add the build task by hand") from error
    data["tasks"] = [t for t in data.get("tasks", []) if t.get("label") != task["label"]] + [task]
    data.setdefault("version", "2.0.0")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")


def write(directory: Path, part: str, executable: str, svd: str | None = None, serial: str | None = None,
          name: str | None = None, build: str | None = None) -> list[Path]:
    """Write <directory>/openocd-stlink.cfg and add the launch entry to <directory>/.vscode/launch.json.

    The launch builds first: ``build`` (a shell command), else what :func:`build_command` finds in the folder,
    goes into .vscode/tasks.json as the "build" task and becomes the launch's preLaunchTask.
    """
    from .devboards import write_vscode_launch
    directory.mkdir(parents=True, exist_ok=True)
    config = directory / "openocd-stlink.cfg"
    config.write_text(config_text(part), encoding="utf-8")
    entry = launch(part, executable, "${workspaceFolder}/openocd-stlink.cfg", svd, serial, name)
    written = [config]
    command = build or build_command(directory)
    if command:
        tasks = directory / ".vscode" / "tasks.json"
        merge_task(tasks, build_task(command))
        entry["preLaunchTask"] = BUILD_TASK
        written.append(tasks)
    target = directory / ".vscode" / "launch.json"
    write_vscode_launch(target, entry)
    return written + [target]


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="stm32debug", description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("table", help="every family: OpenOCD target file, flash driver, DBGMCU address")
    p = sub.add_parser("probes", help="the ST-LINKs on the USB bus")
    p.add_argument("--identify", action="store_true", help="also read each chip's ID (read-only, the core keeps running)")
    c = sub.add_parser("config", help="print the OpenOCD configuration for a part")
    c.add_argument("part")
    c.add_argument("--serial")
    c.add_argument("--speed", type=int)
    l = sub.add_parser("launch", help="print (or write) the cortex-debug launch entry")
    l.add_argument("part")
    l.add_argument("elf")
    l.add_argument("--serial")
    l.add_argument("--svd")
    l.add_argument("--write", type=Path, help="project folder: write openocd-stlink.cfg and .vscode/launch.json there")
    k = sub.add_parser("check", help="read-only check of a part behind a probe")
    k.add_argument("part")
    k.add_argument("--serial")
    a = parser.parse_args(argv)
    if a.command == "table":
        for row in table():
            mark = "" if row["present"] else "  (missing)"
            print(f"{row['family']:8} {row['core']:24} {row['target']:34} {row['flash']:9} {row['idcode']:11}{mark}"
                  f"{'  ' + row['note'] if row['note'] else ''}")
        return 0
    if a.command == "probes":
        found = probes()
        if not found:
            print("no ST-LINK found" + ("" if Path("/sys/bus/usb/devices").is_dir() else " (only Linux lists them)"))
        for probe in found:
            line = f"{probe['serial']}  {probe['model']}  usb {probe['usb']}"
            if a.identify:
                found_id = identify(probe["serial"])
                line += f"  -> {found_id['chip']} ({found_id['idcode']})" if found_id["ok"] else f"  -> {found_id['error']}"
            print(line)
        return 0
    if a.command == "config":
        sys.stdout.write(config_text(a.part, a.serial, a.speed))
        return 0
    if a.command == "launch":
        if a.write:
            for path in write(a.write, a.part, "${workspaceFolder}/" + a.elf, a.svd, a.serial):
                print(f"wrote {path}")
            return 0
        print(json.dumps(launch(a.part, "${workspaceFolder}/" + a.elf, "openocd-stlink.cfg", a.svd, a.serial), indent=2))
        return 0
    result = check(a.part, a.serial)
    print(json.dumps({k: v for k, v in result.items() if k != "output"}, indent=2))
    if not result["ok"]:
        print(result.get("output", ""), file=sys.stderr)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
