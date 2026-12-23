# Getting started

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/solidcraft/docs/multiphysics-site/docs/getting-started.md. Do not edit here. -->
!!! info "This page belongs to SolidCraft CAD"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/multiphysics-site/docs/getting-started.md`](https://github.com/xsession/solidcraft/blob/b5530220c62fdc530b2382be88d96bd451a92417/docs/multiphysics-site/docs/getting-started.md). To change it, change it there.


## What you need

- **SolidCraft**, built from source or installed.
- **The solver companion**, `cfd-solve`, from *cfd-solvers-rs* 0.19.0. It is a separate
  program that SolidCraft starts for each run; it is not linked into SolidCraft. Without it you
  can still set up studies, check them, export their cases and read results kept in a design,
  but not run new ones.

The complete source archive holds the companion in `companion/cfd-solvers-rs`. The scripts
`scripts/run-multiphysics.sh` (Linux, macOS) and `scripts\run-multiphysics.bat` (Windows) build
it and start SolidCraft with its path set.

To start them yourself, tell SolidCraft where the companion is:

=== "Linux and macOS"

    ```sh
    export SOLIDCRAFT_CFD_SOLVE=/absolute/path/to/cfd-solve
    solidcraft
    ```

=== "Windows"

    ```powershell
    $env:SOLIDCRAFT_CFD_SOLVE = 'C:\tools\cfd-solve.exe'
    solidcraft
    ```

A `cfd-solve` on your `PATH` is found as well. A run may take up to two hours before
SolidCraft stops it (you can stop one sooner from the Monitor at any time);
`SOLIDCRAFT_CFD_TIMEOUT_S` sets another limit, in seconds, up to a week. The browser version of SolidCraft prepares and
checks studies but cannot start a local program.

## Open the workspace

Choose **Multiphysics** in the workspace menu at the top left. The workspace has:

![The Multiphysics workspace with the example study](assets/docs-multiphysics-site-docs-images-workspace.png)

| Area | What it holds |
|---|---|
| **Ribbon** (Flow analysis tab) | Project (Wizard, New project, Model study, Settings, Domain), Insert, Mesh, Solve (Run, Monitor, Stop), Results, Tools (Check, Library), Help |
| **Analysis tree** (left) | Every study of the design. The active one opens into Input data (domain, materials, conditions, goals, mesh, **Parts**) and Results (the loaded run's plots and tables) |
| **Graphics window** (centre) | The design, with the study's domain, conditions and results drawn on it |
| **Property panel** (right) | The settings of the tree node you picked |
| **Status bar** | What the solver is doing, and the last notice |

Picking a node in the tree opens its panel; picking a part in the tree, the component table or
the 3-D view picks it in all three.

## Try the example

The example design used by the tutorials is
[`board-in-duct.sc`](https://github.com/xsession/solidcraft/blob/b5530220c62fdc530b2382be88d96bd451a92417/docs/multiphysics-site/docs/examples/board-in-duct.sc). Open it with **File › Open**, switch to
Multiphysics and pick **Parts** in the tree. It already holds two runs, so every results page
works without the solver.

Next: [Tutorial 1, a board in a duct](multiphysics-site-docs-tutorials-board-in-duct.md), builds the same design from
nothing.
