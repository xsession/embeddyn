# 1. First look

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/tutorial/first-look.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorial/first-look.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/tutorial/first-look.md). To change it, change it there.


## Install and start

1. [Install System Monitor](install.md) for your system.
2. Start **System Monitor** from the menu, or run this in a terminal:

    ```sh
    system-monitor
    ```

Your browser opens `http://127.0.0.1:8642`. That address means "this PC", so nobody else can open it.

## Read the Overview

[![The Overview page: tiles with small graphs on top, tables below](assets/docs-assets-tutorial-overview.png)](assets/docs-assets-tutorial-overview.png)

- **The tiles** show the value now, with its recent course below it.
- **CPU threads** has one bar for each logical CPU. The number at the right is its clock in MHz.
- **Programs** lists what is busiest. Start here when the fan gets loud. For Python, Docker and similar, it [shows what runs inside](sensors.md#programs).
- **Temperatures** puts the hottest part first. A value turns orange or red as it nears its limit.
- **The status line** at the bottom says whether the dashboard is connected and whether an alert is up.

On the left are the other pages: Sensors, Graphs, Tests, Drivers, Network, Disks, Health, Alerts and Hardware. Point at an icon to see its name.

## Try the buttons on top

1. Press **Reset min/max**. The lowest, highest and average values start again from now.
2. Start a program that works the PC, and watch the **Highest** column.
3. Press **Hold** to freeze the numbers while you read them. Press it again to go on.
4. Press **Theme** if you prefer a light page.

!!! question "Is a value missing?"
    On Windows, temperatures of the CPU and the board need [LibreHardwareMonitor](sensors.md#windows). On Linux, CPU power and drive health need root. If a source could not be read, the Overview says why.

Next: [watch and record](tutorial-watch.md).
