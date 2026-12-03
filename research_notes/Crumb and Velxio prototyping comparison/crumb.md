# CRUMB (crumbsim.com) from a prototype-building perspective

Research date: 2026-12-03. Identity check: crumbsim.com's footer reads "© 2026 Michael Bushell. Made in the UK" and links to Steam app 2198800 (CRUMB Circuit Simulator) and 5169160 (CRUMB Advanced), the iOS app id1639868071 (seller Vital Group Limited, website crumbsim.com) and youtube.com/@crumbsim. All three listings name Mike Bushell or Vital Group and link back to crumbsim.com. That rules out the unrelated "Crumb" hardware boards, crypto projects and apps. Source pages were read directly: the crumbsim.com HTML (WebFetch failed, so I used curl with text extraction), the Steam store pages, the Steam news API for app 2198800 and Steam community reviews.

Important framing: **there are two products.**
- **CRUMB Circuit Simulator (1.x)** has been sold since November 2022. Its last patch was 1.3.5, released in January 2025.
- **CRUMB Advanced (2.0)** is a full rewrite in Godot/.NET 8. Its Steam page went live on 2026-11-20 and launch is planned for Q1 2027. As of December 2026 it is **unreleased**. Everything on the new crumbsim.com describes CRUMB Advanced, and several guide pages carry a "Beta: this feature is still in development" label. Treat those capabilities as announced or documented, not independently verified.

## 1. What CRUMB is: maker, platforms, versions, business model

### Takeaway
CRUMB is a one-person commercial project from the UK (Mike Bushell, trading as Vital Group Limited). It is a closed-source, paid, desktop 3-D breadboard simulator sold on Steam, with more than 100,000 copies sold. The 2.0 rewrite, "CRUMB Advanced" (Windows, macOS and Linux), is due early 2027 and will be free to existing owners, with an optional paid Supporter DLC.

