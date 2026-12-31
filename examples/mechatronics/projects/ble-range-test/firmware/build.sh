#!/bin/sh
# Build the programs for the nRF52840 with Zephyr. ZEPHYR_BASE says where Zephyr is; tried with nRF Connect SDK 2.6.0 (Zephyr 3.5.99).
# The ELF is for embeddyn and for a debug probe on the SWD pads.  BUILD=<folder> is where it works.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
for ONE in ${1:-range_beacon range_receiver}; do
  OUT=${BUILD:-$HERE/build}/$ONE
  cmake -GNinja -B "$OUT" -S "$HERE/$ONE" -DBOARD=nrf52840dk_nrf52840 -DDTC_OVERLAY_FILE="$HERE/supermini.overlay"
  ninja -C "$OUT"
  cp "$OUT/zephyr/zephyr.elf" "$HERE/$ONE.elf"
done
