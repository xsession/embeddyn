# Control, States, UI, LEDs, Settings and the cross-tab workflow of the embeddyn Lab

State: December 2026. Repository facts were read from the working tree on 2026-12-22 (paths are relative to the repository root); nothing was run. "Not found" means a text search of the named files found nothing, not proof of absence. Effort is the researcher's estimate: **S** = days, **M** = 1 to 3 weeks, **L** = more than a month, for one developer who knows the code. Several web facts come from a fetch tool's summary of the page, not from a line-by-line reading; those that rest only on search-result excerpts are marked *(search excerpt)*.

## Control: what would make it useful on real hardware?

### Takeaway
The tab designs well from a model but has no route from a real machine to that model, or from the design back to a proven target. The strongest additions are a plant identified from a logged CSV, a measured Bode plot over the calculated one, and a check that the generated code on the emulated target gives the same numbers as the design.

### Cited Findings

**What embeddyn has today**
- Plants: templates, transfer function, state space, motor presets, the user's actuators. Controllers: PID with IMC tuning, LQR, LQI, pole placement, with a Kalman filter. Step test with load step, noise and limits; margins, poles; an encoder model — [docs/reference/lab.md, "Control workspace"](/media/riko/model_store/GIT_/embeddyn/docs/reference/lab.md)
- BLDC and induction motor presets are "identified", but from their simulated full models, not from measured data (`motors.py: identify`, `_fit_second_order`) — [embeddyn/mechatronics/motors.py](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/motors.py)
- Fitting physical parameters to a bench CSV exists on the command line: `mechatronics estimate`, Levenberg-Marquardt, replayed inputs, 95 % intervals, parameter correlations. Stated limits: time alignment is assumed, no clock offset or drift estimate — [docs/reference/estimation.md](/media/riko/model_store/GIT_/embeddyn/docs/reference/estimation.md)
- Whole-system tuning exists on the command line (`mechatronics tune`: Nelder-Mead, CMA-ES), including firmware gains written at run time over a `float32` sysbus binding. "Tuning/tolerance jobs from the GUI" and "compare several runs" are open roadmap items — [docs/project/roadmap.md, R4 and R5](/media/riko/model_store/GIT_/embeddyn/docs/project/roadmap.md)
- Generated code: Rust f32, TypeScript doubles, C99 floats; every coefficient is written as a float. No fixed-point output found — [embeddyn/mechatronics/controlkit.py, `c_code`](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/controlkit.py)
- Checks already made: unstable loop, controllability, observability, sample time too slow for the fastest pole, rounded dead time, saturation share, encoder error. No CSV import, saved baseline, notch, cascade or feed-forward found in `control.js` or `controlkit.py` — [embeddyn/mechatronics/controlkit.py, `analyse`](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/controlkit.py)
- The hardware-in-the-loop package has a device protocol, a mock device and a safety policy; the design document says "nothing drives real hardware from a run" — [embeddyn/mechatronics/hil/devices.py](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/hil/devices.py), [docs/SYSTEM_WORKBENCH.md](/media/riko/model_store/GIT_/embeddyn/docs/SYSTEM_WORKBENCH.md)

