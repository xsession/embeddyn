# RouteCore user guide

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/route_core/docs/USER_GUIDE.md. Do not edit here. -->
!!! info "This page belongs to RouteCore harness studio"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/USER_GUIDE.md`](https://github.com/xsession/route_core/blob/4ac0f8ff4001c84e53c0a3c8edd5204bb6e1cae9/docs/USER_GUIDE.md). To change it, change it there.


RouteCore Offline Studio is an editor for wiring harnesses. You draw connectors and devices, join their pins with
wires and cables, check the design against rules, and export the documents a workshop needs. It is for people who
design the cabling of a machine, a vehicle, a test bench or a control cabinet. It runs on your own computer, in the
browser, with no account and no network.

What it gives you:

- components with pins on four sides, and a creator for your own components and multi-core cables;
- wires drawn from pin to pin, routed around components, with colours and patterns;
- several sheets, with relays, contacts, terminal strips and PLC cards for electrical drawings;
- two 3D views: **Product fit** (cables in a product) and **Bench** (cables at their real length);
- design rules with waivers, a bill of materials, a formboard, revisions and an undo history;
- four import formats and thirty-five export formats;
- a command line tool and an MCP server for scripts and agents.

This page tells you how to start it and what every part of the window is for. For a guided first job, read the
[tutorial](tutorial.md). When something fails, read [Troubleshooting](troubleshooting.md).

## 1. Install and start

You need **Node.js 22.5 or newer**. RouteCore uses the SQLite that is built into Node. The compiled program is in
the repository, so there is nothing to install with `npm`.

Get the code with its editor engine:

```bash
git clone --recurse-submodules <routecore-repository-url>
cd <the folder that was made>
```

Start it:

```bash
node apps/studio/server/main.mjs --open
```

`npm start` runs the same command. The terminal prints three lines. The first one holds the address:

```text
RouteCore Offline Studio http://127.0.0.1:<port>/
Project: <path of the open project file>
Runtime network policy: loopback only; no cloud services or remote assets.
```

`--open` opens that address in your default browser. Stop the studio with `Ctrl+C` in the terminal.

!!! note "The port changes"
    Without `--port` the system picks a free port at every start, so the address is different each time.
    Give a port to keep the address: `node apps/studio/server/main.mjs --open --port 4173`.

### Start options

| Option | Meaning |
|---|---|
| `--open` | open the studio in the default browser |
| `--port N` | listen on port `N`; without it a free port is chosen |
| `--host H` | `127.0.0.1` (default) or `::1`; any other address is refused |
| `--project FILE` | open this project file; it must exist |
| `--help`, `-h` | print the usage line |

### The launchers

`run.sh` (Linux, macOS) and `run.cmd` (Windows) check the Node version and start the studio with `--open`. They
keep settings and libraries in a `data` folder beside the launcher, so a copied folder is a portable installation.
Extra options are passed on: `./run.sh --port 4173`. See [START_HERE.md](https://github.com/xsession/route_core/blob/4ac0f8ff4001c84e53c0a3c8edd5204bb6e1cae9/START_HERE.md).

### Where your data is

| What | Where |
|---|---|
| settings, recent projects, component and cable libraries, parts store | `application.sqlite` in the home folder |
| projects made without a path | the `projects` folder in the home folder |
| the home folder | `~/.routecore`, or `data` beside the launcher, or the folder named by `ROUTECORE_HOME` |

A project is one file with the extension `.routecore`. Older `.ohcad` files open too. Copy the file to move or
back up a project.

### Which project opens

1. The file given with `--project`.
2. Otherwise the most recent project that still exists.
3. Otherwise the demonstration harness. It is created at the first start as
   `projects/routecore-demonstration.routecore` in the home folder.

## 2. The window

![The studio with the demonstration harness](assets/docs-tutorial-images-01-demo.png)

From top to bottom: the menu bar, the command bar, the tabs of the open models, then three columns (left dock,
drawing, right dock) with a panel under the drawing, and the status bar.

### Menu bar

| Menu | What is in it |
|---|---|
| **File** | New project…, Open project…, Checkpoint, Project properties…, Create revision…, Revision history…, Import editor JSON…, Import wiring data…, Export… |
| **Edit** | Undo, Redo, Duplicate component, Rotate clockwise, Delete selection |
| **View** | Fit drawing, Center selection, Reset zoom, show or hide the grid, snapping, the bottom panel, light or dark theme |
| **Insert** | Library component, New component definition…, Terminal strip…, PLC card…, Relay with contacts…, Contact of a device…, Interruption point…, New sheet…, Annotation label, Cable definition…, BOM assignment… |
| **Route** | Draw wire, Reconnect endpoint…, Auto-route selected, Auto-route complete view, and the routing patterns |
| **Tools** | Generate assembly…, Formboard…, Where used…, Tools & fixtures…, Part configurations…, Database integrity…, Application settings… |
| **Help** | Keyboard shortcuts, About RouteCore |

Beside the menus are four buttons for the four work surfaces:

| Surface | What it is for |
|---|---|
| **Project Builder** | the plan: the harness as you design it |
| **Assembly Builder** | an assembly made from the plan, for manufacturing; it offers to generate the first one |
| **Component Creator** | make a reusable component with its pin table |
| **Cable Creator** | make a reusable multi-core cable |

At the right end, the save indicator shows **Saved locally**, **Saving locally…**, **Unsaved local changes** or
**Save failed**. The studio saves by itself a moment after each change. **Offline** reminds you that no remote
service is used.

### Command bar

| Button | Does |
|---|---|
| **New**, **Open** | make or open a project |
| **Checkpoint** | save now and check the project file (`Ctrl+S`) |
| ↶ ↷ | undo and redo |
| **Component** | place a component from the library |
| **Creator** | open the Component Creator |
| **Label** | add a text label to the drawing |
| **Cable** | open the Cable Creator |
| **Auto-route** | rebuild the routes |
| **Rotate** | turn the selected components |
| **Assembly** | generate an assembly from the plan |
| − 100% ＋, **Fit** | zoom; a click on the number resets the zoom |
| ◐ | switch between the dark and the light theme |

### Left dock

| Tab | What it is for |
|---|---|
| **Explorer** | the tree of the project: models, components, conductors. A click selects the part in the drawing. |
| **Library** | your reusable components and cables, and the parts catalogue. Pick one, then click the drawing to place it. |
| **BOM** | the parts assigned to the model. **Add for selection** assigns a part to what is selected; **Export CSV** writes the list. |

### The drawing

![The layout sheet of the demonstration harness](assets/docs-images-layout.png)

Above the drawing are the sheet tabs. Each sheet is a **Layout** or a **Schematic**. **＋** adds a sheet to a
plan. When the model has at least one wire, two more tabs appear:

| Tab | What it is for |
|---|---|
| **Product fit** | the conductors as cables in space; fit them into a 3D model of the product |
| **Bench** | panels, boards and housings in space, with cables at their real length |

Four small buttons sit to the right of the tabs: **Grid**, **Snap**, **Harness** (show the cable sheath over
grouped cores in the schematic) and **Problems** (show or hide the bottom panel).

The tools are in the rail at the left of the drawing:

| Tool | Key | Does |
|---|---|---|
| **Select** | `V` | select and move; drag over empty space to select several parts |
| **Pan** | `H` | move the drawing |
| **Wire** | `W` | drag from one pin to another to make a conductor |
| **Label** | `L` | put a text label |
| **Place** | `C` | place the chosen library component |
| **Route** | | route the selected wire again |
| **Delete** | `Delete` | delete the selection |

Mouse: drag with the middle button to move the drawing, turn the wheel to zoom. The right button opens a menu for
what is under it: a component, a pin, a wire, a label, several selected parts, or the empty sheet.

![Product fit: the conductors as cables in space](assets/docs-images-product-fit.png)

![The Cable Creator](assets/docs-images-cable-creator.png)

![The Assembly Builder](assets/docs-images-assembly.png)

### Right dock

| Tab | What it is for |
|---|---|
| **Properties** | the data of the selected part: name, label, signal, part number |
| **Style** | colour and pattern of a conductor (solid, stripe, tracer, dual, shield) |
| **Rules** | how a conductor is routed: pattern, clearance, lead-in, bend radius. With nothing selected it shows the defaults of the view. |
| **Drawing** | the manufacturing drawing: tables and other drawing content of a layout sheet |

The routing patterns are `direct`, `orthogonal`, `horizontal-first`, `vertical-first`, `dogleg-horizontal`,
`dogleg-vertical`, `trunk-horizontal`, `trunk-vertical` and `manual`.

### Bottom panel

| Tab | What it is for |
|---|---|
| **Problems** | geometry issues of the editor and the findings of the design rules. Click a row to select what it is about. **Waive** accepts a finding with a reason. |
| **Connectivity** | which pins are joined to which |
| **Cabling** | wire sizes, lengths, currents, voltage drop and bundles |
| **Lists** | lists, cross-references and checks over all sheets. **Number…** numbers devices and wires, **CSV** saves the open list, **Drawing set** makes one file to print. |
| **History** | every change, in order; you can go back to an earlier one |
| **Output** | messages of the studio, such as a failed save |

### Status bar

The line at the bottom shows the last message, what is selected, the state of the router and the revision of the
document. **LOCAL** means the same as **Offline** above.

## 3. Keyboard

| Key | Does |
|---|---|
| `V`, `H`, `W`, `L`, `C` | Select, Pan, Wire, Label, Place |
| `Space` | pan for as long as it is held |
| `R` | rotate the selected components |
| `F` | fit the drawing or the 3D view |
| `G` | show or hide the grid |
| Arrow keys | move the selected part a little |
| `Delete` | delete or detach the selection |
| `Ctrl+Z`, `Ctrl+Y` or `Ctrl+Shift+Z` | undo, redo |
| `Ctrl+D` | duplicate the selected components |
| `Ctrl+N`, `Ctrl+O`, `Ctrl+S` | new project, open project, checkpoint |
| `Ctrl+Shift+E` | export |
| `Esc` or right-click | cancel a placement, a wire in progress or a 3D drag |
| `Shift+F10` | open the context menu from the keyboard |
| `F1` | show the shortcuts |

## 4. First steps

The [tutorial](tutorial.md) goes through one small job from an empty project to exported documents, with a
picture for every step and a video. In short:

1. Start the studio. You see the demonstration harness.
2. **New**, choose *Blank project*. You see an empty sheet that says *Start the harness topology*.
3. **Creator**: make a component with a few pins, then **Save to local library**.
4. **Library** tab: pick the component and click the drawing. Do it twice. You see two components.
5. Press `W` and drag from a pin of one to a pin of the other. You see a routed wire.
6. Open the **Problems** tab. You see what the design rules found.
7. **File → Export…**: choose a format. The browser saves the file.

## 5. Files, command line and API

| You need | Use | Described in |
|---|---|---|
| the project file (`.routecore`, SQLite) and the JSON forms | | [FILE_FORMAT_SPECIFICATION.md](file-format-specification.md) |
| to import a wiring schedule (CSV), a KiCad netlist, a WireViz file or a JSON netlist | **File → Import wiring data…** or `routecore import` | [AUTOMATION.md](automation.md), section 3 |
| to export documents | **File → Export…** or `routecore project export` | [AUTOMATION.md](automation.md), section 2 |
| the design rules | **Problems** tab or `routecore project validate` | [AUTOMATION.md](automation.md), section 1 |
| the command line | `node scripts/routecore.mjs --help` | [AUTOMATION.md](automation.md), section 4 |
| the MCP server for agents | `node scripts/mcp-server.mjs [--root DIR] [--read-only]` | [AUTOMATION.md](automation.md), section 5 |
| the parts store and the BOM over HTTP | `/api/parts`, `/api/bom` | [AUTOMATION.md](automation.md), section 6 |

The lists never go out of date when you ask the program itself:

```bash
node scripts/routecore.mjs exports     # the export formats
node scripts/routecore.mjs imports     # the import formats
node scripts/routecore.mjs rules       # the design rules
```

### HTTP API

The studio's page talks to its own server under `/api/`. The server listens only on the loopback address. It
answers a page it served itself and programs without a page (a script, `curl`); a request from another web site
gets `403`. The routes a script needs most:

| Route | Does |
|---|---|
| `GET /api/health` | `{ "ok": true, "offline": true, "projectOpen": true }` when the studio runs |
| `GET /api/exports` | the export formats |
| `GET /api/imports` | the import formats |
| `POST /api/import/preview`, `POST /api/import/commit` | read and check a file, then commit it |
| `GET /api/project/validation` | the findings of the design rules for the open project |
| `GET /api/parts`, `GET /api/bom` | the parts store and the bills of materials |

All routes are in `apps/studio/server/http-server.mjs`; that file is the source of truth.

### Environment variables

| Variable | Meaning |
|---|---|
| `ROUTECORE_HOME` | the home folder for settings, libraries and default projects |
| `ROUTECORE_EMBED_ORIGINS` | loopback origins (with a port, separated by spaces) that may show the studio in a frame |

## 6. Rebuild from source

You only need this after you change the TypeScript sources. It needs TypeScript 5.8 or newer, which
`npm install` brings.

```bash
git submodule update --init --recursive
npm install
npm run build
npm test
```

## 7. Licence

MIT. See [LICENSE](https://github.com/xsession/route_core/blob/4ac0f8ff4001c84e53c0a3c8edd5204bb6e1cae9/LICENSE).

## Inside embeddyn

In embeddyn, RouteCore is the **Harness** workspace of the Lab. The Lab starts the studio's server and shows it in
a frame; it sets `ROUTECORE_EMBED_ORIGINS` to its own address. The Lab can also make a RouteCore project from its
own schematic through the neutral JSON netlist.
