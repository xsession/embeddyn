# Read a board from its manufacturing files

When the design files are gone but the fabrication data is still there (the Gerber zip sent to the board house, the
pick-and-place file for the assembler, an assembly drawing), those files give a netlist that is much better than
[photos](pcb-photo.md): the copper is known exactly, inner layers included. The result is the same as the photo
reader's: a KiCad netlist (`board.net`) for the [board importer](import-a-board.md) and the Lab.

```bash
python -m embeddyn.mechatronics.importer.pcb_files fab.zip --out board/
python -m embeddyn.mechatronics.importer.pcb_files gerbers/ --pos board-top.pos --pdf assembly.pdf --out board/
python -m embeddyn.mechatronics.importer.pcb_files board-F_Cu.gbr board-B_Cu.gbr board-Edge_Cuts.gbr \
    --drill board-PTH.drl --ipc board.d356 --out board/
python -m embeddyn.mechatronics.importer.pcb_files --pdf assembly.pdf --out board/      # parts only, no nets
```

The positional arguments are Gerber files, folders or `.zip` archives. Drill, placement, IPC-D-356 and PDF files
found in them are recognised by their content, so a complete fabrication zip needs no other option.

| Output | What it is |
|---|---|
| `board/board.net` | KiCad netlist: parts (value, package as footprint, MPN, side), nets |
| `board/board.json` | every part: value, package, footprint, part number, side, centre, rotation, where it came from; its pins with position, pad size, hole, net and whether the number was guessed; the layers found, BOM rows, notes |
| `board/overlay-top.png`, `overlay-bottom.png` | the board seen from the top (the bottom is not mirrored): the side's copper coloured by net (grey: copper without part pins), outline, silkscreen, holes, vias in cyan, parts boxed with reference and value, pins as dots (red: number guessed) |
| `board/schematic.svg` | a draft net-label schematic: each part as a box, the net name at every pin |

In the Lab, the **Scan** tab has a **Board files (Gerber / PDF)** mode: give the Gerber folder or zip (or choose /
drop the files: they are sorted into the fields by name), optionally the drill, placement, IPC-356 and assembly PDF
files, and **Scan**. The pages are the top and bottom overlays, the draft schematic and the assembly PDF's pages.
Clicking a part shows its package, side, part number and where it was read from. **Import & open** turns the
netlist into an emulated board project; it needs a microcontroller the board importer knows among the parts.
Every field has a **Browse…** button for the files on the computer the Lab runs on.

![The Scan view in Board files mode: a small board read from X2 Gerbers, a placement file, IPC-356 and an assembly PDF](../images/pcb-files/scan-files.png)

## What each file gives

| File | Gives |
|---|---|
| Gerber copper layers + drill file | the copper of every layer, joined through plated holes: **nets traced from the copper** |
| Gerber X2 attributes (KiCad 6+ writes them by default) | `%TO.P%` reference and pin number of every pad, `%TO.N%` net names: **exact parts, pins and nets** |
| IPC-D-356 netlist (`.ipc`, `.d356`) | reference, pin, net and position of every pad, vias: **exact pins and nets**, also without Gerbers |
| pick-and-place / centroid / CPL (`.pos`, `.csv`, Altium "Pick Place", JLC CPL) | references, values, packages, positions, rotation and side; pads are given to the nearest part |
| assembly drawing PDF | designators where they are drawn (taken as the part centre), BOM table: values, packages, part numbers |
| solder mask, paste, silkscreen, outline layers | mask: tells vias (covered) from pads; paste: pads drawn as copper regions; outline: the board size and the PDF fit |

Several sources together are best: X2 or IPC for the nets, the placement or the PDF's BOM for values and part
numbers. A part's data is taken from the first source that has it, in the order of the table.