**What good looks like**
- TI's SFRA injects a small sine into the running loop at a steady operating point and measures the open loop GH, the plant H and the closed loop. The calculation runs on the MCU; the GUI starts sweeps, plots and saves CSV — [TI SPRUIK4A](https://www.ti.com/document-viewer/lit/html/SPRUIK4A/introduction-spruik46004)
- The measured data then feeds TI's Compensation Designer, or MATLAB, to design the compensator *(search excerpt)* — [TI SPRUIK4A, plant extraction](https://ti.com/document-viewer/lit/html/SPRUIK4A/plant-tf-extraction-spruik4230)
- Synapticon's drives do the whole chain: torque chirp, Bode plot, inertia and friction from the low-frequency part, gains from bandwidth and damping, notch filters for resonances, then validation with square, ramp and sine. Identification is limited to 100 Hz; Hall sensors alone are called insufficient — [Synapticon](https://www.synapticon.com/en/motion-control-academy/auto-tuning-systemidentifikation-optimierte-gains)
- ArduPilot's System ID mode is a good open parameter set for a chirp: injection point (0 blocks the mode), magnitude, start and stop frequency (0.01 to 100 Hz), fade in, record time, fade out, with all channels logged in the same loop — [ArduPilot](https://ardupilot.org/copter/docs/common-systemid-mode-operation.html)
- A user reports that chirps injected at the mixer made the aircraft swing violently and fall *(search excerpt, anecdotal)* — [ArduPilot forum](https://discuss.ardupilot.org/t/using-system-id-mode-in-coaxcopter/107494)
- ST's Motor Profiler works in stages: motor stopped (Rs, Ls), open loop (Ke), closed loop (friction, inertia) *(search excerpt)* — [ST wiki](https://wiki.st.com/stm32mcu/wiki/STM32MotorControl:STM32_MC_Motor_Profiler). Its FAQ says it cannot profile motors with Rs < 1 Ω or Ls < 1 mH; another ST page only calls that the range of best accuracy *(search excerpts; the two wordings conflict)* — [ST FAQ](https://wiki.st.com/stm32mcu/wiki/STM32MotorControl%3AFrequently_Asked_Questions)
- MathWorks' STM32 example measures Rs, Ld, Lq, Ke, J and B in four ordered tests, motor unloaded, each started by hand from a safe idle state; the last test runs at the configured maximum speed — [MathWorks](https://www.mathworks.com/help/stm32b/ug/stm32-parameter-estimation.html)
- TI's Universal Motor Control Lab has a motor identification build level and build options for SFRA and data logging *(search excerpt; document dated 2021 to April 2024)* — [TI SPRUJ26A](https://www.ti.com/document-viewer/lit/html/SPRUJ26A/GUID-C4C03577-C672-45C3-95C8-7F86E1C53D49)
- ODrive's current guide (0.6.12) still describes manual tuning: integrator to 0, raise the velocity gain about 30 % at a time until vibration, go back to 50 %, then position gain, then integrator. It calls automatic tuning an upcoming feature — [ODrive](https://docs.odriverobotics.com/v/latest/guides/tuning.html)
- SIL and PIL runs test whether model and generated code are numerically equivalent by reusing the same test vectors. PIL may run on a processor or an instruction set simulator, and is not real time — [MathWorks SIL/PIL](https://www.mathworks.com/help/ecoder/ug/about-sil-and-pil-simulations.html)
- Finite word length: direct realisations are sensitive to coefficient rounding, and the delta operator gives better stability margins for PID than the shift operator; rounding can cause limit cycles *(search excerpts; academic papers from about 1999 to 2014)* — [Southampton paper](https://www.southampton.ac.uk/~sqc/listP/IJC1999-72-15.pdf), [bounded model checking of fixed-point controllers](https://arxiv.org/pdf/1403.5172)

### Inferences
Proposed improvements, in the suggested order:

| # | Improvement | Task it speeds up | Have today / missing | Effort | Depends on, licence |
|---|---|---|---|---|---|
| C1 | **Plant from a recording.** Load a CSV or the latest run, pick input and output, choose a segment, fit first or second order plus dead time (later ARX), show fit on a held-out segment, residuals and intervals, send to *Plant* | Getting a usable model of a machine without a data sheet; reverse engineering an actuator | Have: `_fit_second_order`, `fopdt_fit`, `estimate`. Missing: CSV route in the tab, delay estimate, validation split | M | numpy only |
| C2 | **Same numbers on the target.** One button builds the generated C, runs the design's own step test as test vectors on the PC and in Renode, and reports the largest difference per signal, plus code size and stack | Proof before flashing; regression in CI | Have: the three languages are tested in the repository, Renode firmware runs. Missing: the check per user design | M | C compiler, Arm GCC, Renode. Renode results must not be sold as execution time |
| C3 | **Measured Bode over calculated Bode.** Import SFRA-style CSV first; then a small C chirp or stepped-sine block to paste into firmware, with ArduPilot's parameters; show coherence and margins from the measurement | Finding resonances and lost phase the model does not have | Have: calculated loop and margins. Missing: any measured response | Import S; firmware block and capture M; live on hardware L | Live part needs a real HIL device |
| C4 | **Implementation check.** Vary word length, scaling, calculation delay and jitter; redraw poles, margins and step; warn about overflow and resolution; then Q15/Q31 C output, optionally in delta form | Choosing a cheap MCU, code review | Have: float code, Ts check. Missing: all of this | Check M; code output M more | None |
| C5 | **Tuning log with rollback.** Every tried gain set stored with its metrics and trace; overlay A and B; "back to the last good set"; writes ramped, bounded, and undone if a limit trips | Bench tuning without lost settings | Have: run-time float writes, metrics. Missing: baselines, overlay, history | S for simulation and Renode; M for hardware | Cross-tab run store (W3) |
| C6 | **Motor commissioning wizard.** Stages as ST and MathWorks do: polarity and encoder direction, Rs/L, Ke, friction, J, then current, speed and position loops, with entry conditions and an abort for each stage | First spin of an unknown motor | Have: motor models, encoder models, HIL safety policy. Missing: procedure and drivers | Offline (against the motor models or an uploaded log) M; with drives L | Start with one driver. Vendor profilers are tied to their hardware |
| C7 | **Cascade, notch, feed-forward.** Notch proposed from a peak in C3 | Real servo axes | Missing | M | C3 for the suggestion |
| C8 | **Run `tune`, `estimate`, `tolerance` from the tab** | Robust gains over part spread, without YAML by hand | Have: engines. Missing: GUI (open roadmap item) | M | Job list (W5) |

- C1 and C2 come first because they need no hardware access and reuse code that exists.
- Any excitation of real hardware needs amplitude, speed, travel and time limits enforced in the firmware, not only in the browser. A lost connection must stop the motor.

### Gaps
- SimpleFOC: only a motor-parameter test page surfaced; whether it has autotuning was not established. No information was found for moteus.
- The status of TI MotorStudio's own interface at the end of 2026 was not verified.
- No measured figures were found for time saved by autotuning compared with manual tuning.

## States: how do statecharts become tested, traceable and recoverable?

### Takeaway
CHSM already draws, checks, simulates, generates and shows live behaviour, but its runs leave no pass/fail record. Saved test sequences with state and transition coverage are the small step that opens up test generation, CI and requirement links; recovering machines from traces fits reverse engineering and already has a permissively licensed Python library.

### Cited Findings

**What embeddyn has today**
- Drawing and linear view, checks (unreachable states, missing initial states, transitions without a signal, undeclared functions), simulation of the C in the drawing, code in ten languages, QM model exchange both ways, live view, command line — [docs/tools/chsm.md](/media/riko/model_store/GIT_/embeddyn/docs/tools/chsm.md)
- Live view follows serial text or a state variable in emulated memory, with a heat map; a click on a transition can send its event; a drawing can be a part of a co-simulation — [docs/reference/lab.md, "States workspace"](/media/riko/model_store/GIT_/embeddyn/docs/reference/lab.md)
- The trail behind the heat map already counts how often each transition was taken and the time spent in each state — [externals/chsm/chsm/web/modules/trail.js](/media/riko/model_store/GIT_/embeddyn/externals/chsm/chsm/web/modules/trail.js)
- The simulator can be driven from Python: `start`, `send`, `fire`, `active`, `enabled`, `ways`; guards without a body take their answer from outside — [externals/chsm/chsm/simulate.py](/media/riko/model_store/GIT_/embeddyn/externals/chsm/chsm/simulate.py)
- No match for coverage, JUnit, SCXML, XState or requirements in the CHSM sources (one unrelated hit in `languages.py`) — [externals/chsm/chsm](/media/riko/model_store/GIT_/embeddyn/externals/chsm/chsm)
- Requirement checking exists elsewhere: `requirements-verify` compares metrics with limits and `evidence-report` writes Markdown; requirements point to metrics, not to states — [embeddyn/mechatronics/digital_twin/traceability.py](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/digital_twin/traceability.py)
- CHSM is MIT licensed — [externals/chsm/LICENSE](/media/riko/model_store/GIT_/embeddyn/externals/chsm/LICENSE)

**What good looks like**
- itemis CREATE measures coverage of states, transitions, regions and charts on every test run, colours the chart green, yellow or red, keeps `.cov` files for comparison over time and exports an HTML report. A state counts as covered only if entered and all its outgoing transitions are covered — [itemis SCTUnit coverage](https://www.itemis.com/en/yakindu/state-machine/documentation/sctunit_sctunit_coverage)
- CreaTest (University of Bergamo, ICTSS 2025) translates itemis charts to Java, generates tests with EvoSuite and turns them back into SCTUnit; evaluated on 133 charts from GitHub, high coverage reported by the authors *(search excerpt)* — [AISBERG record](https://aisberg.unibg.it/handle/10446/308186)
- XState's graph utilities give `getShortestPaths` (useful for state coverage), `getSimplePaths` (transition coverage) and `createTestModel`, whose paths run as tests. `@xstate/graph` is deprecated; the functions are now in `xstate/graph` — [Stately](https://stately.ai/docs/xstate-graph)
- Simulink Design Verifier generates tests for decision, condition and MC/DC coverage and finds dead logic by formal analysis *(search excerpt)* — [MathWorks](https://www.mathworks.com/products/simulink-design-verifier.html)
- QUTest runs small fixtures on the target or the PC; Python scripts on the PC drive them and compare the QP/Spy trace with the expected one, with a target reset before each test — [Quantum Leaps](https://www.state-machine.com/qtools/qutest.html)
- Model checkers can be connected: a Kiel thesis found nuXmv faster than SPIN in many cases for its charts, while a survey warns that flattening the hierarchy makes industrial models hard to scale *(search excerpts)* — [Kiel thesis](https://rtsys.informatik.uni-kiel.de/~biblio/downloads/theses/aas-mt.pdf), [survey](https://arxiv.org/pdf/cs/0407038)
- Recovering a machine by asking the device: the Engine Status Manager in Océ printers was learned with 77 inputs, 3,410 states and about 60 million queries, and matched a model made from the source code — [Radboud University](https://www.mbsd.cs.ru.nl/publications/papers/fvaan/ESM/)
- AALpy (Python, MIT) offers active learning (L*, KV, L#) and passive learning from recorded traces (RPNI, EDSM, k-tails), with DOT export — [AALpy](https://github.com/DES-Lab/AALpy)
- itemis links requirements to states through notes, says that this does not scale, and recommends its separate ANALYZE product *(search excerpt; an older post)* — [itemis blog](https://blogs.itemis.com/en/how-to-ensure-traceability-for-statechart-tools)

### Inferences

| # | Improvement | Task it speeds up | Have today / missing | Effort | Depends on, licence |
|---|---|---|---|---|---|
| S1 | **Test sequences.** Record clicks or a live run as a text file (event, guard answers, expected state and outputs); replay in the simulator; `chsm test` with JUnit XML | Regression after each change; review | Have: simulator, live trace, command line. Missing: file, runner | S to M | None |
| S2 | **Coverage on the drawing.** Three colours for tests or a run, HTML report, list of transitions never taken | Finding untested paths before release | Have: counts in `trail.js`. Missing: coverage view, merge over runs, report | S | S1 for tests |
| S3 | **Generated tests.** Breadth-first search over simulator states: shortest path to each state and transition; the user confirms the expected outputs | Writing the dull part of tests | Missing | M | S1. Limit depth and variable values; report what was not reached |
| S4 | **Same test on simulator, generated C and emulated target**, compared step by step | Trust in generated or hand-changed code | Have: all three can run (`oven-states-l476.yaml`). Missing: comparison | M | S1, Arm GCC, Renode |
| S5 | **Property check.** Start with an explicit search for: never in A while output B is on, no dead end, always a way back to the safe state, no two enabled transitions; give the counterexample as an S1 sequence | Interlocks and fault handling | Have: structural checks. Missing: checks of behaviour | M; export to nuXmv L | Check the nuXmv licence before bundling |
| S6 | **Machine from traces.** Take serial text, a state variable or decoded bus traffic, choose the event alphabet, learn with RPNI or k-tails, open as a draft drawing with the count behind each arrow | Reverse engineering legacy devices | Have: captures and the decoder in the Analyzer, live sources. Missing: learning and import | M | AALpy (MIT) |
| S7 | **Machine from code or firmware.** Find `switch` on a state variable in C; for binaries, suggest state variables and check them in Renode | Documentation of old firmware | Have: Firmware RE disassembly, live reading of a variable. Missing: extraction | C source M; binaries L | A C parser; accuracy uncertain |
| S8 | **Requirement IDs on states and transitions**, linked to S1 tests and to `evidence-report`; list of requirements without a test and tests without a requirement | Release evidence | Have: requirement and evidence commands. Missing: IDs in drawings, link to tests | S to M | S1 |

- Active learning on real firmware should wait. As arithmetic only: 60 million queries at 10 ms each is about 167 hours. Passive learning from existing captures is the realistic start, and its result covers only what was recorded, so it must be shown as a draft.
- A heat map from one run is not test coverage: it has no expected result. The view should keep the two apart.

### Gaps
- The numeric coverage results of CreaTest were not obtained.
- Requirement linking in Stateflow (Requirements Toolbox) was not confirmed from a source.
- Behaviour of CHSM's checks with parallel regions was not examined.

## UI: what turns a designer into an engineering tool for screens and operator panels?

### Takeaway
The LVGL loop (design, draw on the PC, build, run in Renode) is already strong. What is missing is proof: reference pictures, memory peaks and target timing. LVGL's own open test module and system monitor supply most of the parts, so LVGL Pro is a benchmark and not a needed dependency.

### Cited Findings

**What embeddyn has today**
- Reads and edits web frameworks, LVGL C, Qt Quick, Python GUIs; simulation, live preview, exports, an MCP server; MIT — [docs/tools/ui-designer.md](/media/riko/model_store/GIT_/embeddyn/docs/tools/ui-designer.md)
- Screens for board displays: LVGL 9 code, picture drawn by LVGL on the PC, firmware built and run in Renode, live and touchable on the project's board card. Firmware covers STM32F4 with some SPI panels and I²C OLEDs so far — [docs/reference/lab.md, "Screens of displays (LVGL)"](/media/riko/model_store/GIT_/embeddyn/docs/reference/lab.md)
- After a build the workspace already shows flash and static RAM in KB — [embeddyn/mechatronics/gui/static/uidesign.js](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/gui/static/uidesign.js)
- The build uses LVGL's built-in allocator with the system monitor switched off (`LV_USE_SYSMON 0`) — [embeddyn/mechatronics/lvglkit/c/lv_conf.h.in](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/lvglkit/c/lv_conf.h.in)
- The designer has a model for locales and translations, and an accessibility and contrast audit — [externals/astro_ui_designer/docs/features/full_feature_matrix.md](/media/riko/model_store/GIT_/embeddyn/externals/astro_ui_designer/docs/features/full_feature_matrix.md). A quick search found no export of these translations to LVGL code.

**What good looks like**
- LVGL's open test module gives a dummy display, simulated pointer, keypad and encoder, fast-forwarded time, screenshot comparison with reference PNGs (it saves an error picture) and a leak check. It needs `LV_USE_TEST`, the built-in allocator for the leak check, and runs on a PC — [LVGL docs](https://lvgl.io/docs/open/debugging/test.mdx)
- LVGL's system monitor reports frame rate, CPU load, render and flush time, and memory use, peak and fragmentation *(search excerpt)* — [LVGL 9.5 docs](https://docs.lvgl.io/9.5/debugging/sysmon.html)
- LVGL Pro: XML editor, UI tests, a command line that checks, generates and tests, translations, Figma link, online viewer; editor and CLI 1.2.1 on the page read — [LVGL](https://lvgl.io/editor). A search listing titled the same page "v2.0: Our biggest release yet", so the current version is unclear.
- LVGL Pro prices: Community free, for personal use and evaluation only, CLI with a daily limit; Developer $3,990 per seat and year; Product $20,000 per product for 5 years; Starter $990 per seat and year; free for Renesas MCU projects — [LVGL pricing](https://lvgl.io/pro/pricing)
- TouchGFX documents two performance measures: render time and count of lost frames, through GPIO signals and a logic analyser or a timer *(search excerpt)* — [TouchGFX](https://support.touchgfx.com/docs/development/touchgfx-hal-development/scenarios/scenarios-measure-performance)
- Operator screens: guidance around ISA-101 uses up to four levels, from overview to detail; neutral colours for normal and bright ones for abnormal states; an alarm marked by shape, text and colour together. Grey-only screens are a misconception, and the standard does not prescribe specific colours *(search excerpts; the standard itself was not read)* — [ISA](https://blog.isa.org/the-high-performance-hmi), [Control.com](https://control.com/technical-articles/going-gray/), [Control Global](https://www.controlglobal.com/articles/2017/give-the-operators-what-they-need)

### Inferences

| # | Improvement | Task it speeds up | Have today / missing | Effort | Depends on, licence |
|---|---|---|---|---|---|
| U1 | **Screen tests.** Record touches and expected pictures; run on the PC draw; show old, new and difference; approve; run in CI | Safe changes to a product's screen | Have: PC draw, emulated picture. Missing: references, comparison | M | LVGL 9 test module; confirm its version matches the user's LVGL tree |
| U2 | **Budget panel.** Limits for flash, static RAM, LVGL heap peak, stack and draw buffer; warn when exceeded; show the largest images and fonts | Choosing MCU and display early | Have: flash and static RAM. Missing: heap peak, limits, breakdown | S to M | System monitor needs switching on in a test build |
| U3 | **Frame time from the real board.** Estimate transfer time from pixels, colour depth and SPI clock; measure with TouchGFX-style markers on hardware | Avoiding a slow screen after the PCB is made | Missing | Estimate S; measuring M | Do not present Renode time as frame time |
| U4 | **Translations to the device.** Language table, longest-text preview, clipped-text check, font subset with only the needed glyphs | Products for several countries | Have: locale model in the designer. Missing: LVGL output and checks | M | LVGL font converter; check font licences |
| U5 | **Bind widgets to signals.** Choose a project signal or CAN/Modbus object for a widget; generate `ui_ready()` glue; simulate with a recorded run | Service panels and prototypes | Have: `ui_*` handles, signals, States. Missing: binding | M to L | Shared element names (W1) |
| U6 | **Test-station template.** Scan serial number, load limits, run steps, big pass or fail, reason and next action, retry rules, operator and supervisor views, CSV or JUnit record | Production test | Have: UI designer, scenarios and evidence on the command line. Missing: template and link | M | Runner (W5); real instruments later |
| U7 | **Operator-screen check** in the existing audit: alarm not by colour alone, too many saturated colours, unit and limit beside each value, touch size, stale-data mark | Review of operator panels | Have: contrast audit. Missing: these rules | S | Call it "guidance", not ISA-101 compliance |

### Gaps
- Qt Quick Ultralite, Embedded Wizard and SquareLine Studio: no usable source was read, so there is no comparison.
- Exact text of ANSI/ISA-101.01 is paid and was not checked.
- Whether LVGL Pro's CLI is free for CI in public repositories is unclear: an older search excerpt says so, the current price page does not mention it.

## LEDs: how does the tab go beyond effects to an electrical and product tool?

### Takeaway
The tab has a current estimate, a limiter, matrix wiring and diffuser mechanics, which is more than an effect editor. The largest gap is electrical: it does not know the supply voltage along the chain. WLED export and a status-indicator mode are cheap and widen its use.

### Cited Findings

**What embeddyn has today**
- 24 effects, segments, presets, playlists, matrix and panel wiring, live frames of the emulated firmware, export to NeoPixel, DotStar, FastLED sketches or a C table; current estimate per channel plus idle current, and a limit in mA that dims the chain — [docs/reference/lab.md, "LEDs workspace"](/media/riko/model_store/GIT_/embeddyn/docs/reference/lab.md)
- Mechanics: capacitors, diffuser evenness, grid walls, joints, OpenSCAD export — same section
- No match for WLED, gamma, voltage, thermal or RGBW in the LED sources or guide — [embeddyn/mechatronics/gui/static/leds.js](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/gui/static/leds.js), [docs/guides/leds.md](/media/riko/model_store/GIT_/embeddyn/docs/guides/leds.md)

**What good looks like**
- Adafruit: up to 60 mA per pixel at full white, 20 mA as a rule of thumb; 500 to 1000 µF at the supply; pixels far from the supply turn brownish; keep every pixel within 1 m of a power connection; join the grounds of several supplies but not their +5 V; data level at least 70 % of the LED supply — [Adafruit](https://learn.adafruit.com/adafruit-neopixel-uberguide/powering-neopixels)
- Blue has the highest forward voltage and drops out first, so white turns yellow or pink towards the end; injection must feed both supply and ground *(search excerpts, practitioner text)* — [Applied EE, single end](https://applied-ee.github.io/embedded/docs/led-systems/power-injection/single-end-injection/), [multi point](https://applied-ee.github.io/embedded/docs/led-systems/power-injection/multi-point-injection/)
- One WS2812B V6 data sheet gives red 300 to 500, green 600 to 1000 and blue 200 to 300 mcd at 12 mA, so the brightness of the same colour may differ by about 1.5 to 1.7 times between parts *(search excerpt; other versions differ)* — [WS2812B-V6 data sheet](https://www.tinytronics.nl/product_files/000438_WS2812B-V6_datasheet.pdf)
- WLED's JSON API has segments (`start`, `stop`, `fx`, `sx`, `ix`, `pal`, `col`), single-LED colours (at most 256 per call, not kept after switching off) and reports `leds.pwr` and `leds.maxpwr` in mA; requests must not run in parallel — [WLED JSON API](https://kno.wled.ge/interfaces/json-api/)
- WLED's `ledmap.json` holds `map`, `width`, `height`, with −1 for missing LEDs — [WLED mapping](https://kno.wled.ge/advanced/mapping/)
- WLED is under EUPL v1.2 — [WLED repository](https://github.com/wled/WLED)

### Inferences

| # | Improvement | Task it speeds up | Have today / missing | Effort | Depends on, licence |
|---|---|---|---|---|---|
| L1 | **Voltage along the chain.** Enter strip resistance (or copper width and weight), feed wires and injection points; plot voltage and current per LED for the current frame and for full white; mark LEDs below a set voltage; propose injection points and fuse per branch | Power design of strips and matrix walls | Have: current per frame, wiring order, panel layout. Missing: resistance and voltage | M | None. Default resistances need a measurement or data sheet |
| L2 | **Supply sheet.** Peak, average and worst-case current over the whole show; supply, capacitor, wire and level-shifter hints; heat in W per panel | Choosing parts, BOM | Have: momentary current. Missing: summary over time | S | Later link to Harness and BOM |
| L3 | **WLED export and import.** `ledmap.json` for the matrix, presets for effects with a fair match, frames otherwise; optional send to a device on the local network after a click | Trying a show on real LEDs within minutes | Missing | Map S; presets and sending M | Write the JSON from the documentation; do not copy WLED effect code into the Apache-2.0 code base without a licence check |
| L4 | **Calibration.** Gamma, white balance per channel, and per panel; from colour-meter values or a photo with a reference; applied to preview and export | Even walls, replacement panels | Missing | Gamma and channel factors S; per panel M | Phone photos are only relative |
| L5 | **Status-indicator designer.** Table of product states with colour, pattern, priority and time; check that states differ without colour and blink rates are distinct; take the state from a States drawing; small C output | Status LEDs of real products | Have: States, effects. Missing: link and state table | M | S-tab outputs. Compact code instead of frame tables |
| L6 | **Timing check.** Refresh time from LED count and protocol, RAM for the buffer, interrupts-off time, parallel outputs needed | Large chains on small MCUs | Have: export limits on frames and size. Missing: this check | S | Protocol data per LED type |

- For a uniform load fed from one end, the end drop is half of the total current times the total loop resistance (standard distributed-load result); feeding both ends cuts the maximum drop to a quarter. This gives L1 a simple check case.
- A first thermal step should be power density with a warning. A temperature needs a board model, which the Mechanical tab's multiphysics can do later.

### Gaps
- No junction-temperature limits or derating curves were found, so no thermal limit is quoted.
- No official source was found for the brightness and wavelength spread within one reel.
- FastLED's colour correction functions were not verified. Standards for indicator colours (for example IEC 60073) were not researched.

## Settings: what does engineering and production use need?

### Takeaway
Settings today are per computer. For repeatable work the need is a project-level statement of tool versions and a one-click check that this computer can build and run the project.

### Cited Findings
- Fields: saving folders, defaults for new projects, run defaults, seven tool paths; most are environment variables, and a variable set before start wins over the file — [embeddyn/mechatronics/gui/labsettings.py](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/gui/labsettings.py)
- The page also has toolchain state, downloads and a keyboard list — [docs/reference/lab.md, "Workspaces" and "Settings"](/media/riko/model_store/GIT_/embeddyn/docs/reference/lab.md)
- `mechatronics doctor` reports which tools are found; checking versions is still an open item — [docs/reference/cli.md](/media/riko/model_store/GIT_/embeddyn/docs/reference/cli.md), [docs/project/roadmap.md, R5](/media/riko/model_store/GIT_/embeddyn/docs/project/roadmap.md)
- KiCad keeps per-computer settings in `.kicad_prl`, which its manual says not to commit, apart from project files — [KiCad manual](https://docs.kicad.org/master/en/kicad/)

### Inferences

| # | Improvement | Task it speeds up | Effort | Depends on |
|---|---|---|---|---|
| T1 | **Project check:** the project lists needed tools and versions; Settings shows found, wrong version or missing, with the fix, and the same check runs from the command line | New computer, CI, old project | M | `doctor` with versions |
| T2 | **Three visible levels:** default, this computer, this project, and which one wins; export and import without paths and secrets | Team set-up | M | None |
| T3 | **Tool versions stored with each run** | Knowing why a result changed | S | W3 |
| T4 | **Bench profile:** probes, serial ports and instruments with friendly names, plus limits; hardware writes off by default | Production test and shared benches | M | HIL adapters |
| T5 | **Editable shortcuts** | Daily use | S | Command list (W2) |

### Gaps
- No user data exists on which settings cause support work.

## Workbench: how should tasks connect across tabs?

### Takeaway
embeddyn's own design document already names the right structure (shared elements, events, one run store, scenarios with evidence) and only its first two steps are built. The most useful near-term pieces are a command palette, a stored run history with comparison, and task pages that carry the open project from tab to tab.

### Cited Findings

**What embeddyn has today**
- The document lists the problems itself: each tool keeps its own store, hand-over is one way, a moved pin does not reach the emulation without a manual command, runs are split between a memory list of the last four, sessions and stored runs, and there is "no single history" — [docs/SYSTEM_WORKBENCH.md](/media/riko/model_store/GIT_/embeddyn/docs/SYSTEM_WORKBENCH.md)
- Built: part registry, one error format, tool manifests, hierarchical system files. Not built: facets, event bus, `/api/v1` beyond `tools`, single run store, scenario files with verdicts — same document, "Status"
- Links between tabs exist: a **Connections** window lists what the open project has in each tool and opens it; framed tools can post links to the Lab. Links open and select only — [embeddyn/mechatronics/gui/static/links.js](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/gui/static/links.js)
- Undo covers the schematic only (40 steps) — [embeddyn/mechatronics/gui/static/store.js](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/gui/static/store.js)
- Workspaces open with Alt+digit for ten of them; quick add searches parts. No command palette or global search was found in `gui/static` or the docs — [docs/reference/lab.md](/media/riko/model_store/GIT_/embeddyn/docs/reference/lab.md), [embeddyn/mechatronics/gui/static/quickadd.js](/media/riko/model_store/GIT_/embeddyn/embeddyn/mechatronics/gui/static/quickadd.js)
- An MCP server for agents exists, but for MCU emulation tasks only — [docs/guides/agent-kit-mcu-emulation.md](/media/riko/model_store/GIT_/embeddyn/docs/guides/agent-kit-mcu-emulation.md)

**Evidence on switching and lost context**
- A study of developers' task logs reports that 59 % of daily tasks are switched, 40 % of those switches need a change of context, and 29 % of interrupted tasks are never resumed. Its versions give different sample sizes (17 or 23 developers) *(search excerpt)* — [arXiv 1805.05508](https://arxiv.org/abs/1805.05508)
- The often quoted 15 to 30 minutes to rebuild context is background in that paper, not its result *(search excerpt)* — [arXiv 1805.05508](https://arxiv.org/pdf/1805.05508)
- Parnin and Rugaber: programming resumed in under 1 minute in only 10 % of sessions after an interruption *(search excerpt)* — [Georgia Tech](https://sites.cc.gatech.edu/reverse/repository/resumptionstrategies.pdf)
- All of this is about software developers and interruptions, not hardware engineers moving between tools. Claims that engineers spend most of their time looking for data come from vendors without a measured figure *(search excerpt)* — [Siemens blog](https://blogs.sw.siemens.com/thought-leadership/2023/08/01/digital-threads-forecast-for-major-investment-in-aerospace/)

**How other tools connect work**
- VS Code: an extension declares commands in its manifest and they appear in one palette; walkthroughs are step-by-step checklists *(search excerpt)* — [contribution points](https://code.visualstudio.com/api/references/contribution-points.md). JupyterLab: one command registry feeds palette, menus, launcher and shortcuts *(search excerpt)* — [JupyterLab](https://jupyterlab.readthedocs.io/en/latest/user/commands.html)
- KiCad: local history as snapshots in a hidden `.history` Git repository, taken on save and after unsaved changes, with a panel to restore; jobsets that bundle outputs, checks and own commands into a folder or zip, from the GUI — [KiCad manual (development version)](https://docs.kicad.org/master/en/kicad/). `kicad-cli jobset run` exists in version 10 *(search excerpt)* — [KiCad 10 CLI](https://docs.kicad.org/10.0/en/cli/cli.pdf); one report says it crashed on 10.0.3 — [KiCad issue 24474](https://gitlab.com/kicad/code/kicad/-/issues/24474)
- KiCad 10 (March 2026) added design variants: one schematic, different part properties — [KiCad 10.0.0](https://www.kicad.org/blog/2026/03/Version-10.0.0-Released/)
- Altium 365: comments on design objects become assigned tasks; a project timeline shows commits, releases and MCAD exchanges with comparison; a requirements portal logs verifications *(search excerpts, some from older documentation)* — [Altium what's new](https://www.altium.com/altium-365/whats-new), [project management](https://www.altium.com/documentation/altium-365/management-specific-project)
- Node-RED projects keep flows in Git and show differences per node, not per text line *(search excerpts)* — [Node-RED](https://nodered.org/docs/user-guide/projects/), [forum](https://discourse.nodered.org/t/showing-visual-node-diff-when-git-repo-is-not-at-project-level/7228)

### Inferences

| # | Improvement | Task it speeds up | Have today / missing | Effort | Depends on |
|---|---|---|---|---|---|
| W1 | **Shared context.** Current project, element, signal, run and time cursor kept in one place; every tab shows "this project's" control design, drawing, screen, LED chain first; "Open in…" on every element | Moving between tabs without searching | Have: project, Connections, links. Missing: element and run context, reverse links | M; full facets and event bus L | Step P2 of SYSTEM_WORKBENCH |
| W2 | **Command palette and search (Ctrl+K).** Every tab registers commands; search over parts, signals, pins, states, designs, runs, settings, docs | Finding one of about 20 tabs and their functions | Missing | M; first version with tabs and existing buttons S | None |
| W3 | **Run history with comparison.** Keep each Lab run with project hash, parameters, tool versions, metrics, notes; overlay two or more; mark a baseline | Tuning, bug hunts, evidence | Have: command-line run store, `runs-*`. Missing: Lab runs in it, comparison | M | Retention limit |
| W4 | **Local snapshots** of the project and the files it uses, on save and before a tool writes; named restore; difference per element | Undo across tabs | Have: schematic undo. Missing: the rest | M | Separate from the user's own Git, as KiCad does |
| W5 | **Jobs.** A project file lists steps (check, build, run scenarios, compare, chart tests, screen tests, exports); same list from a button and `embeddyn … jobs run` | Release and CI | Have: separate commands. Missing: one list and GUI | M | S1, U1 as steps |
| W6 | **Task start pages**, each a checklist whose steps open the right tab with the project loaded and show done or not done from real files | New users and rare tasks | Have: guides and tutorials. Missing: live link to the project | S per page after W1 and W2 | W2 |
| W7 | **Report.** One HTML page: versions, checks, control margins, chart coverage, screen pictures, LED power sheet, requirement table | Hand-over and review | Have: Markdown evidence report. Missing: content of the tabs, pictures, HTML (open roadmap item) | M | W3, W5 |
| W8 | **Scripting.** Published `/api/v1` for projects, runs and jobs, a small Python client, the same operations as MCP tools; "copy as command" beside buttons | Automation, test stations | Have: many Lab-only POST routes, tool list in `/api/v1`. Missing: stable contract | M to L | Token and same-origin rules that exist |

Suggested task pages (W6):
- **Prototype a motor axis:** Control (C1 plant) → Design (add to schematic) → code → same-numbers check (C2) → tune with history (C5) → report.
- **Understand an unknown board:** Scan → Firmware RE → Emulation → Analyzer captures → States from traces (S6) → compare original and rebuilt firmware.
- **Product panel:** Builder (board and display) → UI (screen, budget, tests) → States (behaviour) → LEDs (status) → Emulation.
- **Release to production:** checks → chart, screen and code tests → tolerance run → test-station screen (U6) → report and export archive.

Suggested order over all tabs:
1. First, small and without hardware: W2 (first version), S1 and S2, U2, L2, `ledmap.json` from L3, C3 import.
2. Then the base for everything: W3, W1, C1, C2, U1, L1.
3. Then combination: W5, W6, W7, S3, S6, C4, C5.
4. Last, only with a tested safety path: live hardware for C3 and C6, T4.

- The order puts test files and stored runs early because reports, comparison and CI depend on them.
- Good measures of success: time from project open to first valid result, clicks for each task page, and share of runs that can be repeated from their record. The evidence above does not allow a promised percentage of saved time.

### Gaps
- No controlled study was found of hardware or mechatronics engineers switching between engineering tools.
- NIST's work on testing the digital thread surfaced in the search, but its numbers were not read.
- The KiCad local-history text is from the development manual; it was not confirmed that every detail is in release 10.
- No interviews or usage data of embeddyn users were available, so the ranking is a technical judgement.
