# Lecture 9 — Mechanics: MuJoCo and SolidCraft

Multibody plants, gearboxes, the 3-D view and the CAD behind them: a MuJoCo model as one instance of the
co-simulation, how the motor and the gear stay in the project, and where SolidCraft's designs and studies come in.

<video controls preload="metadata" width="100%" src="video/lecture-09.mp4">
  <track kind="subtitles" srclang="en" label="English" src="video/lecture-09.vtt" default>
</video>

**Slides:** [HTML](slides.html) (arrow keys, `N` shows the notes) · [PDF](slides.pdf) ·
[source](https://github.com/xsession/embeddyn/blob/main/docs/lectures/09-mechanics/slides.md)

## You will learn

- how an **MJCF** file becomes a plant (`backend: mujoco`), and how **model addresses** (`ctrl:`, `qfrc:`, `qpos:`,
  `qvel:`, `sensor:`, `xpos:`) map to signals;
- why the winding and the **gear ratio** stay in the project, and how one parameter feeds the torque out and the
  speed back;
- what `--mock` does to a mechanical instance, and how to give its 1-DOF stand-in the MJCF's inertia and damping so
  the two agree;
- the Lab's **3-D view**, SolidCraft's **exports** (MJCF, URDF, SDF, STEP) and, at overview level, its
  **Multiphysics** studies.

**Needs:** the `mujoco` Python package (`pip install mujoco`). Without it the projects of this lecture run with
`--mock`, where a 1-DOF rotor with the table's inertia and damping takes MuJoCo's place.

## Example: a rotary table

`examples/lectures/09-mechanics/turntable.yaml` — `turntable.xml` is a 0.25 m, 4 kg plate on a vertical hinge (bearing
damping 0.05 N·m·s/rad) with a 2 kg fixture 0.2 m off the axis. The built-in mock firmware runs a speed PI, the mock
electrical instance is the averaged winding of lecture 8 (24 V, 2 Ω, 0.08 N·m/A), and a 15:1 gearbox is two pairs of
couplings on the parameter `gear.ratio`. The set point steps to 10 rad/s at 50 ms; a 1.5 N·m load arrives at 0.6 s.

```bash
embeddyn mechatronics run examples/lectures/09-mechanics/turntable.yaml -o table.csv
embeddyn mechatronics run examples/lectures/09-mechanics/turntable.yaml --mock          # the 1-DOF stand-in
embeddyn lab examples/lectures/09-mechanics/turntable.yaml
```

| Metric | MuJoCo | `--mock` |
|---|---|---|
| `speed.settling_time` (±2 % of 10 rad/s) | 0.2615 s | 0.2615 s |
| `speed.overshoot` | 0.59 % | 0.58 % |
| `loaded.min` (speed under 1.5 N·m) | 9.794 rad/s | 9.794 rad/s |
| `current.peak` | 11.79 A | 11.79 A |
| `load_current.mean` (0.8–1.0 s) | 1.732 A | 1.732 A |
| `energy.integral` | 51.92 J | 51.92 J |
| `table.fixture_acc_x` (accelerometer on the fixture, 10 rad/s) | −20.0 m/s² | — (no MuJoCo) |
| run time (1 s simulated) | about 2 s | about 1.5 s |

The stand-in agrees with MuJoCo because the project gives it the same inertia about the axis (0.2062 kg·m², which
is also the mass matrix MuJoCo computes for `turntable.xml`) and damping. The scenario (settling ≤ 0.4 s, overshoot
≤ 5 %, speed under load ≥ 9 rad/s) passes both ways; the test of the lecture series runs it with `--mock`. Only MuJoCo
gives the fixture's accelerometer (ω²·r = 20 m/s²) and its position.

The gear ratio is a parameter, so you can try others without editing the file:

```bash
embeddyn mechatronics run examples/lectures/09-mechanics/turntable.yaml --parameter-overrides '{"gear.ratio": 25}'
```

The arm of [Tutorial 3](../../tutorials/mujoco-arm.md) shows the opposite case: `mujoco-arm.yaml` names its own
signals and puts Python plants in core domains, so with `--mock` all of them are replaced and its metrics read 0
(`lift.final_value` 0.0 instead of 1.203 rad).

## Homework: a gearbox for the rotary table

`examples/lectures/09-mechanics/homework/` — the table with a 40:1 gearbox never gets to 10 rad/s. Work out the
smallest and the largest ratio that meet the settling time, the speed under a 1.5 and a 2.5 N·m cutting force and a
2.5 A limit on the motor current, then choose one and check it with `verify`. The checks pass or fail the same with
MuJoCo and with `--mock`. The task is in the folder's `README.md`; a solution for instructors is in
`homework/solution/`.

## Read more

- [Tutorial 3: a robot arm in MuJoCo](../../tutorials/mujoco-arm.md)
- [MuJoCo multibody physics](../../reference/mujoco.md) — configuration, addresses, the drive, determinism
- [Theory: mechanics and plants](../../theory/mechanics.md) — who owns the motor, Webots, choosing a model
- [SolidCraft](../../tools/solidcraft.md), the [Mechanical workspace](../../reference/lab.md#mechanical-workspace) and
  [SolidCraft Multiphysics](../../tools/solidcraft-multiphysics.md)
- [Mechanical design and physical simulation](../../guides/mechanical-multiphysics.md)
