# UI

Design what the user sees: an operator panel on a computer, or the screen of a display on your board.

| | |
|---|---|
| **Open it** | the **UI** button of the activity bar (no keyboard shortcut) |
| **Needs** | the `externals/astro_ui_designer` submodule and Node 22 or newer. For display screens also an LVGL 9 source tree and `cc` to draw, and `arm-none-eabi-gcc` and Renode to run on the board |
| **Works on** | a folder of real sources that you choose. It starts on `~/.local/share/embeddyn/ui` (`EMBEDDYN_UI_HOME`). A display's screen is a folder with `screen.astro-ui.json`, `ui.c` and `ui.h` |

![The UI workspace with the designer's start page](../images/lab-ui.png)

This tab is a frame around another program: the [Universal UI Designer](../tools/ui-designer.md). The Lab starts
it as a child process and stops it when the Lab stops. The designer reads and writes real sources: web pages
(Astro, React, Vue, Svelte, HTML), Qt Quick, Python GUIs and LVGL screens. Its own manual is on the tool page. This
page is about what the Lab adds: it opens your folders in it, and it draws and runs a display's screen beside it.

## When to use it

- Your product has a display and you want to design its screen and see it on the emulated board.
- You need an operator panel for a machine and want to edit its real sources visually.
- You want to know how much flash and RAM a screen costs before the hardware exists.

## Your first five minutes

1. Open the Lab and click **UI**. The pill says `running`. If it says `stopped`, press **▶ Start**. With
   `setup needed` or `not found`, press **Setup**: the side panel says what is missing.
2. The designer's start page is in the frame. The folder it has open is shown in the toolbar, after the version.
3. Press **Open folder…** and choose a folder with the sources of a panel. The designer opens it as its workspace.

Now the screen of a display. You need a board with a display part (an ILI9341, ST7789, SSD1306 or SH1106, or a
display module).

4. In the board editor, select the display and press **Design the screen (LVGL)…**. The Lab makes the screen's
   folder and this tab opens on it. The canvas is the glass at its real size in pixels.
5. Design, then save in the designer. A column beside the frame shows **LVGL draws**: your screen compiled with
   LVGL on this computer. It is drawn again after every save.
6. Press **Build & run on the board**. The Lab builds the firmware for the board's chip, runs the board in Renode
   and shows **On the emulated board**: what the display model shows.

## What is on the screen

| Control | What it does |
|---|---|
| **Open folder…** | opens another folder of this computer as the designer's workspace |
| **Setup** | shows or hides the setup panel: source, Node, folder and the process output |
| **Check again** | looks for the designer and Node again |
| **▶ Start**, **■ Stop** | start and stop the designer |
| **⟳** | reloads its page |
| **⧉ Window** | opens it in a browser window of its own |

While a display's screen is open, the column **Screen** is added on the left:

| Control | What it does |
|---|---|
| **LVGL draws** | the picture LVGL makes of your design |
| **On the emulated board** | the picture the board's display model shows after a run |
| **Draw with LVGL** | compiles `ui.c` with LVGL on this computer and draws it. The designer's Save does this too |
| **Build & run on the board** | builds the firmware and runs the board in Renode |
| **Use on the board**, **Back to the board** | return to the board editor; a built firmware becomes the board's firmware |
| **Close** | closes the screen; the designer opens its folder as a plain workspace |

## The modes of the designer, with pictures

The buttons at the top change how you look at the same page or screen.

| Mode | What you do there |
|---|---|
| **Design** | place parts from the palette, move them, set their properties |
| **Prototype** | connect parts to pages: which click leads where, with which animation |
| **Split** | the canvas and its source beside each other |
| **Code** | the source alone; **Sync Selection** finds the selected part in it |
| **Preview**, **Simulate** | use the page: clicks, states and bindings work, and the events are listed |
| **Lab** | reusable components one by one, with stories and tests |
| **Dev** | what a developer needs: sizes, distances, colours and tokens of the selection |

**Prototype** draws the way through the screens: where it starts, and which click leads where.

![The Prototype mode](../images/lab/ui-prototype.png)

**Split** shows that nothing is hidden: every change on the canvas is a change in the source file.

![Canvas and source side by side](../images/lab/ui-split.png)

**Code** is the same source alone, with **Sync Selection**:

![The Code mode](../images/lab/ui-code.png)

In **Simulate** the page runs. On the right are the values of its state, the hotspots and the event log:

![A page being used in the simulator](../images/lab/ui-simulate.png)

**Dev** measures: the box model of the selection, its colours, and whether it is marked as ready.

![The Dev mode](../images/lab/ui-dev.png)

## How it connects to the rest

- **From a board.** **Design the screen (LVGL)…** in the board editor is the way in for displays. The wiring of
  the panel comes from the board.
- **Back to the board.** **Use on the board** makes the firmware with this screen the board's firmware. In a
  project, the board's card then shows the screen live and takes touches. Build the project in
  [Design](design.md).
- **Your own code** goes in other `.c` files of the screen's folder. The designer never touches them. If one of
  them defines `ui_ready()`, it runs once the screen is built.
- **From the harness.** The **UI designer** link of a display's BOM line in [Harness](harness.md) opens this tab.

A designer that is too old to be shown in a frame still works: the tab then tells you to press **⧉ Window**.

## Go deeper

- [UI workspace](../reference/lab.md#ui-workspace) in the Lab reference: the launch token, variables and API.
- [Screens of displays (LVGL)](../reference/lab.md#screens-of-displays-lvgl): the screen folder, the supported
  chips and panels, and what drawing and building need.
- [Universal UI Designer](../tools/ui-designer.md): the frameworks it edits and how to run it alone.
- [Lecture 10: State machines, HMI and displays](../lectures/10-states-hmi/index.md).
