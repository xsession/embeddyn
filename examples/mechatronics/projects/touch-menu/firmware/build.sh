#!/bin/sh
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
data = b"\xff" * 0x1000 + open(sys.argv[1], "rb").read()          # the program belongs at 0x1000 in the flash
open(sys.argv[2], "wb").write(data + b"\xff" * (-len(data) % 4096))
END
cp "$OUT/zephyr/zephyr.elf" "$HERE/tbeam-menu-zephyr.elf"
