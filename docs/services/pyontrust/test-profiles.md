# Test profiles and limits

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/test-profiles.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/test-profiles.md`](https://github.com/xsession/pyontrust/blob/fd4e02aca6e7e30d1a31fe26a4f2db7a8585bc0a/docs/test-profiles.md). To change it, change it there.


A **test profile** is a JSON file that says what to measure: which
instruments, which timed steps, what happens in each step, and which limits
decide the verdict. A **bench file** describes the instruments on your desk
once, so profiles do not repeat them. This page describes both formats and
the result files.

The source of truth is `src/pyontrust/core/profiles.py` (profiles and
actions), `src/pyontrust/core/limits.py` (limits and verdicts) and
`src/pyontrust/core/lab_bench.py` (bench files).

## A complete example

```json
{
  "name": "tx_cycle",
  "description": "Idle, transmit, idle again",
  "instruments": {
    "power_meter": { "type": "simulated", "sample_rate_hz": 500, "voltage_v": 3.3 }
  },
  "steps": [
    {
      "name": "idle",
      "duration_s": 2.0,
      "actions": [
        { "type": "set_power_mode", "mode": "sleep" },
        { "type": "mark", "label": "asleep" }
      ]
    },
    {
      "name": "transmit",
      "duration_s": 1.0,
      "actions": [ { "type": "set_power_mode", "mode": "active" } ]
    }
  ],
  "limits": {
    "steps": {
      "idle":     { "avg_current_a": { "max": 10e-6, "warn_max": 7e-6 } },
      "transmit": { "max_current_a": { "max": 20e-3 } }
    },
    "overall": { "energy_j": { "max": 0.05 } }
  }
}
```

## The fields of a profile

| Field | Meaning |
|---|---|
| `name` | Name of the test. The result folder starts with it. |
| `description` | Free text, copied into the report. |
| `instruments` | The instruments, by name. See [Instruments](#instruments). |
| `recorders` | A list of background recorders. See [Recorders](#recorders). |
| `steps` | The timed steps. See [Steps](#steps). |
| `actions` | Older flat form of the steps. See [The flat form](#the-flat-form). |
| `limits` | The limits, or the name of a limits file. See [Limits](#limits). |
| `meta` | Any object of your own, for example `{"dut": "board 7"}`. It is copied into `meta.json`. |
| `artifacts_root` | Folder for the results, if the caller does not give one. |

## Instruments

`instruments` maps a **name** to a **type** and its parameters. The
parameters may stand beside `type` or below `params`; both mean the same:

```json
"instruments": {
  "power_meter": { "type": "simulated", "sample_rate_hz": 500 },
  "psu":         { "type": "sk120", "params": { "port": "COM5", "voltage_v": 3.3 } }
}
```

The names matter, because actions look for them:

| Name | Used by |
|---|---|
| `power_meter` | Required. It is read during every step. `set_power_mode` also uses it. |
| `psu` | `set_voltage`, `enable_output` |
| `jlink` | `flash`, `reset_target` |
| `webcam` | `snapshot` |
| `hackrf` | `rf_sweep` |
| `aoi_camera` | `inspect` |
| `seek_thermal` | `thermal_capture` |

An action can name another instrument with `"instrument": "<name>"`.

The instrument types that are registered:
`simulated`, `ad3_dwf`, `ad3_cluster`, `csv_file`, `csv_process`,
`csv_replay`, `ppk2`, `sk120`, `jlink`, `hackrf`, `webcam`, `pcan`, `soapy`,
`nrf52840_dongle`, `aoi_camera`, `seek_thermal`, `android_sensors`. List
them on your machine with `python scripts/discover_hardware.py`, or on the
**Lab Bench** page with **Refresh types**.

The `simulated` power meter takes `sample_rate_hz` (1000), `voltage_v` (3.0),
`sleep_current_a` (5e-6), `active_current_a` (8e-3) and `noise_a_rms` (2e-6).
It has the modes `sleep` and `active`.

!!! note "No instruments at all"
    A profile without instruments, run without a bench file, gets a simulated
    power meter. Its results say that they are simulated.

## Steps

Each step has a name, a duration, and optional actions:

```json
{ "name": "idle", "duration_s": 10, "actions": [ { "type": "mark", "label": "asleep" } ] }
```

- The power meter is read for `duration_s` seconds **while** the actions of
  the step run. So an action that switches something is seen in the trace.
- `duration_s` defaults to 1 second. It may be 0 for a step that only acts.
  At least one step needs a duration above 0.
- Two steps must not have the same name: limits and results go by the name.
- An action may run up to 30 seconds longer than its step. After that the run
  ends with an error.

### Actions

| `type` | Fields (default) | What it does |
|---|---|---|
| `mark` | `label` (the step name) | Writes a time stamp into `markers.json`. |
| `sleep` | `seconds` (1.0) | Waits. |
| `set_power_mode` | `mode` | Calls `set_mode` of the power meter. |
| `set_voltage` | `voltage_v`, `instrument` (`psu`) | Sets the output voltage of a supply. |
| `enable_output` | `on` (`true`), `instrument` (`psu`) | Switches the output of a supply. |
| `flash` | `firmware`, `erase` (`true`), `reset` (`true`), `instrument` (`jlink`) | Programs firmware through the debug probe. |
| `reset_target` | `halt` (`false`), `instrument` (`jlink`) | Resets the board. |
| `snapshot` | `filename` (`snapshot_<step>.jpg`), `instrument` (`webcam`) | Saves a camera picture into `recorders/`. |
| `rf_sweep` | `freq_start_mhz` (700), `freq_stop_mhz` (6000), `instrument` (`hackrf`) | Saves a spectrum sweep as `recorders/sweep_<step>.csv`. |
| `run` | `command` (a list), `timeout_s` | Runs a program. Its output goes to `recorders/actions/`. A return code other than 0 ends the run with an error. |
| `inspect` | `board_id` (`board_<step>`), `instrument` (`aoi_camera`) | Grabs a frame and inspects it; the files go to `recorders/aoi/`. |
| `thermal_capture` | `zones`, `instrument` (`seek_thermal`) | Grabs a thermal frame; the files go to `recorders/thermal/`. A zone has `name`, `x`, `y`, `width`, `height`, `warn_temp_c`, `max_temp_c`. |

!!! warning "Yes and no are `true` and `false`"
    `on`, `erase`, `reset`, `halt` and a bench's `enabled` must be the JSON
    values `true` or `false`. The text `"false"` is refused, because taken
    for true it would switch an output on.

!!! warning "`run` executes commands"
    A profile can start any program on the computer of the gateway. Only run
    profiles you trust.

### The flat form

Older profiles, among them the samples in `data/profiles`, have one flat
`actions` list instead of `steps`:

```json
"actions": [
  { "type": "mark", "label": "test_start" },
  { "type": "run", "name": "idle_10s", "duration_s": 10.0 },
  { "type": "mark", "label": "test_end" }
]
```

It is read like this: each `run` entry **without** a `command` is a step with
that `name` and `duration_s`. The entries before it are the actions of that
step. Entries after the last step become a step called `end` with a duration
of 0. If a profile has `steps`, `actions` is ignored.

## Recorders

A recorder runs in the background for the whole test and writes into
`recorders/`. Each entry of `recorders` has a `type` (default `process`) and
parameters. The registered types are `process`, `hackrf_iq`, `ffmpeg_webcam`,
`pcan_can`, `nrf52840_dongle`, `wireshark_tshark`, `aoi` and `thermal`.

```json
"recorders": [
  { "type": "process", "name": "ping_log", "command": ["ping", "192.0.2.1"], "skip_if_missing": true }
]
```

A `process` recorder needs a `name` and a `command` (a list). It starts the
program when the test starts and ends it when the test ends. Its output goes
to `recorders/<name>.log`. With `skip_if_missing` (default `true`) a program
that is not installed is skipped and noted in `meta.json` instead of failing
the test. `cwd` sets its working folder.

## Limits

Limits turn the numbers into a verdict. Write them in the profile, or name a
file. A relative file name counts from the folder of the profile:

```json
"limits": "../limits/sleep_current.json"
```

A limits object has `steps` (limits for one step each, by the step's name)
and `overall` (limits for the whole test). At least one of them must hold a
limit.

### The metrics

| Metric | Unit | Meaning |
|---|---|---|
| `avg_current_a` | A | average current, weighted by time |
| `max_current_a` | A | highest sample |
| `avg_voltage_v` | V | average voltage |
| `avg_power_w` | W | average power |
| `charge_c` | C | current integrated over time |
| `energy_j` | J | power integrated over time |
| `duration_s` | s | time from the first to the last sample |
| `samples` | – | number of samples |

`overall` is the steps taken together, without the pauses between them.

### The bounds

A limit is one or more bounds for one metric:

| Key | Result when the value is outside |
|---|---|
| `min`, `max` | `FAIL` |
| `warn_min`, `warn_max` | `WARN` |
| `unit`, `description` | allowed, for the reader only |

```json
"steps": {
  "idle": {
    "avg_current_a": { "max": 10e-6, "warn_max": 7e-6, "unit": "A" },
    "avg_voltage_v": { "min": 3.2, "max": 3.4 }
  }
}
```

The same limits may be written as a list, as in `data/limits/sleep_current.json`:

```json
"steps": {
  "idle_10s": {
    "limits": [
      { "metric": "avg_current_a", "op": "<=", "value": 0.000005, "description": "Average sleep current" },
      { "metric": "max_current_a", "op": "<=", "value": 0.000050 }
    ]
  }
}
```

`op` is `<=` or `<` (an upper bound, like `max`) or `>=` or `>` (a lower
bound, like `min`). The value itself always passes: `<` and `<=` are checked
the same way.

### Verdicts

Each limit gets a verdict, and the test gets the worst one:

| Verdict | Meaning |
|---|---|
| `PASS` | Every checked value is inside its bounds. |
| `WARN` | A value is outside a `warn_` bound, none is outside `min` or `max`. |
| `FAIL` | A value is outside `min` or `max`. |
| `ERROR` | A value was not measured (unknown metric, a step without samples), or the test did not run to its end. Never a `PASS`. |

The order is `FAIL`, then `ERROR`, then `WARN`, then `PASS`. A run without
limits has **no verdict** and writes no `verdict.json`.

Mistakes in the limits are found **before** any instrument is touched:

- a limit without any bound, or with a bound that is not a number;
- an unknown key (for example `maximum` instead of `max`);
- limits for a step that the profile does not have;
- limits with neither `steps` nor `overall`.

The exact messages are in [Troubleshooting](troubleshooting.md).

## Bench files

A bench file lists the instruments of your desk. The samples are in
`data/benches`.

```json
{
  "name": "my_bench",
  "instruments": {
    "power_meter": {
      "type": "ppk2",
      "mode": "source",
      "source_voltage_mv": 3300,
      "calibration": { "current_offset_a": 2e-7, "gain_correction": 1.002 }
    },
    "psu":   { "type": "sk120", "port": "COM5", "voltage_v": 3.3, "enabled": true },
    "jlink": { "type": "jlink", "device": "nRF9160_xxAA", "enabled": false }
  }
}
```

| Field | Meaning |
|---|---|
| `name` | Name of the bench. |
| `instruments` | An object by name, as in a profile. Or a list; see below. |
| `enabled` | `false` leaves the instrument out. Default `true`. |
| `calibration` | Of one instrument: `current_offset_a`, `voltage_offset_v`, `gain_correction`, `last_cal_date`, `notes`. Here the short names `offset_a`, `offset_v`, `gain` and `date` are read as well. |
| `calibration` (top level) | The same, by instrument name. It wins over the instrument's own. |
| `wiring`, `metadata` | Notes of your own. They are kept, not used. |

A calibrated power meter is read as `(current - current_offset_a) *
gain_correction` and `voltage - voltage_offset_v`.

If `instruments` is a **list**, each entry gets its name from `name`, or from
its type: a meter type (`simulated`, `ad3_dwf`, `ad3_cluster`, `ppk2`,
`csv_file`, `csv_process`, `csv_replay`) becomes `power_meter`, `sk120`
becomes `psu`, any other type keeps its type as the name. A second one of the
same name gets `_2`.

Two types check their settings before they touch the hardware: a supply
(`sk120`) needs its `voltage_v`, and a `ppk2` in the mode `source` needs its
`source_voltage_mv`. A guessed voltage could be too much for the board.

When a bench and a profile are used together, the instruments of the profile
replace those of the bench that have the same name, and the bench's
calibration of a replaced instrument is dropped.

## The result of a run

Each run writes a folder `<name>_<UTC time>` into the artifacts folder
(`artifacts` by default):

| File | Content |
|---|---|
| `report.md` | The report: verdict, each limit, summary. Marked **Simulated, not measured** when an instrument was simulated. |
| `verdict.json` | `verdict`, `passed`, and for each limit `step`, `metric`, `value`, `verdict`, `limit`. Only with limits. |
| `summary.json` | The metrics of the whole test. |
| `power_trace.csv` | The samples: `t_s`, `current_a`, `voltage_v`, `power_w`. |
| `meta.json` | The steps, the markers, `summary`, `step_summaries`, `verdict`, your `meta`, `simulated` (the simulated instruments), and `error` if the run broke off. |
| `markers.json` | The marks, and `step_start` and `step_end` of each step, with `t_s` on the same clock as the trace. |
| `recorders/` | Files of recorders and actions. |

The files are written also when a run fails or is stopped, with what was
measured until then.

## Run a profile

- **Command line:** `python scripts/run_profile_new.py <profile.json> --artifacts <folder>`
- **Web UI:** the **HIL Dashboard** page; see [First steps](first-steps.md).
- **HTTP:** `POST /hil/api/start` with `{"profile": "sleep_current"}`; see
  [Reference](reference.md).
- **Python:**

```python
from pyontrust.core.profiles import run_profile

folder = run_profile("data/profiles/sleep_current.json", artifacts_root="artifacts",
                     lab_bench_path="data/benches/default.json")
print(folder)
```
