# Mechanical design and physical simulation

How the mechanical side of a product connects to embeddyn: draw and change parts and assemblies in SolidCraft,
keep them with the Lab, and take them into the physical simulations.

## What is connected

SolidCraft is the `externals/solidcraft` submodule: a parametric 3-D CAD program with a **Multiphysics** workspace.
The Lab's **Mechanical** workspace keeps the designs, opens them in SolidCraft and hands them to the other engines.
The tool pages [SolidCraft](../tools/solidcraft.md) and [SolidCraft Multiphysics workspace](../tools/solidcraft-multiphysics.md)
describe both in depth; this guide is the short path through them.

```mermaid
flowchart LR
  subgraph Lab
    M[Mechanical workspace]
    P[Project: plants, firmware, circuits]
    RF[RF / EMC workspace]
  end
  SC[SolidCraft window<br>Design and Multiphysics]
  CLI[solidcraft-cli]
  M -- "open, control channel" --> SC
  M -- "preview, mass, studies" --> CLI
  SC -- "flow, heat and antenna studies" --> CFD[cfd-solve companion]
  RF -- "copper, patch, noise source" --> CLI
  CLI -- "antenna study" --> CFD
  CFD -- "S-parameters, field, heat" --> RF
  CLI -- "MJCF" --> MJ[MuJoCo plant]
  CLI -- "URDF / SDF" --> WB[Webots, Gazebo]
  CLI -- "STEP, snapshot" --> EXT[FEM and field solvers]
  MJ --> P
  WB --> P
```

## Which physics runs where today

| Physics | Where it runs | State |
|---|---|---|
| Flow and heat (CFD): airflow through an enclosure, fans (on a boundary or inside), porous zones, rotating regions, heat sources, conjugate heat | SolidCraft's Multiphysics workspace with the `cfd-solve` companion; the study and its results are saved in the design | works: a study set up in SolidCraft has a box grid of at most 32 768 cells. A case file given to `cfd-solve` directly can have about 2 million, and its flow can run on a [graphics card](#the-solver-on-the-graphics-card). The heat has no radiation |
| Natural convection | the same, with **Natural convection** on: buoyancy (Boussinesq) with flow and temperature solved together in time | works |
| Dust and climate | the same: particles followed through the settled flow to where they deposit; a year of weather as one study per condition | works |
| Rigid bodies, joints, contacts | SolidCraft assemblies and motion studies; exported as MJCF to the Lab's MuJoCo plant or as URDF to Webots, where firmware and circuits act on it | works |
| Circuits and firmware | the Lab: ngspice, Renode | works, independent of the CAD |
| Full-wave electromagnetics: antennas, microstrip copper, emission of a noise source | SolidCraft's antenna study with the `cfd-solve` companion, set up from the Lab's RF / EMC workspace (**3-D field**) or in SolidCraft | works: box grid of at most 4 million cells, no lumped parts |
| RF circuits, matching, measured spectra | the Lab's RF / EMC workspace | works on its own models |
| X-ray tube: heat of focal spot, anode and housing | SolidCraft's anode study, from a scan in the Lab | works, see [From a CT scan to its anode](#from-a-ct-scan-to-its-anode-and-back) |
| Vibration: resonances of a casing | SolidCraft's vibration study | works |
| Stress on CAD parts | no solver in either tool | not available; the STEP file and the analysis snapshot are the hand-over to an external solver |

