# pyontrust

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/index.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/index.md`](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/index.md). To change it, change it there.


**Enterprise embedded test & measurement platform.**

pyontrust is a Python-based HIL (hardware-in-the-loop) and instrument
platform for lab benches: power measurement, SDR experiments, AOI machine
vision, spectroscopy, stereo3D tracking, multi-phone acoustic arrays, and
thermal imaging — all driven from one Flask gateway with a web UI.

It is for firmware, hardware and test engineers who want the same test to
run the same way every time: on the desk, in a test rack, or in CI with
simulated instruments. Licence: MIT.

## Features

- **Test profiles** — JSON files with timed steps and actions (flash, reset,
  set a supply, take a picture, run a command). The power meter is read
  while the actions run.
- **Limits and verdicts** — `PASS`, `WARN`, `FAIL` or `ERROR` for each step
  and for the whole test; a value that was not measured never passes.
- **Results as files** — every run writes a report, the verdict, a summary
  and the complete trace as CSV.
- **Bench files** — your instruments and their calibration, described once.
- **Web UI** — Home, HIL Dashboard, Lab Bench, CAN Bus, Oscilloscope (with
  spectrum and generator), USB and USB-C power, Thermal, Microscopy, 3D Scan, Spectroscopy, CSV Plotter,
  FlowLab (tests from blocks), Test results and Configuration.
- **Simulated instruments** — everything can be tried without hardware, and
  simulated results are marked as such.
- **HTTP API and command line** — for scripts and CI.

## Highlights

- **Zero mandatory core dependencies** — the platform core is pure Python;
  instrument backends opt in via extras (`gui`, `analysis`, `aoi`, `sdr`, …).
- **Instrument HAL layer** — USB/serial instruments (Digilent, PCAN, HackRF,
  Seek Thermal, AD3 power bench) behind a uniform driver interface.
- **Mobile as sensors** — Android phones become stereo3D cameras and
  microphone-array nodes over ADB + Termux.
- **FlowLab scenario engine** — declarative test scenarios with codegen for
  HIL targets.

## Documentation map

| Area | Start here |
|---|---|
| Installation & running (incl. Docker) | [Getting Started](getting-started.md) |
| Your first test, step by step, no hardware | [First steps](first-steps.md) |
| Every page of the web UI | [User guide](user-guide.md) |
| Profile, limits and bench file formats, verdicts | [Test profiles and limits](test-profiles.md) |
| Commands, environment variables, HTTP API | [Reference](reference.md) |
| Error messages and their fixes | [Troubleshooting](troubleshooting.md) |
| System design | [Enterprise Architecture](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/architecture/ENTERPRISE_ARCHITECTURE.md) |
| Spectroscopy pipeline | [Mobile Spectroscopy](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/modules/mobile-spectroscopy.md) |
| Stereo3D phone tracking | [Mobile Stereo3D Tracking](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/modules/mobile-stereo3d-tracking.md) |
| Acoustic noise localization | [Acoustic Noise Localization](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/modules/mobile-acoustics-noise-localization.md) |
| AOI / machine vision | [AOI Machine Vision](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/modules/aoi-machine-vision.md) |
| Local LLM tool bridge | [LM Studio MCP](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/modules/lm-studio-mcp.md) |
| Bench wiring | [AD3 Wiring Guide](hardware-ad3-wiring-guide.md) |
| Thermal camera driver | [Seek Thermal Integration](https://github.com/xsession/pyontrust/blob/245357b00c7de4f1e2c86cbfe062522ab19d521a/docs/hardware/seek-thermal-integration.md) |

## Repository layout

```
pyontrust/
├── src/pyontrust/        # platform core (gateway, HAL, analysis, instruments)
├── data/                 # sample profiles, limits and bench files
├── scripts/              # launchers (.py / .sh / .bat) and build tooling
├── docs/                 # MkDocs site source (see mkdocs.yml)
├── tests/                # test suites per module
├── android-app/          # companion Android helper APKs
└── docker-compose.yml    # containerised lab bench
```

## Building the documentation site

```bash
pip install mkdocs
mkdocs serve            # live-reload at http://127.0.0.1:8000
# or
mkdocs build && python -m http.server -d site 8080
```
