# Troubleshooting

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/troubleshooting.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/troubleshooting.md`](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/troubleshooting.md). To change it, change it there.


Find the message you see in the left column. The messages are quoted as the
program writes them; `…` stands for a name or a value.

Where to look for a message:

- **Starting:** in the terminal where you started the gateway.
- **A run that did not start:** on the HIL Dashboard, below the buttons.
- **A run that broke off (state `error`):** in the terminal of the gateway,
  in the field `error` of `GET /hil/api/history`, and, if the measurement
  had begun, in `meta.json` of the result.

## Starting the gateway

| Message or symptom | Cause | Fix |
|---|---|---|
| `Cannot import pyontrust.gateway — is it installed?` | Flask or pyontrust is not installed in this Python. | `pip install -e ".[gui]"` in the active virtual environment. |
| `ERROR: no usable Python with 'pyontrust' + 'flask' found.` | `./start_lab_bench.sh` found no installation. | `./start_lab_bench.sh --setup` |
| `Address already in use` | Another program uses port 5200. | `--port 8080`, or set `PYONTRUST_PORT`. |
| The profile list of the HIL Dashboard is empty, **Configuration** shows no files | The gateway was not started in the repository root, so it finds no `data` folder. | Stop it, change to the repository root, start again. |
| `This page needs the Python package '…'` | An optional package of that page is missing. The other pages work. | Run the `pip install` command the page shows, in the Python of the gateway, and restart. |
| `Refused: origin '…' may not call the gateway` (status 403) | A web page of another site called the API. | Use the gateway's own pages, or name the origin in `PYONTRUST_CORS_ORIGINS`. |
| `Refused: unknown host '…'` (status 403) | The gateway listens on this computer only and was called under another host name. | Open it as `http://127.0.0.1:<port>` or `http://localhost:<port>`, or name the host in `PYONTRUST_ALLOWED_HOSTS`. |
| The page stays empty inside another application's frame | Framing is allowed only for named origins. | Name the origin in `PYONTRUST_EMBED_ORIGINS`. |
| Another computer is asked for a token (status 401) | Only this computer may use the gateway without the station token. | Open the address once with `?token=<token>`; the token is in `~/.pyontrust/gateway_token` of the lab PC. |

## Starting a run

| Message | Cause | Fix |
|---|---|---|
| `Enter a profile JSON path before starting.` (API: `Missing 'profile' field`) | No profile was given. | Fill **Profile JSON path**. |
| `The profile cannot be read: …` | The file does not exist or is not valid JSON. | Check the path and the JSON. Paths count from the folder the gateway runs in. |
| `A test is already running` | One test runs at a time. | Wait, or press **■ Stop**. |
| `bench_overrides is an object` / `meta is an object` | The API was called with a wrong type. | Send JSON objects. |

## Mistakes in a profile

These are found before any instrument is touched. The run ends with the
state `error`.

