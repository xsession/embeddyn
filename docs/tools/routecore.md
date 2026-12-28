# RouteCore Offline Studio

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/route_core/user-guide.md). For the Lab tab that shows it, see
    [the tab's page](../lab/harness.md).

**Submodule** `externals/route_core` · **Lab workspace** Harness · **Language** TypeScript/JavaScript (Node server,
browser editor) · **Licence** MIT

RouteCore is an offline wiring-harness editor: connectors and devices with pin banks, wires and multi-core cables
with routing patterns and engineering colours, bundles, a 3-D product-fit view, BOM, formboard, design rules,
revisions and manufacturing exports. A project is one SQLite file, `<name>.routecore`.

![The Harness workspace with a project made from a Lab schematic](../images/lab-harness.png)

## What it does

| Area | What you get |
|---|---|
| **Components** | dynamic components with four-sided pin banks sized to fit, stable pin identities, rotation and mirroring; a Component Creator and a Cable Creator for the local libraries |
| **Wires** | pin-to-pin conductors; direct, orthogonal, dogleg, trunk and manual routing with clearance and rounded bends; solid, stripe, tracer, shield and layered appearances |
| **Views** | plan layout, schematic, a generated assembly model, and a 3-D view for product fit |
| **Drawings** | several sheets with contact and coil cross-references, terminal strips, PLC cards, structured tags, wire numbers, lists and a drawing set to print |
| **3D bench** | boards, housings and mounting plates in space with the cables between them: length, bends and plug direction; ribbon, FFC, round and single-core cables |
| **Parts** | a library of real connectors, contacts, wires and cables; new ones are read from their data sheet and confirmed by hand |
| **Checks** | design rules over derived nets, with a severity policy and waivers; findings in the Problems tab and in the exports |
| **Revisions** | immutable named revisions, non-destructive history checkout, checkpoints |
| **Imports** | wiring schedules (CSV), KiCad netlists, WireViz files and a neutral JSON netlist, checked before they commit as one change |
| **Exports** | thirty-five formats, among them wire list, termination schedule, net table, BOM, a manufacturing workbook (XLSX) and WireViz |
| **Automation** | a command line and an MCP server for scripts and agents |

The server binds to loopback only, has no telemetry, accounts or cloud API, and no runtime package dependencies.

A harness can be laid into the product, and its cables ordered by their drawing:

![Product fit: the conductors as cables in space](../images/lab/harness-fit.png)

![The Cable Creator: cores, shields and jacket of a cable](../images/lab/harness-cable-creator.png)

## Running it

RouteCore needs Node 22.5 or newer (it uses Node's built-in SQLite). Its compiled files are in the repository, so
no `npm install` is needed to run it:

```bash
node externals/route_core/apps/studio/server/main.mjs --open
node externals/route_core/apps/studio/server/main.mjs --open --project ./harness.routecore
```

To rebuild after changing its sources (the editor engine is the `references/editor-core` submodule):

```bash
cd externals/route_core
git submodule update --init references/editor-core
npm install && npm run build
```

## How embeddyn uses it

- The Lab's **Harness** workspace shows the studio in a frame (`embeddyn/mechatronics/gui/harness.py`). The Lab
  starts its server on a free port when the Lab starts; **Start** does it for a server that was stopped or not
  autostarted. The Lab sets `ROUTECORE_EMBED_ORIGINS` to its own address, so only the Lab's own page may frame it.
- **⇢ Harness from the schematic** turns the open Lab project into a RouteCore project: each part with pins
  becomes a component at the same place, input ports become west-side signal inputs, output ports east-side
  outputs, and each wire a conductor labelled with its signal. Buses and 3-D bodies are left out (a bus is a
  medium of the simulation; its cable is drawn in RouteCore).
- The netlist it was made from is kept next to the project (`<project>.netlist.json`), and an existing project is
  only replaced when you confirm.
- The **New** and **Open** project dialogs have a **Browse…** panel: the folders of the computer the studio runs on,
  from the studio's own `GET /api/fs` (it answers only its own page), with **↑**, **⌂**, the roots and an
  *only .routecore* filter.
- RouteCore's **parts store** holds real connector families (JST, Molex, TE Deutsch DT, Phoenix Contact, Würth),
  their crimp contacts and the wires and cables that fit them. The Lab's side panel adds a **Cables** tab: for
  each board connector of the project (`connectors:` in its `board.yaml`) it picks the plug, contact and wire, saved
  in `metadata.harness.connectors` of the project; **⇢ Harness from the schematic** then gives each connector a
  plug.
- One **BOM** per Lab project lives in the store: the Lab's lines (boards, chips, connectors, displays) and the
  harness's lines (components, contacts, wire by length), merged per part, with a **CSV ⤓** export.
  The Lab API is `/api/harness/parts`, `/api/harness/part`, `/api/harness/plan`, `/api/harness/bom` and
  `/api/harness/bom.csv`; see [Real connectors, cables and the
  BOM](../reference/lab.md#real-connectors-cables-and-the-bom).

![The Open dialog with its folder list](../images/tools/routecore-open-browse.png)

Without the GUI, from a Lab graph:

```python
from embeddyn.mechatronics.gui import harness
netlist = harness.netlist(graph)          # the neutral netlist RouteCore imports
```

```bash
node externals/route_core/scripts/import-netlist.mjs netlist.json --output harness.routecore
```

| Variable | Default |
|---|---|
| `ROUTECORE_STUDIO_HOME` | `externals/route_core` of this checkout |
| `ROUTECORE_NODE` | `node` from the path |
| `ROUTECORE_HOME` | `~/.local/share/embeddyn/routecore` when run by the Lab (`~/.routecore` standalone) |
| `ROUTECORE_EMBED_ORIGINS` | set by the Lab: the origins that may show the studio in a frame |

The Lab API is in the [Lab reference](../reference/lab.md#harness-workspace).

## One board, many times

`importer/cable_array.py` makes the cabling of many copies of one board from its netlist and a short description
(connector, how many, boxes, wire, role and voltage of each net):

```bash
python -m embeddyn.mechatronics.importer.cable_array board.net cabling.yaml --out cabling/
```

It writes one cable and the whole system as RouteCore projects, every wire with its labels, the box, socket and node ID
of each board, an order list, and a report that checks ratings, voltage drop and signal rise times. The description's
fields are in the head of the file.

## Command line and MCP

```text
routecore project create|summary|validate|export|diff|list …
routecore import <source> --output <file> | --into <file> | --dry-run [--format csv|kicad|wireviz|netlist]
routecore parts search [text]
routecore assembly generate <file> --name N
routecore revision create <file> --name N
```

(`node scripts/routecore.mjs …` from the submodule.) `--json` gives one JSON document; `validate --fail-on error`
makes it usable as a CI gate.

`node scripts/mcp-server.mjs [--root DIR] [--read-only]` speaks MCP over stdio, only on project files below the
root: list and summarise projects, read the model, validate, search parts, preview and commit imports, export,
generate assemblies, create revisions, waive findings.

## Its own documentation

| Topic | In the submodule |
|---|---|
| tutorial (with a video) | `docs/TUTORIAL.md`, `docs/tutorial/` |
| rules, imports, exports, CLI, MCP | `docs/AUTOMATION.md` |
| file format | `docs/FILE_FORMAT_SPECIFICATION.md` |
| what is implemented | `docs/IMPLEMENTATION_STATUS.md` |
| 3-D cable routing study | `docs/3D_CABLE_ROUTING_STUDY.md` |
