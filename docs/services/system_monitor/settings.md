# Settings

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/settings.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/settings.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/settings.md). To change it, change it there.


Settings are optional. Create `config.toml` here:

| System | Folder |
| --- | --- |
| Windows | `%APPDATA%\system-monitor` |
| Linux | `~/.config/system-monitor` |
| macOS | `~/Library/Application Support/system-monitor` |

```toml
# Milliseconds between readings (250 to 60000)
interval_ms = 1000

# Readings to keep in memory for graphs
history = 3600

# Days of history to keep on disk; 0 keeps none
history_days = 90

# Whether the history and the alerts name the programs that were busy
record_programs = true

# Whether to watch connections and look for signs of malware and break-ins
watch_network = true

# Sources to turn off
disable = ["smart"]

# LibreHardwareMonitor's web server; on by default on Windows
lhm_url = "http://127.0.0.1:8085/data.json"

# Program to start when an alert is raised or cleared
alert_command = "/home/me/bin/notify.sh"

# Folder for logs, saved runs, schedules, sensor names and alert rules
data_dir = "/home/me/monitor-data"

# Other PCs to show here; repeat for each one
[[remotes]]
name = "nas"
url = "http://192.168.1.20:8642"
token = "a-long-random-secret"
```

More settings: [phone and chat](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/alerts.md#phone-and-chat), [values from your own scripts](sensors.md#values-from-your-own-scripts) and [Home Assistant](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/home-assistant.md).

A misspelled setting is reported when the program starts.

## Sources

| Name | Reads |
| --- | --- |
| `system` | CPU load and clocks, memory, network, volumes, programs |
| `battery` | Battery |
| `nvidia` | NVIDIA GPUs. Turn it off if it keeps a laptop's GPU awake |
| `smart` | Drive health, every two minutes. Sleeping drives are not woken |
| `lhm` | LibreHardwareMonitor |
| `hwmon` | Linux: temperatures, fans, voltages |
| `rapl` | Linux: CPU power and throttling |
| `disk-io` | Linux: drive activity |
| `drm` | Linux: AMD and Intel GPUs |
| `errors` | Linux and Windows: [errors reported by the hardware](sensors.md#hardware-errors) |
| `components` | Windows and macOS: temperatures from the system |

## Data folder

By default: `%LOCALAPPDATA%\system-monitor` on Windows, `~/.local/share/system-monitor` on Linux, and `~/Library/Application Support/system-monitor` on macOS. Started with `sudo`, the program uses root's folders.

The settings of the [assistant](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/assistant.md) are here too, in `ai.json`. Change them in the dashboard.
