# Logs

Read what the sessions printed, find the first error, and let the Lab explain a Cortex-M crash.

| | |
|---|---|
| **Open it** | the page button of the activity bar, or **Alt+9** |
| **Needs** | nothing. An ELF with debug information (built with `-g`) turns addresses into function names |
| **Works on** | the log lines of emulation sessions, kept in the Studio data folder |

![The Logs tab](../images/lab-logs.png)

## When to use it

- A session stopped and you want to know why.
- The output is long and you only want the errors, or only the lines of one source.
- The firmware crashed with a fault and printed registers you cannot read by eye.
- You got a crash report from a colleague or from a real board and want it explained.

## Your first five minutes

1. Start a session in [Emulation](emulation.md) and let it run for a moment.
2. Press **Alt+9**. Choose the session under **Session** (or leave **All**) and press **Refresh**.
3. Press **Live**: new lines are now read every second.
4. Narrow the list. Set **Level** to `ERROR`, or type a word under **Contains**, or a source such as `stderr`
   under **Source**.
5. Press **First error**. The view goes to the oldest error of the list. Start reading there: later errors are
   often only its result.
6. Under **Firmware**, choose the ELF that runs. Every code address in a line now has its function and source line
   behind it.
7. After a fault, press **Explain crash**. The Lab looks for the last crash report in the session and says what the
   fault bits mean, what lies at the address that was used, and in which function it stopped.
8. **Export CSV** saves the list as it is filtered.

## What is on the screen

| Control | What it does |
|---|---|
| **Session** | one session, or **All** |
| **Level** | DEBUG, INFO, WARNING or ERROR |
| **Source** | where the line came from: `stdout`, `stderr`, `emulation` |
| **Contains** | text in the message |
| **Firmware** | an ELF with debug information: addresses get their function and source line |
| **Refresh**, **Live** | read once, or every second |
| **First error** | goes to the oldest error of the list |
| **Explain crash** | explains the last crash report of the session. It reads Cortex-M fault registers and Zephyr's fatal error output |
| **Paste a report…** | the same for a report from somewhere else |
| **Export CSV** | the list as a file |

The explanation says so when it cannot know. A Cortex-M0, M0+ or M23 has no fault status registers. An address
outside the chosen firmware means the wrong file is chosen.

## Explaining a crash, with pictures

![A list of lines from a session, with warnings and errors in colour](../images/lab-logs.png)

You need no session for this. Press **Paste a report…** and paste what the firmware printed, even if it is only a
few register values:

![A report with three fault registers and two addresses](../images/lab/logs-paste.png)

The explanation stands above the list:

![The bus fault explained](../images/lab/logs-explain.png)

Here it says that a read or write was refused, that the stacked program counter is the instruction that did it,
and that the address belongs to a peripheral whose clock is off or that the chip does not have. It also says why
the fault arrived as a hard fault. With the right file in **Firmware**, the function and the source line stand
behind both addresses.

## How it connects to the rest

- The sessions come from [Emulation](emulation.md); their numbers are plotted in the [Monitor](monitor.md).
- The firmware files in **Firmware** are the assets stored in [Firmware RE](firmware.md).
- **Paste a report…** takes the text of the **Crash** page of the [Debug probe](probe.md) workspace, which reads
  the registers of a halted chip.
- The messages of a *project run* are not here: they are on the **Console** page of the dock in
  [Design](design.md).

## Go deeper

- Reference: [Logs workspace](../reference/lab.md#logs-workspace).
- [Troubleshooting](../user/TROUBLESHOOTING.md) and [Observability](../OBSERVABILITY.md).
- [Debug probe and FPGA loader](../reference/lab.md#debug-probe-and-fpga-loader-workspaces): the Crash page.
