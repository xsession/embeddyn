# Landscape of virtual electronics / embedded prototyping tools (yardstick for Crumb, Velxio vs embeddyn)

Research date: 2026-12-03. Read-only web research (searches + a few page fetches). Several official pages (wokwi.com/pricing, docs.wokwi.com root) refused automated fetching, so some figures come from search-result snippets of those pages and are marked as such. Items dated before 2025 are marked "(older)".

## Q1. What each tool does best for prototyping (fidelity, analog, parts, breadboard UX, instruments, GDB, IDE, CI, sharing, HIL, PCB/BOM export, pricing)

### Takeaway
No single tool covers the whole idea-to-hardware path. Wokwi leads for firmware prototyping: browser and VS Code, GDB, a CI CLI, a custom-chip API and many ESP32/RP2040/STM32 parts. It has weak analog support. Falstad/CircuitJS, SimulIDE and EasyEDA cover analog/SPICE. Tinkercad and Fritzing cover breadboard UX and teaching, with Fritzing also covering breadboard to PCB. PICSimLab and Renode cover emulation of real boards and registers, and Renode has a strong 2026 push into co-simulation and CI. Proteus VSM is the commercial mixed-mode (SPICE + MCU) reference.

### Cited Findings

**Wokwi (wokwi.com)**
- Supported MCUs per official docs: AVR (ATmega328P Uno/Nano, ATmega2560, ATtiny85); ESP32, ESP32-S2, ESP32-S3; RISC-V ESP32-C3/C6/C61/H2 (C5, P4, S31 in beta); STM32C031, STM32L031, STM32F103C8 Blue Pill; RP2040 (Pico/Pico W) and RP2350 (Pico 2/2 W). Parts include analog-style sensors (pot, joystick, LDR, NTC, MQ2) and an "8-Channel Digital Logic Analyzer". The page does not describe an analog/ADC electrical model. — [Wokwi supported hardware](https://docs.wokwi.com/getting-started/supported-hardware)
- wokwi-cli (MIT): runs a project dir with `wokwi.toml` and needs `WOKWI_CLI_TOKEN`. It provides `--expect-text` pass/fail, a timeout (default 30 s), logic-analyser export to VCD, instruction/branch coverage JSON for ESP32, ESP-IDF heap monitoring with a fail threshold, a GDB server port, SD-card preload/write-back, `init` wizard, custom-chip C to WebAssembly compilation, `lint` of diagram.json, and an experimental `wokwi-cli mcp` MCP server for AI agents. — [wokwi-cli GitHub](https://github.com/wokwi/wokwi-cli)
- Pricing, from search snippets of the official page (fetch failed, so verify): Community $0 for open-source; Hobby ~$7/mo (EUR €5.6/mo annual); Hobby+ (~€8.10 annual per third parties); Pro/commercial ~$25/seat/mo (~€20 annual). Fast build minutes are 100 (Hobby), 500 (Hobby+) and 1000 (Pro), and Pro adds 2000 CI minutes/month. The VS Code extension is free for open source, commercial use needs a licence, and offline VS Code use is paid-only. — [Wokwi pricing](https://wokwi.com/pricing); [Wokwi docs FAQ mirror](https://www.mintlify.com/wokwi/wokwi-docs/faq); [itechguides review](https://www.itechguides.com/products/wokwi/)
- Espressif documents Wokwi as an official third-party simulation option for arduino-esp32. — [Espressif docs](https://docs.espressif.com/projects/arduino-esp32/en/latest/third_party/wokwi.html)
- Limitations (older, 2022): "doesn't support any such analog simulations yet", no tools for analysing voltage levels or current draw, and the simulator is not breadboard-based. — [DigiKey Maker.io 2022](https://www.digikey.com/es/maker/blogs/2022/arduino-simulators-for-hobbyists-makers-and-classroom-environments); [Hackster Tinkercad vs Wokwi 2022](https://www.hackster.io/Hack-star-Arduino/tinkercad-versus-wokwi-arduino-simulator-2022-5ab08d)
- User reports: code that works on a real build fails in the sim ([Arduino forum "Is Wokwi just busted?"](https://forum.arduino.cc/t/is-wokwi-just-busted/1281059)); sim runs slower than a real ESP32 ([MicroPython forum](https://forum.micropython.org/viewtopic.php?p=67671)); a limit switch cannot be physically coupled to a stepper motor ([Arduino forum](https://forum.arduino.cc/t/has-anybody-a-collection-of-functions-or-framework-that-can-be-used-for-replacing-real-hardware/1183004)).

**Tinkercad Circuits (Autodesk, free)**
- Absorbed 123D Circuits/circuits.io "Electronics Lab" (older). Since 2022 it integrates with Fusion 360, where Circuits components appear on a 2D board layout, a path toward PCB. — [Wikipedia](https://en.wikipedia.org/wiki/Tinkercad); [THE Journal 2022](https://thejournal.com/articles/2022/02/04/tinkercad-circuits-now-works-seamlessly-with-fusion-360.aspx?p=1)
- Strength is the classroom: breadboard-style editing, Arduino and micro:bit coding (blocks/text), and a "bottomless toolbox" of simulated components. — [ERAU Tinkercad guide](https://trainme.erau.edu/tinkercad/create)
- 2025 Tinkercad news was about 3D design (Bundle/Union groups, larger build volume, smooth curves, intersect groups), not Circuits. — [Hackaday Nov 2025](https://hackaday.com/2025/11/18/a-quick-primer-on-tinkercads-new-features); [All3DP](https://all3dp.com/4/tinkercad-updates-change-export-behavior-adds-group-tools/)

**Fritzing (fritzing.org)**
- Breadboard / schematic / PCB views with Gerber export make it the classic "breadboard to real PCB" tool. The simulator became officially supported in 1.0.0 (June 2023), and transient simulation came later. — [Fritzing 1.0.0 release](https://fritzing.org/releases/1.0.0); [Wikipedia](https://en.wikipedia.org/wiki/Fritzing)
- 1.0.8 notes describe simulation work as stabilisation only, with fixes for a transient-sim crash and lab power-supply readouts. 1.0.7 was released 15 Apr 2026. — [Fritzing blog](https://blog.fritzing.org/)
- Binary download is paid (older figure 8 €). The current page says the purchase funds development, and no price was confirmed. — [Fritzing downloads](https://fritzing.org/downloads)

**SimulIDE (simulide.com, open source, desktop)**
- Real-time circuit + MCU simulator (PIC, AVR, Arduino) with code editor and debugger. Latest stable is 1.1.0_SR2. ESP32 exists only in the unstable 2.x "tester" build ("just a proof of concept", Sept 2025; Nov 2025 forum). — [SimulIDE SR2 news](https://simulide.com/p/simulide-1-1-0-sr2-stable-release-2-available-for-download/); [SimulIDE ESP32 forum](https://simulide.com/p/forum/topic/esp-32-support); [SimulIDE testers](https://simulide.com/p/testers/)
- EasyEDA Pro embeds SimulIDE as one of its two simulation engines (with NGSpice). — [EasyEDA Pro simulation docs](https://prodocs.easyeda.com/en/simulation/introduction/)

**PICSimLab (GPL-2.0)**
- Real-time emulator of real development boards (McLab, Arduino, Blue Pill...). Engines: picsim, gpsim (PIC), simavr (AVR), uCsim (8051/STM8/Z80), qemu-stm32, qemu-esp32 (incl. ESP32-C3). Spare-parts window offers LEDs, buttons, W5500 Ethernet, ILI9340 touch TFT. It links PulseView/gtkwave. MPLAB X and avr-gdb debugger integration, Arduino IDE integration, and a project wizard generating MPLAB X or VS Code + PlatformIO projects. Latest stable v0.9.3. — [PICSimLab GitHub](https://github.com/lcgamboa/picsimlab)
- No built-in source editor, so you write code in a separate IDE. — [all3dp](https://all3dp.com/2/best-arduino-simulators-online-offline/)

**Falstad / CircuitJS1 (open source, browser)**
- Animated analog/digital circuit simulation with scopes and subcircuits. Import/export of circuit text, "Export as URL" with short links, an iframe embed with `?cct=` URL parameter loading, and an Electron desktop build where short-URL does not work. — [circuitjs1 README](https://github.com/pfalstad/circuitjs1/blob/master/README.md); [falstad.com/circuit](https://falstad.com/circuit/); [lushprojects CircuitJS1](https://lushprojects.com/circuitjs/)
- Ecosystem embeds it, e.g. an Obsidian plugin (LZ-compressed circuit in URL, no save-back). — [Obsidian CircuitJS plugin](https://community.obsidian.md/plugins/obsidian-circuitjs)

**Proteus VSM (Labcenter, commercial, Windows)**
- Positioned by the vendor as "the worlds most advanced embedded simulation tool" (mixed-mode SPICE + MCU models, integrated with Proteus PCB). The official price list shows placeholders ("£XXX.XX"), so you need a quote. A RobotShop listing for "Proteus VSM for Arduino AVR" is $322 with a 6-month update contract. — [Labcenter quotation wizard](https://www.labcenter.com/quotation-wizard/); [Labcenter commercial pricing](https://labcenter.com/pricing/comm); [RobotShop](https://www.robotshop.com/en/proteus-vsm-software-arduino-avr.html)

**EasyEDA (JLC/LCSC)**
- Pro edition has simulation since V3.2 with two engines, SimulIDE (interactive) and NGSpice (transient, AC...). The Std-vs-Pro page still says "Professional version 2025 support", which conflicts with a forum answer that Pro has no simulation. Its distinct strength is a direct path from schematic to PCB, BOM and JLCPCB/LCSC ordering. — [EasyEDA Pro simulation](https://prodocs.easyeda.com/en/simulation/introduction/); [Std vs Pro](https://prodocs.easyeda.com/en/introduction/std-vs-pro/); [EasyEDA forum](https://easyeda.com/forum/topic/LTSpice-in-EasyEDA-Pro-edition-e30ccc2346ca45f28fc3aa9232d090b2)

**Virtual Breadboard (VBB)**
- Windows, Microsoft Store only (standalone VBB.exe dropped, 2023). Emulates ATmega328P core + peripherals. Free app with paid MCU simulation (~$30/yr in 2018, older). Advertises layout preview/export for physical build or PCB. "EDGEY" hardware for "mixed reality circuits" (virtual + real parts, i.e. HIL-like) (older). — [Softpedia](https://www.softpedia.com/get/Science-CAD/VirtualBreadboard.shtml); [FileHorse](https://www.filehorse.com/download-virtualbreadboard); [Hackster EDGEY](https://www.hackster.io/news/the-virtual-breadboard-edgey-solves-components-shortages-by-creating-mixed-reality-circuits-b58ca26a9248); [audiodiwhy 2018](https://audiodiwhy.blogspot.com/2018/12/virtual-bread-board-simulate-your-trip.html)

**Renode (Antmicro, MIT) and Renode-based tools**
- 2026 is very active: Renode 1.17.0 (28 Sep 2026: "more platforms, new GUI, performance improvements"). SystemC co-sim improvements (Oct 2026). External Control API with new hardware interfaces and Renode-to-Renode simulation (19 Nov 2026). Xtensa ESP32 support + Zephyr dashboard (26 Nov 2026). STM32H7 reference platform with engineering support (27 Nov 2026). CAN/SPI traffic analysis (Nov 2026). Zephyr coverage flow with Coverview (Oct 2026). Toyota RAMN + CARLA co-simulation (Aug 2026). Verilator + Coral NPU co-sim (Jul 2026). ADI Project Solas automotive ML flow (2 Dec 2026). — [Antmicro blog index](https://antmicro.com/blog/)
- Renode 1.16.0 (Aug 2025) was a minor release (older). — [adaptiva patch note (secondary)](https://adaptiva.com/patch-library/1000006200_patch_for_renode_x64)
- A third-party comparison article frames Wokwi vs Renode vs QEMU (Wokwi = UI/parts; Renode = multi-node, peripherals, CI). Low-authority source. — [industrialmonitordirect](https://industrialmonitordirect.com/blogs/knowledgebase/wokwi-vs-renode-vs-qemu-embedded-system-simulators-comparison)

**Where Crumb and Velxio sit (brief, not in depth)**
- CRUMB (crumbsim.com, Mike Bushell): proprietary 3D breadboard simulator with SPICE-style solving, voltage/current and IC logic views. Runs on iOS/Android/Windows (Mac/Linux planned), $8.99 on Steam. Aimed at education/hobbyists. A reviewer says it isn't an "extremely capable" sim. It belongs in the breadboard-UX/teaching corner with Tinkercad. — [Hackster](https://www.hackster.io/news/mike-bushell-s-crumb-offers-a-simulated-3d-breadboard-building-experience-on-mobile-desktop-fd24ac5ddbbb); [Hackaday 2022 "Prototyping the prototype"](https://hackaday.com/2022/11/29/prototyping-the-prototype); [electronics-lab](https://www.electronics-lab.com/news/introduction-to-the-desktop-version-of-the-3d-crumb-circuit-simulator/)
- Velxio: open-source (AGPLv3 + commercial licence), self-hostable (Docker, offline) browser emulator for AVR8 Arduinos, RP2040, ESP32 (QEMU), RISC-V, Raspberry Pi. It reuses Wokwi's open-source avr8js/rp2040js/QEMU-ESP32 work, and the author says it is not a fork. Covered by CNX and Hackaday in April 2026. It is the open, self-hosted Wokwi alternative. — [CNX Software Apr 2026](https://www.cnx-software.com/2026/04/04/velxio-open-source-self-hosted-arduino-raspberry-pi-and-esp32-simulator/); [Arduino forum](https://forum.arduino.cc/t/velxio-an-open-source-arduino-rp2040-emulator-running-entirely-in-the-browser/1434847); [Hackaday Apr 2026](https://hackaday.com/2026/04/06/simulating-the-avr8-for-a-browser-based-arduino-emulator)
- Other new browser 3D breadboard sims: BBRouter, CircuitForge, a Hackster "3D circuit simulator with a real SPICE-style solve". — [AlternativeTo CRUMB alternatives](https://alternativeto.net/software/crumb-circuit-simulator); [Hackster](https://www.hackster.io/gmin_step/i-built-a-3d-circuit-simulator-with-a-real-spice-style-solve-eb474a)

### Inferences
- The tools split along two axes: (a) firmware fidelity (Renode > PICSimLab/QEMU ≈ Wokwi > SimulIDE > Tinkercad/VBB), and (b) electrical/analog fidelity (Proteus/EasyEDA-NGSpice/Falstad > SimulIDE > Crumb > Wokwi/Velxio). Only Proteus credibly does both in one canvas, and it is Windows-only and expensive. embeddyn (Renode + ngspice + mechanics) aims at the same "both axes" corner, open and browser-based.
- Wokwi's prototyping lead comes from its workflow features: one-click sharing URL, VS Code with offline mode, wokwi-cli for CI with expectations/VCD/coverage, GDB, a custom-chip WASM API, and now an MCP server. Its MCU list is narrower than embeddyn's ~40 boards.
- Only Fritzing, EasyEDA, Proteus and Tinkercad→Fusion have a real "export to PCB/BOM" step. Wokwi, Velxio, Crumb, SimulIDE and PICSimLab stop at the virtual prototype.

### Gaps
- Exact current Wokwi tier contents (which tier includes CI, private projects, custom chips) could not be verified directly. The official pricing page refused fetching.
- No 2025-2026 Tinkercad Circuits changelog found. No current Fritzing price or Proteus list price found.
- No browser-based Renode front-end (Renode in WASM/web) found in Antmicro's 2026 posts, only the new desktop GUI in 1.17.
- Falstad's 2025-2026 changes are not dated in sources.

## Q2. Which prototype-building capabilities users value most, and common pain points

### Takeaway
Educators value "simulate before you build" because it improves confidence and readiness for real hardware. Makers value zero-install browser access, a wide part library and shareable links. The main complaints are fidelity gaps (analog, timing, power, faults), missing or non-coupled parts (mechanics), sim/real mismatch, offline use behind paywalls, and no mixed analog+digital in the popular browser tools.

### Cited Findings
- IATED 2025: putting simulators like Tinkercad at key stages of practical learning "can substantially improve both performance and confidence" in novices. Students felt better prepared for hardware work. — [IATED 2025 Troncoso Pastoriza](https://library.iated.org/view/TRONCOSOPASTORIZA2025ENH)
- ASEE 2026 (Portland State): Tinkercad use compared across US (75 students) and China (240 students) intro ECE sections with pre/post surveys and focus groups on preparedness. — [ASEE 2026 paper](https://nemo.asee.org/public/conferences/374/papers/53162/view)
- ASEE papers on Tinkercad in intro ECE and "Tinkercad not just for kids" survey student preparedness/satisfaction (older, ~2021). — [ASEE implementation techniques](https://peer.asee.org/implementation-techniques-for-tinkercad-s-circuit-simulator-in-introductory-electrical-and-computer-engineering-courses); [ASEE not just for kids](https://peer.asee.org/tinkercad-not-just-for-kids.pdf)
- Pain points: no analog sim and no voltage/current analysis in Wokwi, and Wokwi is not breadboard-based (2022) ([DigiKey](https://www.digikey.com/es/maker/blogs/2022/arduino-simulators-for-hobbyists-makers-and-classroom-environments)). Sims don't capture bad hardware, poor assembly or unstable supplies, and time-critical code needs real hardware ([Arduino forum](https://forum.arduino.cc/t/has-anybody-a-collection-of-functions-or-framework-that-can-be-used-for-replacing-real-hardware/1183004)). Sim/real mismatch ([Arduino forum](https://forum.arduino.cc/t/is-wokwi-just-busted/1281059)) and sim slower than real time ([MicroPython forum](https://forum.micropython.org/viewtopic.php?p=67671)). Offline use of Wokwi now paid-only ([all3dp](https://all3dp.com/2/best-arduino-simulators-online-offline/)).
- Users explicitly asking "Wokwi, Fritzing, Flowcode or something else" for a digital mock-up of real hardware shows the demand for one tool spanning code + wiring + documentation. — [Arduino forum 2024](https://forum.arduino.cc/t/need-a-platform-to-make-test-and-code-for-a-digital-mockup-of-arduino-hardware-should-it-be-wokwi-fritzing-flowcode-or-something-else/1324889)
- The Koepel comparison on the Arduino forum lists Wokwi's speed, multi-file projects, libraries and sharing as advantages over Tinkercad (older). — [Arduino forum Koepel](https://forum.arduino.cc/t/virtual-online-arduino-and-esp32-simulator-wokwi-arduino-simulator-features/698481/3); [hackaday.io Tinkercad vs Wokwi](https://hackaday.io:443/project/178263-tinkercad-vs-free-wokwi-arduino-simulator)
- Self-hosting/offline and open licensing are Velxio's main pitch against Wokwi. — [CNX Software](https://www.cnx-software.com/2026/04/04/velxio-open-source-self-hosted-arduino-raspberry-pi-and-esp32-simulator/)

### Inferences
- For a professional lab, the most valued capabilities are likely: (1) running the unmodified production binary, (2) reproducible headless/CI runs with assertions, (3) debugger attach, (4) honest analog/power/timing modelling or clear flags where the model is idealised, and (5) a short path back to real hardware (same project for flashing, PCB/BOM export). These are inferred from the pain points above, not from a professional survey.

### Gaps
- No quantitative survey of professional (not educational) users of embedded simulators was found. No Reddit/EEVblog threads surfaced in searches. No Wokwi-specific classroom study was found.

## Q3. Trends 2025-2026: AI, collaboration, in-browser compilation, digital twins

### Takeaway
AI integration is arriving through agent interfaces (Wokwi's experimental MCP server, Arduino's Claude-based AI Assistant) and through LLM front-ends that emit Wokwi diagram JSON. WASM is already in use: Wokwi custom chips compile to WebAssembly, and Velxio/Wokwi run emulators in the browser. Digital-twin/co-simulation is the professional trend (Renode + SystemC/Verilator/CARLA, External Control API). No evidence was found of mainstream real-time multiplayer editing in these simulators.

### Cited Findings
- `wokwi-cli mcp` (experimental) exposes the simulator to AI agents over MCP stdio. — [wokwi-cli GitHub](https://github.com/wokwi/wokwi-cli)
- Arduino AI Assistant (Apr 2025), built with Anthropic's Claude in the Arduino Cloud Editor, generates and inspects sketches. Free tier: 25 daily compilations, 30 monthly AI chats. — [Arduino blog Apr 2025](https://blog.arduino.cc/2025/04/17/code-faster-with-the-new-arduino-ai-assistant/); [Hackster](https://www.hackster.io/news/arduino-s-cloud-editor-gets-an-llm-powered-helper-the-arduino-ai-assistant-280f1db6043f)
- Hackathon/third-party tools generate wiring + Arduino code from natural language onto Wokwi elements (SimuIDE on Devpost) or output Wokwi-schema JSON (IOT Helping Hand). Cirkit Designer offers AI-assisted parts/wiring/code. — [Devpost SimuIDE](https://devpost.com/software/simuide); [Devpost IOT Helping Hand](https://devpost.com/software/iot-connections); [Instructables Cirkit Designer](https://instructables.com/Designing-Arduino-Projects-With-ChatGPT-Cirkit-Des)
- Wokwi's blog demonstrated verifying ChatGPT-generated Arduino code in the simulator (older, ~2023). — [Wokwi blog](https://blog.wokwi.com/learn-arduino-using-ai-chatgpt/)
- Co-simulation/digital twin: Renode with CARLA (Toyota RAMN), SystemC, Verilator, Renode-to-Renode via the External Control API, and CAN/SPI traffic analysis (2026). — [Antmicro blog](https://antmicro.com/blog/)
- In-browser execution: wokwi-cli compiles custom chips to WebAssembly. Velxio runs AVR8/RP2040 emulation in the browser. — [wokwi-cli](https://github.com/wokwi/wokwi-cli); [Hackaday Apr 2026](https://hackaday.com/2026/04/06/simulating-the-avr8-for-a-browser-based-arduino-emulator)

### Inferences
- "Simulator as an MCP tool for coding agents" is the newest differentiator. embeddyn could expose its lab (load board, flash ELF, run scenario, read instruments) the same way. The user's memory notes an existing "mcu-emu MCP server" in a Hermes agent kit, which is a head start.
- Fast build minutes and cloud compilation are a paid lever for Wokwi. In-browser WASM toolchains (e.g. a WASM clang/avr-gcc) were not confirmed in any source found.

### Gaps
- No sources found on multiplayer/real-time collaborative editing in Wokwi, Tinkercad Circuits or the others in 2025-2026. No confirmed in-browser (WASM) GCC/clang toolchain in a mainstream simulator. Not enough information to compare AI-generated circuit accuracy.

## Q4. Concrete feature ideas for a professional co-simulation lab (each tied to its source tool)

### Takeaway
The highest-value borrowable features are workflow features, not new models: CI runner with expectations, shareable/embeddable projects, a custom-part plugin API, debugger/IDE glue, and a PCB/BOM hand-off.

### Cited Findings (idea, then the tool it comes from)
1. **Headless CI runner with assertions and artefacts**: `--expect-text`, timeouts, VCD export of logic-analyser captures, instruction/branch coverage, heap-limit failure, `lint` for the project file. — Wokwi CLI ([GitHub](https://github.com/wokwi/wokwi-cli)). Related: Zephyr coverage via Renode + Coverview ([Antmicro blog](https://antmicro.com/blog/)).
2. **MCP server so AI agents can drive the simulator.** — Wokwi CLI `mcp` ([GitHub](https://github.com/wokwi/wokwi-cli)).
3. **Custom-chip API compiled to WebAssembly** (sandboxed, portable user parts). Compare embeddyn's ODE component builder. — Wokwi ([GitHub](https://github.com/wokwi/wokwi-cli)).
4. **Project as a URL / iframe embed** (`?cct=` parameter, short links, embed in docs/notes). — Falstad CircuitJS ([README](https://github.com/pfalstad/circuitjs1/blob/master/README.md)); Obsidian plugin ([link](https://community.obsidian.md/plugins/obsidian-circuitjs)).
5. **IDE project wizard** generating MPLAB X or VS Code + PlatformIO projects wired to the emulator, with MPLAB X/avr-gdb debugging. — PICSimLab ([GitHub](https://github.com/lcgamboa/picsimlab)); VS Code extension, Wokwi ([pricing/FAQ](https://www.mintlify.com/wokwi/wokwi-docs/faq)).
6. **Breadboard → schematic → PCB/Gerber/BOM continuity**, and one-click ordering. — Fritzing ([releases](https://fritzing.org/releases/1.0.0)); EasyEDA ([docs](https://prodocs.easyeda.com/en/simulation/introduction/)); Tinkercad→Fusion 360 ([THE Journal](https://thejournal.com/articles/2022/02/04/tinkercad-circuits-now-works-seamlessly-with-fusion-360.aspx?p=1)).
7. **Mixed virtual + real parts ("mixed reality circuits")**, i.e. HIL bridging of simulated and physical I/O. — Virtual Breadboard EDGEY ([Hackster](https://www.hackster.io/news/the-virtual-breadboard-edgey-solves-components-shortages-by-creating-mixed-reality-circuits-b58ca26a9248)); Renode External Control API ([Antmicro](https://antmicro.com/blog/)).
8. **Interactive "spare parts" panel and board images matching the real dev board.** — PICSimLab ([GitHub](https://github.com/lcgamboa/picsimlab)).
9. **Live voltage/current visualisation on the breadboard (animated current flow, 3D) for intuition.** — Falstad ([falstad.com](https://falstad.com/circuit/)); CRUMB ([Hackster](https://www.hackster.io/news/mike-bushell-s-crumb-offers-a-simulated-3d-breadboard-building-experience-on-mobile-desktop-fd24ac5ddbbb)).
10. **Two-engine simulation: fast interactive engine + accurate SPICE engine on the same schematic.** — EasyEDA Pro (SimulIDE + NGSpice) ([docs](https://prodocs.easyeda.com/en/simulation/introduction/)).
11. **Self-hosted, offline-capable Docker deployment with open licence** as a selling point against cloud-only tools. — Velxio ([CNX](https://www.cnx-software.com/2026/04/04/velxio-open-source-self-hosted-arduino-raspberry-pi-and-esp32-simulator/)). embeddyn already has Docker + Electron.
12. **Vehicle/robot-simulator co-simulation (CARLA) and RTL co-sim (Verilator/SystemC).** — Renode 2026 ([Antmicro](https://antmicro.com/blog/)).

### Inferences
- Against this yardstick, embeddyn already covers features no single competitor combines: ~40 real boards via Renode/OpenOCD, ngspice, mechanics (Webots/MuJoCo), instruments, RF/EMC, photo-to-netlist, Docker and Electron. Based on these sources, its likely gaps are in workflow: (a) a documented CI/headless runner with expectation scripts and machine-readable artefacts (VCD, coverage), comparable to wokwi-cli; (b) one-link sharing/embedding of a project; (c) VS Code extension / IDE project generation; (d) a polished PCB/BOM export path; (e) a public, documented MCP interface for agents; (f) breadboard UX polish and live current visualisation for quick idea-stage building (the Crumb/Tinkercad strength). This needs checking against the embeddyn codebase, which this research did not inspect.

### Gaps
- Feature ideas are derived from the tools' own docs and press, not from measured user demand. Prioritisation is the report writer's judgement.
