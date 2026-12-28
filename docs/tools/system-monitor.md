# System Monitor

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** starts at its
    [overview](../services/system_monitor/index.md); the [tutorial](../services/system_monitor/tutorial-index.md) goes
    through the pages one by one.

System Monitor shows what the computer itself is doing: temperatures, clocks, power, load, the state of the drives and
drivers. It also tests whether the computer is stable, and measures how fast it is. In embeddyn it answers the question
behind many slow simulations: *is it the model, or is it the computer?*

![The Computer workspace of the Lab](../images/lab-computer.png)

## What it is used for in embeddyn

| Question | Where to look |
|---|---|
| A long run became slower after some minutes. Why? | **Graphs**: temperature and clock of the processor. A hot chip lowers its clock |
| Which program takes the memory? | **Overview** |
| Is the disk full, and with what? | **Disks** |
| Can this computer run a whole night? | **Tests**: a stability test with a temperature at which it stops |

![Temperatures and load over five minutes](../images/lab/computer-graphs.png)

![Setting up a stability test](../images/lab/computer-tests.png)

## Building

The Lab does it: the first time you open **Computer** it fetches the submodule and builds the program with
[Rust](https://rustup.rs), which takes a few minutes. Without Rust, install the ready program:

```bash
embeddyn services install system-monitor
```

## How embeddyn uses it

- The **Computer** workspace starts the program on localhost and shows its dashboard
  (`embeddyn/mechatronics/gui/computer.py`). It starts when the tab is opened, not with the Lab.
- **One for the computer.** A System Monitor of the same user that runs already is joined instead of starting a second
  one, because only one can record the history. The joined one goes on when the Lab stops.
- **Same guard as the Lab.** The dashboard is handed on under the Lab's own address, `/computer/`, so the Lab's access
  token protects it too.
- **From the command line**, `embeddyn mechatronics computer` prints temperatures, load, power and fans.
- **The AI assistant** of the Lab can read the sensors.

| Variable | Meaning |
|---|---|
| `SYSTEM_MONITOR_BIN` | the program to use |
| `SYSTEM_MONITOR_HOME` | another copy of the source than `externals/system_monitor` |

Its settings and history are its own: `~/.config/system-monitor` and `~/.local/share/system-monitor`.

## Its own documentation

| Topic | Page |
|---|---|
| The first look, and what to click | [First look](../services/system_monitor/tutorial-first-look.md) |
| Recording, graphs and export | [Watch and record](../services/system_monitor/tutorial-watch.md) |
| Stability tests and benchmarks | [Test the PC](../services/system_monitor/tutorial-test.md) |
| Folders that grow, bad sectors | [Disks](../services/system_monitor/disks.md) |
| All commands | [Command line](../services/system_monitor/cli.md) |

The Lab's page is [Computer](../lab/computer.md).
