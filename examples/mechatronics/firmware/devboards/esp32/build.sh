#!/bin/sh
# Build the T-Beam demo with arduino-cli (Arduino ESP32 core) into ../bin/ttgo_t_beam.bin: the merged flash image
# (bootloader at 0x1000, partitions at 0x8000, app at 0x10000), cut after the app (the rest of the flash is erased).
#   ARDUINO_CLI=<arduino-cli> [ARDUINO_CONFIG=<arduino-cli.yaml>] ./build.sh
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
CLI=${ARDUINO_CLI:-arduino-cli}
CONFIG=${ARDUINO_CONFIG:+--config-file "$ARDUINO_CONFIG"}
BUILD=$HERE/../build/tbeam_demo
mkdir -p "$BUILD" "$HERE/../bin"
# shellcheck disable=SC2086
"$CLI" $CONFIG compile -b esp32:esp32:t-beam --build-path "$BUILD" "$HERE/tbeam_demo"
python3 - "$BUILD/tbeam_demo.ino.merged.bin" "$HERE/../bin/ttgo_t_beam.bin" <<'PY'
import sys
data = open(sys.argv[1], "rb").read().rstrip(b"\xff")
open(sys.argv[2], "wb").write(data + b"\xff" * (-len(data) % 4096))
print(sys.argv[2], len(data))
PY
