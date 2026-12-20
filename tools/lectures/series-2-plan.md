# Lecture series, part 2: the Lab's workspaces and integrated tools

Part 1 (lectures 1–12, `docs/lectures/`) teaches co-simulation through projects. Part 2 teaches **every workspace, dock
tab and designer of the Lab and every integrated tool**, one lecture each, in the same style: slides (HTML + PDF), a
narrated video, a lecture page, an example and a graded homework. Each lecture also **closes the docs gap of its
topic**. How to make one: the `make-lecture` skill (`.claude/skills/make-lecture/SKILL.md`).

## What the docs miss today (December 2026)

The Lab has 19 workspaces (`WORKSPACES` in `gui/static/studio.js`), 4 dock tabs, 5 design views (schematic, breadboard, scan, 3-D, split) and 5 designers.
`docs/reference/lab.md` has a section with a screenshot for most of them; these have **one table line and no
section, guide or screenshot**:

| Missing | What is there today |
|---|---|
| **Monitor** (telemetry plots, filters, test injection) | one line in the workspace table |
| **RF / EMC** (patch antenna, openEMS export, Touchstone/Smith, FFT, limit masks) | one line; architecture notes in `RF_EMC_PERSPECTIVE.md` |
| **Firmware RE** (ELF/HEX/UF2: findings, sections, symbols, strings, disassembly, hex) | one line |
| **Emulation** sessions (Renode, OpenOCD, native; assets) | one line |
| **Catalog** (components, programming targets, Arduino bench, library import) | one line, Arduino part only |
| **Logs** | one line, nothing else anywhere |
| **Analyzer** dock: Packets, Changes, DBC, ⚡ Medium, Open capture, Send | a few bullets in "Running and measuring" |
| Design toolbar: Windows, Groups, Arrange, Check, YAML, Wokwi import/export | scattered sentences |

Workspaces with a section but no lecture: Pins, Debug probe, FPGA loader, Harness, UI, LEDs, Settings, Component
builder, Scan view. Part 1 already teaches the basics of Control (4), States/displays (10), HDL (11), Mechanical (9);
part 2 goes through their workspaces' UI, not the co-simulation.

## Step 0: infrastructure (before the first part-2 lecture)

1. `tests/lectures/test_lectures.py`: grade a homework by `homework/check.py ANSWER` (exit 0) when there is no
   project YAML — starter must fail, solution must pass. Tool lectures need it.
2. `tools/docs/capture_workspaces.py`: shots that open a file in a workspace first (an ELF in Firmware RE, a capture
   in the Analyzer, a Touchstone file in RF) and a `--workspace NAME --shot FILE` form for lecture pictures.
3. A **workspace video mode** in `tools/lectures/video.py`: a slide may embed a short screen recording of the
   sandboxed Lab (`![](clip.webm)` → frames from a Selenium script) where a still is not enough. Optional; decide
   after lecture 13.
4. `docs/lectures/index.md`: a "Part 2: the Lab's workspaces and tools" table; `mkdocs.yml` nav sub-section.

## The lectures

Every lecture: slides + video + PDF, `lab.png` and the docs screenshot from the sandbox, an example, a homework with
its grading, the docs section listed under **Docs**. *Needs* is what the example and grading need.

