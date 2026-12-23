# SolidCraft documentation: start here

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/solidcraft/docs/README.md. Do not edit here. -->
!!! info "This page belongs to SolidCraft CAD"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/README.md`](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/README.md). To change it, change it there.


SolidCraft is an open-source parametric 3-D CAD program written in Rust. You draw sketches,
constrain them, and build solids on a feature timeline. Change a dimension and the model
rebuilds. It is for people who design parts, enclosures and mechanisms, and for scripts and AI
agents that do the same work without a window.

This folder holds many pages. Most of them are notes on one feature each. This page puts the
ones a user needs in reading order.

## What it does

- **Sketches and constraints** with parameter-driven dimensions.
- **Solid features** on an editable timeline: extrude, revolve, sweep, loft, fillet, chamfer,
  shell, draft, holes, threads, patterns, mirror, split and combine.
- **Parameters and configurations** with unit-aware expressions.
- **Assemblies** with joints, motion studies, contact sets, interference and mass properties.
- **Sheet metal**, **plastic enclosure features**, **drawings** and **rendering**.
- **File exchange**: STEP, IGES, 3MF, STL, OBJ and glTF, plus URDF, SDF and MJCF for robot
  simulators.
- **Multiphysics workspace**: airflow, heat and dust in the design you are drawing, and studies
  of sound, light, vibration, X-rays, contact corrosion and ionic wind. A separate solver
  program, `cfd-solve`, does the numbers.
- **One command set** behind everything: the desktop app, the browser app, the headless
  `solidcraft-cli`, JSON scripts, the control channel and the MCP server for AI agents.

The full list is in [capabilities.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/capabilities.md) and [features.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/features.md).

## Install and start

Installers for Windows, macOS and Linux are listed in [downloads.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/downloads.md). To build
from source you need [rustup](https://rustup.rs/). The repository pins Rust 1.99.1 in
`rust-toolchain.toml`, and rustup installs it the first time you run `cargo` here. The oldest
Rust the code builds on is 1.95. You also need the usual linker and GUI development libraries
of your system.

Run these from the repository root:

```sh
cargo run --release -p solidcraft -- --sample      # the desktop app, with a sample part
cargo run --release -p solidcraft-cli -- commands  # the headless tool: lists every command
sh scripts/run-multiphysics.sh                     # builds cfd-solve, then starts the app with it
```

On Windows the last line is `scripts\run-multiphysics.bat`.

| Program | What it is |
|---|---|
| `solidcraft` | the desktop application |
| `solidcraft-cli` | the same commands without a window: scripts, measurements, pictures, MCP |
| `cfd-solve` | the solver companion for Multiphysics runs, built in `companion/cfd-solvers-rs` |

SolidCraft opens no network port unless you ask. The control channel is off by default;
`solidcraft --control PORT` opens it on `127.0.0.1` for one run.

More build options (Windows cross-build, browser build, the manual) are in
[building.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/building.md).

## Read in this order

| # | Page | What you learn |
|---|---|---|
| 1 | [Quick start](quick-start.md) | build it, open the sample, make a bracket from a script, look at a finished airflow study |
| 2 | [Getting started](book-src-guide-getting-started.md) | installing on each system, the start page, the web app, the command line |
| 3 | [A tour of the window](book-src-guide-ui-tour.md) | every area of the screen and what it is for |
| 4 | [How a design is built](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/design-approach.md) | sketch, feature, timeline, body, component: the ideas behind the tools |
| 5 | [Sketching and constraints](book-src-guide-sketching.md) | your first sketch, step by step |
| 6 | [Solid features](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/features.md) | turning the sketch into a solid part |
| 7 | [Parameters and expressions](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/parameters.md) | named dimensions that drive the model |
| 8 | [Components and joints](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/assemblies.md) | assemblies and mechanisms |
| 9 | [Import and export](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/files.md) | every file format, saving, designs in Git |
| 10 | [Multiphysics: getting started](multiphysics-site-docs-getting-started.md) | the solver companion and the workspace |
| 11 | [Multiphysics tutorials](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/multiphysics-site/docs/tutorials/index.md) | one example from an empty design to a report |

Also useful: [sheet metal](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/sheet-metal.md),
[keyboard shortcuts](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/shortcuts.md) and the
[glossary](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/reference/glossary.md).

The pages under `book/` are the user manual. `cargo xtask book` builds it with pictures and a
generated command reference (it needs `mdbook`). The pages under `multiphysics-site/` are a
MkDocs site: run `mkdocs serve` in that folder.

## The main workspaces

| Workspace | What it is for |
|---|---|
| Design | sketches, solid features, components and joints: where a part is modelled |
| Drawing | 2-D sheets with views, dimensions and tolerances; see [drawing-workspace-ui.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/drawing-workspace-ui.md) |
| Render | pictures of the design with materials and lighting; see [render-workspace.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/render-workspace.md) |
| Multiphysics | studies of the design: airflow, heat, dust, sound, light, vibration; see [multiphysics-workspace.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/multiphysics-workspace.md) |

The [tour of the window](book-src-guide-ui-tour.md) describes the screen itself.

## Reference at a glance

### Command line

`solidcraft-cli --help` prints every command with its options. The ones a user needs most:

| Command | What it does |
|---|---|
| `run SCRIPT.json --out FILE` | runs a command script and writes the result (`--out part.step`, `--save design.sc`) |
| `eval FILE` | measures a script, a design or a STEP file and prints the result as JSON |
| `snapshot FILE --out shot.png` | draws a picture of the model |
| `render FILE --out image.png` | renders a picture with materials and lighting |
| `exec [--in design.sc] COMMAND [JSON]` | runs one command |
| `commands [FILTER]` | lists the commands; `--id COMMAND` prints one with its input and output schemas |
| `script design.sc` | writes a design's history as a command script |
| `export-snapshot design.sc --out snapshot.json` | writes meshes, named faces, materials and parameters for analysis tools |
| `mcp` | starts the MCP server for AI agents |
| `gpu` | lists the graphics adapters a headless picture can use |

The source of truth is the usage text in `apps/solidcraft-cli/src/lib.rs`.

`cfd-solve` has four commands: `run CASE.json --out DIR`, `example NAME --out DIR`,
`suite DIR --out DIR` and `verify --out DIR`. Its case format is in
`companion/cfd-solvers-rs/CASE_FORMAT.md`.

### Files

| File | What it is | Page |
|---|---|---|
| `.sc` | a SolidCraft design (`.solidcraft` files from earlier releases still open) | [design-container.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/design-container.md) |
| `.json` command script | a list of commands that `solidcraft-cli run` replays | [scripts.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/scripts.md) |
| STEP | exact geometry in and out | [step-import.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/step-import.md) |
| KiCad board | a circuit board brought in as bodies | [kicad-import.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/kicad-import.md) |
| URDF, SDF, MJCF | a mechanism for a robot simulator | [urdf.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/urdf.md), [sdf.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/sdf.md), [mjcf.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/mjcf.md) |
| DXF | 2-D views and profiles | [view-dxf.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/view-dxf.md), [formats/dxf-profiles.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/formats/dxf-profiles.md) |
| exchange snapshot | JSON for analysis tools: a mesh per body with named faces | [formats/exchange-snapshot.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/formats/exchange-snapshot.md) |

### Driving it from a program

| Way | For | Page |
|---|---|---|
| command scripts | repeatable builds without a window | [scripts.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/scripts.md) |
| control channel | JSON lines to the running app on `127.0.0.1`, with a token made at each start | [control-protocol.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/control-protocol.md) |
| MCP server | AI agents | [mcp.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/mcp.md) |
| Python client | typed calls from Python | [python-api.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/python-api.md) |
| browser API | the web app, from the page's own JavaScript | [browser-api.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/browser-api.md) |
| plugins | separately distributed WebAssembly components | [plugin-runtime.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/plugin-runtime.md) |

### Environment variables

| Variable | Meaning |
|---|---|
| `SOLIDCRAFT_CFD_SOLVE` | path of `cfd-solve`; without it, a `cfd-solve` on `PATH` is used |
| `SOLIDCRAFT_CFD_TIMEOUT_S` | longest time one solver run may take, in seconds (default two hours, at most a week) |
| `SOLIDCRAFT_GPU` | `auto`, `hardware`, `software` or `cpu`: what draws headless pictures |

## When something goes wrong

- The app does not start, the window misbehaves, a design does not open:
  [Troubleshooting](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/book/src/guide/troubleshooting.md).
- A Multiphysics run does not start or fails:
  [Multiphysics troubleshooting](multiphysics-site-docs-troubleshooting.md).
- A script stops at a step: [scripts.md](https://github.com/xsession/solidcraft/blob/45470fdaaa2477389fdf9387b5fe25f912825b9c/docs/scripts.md#a-step-that-fails).

## Licence

SolidCraft is MIT OR Apache-2.0, at your option. The solver companion `cfd-solvers-rs` is MIT.
The SolidCraft name, logo and icon artwork are licensed separately in `LICENSE-BRAND`.

## Inside embeddyn

embeddyn carries SolidCraft as a submodule and shows it in the Lab's **Mechanical** workspace.
The Lab reads previews, bodies, mass, parameters and studies through `solidcraft-cli`, and its
**Open in SolidCraft** button starts the window with a control port and the solver's path set.
