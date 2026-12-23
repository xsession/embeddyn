# Mechanical

Keep the 3-D designs of your product, read their mass, and export them for the simulators.

| | |
|---|---|
| **Open it** | the **Mechanical** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/solidcraft` submodule, built once with Rust 1.95 or newer (`cargo build --release -p solidcraft -p solidcraft-cli`). Multiphysics studies also need the companion flow solver. The side panel shows the exact commands |
| **Works on** | `.sc` designs and STEP files in the designs folder (`EMBEDDYN_MECHANICAL_HOME`, by default `~/.local/share/embeddyn/mechanical`); exports go to `exports/<design>/` there |

![The Mechanical workspace with a design, its mass and its exports](../images/lab-mechanical.png)

The tool behind this tab is [SolidCraft](../tools/solidcraft.md), a parametric 3-D CAD program. Unlike the other
tool tabs, it is **not** shown in a frame: SolidCraft is a native program with its own window. This tab is the
Lab's side of it. It lists your designs, shows what is in them and exports them. Everything it shows comes from the
headless `solidcraft-cli`, so it works while the window is closed.

## When to use it

- You need the mass of an enclosure or a mechanism for a plant model.
- You modelled a mechanism and want firmware to drive it in MuJoCo, Webots or Gazebo.
- You want to check the airflow and heat of an enclosure with a Multiphysics study.
- An FEM or field solver elsewhere needs the geometry.

## Your first five minutes

The example is `externals/solidcraft/examples/electronics-enclosure-airflow.sc`, which comes with the submodule.

1. Open the Lab and click **Mechanical**. The pill says `ready`. With `not built yet`, the Lab is building SolidCraft itself
   (a first build takes several minutes; the pill says *setting up…*); it needs Rust on the computer.
2. Press **Add file…** and choose the example. It is copied into the designs folder and appears under **Designs**.
3. Click it. You see a preview picture and a table: Bodies, Features, Volume, Surface, Mass and Parameters, then
   the mass and material of each body.
4. Look at **Multiphysics studies**: each study saved in the design, and how many of its runs are complete.
5. Under **Export for the other engines**, press **STEP**. A line below says where the file was written.
6. Press **▶ Open in SolidCraft**. The SolidCraft window opens on the design, and the pill says `window open`.
   Model there, save there, then come back to this tab. **■ Close window** closes it; unsaved changes are lost.

## What is on the screen

| Control | What it does |
|---|---|
| **Designs** | the designs and STEP files of the designs folder; click one to inspect it |
| **＋ New design** | a new, empty design in the designs folder |
| **Add file…** | copies a design (`.sc`) or a STEP file from this computer into the designs folder |
| **▶ Open in SolidCraft** | opens the selected design in the SolidCraft window |
| **■ Close window** | closes the SolidCraft window |
| **Check again** | looks for SolidCraft and the designs again |
| **Setup** | where SolidCraft is, whether the Window, the CLI and the Flow solver are built, and the designs folder |
| **Export for the other engines** | one button per format, see below |

| Export | For |
|---|---|
| **STEP** | exact geometry for other CAD and for meshing |
| **GLB** | a mesh with colours for 3-D views |
| **STL** | a mesh for printing and simple solvers |
| **URDF** | links and joints for robot simulators (Webots, ROS) |
| **MJCF** | bodies and joints for MuJoCo: a plant of the Lab |
| **SDF** | links and joints for Gazebo |
| **Analysis snapshot** | a welded mesh per body with named faces, materials and parameters, for an FEM, EM or RF solver |

## How it connects to the rest

- **To the co-simulation.** Export **MJCF** and name the file as the model of a
  [MuJoCo plant](../reference/mujoco.md). The firmware of your project then moves the mechanism you drew. Build
  the project in [Design](design.md).
- **To a plant's numbers.** The mass in the table is what a hand-written plant needs.
- **From the harness.** The **3-D** link of a BOM line in [Harness](harness.md) opens this tab.
- **Without the GUI.** `embeddyn.mechatronics.gui.mechanical.Mechanical` in Python, or `GET /api/mechanical` and
  `POST /api/mechanical/new`, `add`, `inspect`, `export`, `open`, `close`.

## Go deeper

- [Mechanical workspace](../reference/lab.md#mechanical-workspace) in the Lab reference: variables, API and the
  control channel.
- [SolidCraft](../tools/solidcraft.md) and [SolidCraft Multiphysics](../tools/solidcraft-multiphysics.md): the
  tool itself.
- Guide: [Mechanical design and physical simulation](../guides/mechanical-multiphysics.md).
- [Lecture 9: Mechanics, MuJoCo and SolidCraft](../lectures/09-mechanics/index.md).
- Tutorial: [A robot arm in MuJoCo](../tutorials/mujoco-arm.md).