SolidCraft's Multiphysics catalogue lists more method families than a study of the model can run. The companion
has further solvers (FEM, RANS with prescribed velocity) reachable from template cases or its own
command line, but not from CAD geometry; see
[Beyond airflow](../tools/solidcraft-multiphysics.md#beyond-airflow-the-companion-library).

## Step by step

1. Build SolidCraft once, or point `SOLIDCRAFT_HOME` at a built checkout (see the
   [Lab reference](../reference/lab.md#mechanical-workspace)).
2. Open the Lab and the **Mechanical** workspace. **＋ New design** makes an empty design; **Add file…** copies a
   `.sc` design or a STEP file in.
3. **▶ Open in SolidCraft**. Model in its Design workspace; save there.
4. For a flow and heat study, switch to **Multiphysics** in SolidCraft: the Wizard sets the domain, fluid,
   boundaries and goals; **Run** solves; **Keep result** saves the run in the design. Back in the Lab, **Check
   again** lists the study with its runs.
5. Export for the simulation that needs the geometry:

   | For | Export | Use |
   |---|---|---|
   | a mechanism driven by firmware | **MJCF** | name the file as the model of a MuJoCo plant in the project |
   | a robot in a 3-D world | **URDF** | convert for Webots (`urdf2webots`) or load in another robot simulator |
   | another CAD, a mesher | **STEP** | exact geometry |
   | an FEM or field solver | **Analysis snapshot** | per body a welded mesh with named faces, the materials and parameters |

Exports land in `exports/<design>/` of the designs folder.

## An RF design as a 3-D model

1. In **RF / EMC**, **Design**, open a microstrip design such as the 2.4 GHz band-stop example. Under **Layout and
   files** press **3-D field study…**, then **Build the CAD design**.
2. **Run the field solver**. The circuit's curves appear dashed beside the field solver's.
3. **Show in Mechanical** opens the same design in the Mechanical workspace; **Open in SolidCraft** shows its bodies,
   ports and fields in 3-D.

For an enclosure, choose **A noise source in a CAD design**, give the two points the source sits between, run the study
and compare a clock with a limit. [RF / EMC](../lab/rf.md) lists every control and the limits of the method.

## The solver on the graphics card

In the folder of SolidCraft (`externals/solidcraft`), started from there and not from the companion's own folder:

```bash
cargo build --release --locked --features gpu,parallel --manifest-path companion/cfd-solvers-rs/Cargo.toml --target-dir target-gpu
```

The Lab takes this solver as soon as it is there. It needs a Vulkan driver, not CUDA.

- `target-gpu/release/cfd-solve cards` lists the cards. The best one is taken; `CFD_SOLVE_GPU=V100` names another.
- A case runs on the card when it has a `gpu` member. Its result `gpu_lattice.json` names the card and its speed: look there,
  because a test on the card also passes when there is none.
- Measured on a Tesla V100: the CT gantry of `examples/ct-scanner/01-gantry-cooling.json`, 2.4 million cells, 578 million cell
  updates a second, 5 minutes for 4 s of air. Its temperatures had not settled by then, and nothing of it is compared with a real gantry.

## How good is the flow solver { #how-good-is-the-flow-solver }

Checked against the table of Ghia, Ghia and Shin (1982) for a box of air whose lid slides, one of the
[CFD validation data sets](https://github.com/atrettel/cfd-validation-data-sets). The worst error of all their places (30 for each flow), in percent of the lid's speed, on 64 x 64 cells:

| Solver | Re 100 | Re 400 | Re 1000 |
|---|---|---|---|
| finite volumes, as a case gets it if it says nothing | 1.1 | 7.9 | 12.5 |
| finite volumes with `"bounded_convection": true` | 0.9 | 0.6 | 2.0 |
| on the graphics card (each cell 4 x 4 x 4 finer) | 1.6 | 2.1 | 2.7 |

!!! warning "Fast air on the processor"
    SolidCraft turns `bounded_convection` on by itself only when parts turn in the air. Other studies on the processor make vortices too weak. Use the
    graphics card for them, or put `"bounded_convection": true` into `config` of the case.

This is laminar flow without heat. Natural convection is among SolidCraft's own benchmarks; turbulence has not been compared with measurements.
All runs, the tables and the script: `examples/solidcraft/cfd-validation`.

## Loads from a run

A field solver wants a few numbers for each stretch of time, not every sample of a run. A **load case** has them. Say
which signal acts on what, in the Lab or in a file.

In the **Runs** tab choose the run and press **Load file…**. Each line is one signal: its statistic, a factor, the body in the 3-D
model and the quantity. The totals appear as you type. **Window** is the time of one row. **Save…** writes the `.json` and the `.csv`.

The same as a file, for the command line:

```yaml
window: 1.0            # seconds of one row; left out: the whole run is one row
loads:
- {signal: wiring.hotend_heat, statistic: energy, target: {body: heater_block}, quantity: power_w}
- {signal: wiring.plate_heat, statistic: energy, target: {body: bed}, quantity: power_w}
- {signal: controller.part_fan, statistic: mean, target: {fan: part_fan}, quantity: speed_fraction}
```

```bash
embeddyn mechatronics loadcase <run> printer-loads.yaml printer-loads.json
```

`<run>` is `latest`, the name you gave a run in the Runs tab, its id, or a telemetry file. Written are the `.json` and, with the rows, a `.csv` beside it.

| Statistic | It is |
|---|---|
| `energy` | the integral: joules of a power. Windows of any length add up to the same energy |
| `square` | the integral of the square; with the resistance as `scale`, the heat of a current |
| `mean`, `rms`, `min`, `max` | as they say |
| `pulses` | when it was on: start, seconds, mean and energy of each |

The **hash** in the file is made of the loads, the mapping and the design (`--design`), not of the run's name or date. The same
loads have the same hash.

## From a CT scan to its anode, and back

1. In the Lab, place **System › CT scanner twin** and run it for 20 s.
2. In the **Runs** tab press **Tube study…**, check the tube's voltage and press **Solve**. Or on the command line:

    ```bash
    embeddyn mechatronics anode-heat latest ct-anode
    ```

    The beam's times become exposures of a SolidCraft study. Two studies land in the design `ct-anode.sc`: the scan as it ran, and
    the same scan 24 times, which makes the anode as hot as a day's work does.
3. It prints how hot the focal spot, the anode and the housing get, and three values for the Lab's tube: `anode`, `glow_area` and
   `bearing`. **Use in the open project** sets them on every tube of the project; the command prints how to make a new CT with them.

One scan is 120 kV x 250 mA x 6 s = 180 kJ. With the anode of the example the focal spot reaches about 1260 °C and the anode 68 °C.
The Lab's tube with the fitted values followed scans at 200 mA, which it was not fitted to, within 1 % of the rise.

**The anode is an example**, a 200 mm disc of tungsten, molybdenum and graphite. The CT's own default is a far smaller one (350 J/K
instead of about 4150). For your tube, give its data with `--tube tube.yaml`: `anode`, `focal_spot_m`, `housing`, `ambient_c`, as in
`TUBE` of `embeddyn/mechatronics/gui/fieldlink.py`. The fit is as good as this data; it is no measurement.

## Without the GUI

```python
from embeddyn.mechatronics.gui.mechanical import Mechanical

studio = Mechanical()
studio.create("bracket", "externals/solidcraft/examples/bracket.json")   # a command script builds it
print(studio.inspect("bracket.sc")["total"]["mass_g"])
print(studio.export("bracket.sc", "mjcf")["file"])
```

While a window is open, `studio.request("engine.execute", {"command": "multiphysics.study.list", "params": {}})`
runs any SolidCraft command in it.

## What is not connected yet

- A Lab project does not name a design: the link from an exported MJCF or URDF to a plant is made by hand.
- Flow and heat studies are started in the SolidCraft window. From the Lab run the study of a tube's anode and antenna studies.
- Results of a flow study do not flow back into a Lab run by themselves. The printer's fan was fitted by hand
  ([how](../machines/printer/index.md#how-the-fan-cools-the-hotend)). Those of an anode
  study do, as values that you set. An antenna study's do as well: its S-parameters and the estimated temperature go back into the RF design.
