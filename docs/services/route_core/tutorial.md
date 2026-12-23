# RouteCore from zero to a manufacturing package

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/route_core/docs/TUTORIAL.md. Do not edit here. -->
!!! info "This page belongs to RouteCore harness studio"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/TUTORIAL.md`](https://github.com/xsession/route_core/blob/44a17403661b08b492dd7e6fc1776cf1dd30f2a8/docs/TUTORIAL.md). To change it, change it there.


A walk through the whole studio with one small job: a pressure sensor wired to a control module, checked,
turned into an assembly and exported. Every step here is also in the video (3 min 22 s, with captions).

[![The tutorial video](assets/docs-tutorial-routecore-tutorial-poster.jpg)](assets/docs-tutorial-routecore-tutorial.mp4)

Video: [tutorial/routecore-tutorial.mp4](assets/docs-tutorial-routecore-tutorial.mp4), captions:
[tutorial/routecore-tutorial.vtt](assets/docs-tutorial-routecore-tutorial.vtt).

## 0. Start

```bash
node apps/studio/server/main.mjs --open
```

Node 22.5 or newer, no packages. The terminal prints the address (the port is a free one unless you give
`--port`). The studio opens on a demonstration harness. Everything is kept in one local
`.routecore` file per project; there is no account and nothing leaves the computer.

![The studio with the demonstration harness](assets/docs-tutorial-images-01-demo.png)

The window: the menu and the command bar on top; Explorer, Library and BOM on the left; the drawing in the
middle with its tools; Properties, Style, Rules and Drawing on the right; Problems, Connectivity, Cabling, Lists,
History and Output below. Every part of the window is described in the [user guide](user-guide.md#2-the-window).

## 1. A project

**New** asks for a name, the file and a template. Choose *Blank project* to start empty (the other templates
are a two-connector starter and the demonstration).

**Open** lists the recent projects and takes a path. **Browse…** beside the path field (in **New** too) opens a
folder list of the computer the studio runs on: **↑** goes up, **⌂** home, the drop-down lists the roots (the
drive letters on Windows), and *only .routecore* hides other files. A click on a folder opens it, a click on a
file puts its path into the field. The list comes from `GET /api/fs` of the studio's own server, which answers
only requests from the studio's own page.

![The Open dialog with its folder list](assets/docs-tutorial-images-11-open-browse.png)

## 2. A component of your own

**Creator** opens the Component Creator. A component definition is reusable: it has a name, a designator
prefix, a kind, part data, and a pin table. Each pin has a label, a function, the side of the symbol it sits
on, an electrical class and the number of conductors it may carry. The symbol on the right follows the table.

![The Component Creator with a four-pin sensor](assets/docs-tutorial-images-02-component-creator.png)

The electrical class matters later: the design rules use it (a `power-input` without a conductor is a
warning, two outputs on one net an error). **Save to local library** keeps the definition for every project.

## 3. Place components

Open **Library** on the left, pick a component, click the drawing. Repeat for each one.

![Placing three components from the library](assets/docs-tutorial-place-components.gif)

## 4. Draw conductors

Choose the **Wire** tool and drag from one pin to another. The router finds an orthogonal path, keeps clear of
components and rounds the bends. Right-click or Esc cancels a wire in progress.

![Drawing four conductors by dragging from pin to pin](assets/docs-tutorial-draw-wires.gif)

![The wired plan](assets/docs-tutorial-images-04-wired.png)

## 5. Name, colour and route

Select a conductor (in the drawing or in the Explorer). **Properties** holds its label, signal and kind;
**Style** the colour and pattern (solid, stripe, tracer, dual, shield).

![The Style tab of a conductor](assets/docs-tutorial-images-05-style.png)

**Rules** holds how it is routed: pattern (orthogonal, direct, dogleg, trunk, manual and more), clearance,
lead-in, bend radius. With nothing selected the tab shows the defaults of the view. **Auto-route** rebuilds
every route.

![Routing rules](assets/docs-tutorial-images-06-routing-rules.png)

## 6. Product fit in 3-D

Once the model has a conductor, the **Product fit** tab shows the same conductors as cables in space. Drag the
control points, set diameter and minimum bend radius, import a GLB model of the product, cut sections, save
viewpoints. The 2-D model stays the electrical truth; the 3-D paths are a projection of it.

![The 3-D product-fit view](assets/docs-tutorial-images-07-product-fit.png)

## 7. Check the design

The **Problems** tab lists the editor's geometry issues and, below them, the findings of the design rules on
the saved model. Here: the net VBAT has only inputs, so nothing drives it, and two components have no part
number.

![Design-rule findings in the Problems tab](assets/docs-tutorial-images-08-problems.png)

Click a finding to select what it is about. Fix it in the drawing, or **Waive** it with a reason; the waiver
is kept in the project, shown in the validation export, and ends by itself when the entities change. The rules
are listed in [AUTOMATION.md](automation.md).

## 8. Parts

Select a component, open **BOM**, **Add for selection**: manufacturer, part number, quantity, and a role
(primary part, housing, contact, seal, terminal, accessory).

![A BOM assignment](assets/docs-tutorial-images-09-bom.png)

## 9. Revision and assembly

**File → Create revision…** stores an immutable snapshot that can be restored. The History tab keeps every
single change as well.

**Assembly** generates a manufacturing model from the plan: its own layout and schematic, with a mapping back
to the plan so a later change of the plan can be reviewed and applied.

![Generating an assembly](assets/docs-tutorial-images-10-generate-assembly.png)

The assembly drawing carries live tables (bill of materials, wire schedule).

![The assembly with its tables](assets/docs-tutorial-images-11-assembly.png)

**Tools → Formboard…** gives routed and set length per conductor, bends, and whether it fits to scale on a
panel of your size; it exports as JSON and as a PDF with one page per panel.

![The formboard](assets/docs-tutorial-images-12-formboard.png)

## 10. Documents

**File → Export…** has thirty-five formats: drawings (SVG), BOM, cut list, wire list, termination schedule,
net table, pinout, continuity, formboard, the design-rule findings, the cabling table, wire labels, a harness
test program, the drawing set with its lists, a workbook with every table (XLSX), WireViz, and JSON for
machines. `node scripts/routecore.mjs exports` prints them all.

![The export dialog](assets/docs-tutorial-images-13-export.png)

## 11. Start from data you already have

**File → Import wiring data…** reads a wiring schedule (CSV), a KiCad netlist, a WireViz file or a neutral
netlist. Step 1 reads and checks the file; step 2 shows what it holds and commits it, into a new project or
into the open model as one undoable change.

```csv
Wire,From,From pin,To,To pin,Signal,Colour
W1,J10,1,S1,A,DOOR_SW,yellow
W2,J10,2,S1,B,GND,black
W3,J10,3,M1,+,LOCK+,red
W4,J10,4,M1,-,LOCK-,blue
```

![Import, step 1](assets/docs-tutorial-images-14-import-step1.png)

![Import, step 2](assets/docs-tutorial-images-15-import-step2.png)

![The imported harness](assets/docs-tutorial-images-16-imported.png)

## 12. Without the window

```bash
node scripts/routecore.mjs import schedule.csv --output door.routecore
node scripts/routecore.mjs project validate door.routecore --fail-on warning
node scripts/routecore.mjs project export door.routecore --format workbook-xlsx,wire-list-csv --output out
node scripts/mcp-server.mjs --read-only
```

The command line tool and the MCP server for agents are described in [AUTOMATION.md](automation.md).

## Where to go next

- [User guide](user-guide.md): start options, where the data is, every menu, tab and key.
- [Troubleshooting](troubleshooting.md): the messages you may meet and what to do.
- [File format](file-format-specification.md): the `.routecore` file and the JSON forms.

## Making these pictures again

```bash
ROUTECORE_HOME=/tmp/routecore-tutorial node apps/studio/server/main.mjs --port 4173 &
node scripts/docs/tutorial.mjs http://127.0.0.1:4173/
```

The home folder must be empty. Chrome or Chromium (`$CHROME`) and ffmpeg are needed; the script drives the
real studio, so a step that no longer works stops it.
