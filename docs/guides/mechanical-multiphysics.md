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
| Flow and heat (CFD): airflow through an enclosure, fans (on a boundary or inside), porous zones, rotating regions, heat sources, conjugate heat | SolidCraft's Multiphysics workspace with the `cfd-solve` companion; the study and its results are saved in the design | works: laminar finite-volume incompressible flow on a box grid of at most 32 768 cells, single CPU thread |
| Natural convection | the same, with **Natural convection** on: buoyancy (Boussinesq) with flow and temperature solved together in time | works |
| Dust and climate | the same: particles followed through the settled flow to where they deposit; a year of weather as one study per condition | works |
| Rigid bodies, joints, contacts | SolidCraft assemblies and motion studies; exported as MJCF to the Lab's MuJoCo plant or as URDF to Webots, where firmware and circuits act on it | works |
| Circuits and firmware | the Lab: ngspice, Renode | works, independent of the CAD |
| Full-wave electromagnetics: antennas, microstrip copper, emission of a noise source | SolidCraft's antenna study with the `cfd-solve` companion, set up from the Lab's RF / EMC workspace (**3-D field**) or in SolidCraft | works: box grid of at most 4 million cells, no lumped parts |
| RF circuits, matching, measured spectra | the Lab's RF / EMC workspace | works on its own models |
| Structural FEM (stress, modes) | no solver in either tool | not available; the STEP file and the analysis snapshot are the hand-over to an external solver |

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
- Flow and heat studies are started in the SolidCraft window, not from the Lab. Antenna studies run from both.
- Results of a flow study do not flow back into a Lab run (a temperature into a component model, for one). An antenna
  study's results do: its S-parameters and the estimated temperature go back into the RF design.
