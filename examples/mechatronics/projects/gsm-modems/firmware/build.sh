#!/bin/sh
# Build both programs with arduino-cli and the Arduino ESP32 core.
#   ARDUINO_CLI=<arduino-cli> ARDUINO_CONFIG=<arduino-cli.yaml> ARDUINO_DATA=<its data folder> BUILD=<folder> say where these are
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
for ONE in ${1:-gsm_gate gsm_car}; do
  OUT=${BUILD:-$HERE/build}/$ONE
  mkdir -p "$OUT"
  "${ARDUINO_CLI:-arduino-cli}" ${ARDUINO_CONFIG:+--config-file "$ARDUINO_CONFIG"} compile \
    -b "esp32:esp32:esp32" \
    --build-property "compiler.cpp.extra_flags=-I$HERE/common" --build-path "$OUT" "$HERE/$ONE"
  python3 "$HERE/../../pack_esp32.py" "$OUT/$ONE.ino.merged.bin" "$HERE/$ONE.bin"
  cp "$OUT/$ONE.ino.elf" "$HERE/$ONE.elf"
  STRIP=$(find "${ARDUINO_DATA:-$HOME/.arduino15}/packages/esp32/tools/esp-x32" -name xtensa-esp32-elf-strip 2>/dev/null | head -1)
  [ -z "$STRIP" ] || "$STRIP" --strip-debug "$HERE/$ONE.elf"
done