### Cited Findings
- **Developer and publisher:** Mike Bushell, a one-person project with "no publisher and no marketing". — [Steam CRUMB](https://store.steampowered.com/app/2198800/); [Steam news 2026-09-15 "100,000 copies sold"](https://store.steampowered.com/news/app/2198800)
- **The iOS app's seller is Vital Group Limited.** — [App Store](https://apps.apple.com/gb/app/crumb/id1639868071)
- **Timeline:**
  - iOS app 1.0: 16 Aug 2022. 1.0.3: 29 Aug 2022, which is also the last iOS update. Price £7.99, rating 4.0/5 from 22 ratings. Runs on iPhone, iPad and visionOS. — [App Store](https://apps.apple.com/gb/app/crumb/id1639868071)
  - Steam release: 18 Nov 2022. — [Steam CRUMB](https://store.steampowered.com/app/2198800/)
  - macOS build on Steam: 7 Dec 2022. — [Steam news 2022-12-07](https://store.steampowered.com/news/app/2198800)
  - 2022 coverage listed Steam, the Apple App Store and Google Play. Commenters said there was no free or trial version and no source code. — [Hackaday, 29 Nov 2022](https://hackaday.com/2022/11/29/prototyping-the-prototype/)
  - v1.3: 27 Nov 2024, the "speed update". Hotfixes 1.3.1 to 1.3.5 followed through 30 Jan 2025. — [Steam news](https://store.steampowered.com/news/app/2198800)
  - "Goodbye Unity, hello Godot!": 10 Sep 2025. — [Steam news](https://store.steampowered.com/news/app/2198800)
  - 2.0 dev diaries ran March to October 2026 (IDE, shaders, SPI/I2C, prototyping wires, physics, DOOM, real-hardware flashing). — [Steam news](https://store.steampowered.com/news/app/2198800)
  - New crumbsim.com launched: 30 Oct 2026. — [Steam news 2026-10-30](https://store.steampowered.com/news/app/2198800)
  - CRUMB Advanced store page live: 20 Nov 2026, "Early 2027". — [Steam news 2026-11-20](https://store.steampowered.com/news/app/2198800)
- **Original CRUMB on Steam:**
  - Price: €8.79 on the EU store.
  - Reviews: "Mostly Positive", 79% of 866 all-time reviews; "Very Positive", 93% of 46 recent reviews.
  - Requirements: Windows 8+, i3, 4 GB RAM.
  - Steam features: Single-player and Family Sharing.
  - Source: [Steam CRUMB](https://store.steampowered.com/app/2198800/)
- **CRUMB Advanced:**
  - Platforms: Windows, macOS and SteamOS/Linux. Release planned for Q1 2027; price not listed.
  - Minimum requirements: Win10, i5-8th gen, 8 GB RAM, DX12. macOS 12 or M1. Ubuntu 22.04 with Vulkan.
  - Recommended: 16 GB RAM and a "low-latency audio interface".
  - Steam features: Achievements, Workshop and level editor.
  - Source: [Steam CRUMB Advanced](https://store.steampowered.com/app/5169160/CRUMB_Advanced/)
- **Business model:** anyone who owns CRUMB on CRUMB Advanced's launch day gets it free and automatically. There will be an optional "CRUMB Supporter" DLC. It is a separate title rather than an update so that existing builds are not wiped. — [Steam news 2026-11-20](https://store.steampowered.com/news/app/2198800); [crumbsim.com](https://crumbsim.com/)
- **Homepage claims:** "100,000+ copies of CRUMB sold on Steam", 3 platforms, Steam Workshop and 10 tiers of learning challenges. — [crumbsim.com](https://crumbsim.com/)
- **Tech stack history:**
  - 1.x was Unity/C# with a C++ "MatrixMath.dll". — [Steam news 2025-01-30 Hotfix 1.3.5](https://store.steampowered.com/news/app/2198800); [Steam news 2024-11-27](https://store.steampowered.com/news/app/2198800)
  - 2.0 is Godot with .NET 8 C# scripting. — [Steam news 2025-09-10](https://store.steampowered.com/news/app/2198800); [Steam news 2026-04-26](https://store.steampowered.com/news/app/2198800)
- **No web, VR or browser version.** The visionOS listing is just the iOS app running on Vision Pro. — [App Store](https://apps.apple.com/gb/app/crumb/id1639868071)

### Inferences
- CRUMB is a game-store product (Steam, priced under €10, achievements, Workshop) aimed at hobbyists and education, not an engineering tool. There is no open source, no server or Docker deployment and no browser version. That is the opposite distribution model to embeddyn's web/Electron/Docker approach.
- Its single-developer pace explains the 2023 to 2025 gap and the "abandoned" reviews (section 6).

### Gaps
- I could not confirm whether the Google Play app is still listed; it was not checked.
- CRUMB Advanced's price for new buyers is not published.
- There is no exact launch date.

## 2. Simulation engine and fidelity, including microcontrollers

### Takeaway
The analog core is a custom SPICE-style MNA solver: stamped conductances and sources, Newton iterations, companion models and a KLU-type sparse LU written in C# and C++. It is not ngspice. It runs at a fixed tick of 1 kHz to 1 MHz (default 100 kHz), deterministically and in lockstep with a rigid-body physics engine. In CRUMB Advanced, MCUs run real compiled firmware cycle by cycle: ATmega328, ATmega2560, RP2040, ESP32 and ESP32-C3. Arduino sketches compile in-app, and simulated Wi-Fi, ESP-NOW and BLE are included. The 1.x Arduino support was weak, as the developer admits.

### Cited Findings
- **Solver internals (component docs):**
  - Parts "stamp" conductances, current sources and VCCS/CCCS into `CircuitSimulation`.
  - Each tick of `Simulation.TimeStep` may solve "several times (Newton passes) until nonlinear parts agree".
  - Reactive parts use companion models: C/dt for a capacitor, 1/(R+L/dt) for a winding, plus a history current.
  - Source: [crumbsim.com/components/circuit-logic](https://crumbsim.com/components/circuit-logic/)
- **v1.3 solver rework:**
  - Moved to a "high performance KLU-type algorithm". The symbolic factorisation is computed once, with refactorisation every timestep.
  - Uses unsafe C# with C++ for the matrix.
  - Claimed "20,000%+ faster" and up to 96,000 Hz simulation rate on some circuits.
  - Ben Eater's 8-bit CPU runs at about 2,000 Hz on a 2019 MacBook Pro.
  - Source: [Steam news 2024-11-27 "v1.3 is now available"](https://store.steampowered.com/news/app/2198800); [Steam news 2024-10-24](https://store.steampowered.com/news/app/2198800)
- **Electrical rate:** 1 kHz to 1 MHz, default 100 kHz. The status line shows the achieved speed against real time (1.00x). Electrical and physics both run "in lockstep, at fixed rates... deterministic", so a reopened circuit behaves identically. The exception is Unthrottled/Auto Throttle pacing. — [Guide: workspace](https://crumbsim.com/guide/workspace/); [Guide: physics](https://crumbsim.com/guide/physics/)
- **Scope resolution:** the scope plots one point per electrical step, which is 10 µs at the default rate. For fast signals the user must raise the rate. — [Guide: instruments](https://crumbsim.com/guide/instruments/)
- **Marketing claims:** "Analog into the megahertz". The developer claims "Megahertz level simulation speed in certain configurations". — [crumbsim.com](https://crumbsim.com/); [Steam news 2026-09-12](https://store.steampowered.com/news/app/2198800)
- **Failure modelling:**
  - Parts fail on over-power, over-current or wrong voltage, get a red outline, stop conducting and can smoke, spark or pop.
  - Source short-circuit detection: over 1 A by default, for 50 ms.
  - Diagnostics include "Circuit cannot be solved" (floating circuit) and "redundant ideal source".
  - The 9 V battery has internal resistance and drains.
  - Source: [Guide: building circuits](https://crumbsim.com/guide/building-circuits/)
- **Supported MCUs in CRUMB Advanced:**

  | Family | Chip | Boards it compiles for |
  |---|---|---|
  | AVR | ATmega328 | Nano, Uno, Pro Mini, Mini |
  | AVR | ATmega2560 | Mega 2560, Mega ADK |
  | ARM | RP2040 (dual core) | Pico, Pico W (no radio) |
  | Xtensa | ESP32 (dual core) | DevKit V1, ESP32 Dev Module |
  | RISC-V | ESP32-C3 | Dev Module, SuperMini |

  - The firmware "runs the same machine code... cycle by cycle". A loose wire, missing pull-up or brown-out behaves as it would on real hardware.
  - Only the developer can add chips. Users can build boards around supported chips with "Add MCU Module".
  - Source: [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/)
- **Firmware flow:**
  - In-app Script Editor with Arduino completion. Saving compiles and hot-loads the firmware even while the simulation runs. The first ESP32 build takes "a minute or more".
  - Library zips are added per board.
  - External firmware loads as .hex (AVR), .uf2/.bin (RP2040) or a full flash .bin (ESP32).
  - Export .hex is supported.
  - Board states: Running, In reset, Crashed, In bootloader and Unpowered.
  - Clock menu with "turbo" overclock.
  - Serial monitor, one per board.
  - "Private headers" keep secrets such as Wi-Fi keys out of saved or shared circuits.
  - Source: [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/)
- **Peripherals and wireless:**
  - UART, I2C and SPI to library parts (SSD1306, ST7735, DHT22, DS18B20, WS2812) with their standard Arduino libraries. Board-to-board UART and SPI work.
  - Limitation: an I2C peripheral board "can't answer reads yet".
  - ESP32: simulated "CrumbNet" access point, ESP-NOW, BLE scanning with "CrumbBeacon", and an opt-in outbound-only "Real internet" proxy that blocks private addresses.
  - Source: [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/)
- **Flash to real hardware:** a "Flash board" button over a USB port recompiles for the real clock. — [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/); [Steam news 2026-08-13 "Real life == Sim Life"](https://store.steampowered.com/news/app/2198800)
- **DOOM demo:** running in the 2.0 dev build with I2S audio. — [Steam news 2026-08-05](https://store.steampowered.com/news/app/2198800)
- **Developer on 1.x:** "The Arduino implementation in the current version of CRUMB is not up to standard". — [Steam news 2026-07-14](https://store.steampowered.com/news/app/2198800)
- **2022 reviews:** a r/arduino launch review described the Arduino Nano as an "experimental preview". — [r/arduino via redlib mirror, Nov 2022](https://redlib.hackliberty.org/r/arduino/comments/yywd24/crumb_is_now_available_on_steam_taken_the_time_to)
- **Live audio:** the electrical rate doubles as the audio sample rate. WAV, microphone and audio-interface input feed into circuits (guitar pedals). Output goes to speakers, with spatial audio and DC removal. — [Guide: audio](https://crumbsim.com/guide/audio/)

### Inferences
- The fixed-step companion-model MNA is the classic "Falstad-style plus Newton" design. It suits real-time interactivity but has no AC/small-signal, DC sweep, noise or Monte-Carlo analyses. None are mentioned anywhere in the docs.
- Fidelity at 100 kHz is limited for fast digital edges and RF. embeddyn's ngspice and RF/EMC paths sit in a different class.
- MCU coverage is narrow: 5 chips, all Arduino-ecosystem hobby parts. There are no STM32, dsPIC, C2000 or RL78 chips and no debugger (GDB) access. embeddyn's Renode/OpenOCD support for about 40 boards is far broader and engineering-oriented.
- CRUMB's tight per-cycle pin-to-analog coupling is the notable part: firmware pins drive the MNA solve directly, so brown-out and missing pull-ups show up naturally.

### Gaps
- The docs do not name the integration method explicitly. Backward-Euler-like companions are implied by "C/dt", and trapezoidal integration is not stated.
- No published accuracy validation against SPICE. The developer invited reports of sim-versus-real discrepancies ([Steam news 2025-05-06](https://store.steampowered.com/news/app/2198800)).
- It is unclear whether the AVR, RP2040 and ESP32 cores are home-grown or based on simavr, rp2040js or QEMU. This is not disclosed.
- The DOOM demo platform (RP2040 or ESP32) is not stated.

## 3. Component library and custom components

### Takeaway
The built-in library spans passives, semiconductors, 74xx logic, timers, EEPROM, op-amps, displays, sensors, motors, audio jacks, breadboards and perfboards. No total count is published. CRUMB Advanced's standout feature is a full in-app component editor: a 3-D model with markers, a sandboxed C# "circuit logic" stamp plus "component logic" for physics and visuals, custom shaders, hot reload and sharing on the Steam Workshop.

### Cited Findings
- **CRUMB 1.x component list:**
  - Resistors, capacitors and inductors.
  - Tactile, slide and DIP switches.
  - Diodes, BJTs, MOSFETs and SCRs.
  - LEDs, transducers and 7-segment, LCD and TFT displays.
  - DC power supplies and signal generators.
  - Logic, timer, counter, memory, EEPROM and op-amp ICs.
  - A "fully programmable microcontroller".
  - Code and hex editors, a 4-channel scope, and current, voltage and logic visualisation.
  - Source: [Steam CRUMB](https://store.steampowered.com/app/2198800/)
- **Named 1.x parts:**
  - 74HC245 and 74HC273, from hotfix notes. — [Steam news 2024-11-30](https://store.steampowered.com/news/app/2198800)
  - Ben Eater 8-bit CPU example with EEPROM microcode. — [Steam news 2024-11-27](https://store.steampowered.com/news/app/2198800)
- **CRUMB Advanced toolbox categories:** Power, Passive, Semiconductor, Integrated Circuits, Digital Logic, Microcontrollers, Input Output, Sensors, Measurement, Prototyping, Protection and Miscellaneous. Fuzzy search also surfaces Workshop matches. — [Guide: building circuits](https://crumbsim.com/guide/building-circuits/)
- **Claimed scope for CRUMB Advanced:** "household wiring, fluorescent tubes and 3-phase power", plus breadboard and perfboard/soldering. — [Steam news 2026-11-20](https://store.steampowered.com/news/app/2198800); [Steam CRUMB Advanced](https://store.steampowered.com/app/5169160/CRUMB_Advanced/)
- **Component model:**
  - A component is a 3-D scene with four marker groups: Rendering, Connections, Scripting and Physics.
  - It carries two code halves. Circuit logic is purely electrical and runs every simulation tick. Component logic handles movement, light, forces and sensing, and runs every frame and physics step.
  - The two halves exchange plain numbers only, through `UserData`.
  - Design principle: "Everything is built from general tools... It never gives you 'be a motor'". The shipped library uses the same tools users get.
  - Source: [crumbsim.com/components](https://crumbsim.com/components/)
- **Component editor:**
  - User code is checked against a type and namespace whitelist before compiling, so Workshop parts cannot reach files or the network.
  - Live compile with IntelliSense-style completion and source generation from the hierarchy.
  - Programmable shaders.
  - Source: [API reference](https://crumbsim.com/reference/); [Steam news 2026-04-26](https://store.steampowered.com/news/app/2198800); [Steam news 2026-05-05](https://store.steampowered.com/news/app/2198800)
- **Worked examples:** a GL5528 photoresistor and a geared DC motor (back-EMF winding plus gearbox). — [crumbsim.com](https://crumbsim.com/); [example LDR](https://crumbsim.com/components/example-ldr/)
- **Workshop:**
  - Shares parts, not whole circuits.
  - Every part has a permanent ID, and missing Workshop parts auto-download when a circuit opens.
  - Version update indicators, ratings (shown at 5+ votes) and Export/Import of part files without the Workshop.
  - Source: [Guide: workshop](https://crumbsim.com/guide/workshop/)
- **API docs** are generated from source (commit fcec660d, 2026-10-29). — [API reference](https://crumbsim.com/reference/)

### Inferences
- The circuit-logic/component-logic split is very close to embeddyn's component builder with ODE models. CRUMB's stamp API (StampConductanceDynamic, StampCurrentSourceDynamic, PreStep/Step hooks) is a clean, documented contract worth comparing against.
- The sandbox whitelist plus Workshop distribution is a model for safe sharing of community parts.

### Gaps
- No count of built-in components is published.
- No SPICE model import: no .model or .subckt support is mentioned, and parts are hand-coded in C#.

## 4. Breadboard and wiring UX, instruments, visual feedback

### Takeaway
The 3-D breadboard bench is CRUMB's core identity. It offers snap-to-hole placement, bendable component legs, routable jumper wires, DuPont "prototyping wires" with a 10-colour cycle, and probes clipped onto any pin. The multimeter and scope behave like real instruments, including loading the circuit. Voltage, Current and Logic overlays and parts that smoke or pop make faults visible.

### Cited Findings
- **Placement and connections:**
  - Ctrl snaps a part into the holes; Shift aligns it.
  - Legs and leads are wires that can be reshaped in Wiring mode.
  - Display Connections and Show Connection Names help check the wiring.
  - Anchors provide mechanical welds.
  - Source: [Guide: building circuits](https://crumbsim.com/guide/building-circuits/)
- **Wires:**
  - Jumper wires take right-click corners, Alt-drag to add points, and Escape to step back. They can be "Mount to Part…" so a cable rides on a moving robot arm.
  - Prototyping wires are DuPont male/female and join pins without a breadboard.
  - Source: [Guide: building circuits](https://crumbsim.com/guide/building-circuits/)
- **Bench handling:**
  - Paste Special makes arrays of copies with an offset and iteration count.
  - 50-step undo per tab.
  - Multi-tab circuits.
  - Dockable panels with saved layouts.
  - WASD fly camera.
  - Source: [Guide: workspace](https://crumbsim.com/guide/workspace/)
- **Multimeter:**
  - Modes: DCV, ACV (RMS), DCA, continuity and Ω.
  - Ranges: 200 mV–1000 V, 200 µA–10 A, 200 Ω–2 MΩ, plus AUTO.
  - Meter loading: 10 MΩ on volts, 0.01 Ω on amps.
  - Source: [Guide: instruments](https://crumbsim.com/guide/instruments/)
- **Scope:**
  - Four channels, colour-coded, measured against ground.
  - 50 mV–20 V/div and 10 µs–1 s/div.
  - Edge trigger with level control; INV; RUN/STOP.
  - FFT in dBV with harmonic markers.
  - Readouts of Vpp and frequency.
  - Only one multimeter and one scope at a time.
  - Source: [Guide: instruments](https://crumbsim.com/guide/instruments/)
- **Views and labels:**
  - Voltage View tints wires cyan or magenta, with an optional log scale.
  - Current View animates current flow but slows the simulation.
  - Logic View lights dots on logic pins.
  - Printed and floating labels are available.
  - Source: [Guide: instruments](https://crumbsim.com/guide/instruments/)
- **Physics:**
  - Rigid bodies with mass, friction, bounce, soft surfaces and collider shapes.
  - Joints.
  - Environment zones for temperature, humidity, light or user-defined values.
  - Surface fields such as `IrReflectance: 0.8` for sensor beams.
  - 100 m floor with gravity.
  - Source: [Guide: physics](https://crumbsim.com/guide/physics/); [crumbsim.com](https://crumbsim.com/)
- **Learning campaign:** 10 tiers with 97 challenges in total (10/8/10/10/10/10/9/10/10/10), checked live while the circuit runs. Locked bench parts and "on the shelf" component values mimic a real kit. — [Guide: learning](https://crumbsim.com/guide/learning/)

### Inferences
- Features worth noting for embeddyn's breadboard view:
  - Probe-on-hole instruments that model meter loading.
  - Voltage colour tinting with a log scale.
  - Logic-pin dots.
  - Failure panel with Pause on Fail and Reset Failures.
  - Paste Special arrays.
  - Bendable legs.

### Gaps
- No public figures on the maximum circuit size or frame rate for CRUMB Advanced.

## 5. 3-D visuals, sharing, collaboration and export

### Takeaway
CRUMB is fully 3-D (Godot) with configurable rendering. Sharing is file- and Workshop-based: small circuit files reference part IDs and embed sketches, audio and settings. There is no real-time collaboration and no cloud. Nothing exports to a schematic, netlist, PCB or BOM; the only "export" to the real world is firmware (.hex, or flashing a USB board).

### Cited Findings
- **3-D view settings:** perspective or orthographic, shadow and texture quality, render scale, anti-aliasing, glow and depth of field. — [Guide: workspace](https://crumbsim.com/guide/workspace/)
- **Circuit files:**
  - Files are small, refer to parts by permanent ID and embed sketches, audio clips and inspector settings.
  - Self-made parts must be shared via the Workshop or exported, or they appear as red boxes.
  - Source: [Guide: workspace](https://crumbsim.com/guide/workspace/)
- **Workshop:** shares parts only, not circuits. — [Guide: workshop](https://crumbsim.com/guide/workshop/)
- **Firmware export:** Export .hex and Flash board. — [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/)
- **No PCB or schematic export:** no mention of schematic view, netlist, KiCad, Gerber or BOM export was found in the guide, API reference or store pages. The keyword search covered all fetched pages. — [crumbsim.com guide](https://crumbsim.com/guide/)
- **Schematics in challenges:** learning challenges include "THE DRAWING", a circuit diagram, as a static reference. — [Guide: learning](https://crumbsim.com/guide/learning/)

### Inferences
- CRUMB has no schematic-editor-to-PCB path. That is a clear differentiator for embeddyn, which has a schematic editor plus breadboard and a pin configurator.

### Gaps
- Unknown whether the circuit file format is documented, text or binary.

## 6. Known limitations, user complaints and roadmap

### Takeaway
Most complaints about 1.x concern a clunky UI (no multi-select, wires hard to move, confirm-placement clicks, missing shortcuts), a weak Arduino Nano implementation, a thin analog library and instruments, slowdowns and unrecoverable glitches on larger circuits, and a perceived abandonment during 2023–2025 while the sequel was built. The developer says CRUMB Advanced fixes most of these (undo, copy and paste, a real scope and multimeter, real firmware). The roadmap is now a public, Steam-owner-voted tracker.

### Cited Findings
Negative Steam reviews. Dates come from Steam community pages; dates without a year are presumably 2026.
- **"…The core simulation is great… It's the interaction design (the user experience) that lets it down…"** The reviewer says moving a part takes a multi-step select, move and confirm, and that there is no undo. Posted 13 Sep. — [Steam negative reviews](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **"…anything analogue beyond the very basics is not possible."** The reviewer asked for a better scope (V/div, timebase), a custom PSU and signal generator beyond 12 V and 4 waveforms, and more analog parameters. Posted 1 Mar 2025. — [same](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **Arduino compile problems:** the reviewer "could not get a single one [Arduino project] to actually compile", with useless compiler errors. Posted 8 May. — [same](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **"Abandoned" or "buggy demo" complaints** while the sequel was in development: 17 Nov 2023, 26 Mar 2024 and 30 Nov 2023. One also reports slowdown on modest circuits. — [same](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **Multi-select and wire-moving:** no multi-select and wires cannot be moved. "As an educational tool, it's perfectly fine." Posted 20 Feb 2025. — [same](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **Shortcuts and placement:** no shortcuts, middle-mouse pan rubber-bands, redundant confirm-placement. Posted 27 Nov 2025. — [same](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **Unrecoverable sessions:** the board, power supply or simulation "irrecoverably quits working", which does not happen in Wokwi. The Nano is underdeveloped. 2025 update to a 2023 review. — [same](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **Launch-era bugs (2022):** crashes caused by locale number formats (CultureInfo), a duplicated FPS display, a limited IC range. — [Steam news 2022-11-26/29](https://store.steampowered.com/news/app/2198800); [Steam negative reviews](https://steamcommunity.com/app/2198800/negativereviews/?browsefilter=toprated&l=english)
- **1.3.x stability fixes:** a memory leak in MatrixMath.dll on large circuits, diode convergence fixes and removal of AVX2. — [Steam news Nov 2024–Jan 2025](https://store.steampowered.com/news/app/2198800)
- **2022 Hackaday commenters:** closed source and store-only, simulation slowing to about 10 Hz on a larger build, and breadboard parasitics (contact resistance, wire L and C) not modelled. — [Hackaday 2022](https://hackaday.com/2022/11/29/prototyping-the-prototype/)
- **Kiteeater review:** not yet a serious alternative to capable circuit simulators. — [kiteeater review](https://kiteeater.neocities.org/reviews/software/crumb.html)
- **Developer statement (2026-03-24):** "nearly ALL of the quality of life UX features requested in reviews" are implemented in 2.0: copy, paste, duplicate, undo and redo. — [Steam news 2026-03-24](https://store.steampowered.com/news/app/2198800)
- **Roadmap and tracker:**
  - Public roadmap and bug/feature tracker on crumbsim.com.
  - Posting requires signing in with a Steam account that owns CRUMB. Owners vote.
  - Bug reports open when CRUMB Advanced is released; feature requests are open now.
  - Source: [crumbsim.com](https://crumbsim.com/); [roadmap](https://crumbsim.com/roadmap/)
- **Documented CRUMB Advanced limits:**
  - I2C peripheral reads are unsupported.
  - Only the developer can add MCU chips.
  - Only one scope and one multimeter at a time.
  - ESP32 wireless works only with firmware compiled in CRUMB.
  - Several pages are still marked Beta.
  - Source: [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/); [Guide: instruments](https://crumbsim.com/guide/instruments/)

### Inferences
- Most of the complaints are about 1.x. CRUMB Advanced is unreleased, so its stability and accuracy are unproven.
- The steady recent rating (93% of 46 recent reviews) suggests 1.x is still selling well, helped by the free-upgrade promise.

### Gaps
- The roadmap page's item list loads by JavaScript and was empty in the static fetch, so specific roadmap items were not captured.
- No Reddit discussion of CRUMB Advanced was found.

## 7. Features most worth adopting in embeddyn

### Takeaway
CRUMB's strengths are interaction realism and pedagogy, not engineering depth. The most transferable ideas for embeddyn are its bench-realism UX, deterministic lockstep co-simulation, the two-halves component API with a sandbox, and its approach to firmware secrets and real-hardware flashing.

### Cited Findings (feature to source)
- **Instruments that load the circuit** (10 MΩ voltmeter, 0.01 Ω ammeter), probes clipped to any hole, wire end or pin, FFT with harmonic markers. — [Guide: instruments](https://crumbsim.com/guide/instruments/)
- **Voltage, Current and Logic views** as overlays on the 3-D or breadboard wiring. — [Guide: instruments](https://crumbsim.com/guide/instruments/)
- **Destructive failure model:** power and voltage ratings, a short-circuit timer, a failure panel, Pause on Fail and Reset Failures. — [Guide: building circuits](https://crumbsim.com/guide/building-circuits/)
- **Deterministic fixed-rate lockstep** of the electrical and physics simulations, with the rate saved in the circuit file, and a real-time ratio readout. — [Guide: physics](https://crumbsim.com/guide/physics/); [Guide: workspace](https://crumbsim.com/guide/workspace/)
- **Component API split:** electrical stamps versus mechanical and visual logic, exchanging only numbers. Includes hot reload, a whitelist sandbox and API docs generated from source. — [components](https://crumbsim.com/components/); [reference](https://crumbsim.com/reference/)
- **Private headers:** secrets are never saved into shared circuits and are auto-detected if copied into settings. — [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/)
- **Simulated network environment** for Wi-Fi MCUs (a built-in AP plus test server, ESP-NOW, a BLE beacon) and an opt-in, outbound-only, private-IP-blocked real-internet bridge. — [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/)
- **"Flash board"** after simulation, recompiling for the real clock if the simulated clock was turboed. — [Guide: microcontrollers](https://crumbsim.com/guide/microcontrollers/)
- **Live audio in and out at the electrical rate** (guitar pedals). — [Guide: audio](https://crumbsim.com/guide/audio/)
- **Live-checked guided challenges** with locked benches and "on the shelf" values. — [Guide: learning](https://crumbsim.com/guide/learning/)
- **Community part distribution** with permanent part IDs and auto-download when a circuit opens. — [Guide: workshop](https://crumbsim.com/guide/workshop/)

### Inferences
- **embeddyn already exceeds CRUMB on:**
  - MCU breadth (Renode/OpenOCD, about 40 boards against 5 chips) and debugger access.
  - Analysis depth (ngspice and RF/EMC).
  - Schematic and pin-configurator workflow.
  - Openness and deployment (web, Electron, Docker against a closed Steam app).
- **Where CRUMB is ahead, and likely to be benchmarked by hobbyist users:**
  - Bench feel: wiring ergonomics, instrument realism, failure effects, live audio.
  - Polished, fully documented component authoring with safe community sharing.
  - A curriculum.

### Gaps
- No hands-on testing was done (no account or download, per the constraints). All CRUMB Advanced capabilities are as documented or announced by the developer, before release.
