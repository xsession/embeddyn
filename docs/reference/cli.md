# Command line

All mechatronics commands live under `embeddyn mechatronics` (or `python -m embeddyn mechatronics`). This page is generated from the command definitions by `tools/docs/make_cli_reference.py`; `--help` on any command shows the same.

| Command | Purpose |
|---|---|
| [`compile`](#compile) | Compile a project into a run directory with its manifest and lock file, without running it. |
| [`run`](#run) | Run a co-simulation; write telemetry, a manifest and optionally a CSV, and print final values and metrics. |
| [`metrics`](#metrics) | Compute the project's declared metrics from an exported run CSV. |
| [`tune`](#tune) | Tune project parameters by repeated co-simulation (bounded Nelder-Mead or CMA-ES). |
| [`verify`](#verify) | Verify a model: energy balance, step-size convergence, golden waveforms, scenario matrix. Exits with status 1 when a check fails. |
| [`estimate`](#estimate) | Estimate physical parameters from bench measurements (Levenberg-Marquardt, 95 % confidence intervals). |
| [`tolerance`](#tolerance) | Monte Carlo yield and Sobol sensitivity over component tolerances. |
| [`validate`](#validate) | Parse and validate a project file without starting any simulator. |
| [`runs-list`](#runs-list) | List recorded runs from the metadata database. |
| [`runs-inspect`](#runs-inspect) | Show one recorded run: manifest, parameters, artifacts. |
| [`runs-export`](#runs-export) | Export a recorded run's signals. |
| [`artifacts-verify`](#artifacts-verify) | Verify the content hashes of every artifact in the content-addressed store. |
| [`replay`](#replay) | Check that a recorded run directory replays consistently. |
| [`gui`](#gui) | Embeddyn Lab: schematic editor, virtual instruments and 3-D view in the browser. |
| [`fmu-export`](#fmu-export) | Export a python plant as an FMI 3.0 co-simulation FMU (PythonFMU3), with state save/restore. |
| [`fmu-check`](#fmu-check) | Validate an FMU (FMPy model-description checks) and run a short co-simulation. |
| [`bindings-from-pinplan`](#bindings-from-pinplan) | Generate Renode GPIO/PWM/ADC bindings from a CodeLayer Forge pin plan. |
| [`curtain-run`](#curtain-run) | Run a light-curtain scan algorithm against a scene (no Webots needed). |
| [`curtain-sweep`](#curtain-sweep) | Sweep LED angle, intensity, algorithm, ... and tabulate the bench metrics. |
| [`curtain-webots`](#curtain-webots) | Write a Webots world (IrLightCurtain PROTOs + light_curtain supervisor) for a bench file. |
| [`doctor`](#doctor) | Report which external tools (Renode, ngspice, Webots, KiCad, LTspice) are found. |
| [`kicad-export`](#kicad-export) | Export a KiCad schematic to a SPICE netlist with kicad-cli. |
| [`kicad-plugin`](#kicad-plugin) | Create a KiCad IPC plugin skeleton that talks to the local Studio API. |
| [`integration-validate`](#integration-validate) | Check a project's integrations: model files, bindings, FMU variables, tool availability. |
| [`catalog-list`](#catalog-list) | List the component definitions found under a catalog root. |
| [`kicad-inspect`](#kicad-inspect) | Summarise a SPICE netlist (sources, models, subcircuits) without KiCad. |
| [`worker-register`](#worker-register) | Register a worker with the distributed coordinator. |
| [`workers-list`](#workers-list) | List registered workers. |
| [`job-submit`](#job-submit) | Submit a simulation job to the distributed queue. |
| [`jobs-list`](#jobs-list) | List queued and finished jobs. |
| [`job-cancel`](#job-cancel) | Cancel a queued job. |
| [`experiment-expand`](#experiment-expand) | Expand an experiment file into its individual runs (sweeps, matrices). |
| [`experiment-submit`](#experiment-submit) | Submit every run of an experiment to the queue. |
| [`experiment-status`](#experiment-status) | Show the progress of a submitted experiment. |
| [`hil-validate`](#hil-validate) | Validate a hardware-in-the-loop safety policy (watchdog, emergency stop, outputs, deadline trips). |
| [`worker-run`](#worker-run) | Run a worker agent that executes queued jobs. |
| [`twin-state`](#twin-state) | Create a digital-twin state snapshot. |
| [`twin-compare`](#twin-compare) | Compare simulated and measured signal files. |
| [`twin-calibrate`](#twin-calibrate) | Fit digital-twin parameters to measured data. |
| [`uncertainty-run`](#uncertainty-run) | Run an uncertainty propagation from a specification file. |
| [`requirements-verify`](#requirements-verify) | Check requirements against computed metrics. |
| [`evidence-report`](#evidence-report) | Render a Markdown evidence report from verification results. |
| [`import`](#import) | Turn a board project (KiCad, CubeMX, CubeIDE or Makefile firmware) into a Renode board, firmware and projects. |
| [`board`](#board) | Bring a development or production board into embeddyn (KiCad, CubeMX, Renode, photo, YAML); the exact 3-D board. |
| [`library`](#library) | Private libraries: your company's boards, parts and designs, in a repository of their own. |
| [`cluster`](#cluster) | Run one co-simulation across several machines and their GPUs (gRPC nodes). |
| [`sensor`](#sensor) | A sensor chip: a Renode model and a CHSM driver checked against each other. |
| [`target`](#target) | A microcontroller's chip file: find, start from a relative, check. |
| [`stm32`](#stm32) | STM32 chips on real hardware: OpenOCD over an ST-LINK, GDB and cortex-debug. |

## compile

Compile a project into a run directory with its manifest and lock file, without running it.

```text
embeddyn mechatronics compile PROJECT_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output-root` | `.embeddyn/runs` |  |

## run

Run a co-simulation; write telemetry, a manifest and optionally a CSV, and print final values and metrics.

```text
embeddyn mechatronics run PROJECT_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` |  | Optional CSV export path. |
| `--output-root` | `.embeddyn/runs` |  |
| `--mock`, `--no-mock` | `False` | Use deterministic built-in simulators for all domains. |
| `--isolate-adapters` | `False` | Run supported adapters in supervised child processes. |
| `--checkpoint-interval` |  | Checkpoint interval in seconds. |
| `--resume-from` |  |  |
| `--parameter-overrides` |  | JSON object of resolved parameter overrides. |
| `--fault` |  | Inject a fault, as in the project's faults: list, written as a YAML/JSON mapping, e.g. '{signal: servo.feedback_voltage, type: stuck, start: 1.2 s}'. Repeatable. |

## metrics

Compute the project's declared metrics from an exported run CSV.

```text
embeddyn mechatronics metrics PROJECT_FILE RUN_CSV [OPTIONS]
```

## tune

Tune project parameters by repeated co-simulation (bounded Nelder-Mead or CMA-ES).

```text
embeddyn mechatronics tune SPEC_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` | `.embeddyn/tuning/result.json` |  |
| `--max-evaluations` |  |  |
| `--workers` |  | Parallel evaluations (overrides the spec). |
| `--method` |  | nelder-mead or cmaes (overrides the spec). |

## verify

Verify a model: energy balance, step-size convergence, golden waveforms, scenario matrix. Exits with status 1 when a check fails.

```text
embeddyn mechatronics verify PROJECT_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--check` |  | Run only these checks: energy, convergence, golden, scenarios. |
| `--mock`, `--no-mock` | `False` | Use the built-in simulators for the core domains. |
| `--update-golden` | `False` | Rewrite the golden waveform file. |
| `--output`, `-o` |  | Write the JSON report here. |

## estimate

Estimate physical parameters from bench measurements (Levenberg-Marquardt, 95 % confidence intervals).

```text
embeddyn mechatronics estimate SPEC_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` | `.embeddyn/estimation/result.json` |  |

## tolerance

Monte Carlo yield and Sobol sensitivity over component tolerances.

```text
embeddyn mechatronics tolerance SPEC_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` | `.embeddyn/tolerance/result.json` |  |
| `--workers` |  | Parallel processes (overrides the spec). |
| `--samples` |  | Monte Carlo samples (overrides the spec). |

## validate

Parse and validate a project file without starting any simulator.

```text
embeddyn mechatronics validate PROJECT_FILE [OPTIONS]
```

## drc

Check a project's connections and collisions against the design rules (its own, yours and the built-in ones).
See [Check a design against rules](../guides/design-rules.md).

```text
embeddyn mechatronics drc PROJECT_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--fail-on` | `error` | Exit with 1 from this severity on: error, warning, info or never |
| `--json` |  | The whole result as JSON |

## runs-list

List recorded runs from the metadata database.

```text
embeddyn mechatronics runs-list [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |
| `--limit` | `50` |  |

## runs-inspect

Show one recorded run: manifest, parameters, artifacts.

```text
embeddyn mechatronics runs-inspect RUN_ID [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## runs-export

Export a recorded run's signals.

```text
embeddyn mechatronics runs-export RUN_ID [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` |  |  |
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## artifacts-verify

Verify the content hashes of every artifact in the content-addressed store.

```text
embeddyn mechatronics artifacts-verify [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--root` | `.embeddyn/artifacts` |  |

## replay

Check that a recorded run directory replays consistently.

```text
embeddyn mechatronics replay RUN_DIRECTORY [OPTIONS]
```

## gui

Embeddyn Lab: schematic editor, virtual instruments and 3-D view in the browser.

```text
embeddyn mechatronics gui [PROJECT_FILE] [OPTIONS]
embeddyn lab [PROJECT_FILE] [OPTIONS]          # the same
```

| Option | Default | Description |
|---|---|---|
| `--host` | `127.0.0.1` | Interface to bind (keep it local: the API runs simulators). |
| `--port` | `8710`, or the next free port when another Lab runs there | With a port given, the Lab does not start when it is taken |
| `--name` | `Lab`, `Lab 2`, … | What this Lab is called in its windows, to tell several apart. Also `EMBEDDYN_LAB_NAME` |
| `--open` | `False` | Open the Lab in the default browser. |
| `--allow-remote` | `False` | Allow a non-loopback `--host` (a server or container); needs a token. |
| `--token` | `$EMBEDDYN_LAB_TOKEN` | Access token every request must carry (generated with `--allow-remote` when none is given). |
| `--token-file` | `$EMBEDDYN_LAB_TOKEN_FILE` | Read the token from this file; a generated one is kept there. |
| `--services/--no-services` | `--services` | Start the workspace tools (pin configurator, HDL, harness, UI designer, OpenOCD Studio, openFPGALoader) with the Lab. Also `EMBEDDYN_AUTOSTART_SERVICES=0`. |

## fmu-export

Export a python plant as an FMI 3.0 co-simulation FMU (PythonFMU3), with state save/restore.

```text
embeddyn mechatronics fmu-export PLANT [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` | `.` | Directory for <name>.fmu. |
| `--name` |  | Model name (default: the class name). |
| `--param`, `-p` |  | Parameter default, name=value (repeat). |
| `--input-start` |  | Input start value, name=value. |
| `--max-step` | `0.0001` | RK4 sub-step inside each doStep [s]. |
| `--check`, `--no-check` | `True` | Validate and simulate the result with FMPy. |

## fmu-check

Validate an FMU (FMPy model-description checks) and run a short co-simulation.

```text
embeddyn mechatronics fmu-check FMU [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--stop-time` | `0.01` |  |

## bindings-from-pinplan

Generate Renode GPIO/PWM/ADC bindings from a CodeLayer Forge pin plan.

```text
embeddyn mechatronics bindings-from-pinplan PLAN_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--device` |  | Device with renode pin data. |
| `--output`, `-o` |  | Bindings YAML to write (default: stdout). |
| `--merge` |  | Existing bindings whose non-pin entries (sysbus...) are kept. |
| `--machine` |  |  |

## curtain-run

Run a light-curtain scan algorithm against a scene (no Webots needed).

```text
embeddyn mechatronics curtain-run BENCH_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--scenario` |  | static, approach, rod or orbit |
| `--algorithm` |  | sequential, crossed, group or module:Class |
| `--set`, `-p` |  | dotted.key=value, e.g. emitter.half_angle='20 deg' |
| `--output`, `-o` |  | CSV of per-frame rows |

## curtain-sweep

Sweep LED angle, intensity, algorithm, ... and tabulate the bench metrics.

```text
embeddyn mechatronics curtain-sweep BENCH_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--grid`, `-g` |  | key=v1,v2,... (replaces the file's sweep) |
| `--workers`, `-j` | `1` |  |
| `--output`, `-o` |  | CSV with one row per variant |

## curtain-webots

Write a Webots world (IrLightCurtain PROTOs + light_curtain supervisor) for a bench file.

```text
embeddyn mechatronics curtain-webots BENCH_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` |  | World file, in a Webots project's worlds/ folder |
| `--arg` |  | extra controller argument |

## doctor

Report which external tools (Renode, ngspice, Webots, KiCad, LTspice) are found.

```text
embeddyn mechatronics doctor [OPTIONS]
```

## import

```
embeddyn mechatronics import SOURCE [-o OUT] [--title T] [--gcc DIR] [--no-build] [--firmware NAME]...
                                    [--substitute REF=PART_ID]... [--parts FILE]... [--renode-root DIR]
```

Turn a board project (folder or `.zip`: KiCad netlist or schematic, STM32CubeMX `.ioc`, STM32CubeIDE or Makefile
firmware) into a Renode board, the built firmware, a mechatronic project per firmware and an import report. See
[Import a board project](../guides/import-a-board.md).

## board

Boards of your own in the Lab ([guide](../guides/your-own-board.md)).

```
embeddyn mechatronics board import SOURCE [--mcu NAME] [--platform P] [--id ID] [--photo FILE] [--firmware ELF] [-o DIR | -L LIBRARY] [--overwrite]
embeddyn mechatronics board find TEXT [--limit N]
embeddyn mechatronics board fetch NAME [--size WxH] [--variant V] [--all] [--documents/--no-documents] [-o DIR | -L LIBRARY] [--overwrite]
embeddyn mechatronics board datasheets BOARD [--all] [--dry-run]
embeddyn mechatronics board model BOARD [-o FILE.glb]
embeddyn mechatronics board exact FILES... [--pos FILE] [-o FILE.glb] [--png FILE] [--mask COLOUR] [--finish ENIG|HASL|OSP] [--texture PX]
embeddyn mechatronics board new MCU [--name NAME] [-o DIR | -L LIBRARY]
embeddyn mechatronics board check BOARD [--firmware ELF] [--seconds S] [--json]
embeddyn mechatronics board list [--chips TEXT | --parts]
```

`find` and `fetch` bring in a dev board by its name: description, datasheets, photo and 3-D model come from the internet.
`datasheets` fetches only the documents, also for the boards that come with embeddyn; `model` writes a board as glTF.
`exact` writes the board as it was made, from a `.kicad_pcb` or from Gerber and drill files (a folder, a `.zip` or the
files) with a placement file: outline, holes, copper, mask, silk and every part, from KiCad's 3-D models in
`EMBEDDYN_KICAD_3D` or made from its package; `--png` also writes a picture, `--mask` and `--finish` override the
colours read from the files ([the exact 3-D board](../guides/pcb-files.md#the-exact-3-d-board)).
`SOURCE` is a project folder, a `.zip`, a `.kicad_pcb`, an `.ioc` or the name of a Renode board. `check` loads the board in
Renode, asks every part for an answer, starts the firmware and ends with 1 when something does not work.

## Plugins

```text
embeddyn plugin list [--json]
embeddyn plugin new FOLDER [--name NAME]
embeddyn plugin add SOURCE [--on]
embeddyn plugin on|off|update|remove PLUGIN
embeddyn plugin install PLUGIN [--yes]   # the Python packages it needs, with pip
embeddyn plugin set PLUGIN [KEY=VALUE ...]
embeddyn plugin check FOLDER
embeddyn PLUGIN COMMAND            # what the plugin itself adds
```

See [Plugins](../guides/plugins.md). `EMBEDDYN_PLUGINS` names folders of plugins that are on; `EMBEDDYN_NO_PLUGINS=1` loads none.

## library

Private libraries of a company's boards, parts and designs, kept outside embeddyn, usually in git ([guide](../guides/private-library.md)).

```
embeddyn mechatronics library new FOLDER [--name NAME] [--git/--no-git] [--default]
embeddyn mechatronics library add SOURCE [--folder DIR] [--default]
embeddyn mechatronics library list [--json]
embeddyn mechatronics library use [LIBRARY]
embeddyn mechatronics library remove LIBRARY
embeddyn mechatronics library update [LIBRARY]
embeddyn mechatronics library put WHAT [-L LIBRARY] [--overwrite]
embeddyn mechatronics library check LIBRARY [--run] [--json]
```

`new` starts one (a git repository unless `--no-git`); `add` uses one that exists, a folder or a repository to clone. `use`
chooses where new boards and parts are saved (no argument: your personal folders again). `remove` stops using one and deletes
nothing. `update` pulls, fast-forward only. `put` copies a board, a part of the component builder or a Lab project into a library;
a project brings the boards, parts and files it uses. `check` finds what does not work, or would not on another computer, and
ends with 1 on an error; `--run` also loads every board in Renode and starts its firmware.

## cluster

One co-simulation across several machines and their GPUs ([guide](../guides/cluster.md)).

```
embeddyn mechatronics cluster node [--listen HOST:PORT] [--token-env VAR] [--name N] [--label L]... [--cache-dir DIR]
                                   [--allow-module PREFIX]... [--tls-cert FILE --tls-key FILE] [--insecure]
embeddyn mechatronics cluster info PROJECT|ADDRESS [--token-env VAR] [--place]
```

`node` serves simulator adapters to co-simulations that run on other machines (default `127.0.0.1:50551`); a listen address other
than loopback needs an access token (`--token-env`) unless `--insecure` is given. `info` shows the nodes (CPUs, memory, GPUs, simulators, round-trip time) and with `--place` where each simulator
instance of the project would run.

## sensor

A sensor chip: a Renode model and a CHSM driver that the bench checks against each other ([reference](sensor-chips.md); the
`sensor-chips` agent skill has the whole procedure).

```
embeddyn mechatronics sensor new PART -c NAME:UNIT:LOW:HIGH... -o WORK [--address 0x48] [--bus i2c|spi] [--kind register|word] [--maker M] [--family F]
embeddyn mechatronics sensor try WORK [CHIP...] [--renode TREE]
embeddyn mechatronics sensor add WORK [--renode TREE] [--replace] [--unfinished]
```

`new` writes a model, a driver and `cases.py` that pass the bench together; every place that needs a fact of the part says
`TODO(data sheet)`. `try` runs the bench on the work folder without building anything and ends with 1 when a chip is wrong. `add`
puts the files into Renode's tree, `src/chips/` of the sensor module and `sensor_cases.py`, then writes `sensor_chips.h` and
`boardkit/sensors.json`; it refuses while marks are left or names clash. Renode's sources come from `--renode`,
`EMBEDDYN_RENODE_TREE` or `RENODE_BIN`'s tree.

## target

A microcontroller's chip file (the `add-target` agent skill has the whole procedure, also for FPGAs, SoCs and modules).

```
embeddyn mechatronics target find PART [--json]
embeddyn mechatronics target new PART --like RELATIVE [--vendor V] [--flash SIZE] [--ram SIZE] [--copy] [--no-profile]
embeddyn mechatronics target check PLATFORM [--finish] [--seconds S] [--json]
```

`find` lists the chip file, the nearest relatives, UNFINISHED files, the agent profile and openFPGALoader's entry for a part number.
`new` writes `platforms/cpus/<vendor>/<part>.repl` on top of a relative (sizes like `512K` or `0x80000`), marked `// UNFINISHED`,
and copies the relative's profile with the chip's name changed. `check` loads the file in Renode and, on a Cortex-M chip with a UART
it knows, runs a program that writes OK through it (needs `ARM_GCC`); `--finish` takes the UNFINISHED line away only after that
program ran.

## stm32

STM32 chips on real hardware: OpenOCD over an ST-LINK, GDB and cortex-debug (`embeddyn/mechatronics/stm32debug.py`).

```
embeddyn mechatronics stm32 table [--json]
embeddyn mechatronics stm32 probes [--identify]
embeddyn mechatronics stm32 config PART [--serial S] [--speed KHZ]
embeddyn mechatronics stm32 launch PART ELF [--serial S] [--svd FILE] [--write PROJECT [--build CMD]]
embeddyn mechatronics stm32 check PART [--serial S]
```

`table` lists every family with its OpenOCD target file and flash driver. `probes` lists the ST-LINKs by serial number;
`--identify` reads the chip's DBGMCU_IDCODE behind each (read-only: the core keeps running). `config` prints the OpenOCD
configuration for a part (ST-LINK, SWD, the right target file, single or dual bank); without `--serial` it takes the probe
from `STLINK_SERIAL`. `launch` prints the cortex-debug entry, or writes `openocd-stlink.cfg` and `.vscode/launch.json`
into a project. The written launch builds the project first: a `build` task in `.vscode/tasks.json` (its `preLaunchTask`)
runs `--build`, else what the folder has (`build.sh`, CMake, CubeIDE's `Debug/makefile`, a `Makefile`). `check` connects with the part's own target file and probes its flash bank without halting or writing.

## kicad-export

Export a KiCad schematic to a SPICE netlist with kicad-cli.

```text
embeddyn mechatronics kicad-export SCHEMATIC [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` | `artifacts/kicad/circuit.cir` |  |
| `--executable` |  |  |

## kicad-plugin

Create a KiCad IPC plugin skeleton that talks to the local Studio API.

```text
embeddyn mechatronics kicad-plugin DESTINATION [OPTIONS]
```

## integration-validate

Check a project's integrations: model files, bindings, FMU variables, tool availability.

```text
embeddyn mechatronics integration-validate PROJECT_FILE [OPTIONS]
```

## catalog-list

List the component definitions found under a catalog root.

```text
embeddyn mechatronics catalog-list [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--root` | `components/mechatronics` |  |

## kicad-inspect

Summarise a SPICE netlist (sources, models, subcircuits) without KiCad.

```text
embeddyn mechatronics kicad-inspect NETLIST [OPTIONS]
```

## worker-register

Register a worker with the distributed coordinator.

```text
embeddyn mechatronics worker-register [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--name` |  |  |
| `--endpoint` | `local://worker` |  |
| `--worker-id` |  |  |
| `--simulators` | `` | Comma-separated simulator names. |
| `--hardware` | `` | Comma-separated hardware capabilities. |
| `--labels` | `` | Comma-separated scheduling labels. |
| `--max-parallel-jobs` | `1` |  |
| `--real-time` | `False` |  |
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## workers-list

List registered workers.

```text
embeddyn mechatronics workers-list [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |
| `--stale-after` |  |  |

## job-submit

Submit a simulation job to the distributed queue.

```text
embeddyn mechatronics job-submit PROJECT_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--requirements` |  |  |
| `--priority` | `0` |  |
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## jobs-list

List queued and finished jobs.

```text
embeddyn mechatronics jobs-list [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--status` |  |  |
| `--limit` | `100` |  |
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## job-cancel

Cancel a queued job.

```text
embeddyn mechatronics job-cancel JOB_ID [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## experiment-expand

Expand an experiment file into its individual runs (sweeps, matrices).

```text
embeddyn mechatronics experiment-expand EXPERIMENT_FILE [OPTIONS]
```

## experiment-submit

Submit every run of an experiment to the queue.

```text
embeddyn mechatronics experiment-submit EXPERIMENT_FILE [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## experiment-status

Show the progress of a submitted experiment.

```text
embeddyn mechatronics experiment-status EXPERIMENT_ID [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## hil-validate

Validate a hardware-in-the-loop safety policy (watchdog, emergency stop, outputs, deadline trips).

```text
embeddyn mechatronics hil-validate POLICY_FILE [OPTIONS]
```

## worker-run

Run a worker agent that executes queued jobs.

```text
embeddyn mechatronics worker-run WORKER_ID [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--once` | `False` |  |
| `--poll-interval` | `1.0` |  |
| `--output-root` | `.embeddyn/worker-runs` |  |
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## twin-state

Create a digital-twin state snapshot.

```text
embeddyn mechatronics twin-state MEASUREMENTS [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` | `.embeddyn/digital-twin/state.json` |  |

## twin-compare

Compare simulated and measured signal files.

```text
embeddyn mechatronics twin-compare SIMULATION MEASUREMENTS [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--mapping` |  |  |
| `--output`, `-o` | `.embeddyn/digital-twin/comparison.json` |  |
| `--aligned-output` |  |  |

## twin-calibrate

Fit digital-twin parameters to measured data.

```text
embeddyn mechatronics twin-calibrate SIMULATION MEASUREMENTS [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--mapping` |  |  |
| `--output`, `-o` | `.embeddyn/digital-twin/calibration.yaml` |  |
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |

## uncertainty-run

Run an uncertainty propagation from a specification file.

```text
embeddyn mechatronics uncertainty-run SPECIFICATION [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--samples` | `1000` |  |
| `--seed` | `1` |  |
| `--output`, `-o` | `.embeddyn/digital-twin/uncertainty.json` |  |

## requirements-verify

Check requirements against computed metrics.

```text
embeddyn mechatronics requirements-verify REQUIREMENTS METRICS [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--output`, `-o` | `.embeddyn/evidence/traceability.json` |  |

## evidence-report

Render a Markdown evidence report from verification results.

```text
embeddyn mechatronics evidence-report TRACEABILITY [OPTIONS]
```

| Option | Default | Description |
|---|---|---|
| `--comparison` |  |  |
| `--output`, `-o` | `.embeddyn/evidence/report.md` |  |
| `--run-id` |  |  |
| `--database` | `.embeddyn/database/metadata.sqlite3` |  |
| `--artifact-root` | `.embeddyn/artifacts` |  |

