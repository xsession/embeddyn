# AI assistant

Ask about the open project, or let the assistant find parts, wire them, run the project and read the results. The model can run on this
computer, so that nothing leaves it.

| | |
|---|---|
| **Open it** | **AI** in the toolbar, or **Alt+A** |
| **Needs** | a language model that can call tools: a local one (LM Studio, Ollama, or llama.cpp run by the Lab), or Claude with an API key |
| **Works on** | the open project, in the Lab window |

![The assistant beside the schematic: Qwen3.8 read two skills, ran the project and answers](../images/lab-assistant.png)

## When to use it

- You open a project of someone else and want to know what it does.
- A run fails, or its result cannot be right.
- You know what you want to build, but not which parts there are and how they are connected.
- You want two runs compared, or a controller tuned.

## Your first five minutes

1. Press **Alt+A**, then **Choose a model**. The Settings page opens at **AI assistant**.
2. Choose where the model runs ([below](#which-model)). For LM Studio, load a model there first; the Lab finds the server by itself.
3. Press **Save & test**. The model has to use a small tool: this is what the assistant needs, and not every model can do it.
4. Open a project and press **Explain this project** in the panel.
5. Ask for something that changes it: *Add a slider for the load and run it.* The new part appears on the sheet and the run in the plots.
6. Press **Undo** once: all that this question changed is gone again.

## What it can do

It has the same eighteen tools for every model: search and read parts, add, change, connect and remove them, check the project, run it,
read runs and compare them, and look things up in this documentation. It also has eight **skills**: short recipes, for example for a
control loop or for firmware on a board, which it reads before it starts.

- **Nothing is saved.** It works on the open project. Save it with Ctrl+S if you like the result.
- **One question is one step** for Undo.
- **You can go on working.** If you change the project while it works, the Lab asks whose version to keep. If you are typing in a field,
  its change waits until you leave the field.
- **Your run comes first.** It cannot start a run while one of yours is going.
- **Every step can be opened.** Click a line such as *✓ connects pi.command → motor.duty* to see the call and the answer.
- **Stop** ends it at once, also a run that it started.

It cannot write files: a [Python model of your own](../guides/python-plant.md) or firmware comes from you. For an agent that can do both, use the
[MCP server](../guides/agent-kit-lab.md) with the same tools and skills.

!!! warning "Check what it says"
    A language model can be wrong, and a small one more often. Clear tasks go well; an open question can get a
    confident answer that is wrong ([an example](#qwen4-35b-and-how-the-two-compare)). The numbers in its answer should be the ones in the run: open the step, or look
    at the plot.

## Which model

**Settings › AI assistant** has a card for each way:

| Card | Where the model runs | What you need |
|---|---|---|
| **LM Studio or another server** | in a server that speaks like OpenAI's, here or in your network: LM Studio, llama.cpp, vLLM | its address; the Lab looks at the usual ports of this computer by itself |
| **Run by the Lab** | in llama.cpp, started and stopped by the Lab | the program (own build or **Download**) and a `.gguf` model file |
| **Ollama** | in an Ollama server | a model that can use tools |
| **Claude** | at Anthropic: your questions and the open project are sent there | an API key |
| **Off** | | |

Give a local model a **context** of 32,768 tokens or more. The tools and rules alone take about 5,000. In LM Studio this is set when the
model is loaded; the Lab reads it from there and says so if it is too small.

### Qwen3.8 27B

The tools and skills are written for open models of about this size. The file `Qwen3.8-27B-Q4_K_M.gguf` has 16.8 GB; with a context of
32,768 it takes about 22 GB of the graphics card. With LM Studio's command line:

```bash
lms load qwen3.8-27b -c 32768 --gpu max
```

Or let the Lab run it: card **Run by the Lab**, give LM Studio's models folder as **Folder**, and choose the file.

### Qwen4 35B, and how the two compare

Qwen4 35B A3B is larger, but uses only a small part of itself for each word, so it answers faster. The file `UD-Q4_K_S` from unsloth (34 GB) took
23 GB of a 32 GB card and 2.4 GB of a second one, with a context of 32,768.

The same four tasks, once each, on a Tesla V100 (which got hot and slowed down with Qwen3.8, but not with Qwen4):

| Task | Qwen3.8 27B | Qwen4 35B A3B |
|---|---|---|
| build a motor with a PI speed loop, run it, report | right, 2 min 13 s | right, and tuned from bad gains by itself, 1 min 54 s |
| *it runs to full speed whatever I set*: find the fault | right, 5 min 9 s | right, 43 s |
| put a NUCLEO board on the sheet, read its console, hold its button | right, 1 min 20 s | right, 51 s |
| *which part limits how fast this loop reacts?* | **wrong** (the motor's inertia), 8 min 19 s | right (the controller's `ki`), 2 min 35 s |

### Run by the Lab

1. **llama.cpp**: give the path of your own `llama-server`, or press **Show the builds on GitHub** and download the one for your graphics
   card. The Lab checks the published checksum.
2. **Model**: the folder with `.gguf` files (it looks three folders deep), and the file. A model can be downloaded into the folder; a
   download that broke off goes on where it stopped.
3. **Server**: it starts with your first question and ends with the Lab. **Log** shows what llama.cpp says, for example that the
   memory of the graphics card is not enough: then lower **Context**, or put fewer **Layers on the graphics card**.

## Settings of the answers

- **Temperature**: 0.3 keeps a local model close to the facts.
- **Steps**: the most calls of the model for one question (40).
- **Your instructions** go with every question: *Answer in Hungarian. Speeds in rpm.*

The settings are in `ai.json` in the Lab's data folder. Only you can read this file, and the page never gets a saved key back.

## If something goes wrong

| You see | Do |
|---|---|
| *nothing answers at …* | start the server; in LM Studio: Developer › Start server |
| *it did not use the tool it was given* | take a model that can call tools |
| *a context of only … tokens* | load the model again with 32768 or more |
| *the same call again and again* | the model is stuck: ask in other words, or for a smaller step |
| it is slow | the model is not, or only partly, on the graphics card; or the card is too hot and slows down (`nvidia-smi -q -d PERFORMANCE` shows it) |
| it forgets what was said | the context is full: old results are dropped first. Press **New** for a new task |

## Go deeper

- [The Lab's tools for agents](../guides/agent-kit-lab.md): the same tools in Hermes, LM Studio or another MCP client.
- [Agent kit for MCU emulation](../guides/agent-kit-mcu-emulation.md): bringing a new chip into Renode.
- [Reference](../reference/lab.md#ai-assistant).