| # | Lecture | Example | Homework (graded by) | Docs it adds | Needs |
|---|---|---|---|---|---|
| 13 | **The Design workspace in depth**: windows, groups, Arrange, Check, YAML, inspector, Save/Save as, Split | `wired-lab.yaml` reworked into groups | fix a project `Check` rejects (scenarios) | "Design toolbar" section: Windows, Groups, Check, YAML | — |
| 14 | **Wokwi projects**: import diagram.json/wokwi.toml, export, what maps and what does not | a Wokwi Uno sketch imported | import a given diagram.json and make its scenario pass (scenarios) | extend "Wokwi projects" with a walkthrough + picture | Renode (AVR) or mock |
| 15 | **Breadboard and the 3-D bench**: parts, jumpers, Meter/Scope on the desk, netlist, Export .cir | a breadboarded RC filter | wire the missing part so the metric passes (scenarios) | screenshot for Breadboard section; Export .cir | ngspice |
| 16 | **Scan view and + Board**: printed schematic → netlist → board; KiCad, CubeMX, photo | the scan of a public demo schematic | correct a mis-read net (check.py on the netlist) | Scan view picture; + Board guide links | tesseract |
| 17 | **Catalog and Component builder**: search, kinds, programming targets, library import, build a part | a sensor part built from a catalog entry | build a part with given pins and parameters (check.py on the part file) | new **Catalog** section with picture | — |
| 18 | **Designers: + Component, + Emulation, + Actuator** | a custom symbol + a Renode board of your own | an actuator from a datasheet table meeting a torque curve (scenarios) | consolidate the three designer sections | Renode for + Emulation |
| 19 | **Displays: + Display, LVGL screens and the UI workspace** | `giga-display-lab.yaml` and a UI Designer panel | a screen with given widgets (check.py on `ui.c`/`ui.h` or the UI document) | UI workspace picture refresh, display flow | Renode, LVGL local |
| 20 | **Instruments and the Analyzer**: scope, logic, gauges, replay, CSV; Packets, Changes, DBC, Send | `multiboard-canopen-ble.yaml` | find the PDO that carries a value and write its DBC signal (check.py on the DBC) | new **Analyzer** section: Packets, Changes, DBC, Open capture, Send | Renode or mock |
| 21 | **Media and faults**: ⚡ Medium (noise, loss, fading, crosstalk), saving to the project | `rc-servo-l476-canbus.yaml` with bus loss | find the loss rate where the scenario starts failing (scenarios with parameter) | Medium subsection with picture | Renode |
| 22 | **Emulation sessions, Monitor and Logs** | a stored firmware session with telemetry | a filter expression that isolates a fault (check.py on the saved filter) | new **Monitor**, **Emulation**, **Logs** sections | Renode |
| 23 | **Firmware RE**: summary, findings, sections, symbols, strings, disassembly, hex | an example ELF and its HEX | answer questions about an unknown ELF: entry, vector table, baud constant (check.py on answers.yaml) | new **Firmware RE** section | — |
| 24 | **RF / EMC** | `rf-lab.yaml`, `examples/rf/antenna_fixture.s1p` | tune a patch to a band and meet a limit mask (check.py on the exported result) | new **RF / EMC** section | openEMS optional |
| 25 | **Pins**: pin configurator, devicetree, prj.conf, clocks | a NUCLEO-L476RG configuration | a pin map with given peripherals and no conflicts (check.py on the export) | Pins section refresh, devicetree/clock pictures | — |
| 26 | **Debug probe and FPGA loader** (OpenOCD Studio, openFPGALoader Control Center) | configurations for the bench boards; Renode GDB server for debugging without hardware | a flash + verify script for a given target (check.py, dry-run mode) | walkthrough + pictures; hardware notes | hardware optional |
| 27 | **HDL workspace**: components, registers, designs, simulation waves, build | `11-fpga` design opened in OpenHDL Designer | add a register with given reset value and pass the testbench (check.py runs the sim) | HDL walkthrough beyond lecture 11 | oss-cad-suite |
| 28 | **Harness**: RouteCore, connectors, cables, BOM | `cable-lab.yaml` → harness | complete a harness whose BOM matches a list (check.py on the BOM) | harness walkthrough picture | — |
| 29 | **Mechanical**: SolidCraft parts, assemblies, joints, Multiphysics study, exports | a bracket and a two-link assembly | a part with a given mass and inertia (check.py on the MJCF/inertia export) | Mechanical walkthrough beyond lecture 9 | — |
| 30 | **States workspace**: drawing, linear statechart, checks, simulation, code, live view | `oven-states-l476.yaml` | fix a statechart the checks reject (check.py runs the CHSM checks) | States walkthrough beyond lecture 10 | Renode for live |
| 31 | **LEDs workspace**: effects, palettes, segments, presets, playlists, export as firmware | `neopixel-ring-uno.yaml` | a playlist with given timing (check.py on the exported frames) | LEDs picture refresh | Renode (AVR) or mock |
| 32 | **Control workspace**: plant templates, PID/IMC, LQR/LQI, poles, Kalman, code and parts | a BLDC plant identified from a run | meet margins and overshoot (check.py on the saved design; scenarios on the generated part) | Control walkthrough beyond lecture 4 | — |
| 33 | **Settings, libraries and deployment**: Lab settings, private library, standalone build, CLI | a private library folder with one board | a library entry the Lab lists (check.py) | Settings + private library + standalone pages linked | — |

21 lectures. Topics part 1 already covers stay short and link back to it.

## Order and batches

1. Step 0 and **lecture 23 (Firmware RE)** as the pilot of a tool lecture with `check.py` grading — it needs no
   external tool, so it proves the new grading, capture and docs flow cheaply.
2. The docs gaps first: **22 Monitor/Emulation/Logs, 20 Analyzer, 17 Catalog, 24 RF/EMC** (every one adds a missing
   section).
3. Design-side lectures 13–19.
4. Integrated tools 25–31.
5. 32, 33 and 21.

Batches of 3–4 lectures can be written in parallel (one agent per lecture, the skill as its brief); slides, pictures
and videos are built afterwards in one run so the style stays the same. Each batch ends with
`pytest tests/lectures`, `mkdocs build --strict` and a privacy check of every new picture.

## Risks and open questions

- **Hardware lectures (26)**: real probes are not on the CI machines; the homework must grade a dry run. Never
  program a board while making the lecture.
- **Mock limits**: `--mock` swaps every firmware, electrical and mechanical instance; lectures 14, 20, 21, 31 need
  their grading checked with and without Renode.
- **Screen recordings** (step 0.3) make videos larger; keep a lecture under ~8 MB.
- **External tools in the sandbox**: openEMS, tesseract and oss-cad-suite must be mounted through `TUTVID_TOOLS`.
- Known bugs that a lecture will hit: `kicad-inspect` lists SPICE parameters as nodes; servo pulse edges come out at
  1 µs whatever the quantum; the custom-cores Renode cannot load the F28069.
