# X-ray detector of real modules

Build a detector from the modules of [Detection Technology](https://www.deetee.com/): tiles on the arc of a CT, line cameras over a belt, flat panels.
You see at once where the modules stand, what they look at, and why it would not work.

| | |
|---|---|
| **As a part** | **+ Add component… › X-ray detector** |
| **In a CT scanner** | setting `modules` of the gantry, for example `x-tile-hs 30x1` |
| **Example** | **Open ▾**: `ct-phantom.yaml`, a whole CT with 30 X-Tile HS modules. See [Is the CT realistic?](ct-phantom.md) |

!!! warning "Not for diagnosis, not from the maker"
    embeddyn is not connected with Detection Technology. Check every number with the maker's data sheet before you buy or build.

![Thirty X-Tile HS modules on an arc, the phantom they look at, the checks and the numbers](../images/lab/detector-builder.png)

## Your first five minutes

1. **+ Add component… › X-ray detector**, then **Detector of 30 x X-Tile HS**.
2. Move **Turn**: the phantom is seen from another side.
3. Write 20 under **One reading (µs)**. **Would it work?** says why not: this module needs 50 to 1600 µs. Write 508 again.
4. Choose another module under **Module**, for example **X-Scan P**. It has two energies: light materials are orange, aluminium is green, steel is blue.
5. Press **Add to the schematic**, then **Run**. The part brings its 3-D body and a screen with its pictures.

## Where a number comes from

Each line under **Numbers** says it:

| Word | Meaning |
|---|---|
| **maker** | stated on the module's page; the link stands under **Module** |
| **follows** | calculated from the other numbers |
| **chosen** | the page does not state it, so embeddyn took a usual value: thickness of the scintillator, full scale of most modules |
| **set**, **yours** | from this design, or typed by you |

Modules with **needs its data sheet** in the list lack a number without which nothing can be built, mostly the size of a pixel. The form asks you for it.

## The modules

| | With all numbers | Need their data sheet |
|---|---|---|
| **CT** | X-Tile HS | X-Tile, X-ACE 64 HS, 32 HS, 32 and 16 HD, Aurora CT |
| **Line scan** | X-Scan C, F, P, M, T01, T02, U | X-Scan H and D, X-Cargo, AVA Zero, Air, Pro and TDI, Aurora, X-Card |
| **Flat panel** | X-Panel 3030z FDI, 4343z FDI, 4343z FDM, 4386a, 43108a | |

## How many tiles?

With 30 X-Tile HS at 1040 mm, 276 mm are seen whole: enough for a head or the 200 mm phantom. A chest needs about 54; with fewer, its edge is cut off and the image is false, mostly near the edge.

**Mind the table too.** A table wider than the field spoils the numbers even if the body fits: in our test, 430 mm of table made water up to 17 HU too bright at the edge.
So the phantom lies on a narrow holder, as a head does. **Would it work?** warns you if the table that is drawn with an object reaches out of the field.
One row of tiles covers 19.6 mm along the table. More **Modules along the table** cover more.

## The part

| Pins | |
|---|---|
| `on` | the beam; on while nothing is connected |
| `kv`, `ma`, `belt` | 0 or not connected: as in the design |
| `angle` | how far source and detector are turned |
| `signal`, `through`, `over` | brightest and darkest place, and how much is over the full scale, in % |
| `readings`, `data`, `power` | readings so far, Gbit/s, W (only where the page states the power) |
| `image` | the picture, four times a second |

## What it does not do

- Scattered X-rays, crosstalk between pixels and afterglow are not modelled in the part. A real picture has less contrast. In the CT scanner, crosstalk and afterglow are modelled.
- No picture above 200 kV: there are only numbers and checks.
- X-Scan U is bent around a tyre; here it is straight.
- The maker's signal format is not modelled. Firmware sees the pins of the part, not the real link.
- Only the public web pages were read, on 1 January 2027, not the brochures.
