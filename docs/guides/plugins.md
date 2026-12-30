# Plugins

A plugin adds something to embeddyn without changing embeddyn: parts, simulators, a workspace of its own, design checks, tools for the AI
assistant, commands, boards or emulations. It is a folder, as a rule a git repository.

![The Energy workspace, made by a plugin](../images/lab-plugin-energy.png)

## Use a plugin

1. Open **Settings** (Alt+0) and go to **Plugins**. The button **Plugins…** in **All workspaces** (Ctrl+Shift+K) goes there too.
2. Enter the folder of the plugin, or the address of its git repository, and press **Add**.
3. Press **Switch on**.

embeddyn comes with two plugins:

- **Energy** adds up every signal in watts after a run and says how long a battery lasts.
- **Program** makes [your own simulation program](#use-your-own-simulation-program) a part of a project.

!!! warning "A plugin is program code"
    Switched on, it runs with your rights: it can read and change your files. Only switch on plugins whose author you trust.
    embeddyn runs nothing of a plugin before that, and a project never switches one on.

| Button | What it does |
|---|---|
| **Switch off** | the plugin runs no longer; its settings are kept |
| **Update** | gets the newest version from its git repository |
| **Remove** | embeddyn forgets the plugin; its files stay |
| **Load again** | reads the code of the plugins again, after you changed it |

The same in a terminal:

```bash
embeddyn plugin list
embeddyn plugin add ~/plugins/energy
embeddyn plugin on energy
embeddyn plugin set energy battery_wh=50
```

A project that uses a part of a plugin needs that plugin. Without it, the run stops and names the plugin that is missing.

If a plugin keeps embeddyn from starting, start it once with `EMBEDDYN_NO_PLUGINS=1`, or switch the plugin off with
`embeddyn plugin off <id>`: that command loads no plugin before it.

## Use your own simulation program

With the plugin **Program** a program in any language takes part in a run, beside the firmware and the circuits.

![A program calculates a cooling fin; a slider sets its power](../images/lab-plugin-program.png)

1. Switch **Program** on and place **Simulation program** from the library.
2. Enter its **command**, such as `python3 rod.py`. It runs in the project's folder. On Windows `lag` also starts a `lag.exe` in that folder, and `python3` any Python that is installed.
3. Name its inputs in **takes** and its outputs in **gives**, each with its unit: `hot_end [degC], cold_end [degC]`. They become the pins.
4. Wire it and press **Run**.

The program reads lines from its standard input and answers with one line of numbers:

| embeddyn writes | The program answers |
|---|---|
| `start 10.0` (the inputs at time 0) | `25.0 25.0` (the outputs at time 0) |
| `step 0.1 10.0` (calculate up to 0.1 s, with these inputs) | `25.9 25.0` |
| `stop` | nothing, it ends |

It must send each answer at once (`flush`). What it writes to its standard error is shown when it fails. When it gives no answer
for 20 s, the run stops; the time is a setting of the plugin.

Examples are in `examples/mechatronics/plugins/program/demo`: a cooling fin in Python (`fin.yaml`, `rod.py`) and the shortest program in C (`lag.c`).

## Make a plugin

**Make a new one** in the same card, or:

```bash
embeddyn plugin new ~/plugins/motor-tests --name "Motor tests"
```

You get a small plugin that works, with one example of each thing. Change it, then press **Load again**.

| File | What is in it |
|---|---|
| `embeddyn-plugin.yaml` | id, name, version, workspace, settings |
| `plugin.py` | `setup(plugin)`: registers what the plugin adds |
| `parts.py` | the classes of its parts |
| `web/` | the page of its workspace |
| `skills/<name>/SKILL.md` | recipes for the AI assistant |
| `boards/`, `parts/`, `emulations/`, `designs/`, `models/`, `platforms/`, `displays/`, `actuators/`, `controls/` | files as in a [private library](private-library.md); no code needed |

### What `setup(plugin)` can register

| Call | What it adds |
|---|---|
| `plugin.part("parts:Meter", "Power meter")` | a part whose behaviour is a class, as in [Write a Python plant](python-plant.md) |
| `plugin.backend("engine:Solver", "My solver")` | a [simulator](#add-a-simulator) |
| `plugin.start(doc)` | something to begin with in the mechanism or the system editor |
| `@plugin.rule("unit", "Power without a unit")` | a check for the **Check** button |
| `@plugin.on_run("run_finished")` | a function called with each run; what it puts into `run.metrics` is kept with the run |
| `@plugin.get("summary")`, `@plugin.post("save")` | an address for your page: `/api/plugin/<id>/summary` |
| `@plugin.tool("What it does")` | a tool for the AI assistant and the MCP server |
| `@plugin.command("report")` | `embeddyn <id> report` in a terminal |
| `plugin.setting("limit")` | the value of a setting from the manifest |
| `plugin.run()` | the last run of the Lab: `names`, `units`, `rows`, `metrics` |

```python
from embeddyn.mechatronics.drc import found


def setup(plugin):
    plugin.part("parts:PowerMeter", "Power meter")

    @plugin.rule("empty", "Empty project", severity="info")
    def empty(context):
        if not context.nodes:
            yield found("the project has no parts", "empty")

    @plugin.on_run("run_finished")
    def peak(run):
        if "motor.current" in run.names:
            column = 1 + run.names.index("motor.current")
            run.metrics["motor.peak_current"] = max(abs(row[column] or 0) for row in run.rows)
```

A part's class can name the units of its pins: `units = {"power": "W"}`.

### Add a simulator

embeddyn integrates a Python part itself. A simulator calculates on its own: a library, a program, or a device on your bench.
Its class is made from `Engine`:

```python
from embeddyn.mechatronics.adapters.engine import Engine


class Solver(Engine):
    inputs = ("power",)
    outputs = ("temperature",)
    units = {"power": "W", "temperature": "degC"}

    def __init__(self, model: str = "", capacity: float = 50.0):      # the settings in the Lab
        self.model, self.capacity = model, capacity

    def start(self, values):                    # time 0: open files and start programs here
        self.temperature = 25.0

    def step(self, now, until, values):         # calculate up to `until`, in seconds
        self.temperature += values["power"] * (until - now) / self.capacity
        return {"temperature": self.temperature}

    def stop(self):                             # always called, also after an error
        pass
```

| Optional | What for |
|---|---|
| `port_names(settings)`, `port_units(settings)` | class methods: pins that depend on the settings. The Lab asks when it opens a project, so start nothing there |
| `self.folder` | the project's folder, for names of files |
| `self.largest_step` | the step that the user chose under **Calculation** |
| `own_process = True` | runs it in a process of its own: for a library that can crash, or that allows one model per process |
| `save()` and `load(value)` | go on from a checkpoint |
| `event_outputs`, `pop_events()`, `event_inputs`, `receive(...)` | messages, as in a Python part |

In the project's file a simulator is written like a Python part: `backend: python` and `model: embeddyn_plugin_<id>.engine:Solver`.
A class in a file of the project works too, without a plugin: `model: solver.py:Solver`.

### Its page

The page is a frame in the Lab. `/style.css` gives it the look of the Lab, and `/plugin-api.js` connects it:

```html
<link rel="stylesheet" href="/style.css">
<script type="module">
  import { plugin, project, on } from '/plugin-api.js';
  const show = async () => { document.body.textContent = JSON.stringify(await plugin('summary')); };
  on('run-ended', show);
  show();
</script>
```

To change the Lab's own page, name a JavaScript module of `web/` as `script:` in the manifest. It can import the Lab's modules,
such as `/store.js`. These can change from one version of embeddyn to the next.

### Python packages it needs

Name them in `embeddyn-plugin.yaml`. Where pip has another name for a module, or you need a version, write both:

```yaml
packages: [scipy, {cv2: "opencv-python>=4.8"}]
```

Who uses the plugin then sees **Install packages** beside it. The button asks first, and pip installs them into the Python of embeddyn; what is
there already keeps its version. In a terminal: `embeddyn plugin install motor-tests`.

### Test and share it

```bash
embeddyn plugin check ~/plugins/motor-tests
```

It loads the plugin, makes one of each part, and ends with 1 when something is wrong, for CI.

- **git:** others add the address of the repository.
- **pip:** give your package an entry point in the group `embeddyn.plugins` that names the Python package with
  `embeddyn-plugin.yaml` in it. It then shows in the list, switched off.
- **Servers and CI:** folders in `$EMBEDDYN_PLUGINS` are on without a click.

The complete examples are in `examples/mechatronics/plugins`: `energy`, and `program` for a simulator.

## Limits

- A plugin is not shut off from the rest of the computer: there is no sandbox.
- Packages are installed into the one Python of embeddyn. Two plugins that need different versions of the same package cannot both work,
  and the finished desktop program takes no more packages.
- A simulator gets values once per step of the project. It cannot ask for a shorter step in the middle of one.
- Switching a plugin with a workspace on or off loads the Lab's page again. Your project stays, unsaved changes too.
