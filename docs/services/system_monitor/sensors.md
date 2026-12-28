# Sensors

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/sensors.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/sensors.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/sensors.md). To change it, change it there.


The Sensors page lists every reading, grouped by device. **Limit** is the maximum the hardware itself declares. Tick a sensor to plot it on the [Graphs](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/graphs.md) page.

**Reset min/max** starts the statistics over, for example just before you launch a game.

**Start logging** writes all sensors to a CSV file, one row per reading, until you stop it. The status bar shows where the file is.

**Hold** freezes the figures so you can read them; recording goes on. **Float** opens the plotted sensors in a small window, which Chromium browsers keep on top of everything else.

## Your own names and sensors

Click a sensor to see its last five minutes, and to give it another name, correct its value or hide it. A corrected value is the measured one times a factor, plus an offset. Alerts, logs and exports use the corrected value.

A **calculated sensor** is the highest, lowest, average or sum of several others, or the first one minus the rest. Tick the sensors, give it a name and add it. "Water temperature minus room temperature" is a typical use.

## Hardware errors

These counters should stay at zero:

| Sensor | Meaning |
| --- | --- |
| Machine check exceptions | The processor found a fault in itself, its caches or its memory path |
| Memory errors | Found by ECC memory. Corrected ones are an early warning |
| PCI Express errors, corrected | A link had to resend data. A few are normal; many point to a bad slot, riser or cable |
| Hardware errors logged | Windows: events from WHEA, checked once a minute |

A [test](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/benchmarks.md) fails when a machine check, memory or WHEA error appears while it runs.

## Other PCs

Start System Monitor on the other PC [with an address and a token](cli.md#use-it-from-another-device), then add it to the [settings](settings.md) here:

```toml
[[remotes]]
name = "nas"
url = "http://192.168.1.20:8642"
token = "a-long-random-secret"
```

Its sensors appear among your own, under its name. You can plot them, log them and set alerts on them. An [alert](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/alerts.md) tells you when it stops answering.

## Values from your own scripts

A program or a file can provide values too. Add this to the [settings file](settings.md):

```toml
[[script]]
name = "Boiler"
command = ["/usr/local/bin/read-boiler", "--celsius"]
kind = "temperature"
seconds = 30

[[script]]
name = "Rack"
file = "/run/rack.txt"
kind = "power"
```

Each may print one number, or up to 100 lines such as `Inlet = 21.5`. You can plot these sensors, log them and set alerts on them.

| Setting | Meaning |
| --- | --- |
| `command` | The program and its arguments. It runs directly, without a shell, and with the monitor's rights |
| `file` | A file to read instead |
| `seconds` | Time between two readings, 60 if absent |
| `kind` | `temperature`, `voltage`, `current`, `power`, `energy`, `fan`, `clock` (MHz), `load`, `level` (%), `data`, `throughput` (bytes), `duration` (seconds) or `count` |
| `category` | Where it is listed: `cpu`, `gpu`, `memory`, `storage`, `network`, `battery` or `board` |

If a program fails, the Overview page says why.

## Programs

The Overview page lists the busiest programs. Click a column to sort by processor, memory, disk or GPU use. A dash means that the system does not say: on Linux, disk use of other users' programs needs root.

[![The list of programs: python with its scripts, and containers with what runs in them](assets/docs-assets-tutorial-programs.png){ width="380" }](assets/docs-assets-tutorial-programs.png)

*Example data.*

The list looks inside programs that run other programs:

- **Scripts.** Python, Node.js, Java, shells and similar show which script or `.jar` they run. If a script has a common name such as `main.py`, its folder is shown too.
- **Containers.** On Linux, a Docker or Podman container shows its name and what runs in it. Without access to Docker, it shows the start of its id. On Windows and macOS, containers run in a virtual machine and appear as one program.
- **Groups.** Processes that belong together are added up. Click the name to open or close a group. Shared memory is counted for each process, so a group's memory can look too high.

The history, alerts and the Network page use the same names, for example `train.py (python) in trainer`. Command lines are never shown or stored, because they can contain passwords.

If a sensor exists but cannot be read, the Overview page says why.

## Windows

Windows does not let ordinary programs read motherboard chips. [LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor) has the driver for that, and System Monitor reads its values:

1. Install and start LibreHardwareMonitor as administrator.
2. In its **Options** menu, turn on the remote web server.

Its sensors appear within 15 seconds. If you changed its port, set [`lhm_url`](settings.md).

NVIDIA GPUs work without it.

## Linux

Readings come from the kernel. Two need root:

- **CPU power.** The kernel keeps the energy counters root-only because they can leak secrets to other programs.
- **Drive health.** Install `smartmontools` as well.

```sh
sudo system-monitor
```

If your motherboard's fans and voltages are missing, `sudo sensors-detect` from the `lm-sensors` package finds the kernel module that provides them.

## macOS

Temperatures, battery, load, memory, drives and network are available. Install `smartmontools` for drive health.

## Other tools

[Prometheus](https://prometheus.io) can collect everything from [`/metrics`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/api.md#prometheus).
