# Health

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/health.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/health.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/health.md). To change it, change it there.


The Health page reads the sensors and the system's logs for you. It answers four questions: is a drive about to fail, what slows this PC down, is something set up badly, and what happened before a crash. Nothing is changed or repaired.

From the command line: `system-monitor health`.

## Drives

| What it says | What to do |
| --- | --- |
| The drive predicts its own failure, cannot read some sectors, or its error count is growing | Back up now and replace it |
| It has replaced some sectors, and the count stays the same | Keep a backup and watch it |
| New transfer errors | Replace or reseat the SATA cable |
| 90 % or more of the write endurance is used | Plan a replacement |

It also estimates how long the write endurance lasts at the pace so far. That needs at least a week of [history](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/graphs.md#history).

"No warning signs" does not mean healthy. In a study by Google (2007), more than half of the failed drives had shown none of the strongest signs. In Backblaze's figures (about 2016), 77 % of failed hard drives had at least one error count above zero, and so did 4 % of the working ones. SSDs are less predictable still.

If a [search for bad sectors](disks.md#bad-sectors) found some, that is listed here too.

Drive health needs `smartctl` and administrator rights. See [Sensors](sensors.md#linux).

## Speed

For the last hour, this part says what held the clocks back and for how long: heat, the power limit, or a power warning from the PC or its power supply. A power limit at full load is normal. Heat is worth fixing.

A cause is only listed if the clock really dropped under load.

Available for NVIDIA GPUs, and on Linux for Intel processors and for AMD and Intel GPUs. AMD GPUs report it from about the RX 5000 series on, and not all of them do.

## Setup

| Check | Available on |
| --- | --- |
| A drive is nearly full, or will be within 60 days | All systems |
| Memory runs below the speed it is sold with | Windows, Linux |
| There is only one memory module | Windows, Linux |
| A screen runs below its refresh rate | Windows, Linux with X11 |

The memory's speed comes from the module and its part number, so not every slow module is noticed.

## The last 30 days

The timeline shows starts and shutdowns, unexpected restarts, hardware errors, crashed programs, and changes to drivers, firmware and the kernel. While the monitor runs, it also notes when the PC slept and how much battery that took. More than 1 % an hour is a lot.

For an unexpected restart it adds what is known: the blue screen code or the power button on Windows, the last temperatures and programs that were [recorded](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/graphs.md#history), whether a [test](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/benchmarks.md) of this program was running, and the drivers changed in the three days before. A driver in that list is a suspect, not proof.

| System | Source |
| --- | --- |
| Windows | Event log, including drivers that Windows blocks or will block |
| Linux | `last`, the journal, crash files, and the logs of apt, pacman or rpm |
| macOS | Crash and panic reports |

On every system, the monitor also compares the driver versions each time it starts.

Linux also lists system services that failed to start.
