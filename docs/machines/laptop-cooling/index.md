# A quieter laptop

The cooling of a 15-inch gaming laptop after the Lenovo Legion Y530: CPU and GPU on shared heat pipes, two stacks of fins, two
blowers, and a fan controller that runs real firmware on an emulated STM32L476. The fans' air and noise come from
[flow simulations](../../lab/fan.md) of their blades and chamber.

![The laptop from below in the 3-D view: two blowers, copper heat pipes over the board, drive and battery](img/laptop.png)

## Try it

1. In [Design](../../lab/design.md), press **Open ▾ › Open a project file…** and choose
   `examples/mechatronics/laptop-cooling/laptop-cooling.yaml`.
2. Press **▶ Run** and open the **3-D view**.
3. Move the sliders while it runs.

| Slider | What it does |
|---|---|
| **cpu power**, **gpu power** | the heat to get rid of (W) |
| **room** | temperature of the room |
| **blocked** | share of the grille below that is covered, as on a blanket |
| **quiet** | 1: the quiet control. 0: a table of fan steps |
| **cpu target**, **gpu target** | how warm the quiet control lets them get (°C) |
| **apart** | rpm between the two fans, so that their tones do not beat |

## What the quiet control gains

![Noise and CPU temperature over ten minutes, table and quiet control, in a game and at full load](img/table-and-quiet.png)

After ten minutes, with the firmware on the emulated chip:

| | Table | Quiet control |
|---|---|---|
| Game: noise | 40.0 dB(A) | **29.8 dB(A)** |
| Game: CPU, GPU | 76, 65 °C | 83, 72 °C |
| Full load: noise | 49.6 dB(A) | **47.0 dB(A)** |
| Full load: CPU, GPU | 89, 65 °C | 91, 66 °C |

In a game the silence is paid for with 7 °C. Set the targets lower for cooler processors and more noise. At full load the cooling is near its
limit, and there only a better fan helps.

The table is drawn through two published measurements of the Y530. It is not Lenovo's own.

## Put in another fan

In the [Fan tab](../../lab/fan.md), choose a fan and press **Use in a laptop**. It writes the fan's flow, power and noise into
`laptop.json`. The firmware is in `firmware/laptop-ec`: change `main.c` and run `make` there.

## Where the numbers come from

| Number | Source |
|---|---|
| CPU 90 °C and GPU 67 °C at full load; 75 and 63 °C in a game; 49.6 and 40 dB(A) | [Notebookcheck's review](https://www.notebookcheck.net/Lenovo-Legion-Y530-Core-i5-8300H-GTX-1050-Ti-Laptop-Review.317420.0.html) |
| fan's flow, power and noise | simulated, on a grid of 0.25 mm |
| fan's shape | **estimated** from photos |
| resistances of the heat pipes, gap of the fins, loss through the case | **fitted**, so that the four temperatures come out within 2 °C |
| power of CPU and GPU | worked out from the measured power at the wall, with **assumed** losses |
| microphone 0.35 m from the fans, room of 25 dB(A) | **assumed** |

## What it does not do

- The motors' and bearings' own noise, and the case that hums along, are missing.
- The four temperatures were used for the fit, so they cannot prove the model right. Other loads are predictions.
- A processor that gets slower when it is hot is not modelled: its power stays what the slider says.
