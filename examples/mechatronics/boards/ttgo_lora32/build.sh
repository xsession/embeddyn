#!/bin/sh
# Build the demo for the three revisions of the TTGO LoRa32 with arduino-cli (Arduino ESP32 core, U8g2 library).
#   ARDUINO_CLI=<arduino-cli> ARDUINO_CONFIG=<arduino-cli.yaml> BUILD=<folder> say where these are
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
for ONE in ${1:-ttgo_lora32_v21:TTGO_LoRa32_v21new ttgo_lora32_v2:TTGO_LoRa32_V2 ttgo_lora32_v1:TTGO_LoRa32_V1}; do
  NAME=${ONE%%:*}
  OUT=${BUILD:-$HERE/build}/$NAME
  mkdir -p "$OUT"
  "${ARDUINO_CLI:-arduino-cli}" ${ARDUINO_CONFIG:+--config-file "$ARDUINO_CONFIG"} compile \
    -b "esp32:esp32:ttgo-lora32:Revision=${ONE##*:}" --build-path "$OUT" "$HERE/lora32_demo"
  python3 "$HERE/../../projects/pack_esp32.py" "$OUT/lora32_demo.ino.merged.bin" "$HERE/$NAME.bin"
done
