# System workbench: one model, one API, one run

**Status:** design proposal (2026-12-19). Nothing here is built yet; the [migration plan](#migration-plan) says in which
order it can be, each step shippable on its own.

embeddyn already has most of the parts needed to design and test a large machine — a CT scanner with a rotating
gantry, a patient table, collimators, a detector made of hundreds of acquisition boards, an operator console and a
reconstruction PC. What it lacks is the thread through them: every tool keeps its own idea of what a board is, every
service speaks its own API, and a "system" is one flat file. This page proposes the layer that ties them together.

## What goes wrong today

Found by reading the code (paths are in the [inventory](#appendix-where-things-are-today)):

| Area | Today | Cost for a large system |
|---|---|---|
| Design files | Lab project YAML, `board.yaml`, `uartnet.yaml`, FPGA design JSON, `.zpinproj`, `.routecore`, `.sc`, plus the legacy VSD graph | The same board, net or bus is written down several times, in different words |
| Structure | One flat YAML; no include, no subsystem, no repetition | `examples/mechatronics/ct-scanner/ct-scanner.yaml` is 1598 generated lines; its detector rings are separate files run as separate processes that "do not exchange data" |
| Identity | A board is `lp_mspm0c1104` (devboards), `devboard_<id>` (Lab part), `stm32l476_lqfp64` (pin configurator), `atmega328p` (mcu_emu), a Zephyr name and a Renode `.repl` name | `pins.py` guesses matches with regular expressions; renames break links silently |
| Tools | Pins, Harness, HDL, Mechanical, UI, States, Debug probe each keep their own store; hand-over is one-way (a netlist export, a URL parameter, a module-global variable for the FPGA design) | A pin moved in the pin configurator does not reach the emulation until `bindings-from-pinplan` is run by hand |
| Buses | CAN members in `instances.*.options.can`, the same nodes and PDOs again in `metadata.analyzer.canopen` | Two places to keep in step for every node |
| Catalogs | At least six: `catalog.py`, `library/` (SQLite), `local/store.py` (SQLite), Lab parts, builder parts, devboards and the JSON part lists | A part added in one is missing in the others |
| Runs | Lab runs (`gui/runs.py`: every run with project, file hashes, versions and signals; two can be compared), Studio emulation sessions (SQLite), runs of `embeddyn mechatronics run`; telemetry stored twice | The Lab has a history; the emulation sessions and the command line keep their own |
| APIs | Lab: RPC-style POST, `{"error"}`; Studio: REST, `{"detail"}` with 422; pin configurator: Flask, mixed naming; CHSM: its own | Every client and agent learns four conventions |
| Hardware in the loop | `hil/` has a protocol and a mock; nothing drives real hardware from a run | A subsystem cannot be swapped from emulated to real |

## Goals

For a CT-scanner-sized system:

1. **One source of truth** that several engineers edit at once without stepping on each other: the gantry team, the
   detector team and the console team each own a subsystem file.
2. **Hierarchy and repetition**: "a detector ring is 32 copies of this module on one UART line" is one line, not 32 blocks.
3. **Every tool edits its slice of the same element.** Opening the gantry drive MCU in Pins, Harness, Debug probe or
   States opens the same object, by the same name.
4. **Fidelity per element**: the X-ray generator starts as a behaviour model, the rotor drive as emulated firmware,
   and later as a real board on the bench — same ports, same scenario, one switch.
5. **One run**: the whole machine, or any subsystem, under one clock, spread over several processes or machines when
   it is large.
6. **Scenarios with evidence**: "helical scan, 10 s, table moves 120 mm, no CAN error frame, every detector module
   answers within 2 ms" passes or fails, and the report links to the requirement it proves.
7. **One API** — the same operations from the Lab, the CLI and an agent (MCP), with one error shape.

Not goals: a full SysML tool, replacing the tools' own editors, or a database server. Files in git stay the source of
truth.

## The three layers

```mermaid
flowchart TB
  subgraph Model["System model (files in git)"]
    SYS["system.yaml<br/>(root, subsystems, buses, scenarios)"]
    SUB["subsystems/*.yaml<br/>(blocks with ports)"]
    FAC["facets/…<br/>(pins, clocks+memory, harness,<br/>mechanical, HDL, UI, statechart, CANopen OD)"]
    REG["identity registry<br/>(canonical ids + aliases)"]
  end
  subgraph Services["Service layer (one gateway in the Lab)"]
    API["/api/v1 — resources, problem+json errors"]
    EVT["event bus — model-changed, run events"]
    TOOLS["tool adapters (manifest per tool):<br/>Pins · System config · Harness · Mechanical ·<br/>HDL · UI · States · Debug probe · FPGA loader"]
  end
  subgraph Runs["Run and test layer"]
    ORCH["orchestrator over partitions<br/>(one clock, cluster placement)"]
    ADP["adapters: python, FMU, Renode, ngspice,<br/>Webots, FPGA, replay, HIL"]
    SCN["scenarios → verdicts → evidence report"]
    STORE["one run store (telemetry, pcap, logs, config hash)"]
  end
  SYS --> SUB --> FAC
  REG -.names.- SUB
  Model <--> API
  API <--> TOOLS
  API --> EVT --> TOOLS
  API --> ORCH --> ADP
  SCN --> ORCH --> STORE
```

### 1. The system model

**Blocks and ports.** A *block* is a reusable piece of the machine with typed ports: signals, bus attachments,
power, mechanical couplings. A block contains elements (boards, parts, behaviour models, other blocks). A system is a
block tree.

```yaml
# system.yaml
system: ct-demo
schema_version: 3
clock: {macro_step: 1ms}
use:                                   # a subsystem per team, each its own file
  gantry:    subsystems/gantry.yaml
  table:     subsystems/table.yaml
  detector:  subsystems/detector.yaml
  console:   subsystems/console.yaml
buses:
  motion-can:   {type: canopen, bitrate: 1M, od: facets/canopen/motion.json}
  console-eth:  {type: ethernet}
connect:
  - [gantry.can, motion-can]
  - [table.can, motion-can]
  - [detector.host_link, console.das_link]
scenarios: scenarios/*.yaml
```

```yaml
# subsystems/detector.yaml
block: detector
ports:
  host_link: {type: uart, baud: 3M}
contains:
  ring:
    repeat: 4                          # 4 rings …
    block:
      contains:
        module:
          repeat: 32                   # … of 32 modules on one multi-drop line
          board: lp_mspm0c1104
          firmware: firmware/mspm0c1104-uartnet
          fidelity: emulated           # behaviour | emulated | hardware
      bus: {type: uart-multidrop, master: module[0]}
```

The loader flattens this into today's `MechatronicProject` (`instances`, `couplings`, topics), so the orchestrator
and every adapter keep working unchanged at first. A flat schema-2 file is still a valid system with one level.

**Canonical identity.** Every element has a path id (`detector.ring[2].module[17]`); every catalog thing has one
canonical id (`board:nucleo_l476rg`, `chip:stm32l476rg`, `package:stm32l476rg/lqfp64`). One registry file maps
aliases to it — Zephyr board name, Renode `.repl`, pin-configurator package, mcu_emu profile, devboards id — and
replaces the regular expressions in `pins.py`. Renaming changes an alias, not every reference.

**Facets.** What a tool knows about an element is a *facet*, stored as a sidecar file next to the model and referenced
from it: `pins` (the `.zpinproj` content), `system` (clock tree, memory map, RAM functions), `canopen` (object
dictionary, PDOs), `harness`, `mechanical`, `hdl`, `ui`, `statechart`. Rule: **a fact lives in one facet; everything
else derives from it.** Examples:

- Renode pin bindings are derived from the `pins` facet (today: a manual `bindings-from-pinplan` step).
- The CAN analyzer's node and PDO list is derived from the bus and its `canopen` facet (today: written twice).
- The harness netlist is derived from `connect:` and the `pins` facets (today: a one-way export).

### 2. The service layer

**One gateway, resource-style.** The Lab server exposes `/api/v1/…` over the model and runs:

| Resource | Operations |
|---|---|
| `/systems/{id}` | open, validate, flatten (shows the generated project), save |
| `/elements/{path}` | read, add, move, set fidelity |
| `/elements/{path}/facets/{facet}` | read, write (with revision), open in its tool |
| `/catalog/{kind}/{id}` | search, resolve alias, import (datasheet, KiCad, CubeMX, photo) |
| `/runs`, `/runs/{id}` | start (system or subtree, scenario), stop, status, artifacts |
| `/runs/{id}/events` | live stream (signals, bus frames, verdicts) |
| `/jobs/{id}` | long tasks (builds, datasheet parsing, sweeps) |

Errors are always `application/problem+json` (`type`, `title`, `detail`, `instance`, plus `errors[]` for
validation). Writes carry the revision they were based on; a stale write is a 409 with the current revision, as the
artifacts and OpenOCD Studio write-back already do.

**Event bus.** Every change is an event: `model.changed {path, facet, revision}`, `run.started`, `run.verdict`, … sent
over the existing server-sent-events channel. The framed tools subscribe, so the pin configurator reloads when
someone else changes the same element, and the Lab redraws when a tool saves.

**Tool manifest.** Each embedded tool gets a small manifest instead of hand-written glue:

```yaml
tool: pin-configurator
facets: [pins, system]
launch: {cmd: [python, run.py, --port, "{port}"], health: /api/boards, start_timeout: 120s}
open: "/?element={path}&facet={facet}&api={gateway}"
sync: {read: GET {gateway}/elements/{path}/facets/pins, write: PUT …}
```

Tools that cannot call the gateway yet get a file adapter: the facet file is written where the tool expects it
and read back when the tool saves. That covers RouteCore and SolidCraft without changing them.

**One operation table, three front-ends.** The CLI (`embeddyn system …`) and the MCP server (`mcu-emu` grows into
`embeddyn`) are generated from the same operation list as the HTTP routes, so an agent can do exactly what an
engineer can.

### 3. The run and test layer

**One run model.** Lab sessions, Studio emulation sessions and stored runs merge into one persistent run: id,
config hash of the flattened system, partition plan, telemetry, pcap, logs, verdicts. Telemetry has one writer.

**Partitions.** A large system runs as partitions that share the macro clock. A subsystem becomes a partition, placed
locally or on a cluster node (the gRPC `StepMany` service already exists). Detector rings, which today run as
separate `uartnet` processes outside the orchestrator, become partitions whose `host_link` port is coupled to the
console — so the two sides of the CT example finally exchange data. Inside a partition, Renode keeps its own quantum.

**Fidelity switch.** `fidelity: hardware` selects a HIL adapter that implements the same `SimulatorAdapter`
interface:

- it flashes and resets the board through OpenOCD (never through a vendor GUI);
- it bridges its ports to the run: CAN through a USB-CAN adapter, UART through a serial port, GPIO through a probe;
- it needs the real-time scheduler and enforces the existing `hil/safety.py` policy.

**Scenarios.** A scenario is a timeline of stimuli and expectations against element paths:

```yaml
scenario: helical-scan-10s
requires: [REQ-MOT-012, REQ-DET-004]
duration: 10s
steps:
  - at: 0s,   do: {bus: motion-can, nmt: start-all}
  - at: 0.5s, do: {set: table.target_mm, value: 120}
  - at: 1s,   do: {set: gantry.rotor.speed_rpm, value: 60}
expect:
  - during: 1s..10s, that: "gantry.rotor.speed_rpm within 60 ± 1"
  - always: "motion-can.error_frames == 0"
  - always: "detector.ring[*].module[*].reply_latency < 2ms"
faults:
  - at: 6s, inject: {element: detector.ring[1].module[5], fault: no-reply, for: 50ms}
    expect: "console.das.missing_frames <= 1"
```

It compiles onto what exists — `verification:` scenarios, `faults:`, `metrics:` — and writes its verdicts to the run.
The digital-twin traceability code turns `requires:` plus verdicts into the evidence report. A scenario matrix
becomes distributed jobs.

## The CT example, end to end

1. The system lead writes `system.yaml` with four `use:` lines and two buses. Each team owns one subsystem file.
2. The detector team describes a module once and repeats it 4×32. Opening `detector.ring[0].module[0]` in Pins edits
   the module's `pins` facet; all 128 modules use it. `module[0]` can override it.
3. The gantry team picks the rotor-drive MCU. The registry resolves its board, package, Renode platform and debug
   target, so Pins, System config, Debug probe and the emulation all open the same chip without a matching step.
4. The CANopen object dictionary lives once in `facets/canopen/motion.json`. Drives, analyzer decoding and the
   generated CANopenNode files all read it.
5. `embeddyn system run ct-demo --scenario helical-scan-10s` flattens the tree. It places the detector rings as
   partitions on two cluster nodes, runs the motion CAN segment locally, streams events to the Lab, and ends with a
   verdict per expectation and an evidence report.
6. When the first real rotor-drive board arrives, `gantry.rotor.drive` switches to `fidelity: hardware`. The same
   scenario now runs with a real motor controller on the bench CAN bus and emulated everything else.

## Migration plan

Each step ships on its own and keeps today's files working.

| Step | What | Visible result |
|---|---|---|
| P0 Foundation | Identity registry with aliases (replaces the `pins.py` heuristics); one `problem+json` helper used by the Lab and Studio routes; manifests for the existing framed tools | Pins opens the right package for any board; one error shape |
| P1 Hierarchy | `system.yaml` with `use:`, `repeat:`, `connect:`, compiled to today's flat project; a tree view in Design | `ct-scanner.yaml` shrinks from 1598 generated lines to a few dozen hand-written ones; `generate.py` goes away |
| P2 Facets and events | `pins` facet first (bindings derived automatically), then `canopen` (analyzer derived), then harness; event bus to the framed tools | No more manual `bindings-from-pinplan`; tools refresh each other |
| P3 One run, partitions | Merge the run and telemetry stores; subsystems as partitions with cluster placement; uartnet rings inside the orchestrator | The CT detector and motion sides run under one clock and exchange data |
| P4 Scenarios and HIL | Scenario files with verdicts and evidence; HIL adapter, CAN first | "Helical scan" passes or fails, with a report; one real board in the loop |
| P5 Consolidation | One parts database (other catalogs become importers into it); one Studio API implementation instead of FastAPI plus the stdlib port; rename the second `library` CLI (`mechatronics library` → `libraries`) | Fewer places to look, nothing duplicated |

P0 and P1 touch only the loader, the Pins wrapper and the error helpers, so they are the cheapest to start with
and unblock everything after them.

### Status: P0 and P1 are built

**P0.**

- *Part registry*, `embeddyn/mechatronics/identity.py`. `key()` normalises names (`STM32-L476RG` gives
  `stm32l476rg`). `canonical()` follows aliases: a dev board id gives its MCU, and `rpi_pico` gives `rp2040`.
  `parse()` reads the family, base part and STM32 pin count. `rank()` orders a tool's items (the pin configurator's
  packages) best first. `add_alias()` lets a private library name its boards.
- The Pins workspace (`pins.board_matches`) and the SMD marking decoder now use the registry. They share one STM32
  pin-letter table; before this there were two that did not agree. `POST /api/pins/match` also takes `mcus` (part
  names or board ids).
- *Problem details*, `embeddyn/problems.py`. Every Lab error, the Lab's `/api/studio/` errors and the FastAPI
  Studio's errors (HTTP and validation) answer `application/problem+json`:
  `{type, title, status, detail, error, instance}`. `error` repeats `detail` so older pages keep working.
- *Tool manifests*, `embeddyn/mechatronics/gui/tools.py`. There is one manifest per framed tool (`pins`, `hdl`,
  `harness`, `uidesign`, `probe`, `loader`), giving its workspace, facets, launch, health path, start timeout and
  Lab endpoints. `GET /api/v1/tools` lists them with live status, and `GET /api/v1/tools/<id>` returns one. A test
  keeps each `start_timeout` equal to its class's `start()` default.

**P1.**

- *System files*, `embeddyn/mechatronics/system.py`. A document with a `system:` key is compiled to a flat schema-2
  project by `MechatronicProject.load` and by the Lab's Open. Blocks are files with a `block:` key, or written
  inline under `contains: {x: {block: {…}}}`. A block has `params`, `ports`, `signals`, `instances`, `couplings`,
  `metrics` and nested `use:`/`contains:`/`connect:`.
- *Names.* The local names of signals and topics get the element path as a dotted prefix (`rotation.can.tx`), and a
  name starting with `/` is global. Instance names stay flat, joined with `_` (`rotation_master`), because Renode and
  the GUI need flat names. Each instance's element path is kept in `metadata.system`.
- *`repeat:`* takes a count or `{count, var, start}` and works on elements and on single instances.
  `${expression}` is evaluated by a small safe evaluator (arithmetic, comparisons, `range`/`list`/`len`/`min`/`max`/…).
  A whole-string `${…}` keeps its type, and `${k:03d}` formats.
- *`connect:`* merges ports into one name: a global name if the group has one, else the shortest.
- *Errors* name the file and the element. These are refused: unknown params, missing ports or elements, instance
  name collisions, a block containing itself, and expressions outside the safe set.
- *CT example.* `examples/mechatronics/ct-scanner/ct-scanner.yaml` is now 41 hand-written lines over
  `blocks/axis.yaml` (82 lines), down from 1598 generated lines. A test checks it compiles to exactly what
  `generate.project()` produced, with only the names made hierarchical (`rotation.can` instead of `rotation_can`).
  `generate.py` stays: it now writes other sizes as system files for `stress.py`. A one-second run brings every
  segment to `sensors + 1` operational nodes, as before.
- *Lab.* The project panel in Design shows the block tree (element, block, part count), and a click on an instance
  selects its part. Save refuses to overwrite a system file with its flat form. Save as writes a flat copy that
  records `metadata.compiled_from`.

### Large machines in the Lab

- *Systems from parts*, `embeddyn/mechatronics/gui/systemparts.py`: members, counts, wiring by patterns, systems in systems; made in
  Add component › System and with `embeddyn mechatronics machine`. Mechanisms: `embeddyn/mechatronics/mechanism.py`.
- *One tree*, `clusters.js` (`treeOf`) and `systemparts.tree`: groups with a `path`, and the blocks of a system file. `systree.js` holds the
  chosen subsystem (`state.scope`). The schematic, 3-D view, instruments, design rule check, LED chains, signals, metrics and runs keep to it. A kept run has the tree it had (`runs.whereabouts`).
- *Firmware as a member*: a dev board or an emulation is a member like any part (`systemparts.runs_firmware`); a system names the `step` its
  firmware needs, and several Renodes step in parallel. `machines.firmware_arm` has two STM32 joints and one modelled joint behind the same pins.
  Wires between CAN controllers or serial ports are `links`: each connected set becomes one topic, `can.<machine>` or `serial.<machine>_2`.
- *Not on the tree yet:* Analyzer, Monitor (its sessions are emulations, not project runs); Pins, Harness, HDL,
  Control, States, Mechanical and RF, which work on files of their own (facets, P2); one run over several computers by subsystem (P3).

**Not built yet** (from the sketches above):

- `board:`/`fidelity:` elements and `buses:` in system files. The detector rings are still uartnet files; that is
  P3.
- Canonical id strings such as `board:…` or `package:…`. The registry works on normalised names and aliases.
- Facet sidecars, the event bus and `/api/v1` beyond `tools` (P2 onwards).

## Decisions

- **Files stay the source of truth.** The gateway reads and writes files; there is no database to back up or merge.
  Run history is the only store that is not a design file.
- **Tools keep their UIs.** They gain a manifest and, where possible, a facet API. Nothing is rewritten for the sake
  of it.
- **Flatten, don't rewrite the engine.** The hierarchy compiles to today's project model, so every adapter, the
  scheduler, faults and metrics keep working. Partitions are the only new runtime concept.
- **Localhost by default.** Cluster nodes and HIL benches are opt-in, with the existing token and same-origin rules.

## Open questions

- How many emulated MCUs must run faster than real time, and on how many machines? This decides partition sizes.
- Which buses come after CAN and multi-drop UART: EtherCAT, Ethernet, LVDS links to the detector?
- Which subsystem goes to hardware-in-the-loop first? This decides which bridge the HIL adapter starts with.

## Appendix: where things are today

| Thing | Path |
|---|---|
| Project model, schema 1/2 | `embeddyn/mechatronics/model.py` (`MechatronicProject`) |
| Lab graph ↔ YAML | `embeddyn/mechatronics/gui/document.py` (`graph_from_raw`, `raw_from_graph`) |
| Board files | `embeddyn/mechatronics/boardkit/spec.py`, `devboards.py`, `libraries.py` |
| UART multi-drop networks | `embeddyn/mechatronics/uartnet.py` |
| Orchestrator, schedulers | `embeddyn/mechatronics/orchestrator.py`, `runtime/scheduler.py` |
| Adapters, backend choice | `embeddyn/mechatronics/adapters/`, `factory.py` |
| Cluster (gRPC) | `embeddyn/mechatronics/cluster/` |
| Distributed jobs | `embeddyn/mechatronics/distributed/` |
| Verification, faults, metrics | `verification.py`, `faults.py`, `metrics.py`, `digital_twin/` |
| HIL | `embeddyn/mechatronics/hil/` (protocol, mock, safety policy) |
| Lab server and tool wrappers | `embeddyn/mechatronics/gui/server.py`, `pins.py`, `harness.py`, `hdl.py`, `uidesign.py`, `programmers.py`, `mechanical.py`, `studio.py` |
| Studio (FastAPI) | `embeddyn/local/` |
| MCP server | `embeddyn/agents/mcu_emu/` |
| CT load-test example | `examples/mechatronics/ct-scanner/` |
