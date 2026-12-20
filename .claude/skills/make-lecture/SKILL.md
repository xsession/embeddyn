---
name: make-lecture
description: Make an embeddyn lecture in the house style - Markdown slides (HTML + PDF), a narrated slide video with subtitles and chapters, a lecture page, a Lab picture taken in the sandbox, an example project and a graded homework (starter fails, solution passes), plus the docs section the lecture's topic is missing. Use when the user asks for a lecture, a lecture series, a course, a tutorial video with slides, or to teach a Lab workspace or integrated tool.
---

# Make a lecture

A lecture is a folder pair and a few registrations. Lectures 1–12 (`docs/lectures/01-*` … `12-*`) are the reference:
copy the shape of the nearest one, never invent a new layout. `tools/lectures/series-2-plan.md` lists the lectures still
to make for the Lab's workspaces and tools.

```
docs/lectures/NN-name/          slides.md (source) → slides.html, slides.pdf; index.md; lab.png; video/lecture-NN.mp4 + .vtt
examples/lectures/NN-name/      the example (*.yaml + its files); homework/README.md, homework/<starter>, homework/solution/<solution>
```

## 1. Decide the content first

- **One idea per lecture**, 13–16 slides, 6–8 minutes of narration. Audience: engineers and students who know
  electronics and C but not embeddyn. English.
- Read the code of the feature, not only its docs: the workspace's `embeddyn/mechatronics/gui/static/<name>.js`, its
  server half `gui/<name>.py`, the CLI under `embeddyn/`, the submodule under `externals/` for an integrated tool.
  Every number on a slide must come from a run you did (say which build: "Renode 1.16.1, 2.5 s virtual in 13 s").
- Write down what the docs are missing for this topic (step 6). A lecture whose topic has no docs section is not done.

## 2. Slides: `docs/lectures/NN-name/slides.md`

Format (see `tools/lectures/slides.py` docstring): a front matter (`lecture`, `title`, `subtitle`), slides separated by
a line `---`, each slide's `Note:` paragraph to its end is the narration. `<!-- .section -->` makes a divider,
`<!-- .two -->` two columns. Pictures are Markdown images; a picture shrinks to the room the slide leaves, so never size
it by hand.

- Slide 1 is the title slide; the second says what you will learn; the last two are the homework and a summary.
- Bullets are short (one line at 1280 px); the notes carry the explanation in full sentences.
- Notes are spoken by Piper: write numbers and units as words where the voice would trip ("ten kilohertz", "k p"),
  and add respellings to `SPOKEN` in `tools/lectures/video.py` rather than misspelling the notes.
- Code blocks: at most ~8 lines; long commands wrap.

## 3. Example and homework: `examples/lectures/NN-name/`

- **Simulation topics**: a project YAML with `scenarios:` that `embeddyn mechatronics verify P --check scenarios`
  passes. Metrics may use `start`/`end` windows; `parameters:` can be referenced as `"@name"` in instance options.
  The homework starter must **fail** its scenarios and the solution must **pass** them.
- **Tool topics** (a workspace that edits a file rather than runs a system: Firmware RE, Pins, Harness, HDL, Probe,
  RF, …): the example is the tool's own file (an ELF, a pin configuration, a harness, a design.json, a capture) plus a
  short project that uses it if there is one. The homework is graded by `homework/check.py ANSWER` (exit 0 = pass)
  run on the starter (must fail) and on the solution (must pass); `tests/lectures/test_lectures.py` runs both.
- `metadata.lecture.needs: [renode|ngspice|mujoco|verilator]` grades with `--mock` unless `mock: false`;
  `skip_unless: EMBEDDYN_LECTURE_RENODE` / `EMBEDDYN_LECTURE_FPGA` for a tool with no mock. Remember `--mock` replaces
  every firmware, electrical and mechanical instance, Python ones included.
