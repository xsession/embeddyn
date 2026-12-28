# SolidCraft

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/solidcraft/overview.md). For the Lab tab that shows it, see
    [the tab's page](../lab/mechanical.md).

**Submodule** `externals/solidcraft` · **Lab workspace** Mechanical · **Language** Rust · **Licence** MIT or
Apache-2.0

SolidCraft is a parametric 3-D CAD program: sketches with constraints, features on a timeline, assemblies with
joints and motion studies, sheet metal, drawings, rendering and STEP/mesh exchange. embeddyn carries a fork that
adds the **Multiphysics** workspace for airflow, heat and dust in the design being drawn, and also sound,
vibration modes, light, X-ray scintillators, X-ray tube anodes and beam steering, contact corrosion and ionic wind;
it is described on its own page:
[SolidCraft Multiphysics workspace](solidcraft-multiphysics.md).

## What it is used for in embeddyn

![A sensor enclosure in the Mechanical workspace](../images/lab-mechanical.png)

| Need | How |
|---|---|
| the enclosure, brackets and mechanisms of a product | modelled in SolidCraft's Design workspace, kept in the Lab's designs folder |
| a mechanism driven by firmware | exported as **MJCF** and named as the model of a [MuJoCo plant](../reference/mujoco.md) |
| a robot in a 3-D world | exported as **URDF** or **SDF** for Webots or Gazebo |
| thermal and airflow checks of an enclosure | a study in the [Multiphysics workspace](solidcraft-multiphysics.md) |
| FEM or field solvers elsewhere | **STEP** or the **analysis snapshot** (a welded mesh per body with named faces, materials and parameters) |
| mass and inertia for a plant | read from the design by the Lab (`inspect`) |

## Building

SolidCraft needs Rust 1.95 or newer (its repository pins 1.99.1 in `rust-toolchain.toml`, which `rustup` installs by itself) and the usual native GUI libraries of the platform.

```bash
git submodule update --init externals/solidcraft
cd externals/solidcraft
cargo build --release -p solidcraft -p solidcraft-cli
cd companion/cfd-solvers-rs && cargo build --release --locked --target-dir target    # the flow solver
```

The submodule is large (about 20,000 files) and declared shallow in `.gitmodules`. A checkout elsewhere works when
`SOLIDCRAFT_HOME` names it.

| Program | What it is |
|---|---|
| `target/release/solidcraft` | the desktop application |
| `target/release/solidcraft-cli` | the headless tool the Lab uses: `run` (a command script), `exec` (one command), `eval`, `snapshot` (a preview picture), `export-snapshot`, `commands`, `mcp` |
| `companion/cfd-solvers-rs/target/release/cfd-solve` | the numerical companion for Multiphysics runs |

## How the Lab talks to it

```mermaid
flowchart LR
  Lab[Lab: Mechanical workspace<br>gui/mechanical.py] -- "run, exec, eval, snapshot" --> CLI[solidcraft-cli]
  WEB[SolidCraft in the tab<br>WebAssembly] -- "open and save<br>/api/mechanical/file" --> Lab
  Lab -- "start with --control" --> APP[SolidCraft window]
  Lab -- "JSON lines + token<br>engine.execute" --> APP
  APP -- "child process" --> CFD[cfd-solve]
```

- The tab holds the whole program, compiled for the browser from `apps/solidcraft-web` and opened with
  `?host=/api/mechanical/file`: its Open and Save work on the Lab's designs folder.
- What the side panel shows (bodies, volume, mass, parameters, studies and their runs) comes from `solidcraft-cli`.
- **Own window** starts the native window with a control port and the companion's path set. While it is open
  the Lab sends commands over the control channel: JSON, one request per line, on `127.0.0.1`, with a token made
  for each launch.
- Every action in SolidCraft is an engine command with a JSON schema; the same commands are reached by the
  toolbar, scripts, the control channel and MCP. `solidcraft-cli commands` lists them.

```python
from embeddyn.mechatronics.gui.mechanical import Mechanical

studio = Mechanical()
studio.create("bracket", "externals/solidcraft/examples/bracket.json")   # built by a command script
print(studio.inspect("bracket.sc")["total"]["mass_g"])
print(studio.export("bracket.sc", "mjcf")["file"])
print(studio.execute("bracket.sc", "multiphysics.catalog"))              # one command, headless
```

| Variable | Default |
|---|---|
| `SOLIDCRAFT_HOME` | `externals/solidcraft` of this checkout |
| `SOLIDCRAFT_APP`, `SOLIDCRAFT_CLI`, `SOLIDCRAFT_CFD_SOLVE` | the built programs in that tree, else the path |
| `EMBEDDYN_MECHANICAL_HOME` | `~/.local/share/embeddyn/mechanical` (designs and `exports/<design>/`) |

The HTTP API and the controls are in the [Lab reference](../reference/lab.md#mechanical-workspace).

## AI agents

SolidCraft speaks the Model Context Protocol over stdio (`solidcraft-cli mcp`); an agent models through the same
commands as a person, and never opens a dialog. The desktop app also has a docked agent chat with per-message undo
and approvals. See `externals/solidcraft/docs/mcp.md`.

## Its own documentation

| Topic | In the submodule |
|---|---|
| building and platforms | `docs/building.md` |
| feature tools, assemblies, sheet metal, drawings | `docs/features.md`, `docs/assembly-properties.md`, `docs/drawing-*.md` |
| exchange | `docs/step-import.md`, `docs/kicad-import.md`, `docs/mjcf.md`, `docs/urdf.md`, `docs/sdf.md` |
| scripting and control | `docs/scripts.md`, `docs/control-protocol.md`, `docs/python-api.md`, `docs/mcp.md` |
| Multiphysics | `docs/multiphysics-workspace.md` and the site in `docs/multiphysics-site/` |
