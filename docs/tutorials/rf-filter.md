# 14 · An RF filter from specification to copper

**Goal:** take a 1 GHz low-pass filter from a written specification to a tuned design that survives 5 % parts, and
export it for a network analyser and a SPICE simulator.

**You need:** the `rf` extra (`pip install -e ".[rf]"`: NumPy and SciPy). No simulator, no hardware.

**Time:** about 20 minutes. **Builds on:** nothing; this tutorial stands alone.

## The idea

An RF design in embeddyn is one small YAML file, `<id>.rf.yaml`. It holds the parts, the ports, the frequency sweep,
the **variables** you allow to move and the **goals** the response must meet. The Lab draws it and plots it; a script
can read the same file. Everything in this tutorial works both ways.

![An RF design from specification to copper](../diagrams/rf-flow.drawio.svg)

## Step 1 — read the design

The example ships with embeddyn: `embeddyn/rf/design/examples/lowpass_1ghz.rf.yaml`.

```yaml
name: Low-pass filter, 1 GHz
z0: 50
sweep: {start: 50M, stop: 4G, points: 301}
tolerance: {L: 5, C: 5}                       # per cent, for the yield analysis
variables:
  Cend: {value: 3.3p, min: 1p, max: 8p}       # the optimiser may move these
  Cmid: {value: 6p, min: 2p, max: 12p}
  Lser: {value: 7.5n, min: 3n, max: 15n}
ports: [{node: in}, {node: out}]
parts:
  - {id: C1, type: C, nodes: [in, '0'], c: Cend, q: 300}
  - {id: L1, type: L, nodes: [in, mid], l: Lser, q: 45}
  # ... seven parts in all: a fifth-order elliptic ladder
goals:
  - {measure: s21_db, op: '>', from: 50M, to: 0.9G, value: -1.2}   # pass band: lose less than 1.2 dB
  - {measure: s11_db, op: '<', from: 50M, to: 0.9G, value: -12}    # pass band: reflect less than -12 dB
  - {measure: s21_db, op: '<', from: 1.8G, to: 3G, value: -30}     # stop band: at least 30 dB down
```

Three things to notice:

* Values are written as an engineer writes them: `3.3p`, `7.5n`, `0.9G`.
* A part value can be a **variable name** (`c: Cend`). Two parts that share a name stay equal, so the filter stays
  symmetric.
* The **goals are the specification**. They are checked after every simulation.

## Step 2 — simulate and check the goals

In the Lab: open **RF / EMC** (Alt+3), choose the mode **Design**, and pick *Low-pass filter, 1 GHz* in the
**Design** list.

![The low-pass example in the Lab: one goal is red](../images/lab-rf-design.png)

The red goal in the **Goals** table is the one that is missed. The same from Python:

```python
import yaml
from embeddyn.rf.design import service

design = yaml.safe_load(open("embeddyn/rf/design/examples/lowpass_1ghz.rf.yaml"))
result = service.simulate(design)
for goal in result["goals"]:
    print(goal["measure"], goal["op"], goal["value"], "worst", round(goal["worst"], 2), "met" if goal["met"] else "NOT MET")
```

```text
s21_db > -1.2 worst -0.7 met
s11_db < -12.0 worst -11.63 NOT MET
s21_db < -30.0 worst -48.54 met
```

The filter passes and stops as it should, but it reflects too much: the worst return loss in the pass band is
−11.63 dB, and the specification asks for −12 dB. The stop band has 18 dB to spare. That spare room is what the
optimiser will trade.

!!! question "Before you go on"
    Which variable would you change by hand, and in which direction? Try it in the Lab with a slider. You will see
    that improving the match at one frequency spoils it at another; that is why the next step exists.

## Step 3 — let the optimiser move the variables

In the Lab press **Optimise**. In Python:

```python
found = service.act("optimise", design)
print(found["variables"], "runs:", found["runs"], "margin:", found["margin"])
```

```text
{'Cend': '2.3237p', 'Cmid': '4.969p', 'Lser': '7.6844n'} runs: 301 margin: 0.4
```

![Before and after Optimise in the Lab](../images/lab-rf-optimise.gif)

| Goal | Before | After |
|---|---|---|
| pass band loss (> −1.2 dB) | −0.70 dB | −0.56 dB |
| pass band reflection (< −12 dB) | −11.63 dB, **not met** | −16.80 dB |
| stop band (< −30 dB) | −48.54 dB | −42.29 dB |

