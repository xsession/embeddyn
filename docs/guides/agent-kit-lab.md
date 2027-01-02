# The Lab's tools for agents

`embeddyn-lab` is an MCP server: an agent with a local model, such as Qwen3.8 27B, builds embeddyn projects with it, runs them and reads
the results. Eight skills tell the model how. The [assistant in the Lab](../lab/assistant.md) uses the same tools and skills without
any setup; use the server when the agent should also write files, or work without the Lab's window.

## Install

The server needs only embeddyn's own Python. See first what it would write, then let it write:

=== "Hermes Agent"

    ```bash
    python -m embeddyn.agents.lab --config hermes
    ```

    ```bash
    python -m embeddyn.agents.lab --install hermes
    ```

    This adds `embeddyn_lab` to `mcp_servers` in Hermes' `config.yaml` (your comments stay, a copy of the old file is kept) and links the
    skills into `skills/embeddyn-lab`. If your Hermes folder is not `~/.hermes`, set `HERMES_HOME` or add `--home FOLDER`. Then:

    ```bash
    hermes mcp test embeddyn_lab
    ```

=== "LM Studio"

    ```bash
    python -m embeddyn.agents.lab --install lmstudio
    ```

    This adds `embeddyn-lab` to `~/.lmstudio/mcp.json`. Turn it on for a chat under **Integrations**. LM Studio has no skills folder: the
    model reads them with the tool `skill`.

=== "Another client"

    ```bash
    python -m embeddyn.agents.lab --config json
    ```

    prints an entry for `mcpServers`, as most clients take it. The skills are also offered as MCP prompts.

Run the command with the Python and the environment (`RENODE_BIN` …) that embeddyn normally runs with: the entry takes both over.

## Set up Qwen3.8

| Setting | Value | Why |
|---|---|---|
| context | 32768 or more; **Hermes needs 65536** | the tools take about 4,000 tokens, a task 10,000 to 25,000; Hermes refuses a model with less than 64,000 |
| temperature | 0.2 to 0.4 | ids and pins must be copied exactly |
| template | the model's own (llama.cpp: `--jinja`) | without it there are no tool calls |
| other MCP servers | off, if the task does not need them | every tool costs context and is one more to confuse |

### If Hermes says `unsafe_control_permissions`

Hermes refuses a home folder that every user may write to. An NTFS or exFAT drive often shows all its folders like this, and `chmod` does nothing
there. Keep `~/.hermes` on a Linux file system and link only its large folders (`hermes-agent`, `installs`, `tools`) to the drive.

## The tools

| For | Tools |
|---|---|
| knowing how | `skill`, `docs_search`, `docs_read` |
| the project | `project_list`, `project_open`, `project_new`, `project_show`, `project_set`, `project_check`, `project_save`, `project_undo` |
| parts | `part_search`, `part_info`, `part_add`, `part_set`, `part_remove` |
| wires | `connect`, `disconnect` |
| results | `run`, `read_run`, `run_list`, `run_compare`, `power`, `hall`, `hall_example`, `cryo`, `drone`, `watch`, `disc`, `floppy` |

They are made for small models:

- **Short answers.** A run comes back as metrics and one line per signal, not as thousands of samples; no answer is longer than 12,000
  characters.
- **Errors say what to do.** A wrong name gets the nearest right ones: *there is no part 'motr'. Did you mean: motor?*
- **Whole or nothing.** A call that fails has changed nothing, and `project_undo` takes back one that worked.
- **Units.** `connect` converts rad/s to rpm and the like itself, and says so.
- **Your files are safe.** Nothing is written before `project_save`. It does not write over the shipped examples, a file that another
  program changed meanwhile, or, unless told to, another file that is there.

`python -m embeddyn.agents.lab --tools` prints them, with a line about each.

## The skills

| Skill | For |
|---|---|
| `start-here` | the order of steps, the rules, which skill fits which task |
| `build-a-project` | from parts to a first run |
| `import-a-machine` | a machine from its CAD, with its microcontrollers and FPGAs |
| `control-loop` | closing a loop, tuning it, reading a step response |
| `python-plant` | writing a model of your own |
| `firmware-on-a-board` | firmware in Renode, its console, buses |
| `find-faults` | a run that fails, or a result that cannot be right |
| `read-results` | reporting a run, comparing two |
| `mechanical-watch` | a watch from its beat and power reserve; rate, amplitude, and which part is too weak |

They are in `embeddyn/agents/skills/embeddyn-lab/`. The calls and numbers in their examples come from real runs.

## Try it

Ask your agent:

> Read the skill start-here. Build a DC motor whose speed a PI controller holds at 300 rad/s in /tmp/speed.yaml, run it, and tell me the
> settling time.

It should end near 0.12 s, and `/tmp/speed.yaml` opens in the Lab.

A second one, without a project:

> Design a watch with 28,800 beats an hour that runs 60 hours. Which of its parts is the weakest, and what makes it stronger?

The first question about strength builds SolidCraft's solvers, which takes some minutes.

## Tests

`tests/agents/test_lab_ai.py` covers the tools, the protocol, the installers, the skills' names and the assistant, with scripted model servers.
