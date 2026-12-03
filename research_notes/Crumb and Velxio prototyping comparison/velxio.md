# Velxio: technical profile for prototype builders (as of 2026-12-03)

Sources were read-only: GitHub REST API (unauthenticated curl), raw files from the `master` branch, velxio.dev pages, the HN Algolia API, and press coverage. Velxio's code was not cloned or run.

Main repo: https://github.com/davidmonterocrespo24/velxio (R below means https://github.com/davidmonterocrespo24/velxio/blob/master)

## What Velxio is, who makes it, its license and activity, and how it positions itself

### Takeaway
Velxio is a one-developer, very active, open-core "self-hostable Wokwi alternative". It is AGPLv3 with a paid commercial license. The OSS image is stateless and covers AVR, RP2040 and ESP32. STM32, Raspberry Pi Linux, partner boards, accounts, the AI agent, CI and the desktop app are paid or hosted-only. It became popular very quickly: about 4.2k stars in 9 months.

### Cited Findings
- The repo description reads: "Emulate Arduino, ESP32 & Raspberry Pi. in your browser… 19 real boards… No hardware, no cloud, no limits". Main language TypeScript, topics `arduino, esp32, simulation, velxio, wokwi`, homepage https://velxio.dev, default branch `master`. — [GitHub API repo](https://api.github.com/repos/davidmonterocrespo24/velxio)
- Stats on 2026-12-03: **4,187 stars, 460 forks, 26 watchers, 18 open issues/PRs**. Repo created **2026-03-03**, last push 2026-12-03. — [GitHub API repo](https://api.github.com/repos/davidmonterocrespo24/velxio)
- Activity: about **2,621 commits** on master and about 15 contributors (anonymous included). The author `davidmonterocrespo24` made **2,554** commits, then Copilot (26), xthukuh (9), ZedUnknown (6) and others. In practice it is a single-developer project. About 160 issues have been filed in total. — [contributors API](https://api.github.com/repos/davidmonterocrespo24/velxio/contributors), [commits API](https://api.github.com/repos/davidmonterocrespo24/velxio/commits)
- Releases: v3.0.0 (2026-06-11), v3.0.1 (07-18), v3.0.2 (08-05), v3.0.3 (08-10), v3.0.4 (08-25), **v3.0.5 (2026-09-02, latest tagged)**, plus a `qemu-prebuilt` release (2026-04-04, "QEMU ESP32 Libraries (auto-built)"). Work since v3.0.5 is untagged on master. — [releases API](https://api.github.com/repos/davidmonterocrespo24/velxio/releases)
- Author: David Montero Crespo. The commercial license is "Copyright (C) 2025 David Montero Crespo", with a gmail contact for licensing. The PayPal handle is "odoonext". — [COMMERCIAL_LICENSE.md](R/COMMERCIAL_LICENSE.md), [README](R/README.md)
- License: **AGPLv3** ([LICENSE](R/LICENSE)) plus a **Commercial License** for closed-source, SaaS or white-label use, with indicative tiers such as "Startup: up to 5 developers". Contributors must sign a CLA ([CLA.md](R/CLA.md)), enforced by a bot. GitHub's licence detector reports "NOASSERTION" because of the dual-license files. — [README License section](R/README.md), [COMMERCIAL_LICENSE.md](R/COMMERCIAL_LICENSE.md)
- Hosted site: **https://velxio.dev**. Docs at velxio.dev/docs in 9 languages, with sources in [velxio/velxio_docs](https://github.com/velxio/velxio_docs). The production overlay lives in a private repo, `velxio/velxio-prod`. — [README](R/README.md)
- Open-core split: "Velxio OSS backend — stateless: compile, libraries, simulation, iot_gateway, MCP. No auth, no DB, no project persistence; those live in the velxio-prod private overlay". — [backend/requirements.txt](R/backend/requirements.txt). The core uses extension hooks (`backend/app/core/hooks.py`, `frontend/src/lib/proRoutes.ts`, `proSaveAction.ts`, `proWebFlash.ts`) that the private overlay fills in. — [CLAUDE.md](R/CLAUDE.md), [CHANGELOG.md](R/CHANGELOG.md)
- Plans on velxio.dev: Free $0 (30+ boards, 3 × 15-min trial sessions per STM32/Pi family, 50 AI messages/day). **No AI $3/mo** (STM32 and Pi unlimited). **Maker $5.75/mo** (Agent mode, Tutor mode, 1,500 daily AI credits). **Pro $15.75/mo** (5,000 credits/day, MCP agent connection, private projects, GitHub Sync, BOM export, schematic PNG export). — [velxio.dev/pricing](https://velxio.dev/pricing)
- How it relates to Wokwi: the README lists "Wokwi — Inspiration" and credits avr8js, rp2040js, wokwi-elements, wokwi-boards, wokwi-features and ngspice-wasm, all by Wokwi. It also credits lcgamboa/qemu, espressif/qemu and fritzing-parts. Its main claims over Wokwi are self-hosting, several different boards in one circuit, and full QEMU for ESP32 and Pi. — [README](R/README.md), [CNX Software 2026-04-04](https://www.cnx-software.com/2026/04/04/velxio-open-source-self-hosted-arduino-raspberry-pi-and-esp32-simulator/)
- Hardware partners named: DFRobot, Espressif, M5Stack, Seeed Studio, Pimoroni. The DFRobot and M5Stack links are affiliate links. — [README](R/README.md)
- Reception: on HN, "Velxio 2.0 – Emulate Arduino, ESP32, and Raspberry Pi 3 in the Browser" (2026-03-27) got 196 points and 58 comments. "Velxio, Arduino Emulator" (2026-03-08) got 61 points and 22 comments. Later posts (v2.5 SPICE, v3.0 "AI hardware Agent") got 5–13 points. Velxio is also listed on Product Hunt, Hackaday.io and the Arduino forum. — [HN 47548013](https://news.ycombinator.com/item?id=47548013), [HN 47294568](https://news.ycombinator.com/item?id=47294568), [HN Algolia search](https://hn.algolia.com/api/v1/search?query=velxio&tags=story), [Arduino forum](https://forum.arduino.cc/t/velxio-an-open-source-arduino-rp2040-emulator-running-entirely-in-the-browser/1434847)
- Critical reception: CNX's hands-on (April 2026) found that the Pi 3 booted but the serial console could not be reached, and that most ESP32 examples failed to build; Blink worked. Some commenters called it "AI slop". — [CNX Software](https://www.cnx-software.com/2026/04/04/velxio-open-source-self-hosted-arduino-raspberry-pi-and-esp32-simulator/)

### Inferences
- About 2,600 commits in 9 months, almost all by one author, plus a CLAUDE.md in the repo and Copilot commits: development is AI-assisted and very fast. Expect breadth over depth and doc drift. For example, `docs/roadmap.md` still says 19 boards and lists STM32 as "planned", while the README says 40 boards and STM32 is online. `frontend/package.json` says 3.0.0 while the latest tag is v3.0.5, and CHANGELOG.md stops at 2.0.1.
- AGPL plus a CLA means code cannot be copied into embeddyn unless embeddyn is AGPL-compatible. The ideas and file formats (e.g., Wokwi diagram.json) can be adopted freely.

### Gaps
- No public figures on paying users, traffic or revenue.
- I did not count GitHub Discussions; the community is on Discord (discord.gg/3mARjJrh4E), which was not inspected.

## Architecture, emulation engines, fidelity and supported boards

### Takeaway
The frontend is React 19 + Vite 7 + TypeScript + Zustand + Monaco. The backend is FastAPI that wraps arduino-cli, ESP-IDF and QEMU workers. AVR and RP2040 run in the browser on Wokwi's avr8js and rp2040js. ESP32 (Xtensa and RISC-V) runs on the lcgamboa QEMU fork on the server. STM32 and Raspberry Pi Linux run on QEMU too, but only on the hosted or paid tiers. Analog circuits are solved with ngspice-WASM. Renode and OpenOCD are not used.

### Cited Findings
- Frontend dependencies (`frontend/package.json`, version "3.0.0"):
  - core: `react ^19.2`, `vite ^7.3`, `typescript ~5.9`, `zustand ^5`, `monaco-editor 0.55.1`, `@monaco-editor/react`
  - Wokwi-derived: `@wokwi/elements 1.9.2`, `avr8js 0.21.0`, `rp2040js 1.3.2`
  - flashing and terminal: `esptool-js 0.6.1`, `@xterm/xterm ^6`
  - formatting and files: `@wasm-fmt/clang-format`, `@wasm-fmt/ruff_fmt`, `littlefs`, `jszip`
  - AI and charts: `@google/genai ^0.6`, `recharts`
  - i18n: `i18next`
  - Tests use vitest and jsdom. — [frontend/package.json](R/frontend/package.json)
- Backend (`backend/requirements.txt`): `fastapi 0.115.0`, `uvicorn 0.32.0`, `websockets`, `pydantic 2`, `httpx`, `mcp>=1,<2` (capped because mcp 2.0.0 removed `mcp.server.fastmcp`), `esptool`, `wasmtime>=20` (runs custom-chip WASM inside the QEMU worker), `zstandard` (Pi SD images shipped as .zst). — [requirements.txt](R/backend/requirements.txt)
- Key backend modules:
  - `backend/app/api/routes/compile.py`: multi-file, sync and async compile
  - `compile_chip.py`: custom chip to WASM
  - `libraries.py`: arduino-cli library proxy
  - `simulation.py`: WebSocket bridge to QEMU workers
  - `iot_gateway.py`: HTTP proxy to a simulated ESP32 web server
  - `services/arduino_cli.py`, `services/espidf_compiler.py`
  - `services/build_queue.py`: a priority admission gate with two lanes. — [CLAUDE.md](R/CLAUDE.md)
- AVR data flow: Monaco → Zustand `useEditorStore` → backend arduino-cli → .hex → `AVRSimulator.loadHex()` → CPU loop → port listeners → `PinManager` → wokwi-elements. The loop runs about 267k cycles per `requestAnimationFrame` frame (16 MHz / 60 fps). — [CLAUDE.md](R/CLAUDE.md)
- Where each board family runs:
  - "Browser boards" (AVR, RP2040) run fully client-side on avr8js and rp2040js.
  - "Server boards" (ESP32 family, STM32, Raspberry Pi Linux) "boot a real QEMU machine on the backend and stream GPIO and serial to the canvas". — [README](R/README.md)
- Supported families (README table):
  - **AVR**: Uno, Nano, Mega 2560, ATtiny85 (AttinyCore)
  - **RP2040**: Pico, Pico W (simulated CYW43439 WiFi)
  - **ESP32**: DevKit V1, DevKit-C V4, ESP32-CAM, Lolin32 Lite
  - **ESP32-S3**: DevKit, XIAO S3, Arduino Nano ESP32
  - **ESP32-C3**: DevKit, XIAO C3, C3 SuperMini
  - **STM32** (online or paid only): Blue Pill F103C8/CB, Black Pill F411CE/F401CE, F4 Discovery, Olimex STM32-H405, Netduino 2 / Plus 2
  - **Raspberry Pi Linux** (online or paid only): Zero, 1B+, 2B, 3B, 4B, 5, running "real Pi OS Trixie under QEMU" with Python
  - **Branded boards** (online only): M5Stack Cardputer ADV / Core, Pimoroni Badger 2350 / Galactic Unicorn / Pico Plus 2 W, XIAO ESP32S3 Sense / C6 / RP2040, ESP32-C6 DevKit, DFRobot UNIHIKER M10
  - The README headline says "40 boards · 5 CPU families". — [README](R/README.md), [docs/roadmap.md](R/docs/roadmap.md)
- The docs sidebar also lists **BBC micro:bit** and about 60 board reference pages. The v3.0.5 release notes add an "ESP32-P4 Preview". — [velxio.dev docs](https://velxio.dev/docs/instruments/overview/), [release v3.0.5](https://github.com/davidmonterocrespo24/velxio/releases/tag/v3.0.5)
- Emulated peripherals (roadmap "Implemented"):
  - AVR: PORTB/C/D, Timer0/1/2, USART with auto-baud, ADC, SPI, TWI
  - RP2040: 30 GPIO, UART0/1, ADC + temperature sensor, I2C0/1, SPI0/1, PWM, WFI fast-forward. The oscilloscope gets GPIO transition timestamps "at ~8 ns resolution".
  - ESP32 Xtensa: 40 GPIO, UART0/1/2, ADC, I2C, SPI, RMT/NeoPixel, 16-channel LEDC, WiFi over SLIRP NAT, BLE advertising
  - ESP32-C3: GPIO 0–21, UART0, ADC1, WiFi/BLE
  - Pi: GPIO 0–27 through an RPi.GPIO shim over `ttyAMA1`. — [docs/roadmap.md](R/docs/roadmap.md), [README](R/README.md)
- STM32 docs say the boards are "emulated at the SoC level", without naming the backend. They support "GPIO, timers, UART, and the usual Arduino API surface" via the STM32duino core. The README says STM32 and Pi "need licensed emulator binaries and multi-GB boot images". — [velxio.dev/docs/boards/stm32](https://velxio.dev/docs/boards/stm32/), [README](R/README.md)
- Compile toolchains: arduino-cli (cores `arduino:avr`, `rp2040:rp2040` earlephilhower, `ATTinyCore:avr`), plus **ESP-IDF v5.5.4 + arduino-esp32 3.3.10** for ESP32. ccache and persistent ninja build directories bring rebuilds down to 2–5 s; the first ESP-IDF compile after a cold start takes 5–7 min. — [README](R/README.md)
- Multi-board: several boards share one canvas, each with its own simulator, file group and Serial Monitor. A wire between boards is a single SPICE node, and there is a UART bridge (Arduino ↔ ESP32 ↔ Pi 3). Open PRs #432/#433 (2026-12-03) add an ATmega acting as SPI or I2C slave to a master on another board. — [docs/roadmap.md](R/docs/roadmap.md), [open issues](https://github.com/davidmonterocrespo24/velxio/issues)
- Electrical layer: ngspice-WASM (about a 39 MB lazy chunk). `NetlistBuilder` merges wires with Union-Find. Digital outputs are modelled as Thevenin sources and ADCs read solved node voltages, with the same bridge for QEMU ESP32. Since v2.0.1 the electrical simulation is always on, and LED brightness follows the SPICE current. — [docs/roadmap.md](R/docs/roadmap.md), [CHANGELOG.md](R/CHANGELOG.md)

### Inferences
- The STM32 list (Netduino 2 / Plus 2, Olimex STM32-H405, STM32F4 Discovery) matches QEMU's ARM machine names, and the Blue/Black Pill boards match community QEMU STM32 forks. So the STM32 backend is very likely QEMU-based, not Renode. This is unconfirmed because the docs do not name the backend.
- Fidelity is "Arduino-API level". Peripheral support targets what Arduino and MicroPython sketches use, not full register-accurate SoC models. There is no OpenOCD or GDB path, so production firmware with debugging needs (embeddyn's dsPIC/STM32/C2000-style workflows) falls outside Velxio's scope.

### Gaps
- No published cycle-accuracy or timing-fidelity benchmarks compared with real hardware or Wokwi.
- The STM32 and Pi emulator binaries and their licensing ("licensed emulator binaries") are not documented publicly.

## Component library, wiring and breadboard UX, instruments and debugging

### Takeaway
Velxio has 150+ parts, built on wokwi-elements plus Velxio-native web components ("velxio-" prefix). Wires use orthogonal routing with signal-type colours, and there are full and mini breadboard parts. Instruments are an oscilloscope (with a logic-analyser mode) plus voltmeter/ammeter and a function generator on SPICE. Custom parts are C compiled to WASM with a Wokwi-like chip API. I found no GDB, breakpoint or step debugging.

### Cited Findings
- The catalog has "152+ catalog components across 11 categories (boards, sensors, displays, input, output, motors, logic, analog, passive, electromech, other)". Metadata is auto-generated from the upstream wokwi-elements source plus a Velxio override file (`scripts/generate-component-metadata.ts` writes `components-metadata.json`). Components are Lit web components (wokwi-elements) or vanilla `HTMLElement` + Shadow DOM (Velxio-native). — [docs/roadmap.md](R/docs/roadmap.md), [CLAUDE.md](R/CLAUDE.md), [docs/emulator.md](R/docs/emulator.md)
- v2.0.1 added 44 SPICE-compatible parts (logic gates, transistors, op-amps LM358/TL081/LM741, regulators, relays) and renamed components with a "velxio-" prefix. — [CHANGELOG.md](R/CHANGELOG.md), [docs/roadmap.md](R/docs/roadmap.md)
- Wiring:
  - click-to-connect with an L-shaped preview, orthogonal routing, 20 px grid snap
  - 8 signal-type colours (VCC, GND, digital, analog, PWM, I2C, SPI, USART)
  - segment drag and parallel-overlap auto-offset
  - wire junction nodes and scope probing on any wire, both added in v3.0.5
  - a light theme, also added in v3.0.5
  - — [docs/roadmap.md](R/docs/roadmap.md), [release v3.0.5](https://github.com/davidmonterocrespo24/velxio/releases/tag/v3.0.5)
- Breadboard: the roadmap still lists "Breadboard component — half-size + full-size, auto-rail wiring" as near-term. However, the live docs have Breadboard (full) and Breadboard Mini part pages, and the custom-chip doc mentions breadboard columns. — [docs/roadmap.md](R/docs/roadmap.md); contradicted by [velxio.dev docs parts](https://velxio.dev/docs/parts/passive/breadboard/) and [docs/CUSTOM_CHIPS.md](R/docs/CUSTOM_CHIPS.md)
- In-progress work: wire validation (short detection, missing-GND warnings, dangling pins). The LED already refuses to light unless its cathode is wired to GND. — [docs/roadmap.md](R/docs/roadmap.md), [CHANGELOG.md](R/CHANGELOG.md)
- Instruments: "voltmeter, ammeter, oscilloscope (multi-channel + logic analyzer), function generator (sine/square/triangle/sawtooth)". Planned: oscilloscope FFT, persistent traces, math channels, and **logic-analyser protocol decode (I2C, SPI, UART, 1-Wire)**. A real-time serial plotter is open as a spike (#251). — [docs/roadmap.md](R/docs/roadmap.md), [issue #251](https://github.com/davidmonterocrespo24/velxio/issues/251)
- Serial Monitor: per board, with auto-baud (reads UBRR or peripheral registers), send-to-RX, multiple UARTs on ESP32 (UART0/1/2), and an xterm terminal for the Pi and MicroPython REPL. — [docs/roadmap.md](R/docs/roadmap.md)
- Custom chips:
  - C → WebAssembly with clang + WASI-SDK, using a clean-room header `velxio-chip.h` with `vx_*` APIs: GPIO and pin watch, DAC, I2C slave, SPI slave, UART, attributes, timers, framebuffer, logging
  - metadata file `*.chip.json` with schema `velxio-chip/v1`
  - 30+ example chips (Intel 4004/8080/8086 + 8251/8253/8255/8259, Z80, 74HC595, 24LC256, MCP3008, PCF8574, DS3231…)
  - runs in the browser (`ChipRuntime`, WASI shim) or inside the QEMU worker via wasmtime for ESP32
  - v3.0.5 added "Wokwi zip round-trip", face images, live controls and a bit-banged UART
  - — [docs/CUSTOM_CHIPS.md](R/docs/CUSTOM_CHIPS.md), [docs/roadmap.md](R/docs/roadmap.md), [release v3.0.5](https://github.com/davidmonterocrespo24/velxio/releases/tag/v3.0.5)
- 3D Worlds: a robot scene runs alongside the firmware about 125 times per second. It reads motor direction and PWM (L293D, MOSFET, onboard drivers) and servo pulses, and feeds back line trackers, HC-SR04/URM09/URM37 ultrasonic sensors and MPU6050. It is locked to the board's simulated clock. A World is one `world.html` file and needs WebGL (2D fallback). Examples are a Romeo ESP32-S3 line follower and a Devastator tank. — [velxio.dev/docs/worlds/overview](https://velxio.dev/docs/worlds/overview/)
- IoT: emulated WiFi over QEMU SLIRP and a virtual AP. MQTT reaches public brokers, and `iot_gateway` proxies a real browser to an ESP32 AsyncWebServer. There is also a "Flash real hardware from the browser" feature (esptool-js / Web Serial), backed by the `proWebFlash` seam. — [README](R/README.md), [docs/roadmap.md](R/docs/roadmap.md), [CHANGELOG.md](R/CHANGELOG.md)
- Debugging: neither the repo docs nor the velxio.dev docs sidebar has a debugger, GDB stub or breakpoint feature. The closest items are the Serial Monitor and "Controlling the simulation". — [velxio.dev docs sidebar](https://velxio.dev/docs/instruments/overview/), grep of docs/*.md

### Inferences
- Velxio's instruments are thinner than embeddyn's (no protocol decode yet, no RF/EMC). In exchange, SPICE drives the visuals tightly: LED brightness follows current, and a pot reads real node voltage through an op-amp.
- 3D Worlds is the closest Velxio feature to embeddyn's 3-D view and ODE models. It is a lightweight, sensor-specific approach, not a general physics co-simulation.

### Gaps
- The physics engine and rendering library behind 3D Worlds are not named.
- No published channel count or sample-rate limits for the oscilloscope.

## Code editor, compile/upload flow, libraries, AI

### Takeaway
Velxio uses Monaco with a per-board multi-file workspace. It compiles with arduino-cli or ESP-IDF on the backend and has an Arduino Library Manager UI. It supports Arduino C++, MicroPython, ESP-IDF C and Python (on Pi), and can upload prebuilt .hex/.bin/.elf. AI is a central selling point: chat, Agent and Tutor modes via Gemini, an MCP server, and Claude Code/Codex connections on paid tiers.

### Cited Findings
- Editor:
  - Monaco with multiple files (`.ino/.h/.cpp/.py/.chip.c`) and a separate file group per board on the canvas
  - `key={activeFileId}` gives per-file undo history
  - wasm clang-format and ruff formatters
  - open PR #423 adds jumping from compiler diagnostics to source; PR #420 adds "Local Projects, IntelliSense & Browser-Based Hardware Tools"
  - — [docs/roadmap.md](R/docs/roadmap.md), [CLAUDE.md](R/CLAUDE.md), [frontend/package.json](R/frontend/package.json), [open PRs](https://github.com/davidmonterocrespo24/velxio/issues)
- Compile API: `compileCode(files: SketchFile[], board)` sends `{files, board_fqbn}`. The backend promotes the first `.ino` to `sketch.ino`, and long builds use an async job ID. Pressing Play auto-compiles if the code changed. — [CLAUDE.md](R/CLAUDE.md), [CHANGELOG.md](R/CHANGELOG.md)
- Precompiled firmware (.hex, .bin, .elf) can be uploaded directly. This was added in 2.0.1 (April 2026), after early press said ELF/BIN upload was missing. — [CHANGELOG.md](R/CHANGELOG.md)
- Library Manager: browses and installs from the full Arduino library index. Installs persist in `/root/Arduino` (volume `velxio-arduino-user-libs`). — [docs/roadmap.md](R/docs/roadmap.md)
- Examples: 380–400+ examples (Circuits 190, 100 Days 57, E-Paper 70, Retro Intel/Zilog 43…). There is also an `/tools/image-to-code` page that converts an image to an SSD1306 C byte array. — [docs/roadmap.md](R/docs/roadmap.md), [CLAUDE.md](R/CLAUDE.md)
- AI features:
  - in-editor chat, Agent mode, Tutor mode and "Create with AI", with credit quotas per plan
  - "Connect Claude Code or Codex (PRO)"
  - the frontend depends on `@google/genai`
  - — [velxio.dev/pricing](https://velxio.dev/pricing), [docs sidebar](https://velxio.dev/docs/instruments/overview/), [frontend/package.json](R/frontend/package.json)
- MCP server in the OSS backend:
  - stdio (`backend/mcp_server.py`) and SSE (`backend/mcp_sse_server.py`, port 8002)
  - 7 tools: `compile_project`, `run_project`, `import_wokwi_json`, `export_wokwi_json`, `create_circuit`, `update_circuit`, `generate_code_files`
  - circuits use Wokwi part types (`wokwi-led`, `wokwi-resistor`…) with `from_part/from_pin/to_part/to_pin` connections
  - — [docs/MCP.md](R/docs/MCP.md)
- VS Code extension: `vscode-extension/` contains `velxio-simulator-0.1.0.vsix` and `0.2.0.vsix` plus a webview. Version 2.0.1 calls it a "skeleton for local simulation". — [repo contents](https://github.com/davidmonterocrespo24/velxio/tree/master/vscode-extension), [CHANGELOG.md](R/CHANGELOG.md)
- Velxio CI (paid):
  - `velxio-cli run --expect-text "…" --timeout 10000 .`
  - reads `velxio.toml` or **`wokwi.toml`**, Wokwi-format `diagram.json`, and an optional `scenario.yaml` (wait for serial, send text, wait on the simulated clock, check a pin, set a part control)
  - GitHub Action available
  - billed in simulated minutes: Maker 200/mo, Pro 2,000/mo
  - "Coming from Wokwi CI" migration page
  - — [velxio.dev/docs/ci](https://velxio.dev/docs/ci/)

### Inferences
- The Wokwi-compatible CI and diagram.json are a deliberate migration path for Wokwi users. Embeddyn could make the same bet for importing community circuits.

### Gaps
- The AI model or provider behind the hosted agent is not stated beyond the `@google/genai` dependency.

## Deployment, offline use, sharing and project format

### Takeaway
The OSS edition is a single Docker image (`ghcr.io/davidmonterocrespo24/velxio:master`, amd64+arm64) with nginx + FastAPI, no DB and no auth. Projects are portable `.vlx` JSON files. The Tauri desktop app (Pro, 30-day trial, licence check with an offline grace period) bundles QEMU. Sharing, accounts, GitHub Sync and private projects exist only on velxio.dev.

### Cited Findings
- Docker: `docker run -p 3080:80` with 5 named volumes: `/app/data`, `/root/.arduino15`, `/root/Arduino`, `/var/cache/ccache`, `/var/lib/velxio-build`. It is built from `Dockerfile.standalone`, with `Dockerfile.espidf-toolchain` as a prebuilt toolchain image, and published to GHCR and Docker Hub on every push to master. Docker Compose builds from source (~10–15 min the first time). A manual install (Node 18+, Python 3.12+, arduino-cli) only gets the AVR and RP2040 boards. — [README](R/README.md), [CLAUDE.md](R/CLAUDE.md)
- The self-hosted image runs AVR, Pico and ESP32 (incl. S3/C3). "STM32, Raspberry Pi Linux, the ESP32-C6 and the partner boards are only available online at velxio.dev". — [README](R/README.md)
- Telemetry and news: `VELXIO_NEWS=on` by default. The backend fetches a velxio.dev news feed (anonymous, cached ~6 h), and setting it to `off` disables it. — [README](R/README.md)
- Desktop app:
  - built with **Tauri** (not Electron), for Windows (.exe, signed), macOS (.dmg, notarized) and Linux (AppImage, .deb)
  - bundles `libqemu-xtensa`, `libqemu-riscv32` and `qemu-system-aarch64`, and manages arduino-cli and ESP-IDF itself
  - first launch downloads about 200 MB (AVR+RP2040), or about 900 MB with ESP-IDF
  - Pro-only with a 30-day trial; `vlx_pro_*` keys, deep-link sign-in, offline grace of about 14 days
  - — [docs/desktop-app.md](R/docs/desktop-app.md)
- Project format: `.vlx` is "single-file JSON snapshot of boards, file groups, components, wires, VFS contents, electrical-sim state", versioned and handled by `frontend/src/utils/vlxFile.ts`. In OSS, Save downloads a `.vlx` file. — [docs/roadmap.md](R/docs/roadmap.md), [CLAUDE.md](R/CLAUDE.md)
- Wokwi interop: diagram.json import and export through MCP and CI; better import fallbacks for unknown parts are "in progress". Custom chips can round-trip as Wokwi zips. — [docs/MCP.md](R/docs/MCP.md), [docs/roadmap.md](R/docs/roadmap.md), [release v3.0.5](https://github.com/davidmonterocrespo24/velxio/releases/tag/v3.0.5)
- Sharing on velxio.dev: public projects on Free, unlisted links on paid plans, private projects plus GitHub Sync, BOM export and schematic PNG on Pro. Real-time multiplayer is a "long-term" roadmap item. — [velxio.dev/pricing](https://velxio.dev/pricing), [docs/roadmap.md](R/docs/roadmap.md)

### Inferences
- The pure OSS build works offline for the browser boards once the image is pulled. ESP32 also works offline inside Docker, but compiling needs the cores and libraries cached first.

### Gaps
- I did not inspect the full `.vlx` schema or its version field.

## Limitations, open issues and roadmap

### Takeaway
The main gaps are: no hardware debugger, a single maintainer, paywalled STM32/Pi, docs that drift between files, and reported build flakiness on ESP32. Planned items are protocol decode, undo/redo, more boards (Teensy, RP2350, AVR-DA, ESP8266 requested), multiplayer and hardware-in-the-loop.

### Cited Findings
- Open issues on 2026-12-03:
  - #430 "ESP32-S3 + MicroPython boot-loops on self-hosted instance"
  - #427 "GPIO layout of Raspberry PIs incorrect"
  - #429 Pico and Pico W images identical
  - #396 "KY-040 example hangs at 'Checking circuit…'"
  - feature requests: Arduino UNO R4 (#392), micro:bit (#362), Mega XMEM (#317), ESPHome (#264), multi-channel relay / AC contactor part (#373), ESP8266 / Wemos D1 mini (#113, open since 2026-04-11)
  - — [GitHub issues API](https://api.github.com/repos/davidmonterocrespo24/velxio/issues?state=open)
- Roadmap planned items:
  - near-term: undo/redo for code and canvas, breadboard auto-rail, STM32/RP2350/AVR-DA/Teensy 4.x boards
  - mid-term: FFT and math channels, logic-analyser protocol decode, VL53L0X/MAX30102/ADS1115 models, AVR EEPROM persistence, a WebGPU canvas for 200+ components
  - long-term: multiplayer, an embedded tutorial system, mobile, **hardware-in-the-loop** (real serial device bridged to the canvas)
  - — [docs/roadmap.md](R/docs/roadmap.md)
- Notable maintenance incident: mcp 2.0.0 broke collection of all 295 backend unit tests silently from 2026-07-29 until the dependency was capped. — [backend/requirements.txt comment](R/backend/requirements.txt)

### Inferences
- Some roadmap items have partly shipped (STM32, breadboard), so the roadmap file is unreliable. Treat the README, release notes and live docs as the current state.

### Gaps
- No public SLA or support commitments beyond those in the commercial-license text.

## Which Velxio features are most worth adopting in embeddyn

### Takeaway
Embeddyn already goes deeper (Renode/OpenOCD real firmware, ~40 boards including industrial MCUs, RF/EMC, ODE component models, a pin configurator, Electron). Velxio's lessons are about accessibility and the surrounding ecosystem: Wokwi-format interop, zero-install browser-side cores, an always-on SPICE layer, a C→WASM custom-chip SDK, a portable single-file project, CI with scenarios, MCP tools and a large example gallery.

### Cited Findings (features, each sourced above)
- Wokwi `diagram.json` and `wokwi.toml` import/export (MCP tools and CI) — [docs/MCP.md](R/docs/MCP.md), [velxio.dev/docs/ci](https://velxio.dev/docs/ci/)
- Headless CI runner with `scenario.yaml` (serial expect, pin checks, part controls on simulated time) and a GitHub Action — [velxio.dev/docs/ci](https://velxio.dev/docs/ci/)
- MCP server with circuit create/update, compile and run tools — [docs/MCP.md](R/docs/MCP.md)
- Browser-side avr8js/rp2040js boards that need no server — [README](R/README.md)
- Always-on ngspice-WASM with digital-to-Thevenin and ADC-to-node-voltage bridges — [docs/roadmap.md](R/docs/roadmap.md)
- Custom chips in C to WASM (`velxio-chip.h`, `*.chip.json` `velxio-chip/v1`) that run in the browser or in the emulator worker — [docs/CUSTOM_CHIPS.md](R/docs/CUSTOM_CHIPS.md)
- `.vlx` single-file portable project — [docs/roadmap.md](R/docs/roadmap.md)
- Multi-board canvas with UART and SPI/I2C board-to-board bridges — [docs/roadmap.md](R/docs/roadmap.md), [open PRs #432/#433](https://github.com/davidmonterocrespo24/velxio/issues)
- Emulated WiFi (SLIRP) plus an HTTP gateway into the simulated device; Web Serial flashing of real boards (esptool-js) — [README](R/README.md), [CHANGELOG.md](R/CHANGELOG.md)
- 3D "Worlds" robot scenes synced to the MCU clock — [velxio.dev/docs/worlds/overview](https://velxio.dev/docs/worlds/overview/)
- Large curated example gallery with board/difficulty filters — [README](R/README.md)

### Inferences
- Highest value for embeddyn, ranked:
  1. Wokwi diagram.json import, which unlocks a large community corpus.
  2. A headless scenario-based CI runner over Renode (embeddyn already has Robot-Framework-capable Renode, so a `scenario.yaml`-style front end is cheap).
  3. A WASM custom-chip API compatible with Wokwi's chip API, to complement embeddyn's ODE component builder for digital parts.
  4. An MCP tool surface for agent-driven circuit editing.
  5. In-browser avr8js/rp2040js cores for instant, server-less starts.
  6. ESP-IDF/arduino-cli caching (ccache plus persistent build-directory volumes) to keep recompiles in seconds.
- Areas where embeddyn is ahead and Velxio has no equivalent: GDB/OpenOCD debugging, Renode-modelled industrial MCUs, RF/EMC analysis, a pin configurator, and ODE-based mechatronic co-simulation. Velxio's 3D Worlds is narrower.
- Velxio is AGPL with a CLA, so embeddyn should reimplement these ideas rather than copy code, unless embeddyn's own licence is AGPL-compatible.

### Gaps
- I did not test Velxio hands-on (the task was read-only), so all fidelity claims come from the project's own docs and one press review.
