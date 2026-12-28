# Computer

See what the computer under your simulations is doing: whether the graphics card is too hot, which program takes the
memory, whether a drive is about to fail. The tab shows [System Monitor](https://xsession.github.io/system_monitor/).

| | |
|---|---|
| **Open it** | the button with the screen and the pulse in the **TEST** group of the activity bar |
| **Needs** | nothing. The first time, the Lab builds the program with [Rust](https://rustup.rs), which takes a few minutes |
| **Works on** | this computer, not the open project |

![The Computer tab](../images/lab-computer.png)

## Your first five minutes

1. Open the tab. System Monitor starts by itself.
2. Look at the overview: temperatures, load and memory.
3. Start a long run in [Design](design.md) and come back. The graphs show what it costs, and the list of programs shows which part of it.
4. Open **Health**: it judges the drives and says what slows the computer down.
5. Open **Disks** and press **Scan** beside a drive: a map shows which folders take the space. Tick **daily**, and from
   the next day on it shows which folders grow and how fast. **Bad sectors** reads a drive to find places that cannot be
   read any more.

!!! warning "Stability tests load the whole computer"
    A test makes the processor or the graphics card work as hard as it can, and slows down everything else, a running
    simulation too. Start one when nothing else has to be measured.

## The pages, with pictures

| Page | What it shows |
|---|---|
| **Overview** | the most important values, the busy programs, drives and network |
| **Sensors** | every sensor with its value now, lowest, highest and average. Tick one to plot it |
| **Graphs** | the ticked sensors over time, for comparing and for export |
| **Tests** | stability tests and benchmarks, one or a schedule of them, with limits for the temperature |
| **Drivers** | the drivers of the devices, and what the system would update |
| **Network** | speed, connections, and tests of the line |
| **Disks** | which folders take the space, and bad sectors |
| **Health** | the state of drives and battery, and what slows the computer down |
| **Alerts** | your limits, and what has gone past them |
| **Hardware** | what is in the computer |

**Graphs** has one plot for each kind of value. The table below belongs to the time shown. Click in a plot and it
says which programs were busy at that moment.

![Temperatures and load over five minutes](../images/lab/computer-graphs.png)

**Tests** sets up a run: what to load, how long, on which cores, and the temperature at which it stops by itself.
Finished runs can be compared.

![Setting up a stability test](../images/lab/computer-tests.png)

## Good to know

- **One for the computer.** If System Monitor runs already, the Lab joins it: the tab says **joined**, and it goes on
  when the Lab closes. One that the Lab started stops with the Lab.
- **It watches from when you open the tab.** The Lab does not start it before. To record always, run
  `system-monitor autostart on`; the Lab then joins that one.
- **What it keeps.** Up to 90 days of readings and the names of busy programs, on this computer only, in
  `~/.local/share/system-monitor` (Linux), and the sizes of folders after a scan. It also looks at the network connections of this computer.
  [Its settings](https://xsession.github.io/system_monitor/settings/) change or stop that.
- **Bad sectors need your password.** Reading a whole drive takes administrator rights, so on Linux the system asks in a
  window of its own, on the computer the Lab runs on. The check only reads. [More about Disks](https://xsession.github.io/system_monitor/disks/).
- **From another computer.** If you open the Lab over the network, the tab works there too, behind the Lab's access
  token, and shows the computer that the Lab runs on.

## Without the tab

```bash
embeddyn mechatronics computer                    # temperatures, load, power, fans
embeddyn mechatronics computer "gpu temperature"  # only sensors with these words
```

The [AI assistant](assistant.md) can look too: ask it "is the graphics card too hot?".

## If it does not work

| You see | Do this |
|---|---|
| **Rust is not installed on this computer** | install it, then press **Check again**. Or install the ready program: `embeddyn services install system-monitor` |
| It does not start | press **Setup** and read **Process output** |
| Values are missing | some sensors can only be read by an administrator; System Monitor lists them, with the reason |

| Setting | Meaning |
|---|---|
| `SYSTEM_MONITOR_BIN` | the program to use; also in **Settings › Tools** |
| `SYSTEM_MONITOR_HOME` | another copy of its source than `externals/system_monitor` |