| Message | Fix |
|---|---|
| `Profile '…' has no step with a duration, so it would measure nothing` | Give at least one step a `duration_s` above 0. In the flat form, add a `run` entry with `duration_s`. |
| `Two steps are called '…': their results could not be told apart` | Give each step its own name. |
| `Step '…': duration_s is …` | `duration_s` must be a number of 0 or more. |
| `Unknown action type: …` | Use a type from the [table of actions](test-profiles.md#actions). |
| `Instrument '…' needs a 'type'` | Each instrument is an object with a `type`. |
| `Unknown instrument type: …` | See the registered types with `python scripts/discover_hardware.py`. |
| `Unknown recorder type: …` | Use a type from [Recorders](test-profiles.md#recorders). |
| `…: expected true or false, not '…'` | Write `true` or `false` without quotes. |
| `params: expected an object, not …` | `params` is `{ ... }`. |
| `A power supply needs its voltage_v` | Give the supply its `voltage_v`. It is not guessed. |
| `A PPK2 that supplies the board needs its source_voltage_mv` | Give `source_voltage_mv` when `mode` is `source`. |

## Mistakes in the limits

| Message | Fix |
|---|---|
| `The limits name steps the profile does not have: …` | The names below `steps` of the limits must be step names of the profile. Check the spelling. |
| `these limits name nothing to check: they need 'steps' or 'overall'` | Put the limits below `steps` or `overall`. |
| `…: unknown …; use min, max, warn_min, warn_max` | A bound is misspelt, for example `maximum`. |
| `…: needs at least one of min, max, warn_min, warn_max, each a number` | A limit without a bound would always pass. Give it one. |
| `…: a limit needs 'metric', 'op' (<=, <, >=, >) and 'value', not …` | An entry of the list form is incomplete. |
| `limits: expected an object, or the name of a file` | `limits` is `{ ... }` or `"file.json"`. |

## During a run

| Message or symptom | Cause | Fix |
|---|---|---|
| `Missing required instruments: ['power_meter']` | No instrument is called `power_meter`. | Name the meter `power_meter`. |
| `Instrument '…' does not support …()` | The action looked for an instrument of that name and found none, or one of the wrong kind. | Name the instrument as the action expects (`psu`, `jlink`, `webcam`, `hackrf`), or give the action `"instrument": "<name>"`. |
| `power_meter does not support set_mode` | `set_power_mode` was used with a meter without modes. | Remove the action or use a meter that has modes. |
| `Action command failed rc=…. See …` | The program of a `run` action ended with an error. | Read the log file named in the message, in `recorders/actions/`. |
| `Step '…': its action did not end within … s` | An action ran more than 30 seconds longer than its step. | Make the step longer, or give a `run` action a `timeout_s`. |
| `Step '…': the meter's time runs backwards` | The meter delivered samples out of order. | Check the instrument or its CSV file. |
| `DWF library not found. Set DWF_LIB_PATH to dwf.dll/libdwf.so, or install Digilent WaveForms.` | The Analog Discovery needs the WaveForms runtime. | Install Digilent WaveForms, or set `DWF_LIB_PATH`. |
| `…: it was not closed, an output may still be on` | An instrument could not be closed at the end. | **Check the supply by hand** and switch it off. |
| `Stopped by the user` | **■ Stop** was pressed. | Nothing. The result until then is kept. |

## Verdicts that surprise

| Symptom | Cause |
|---|---|
| The run is `finished`, but there is no verdict | The profile has no `limits`. A run without limits has no verdict. |
| Verdict `ERROR`, value empty | The metric is not measured: a misspelt metric name, or a step without samples (duration 0). |
| Verdict `ERROR`, summary starts with `The test did not end: …` | The run broke off. A test that did not end has not passed, whatever was measured. |
| The report says **Simulated, not measured** | An instrument was simulated. A profile without instruments also gets a simulated meter. To refuse all simulated instruments, set `PYONTRUST_ALLOW_SIMULATION=0`. |
| `sleep_current` sometimes passes and sometimes fails | The sample's limit is exactly the average of the simulated meter. See [First steps](first-steps.md). |
| A profile saved from FlowLab gives no verdict | **Save as HIL** writes no limits. Add them by hand. |

## The Lab Bench page

| Message | Fix |
|---|---|
| `A bench file is a .json file in the data folder` | Write the path with `data/`, for example `data/benches/default.json`. Files elsewhere are not opened from the web page. |
| `Bench file not found: …` | Check the path. |
| `No bench loaded` | Press **Load** before **Connect all** or **Save**. |
| An instrument shows `error: …` after **Connect all** | The driver or the device is missing; the text says which. |

## Hardware access

| Symptom | Fix |
|---|---|
| USB device: access denied (Linux) | Add your user to the right group or install the vendor's udev rules; see [Getting Started](getting-started.md) and [Seek Thermal Integration](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/hardware/seek-thermal-integration.md). |
| No device in Docker | Pass the USB bus and the cameras through, as described in [Getting Started](getting-started.md). |
| Analog Discovery gives wrong values | Check the wiring with the [AD3 Wiring Guide](hardware-ad3-wiring-guide.md). |

## Still stuck

Start the gateway with more log output and read the terminal:

```bash
PYONTRUST_LOG_LEVEL=DEBUG python scripts/start_lab_bench.py --no-browser
```

Then ask whether the gateway itself is healthy:

```bash
curl http://127.0.0.1:5200/api/health
```
