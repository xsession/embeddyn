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
3. Press **Panel** and choose the **Cables** tab. You see each board connector with its header from the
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
| **Panel** | shows or hides the side panel with its four tabs |
| **Setup** tab | where RouteCore and Node are, and the process output |
| **Cables** tab | the cables between boards (type and length of each) and the board connectors of the open project: pick the real plug, crimp contact, wire and length for each. **⟳** reads the connectors and the catalogue again |
| **Machine** tab | the cables over the joints of a machine: what you changed by hand on the bench, what it does to their life, and **Take into the machine** |
| **BOM** tab | the bill of materials, with a search field, **⟳** (send the project's parts again) and **CSV ⤓** |
| **Check again** | looks for RouteCore and Node again |
| **▶ Start**, **■ Stop**, **⟳**, **⧉ Window** | start, stop and reload RouteCore, or open it in a browser window of its own |

## The views, with pictures

The picture at the top is the harness of `examples/mechatronics/wired-lab.yaml`, made with **Harness from the
schematic**. A smaller one is easier to read; RouteCore's own demonstration project has three parts and six
conductors:

![A source connector, a control unit and a service header with a twisted pair and a shielded wire](../images/lab/harness-demo.png)

**Layout** is the plan: parts, wires with their colours, twisted pairs and shields. The **Problems** page below it
lists what the design rules found, each with a **Waive** button for the ones that are meant to be so.

**Product fit** lays the cables through the product in 3-D. **Auto route cable** finds a way that keeps the smallest
bend and stays clear of the housing; the box beside it has the length and the tightest bend.

![The cables of the wired lab routed in 3-D](../images/lab/harness-fit.png)

**Bench** is for plugging in by hand, with boards, panels and gravity ([Plug in by hand](#plug-in-by-hand)).

### Cables and assemblies

**Cable Creator** defines a cable: its cores with colour and size, the shield and the outside diameter. The box at
the bottom says whether that is a cable that can be made.

![A cable with four cores](../images/lab/harness-cable-creator.png)

**Assembly Builder** takes the parts you tick and makes a production drawing of them. The drawing keeps its link to
the plan, so a change there arrives here.

![Making an assembly from the plan](../images/lab/harness-assembly-builder.png)

## How it connects to the rest

| Lab schematic | Becomes in RouteCore |
|---|---|
| a part with pins | a component at the same place |
| an input port, an output port | a pin on the west side, a pin on the east side |
| a wire | a wire between the two pins, labelled with the signal |
| a CAN bus or serial line between boards | a cable from board to board, see below |
| other buses and 3-D bodies | left out |
| buttons, lamps and displays that sit on a board, and its picture | left out: they are soldered, not wired |

### Cables between boards

Boards that share a CAN bus or a serial line in the simulation get a cable in the harness, inside a machine too. Start
with **Boards on a serial line** or your own machine from the [System builder](builder.md), then press
**⇢ Harness from the schematic**.

| Link | Wires | Runs |
|---|---|---|
| CAN | CANH, CANL, GND | from board to board in one row, each to the nearest one left on the schematic |
| serial, two boards | TX to RX, RX to TX, GND | between the two |
| serial, three boards or more | A, B, GND (an RS-485 pair, because plain TX and RX cannot be joined) | from board to board in one row |

In the **Cables** tab you choose the type and the length of each. The types are RouteCore's cables, the suitable ones
first; you add your own in its Library. A CAN bus starts with a 120 Ω pair, a serial line with separate wires. A pair has
no core for ground: that wire runs beside it. The choices are saved in the Lab project and go into the harness the next
time you make it from the schematic.

RouteCore then draws and routes the wires, marks the cores of a cable with its tag (C1, C2…), runs its design rules on
them and counts the cable once in the BOM, by its length. A board whose `board.yaml` has a connector with all the
signals of the link (`CANH`, `CANL`, `GND`, or `usart1_TX`, `usart1_RX`, `GND`) gets the cable on that connector's plug.
On other boards the cable ends on pins named after the port; a board linked over several ports gets a connector for each.

**On the 3D bench.** The cabled boards stand on RouteCore's **Bench** with their cables: with the 3-D model of the Lab
where the board has a picture, else as a plain board of 80 × 60 mm whose name says *size assumed*. A cable without a
length gets the one it needs between the boards as they stand there. That is an estimate, and both the **Cables** tab and
RouteCore's design rules say so.

1. Open **Bench** and move the boards to where they are in your machine.
2. Press **Set all needed lengths in the drawing**.
3. Back in the **Cables** tab press **⟳**, then **Keep it in the project** at each cable.

When you make the harness again, the boards stay where you put them on the bench, and a plug you pulled out stays out.
3-D models you added yourself do not stay.

### Plug in by hand

A cable whose plug belongs to a connector of a board sits in that connector when the harness is made. On the bench you
can pull it out and plug it in like on a real board:

| Do this | What happens |
|---|---|
| Drag a plug, or its name tag | It comes out of its connector and follows the mouse. Connectors it goes into turn green, the one the schematic wires it to strongest; the others turn red |
| Let go near a green connector | The plug has already turned the right way and slides in |
| Let go anywhere else | It lies there, unplugged |
| Double-click a plug, or select it and press **I** or **U** | Plugs it into its own connector, or pulls it out |
| **Plug in all … loose plugs** in the panel | Each goes into its own connector |
| Select a loose plug | The panel lists the connectors it goes into: click one |

A plug does not go into a connector it does not mate with, or one that is taken, and the status line says why. A
connector of the same type that the schematic wires to something else takes it, with a warning. The bench moves the
ends of cables that exist: to link two boards, connect them in the schematic.

Your own board's connectors come from its `board.yaml` (see
[Real connectors, cables and the BOM](../reference/lab.md#real-connectors-cables-and-the-bom)); `at` says where they
are. The EK-LM3S2965 kit's two boards have their CAN connectors built in: they get a 10-wire flat cable. Its pins are
from TI's EK-LM3S8962 manual, which uses the same CAN device board; check them against your own board before you wire it.

The tab also says what the simulation does not need but the bench does: the 120 Ω at both ends of a CAN bus, and a
transceiver where the chip has only the controller.

- **From the schematic.** A board's inspector in [Design](design.md) lists its connectors, each with a
  **harness ⇢** link that opens this tab at that connector.
- **Back to the schematic.** Every BOM line and every component the Lab put into a harness carries links back: to
  the node on the schematic, the board editor, [Pins](pins.md), [HDL](hdl.md), [UI](uidesign.md) or
  [Mechanical](mechanical.md).
- **Without the GUI.**
  `node externals/route_core/scripts/import-netlist.mjs netlist.json --output harness.routecore` makes the project
  from a netlist.

### The cables of a machine by hand

A [mechanism with cables](builder.md#cables-over-the-joints), such as the system **Servo cat with cables**, stands on RouteCore's
3-D bench in its parts, with the plugs, the clips and every cable. There you lay the cables by hand.

![The servo cat on the 3-D bench; beside it every cable, and how long it lasts](../images/lab-harness-machine.png)

1. Place the machine on the schematic. In **Harness**, press **Panel**, choose **Machine**, and press **Put the machine on the bench**.
2. Press **bench ⇢** at a cable to find it. Zoom with the wheel.
3. Change it: drag a clip or an end over the parts, drag the cable itself to hold it at one more place, press Del on a clip to take it away, or type
   a length under **Try a length** on the right.
4. The Machine tab says after a few seconds what is different and what it means: `Then: 370 mm, too short`, and which length would last.
5. **move the 3 others like it by as much, mirrored** changes the other legs too. **Take into the machine** writes it into the mechanism: into its
   cables, their life in a run, and its 3-D picture. The bench then shows the machine as it is now.

What to know:

- **The mechanism is the part in your library.** Taking a change over changes every machine made of that part, in this project and in others.
- **A row of many** (`knee_lead` ×4) is written out one by one as soon as one of them is different. Names, pins and wires stay.
- **A clip in the air** belongs to the nearest part that the cable is on. The tab says which.
- **Free loops and drag chains** (the head cables of the printer) have five small guides more, so that the bench shows them as they hang.
  They hold nothing: how a loop hangs follows from its two ends and its length. Drag the ends or type a length.
- **The length is that of the whole cable.** What is longer or shorter goes to the free pieces over the joints next to your change.
- **Making the harness again** puts the cables back as the machine has them. Take your changes over first.
- On the bench the parts are not in the way of such a cable: it does not warn when a cable runs through a part. Look at it.
- Moving a *part* on the bench does not change the machine: do that in the mechanism editor.

## Go deeper

- [Harness workspace](../reference/lab.md#harness-workspace) in the Lab reference: variables and API.
- [Real connectors, cables and the BOM](../reference/lab.md#real-connectors-cables-and-the-bom): the parts store,
  the BOM's columns and the links.
- [RouteCore](../tools/routecore.md): the editor itself.
