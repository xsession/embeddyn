# SolidCraft Multiphysics workspace

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/solidcraft/multiphysics-site-docs-getting-started.md). For the Lab tab that shows it, see
    [the tab's page](../lab/mechanical.md).

The Multiphysics workspace is SolidCraft's place for **airflow, heat and the things the air carries** in the
design you are drawing. It is the part of the mechanical toolchain that answers questions like *does this board
stay under its limits in this enclosure with this fan?*, *what happens when the inlet is half blocked?*, or
*where will dust settle over a year in a shed?*. Since companion 0.19 it also has studies of sound, vibration
modes, light (LED lighting, light curtains, room light leaking in, dispersion, gratings), X-rays in a CT
detector's scintillator, an X-ray tube's anode heat and beam steering, contact corrosion and ionic wind; see
[Other studies of the model](#other-studies-of-the-model). This page explains what it is, how it works, what it
solves, and how it fits into an embeddyn project.

For the CAD program as a whole see [SolidCraft](solidcraft.md); for the Lab side (designs, exports, the window)
see the [Mechanical workspace](../reference/lab.md#mechanical-workspace) and the guide
[Mechanical design and physical simulation](../guides/mechanical-multiphysics.md).

![The Multiphysics workspace with the board-in-duct example study](../images/solidcraft-mp-workspace.png)

## In one picture

```mermaid
flowchart LR
  subgraph SC[SolidCraft window or solidcraft-cli]
    D[Design .sc<br>bodies, parts, tags] --> L[Study of the model<br>link to the design]
    L -- build --> C[Case JSON<br>grid, solids, openings, heat, goals]
    C -- preflight / checklist --> R[Run]
    R --> K[Kept run<br>case + hash + files]
    K --> T[Component table<br>verdicts, plots, reports]
  end
  R -- child process --> S[cfd-solve<br>cfd-solvers-rs]
  S -- VTU, CSV, JSON --> R
  K -- result export --> PV[ParaView]
  T -- limits, margins --> E[embeddyn project<br>component models, review]
```

Three things are worth keeping apart from the start:

| Thing | What it is | Where it lives |
|---|---|---|
| **Study** | the question, the link to the design (or a template case) and its settings | inside the `.sc` design file |
| **Case** | the JSON the solver reads: grid, solids, openings, materials, goals | built from the study every time a setting or the design changes |
| **Run** | one execution of a frozen case by the companion, with its output files | in the session's history until **Keep result** stores it in the design |

Because the study keeps a *link* to the design and not a copy, there is no second model to keep in step: move a
part, and the case is built from the change the next time the study runs.

## Getting it running

You need SolidCraft and its solver companion, `cfd-solve`, built from the `companion/cfd-solvers-rs` project in
the submodule. The companion is a separate program, started once per run; it is never linked into SolidCraft and
never opens a network connection.

```bash
cd externals/solidcraft
cargo build --release -p solidcraft -p solidcraft-cli
cd companion/cfd-solvers-rs && cargo build --release --locked --target-dir target
```

or, in one step that also starts the window with the solver path set:

```bash
sh externals/solidcraft/scripts/run-multiphysics.sh
```

The Lab's **▶ Open in SolidCraft** sets `SOLIDCRAFT_CFD_SOLVE` for you when it finds the built companion. Run by
hand:

```bash
SOLIDCRAFT_CFD_SOLVE=$PWD/externals/solidcraft/companion/cfd-solvers-rs/target/release/cfd-solve \
  externals/solidcraft/target/release/solidcraft
```

| Variable | Meaning |
|---|---|
| `SOLIDCRAFT_CFD_SOLVE` | absolute path of `cfd-solve`; else `cfd-solve` on the path |
| `SOLIDCRAFT_CFD_TIMEOUT_S` | longest a run may take before SolidCraft stops it, in seconds (default two hours, up to a week) |

Without the companion you can still set up studies, check them, export their cases and read results already kept
in a design; only new runs need it. The browser build of SolidCraft prepares and checks studies but cannot start a
local program.

The companion checks itself offline: `cfd-solve verify --out DIR` runs its verification suite, and
`cfd-solve suite FOLDER --out DIR` runs every case file of a folder, each in its own process, into
`suite_report.json`.

## The workspace

Choose **Multiphysics** in the workspace menu at the top left. The layout follows CAD-embedded flow-analysis tools:

| Area | What it holds |
|---|---|
| **Ribbon**, *Flow analysis* tab | Project (Wizard, New project, Model study, Settings, Domain), Insert (Inlets & walls, Goals), Mesh (Global, Local), Solve (Run, Monitor, Stop), Results (Results, Cut plots, Surface plots, Flow paths), Tools (Check, Library), Help (Validate) |
| **Analysis tree** (left) | every study of the design; the active one opens into General settings, Calculation control, Input data, Results and Verification |
| **Graphics window** (centre) | the design with the study's domain, conditions and results drawn on it; a cue line says what to do next |
| **Property panel / feature dialogs** | the settings of the tree node you picked, with Apply and Cancel |
| **Engineering database** | the built-in material library (metals, polymers, glass, wood, other) with each property's unit, basis, conditions and source, and the design's own materials |
| **Status bar** | what the solver is doing, export progress, the last notice |

Picking a part in the tree, in the component table or in the 3-D view picks it in all three.

**Input data** lists the folders the case uses: computational domain, fluid subdomains, boundary conditions, goals
and mesh always; solid materials, fans, sources, porous media, perforated plates, rotating regions, PCBs, LEDs,
batteries, heat pipes, thermoelectric coolers, transferred boundary conditions and others once the case has
settings for them (or **Customize tree…** turns them on).

### Drafts, Apply and Undo

Each study keeps its own unapplied draft, even invalid JSON, across study and workspace switches. **Apply**
commits it (one undo step), **Cancel** throws it away. A run only ever uses the committed case: a draft is never
run. Save the `.sc` file to keep applied studies and kept runs; drafts live only in the open session.

## Two kinds of study

| | Study of the model | Template study |
|---|---|---|
| Geometry | the design's own bodies, voxelised on a grid | boxes and blocks typed in the case (grid-cell indices, not millimetres) |
| Made with | **Model study** on the ribbon, `multiphysics.model.create` | **Wizard** / **New project** from one of 56 templates, `multiphysics.study.create` |
| Changes with the design | yes, rebuilt before every run when the design changed | no |
| Use it for | a product you are drawing: an enclosure, a board in a duct, a gantry | quick what-ifs, training cases, method checks, solver families the model study does not reach |

The template catalogue has 34 design profiles and 56 templates covering 45 case types. Catalogue presence is not
the same as executable support: the workspace marks what the connected companion can run.

The rest of this page is mostly about studies of the model, the kind an embeddyn product uses.

## From design to case

A study of the model holds:

| Setting | Meaning |
|---|---|
| **Analysis** | *internal* (fluid inside the bodies: a duct, an enclosure) or *external* (fluid around them) |
| **Bodies** or **selection** | the bodies in the study: a list, every body, or a part selection worked out again at each build |
| **Margin** | external only: space around the bodies on every side |
| **Cell size** or **mesh level** | a typed size, or level 1 (coarsest) to 7; level 3 is automatic, each level about √2 finer |
| **Openings** | inlet, outlet, wall or symmetry on faces of the model; a fan curve |
| **Refinements** | finer cells around picked bodies or faces, or where a run's velocity changes most |
| **Heat** | on or off, inflow temperature, materials (conductivity, power, limit), heat on faces, thermal face conditions |
| **Goals** | flows through faces, pressures, temperatures, global maxima and means; optionally stop when settled |

### The grid

The domain is the study bodies' bounding box (grown by the margin for an external study), meshed as a
tensor-product grid of box cells: uniform, or with finer rows where refinements ask. Without a typed cell size the
grid is sized from the geometry: rays from the bodies' faces find the **narrowest gap** (to be 2 cells across) and
the **thinnest wall** (2 cells), taken as robust minima so a chamfer does not set the size of the whole study.
The solver accepts **at most 32 768 cells**; when the wish does not fit, the cells grow and the build says which
gap or wall got fewer cells than it asked for.

### Bodies in the grid

Each body is its closed triangle surface, voxelised at cell centres (a staircase). With heat on, every cell is also
measured on a lattice up to 8× finer per axis, so:

- **power and heat capacity go by solid volume**: a part's total power is exact whatever the cell sizes;
- **a mixed cell conducts like both materials**, as the mean of the series and parallel bounds along each axis;
- **a part with no cell of its own is lumped**: its power goes into the cells it lies in, and its temperature is theirs.

The **checklist** (Tools › Check, `multiphysics.parts.check`) reports for each part its cells, its fewest layers
of cells along any axis and the share of its exact volume the grid holds. It warns below 2 cells thick or more than
25 % volume error, and refuses *lost power* (a powered part with no cell) and *flow path* errors (an inlet with no
outlet behind it). It also says whether the case is **built from the design as it is now**, from a digest of
everything the build read.

**Cut cells** (flow studies without heat) keep the fluid part of every cell a surface crosses, so a wall thinner
than a cell still separates the fluid on its sides.

### Special bodies

| Body as | What the solver does | Command |
|---|---|---|
| **Porous zone** (filter, catalyst brick, fin block taken whole) | pressure falls by μ·D·u + ½·ρ·C·\|u\|·u per metre (Darcy–Forchheimer); no heat exchange inside | `multiphysics.model.set {"porous": […]}` |
| **Fan on a boundary face** | the operating point found from the fan's pressure–flow curve and the system resistance | `multiphysics.model.fan` |
| **Fan inside the domain** | a block of cells pushed along one axis towards the curve's pressure rise; reports flow and rise | `multiphysics.model.set {"internal_fans": […]}` |
| **Rotating region** (rotor, impeller, gantry) | multiple reference frames: the fluid in the region is solved in the turning frame and its walls move | `multiphysics.model.set {"rotating": […]}` |

## What the solver solves

Studies of the model run on the companion's `collocated_flow3d` solver (*cfd-solvers-rs*, currently 0.19.0 in the
submodule):

**Flow.** Incompressible Navier–Stokes by finite volumes on the box grid, velocity and pressure at cell centres,
SIMPLE/PISO pressure correction with Rhie–Chow face fluxes. **Laminar**: no turbulence model is applied in a study
of the model. **Pressure is kinematic** (p/ρ, m²/s²): multiply by about 1.2 kg/m³ for pascals in air. A study has
its own fluid (air or water at 20 °C, or any viscosity and density) and end time; the time step is chosen to keep
the Courant and diffusion numbers at or below 0.4, with up to 20 000 steps and 50 million cell-steps. With **Stop
once the goals settle** (on by default, 0.1 %) a run ends early.

**Heat.** With heat on, every solid conducts (conjugate heat transfer), with per-axis conductivity where needed (a
board's copper layers) and power spread through its volume or on a face. By default the energy equation is solved
**steady and one-way** on the settled flow. With **Natural convection** on it is solved **two-way and in time**:
Boussinesq buoyancy under gravity along −Z, parts warming at their own rate when they have density and specific
heat. Properties are constant; there is no radiation. Unlisted outer faces are adiabatic; a face condition can make
one a fixed temperature, a heat flux or a convection to the outside.

**Verdicts.** For each part with a limit the solver reports highest and mean temperature and a verdict:

| Verdict | When |
|---|---|
| **fail** | highest temperature above the limit |
| **warn** | margin (limit − highest) below 5 % of the rise the limit allows above inflow |
| **pass** | otherwise |
| **no limit** | the part has no limit |

**Dust.** After flow and heat, particles of each size class are followed through the final velocity field
(Stokes drag with Cunningham slip, gravity less buoyancy, thermophoresis, Brownian motion) until they deposit,
escape or time out. Releases from the inflow, from a box, or through the volume. The run writes
`dust_deposition.json` (per size and per solid) and `dust_deposits.csv` with each deposit's place and surface
temperature. A **climate** (a year of air temperature, dew point, breeze, dust and hours) makes one study per
condition, and `multiphysics.result.climate` adds the year up: dust per part, humid and wet hours.

### Capabilities by companion version

SolidCraft refuses a case the connected companion cannot run, by capability name, rather than silently dropping a
feature:

| Capability | Since | Adds |
|---|---|---|
| `grid_obstacles_v1` | 0.3 | grid-aligned obstacle blocks |
| `fan_curve_v1`, `porous_blocks_v1` | 0.4 | fan curves, porous zones |
| `conjugate_heat_v1` | 0.5 | powered, conducting solids; component table |
| `surface_bodies_v1`, `goals_v1`, `natural_convection_v1` | 0.6 | CAD surface bodies, goals, buoyancy |
| `domain_cases_v1` | 0.7 | domain cases and sweeps |
| `thermal_devices_v1`, `goals_v2` | 0.8 | PCBs, LEDs, batteries, heat pipes, TECs; global, point and equation goals |
| `local_mesh_v1` | 0.9 | local refinement |
| `transferred_bc_v1` | 0.10 | zoom-in studies driven by a parent run's boundary |
| `rotating_regions_v1` | 0.11 | rotating regions |
| `internal_fans_v1` | 0.12 | fans inside the domain |
| `body_face_conditions_v1` | 0.13 | conditions on faces of bodies inside the domain |
| `cut_cells_v1` | 0.14 | cut cells |
| heat on surface bodies, global flow goals, partial cells, scaled momentum solves | 0.15–0.18 | the study-of-the-model features above |
| `dust_deposition_v1` | 0.19 | dust |
| `acoustic_fdtd3d_v1` | 0.19 | sound in air around or inside the bodies |
| `optics_raytrace3d_v1` | 0.19 | ray tracing among the bodies: LED lighting, light curtains |
| `optics_room_light_v1` | 0.19 | room light leaking into a dark box |
| `optics_dispersion_v1` | 0.19 | wavelength-dependent refraction (Abbe number), spectra |
| `optics_colour_v1` | 0.19 | gratings (DVD, CD, ruled) |
| `xray_scintillator_v1` | 0.19 | X-rays in a CT detector's scintillator pixels |
| `structural_modal3d_v1` | 0.19 | resonances and frequency response of the bodies |
| `ionic_wind_v1` | 0.19 | ionic wind in an airflow study |

With the `gpu` feature the companion also has lattice-Boltzmann flow on a graphics card (local mesh, faces,
turning bodies) and GPU versions of its 2-D acoustic and 3-D Maxwell solvers.

### Beyond airflow: the companion library

The companion is a general numerical library; only part of it is reachable from studies of the model. The rest is
available through template studies, its JSON command line or as a Rust library:

| Area | Methods |
|---|---|
| FEM | scalar Poisson/reaction–diffusion/transient heat on line, tri and tet meshes; plane stress/strain with thermal strain; axial bar modes; piezoelectric bar |
| FVM | general polyhedral meshes; SIMPLE/PISO/PIMPLE; RANS (SA, k–ε, SST/DES, Reynolds stress) with prescribed velocity; ideal-gas Euler 1-D |
| Heat and radiation | solid conduction, Boussinesq, gray exchange and radiosity |
| Electromagnetics | Yee FDTD 1-D with PML and dispersive media; 3-D Maxwell; RF two-port algebra and transmission lines with Touchstone S2P |
| Acoustics | 2-D k-space solver with PML, nonlinearity, absorption, sensors, time reversal |
| Other | lattice Boltzmann D2Q9, ray optics, chemical kinetics, a small SPICE-like circuit solver, 1-D THM column |

Treat these as building blocks: they are verified against reference cases in `VERIFICATION.md` of the companion.
Acoustics, ray optics, vibration modes and antennas are now also reached from studies of the model (below); the rest are not
wired to CAD geometry.

### Other studies of the model

Since companion 0.19 these studies use the loaded design or a setup of their own. Each has its own commands and
results panel; SolidCraft's `docs/multiphysics-workspace.md` describes them in full.

| Study | Command | What it gives |
|---|---|---|
| **Acoustics** | `multiphysics.acoustics.create` | linear sound on a cubic grid around or inside the bodies; sources, up to 32 microphones, levels, spectra with resonance peaks, WAV files, sound-level maps |
| **Antennas and emission** | `multiphysics.antenna.create` | Maxwell's equations around the bodies: 1 to 8 ports, S-parameters with a Touchstone file, gain, efficiency, field strength at a distance, heat per body for a flow study; also made and run from the Lab's [RF / EMC tab](../lab/rf.md) |
| **Optics** | `multiphysics.optics.create` | rays from LEDs through mirrors, diffuse reflectors and clear bodies (Fresnel); receivers and light curtains with crosstalk, detector planes in irradiance or lux, far-field beam angles; room light leaking in, dispersion, gratings, spectrum meters, camera pictures; the absorbed light as heat for a flow study |
| **X-ray scintillator** | `multiphysics.scintillator.create` | X-rays in the crystal pixels of a CT detector and the light they make at the photodiodes; room light on the detector |
| **X-ray tube beam steering** | `multiphysics.xray_tube.create` | an electromagnet moving the focal spot on the anode, and the X-rays through the tube's opening |
| **X-ray anode heat** | `multiphysics.xray_anode.create` | focal spot, track, anode and housing temperatures over a list of exposures; the power the tube takes for how long |
| **Contact corrosion** | `multiphysics.corrosion.create` | film growth and metal loss of plated contacts over periods of air, humidity and gases; contact resistance, ISA-71.04 class |
| **Vibration** | `multiphysics.vibration.create` | resonances of the bodies with supports, mode shapes, frequency response at measuring points |
| **Strength of small parts** | `multiphysics.study.create` with the template `flat-part-tooth`, `hairspring`, `mainspring-strip`, `pivot-shaft` or `flank-contact` | stress in flat parts, springs, stepped shafts and touching flanks, from the shape and load in the case. The Lab's [Watch](../lab/watch.md#is-it-strong-enough) uses these solvers |
| **Ionic wind** | `multiphysics.model.ion_wind` | emitter wires and collectors in an airflow study: current, power, thrust, the field and the push on the air |

**Several graphics cards and servers.** `companion/cfd-grid` runs studies on several graphics cards and machines:
start its server on each machine, set `CFD_GRID_SERVERS` to their addresses and `SOLIDCRAFT_CFD_SOLVE` to the
`cfd-grid` program. Each run goes to the largest free card that suits it, or to a share of a processor; a large
airflow study is shared between the free cards of one machine.

## Running and keeping results

1. **Run** (`multiphysics.run.start`) freezes the committed case, its SHA-256 and the study revision.
2. The companion runs in a fresh private folder, with bounded output, at most two runs at once. **Monitor** shows
   the job; **Stop** cancels it.
3. On completion the output is checked against what was frozen: a late or mismatched result cannot become current.
4. **Keep result** (`multiphysics.run.keep`) stores the run in the design as evidence: its input case and hash, the
   study revision, the producer's manifest and its files. Unkept runs stay only in the session's last eight jobs.

A kept run becomes **historical** when the study changes afterwards; it keeps its own input case, so its numbers
still mean what they meant.

!!! warning "Completed, converged, validated"
    These are three different claims. A run that completes has solved the equations on the grid it was given.
    Goal histories say whether it settled. Whether laminar flow, one-way heat and the grid's resolution describe
    your product is yours to establish, for example with a mesh study (`multiphysics.model.mesh_study` makes two
    coarser copies; `multiphysics.result.convergence` gives each part's grid convergence index over the three).

## Reading results

| Tool | What it shows |
|---|---|
| **Component table** | per part: power, mean and highest temperature, limit, margin, verdict, and its setup (tags, conductivity, power in the body and on faces); also as CSV |
| **Colour by verdict / power / material / tag** | the model coloured part by part, with a legend |
| **Find** | 1–16 rules over setup and results (*highest > 80 °C and tag = power*), optionally selecting the parts |
| **Cut and surface plots** | a plane through one layer of cells, typed or anchored to the hottest cell or the picked part; plots on the model's faces |
| **Colour scales** | Viridis, Turbo, cool–warm, thermal, grayscale; smooth or banded; data, locked, 2–98 % or symmetric range |
| **Goals** | goal histories with convergence verdicts and the early-stop step |
| **Probe, min/max, line, integral, difference** | read-only queries on a run's fields; difference only between runs on identical meshes |
| **Heat bottleneck field** | B = k·\|∇T\|², large where a lot of heat crosses a short stretch of poor conductor: *why* a part is hot |
| **Compare** | two runs part by part: temperatures, change, verdicts |
| **Batch report** | `report.csv`, `report.html` (no scripts, nothing fetched) and a picture per run |
| **Export** | a run's original VTU/PVD/CSV/JSON files and its case into a new folder, with a short ParaView guide |

![Parts coloured by their verdict from a run at 0.5 m/s](../images/solidcraft-mp-verdict.png)

Isosurfaces, flow trajectories and particle studies are available as result queries; for anything richer, use the
ParaView export. SolidCraft never fabricates a field it did not receive.

## Commands and scripting

Every button is an engine command with a JSON schema for its input and output, so a study can be built and run
from a script, from the Lab, or by an agent over MCP. `solidcraft-cli commands` lists them all. The main groups:

| Group | Examples |
|---|---|
| Studies of the model | `multiphysics.model.create`, `.set`, `.condition`, `.fan`, `.heat`, `.material`, `.heat_source`, `.thermal_face`, `.goal`, `.refine`, `.adapt`, `.leave_out_small`, `.build`, `.status`, `.mesh_study`, `.leak`, `.surroundings`, `.dust`, `.climate`, `.climate_studies` |
| Parts | `multiphysics.parts.list`, `.tag`, `.group` (by reference designator), `.selection`, `.similar`, `.find`, `.ghost`, `.colour`, `.check`, `.table`; modules (`multiphysics.module.*`) to give every copy of a component the same setup |
| Runs and results | `multiphysics.preflight`, `multiphysics.run.start` / `.status` / `.cancel` / `.keep`, `multiphysics.result.query` / `.inspect` / `.convergence` / `.compare` / `.report` / `.export`, `multiphysics.case.export` |
| Studies in general | `multiphysics.catalog`, `multiphysics.study.list` / `.create` / `.update` / `.clone` / `.remove` / `.compare` / `.sweep`, `multiphysics.wizard.enclosure` |

### From the Lab, in Python

```python
from embeddyn.mechatronics.gui.mechanical import Mechanical

studio = Mechanical()

# headless, on a saved design: nothing is written back
print(studio.execute("enclosure.sc", "multiphysics.study.list"))
print(studio.execute("enclosure.sc", "multiphysics.parts.table", {"id": "…", "csv": True}))

# with the window open (▶ Open in SolidCraft), over the control channel
studio.open("enclosure.sc")
studio.request("engine.execute", {"command": "multiphysics.parts.group", "params": {}})
studio.request("engine.execute", {"command": "multiphysics.run.start", "params": {"id": "…"}})
```

Over HTTP the same goes through `POST /api/mechanical/request` with `{method, params}`.

### Over the control channel directly

```bash
SOLIDCRAFT_CFD_SOLVE=/path/to/cfd-solve solidcraft --control 7979
```

SolidCraft then listens on `127.0.0.1:7979` for JSON, one request per line; the first request carries the launch
token from `~/.local/share/solidcraft/control/7979.token`:

```json
{"id": 1, "method": "engine.execute", "token": "…",
 "params": {"command": "multiphysics.model.create",
            "params": {"name": "Board in duct", "analysis": "internal", "cell_mm": 4.0}}}
```

## Using it in an embeddyn project

A typical loop for an electronics product:

1. **Draw or import** the enclosure and the board. A KiCad board comes in through SolidCraft's KiCad import (leave
   copper and silkscreen out); a STEP assembly through **Add file…** in the Lab.
2. **Group the parts** by reference designator (`multiphysics.parts.group`) so U, Q, R, C and J parts carry tags.
3. **Create a study of the model**, put the inlet and outlet (or a fan curve) on faces, turn heat on, give the
   powered parts their dissipation and limit. Take the dissipation from the Lab: ngspice operating points or the
   electrical model of the drive stage give realistic watts per part.
4. **Check**, then **Run** and **Keep result**. Read the component table; use **Find** for parts over a limit.
5. **Sweep** what matters (`multiphysics.study.sweep`: inlet speed, fan curve, ambient) and compare runs.
6. **Feed it back**: take each part's temperature or margin into the project's component parameters (for example
   a MOSFET's R<sub>DS(on)</sub> at temperature for a [tolerance](../reference/tolerance.md) run), and record the
   verdicts in the review. Today this step is by hand; see below.

The mechanical exports stay what they were: **MJCF** for a MuJoCo plant driven by firmware, **URDF/SDF** for
Webots or Gazebo, **STEP** and the **analysis snapshot** for an external FEM or field solver.

## Limits to know before trusting a number

- **Laminar flow only** in studies of the model. Small fans in small ducts are often laminar or transitional;
  fast flow over large boards is not.
- **No radiation**, constant properties. Hot parts in still air read high.
- **Staircase bodies.** Thin walls, slanted faces and small gaps are only as good as the cells are small.
- **Small cases**: at most 32 768 cells, bounded output per run, 64 MiB per project. The tutorial example's 4 mm
  cells illustrate the workflow; they are not a converged answer for that board.
- **Cut cells** do not yet combine with heat, porous media, fans, rotating regions or transferred conditions.
- **One boundary fan per study**; heat with inlets or outlets on faces inside the domain is not available.
- **Not connected to the Lab's run loop yet**: a Lab project does not name a study, studies are started in
  SolidCraft (or by command), and temperatures do not flow into a co-simulation automatically.

## Learning more

SolidCraft ships a documentation site for the workspace in
`externals/solidcraft/docs/multiphysics-site` (build it with `mkdocs serve` in that folder). Its tutorials follow
one example from an empty design to a report:

| # | Tutorial | Learn |
|---|---|---|
| 1 | Board in a duct | a study of the model: openings, heat, materials, limits, leaving out tiny parts, running |
| 2 | Reading the results | component table, colour by verdict, Find, ghosting |
| 3 | Cut and surface plots | plots on the model, anchored planes, colour scales |
| 4 | Comparing runs | a second inlet speed, batch report, mesh study |
| 5 | Imported assemblies | tags from reference designators, similar parts, selections, modules |
| 6 | Scripting a study | the same study by commands, from a script or an agent |
| 7 | Climate, humidity and dust | a KiCad board in its printed case through a year of weather |
| 8 | A turning rotor | a scanner-sized gantry at 60 rpm with fans, a cooler as a porous block, still vs turning |

![The gantry tutorial: still against turning at 60 rpm](../images/solidcraft-mp-gantry.png)

The engineering reference for the workspace is `externals/solidcraft/docs/multiphysics-workspace.md`; the solver's
own notes and verification are in `companion/cfd-solvers-rs/README.md` and `VERIFICATION.md`.
