# Analyse a circuit

The Lab's **Circuit** view runs the analyses one knows from LTspice on the circuit you have drawn: transient, AC response,
DC sweep, noise, DC transfer and operating point, with parameter steps, part tolerances, measurements and waveforms.
ngspice does the solving ([getting it](../reference/ngspice.md#getting-libngspice)).

## Run one

1. Open or draw a circuit in the **Circuit** view, then press **Analyze**.
2. Choose the analysis, fill in its few fields and press **Run**. When the netlist has a `.tran`, `.ac`, `.dc`, `.noise` or
   `.tf` line of its own, the fields begin with its values.
3. Put curves on the screen from the drawing: **Ctrl+click** a wire for its voltage or a part for its current,
   **Alt+click** a part for its power, with **Shift** in a pane of its own. The right-click menu has the same, and the current
   into each pin of parts with more than two.

For an AC run, *Drive with 1 V at* chooses the source that is the input; the drawing itself is not changed by it.

## Look at the curves

| To | Do |
| --- | --- |
| look closer | drag over a curve, or turn the wheel; Alt+drag moves, double-click or `F` shows all |
| read values | click for cursor 1, Shift+click for cursor 2; the difference is shown between them |
| change, remove, take the spectrum, average, RMS, slope | click the name of the curve |
| add a pane, save as CSV or picture | right-click the plot |

Beside the plots you can type any expression:

```text
V(out)/V(in)      V(a,b)*I(R1)      Ic(Q1)       Ix(U1:3)      P(R1)
db(V(out))        ph(V(out))        d(V(out))    idt(I(C1))    avg(V(out))   rms(I(L1))
V(out) > 2.5 ? 1 : 0
```

AC curves are drawn in dB with their phase dashed; the table gives the highest gain, the −3 dB corners and the phase where the
gain crosses 0 dB. The spectrum shows amplitudes: a sine of 1 V peak is 0 dB.

## Steps, tolerances, measurements

Lines written at the right are LTspice's:

```spice
.step param r list 1k 2k 5k
.step temp -40 85 25
.step R1 list 1k 10k
.step NPN 2N3904(Bf) 100 400 100
.meas AC bw WHEN mag(V(out))=0.707
.meas TRAN rise TRIG V(out)=0.5 RISE=1 TARG V(out)=4.5 RISE=1
.meas TRAN heat AVG P(Q1) FROM=5m TO=10m
.four 1k V(out)
```

Several `.step` lines are nested. **Tolerances** runs the circuit again and again with every resistor, capacitor and inductor
varied within its per cent, evenly or on a bell curve, or once for each worst-case corner (up to 10 parts). Measurements then
come with their lowest, mean and highest value and σ. In a value, `{mc(1k, 0.05)}`, `{gauss(5)}` and `{flat(5)}` are drawn
anew for every step.

What you set is saved with the circuit.

## LTspice drawings

*Open a netlist or an LTspice drawing…* in the circuit list, or **Open .asc…**, reads an `.asc` file into a netlist of its own;
the drawing stays as it is. The usual symbols are known. For others the reader looks for the `.asy` file beside the drawing, in
an LTspice installation, or in the folders named in `LTSPICE_SYMBOLS`. Blocks with a drawing of their own become subcircuits.

LTspice's model library is not part of embeddyn. A part that names a model from it is reported unless the Lab has one for the
same part; then the message says that it is the Lab's.

## From Python

```python
from pathlib import Path
from embeddyn.mechatronics.importer import ltspice, spice_lab

made = ltspice.netlist(Path("amp.asc"))
result = spice_lab.run(made.text, ".ac dec 50 1 10meg", [".step param c list 1n 10n", ".meas bw WHEN mag(V(out))=0.707"])
frequency, gain = result.trace("V(out)/V(in)", step=1)
print(result.measures)
```

## Limits

- LTspice's own A-devices (gates, flip-flops, modulators), `.wave`, `.net` and `startup` are not supported; the message says so.
- The drawing is laid out anew: positions of an LTspice sheet are not taken over.
- One run may have up to 2000 circuits; the screen shows at most 200 curves of one expression.
- A circuit that oscillates has no resting point. It is left to settle and the run starts from there; a note says so.
