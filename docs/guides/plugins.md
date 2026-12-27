# Plugins

A plugin adds something to embeddyn without changing embeddyn: parts, a workspace of its own, design checks, tools for the AI
assistant, commands, boards or emulations. It is a folder, as a rule a git repository.

![The Energy workspace, made by a plugin](../images/lab-plugin-energy.png)

## Use a plugin

1. Open **Settings** (Alt+0) and go to **Plugins**. The button **Plugins…** in **All workspaces** (Ctrl+Shift+K) goes there too.
2. Enter the folder of the plugin, or the address of its git repository, and press **Add**.
3. Press **Switch on**.

embeddyn comes with one plugin to try: **Energy**. Switch it on and run a project. It adds up every signal in watts and says how
long a battery lasts.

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

### Test and share it

```bash
embeddyn plugin check ~/plugins/motor-tests
```

It loads the plugin, makes one of each part, and ends with 1 when something is wrong, for CI.

- **git:** others add the address of the repository.
- **pip:** give your package an entry point in the group `embeddyn.plugins` that names the Python package with
  `embeddyn-plugin.yaml` in it. It then shows in the list, switched off.
- **Servers and CI:** folders in `$EMBEDDYN_PLUGINS` are on without a click.

The complete example is `examples/mechatronics/plugins/energy`.

## Limits

- A plugin is not shut off from the rest of the computer: there is no sandbox.
- Python packages that a plugin needs are named (`packages:`) but not installed for you.
- A plugin cannot yet add a new simulation backend beside Renode, ngspice and MuJoCo.
- Switching a plugin with a workspace on or off loads the Lab's page again. Your project stays, unsaved changes too.