**Layers** are named by the X2 `%TF.FileFunction%` first, else by the file name: KiCad (`-F_Cu`, `-B_Cu`, `-In1_Cu`,
`-F_Mask`, `-F_Paste`, `-F_Silkscreen`, `-Edge_Cuts`), Protel/Altium (`.GTL .GBL .G1 .. .GTO .GBO .GTS .GBS .GTP
.GBP .GKO .GM1`), Eagle (`.cmp .sol .plc .pls .stc .sts .crc .crs`) and plain words (top/bottom with copper, mask,
paste, silk; outline). `board.json` lists what each file was taken for.

**Gerber** support: RS-274X with any format and unit, standard and macro apertures (primitives 1, 4, 5, 6, 7, 20,
21, 22 with variables and arithmetic), arcs in single- and multi-quadrant mode, regions, clear polarity, step and
repeat, mirror/rotate/scale of flashes, X2 attributes also as KiCad 5 `G04 #@!` comments. **Excellon**: INCH/METRIC
with LZ/TZ and the `000.000` format, the tool table, hits, `G85` slots and routed slots (`M15`/`M16`), plated and
non-plated holes from the file name (`PTH`/`NPTH`) or the X2 comments.

A `.zip` is unpacked into `<out>/input/unpacked`: paths that leave the folder, links, more than 400 files, files
over 64 MB or 256 MB in all are refused.

## The exact 3-D board

The same files give the board in three dimensions as it was made: the bare board cut from its outline (the
`Edge.Cuts` / profile layer, inner cut-outs included) with every plated and unplated hole, slot and via as a real
hole, both faces painted from the copper, solder mask openings, silkscreen and pad finish, and every part placed by
its position, rotation and side (bottom parts turned over under the board).

```bash
python -m embeddyn mechatronics board exact fab.zip --pos board-top.pos -o board.glb --png board.png
python -m embeddyn mechatronics board exact board.kicad_pcb -o board.glb
python -m embeddyn.mechatronics.exact3d board.kicad_pcb --glb board.glb --json board3d.json --mask black --finish HASL
```

`--mask`, `--finish` and `--texture` are in the [command reference](../reference/cli.md#board).

![A small KiCad board in the board editor's 3-D view; without KiCad's models every body is made from its package](../images/pcb-files/exact3d-orbit.gif)

| From | What is exact |
|---|---|
| **.kicad_pcb** (KiCad 5 to 9) | outline and cut-outs, holes, slots and vias, thickness, mask and silk colour and finish from the stackup, copper, mask, paste, silk and text; each footprint's own `(model ...)` with its offset, scale and rotation |
| **Gerber + drill** | outline (closed loops of the outline layer; a rectangle round the copper with a note when there is none), holes, copper, mask openings, silk; thickness, mask and silk colour and finish from a Gerber job file (`.gbrjob`) when there is one, else 1.6 mm, green, ENIG (`--mask`, `--finish`) |
| **placement / X2 component layer** | where each part's footprint origin is and its rotation and side; without them the part is centred on its pads |

**Part bodies.** For each part the KiCad 3-D model is looked up: the footprint's own `(model ...)` entry, else the
KiCad name its footprint or package stands for (`0603` resistor → `Resistor_SMD/R_0603_1608Metric`, `SOIC-8`,
`SOT-23`, `TQFP-32`, `LQFP-48`, `QFN-32`, `DIP-8`, `LED_0805`, `PinHeader_2x05` ...). The VRML (`.wrl`) model is read
with its colours, metal and transparent parts (a lens), converted once and kept in one cache file
(`~/.cache/embeddyn/kicad3d.sqlite`, or the folder in `EMBEDDYN_3D_CACHE`). A part without a model gets a body made
from its package size (SMD table): chip resistors and capacitors with their end caps, SOD, SOT, gull-wing SOIC/TSSOP,
QFP, QFN with its pad, DIP, crystals, electrolytic capacitors, headers, LEDs with a lens, buttons with a cap.

**Where KiCad's models come from.** embeddyn has none of its own: install KiCad's 3-D library (with KiCad, or the
`kicad-packages3D` archive: folders `Family.3dshapes/` or zips `Family.wrl.zip`, VRML only) and point
`EMBEDDYN_KICAD_3D` at it. Without it, `KICAD9_3DMODEL_DIR` (and the other versions') and KiCad's usual install
folders are tried. The KiCad libraries are CC-BY-SA 4.0 with an exception for the boards made with them: embeddyn
reads them where you keep them and does not ship or copy them; a `.glb` you export contains converted meshes, so
keep the library's licence in mind when you pass it on.

**In the Lab.** Reading board files in the Scan tab also writes `board3d.json` beside the scan; **Import & open**
puts it beside the project with a **board in 3-D** card whose LEDs light with the emulated LED's brightness (drag
to turn, wheel to zoom, double-click a part for its reference, value and model). A board made from a `.kicad_pcb` in
the board editor keeps the layout beside its `board.yaml`: its board card's **3-D** view is then the exact board,
linked to the card's shapes by reference, so LEDs glow through their lens, buttons go down when clicked and
displays show the firmware's frames on the top of the display's body.

**Export.** `.glb` (binary glTF 2.0, metres, y up): one node for the bare board with its two face pictures (up to
4096 px along the longer side), one mesh per distinct model shared by all parts that use it, a node per part named by
its reference. Blender, SolidCraft and most viewers open it.

Limits of the 3-D board:

* VRML models only: KiCad's STEP files are not read (every model in KiCad's library has both).
* A part without a model and without a known package is a box over its pads; heights of generated bodies are typical
  values, not the data sheet's.