Every goal is now met. The optimiser gave away 6 dB of stop band, which nobody needed, and bought 5 dB of match.
It also did not stop at the limit: it aimed inside the goals (`margin`), so that small part errors do not break them.

## Step 4 — will it survive real parts?

A design that meets its goals with exact values may fail with 5 % capacitors. The yield analysis builds the filter
200 times with random part values inside the `tolerance:` and counts how many meet every goal.

```python
import copy
tuned = copy.deepcopy(design)
for name, value in found["variables"].items():
    tuned["variables"][name]["value"] = value

for label, d in (("before", design), ("after", tuned)):
    y = service.act("yield", d, {"runs": 200})
    print(label, f"{y['yield']:.1%}", [f"{x:.1%}" for x in y["interval"]])
```

```text
before 5.5% ['3.1%', '9.6%']
after 100.0% ['98.1%', '100.0%']
```

![The Yield tab after the optimisation: every random circuit stays inside the goals](../images/lab-rf-yield.png)

Read this carefully, because it is the point of the tutorial:

* **Before:** only about one filter in twenty would pass. The nominal design missed its goal by 0.4 dB, and almost
  every random build misses it too.
* **After:** all 200 pass. The interval says what 200 samples can prove: the true yield is at least 98 %.
* For a design that loses some builds, `y["culprits"]` names the parts whose spread goes with the failures. For the
  first design it names `C2` and `L1`.

## Step 5 — export

```python
for kind in ("touchstone", "spice"):
    out = service.act("export", tuned, {"format": kind})
    open(out["file"], "w").write(out["text"])
    print(out["file"])
```

In the Lab the exports are on the tab **Layout and files**:

![Layout and files](../images/lab-rf-layout.png)

The Touchstone file (`.s2p`) is what a network analyser writes, so you can lay the simulation over a measurement.
The SPICE file runs in ngspice. A design made of microstrip parts also exports copper: `kicad`, `dxf`, `gerber`,
`drill`, and `openems` for a full-wave check.

## Step 6 — start from a specification instead

You do not have to draw the first circuit. The synthesis tools make one from numbers:

```python
ladder = service.tool("filter", {"kind": "lumped", "shape": "chebyshev", "band": "lowpass",
                                 "f1": "1G", "ripple": 0.1, "stop": 40, "stop_f": "2G"})
print("order", ladder["order"], [p["id"] for p in ladder["parts"]])
```

```text
order 7 ['C1', 'L1', 'C2', 'L2', 'C3', 'L3', 'C4']
```

A Chebyshev ladder needs order 7 for 40 dB at 2 GHz. The elliptic filter of this tutorial reaches its stop band
with order 5, because the two small capacitors across its inductors (`Ct1`, `Ct2`) put zeros into the stop band. Other tools: `match` (matching networks between two impedances), `line` (width of a line for an
impedance), `transformer`, `budget`, `link`, `radar`, `array` and `spurs`. For example, a 50 Ω microstrip on 1.6 mm
FR-4 at 1 GHz:

```python
line = service.tool("line", {"kind": "microstrip", "z": 50, "f": "1G",
                             "substrate": {"er": 4.4, "h": "1.6mm", "t": "35um", "tand": 0.02}})
print(f"{line['w'] * 1e3:.2f} mm wide, quarter wave {line['quarter'] * 1e3:.1f} mm")
```

```text
3.04 mm wide, quarter wave 41.1 mm
```

## What you learned

* A design is a file with parts, variables and **goals**; the goals are the specification.
* Simulate, read the worst case of every goal, and optimise only when a goal fails.
* A nominal pass is not enough: the **yield** under part tolerances decides whether the design can be built.
* The same service answers the Lab and your scripts, so a design review can be a script in CI.

## Try it yourself

1. Change the tolerance of the tuned design to 10 % (`tuned["tolerance"] = {"L": 10, "C": 10}`) and run the yield
   again. Which parts appear in `culprits`?
2. Tighten the reflection goal to −20 dB and optimise. Every goal is still met: which goal paid for it? When a goal
   cannot be met, look at `found["at_limit"]`: a variable at its limit means the range, not the optimiser, is the
   obstacle.
3. Open `stub_bandstop.rf.yaml` from the same folder, export it as `kicad` and look at the footprint.

Your own designs are saved as `<id>.rf.yaml` in the folder named by `EMBEDDYN_RF_DIR`, or in `rf/` of the Lab's data
folder.

Next: the [RF / EMC tab](../lab/rf.md) for the screen, and the [RF / EMC workflow](../user/RF_EMC.md) for antennas,
Touchstone analysis and noise spectra.
