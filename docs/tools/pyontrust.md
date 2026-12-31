# Test bench (pyontrust)

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/pyontrust/index.md). For the Lab tab that shows it, see
    [the tab's page](../lab/bench.md).

**Submodule** `externals/pyontrust` · **Lab workspace** Bench · **Language** Python (Flask)

pyontrust measures real hardware: power meters and supplies, an Analog Discovery, CAN adapters, cameras, thermal
cameras and radios. In embeddyn it is the other half of an emulation: the emulated board says what should happen, the
bench says what does.

## What it does

![The Bench workspace of the Lab with a finished run](../images/lab-bench.png)

| Page | For |
|---|---|
| Home | the state of the station, the last runs, and which tool is for what. It touches no hardware |
| HIL Dashboard | runs a test profile: steps with a duration and actions, power measured meanwhile, limits, a verdict |
| Lab Bench | which instruments there are, and with which settings |
| FlowLab | builds a test from blocks and wires |
| CAN Bus | capture, send, decode, replay |
| Oscilloscope | oscilloscope, spectrum and generator of an Analog Discovery |
| USB, USB-C power | [USB traffic in words, and what a USB-C charger and a device agree on](../services/pyontrust/modules-usb.md) |
| SDR | live spectrum, sweeps, recordings and FM / AM reception with a HackRF One; the same as blocks in FlowLab |
| Thermal, Microscopy, 3D Scan, Spectroscopy | camera measurements (need OpenCV) |
| Test results | every run with its verdict, trace, report and files |
| CSV Plotter | recorded data (needs pandas) |
| Device registers | reads and writes the registers of a device |
| Diagnostic | lists what is plugged in. **It looks at every instrument and phone as soon as it is opened** |

## A test profile

```json
{
  "name": "sleep_current",
  "instruments": {"power_meter": {"type": "ppk2", "mode": "ampere"}},
  "limits": {"steps": {"idle": {"avg_current_a": {"max": 5e-6}}}},
  "steps": [{"name": "idle", "duration_s": 10, "actions": [{"type": "mark", "label": "asleep"}]}]
}
```

`limits` may also name a file, relative to the profile. The metrics are `avg_current_a`, `max_current_a`,
`avg_voltage_v`, `avg_power_w`, `charge_c`, `energy_j`, `duration_s` and `samples`, for each step and `overall`.

- The meter is read **while** the step's actions run.
- A limit that cannot fail (no bound, a misspelt name) is refused before the test starts. A value that was not
  measured gives `ERROR`, never `PASS`; so does a test that broke off.
- A run without limits has no verdict.
- A supply needs its `voltage_v`, and `output_on` must be `true` or `false`.
- Results made with a simulated instrument say so in `meta.json`, in the report and in the Lab.

This is what such a profile looks like while it runs, here with a simulated meter:

![A profile running in the HIL Dashboard](../images/lab/bench-run.gif)

## How embeddyn uses it

- The **Bench** workspace runs it as a child process on a free localhost port and shows it in a frame
  (`embeddyn/mechatronics/gui/testbench.py`). It opens on the HIL Dashboard, which touches no hardware.
- **To Runs…** puts a measurement into the run history of the open project. Each column gets the name of the
  project's signal, a factor (1000 makes mA of A) and a unit. In **Runs** it is compared with an emulated run like
  any two runs: overlaid, with the largest difference.
- **From a CSV file…** does the same for an oscilloscope or logger: time in the first column; comma, semicolon or
  tab; decimal commas; any lines before the heading.
- Only the Lab's page may show it in a frame, and pages of other sites cannot call it: it can run commands and switch
  supplies, and has no login.

| Variable | Default |
|---|---|
| `PYONTRUST_HOME` | `externals/pyontrust` of this checkout |
| `PYONTRUST_PYTHON` | the Lab's own Python |
| `EMBEDDYN_BENCH_DIR` | `bench` in embeddyn's data folder: profiles, benches, diagrams, results. The examples are copied there on the first start |

```bash
git submodule update --init --depth 1 externals/pyontrust
pip install -e '.[bench]'
```

The submodule is large (vendor packages and data sheets), so `run.sh` does not fetch it by itself. It starts with
Flask and NumPy; the workspace lists what the other packages would add. The Python drivers of the instruments
(`ppk2-api`, the WaveForms runtime, the PCAN driver) come from their makers.

API: `GET /api/bench[?refresh=1]` (status and measurements), `POST /api/bench/start`, `POST /api/bench/stop`,
`POST /api/bench/measured {"id"}` or `{"csv", "name"}` (what is in it); with `{"graph", "signals", "start"}` it goes
into the run history.

## The packages it needs

Every tool of the bench brings its own Python packages (OpenCV for the cameras, pandas for the CSV Plotter, python-can
for CAN adapters). The bench installs the missing ones itself when it starts, into the Python that runs it; the first
start therefore takes longer, and the Bench workspace says *installing packages…* meanwhile. Installing only adds:
every package that is already there keeps its version.

```bash
python -m pyontrust.deps                 # what is there and what is missing, tool by tool
python -m pyontrust.deps --install       # install the missing standard packages now
python -m pyontrust.deps --install --all # also those of use only with a device (J-Link, GenICam cameras, MCP)
```

Set `PYONTRUST_AUTO_INSTALL=0`, or start the gateway with `--no-install`, to start without it. What pip cannot install
(the Seek SDK, SoapySDR, the J-Link and nRF command line tools) is listed with what to do. A failed attempt, for
example without a network, is not repeated at every start but after six hours, or with `--install`.

## Known limits

- The dashboard's live charts stay empty: the runner does not publish its samples yet. The result has them all.
- FlowLab's PPK2, Analog Discovery, sleep, TX and vision blocks return made-up data. A run with one is marked
  *simulated*.
- FlowLab's **Save as HIL** turns limits into text marks: such a profile checks nothing. Write its `limits` by hand.
