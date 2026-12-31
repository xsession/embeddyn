# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.20.0)

# pins.overlay is written by the pin configurator from pins/tbeam_menu.zpinproj; app.overlay, after it, has the parts on those pins
set(DTC_OVERLAY_FILE "${CMAKE_CURRENT_SOURCE_DIR}/pins/pins.overlay;${CMAKE_CURRENT_SOURCE_DIR}/app.overlay")

find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE})
project(tbeam_menu)

target_sources(app PRIVATE src/main.c src/menu.c src/input_mpr121.c)