- `homework/README.md`: the task, what is given, how it is graded (the exact command), hints, no solution.
- YAML gotcha: PyYAML reads `1.0e7` as a string; write `1.0e+7`.
- Firmware the lecture needs is built by a Makefile in the repo; say `make -C …` on the lecture page if the ELF is not
  tracked.

Run them: `python -m pytest tests/lectures -k NN- -p no:cacheprovider --basetemp=<temp>` with
`EMBEDDYN_LOCAL_DATA_DIR` set to a temp folder (and the `EMBEDDYN_LECTURE_*`, `RENODE_BIN`, `NGSPICE_LIBRARY`,
`OSS_CAD_SUITE_ROOT` the lecture needs).

## 4. The Lab picture: `docs/lectures/NN-name/lab.png`

Pictures and videos are published: they must show **no real path or user name**. Take them only from a Lab running in
`tools/tutorial_video/sandbox.sh` (HOME is `/home/demo`, tools under `/home/demo/tools/NAME` via `TUTVID_TOOLS`, XDG
folders inside the demo home):

```bash
TUTVID_HOME=<demo home> TUTVID_TOOLS="renode=… venv=…" tools/tutorial_video/sandbox.sh tools/tutorial_video/lab.sh 8790 &
python tools/docs/capture_workspaces.py http://127.0.0.1:8790 --project examples/lectures/NN-name/X.yaml \
    --shot docs/lectures/NN-name/lab.png [--view split] [--no-run]
python tools/docs/capture_workspaces.py http://127.0.0.1:8790 --only <shot>      # a workspace: add it to SHOTS
```

- A workspace that needs state first (a file opened, a tab chosen) gets its own function in `SHOTS`; close its modal
  after the shot (`.modal:not(.hidden) button[title=Close]`) and accept a "Discard?" alert.
- The sandbox mounts the checkout writable: after capturing run `git status` and restore anything the Lab rewrote
  (generated `.repl`/`.resc` of example boards).
- Look at every picture before using it (zoom into status bar, Settings and file dialogs: they show folders).
- Use Firefox (geckodriver); Chrome crashes on some machines.

## 5. Build slides, PDF and video

```bash
export GECKODRIVER=… EMBEDDYN_PIPER=… EMBEDDYN_PIPER_VOICE=…/en_US-ljspeech-medium.onnx TMPDIR=<temp>
python tools/lectures/video.py docs/lectures/NN-name --work $TMPDIR/lec --pdf
```

About a minute per lecture. Then check: no slide text reaches the footer (look at `$TMPDIR/lec/NN-name/frames/`; the
bottom band above the footer must be empty), the narration matches the slides (play a few chapters), the MP4 is
3–6 MB. Rebuild after every change to `slides.md` or `lab.png`.

## 6. Docs: close the gap the lecture found

- Add or extend the topic's section in `docs/reference/lab.md` (or the tool's page in `docs/tools/`, a guide in
  `docs/guides/`), with a screenshot `docs/images/lab-<name>.png` taken as in step 4, and link the lecture from it.
- The lecture page `docs/lectures/NN-name/index.md` follows the existing ones: one-paragraph summary, the `<video>`
  with its `<track>`, Slides links, "You will learn", **Needs**, the example with its commands and measured numbers,
  the homework and how it is graded.
- Register it: a row in `docs/lectures/index.md` (Example, Homework, Needs columns) and a nav entry under
  **Lectures** in `mkdocs.yml`. `slides.md` files are excluded from the site already.
- `mkdocs build --strict -d <temp>/site` must pass (build outside the checkout's drive if it is slow with many files).

## 7. Commit

Explicit paths only. Before committing: `git diff --cached | grep '^+' | grep -E '/home/|/media/|/Users/'` shows
no real folder (`/home/demo` is the sandbox and fine) and no e-mail address, the repository's secret/privacy scan is clean, and generated files the sandbox rewrote are restored. Commit
the MP4/VTT/PDF/HTML with the sources (they are small and the docs site serves them). Push only when the user says so.
