#!/bin/sh
# Build the ESP32 program with arduino-cli and the Arduino ESP32 core; the others with their own SDK (see README.md).
#   ARDUINO_CLI=<arduino-cli> ARDUINO_CONFIG=<arduino-cli.yaml> ARDUINO_DATA=<its data folder> BUILD=<folder> say where these are
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
for ONE in ${1:-esp32_node}; do
  OUT=${BUILD:-$HERE/build}/$ONE
  mkdir -p "$OUT"
  "${ARDUINO_CLI:-arduino-cli}" ${ARDUINO_CONFIG:+--config-file "$ARDUINO_CONFIG"} compile -b esp32:esp32:esp32:PartitionScheme=huge_app --build-property "compiler.cpp.extra_flags=-I$HERE" \
    --build-path "$OUT" "$HERE/$ONE"
  python3 "$HERE/../../pack_esp32.py" "$OUT/$ONE.ino.merged.bin" "$HERE/$ONE.bin"
  cp "$OUT/$ONE.ino.elf" "$HERE/$ONE.elf"
  STRIP=$(find "${ARDUINO_DATA:-$HOME/.arduino15}/packages/esp32/tools/esp-x32" -name xtensa-esp32-elf-strip 2>/dev/null | head -1)
  [ -z "$STRIP" ] || "$STRIP" --strip-debug "$HERE/$ONE.elf"
done
