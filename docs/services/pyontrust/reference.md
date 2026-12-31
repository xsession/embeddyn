# Reference: commands, settings, files and HTTP API

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/reference.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/reference.md`](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/reference.md). To change it, change it there.


Short tables of what a user needs. Each section names the file that is the
source of truth.

## Commands

Run them from the repository root.

| Command | What it does |
|---|---|
| `pyontrust` | Starts the gateway. Installed with the package. The same as `python -m pyontrust.gateway.app`. |
| `python scripts/start_lab_bench.py` | Starts the gateway, prints its address and opens the browser. |
| `./start_lab_bench.sh` | Linux and macOS. The same, and with `--setup` it first creates `.venv` and installs the extras `gui,analysis`. |
| `scripts\start_lab_bench.bat` | Windows. Starts the gateway and opens the browser. Knows `--host` and `--port`. |
| `python scripts/run_gateway.py` | Starts the gateway from a checkout that is not installed. |
| `python scripts/run_profile_new.py <profile.json>` | Runs one [test profile](test-profiles.md) without the web UI and prints the result folder. |
| `python scripts/discover_hardware.py` | Prints the registered instrument types. |
| `pyontrust-mcp` | Starts the MCP server for AI tools; see [LM Studio MCP Bridge](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/modules/lm-studio-mcp.md). Needs the extra `mcp`. |

### Options of the gateway

Source: `main()` in `src/pyontrust/gateway/app.py` and
`scripts/start_lab_bench.py`.

| Option | Default | Meaning |
|---|---|---|
| `--host <address>` | `127.0.0.1` | Address to listen on. |
| `--port <number>` | `5200` | TCP port. |
| `--artifacts <folder>` | `artifacts` | Where the results are written and listed from. |
| `--bench <file>` | none | The bench file of the **Lab Bench** page. |
| `--debug` | off | Flask debug mode. |
| `--no-browser` | off | Only the launchers `start_lab_bench.*`: do not open the browser. |

### Options of `run_profile_new.py`

| Option | Default | Meaning |
|---|---|---|
| `profile` | required | Path of the profile JSON file. |
| `--artifacts <folder>` | `artifacts` | Where the result folder is made. |
| `--verbose`, `-v` | off | More log output. |

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `PYONTRUST_PORT` | `5200` | Default of `--port`. |
| `PYONTRUST_HOST` | `127.0.0.1` | Default of `--host`, in the shell launchers only. |
| `PYONTRUST_ARTIFACTS` | `artifacts` | Default of `--artifacts`. |
| `PYONTRUST_BENCH` | none | Default of `--bench`. Without it the **Lab Bench** page loads `data/benches/default.json`. |
| `PYONTRUST_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. |
| `PYONTRUST_EXTRAS` | `gui,analysis` | The extras that `./start_lab_bench.sh --setup` installs. |
| `PYONTRUST_CORS_ORIGINS` | none | Further origins that may call the API, separated by spaces, for example `http://localhost:3000`. |
| `PYONTRUST_EMBED_ORIGINS` | none | Origins that may show the gateway in a frame. |
| `PYONTRUST_ALLOWED_HOSTS` | none | Further host names the gateway answers to while it listens on this computer only. |
| `PYONTRUST_ALLOW_SIMULATION` | `1` | `0` refuses every simulated device: for a station that must take real hardware only. |
| `PYONTRUST_FLOWLAB_UNSAFE` | `0` | `1` lets FlowLab's **Shell** and **HTTP** blocks run. Without it they do nothing and say so. |
| `PYONTRUST_TOKEN` | `~/.pyontrust/gateway_token` | The station token that callers from other computers have to give. |
| `PYONTRUST_REMOTE_NO_AUTH` | `0` | `1` lets other computers in without the token (not advised). |
| `PYONTRUST_DATA_DIR` | `~/.pyontrust` | Where the audit log, the run registry and the instrument register are kept. |
| `PYONTRUST_THREADS` | `48` | Threads of the server; every live picture holds one. |

The last three are read in `src/pyontrust/gateway/middleware.py`.

## Folders and files

| Path | Content |
|---|---|
| `data/profiles/*.json` | Test profiles. Format: [Test profiles and limits](test-profiles.md). |
| `data/limits/*.json` | Limit sets that a profile can name. |
| `data/benches/*.json` | Bench files. |
| `data/flowlab_diagrams/` | Saved FlowLab diagrams. |
| `artifacts/<test>_<UTC time>/` | The result of one run: `report.md`, `verdict.json`, `summary.json`, `power_trace.csv`, `meta.json`, `markers.json`, `recorders/`. |

The `data` folder is looked up relative to the folder the gateway is started
in.

## HTTP API

