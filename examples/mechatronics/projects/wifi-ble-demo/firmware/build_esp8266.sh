#!/bin/sh
# Build the ESP8266 program with ESP8266_RTOS_SDK 3.4. IDF_PATH says where it is; its xtensa-lx106-elf compiler and Python are on the path.
# The .bin is the whole flash, from address 0: for embeddyn, and for esptool on a real board.  BUILD=<folder> is where it works.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
: "${IDF_PATH:?is the folder of ESP8266_RTOS_SDK}"
for ONE in ${1:-esp8266_station}; do
  OUT=${BUILD:-$HERE/build}/$ONE
  mkdir -p "$OUT"
  cp -r "$HERE/$ONE/." "$OUT"
  [ ! -f "$HERE/mesh.h" ] || cp "$HERE/mesh.h" "$(dirname "$OUT")"
  make -C "$OUT" defconfig
  make -C "$OUT"
  python3 - "$OUT/build" "$ONE" "$HERE/$ONE.bin" <<'END'
import pathlib, sys
build, name, out = pathlib.Path(sys.argv[1]), sys.argv[2], sys.argv[3]
flash = bytearray()
for at, file in ((0, "bootloader/bootloader.bin"), (0x8000, next(build.glob("partitions*.bin")).name), (0x10000, name + ".bin")):
    flash += b"\xff" * (at - len(flash)) + (build / file).read_bytes()
open(out, "wb").write(flash + b"\xff" * (-len(flash) % 4096))
END
done
