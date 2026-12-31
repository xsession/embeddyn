#!/bin/sh
# Build the bridge with arduino-cli and the Arduino ESP32 core: wireless-bridge.bin and .elf for embeddyn, and in build/ what
#   arduino-cli upload -b esp32:esp32:esp32 -p /dev/ttyUSB0 --input-dir build
# puts on a real board. The two get the same firmware.
#   ARDUINO_CLI=<arduino-cli> ARDUINO_CONFIG=<arduino-cli.yaml> ARDUINO_DATA=<its data folder> BUILD=<folder> say where these are
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
BUILD=${BUILD:-$HERE/build}
mkdir -p "$BUILD"
"${ARDUINO_CLI:-arduino-cli}" ${ARDUINO_CONFIG:+--config-file "$ARDUINO_CONFIG"} compile -b esp32:esp32:esp32 --build-path "$BUILD" "$HERE/wireless_bridge"
python3 "$HERE/../../pack_esp32.py" "$BUILD/wireless_bridge.ino.merged.bin" "$HERE/wireless-bridge.bin"
cp "$BUILD/wireless_bridge.ino.elf" "$HERE/wireless-bridge.elf"          # its names: for the Bluetooth model and the Performance workspace
STRIP=$(find "${ARDUINO_DATA:-$HOME/.arduino15}/packages/esp32/tools/esp-x32" -name xtensa-esp32-elf-strip 2>/dev/null | head -1)
[ -z "$STRIP" ] || "$STRIP" --strip-debug "$HERE/wireless-bridge.elf"
