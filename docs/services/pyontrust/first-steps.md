# First steps

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/first-steps.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/first-steps.md`](https://github.com/xsession/pyontrust/blob/fd4e02aca6e7e30d1a31fe26a4f2db7a8585bc0a/docs/first-steps.md). To change it, change it there.


This page takes you through one complete test without any hardware. You run
the sample profile `data/profiles/sleep_current.json`, which uses the
**simulated** power meter, and you read its result.

You need Python 3.10 or newer and a checkout of the repository. For part 1
nothing else is needed. For part 2 install the web UI first, as described in
[Getting Started](getting-started.md).

!!! note "Always start from the repository root"
    The gateway and the scripts look for `data/profiles`, `data/limits` and
    `data/benches` relative to the folder you start them in.

## Part 1: run a profile from the command line

**1. Look at the profile.** Open `data/profiles/sleep_current.json`:

```json
{
  "name": "sleep_current",
  "description": "Measure idle/sleep current consumption over 10 seconds",
  "instruments": {
    "power_meter": { "type": "simulated", "params": {} }
  },
  "recorders": [],
  "limits": "../limits/sleep_current.json",
  "actions": [
    { "type": "mark", "label": "test_start" },
    { "type": "run", "name": "idle_10s", "duration_s": 10.0 },
    { "type": "mark", "label": "test_end" }
  ]
}
```

It says: use a simulated power meter, measure for 10 seconds in a step called
`idle_10s`, and check the result against the limits in
`data/limits/sleep_current.json`.

**2. Look at the limits.** Open `data/limits/sleep_current.json`. For the step
`idle_10s` it asks for an average current of at most 5 µA and a peak of at
most 50 µA.

**3. Run it.**

```bash
python scripts/run_profile_new.py data/profiles/sleep_current.json --artifacts artifacts
```

After about 10 seconds you should see the verdict and the folder of the
results:

```text
Test verdict: PASS
  ✓ [idle_10s] avg_current_a = 4.992e-06  (max=5e-06)  → PASS
  ✓ [idle_10s] max_current_a = 1.5015e-05  (max=5e-05)  → PASS
✅ Artifacts written to: artifacts/sleep_current_20261223T113154Z
```

!!! note "PASS or FAIL, both are right here"
    The simulated meter draws about 5 µA with random noise, and the limit is
    5 µA. So the average lands just below or just above the limit, and the
    verdict changes from run to run. This is a good first lesson: a limit
    needs a margin.

**4. Read the results.** Open the new folder below `artifacts/`:

| File | What is in it |
|---|---|
| `report.md` | the report for people: verdict, each checked limit, the summary |
| `verdict.json` | the verdict and each checked limit, for programs |
| `summary.json` | average and peak current, voltage, power, charge, energy |
| `power_trace.csv` | every sample: `t_s`, `current_a`, `voltage_v`, `power_w` |
| `meta.json` | the steps, the markers, the summary of each step, the verdict |
| `markers.json` | the time stamps of the marks and of each step's start and end |
| `recorders/` | the files of recorders and actions (empty in this test) |

Look at the top of `report.md`. It says **Simulated, not measured:
power_meter**. Every result made with a simulated instrument carries this
line, so nobody takes it for a measurement.

**5. Make it fail on purpose.** Copy the limits file, change the first
`"value"` from `0.000005` to `0.000001` (1 µA), point the profile's `limits`
to your copy and run again. The verdict is now `FAIL` and the line of
`avg_current_a` shows `✗`.

## Part 2: the same test in the browser

**1. Start the gateway** from the repository root:

```bash
python scripts/start_lab_bench.py
```

You should see a banner with `http://127.0.0.1:5200`, and your browser opens
that address. The first page shown is **Diagnostic**.

!!! warning "Diagnostic looks at your hardware"
    The Diagnostic page scans the connected instruments and phones as soon as
    it opens. Nothing is switched, but devices are queried.

**2. Open "HIL Dashboard"** in the sidebar on the left.

**3. Choose the profile.** Click into the field **Profile JSON path**. The
list offers the files of `data/profiles`. Choose
`data/profiles/sleep_current.json`.

**4. Press "▶ Start run".** The state badge changes to *running*, and after
about 10 seconds to *finished*. The run appears under **Run history**.
**■ Stop** ends a run early; what was measured until then is kept.

!!! note
    The **Power trace** chart of the dashboard is for live data. A profile
    run does not send its samples there yet. All samples are in
    `power_trace.csv` of the result.

**5. Open "Artifacts"** in the sidebar. Your run is in the list, marked with
what it has: trace, summary, report, verdict. From there you can list its
files and download `report.md`.

**6. Open "Configuration"** in the sidebar. The tabs show the profiles,
benches and limits of the `data` folder. Here you can edit the limits without
a text editor: change a value, press **Save**, and start the run again.

## What next

- Write your own test: [Test profiles and limits](test-profiles.md).
- Learn the other pages: [User guide](user-guide.md).
- Connect a real instrument: [AD3 Wiring Guide](hardware-ad3-wiring-guide.md).
- Something went wrong: [Troubleshooting](troubleshooting.md).
