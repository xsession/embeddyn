"""Give each complete project the sources of its firmware, and the script that builds it.

    python copy_sources.py           # after a change in firmware/, haptics/ or milling/, or of the vendor's sources
    python copy_sources.py --check   # says what differs, changes nothing

A project keeps the exact files its program is built from, in ``firmware/<program>/``, so that it can be taken elsewhere, changed and built
there with ``firmware/build.sh``. Our own programs come from the folders above this one. Klipper and grblHAL come from their checkouts
(``$EMBEDDYN_VENDOR/open_machines``): only the files the build reads, with their licences, as they are listed in ``sources-*.txt``.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent
COMMON = ("startup.c", "sections.ld")
PLAIN = {                                                      # project: (sources, program, with the startup code of devboards/common)
    "joint-with-firmware": ("firmware/arm-joint-l476", "arm-joint-l476", False),
    "robot-arm-with-firmware": ("firmware/arm-joint-l476", "arm-joint-l476", False),
    "boards-on-a-serial-line": ("firmware/serial-link-f405", "serial-link-f405", True),
    "robot-cat": ("firmware/cat-eye-h747", "cat-eye-h747", True),
    "haptic-panel": ("haptics/panel-f405", "haptic-panel-f405", True),
    "touch-menu": ("firmware/tbeam-menu-zephyr", "tbeam-menu-zephyr", False),
}
KLIPPER = ("3d-printer", "3d-printer-bad-spool")
GRBLHAL = {                                                    # project: (program, folder in milling/, number of axes for make)
    "laser-cutter": ("grblhal-f446", "", ""),
    "small-cnc": ("grblhal-f446", "grblhal", ""),
    "mill-3-axis": ("grblhal-f446", "grblhal", ""),
    "mill-4-axis": ("grblhal-f446-4axis", "grblhal-axes", "4"),
    "mill-5-axis": ("grblhal-f446-5axis", "grblhal-axes", "5"),
}
COMMITS = {"klipper": "f80637c298f8cfe7bf4c3fe57b5dbf7d40266e19", "grblhal": "b1c305d2d66b37c640e6b9571967cc5cb1920c8e",
           "grbl": "c08167df5d4482527ae7d855010e69193aec28bf"}
SKIP = {"build", "lecture", "__pycache__"}

SCRIPT = """#!/bin/sh
# Builds {program}.elf from the sources in {program}/. It needs {needs}.
set -e
make -C "$(dirname "$0")/{program}"{more} "$@"
"""
ZEPHYR = """#!/bin/sh
# Builds tbeam-menu-zephyr.bin (the whole flash) and .elf from the sources in tbeam-menu-zephyr/. ZEPHYR_BASE says where Zephyr is; it was
# built with Zephyr 3.6, its ESP32 blobs (west blobs fetch hal_espressif) and an Xtensa ESP32 compiler.  BUILD=<folder> is where it works.
# With Espressif's own xtensa-esp-elf (ZEPHYR_TOOLCHAIN_VARIANT=cross-compile) also set
# CPATH=<modules>/hal/espressif/components/xtensa/esp32/include, else it does not find core-isa.h.
# The image is packed by Zephyr's esptool, which needs the Python packages of zephyr/scripts/requirements.txt (among them intelhex).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=${BUILD:-$HERE/build}/tbeam-menu-zephyr
cmake -GNinja -B "$OUT" -S "$HERE/tbeam-menu-zephyr" -DBOARD="${BOARD:-esp32_devkitc_wroom/esp32/procpu}"
ninja -C "$OUT"
python3 - "$OUT/zephyr/zephyr.bin" "$HERE/tbeam-menu-zephyr.bin" <<'END'
import sys
data = b"\\xff" * 0x1000 + open(sys.argv[1], "rb").read()          # the program belongs at 0x1000 in the flash
open(sys.argv[2], "wb").write(data + b"\\xff" * (-len(data) % 4096))
END
cp "$OUT/zephyr/zephyr.elf" "$HERE/tbeam-menu-zephyr.elf"
"""
NEWLIB = "make and arm-none-eabi-gcc with newlib (tried with 15.2)"


def vendor() -> Path | None:
    named = os.environ.get("EMBEDDYN_VENDOR")
    root = EXAMPLES.parents[1]
    return next((p / "open_machines" for p in ([Path(named)] if named else []) + [root / "vendor", root.parents[1] / "vendor"] if (p / "open_machines").is_dir()), None)


def wanted() -> dict[Path, bytes | Path]:
    """Every file the projects should have: a text of our own, or the file it is a copy of."""
    files: dict[Path, bytes | Path] = {}
    for project, (source, program, common) in PLAIN.items():
        to = HERE / project / "firmware"
        for file in sorted((EXAMPLES / source).rglob("*")):
            inside = file.relative_to(EXAMPLES / source)
            if file.is_file() and not SKIP & set(inside.parts):
                files[to / program / inside] = file
                if project == "touch-menu" and inside.name == "README.md":      # the lecture stays at its one place
                    files[to / program / inside] = file.read_bytes().replace(b"](lecture/", f"](../../../../{source}/lecture/".encode())
        for name in COMMON if common else ():
            files[to / program / "common" / name] = EXAMPLES / "firmware/devboards/common" / name
        files[to / "build.sh"] = (ZEPHYR if project == "touch-menu" else SCRIPT.format(program=program, needs="make and arm-none-eabi-gcc", more="")).encode()
    for project in KLIPPER:
        to = HERE / project / "firmware"
        for name in ("Makefile", "settings"):
            files[to / "klipper-f407" / name] = EXAMPLES / "firmware/klipper-f407" / name
        files[to / "build.sh"] = SCRIPT.format(program="klipper-f407", needs="make, python3 and arm-none-eabi-gcc (tried with 15.2)", more="").encode()
    for folder, program in ((EXAMPLES / "laptop-cooling", "laptop-ec"), (HERE / "cryostat-with-firmware", "cryo-controller")):        # these are at home there
        files[folder / "firmware/build.sh"] = SCRIPT.format(program=program, needs="make and arm-none-eabi-gcc", more="").encode()
    base = EXAMPLES / "firmware/grblhal-f446/Makefile"
    for project, (program, folder, axes) in GRBLHAL.items():
        to = HERE / project / "firmware"
        files[to / program / ("grblhal.mk" if folder else "Makefile")] = base
        if folder:
            files[to / program / "Makefile"] = EXAMPLES / "milling" / folder / "Makefile"
        if axes:
            files[to / program / "boards/my_machine_map.h"] = EXAMPLES / "milling" / folder / "boards/my_machine_map.h"
        files[to / "build.sh"] = SCRIPT.format(program=program, needs=NEWLIB, more=f" AXES={axes}" if axes else "").encode()
    return files


def foreign(place: Path | None) -> dict[Path, bytes | Path]:
    """The files of Klipper and grblHAL. Without a checkout: only that they are there."""
    files: dict[Path, bytes | Path] = {}
    for name, origin, targets in (("klipper", "klipper", [HERE / p / "firmware/klipper-f407/klipper" for p in KLIPPER]),
                                  ("grblhal", "grblhal-stm32f4", [HERE / p / "firmware" / g[0] / "grblhal" for p, g in GRBLHAL.items()])):
        for line in (HERE / f"sources-{name}.txt").read_text().split():
            for to in targets:
                files[to / line] = place / origin / line if place else b""
        note = f"The part of {'https://github.com/Klipper3d/klipper' if name == 'klipper' else 'https://github.com/grblHAL/STM32F4xx'} that this program is built from, unchanged.\nCommit {COMMITS[name]}"
        note += f", with https://github.com/grblHAL/core at {COMMITS['grbl']} in grbl/" if name == "grblhal" else ""
        for to in targets:
            files[to / "SOURCE.txt"] = (note + ".\nThe licence is in COPYING.\n").encode()
            if name == "klipper":
                files[to / "klippy/.version"] = (COMMITS["klipper"][:7] + "\n").encode()
    return files


def main(check: bool = False) -> list[str]:
    place, wrong = vendor(), []
    others = foreign(place)
    for to, source in {**wanted(), **others}.items():
        unknown = source == b""
        data = b"" if unknown else source.read_bytes() if isinstance(source, Path) else source
        if to.is_file() and (unknown or to.read_bytes() == data):
            continue
        wrong.append(os.path.relpath(to, HERE))
        if check or unknown:
            continue
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(data)
        if to.suffix in (".sh", ".py") and (to.suffix == ".sh" or isinstance(source, Path) and os.access(source, os.X_OK)):
            to.chmod(0o755)
    return wrong


if __name__ == "__main__":
    only = "--check" in sys.argv[1:]
    changed = main(only)
    print("\n".join(changed) or "nothing to do")
    sys.exit(1 if only and changed else 0)
