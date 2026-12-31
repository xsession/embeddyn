#!/bin/sh
# Build the programs for the nRF52840 with Zephyr. ZEPHYR_BASE says where Zephyr is; tried with nRF Connect SDK 2.6.0 (Zephyr 3.5.99).
# <program>.elf is for embeddyn and for a debug probe on the SWD pads. <program>.uf2 is for the USB drive that the board shows after two quick
# presses of its reset: it starts at 0x26000, behind the SoftDevice S140 6.1.1 and its bootloader, and leaves both as they are.
#   BUILD=<folder> is where it works, CMAKE_ARGS=<...> goes to CMake
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
for ONE in ${1:-range_beacon range_receiver}; do
  OUT=${BUILD:-$HERE/build}/$ONE
  # shellcheck disable=SC2086
  cmake -GNinja -B "$OUT" -S "$HERE/$ONE" -DBOARD=nrf52840dk_nrf52840 -DDTC_OVERLAY_FILE="$HERE/supermini.overlay" $CMAKE_ARGS
  ninja -C "$OUT"
  cp "$OUT/zephyr/zephyr.elf" "$HERE/$ONE.elf"
  # shellcheck disable=SC2086
  cmake -GNinja -B "$OUT-uf2" -S "$HERE/$ONE" -DBOARD=nrf52840dk_nrf52840 -DDTC_OVERLAY_FILE="$HERE/supermini.overlay" $CMAKE_ARGS \
    -DCONFIG_USE_DT_CODE_PARTITION=n -DCONFIG_FLASH_LOAD_OFFSET=0x26000 -DCONFIG_BUILD_OUTPUT_UF2=y -DCONFIG_BUILD_OUTPUT_UF2_FAMILY_ID='"0xADA52840"'
  ninja -C "$OUT-uf2"
  cp "$OUT-uf2/zephyr/zephyr.uf2" "$HERE/$ONE.uf2"
done
