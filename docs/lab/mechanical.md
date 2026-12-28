# Mechanical

Model the 3-D side of your product in SolidCraft, inside the Lab, and export it for the simulators.

| | |
|---|---|
| **Open it** | the **Mechanical** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/solidcraft` submodule and Rust: the Lab builds SolidCraft by itself, once. A browser with WebGPU or WebGL 2. Multiphysics studies also need the companion solver; the side panel shows its command |
| **Works on** | `.sc` designs and STEP files in the designs folder (`EMBEDDYN_MECHANICAL_HOME`, by default `~/.local/share/embeddyn/mechanical`); exports go to `exports/<design>/` there |

![SolidCraft in the Mechanical workspace, with the designs and the measures beside it](../images/lab-mechanical.png)

The tab holds [SolidCraft](../tools/solidcraft.md) itself, a parametric 3-D CAD program: the ribbon, sketches, features,
the timeline, assemblies, drawings and the Multiphysics workspace, compiled to run in the browser. **Open** and
**Save** there work on the Lab's designs folder. The side panel lists the designs, shows their mass and studies, runs
the studies and writes the exports; it reads the saved file through the headless `solidcraft-cli`.

## When to use it

- You design an enclosure, a bracket or a mechanism for your board.
- You need the mass of an enclosure or a mechanism for a plant model.
- You modelled a mechanism and want firmware to drive it in MuJoCo, Webots or Gazebo.
- You want to check the airflow and heat of an enclosure with a Multiphysics study.
- An FEM or field solver elsewhere needs the geometry.

## Your first five minutes

1. Open the Lab and click **Mechanical**. The first time, the Lab builds SolidCraft (the pill says *setting up…*). This
   takes many minutes, for the program's own window and again for the tab; later it starts in some seconds.
2. Press **＋ New design**, type a name and press Enter. The empty design opens in SolidCraft.
3. Press **New Sketch** and click the horizontal plane at the origin. Press **Rectangle**, click the origin and then a
   second corner, and press **Finish Sketch**.
4. Press **Extrude**, type `5` and press Enter. You have a plate 5 mm thick. The design has a **●** in the list now: it is
   not saved.
5. Press **Ctrl+S**. The side panel follows the saved file: Bodies, Features, Volume, Surface, Mass and Parameters, then
   the mass and material of each body.
6. Under **Export for the other engines**, press **STEP**. A line below says where the file was written.
7. For a study, press **Add file…** and choose `externals/solidcraft/examples/electronics-enclosure-airflow.sc`. Under
   **Multiphysics studies** press **Run**: it is solved on this computer, the results are written into the design, and
   SolidCraft shows the new file.

## What is on the screen

| Control | What it does |
|---|---|
| **Designs** | the designs and STEP files of the designs folder; click one to open it. Each opens as a tab of its own in SolidCraft, so changes in another one are not lost |
| **＋ New design** | a new, empty design in the designs folder |
| **Add file…** | copies a design (`.sc`) or a STEP file from this computer into the designs folder |
| **Side panel** | shows or hides the panel, to give SolidCraft the whole width |
| **Own window** | opens the selected design in SolidCraft's native window; **■ Close window** closes it |
| **Check again** | looks for SolidCraft and the designs again |
| **Run**, **Stop** | solves a study of the selected design with the companion solver, or ends it |
| **Setup** | where SolidCraft is, what of it is built, and the designs folder |
| **Export for the other engines** | one button per format, see below |

A STEP file opens as a new design; **Save** then asks for a name.

| Export | For |
|---|---|
| **STEP** | exact geometry for other CAD and for meshing |
| **GLB** | a mesh with colours for 3-D views |
| **STL** | a mesh for printing and simple solvers |
| **URDF** | links and joints for robot simulators (Webots, ROS) |
| **MJCF** | bodies and joints for MuJoCo: a plant of the Lab |
| **SDF** | links and joints for Gazebo |
| **Analysis snapshot** | a welded mesh per body with named faces, materials and parameters, for an FEM, EM or RF solver |

## Good to know

- **Two places, one file.** A save never writes over a change made elsewhere (the own window, a study, another browser
  tab). SolidCraft then says so and keeps your changes; use **Save As** under another name. A design without unsaved
  changes is simply shown anew.
- **Solving.** A browser cannot start the native solver, so studies are run with **Run** in the side panel, not with the
  Run button inside SolidCraft's Multiphysics workspace.
- **"This browser cannot draw 3-D".** SolidCraft needs WebGL 2 or WebGPU. The browser panes of some editors and apps have
  neither, and a browser with graphics acceleration switched off has none. The tab then shows the design's picture and two
  buttons: **Open in my web browser** and **Open SolidCraft's own window**.
- **Large models.** The tab has at most 4 GB of memory and is slower than the native program. For large assemblies use
  **Own window**.
- **Not in the tab:** plugins, the AI assistant and other parts that start programs on the computer. They are in the own
  window.
- Closing the browser with unsaved changes asks first; SolidCraft also keeps an automatic copy in the browser and offers
  it at the next start.

## A look at the tab

In the picture at the top (the sensor enclosure of SolidCraft's examples), the side panel at the left is the Lab's. It shows the bodies, volume and mass of the saved file, and the exports.
Everything else is SolidCraft: the ribbon with its tabs, the **Browser** with bodies, sketches and features, and the
**History** at the bottom. Drag the marker in the history back to see the part as it was before a feature, or
double-click a feature to change its values.

## How it connects to the rest

- **To the co-simulation.** Export **MJCF** and name the file as the model of a
  [MuJoCo plant](../reference/mujoco.md). The firmware of your project then moves the mechanism you drew. Build
  the project in [Design](design.md).
- **To a plant's numbers.** The mass in the table is what a hand-written plant needs.
- **From the harness.** The **3-D** link of a BOM line in [Harness](harness.md) opens this tab.
- **Without the GUI.** `embeddyn.mechatronics.gui.mechanical.Mechanical` in Python, or `GET /api/mechanical` and
  `POST /api/mechanical/new`, `add`, `inspect`, `export`, `open`, `close`, `web`.

## Go deeper

- [Mechanical workspace](../reference/lab.md#mechanical-workspace) in the Lab reference: variables, API and the
  control channel.
- [SolidCraft](../tools/solidcraft.md) and [SolidCraft Multiphysics](../tools/solidcraft-multiphysics.md): the
  tool itself.
- Guide: [Mechanical design and physical simulation](../guides/mechanical-multiphysics.md).
- [Lecture 9: Mechanics, MuJoCo and SolidCraft](../lectures/09-mechanics/index.md).
- Tutorial: [A robot arm in MuJoCo](../tutorials/mujoco-arm.md).
