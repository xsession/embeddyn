# Command line

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/cli.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/cli.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/cli.md). To change it, change it there.


Without a command, `system-monitor` starts the dashboard. Add `--help` to any command for all its options.

| Command | Purpose |
| --- | --- |
| `serve` | Start the dashboard. `--no-open` leaves the browser alone, `--port` changes the port |
| `sensors` | Print all sensors. `--watch` repeats, `--json` prints JSON |
| `record <file>` | Record sensors to a file. See [export](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/graphs.md#from-the-command-line) |
| `drivers` | Scan drivers. `--problems` shows only what needs attention |
| `health` | Judge the drives, explain slowdowns, list recent crashes. See [Health](health.md) |
| `space <folder>` | Show what takes the space, and what grew since an earlier scan. See [Disks](disks.md) |
| `surface <drive>` | Search a drive for bad sectors, by reading only. Without a drive, list them. See [Disks](disks.md#bad-sectors) |
| `updates` | Ask the system for newer drivers and firmware. See [Drivers](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/drivers.md#look-for-updates) |
| `frames <files>` | Judge recordings from MangoHud or PresentMon. See [Tests](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/benchmarks.md#frame-times) |
| `info` | Describe the hardware |
| `notify-test` | Send a test message to every phone and chat in the settings |
| `autostart on` | Start the monitor when you sign in; `off` undoes it |
| `stress <test>` | Test stability: `cpu`, `linpack`, `memory`, `cpu-ram`, `gpu`, `vram`, `power`, `combined`, `storage`, `latency` or `monitor` |
| `bench <test>` | Run a test with different settings and compare |
| `schedule [name]` | Run a schedule saved in the dashboard; without a name, list them |
| `watch -- <program>` | Run another program and record the sensors meanwhile |
| `mcp` | Offer the monitor to AI programs. `--install` sets one up, `--list` shows the tools. See [MCP server](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/assistant.md#mcp-server) |
| `report <file>` | Save hardware, drivers and sensors as a web page |
| `reports` | Compare saved runs. `--format` and `--output` choose where it goes |

`stress gpu --list-gpus` prints the GPU numbers that `--gpu` takes.

`--config <file>` works with every command and picks another [settings file](settings.md).

`surface` exits with 0 only if the whole drive could be read. `stress`, `schedule` and `watch` exit with 0 only if everything passed. Files are never overwritten.

## Use it from another device

```sh
system-monitor serve --address 0.0.0.0 --token "a-long-random-secret" --no-open
```

Then open `http://<this PC>:8642` and enter the token. You can also set the token in the `SYSTEM_MONITOR_TOKEN` variable, which keeps it out of the process list.

!!! warning
    The connection is not encrypted, and whoever has the token can start tests on this PC. Use it only on a network you trust, or through a VPN or SSH tunnel.
