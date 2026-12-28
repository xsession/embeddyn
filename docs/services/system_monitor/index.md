# System Monitor

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/index.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/index.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/index.md). To change it, change it there.


System Monitor shows what your computer's hardware is doing, checks its drivers, tests its stability and compares benchmarks. It runs on Windows, Linux, macOS and Android.

The program is a single file. It reads the sensors, and serves a dashboard to your own browser at `http://127.0.0.1:8642`. Nothing is sent anywhere, unless you set up [notifications](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/alerts.md#phone-and-chat) or [Home Assistant](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/home-assistant.md), [look for updates](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/drivers.md#look-for-updates), or connect an [AI model](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/assistant.md#what-leaves-the-pc) that runs elsewhere.

[![The Overview page of the dashboard](assets/docs-assets-tutorial-overview.png)](assets/docs-assets-tutorial-overview.png)

## Where to start

| You want to | Go to |
| --- | --- |
| Learn the program step by step, with pictures | [Tutorial](tutorial-index.md) |
| Understand how it measures, tests and judges | [How it works](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/theory/index.md) |
| Look up one feature | [Guide](sensors.md) |
| Look up a command, a setting or the API | [Reference](cli.md) |

## What it does

| Page | Use it to |
| --- | --- |
| Overview | See the most important values at a glance |
| [Sensors](sensors.md) | Browse every reading with its lowest, highest and average value |
| [Graphs](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/graphs.md) | Plot sensors over time and export the data |
| [Tests](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/benchmarks.md) | Check stability and compare settings |
| [Drivers](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/drivers.md) | Find devices with missing or failing drivers |
| [Network](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/network.md) | See who uses the network or VPN, and spot weak spots, malware and break-ins |
| [Disks](disks.md) | See what takes the space and how fast it grows, and search for bad sectors |
| [Health](health.md) | Find failing drives, causes of slowdowns, and what led to a crash |
| [Assistant](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/assistant.md) | Ask about this PC in your own words, or connect it to Claude and other AI programs |
| [Home Assistant](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/home-assistant.md) | Show this PC's sensors in your smart home |
| [Alerts](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/alerts.md) | Get told here or on your phone when something is wrong |
| Hardware | See what the machine is made of |

## What works where

| | Windows | Linux | macOS | Android |
| --- | --- | --- | --- | --- |
| CPU load and clocks | Yes | Yes | Yes | Clocks only |
| CPU temperature | With [LibreHardwareMonitor](sensors.md#windows) | Yes | Yes | No |
| Fans and voltages | With LibreHardwareMonitor | Yes | No | No |
| CPU power | With LibreHardwareMonitor | As root | No | No |
| NVIDIA GPUs | Yes | Yes | No | No |
| AMD GPUs | With LibreHardwareMonitor | Yes | No | No |
| Drive health (SMART) | With smartctl | With smartctl, as root | With smartctl | No |
| Space by folder and growth | Yes | Yes | Yes | No |
| [Search for bad sectors](disks.md#bad-sectors) | As administrator | Yes | As root, from the command line | No |
| Battery | Yes | Yes | Yes | Yes |
| CPU, memory, GPU and drive tests | Yes | Yes | Yes | Yes |
| Driver scan | Yes | Yes | Extensions only | No |
| Connections and open ports | Yes | Yes | Yes | No |
| [Security checks](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/network.md#live-checks) | Some | Most | Some | No |

Coming from another program? See how it [compares with HWiNFO and OCCT](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/compared.md).

Next: [install it](install.md), then take the [tutorial](tutorial-index.md).
