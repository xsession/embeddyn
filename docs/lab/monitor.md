# Monitor

Plot what a running emulation session sends, and read or write firmware variables by name.

| | |
|---|---|
| **Open it** | the second button of the activity bar, or **Alt+2** |
| **Needs** | a session from the [Emulation](emulation.md) workspace. Firmware variables need an ELF built with `-g` |
| **Works on** | the telemetry points of a session. Every point is stored in the Studio data folder, so an ended session can still be looked at |

![The Monitor plotting three channels of a running session, with the measurements below](../images/lab-monitor.png)

## When to use it

- Your firmware prints values and you want them as curves, not as text.
- You want to measure a signal: smallest, largest, mean, RMS, or the time between two events.
- You want to catch a rare event with a trigger, as on an oscilloscope.
- You want to watch a variable, or change a gain, without adding a print line to the firmware.

The Monitor is for *sessions* (a Renode, OpenOCD or native program started in Emulation). The signals of a project
run are in the instruments of the [Design](design.md) workspace.

## Your first five minutes

You need Renode for this walkthrough.

1. Start a session as in the [Emulation](emulation.md) page (the RC-servo firmware on its platform file).
2. Press **Alt+2**. **Session** shows the session that runs; if not, choose it.
3. Make a first channel by hand. Open **Telemetry injection / test fixture** at the bottom, leave the channel
   `signal` and the value `1`, and press **Inject point**. Change the value and press it a few more times. The channel
   `signal` appears under **Channels** and the plot draws it.
4. Now a real one. Under **Firmware variables**, type `tm.` in **Watch** and choose `tm.frame_count`. The names
   come from the session's ELF (or from the one you choose under **Names from**). The variable becomes a channel
   like the others.
5. Press **Hold**. The picture stands still, the recording goes on. Drag on the plot to look closer; click and
   Shift+click set cursors A and B. The measurements below the plot are now those between the cursors.
6. Press **Live** to follow the newest point again, and **CSV** to save what is shown.

Your own firmware gets a channel with one printed line: `Embeddyn:temperature=21.5`.

## What is on the screen

| Control | What it does |
|---|---|
| **Session** | which session's record is shown |
| **Plot** | time plot, scope, logic analyzer, bar plot, histogram or spectrum of the same points |
| **Window (s)** | how many seconds the live plot shows |
| **Hold** / **Live** | stop the picture or follow the newest point (Space on the plot) |
| **Whole record** | from the first to the last point (F, or a double-click) |
| **a lane each** | every channel gets a strip and a scale of its own |
| **Trigger** | **off**, **each time**, or **once, then hold**; with **Channel**, **Edge**, **Level**, **Hysteresis** and **Before** |
| **Channels** | tick what you want to see; a double-click shows only that one. The list of triggers is below it |
| **Firmware variables** | **Watch** (find a variable by name), **Readings per second**, **Names from** (the ELF), **Attach to OpenOCD…** (a real chip) |
| **Filter the points before they are drawn** | a **Live expression** and a **Filter pipeline JSON** |
| **Telemetry injection / test fixture** | post a point by hand, to try a plot or a trigger |
| **CSV**, **PNG** | every point of the part shown, or the picture |

To write a variable, type a value in its row and press Enter. The value shown afterwards has been read back.

## How it connects to the rest

- Sessions are started and stopped in [Emulation](emulation.md); their text output is in [Logs](logs.md).
- **Attach to OpenOCD…** reads a real chip through an OpenOCD that already runs, for example the one of the
  [Debug probe](probe.md) workspace.
- The firmware files offered in **Names from** are the assets stored in [Firmware RE](firmware.md) or Emulation.
- A program of your own can post points to `/api/studio/sessions/<id>/telemetry`.

## Go deeper

- Reference: [Monitor](../reference/lab.md#monitor): every mouse and key action, how the trigger and the
  measurements count, and the limits of reading variables.
- [Observability](../OBSERVABILITY.md): the line formats a firmware can print.
- [OpenOCD](../tools/openocd.md) for a real chip.
