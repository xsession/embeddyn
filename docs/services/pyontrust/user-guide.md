# User guide: the pages of the web UI

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/user-guide.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/user-guide.md`](https://github.com/xsession/pyontrust/blob/377edaa7dad27dd3141c3c764dfe677548ebef03/docs/user-guide.md). To change it, change it there.


The gateway serves one web application at `http://127.0.0.1:5200`. A sidebar
on the left lists the tools in three groups. The chosen tool fills the rest
of the window. The two buttons at the top right reload the tool (↻) and open
it alone in a new tab (↗).

Every tool also has its own address, for example
`http://127.0.0.1:5200/hil/`. The address of the whole application remembers
the tool after `#`, for example `http://127.0.0.1:5200/#hil`.

!!! warning "No login"
    The gateway has no user accounts. It can run commands, switch power
    supplies and delete results. By default it listens on this computer only
    (`127.0.0.1`). Think twice before you start it with `--host 0.0.0.0`.

## Operate

| Page | Address | What it is for |
|---|---|---|
| **Diagnostic** | `/diag/` | Finds the connected instruments, sensors and phones, tests them, shows live values and keeps the test reports. It is the first page shown. **It scans the hardware as soon as it opens.** |
| **HIL Dashboard** | `/hil/` | Runs a [test profile](test-profiles.md): choose the file, **▶ Start run**, **■ Stop**. Shows the state, the event log and the run history. |
| **Lab Bench** | `/bench/` | Loads a [bench file](test-profiles.md#bench-files), connects its instruments and shows their state and the available instrument types. |
| **CAN Bus** | `/can/` | Captures, sends, filters, decodes and exports CAN traffic. Includes CANopen tools (NMT, SDO read and write, object dictionary). |
| **Thermal** | `/thermal/` | Takes thermal pictures and measurements with a thermal camera, tracks temperatures over time and keeps reports. |
| **Microscopy** | `/micro/` | Focus stacking and depth from focus: a sharp picture and a height map from a series of pictures. |
| **3D Scan** | `/scan3d/` | Depth, disparity and point clouds from stereo pictures. |
| **Spectroscopy** | `/spec/` | A slit-image spectrometer: calibrated spectra and detection of emission lines. |
| **Waveforms** | `/waveforms/` | Oscilloscope, spectrum analyser and signal generator for Digilent WaveForms hardware such as the Analog Discovery. |
| **SDR** | `/sdr/` | HackRF One: live spectrum and waterfall, sweeps, IQ recordings, FM / AM reception. See [SDR](modules-sdr-hackrf.md). |

![The CAN Bus page](assets/docs-images-can-bus.png)

## Analyse & design

| Page | Address | What it is for |
|---|---|---|
| **CSV Plotter** | `/csv/` | Opens recorded CSV files, plots and compares signals, computes metrics and exports. Use it for `power_trace.csv` of a run. Over thirty kinds of plot, selections that show in every plot, and clustering: see [CSV Plotter: plots, analysis and selections](#csv-plotter-plots-analysis-and-selections). |
| **FlowLab** | `/flowlab/` | Builds a test as blocks and wires, and runs it. |
| **Interfaces** | `/ifdoc/` | A control panel for the registers and messages of a device's interfaces. |

![The CSV Plotter](assets/docs-images-csv-plotter.png)

![The Interfaces page](assets/docs-images-interfaces.png)

## Manage

| Page | Address | What it is for |
|---|---|---|
| **Artifacts** | `/artifacts/` | Lists the result folders of all runs. Search, list the files, download them, delete a run. |
| **Configuration** | `/config/` | Edits the files of `data/profiles`, `data/benches` and `data/limits` in three tabs: **Profiles**, **Benches**, **Limits**. Each file opens in the **Visual editor**: a test profile as instruments, a timeline and step cards with their actions; a bench as instrument cards with settings and calibration; limits as a table per step. **JSON** shows the text that is saved; both views edit the same file. **✎ Edit…** on the HIL Dashboard and on Lab Bench opens the chosen file here. |

## HIL Dashboard in detail

![A test profile running on a simulated meter](assets/docs-images-run.gif)

1. Type or choose a file in **Profile JSON path**. The list offers
   `data/profiles/*.json`. You may write the full path, the path below
   `data/`, the file name, or just the name without `.json`.
2. Press **▶ Start run**. One test runs at a time. A second start answers
   *A test is already running*.
3. The badge shows the state:

    | State | Meaning |
    |---|---|
    | `idle` | Nothing has run yet. |
    | `running` | A test is running. |
    | `stopping` | **■ Stop** was pressed; the current step is being ended. |
    | `finished` | The test ran to its end. Look at the verdict in **Artifacts**. |
    | `stopped` | You stopped it. The results until then are kept. |
    | `error` | The test broke off. The reason is in the log of the gateway, and in the field `error` of `GET /hil/api/history`. |

4. `finished` does **not** mean passed. The verdict is in the result:
   `verdict.json` and `report.md`.

!!! note "Which instruments does a run use?"
    A run started here uses the `instruments` of the profile. The bench that
    is loaded on the **Lab Bench** page is not added to it.

!!! note "Live charts"
    The **Power trace** and **RF spectrum** panels are for live data. A
    profile run does not send its samples there yet. The complete trace is in
    the result folder.

![A finished run with its verdict: one limit is broken, so the run failed](assets/docs-images-hil-dashboard.png)

## Lab Bench in detail

1. Write the file into **Bench JSON path**, for example
   `data/benches/default.json`, and press **Load**. A bench file must be a
   `.json` file in the `data` folder, or beside the bench the gateway was
   started with (`--bench`).
2. **Connect all** creates every enabled instrument. Each one shows
   `connected`, `error` with the reason, or `disabled`.
3. **Disconnect** closes them all. Do this before you unplug a supply.
4. **Refresh types** lists the instrument types that are registered.
5. **Save** writes the bench back to its file.

## FlowLab in detail

![FlowLab: a test as blocks and wires](assets/docs-images-flowlab.png)

The toolbar has **Blocks** (the palette), **Properties**, **▶ Run**,
**■ Stop**, **Clear**, **Save**, **Load**, **Export** (JSON), **Export .py**
(a Python script of the diagram), **Import**, **Save as HIL**, **Run as
HIL**, **Import HIL** and **Tutorial** (the reference of the blocks).

!!! warning "Some blocks make their data up"
    Blocks such as the simulated power source, the waveform generator, the
    PPK2 and AD3 meter blocks, the sleep and TX burst tests and the vision
    blocks return invented data. A result that depends on one of them is
    marked `simulated`.

!!! warning "Save as HIL writes no limits"
    A profile saved from a diagram has no `limits`, so it gives no verdict.
    Add the limits yourself, as described in
    [Test profiles and limits](test-profiles.md#limits).

## Pages that are not installed

Some pages need extra Python packages. If one is missing, the other pages
still work, and the page says *This page needs the Python package '…'* with
the `pip install` command. `GET /api/health` lists these pages under
`unavailable`. The extras are listed in
[Getting Started](getting-started.md).

## More about single topics

| Topic | Page |
|---|---|
| Wiring an Analog Discovery 3 | [AD3 Wiring Guide](hardware-ad3-wiring-guide.md) |
| Seek Thermal cameras | [Seek Thermal Integration](https://github.com/xsession/pyontrust/blob/377edaa7dad27dd3141c3c764dfe677548ebef03/docs/hardware/seek-thermal-integration.md) |
| Optical inspection | [AOI Machine Vision](https://github.com/xsession/pyontrust/blob/377edaa7dad27dd3141c3c764dfe677548ebef03/docs/modules/aoi-machine-vision.md) |
| Focus stacking and depth | [Focus Stacking & Depth](https://github.com/xsession/pyontrust/blob/377edaa7dad27dd3141c3c764dfe677548ebef03/docs/modules/focus-stacking-depth.md) |
| Spectroscopy | [Mobile Spectroscopy](https://github.com/xsession/pyontrust/blob/377edaa7dad27dd3141c3c764dfe677548ebef03/docs/modules/mobile-spectroscopy.md) |
| Phones as sensors | [Phone Subsystems & Automation](https://github.com/xsession/pyontrust/blob/377edaa7dad27dd3141c3c764dfe677548ebef03/docs/modules/phone-subsystems.md) |
| Tools for a local AI model | [LM Studio MCP Bridge](https://github.com/xsession/pyontrust/blob/377edaa7dad27dd3141c3c764dfe677548ebef03/docs/modules/lm-studio-mcp.md) |

## Inside embeddyn

embeddyn shows pyontrust in the **Bench** workspace of its Lab. The Lab
starts the gateway by itself on a free local port and opens it on the HIL
Dashboard. A measurement made here can be put into the run history of an
embeddyn project and compared with an emulated run.

## CSV Plotter: plots, analysis and selections

The page has the files and the signals on the left, the plot in the middle with what it measured under it, and the
settings of the chosen plot on the right. Nothing is read from a device until **Start live** is pressed.

**Kind of plot** lists the kinds in groups. Each says in a line what it shows and what to do with it, and has its own
options under **Options of this kind of plot**. What a kind measured is under **Measurements**, with a table that
**Save table as CSV** writes to a file.

| Group | Kinds |
|---|---|
| Basic | Time series, Histogram, Spectrum, Absolute check, Relative change, Custom code, Detector map, Statistics |
| Look at it another way | XY plot, Box plot, Cumulative distribution, Normal probability plot, Signal heat map |
| Compare signals | Correlation matrix, Cluster signals, Difference of two signals, Delay between two signals, Transfer function |
| Frequencies | Spectrogram, Power spectral density, Harmonics and distortion (THD, SNR, SINAD, ENOB), Autocorrelation, Allan deviation |
| Change the signal | Filter, Derivative and integral, Rolling statistics, Envelope |
| Measure | Trend and drift, Peaks, Outliers, Step response, Pulses and edges, Time above a level, Cluster into states, Charge and energy |

**Clustering.** *Cluster signals* joins signals that have the same shape into groups and names the most typical one of
each. *Cluster into states* finds the operating states of a recording by itself (for a current trace: sleep, idle,
active) and says how long each lasts; **Make selections of them** turns the states into selections.

**Selections.** Drag over a plot to select: a stretch of time in a plot over time, a range of values in a histogram,
a box of values in an XY plot. A selection is a rule (a time range, or conditions on signals), so every plot shows it:
shaded over time, as its own points in an XY plot, as its own bars, box and row of statistics elsewhere. The
**Selections** list gives each a colour and a name, shows how much of the file it holds and its rule, and for the
marked one the mean of the plot's signals inside it against the whole file. **A drag over a plot** chooses what the
next drag does to the marked selection: make a new one, redraw it, add to it, take out of it, or keep only that part.
⤓ exports the rows of a selection. **All plots** shows every plot side by side; a click on one makes it the plot the
settings belong to.

A tool that cannot work on what it was given says what to change, for example that it needs two signals or that the
range must begin before the step.
