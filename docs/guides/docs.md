# Rebuild these docs and figures

The site is built with [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) from `docs/` and `mkdocs.yml`. Every plot is drawn from a real run of the examples, and every Lab screenshot is taken from the running Lab, by scripts in `tools/docs/`.

## Preview the site

```bash
pip install -e ".[docs]"
mkdocs serve                 # http://127.0.0.1:8000, reloads on save
mkdocs build                 # static site in site/ (strict: broken links fail the build)
```

## Regenerate the plots

```bash
export RENODE_BIN=/path/to/renode                       # Renode ≥ 1.17 for the firmware figures
export NGSPICE_LIBRARY=/path/to/libngspice.so.0
tools/docs/make_figure_data.sh /tmp/doc-figures          # ~10 min with 4 workers
python tools/docs/make_figures.py /tmp/doc-figures       # writes docs/images/tutorial-*.png, theory-*.png
```

`make_figure_data.sh` runs the examples, both tuning methods, the tolerance analysis and the estimation, and saves CSV/JSON. `make_figures.py` draws from that data (and runs a few cheap Python-only simulations itself). A figure whose data is missing (no Renode, say) is skipped with a note, so the rest can still be refreshed.

## Retake the Lab screenshots

```bash
embeddyn mechatronics gui --port 8710 &
GECKODRIVER=/snap/bin/geckodriver python tools/docs/capture_lab.py http://127.0.0.1:8710
```

`capture_lab.py` drives a headless Firefox through Selenium: it opens the example projects, runs them, switches views and saves `docs/images/lab-*.png` at 1600×980. Absolute paths on screen are rewritten relative to the embeddyn root before each shot.

`GECKODRIVER_URL=http://127.0.0.1:4444` uses a geckodriver that runs already.

### The pictures and GIFs of the tab pages

```bash
python tools/docs/capture_tour.py http://127.0.0.1:8710 --only pins,harness      # some scenes; without --only, all
python tools/docs/tool_pictures.py                                               # cut-outs for the tools' own manuals
```

`capture_tour.py` has one scene for each tab. A scene works with the mouse like a person and saves stills and GIFs
to `docs/images/lab/`. Five things to know:

- **Use a sandbox.** Run the Lab with an empty home folder, so that no file name, project or program of yours gets
  into a picture. Serial numbers of probes and paths under `/media` are masked, but look at every picture.
- **One run at a time.** A Lab has one simulation. Do not take scenes that press **Run** from two browsers at once:
  the second stops the first.
- **No hardware is touched.** The scenes scan nothing and program nothing.
- **One file by hand.** The scene `arduino-scene` opens `tools/docs/arduino-parts.yaml`; copy it into the sandbox first.
- **Then the manuals.** After `tool_pictures.py`, commit in the submodules and run `fetch_service_docs.py`.

`capture_leds.py` and `capture_workspaces.py` take the pictures of the LEDs tab, the lectures and the designers.

## Retake the FPGA tutorial's screenshots and video

```bash
embeddyn mechatronics gui --port 8710 &
CHROME=/usr/bin/chromium node tools/docs/fpga_spi_tutorial.mjs http://127.0.0.1:8710/ --out docs
```

`fpga_spi_tutorial.mjs` walks through [An FPGA beside an MCU on SPI](fpga-mcu-spi.md) in a headless Chrome: it
saves `docs/images/fpga-spi-*.png` and records `docs/embeddyn-tutorial/video/embeddyn-fpga-spi-tutorial.mp4` with
its subtitle file (`--no-video` takes the screenshots only). It needs Node 22 or newer, Chrome or Chromium and
ffmpeg, and no npm packages; the Lab needs the tools the guide lists, and the designer's projects folder must hold
`spartan6-spi-bridge/project.ohdl.json`. The helper behind it, `tools/docs/capture.mjs`, drives Chrome over its
debugging protocol and draws the pointer, the captions and the title cards into the page; waits (a build, a run)
are shortened in the video. `CAPTURE_HIDE="/home/me/embeddyn=embeddyn,/home/me=~"` rewrites the folders of
your computer where the Lab shows them (text only, longest first).

## Fetch the tools' own documentation

Every integrated tool documents itself in its own repository (a submodule under `externals/`). The site shows those
pages under [Tools](../tools/index.md); embeddyn's own page about a tool only says how embeddyn uses it.

![Where a tool's documentation lives](../diagrams/service-docs.drawio.svg)

```bash
git submodule update --init externals/chsm        # the tools whose pages you want to refresh
python tools/docs/fetch_service_docs.py           # copies the pages to docs/services/, writes the Tools menu
python tools/docs/fetch_service_docs.py --check   # exit 1 when a copy is out of date (for CI)
```

`tools/docs/services.yml` names the pages of each tool. The script copies them to `docs/services/<tool>/`, keeps
links between fetched pages, copies their pictures, and turns every other link into a link to the tool's repository
at the fetched revision. The copies are committed, so the site builds without the submodules.

!!! warning "Never edit `docs/services/`"
    A page there is a copy. When something is missing or wrong in a tool's manual, change it **in the tool's
    repository**, commit it there, move the submodule and run the script again. That keeps every tool usable and
    documented by itself.

A tool's manual should answer seven questions: what it is and for whom; how to install and start it alone; a first
walkthrough with a shipped example; what is on the screen; file formats, commands and API; troubleshooting; the
licence.

## Diagrams

The diagrams in `docs/diagrams/*.drawio.svg` are draw.io files: each is the picture the page shows **and** its
editable source. Open one in [draw.io](https://app.diagrams.net) (or the desktop program, or the draw.io extension
of VS Code), change it and save; nothing has to be exported.

```bash
python tools/docs/make_diagrams.py            # writes a diagram only when its file does not exist yet
python tools/docs/make_diagrams.py --force    # writes them all again: hand edits are lost
```

Small flow charts inside a page may stay Mermaid fences; a diagram that several pages share, or that somebody will
want to rearrange, is a draw.io file.

## Writing conventions

* **Tutorials** are step-by-step and end with a result the reader can check. **Theory** pages explain how and why, with equations. **Guides** solve one task. **Reference** pages list every option.
* Numbers in the text come from the runs that produced the figures; if you rerun with changed models, update both.
* Equations use `\( … \)` and `\[ … \]` (MathJax); diagrams are draw.io files or Mermaid fences (above).
* **Lab pages** (`docs/lab/`) introduce one tab each, with a first five minutes. A tutorial states its goal and needs at the top and ends with *What you learned* and *Try it yourself*.