* Bottom parts in placement files are taken in KiCad's convention (rotation seen from the top, part turned over about
  the board's x axis); other tools can turn them.
* Copper, mask and silk are pictures on the faces (no copper thickness); plated hole walls are drawn in the finish
  colour.
* In an imported scan project only the LEDs are linked to the emulation; buttons and displays are linked on boards
  made with the board editor.
* Without WebGL the Lab's painter draws each part as its box.

## Pin numbers

Exact where the files say them (X2 pin attributes, IPC-D-356). Otherwise:

* through-hole pads with **one square pad**: that is pin 1; a single row counts away from it (not marked guessed);
  two rows count across (1-2, 3-4 ...: pin headers), DIP packages round; there the numbers after pin 1 are marked
  guessed;
* other parts follow the package rule of the [SMD decoder](pcb-photo.md): with the placement rotation the pads are
  turned back to the IPC-7351 zero orientation (pin 1 at the upper left, counted counter-clockwise; two-terminal parts:
  pin 1 at the left), bottom parts mirrored; without a rotation (PDF only) the frame comes from the pads' shape and
  layout. These numbers are marked **guessed** (red in the overlay and the Lab): check pin 1 of ICs, diodes and
  polarised capacitors. Placement files from tools that do not use the IPC zero orientation turn the numbering.

## Limits

* **Inner layers** need their own Gerbers; without them, connections made only on inner layers are missing.
* Copper is drawn at 25 px/mm (less for boards over about 140 x 140 mm; the notes say so): copper closer than two
  pixels can look joined. With X2 or IPC names the names win, and the notes list nets whose copper touches.
* Without X2, IPC or placement data, pads are given to parts by distance: a part whose placement point is at pin 1
  (some footprints) or a designator drawn beside its part can take a neighbour's pads. Pads no part claims become
  unnamed parts `X1, X2 ...`.
* Vias without X2 attributes are told from pads by their hole (0.6 mm or less) under solder mask, or 0.4 mm or less
  without mask layers.
* **PDF**: only text the PDF contains is read. Designators are matched to the board through the drawn outline and
  the Gerber outline, or fitted on parts known from other files; a page that says "bottom" is taken as mirrored.
  Without Gerbers the drawing scale is unknown and positions are taken 1:1 from the page. A PDF gives no nets. A
  scanned PDF (pictures only) is shown but cannot be read: give the PDF exported by the EDA tool, or the placement file.
* BOM tables are found by their header (Designator/Reference, Value/Comment, Footprint/Package, MPN, Qty); designator
  lists like `R1, R3-R5` are expanded.
