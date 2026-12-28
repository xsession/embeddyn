# 4. Find problems

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/system_monitor/docs/tutorial/problems.md. Do not edit here. -->
!!! info "This page belongs to System Monitor"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorial/problems.md`](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/tutorial/problems.md). To change it, change it there.


Two pages look for trouble by themselves. Neither changes anything on your PC.

## Check the drivers

Open **Drivers**. The scan takes a few seconds.

[![The Drivers page with three findings on the left and all devices on the right](assets/docs-assets-tutorial-drivers.png)](assets/docs-assets-tutorial-drivers.png)

1. Read **Findings** from the top. The worst comes first.
2. Each one says what was found, then what to do, often with a command.
3. Press **Copy** and run the command in a terminal, once you know what it does.
4. Press **Scan again** and check that the finding is gone.

In the picture, Linux finds no touchpad, although this is a laptop. The page suggests a BIOS setting, a driver to load, and a look at the cable.

**Look for updates** asks your system for newer drivers. It installs nothing.

## Check the condition

Open **Health**.

[![The Health page: causes of slowdowns on the left, the last 30 days on the right](assets/docs-assets-tutorial-health.png)](assets/docs-assets-tutorial-health.png)

*The timeline shows example data.*

On the left is what needs attention now:

- **Drives** warns before a drive fails. This needs `smartctl`; the page says so if it is missing.
- **Speed** says what holds the clocks back. In the picture, it is heat.
- **Setup** finds things such as a nearly full drive or slow memory settings.

On the right is what happened in the last 30 days. If your PC restarted by itself, look for **unexpected restart**. The entry shows the last temperatures, the busy programs, and any driver that changed shortly before.

## Ask for help

Press **Save report** at the top. It saves the hardware, the drivers and the sensors as one web page that you can send to someone who helps you. Read it first, because it describes your PC in detail.

More: [Driver scan](https://github.com/xsession/system_monitor/blob/6d21fcc963a1aa6522b773d45250c514a715c13d/docs/drivers.md) and [Health](health.md). Next: [get told](tutorial-alerts.md).