All addresses are below `http://127.0.0.1:5200`. Bodies and answers are JSON.
An error answers with `{"error": "..."}` and a status of 400 or above. The
full list of routes of a page is in the docstring at the top of its file in
`src/pyontrust/gateway/blueprints/`.

### General

| Request | Answer |
|---|---|
| `GET /api/health` | `{"status": "ok", "version": "...", "unavailable": {...}}`. `unavailable` names the pages whose Python package is missing. |

### Run a profile (`/hil`)

| Request | Body | Answer |
|---|---|---|
| `GET /hil/api/profiles` | | The profiles of `data/profiles` as `profiles`, each with `name`, `path`, `title` and `description`; the name of the default one as `default`. |
| `POST /hil/api/start` | `{"profile": "sleep_current", "bench_overrides": {...}, "meta": {...}}` | `{"run_id": "...", "state": "running"}`. Status 400 if the profile cannot be read, 409 if a test is already running. |
| `POST /hil/api/stop` | | `{"state": "stopping", "message": "Stop requested"}` |
| `GET /hil/api/status` | | `{"state", "profile", "history_count", "last_error"}` |
| `GET /hil/api/history?limit=50` | | The runs since the gateway started, newest first: `run_id`, `profile`, `state`, `started_at`, `finished_at`, `artifacts_dir`, `error`. |
| `GET /hil/api/channels` | | The event channels. |
| `GET /hil/api/events/<channel>?n=500` | | The latest events of one channel. |

`profile` is a path, a path below `data/`, a file name in `data/profiles`, or
that name without `.json`. `bench_overrides` has the form of a profile's
`instruments` and replaces instruments of the same name. `meta` is copied
into `meta.json`.

A run is not blocking: start it, then ask `/hil/api/status` until the state
is `finished`, `stopped` or `error`. Then read the verdict from the result.

```bash
curl -X POST http://127.0.0.1:5200/hil/api/start \
     -H "Content-Type: application/json" -d '{"profile": "sleep_current"}'
curl http://127.0.0.1:5200/hil/api/status
curl "http://127.0.0.1:5200/artifacts/api/list?limit=1"
```

### Results (`/artifacts`)

| Request | Answer |
|---|---|
| `GET /artifacts/api/list?limit=100&q=<text>` | The runs, newest first: `run_id`, `test_name`, `created`, `has_trace`, `has_summary`, `has_report`, `has_verdict`, `verdict`, `error`, `simulated`. |
| `POST /artifacts/api/scan` | Reads the artifacts folder again: `{"count": n}`. |
| `GET /artifacts/api/<run_id>` | One run with its `meta`. |
| `GET /artifacts/api/<run_id>/files` | The files of one run. |
| `GET /artifacts/api/<run_id>/file/<name>` | One file, for example `verdict.json` or `power_trace.csv`. |
| `DELETE /artifacts/api/<run_id>` | Deletes the run: `{"deleted": true}`. |

### Profiles, benches and limits (`/config`)

The same four requests exist for `profiles`, `benches` and `limits`:

| Request | Answer |
|---|---|
| `GET /config/api/profiles` | The files: `name`, `path`, `size`, `mtime`. |
| `GET /config/api/profiles/<name>` | The content of one file. |
| `POST /config/api/profiles/<name>` | Creates or replaces the file with the JSON body. |
| `DELETE /config/api/profiles/<name>` | Deletes the file. |

### Instruments (`/bench`)

| Request | Body | Answer |
|---|---|---|
| `GET /bench/api/status` | | Each instrument: `name`, `type`, `simulated`, `enabled`, `params`, `status` (`connected`, `error`, `not_instantiated`). |
| `GET /bench/api/summary` | | The loaded bench. |
| `GET /bench/api/types` | | The registered instrument types. |
| `POST /bench/api/load` | `{"path": "data/benches/default.json"}` | `{"loaded": true, "path", "instruments"}` |
| `POST /bench/api/save` | `{"path": "..."}` | `{"saved": true, "path"}` |
| `POST /bench/api/connect` | | For each instrument `ok`, `disabled` or `error: ...`. |
| `POST /bench/api/disconnect` | | `{"success": true}` |

### Who may call the API

The gateway has no login, so it accepts requests only from its own pages. A
web page of another site that is open in the same browser is refused with
status 403 and `Refused: ...`. Programs such as `curl` or a Python script are
not web pages and may call it. To let another web application call it, name
its origin in `PYONTRUST_CORS_ORIGINS`.

## Extending

Instrument and recorder types are Python entry points
(`pyontrust.instruments`, `pyontrust.recorders`), and further pages are entry
points of the group `pyontrust.blueprints`. The built-in ones are listed in
`pyproject.toml`.

## Licence

MIT, as declared in `pyproject.toml`.
