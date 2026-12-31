# Machines

Whole machines run in the Lab: body, motors, electronics, firmware, cables, and what the machine makes. Three of them on
video, recorded from the running Lab. Nothing in the pictures is an animation: the joints are worked out by a physics
engine, and the firmware runs in an emulator.

**Have a machine of your own?** [Import it from its CAD](import.md).

## A robot cat that walks

Thirteen hobby servos, 20 cables, and a camera whose picture an emulated STM32H747 reads to find a red ball.
[More about the cat](robot-cat/index.md)

<figure class="video" markdown="span">
<video id="vid-cat" controls preload="metadata" poster="video/robot-cat-poster.jpg">
<source src="video/robot-cat.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/robot-cat.vtt">
</video>
<figcaption>32 s · 2.5 MB · no sound · <a href="video/robot-cat.mp4" download>MP4</a></figcaption>
</figure>

## A 3-D printer that prints

The Voron V0.2, an open-source printer. Klipper homes it, heats it and prints a small tag. [More about the printer](printer/index.md)

<figure class="video" markdown="span">
<video id="vid-printer" controls preload="metadata" poster="video/printer-poster.jpg">
<source src="video/printer.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/printer.vtt">
</video>
<figcaption>20 s · 1.1 MB · no sound · <a href="video/printer.mp4" download>MP4</a></figcaption>
</figure>

## A laser cutter that cuts wood

The OLSK Small Laser, an open-source CO2 cutter. grblHAL engraves a rosette into plywood and cuts the coaster out.
[More about the laser cutter](laser-cutter/index.md)

<figure class="video" markdown="span">
<video id="vid-laser" controls preload="metadata" poster="video/laser-cutter-poster.jpg">
<source src="video/laser-cutter.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/laser-cutter.vtt">
</video>
<figcaption>22 s · 1.3 MB · no sound · <a href="video/laser-cutter.mp4" download>MP4</a></figcaption>
</figure>

The videos show machine time: the computer needs longer. A second of the printer or the laser cutter takes it about two
to three.

## All machines

Each one is a start in **＋ Add component… › System**. To run one without building it first, take **Open ▾ › Complete projects**: ready
projects with their firmware, jobs and CAD, from `examples/mechatronics/projects`. The printer there still needs Klipper's host program.

| Machine | What it does | Firmware in it | Needs |
|---|---|---|---|
| **Robot cat** | trots, holds a heading | none | MuJoCo |
| **Servo cat with cables** | the same on hobby servos; its cables age | none | MuJoCo |
| **[Servo cat that follows a ball](robot-cat/index.md)** | sees a ball and walks to it | STM32H747 | MuJoCo, Renode |
| **[3-D printer with Klipper](printer/index.md)** | homes, heats, prints | STM32F407 with Klipper | MuJoCo, Renode, a build of Klipper |
| **[Laser cutter with grblHAL](laser-cutter/index.md)** | homes, engraves, cuts | STM32F446 with grblHAL | MuJoCo, Renode, a build of grblHAL |
| **[Small CNC with grblHAL](small-cnc/index.md)** | homes, mills a plate with a pocket and holes | STM32F446 with grblHAL | MuJoCo, Renode, a build of grblHAL for milling |
| **[3-, 4- and 5-axis mill with grblHAL](mills/index.md)** | mill the same valve body in seven, two and one clampings | STM32F446 with grblHAL | MuJoCo, Renode, builds of grblHAL |
| **[Haptic panel with its firmware](haptic-panel/index.md)** | raises keys, waves and letters under a finger | STM32F405 | MuJoCo, Renode |
| **[Winch crane, excavator arm with levers](../lab/builder.md#gears-ropes-springs)** | lift, swing and dig by hand, with the force in every gear, rope and bearing | none | MuJoCo |
| **Humanoid robot** | stands, squats, waves. It does not walk | none | MuJoCo, ngspice |
| **CT scanner twin** | a helical scan, and a worn X-ray tube that a monitor tells from a good one | none | MuJoCo |
| **Robot arm with firmware** | three joints, two of them with a controller each | 2 × STM32L476 | MuJoCo, Renode |
| **Joint with firmware**, **Joint as a model** | one joint of that arm, both ways | STM32L476, none | Renode for the first |
| **Boards on a serial line** | two boards that talk to each other | 2 × STM32F405 | Renode |

One more is only a project in that menu, `examples/mechatronics/laptop-cooling`: [a quieter laptop](laptop-cooling/index.md), two simulated blowers and the
firmware that controls them.

![The humanoid robot in the Lab's 3-D view](../images/machine-humanoid.png)

![The CT scanner as a digital twin](../images/machine-ct.png)

## Start one

1. Open the Lab with `./run.sh`, tab **Design**.
2. Press **＋ Add component…**, choose **System** and the machine.
3. Press **Add to the schematic**. All its parts are placed, wired and grouped.
4. Press **3-D view**, then **Run**. **Follow** keeps a machine that walks in sight.

Or without the window:

```bash
embeddyn mechatronics machine list
embeddyn mechatronics machine new "Servo cat with cables" cat.yaml
embeddyn mechatronics run cat.yaml
```

## Go deeper

- Build your own: [Build a whole machine](../lab/builder.md#build-a-whole-machine) and [the mechanism editor](../lab/builder.md#the-mechanism-editor).
- Lay its cables: [Cables over the joints](../lab/builder.md#cables-over-the-joints) and [by hand in 3-D](../lab/harness.md#the-cables-of-a-machine-by-hand).
- All that came with them: [What is new in the Lab](../lab/whats-new.md).
