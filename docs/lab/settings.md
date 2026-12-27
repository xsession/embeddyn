# Settings

Tell the Lab where to save things, how new projects start, how runs start, and where its tools are.

| | |
|---|---|
| **Open it** | the gear button at the bottom of the activity bar, or **Alt+0** |
| **Needs** | nothing |
| **Works on** | `lab-settings.yaml` in the Lab's data folder |

![Lab settings: saving locations, new projects, running and tools](../images/lab-settings.png)

## When to use it

- A tool shows as missing and you know where it is installed.
- You want your boards, parts or projects in a folder of your own, for example in a Git repository.
- Every new project should start with another time step or run length.
- You want to know what the Lab stores and whether anything leaves this computer.

## Your first five minutes

1. Press **Alt+0**. The page starts with **Lab settings**, in four groups.
2. Look at **Tools**. Each line is a program the Lab starts: Renode, OpenOCD, GDB, Arm GCC, Node.js, ngspice,
   Webots. An empty field means the default, which the page shows.
3. Type the path of a tool, or use **Browse…** beside the field. Press **Save settings** (Ctrl+S). The next run
   or tool start goes by it. A tool that already runs keeps what it had.
4. Hover the name of a setting: the tooltip names the environment variable behind it (`RENODE_BIN`,
   `EMBEDDYN_BOARDS_DIR` …). A variable that was set before the Lab started wins over the file, and the page says so.
5. Changed your mind? **↺** beside a setting goes back to the default.
6. Read **Studio data** further down: the data folder and what is in it.

## What is on the screen

| Area | What it does |
|---|---|
| **Saving locations** | the folders for projects, own boards, display modules, actuators, Renode emulations, control designs, Builder parts, LED layouts, datasheets, the caches and the Harness data |
| **New projects** | the time step and run length that **New** gives a project |
| **Running** | real time, speed and mock hardware as the toolbar starts, and whether the workspace services start with the Lab |
| **Tools** | the paths of Renode, OpenOCD, GDB, Arm GCC, Node.js, ngspice and Webots |
| **Save settings** | writes the file and applies it to the running Lab |
| **AI assistant** | which model answers in the [assistant](assistant.md): a local server, llama.cpp run by the Lab, Ollama or Claude |
| **Plugins** | parts, workspaces, checks and commands that others made, or you: see [Plugins](../guides/plugins.md) |
| **Studio data** | the health of the local store |
| **Toolchain** | how the engines of the Emulation workspace are found (`PATH`, or their environment variables) |
| **Local only** | what stays on this computer: the Lab binds to 127.0.0.1; the AI assistant asks only the model chosen for it |
| **Downloads** | **Renode component models (.zip)** and **Component catalog (.csv)** |
| **Keyboard** | the shortcuts: Alt+1 … Alt+9 and Alt+0 switch workspace, F5 runs, Ctrl+S saves |

## How it connects to the rest

- **Tools** decides what [Emulation](emulation.md) and a run in [Design](design.md) can start. The same state
  shows as lamps in the status bar.
- **Saving locations** decides where the [Builder](builder.md), [Control](control.md), [LEDs](leds.md) and
  [Harness](harness.md) workspaces, and the board, display, actuator and emulation designers, keep their files.
- **Downloads** gives you the [Catalog](catalog.md) as a file.
- The settings are environment variables. You can set the same ones in a shell or a service file instead.

## Go deeper

- Reference: [Settings](../reference/lab.md#settings) and [files](../reference/lab.md#files) (what the Lab writes
  and where).
- [Installation](../user/INSTALLATION.md) and [local deployment](../DEPLOYMENT_LOCAL.md): the Lab as a service, a
  desktop app or a container.
- [Local security](../SECURITY_LOCAL.md): what "local only" means, and remote access with a token.
