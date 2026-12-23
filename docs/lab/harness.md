# Harness

Turn the wires of your schematic into a real wiring harness: plugs, crimp contacts, cables, lengths and a bill of
materials.

| | |
|---|---|
| **Open it** | the **Harness** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/route_core` submodule and Node 22.5 or newer. No packages and no build: its compiled files are in the repository |
| **Works on** | reads the open Lab project and the `connectors:` of its boards' `board.yaml`; writes `<project name>.routecore` and `<project name>.netlist.json` in RouteCore's `projects` folder (`ROUTECORE_HOME`, by default `~/.local/share/embeddyn/routecore`); saves your connector choices in the Lab project |

![The Harness workspace with a project made from a Lab schematic](../images/lab-harness.png)

This tab is a frame around another program: [RouteCore](../tools/routecore.md), a wiring-harness editor. The Lab
starts it as a child process and stops it when the Lab stops. Routing, bundles and exports are RouteCore's own and
are described on its tool page. This page is about what the Lab adds: the hand-over from the schematic, the
connector picker and the BOM.

## When to use it

- The simulation works and you now need the cable set that connects the real boards.
- You want to know which plug mates with the header on your board, and which contact and wire fit that plug.
- You need one parts list for the whole project: boards, chips, connectors and wire.

## Your first five minutes

The example is `examples/mechatronics/motion-panel.yaml`. Its board, `boards/motion_panel`, has three connectors
(J1, J2, J3) in its `board.yaml`.

1. Start the Lab on it: `embeddyn lab examples/mechatronics/motion-panel.yaml`.
2. Click **Harness**. The pill says `running`. If it says `stopped`, press **▶ Start**.
3. Press **Panel** and choose the **Connectors** tab. You see each board connector with its header from the
   catalogue. Pick a **Plug**, a **Contact**, a **Wire** and a **Length** for one of them.
4. Press **⇢ Harness from the schematic**. RouteCore opens a new project in the frame: one component for every part,
   one pin for every port, one wire for every wire, and a plug on each board connector.
5. Choose the **BOM** tab. The list has the project's boards and chips and the harness's plugs, contacts and wire.
   **CSV ⤓** downloads it.

If the RouteCore project already exists, the Lab asks before it replaces it. The harness work done in it would be
lost.

## What is on the screen

| Control | What it does |
|---|---|
| **⇢ Harness from the schematic** | makes a RouteCore project of the open Lab project and opens it in the frame |
| **Panel** | shows or hides the side panel with its three tabs |
| **Setup** tab | where RouteCore and Node are, and the process output |
| **Connectors** tab | the board connectors of the open project: pick the real plug, crimp contact, wire and length for each. **⟳** reads the connectors and the catalogue again |
| **BOM** tab | the bill of materials, with a search field, **⟳** (send the project's parts again) and **CSV ⤓** |
| **Check again** | looks for RouteCore and Node again |
| **▶ Start**, **■ Stop**, **⟳**, **⧉ Window** | start, stop and reload RouteCore, or open it in a browser window of its own |

## How it connects to the rest

| Lab schematic | Becomes in RouteCore |
|---|---|
| a part with pins | a component at the same place |
| an input port, an output port | a pin on the west side, a pin on the east side |
| a wire | a wire between the two pins, labelled with the signal |
| buses and 3-D bodies | left out: you draw a bus's cable in RouteCore |

- **From the schematic.** A board's inspector in [Design](design.md) lists its connectors, each with a
  **harness ⇢** link that opens this tab at that connector.
- **Back to the schematic.** Every BOM line and every component the Lab put into a harness carries links back: to
  the node on the schematic, the board editor, [Pins](pins.md), [HDL](hdl.md), [UI](uidesign.md) or
  [Mechanical](mechanical.md).
- **Without the GUI.**
  `node externals/route_core/scripts/import-netlist.mjs netlist.json --output harness.routecore` makes the project
  from a netlist.

## Go deeper

- [Harness workspace](../reference/lab.md#harness-workspace) in the Lab reference: variables and API.
- [Real connectors, cables and the BOM](../reference/lab.md#real-connectors-cables-and-the-bom): the parts store,
  the BOM's columns and the links.
- [RouteCore](../tools/routecore.md): the editor itself.
