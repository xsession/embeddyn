# Universal UI Designer

!!! tip "Where to read what"
    This page says how **embeddyn uses** the tool. The tool's **own manual** (install, first steps, every screen,
    troubleshooting) comes from its repository: [start here](../services/astro_ui_designer/index.md). For the Lab tab that shows it, see
    [the tab's page](../lab/uidesign.md).

**Submodule** `externals/astro_ui_designer` · **Lab workspace** UI · **Language** JavaScript/TypeScript (Node host,
browser UI, Electron, VS Code) · **Licence** MIT

The Universal UI Designer is a visual editor for user interfaces that keeps the real source files as the truth: it
imports a project onto a canvas, and where an adapter can map a visual node back to its source, plans the change
and lets you review it before writing. For an embeddyn product that covers both the **operator panel** on a PC or
web page and the **screens of a display firmware** (LVGL).

![The UI workspace with the designer's start page](../images/lab-ui.png)

## Frameworks it reads and edits

| Family | Frameworks | Source files |
|---|---|---|
| web | Astro, React, Vue, Svelte, plain HTML with JS or TS | `.astro`, `.tsx/.jsx`, `.vue`, `.svelte`, `.html`, CSS/SCSS/LESS |
| embedded | **LVGL** | `.c`, `.h`, `.cpp`, `.hpp`: object hierarchy, geometry and `lv_obj`/`lv_style` setters |
| Qt | Qt Quick / QML | `.qml`, `.qrc`, `.qmlproject` |
| Python | Tkinter, NiceGUI, pwtk blocks | `.py` |
| Rust | egui / eframe | `.rs` (import of common widgets) |

What each adapter can write back differs: the generated *round-trip backend matrix* in its reference
(`docs/reference/roundtrip_backends_generated.md`) says which edits are supported, which are reviewed patches and
which are read only. Generating a new export is a separate operation from editing source.

## What else it does

- **Canvas, palette, inspector** with pages, reusable components, responsive breakpoints and undo.
- **Simulation** (F7): a deterministic simulator of the designed UI (navigation, state, bindings, overlays,
  interactions) for one page or the whole project, before anything is exported.
- **Live preview** of a running application where the framework allows it (an Astro/Vite dev server, a Tkinter
  window).
- **Exports** to readable React, Vue, Svelte and Astro source, Next.js with Tailwind, and draw.io interchange.
- **Prototypes** to share, a design system workbench, a component lab, an animation editor.
- **Agents**: an MCP server, a Hermes agent integration and a local-LLM integration (`integrations/`).

![Design and code side by side](../images/lab/ui-split.png)

![The simulator of the designed screen](../images/lab/ui-simulate.png)

## Running it

Node 22 or newer and npm:

```bash
cd externals/astro_ui_designer
npm install
./start_designer.sh        # browser; the host listens on loopback, port 8766
./start_electron.sh        # desktop window; its host uses port 18766
```

The host guards its page and file API with a token made for each launch, listens on loopback only unless told
otherwise, and lets only its own origin frame it. Its settings (`ASTRO_UI_DESIGNER_HOST`, `…_PORT`,
`…_DESKTOP_PORT`, `…_TOKEN`, `…_EMBED_ORIGINS`, `…_ALLOW_REMOTE`) are listed in its `docs/operations/security.md`.
The VS Code extension in `vscode-extension/` has two commands, **Universal UI Designer: Open Designer** and
**Open Current Astro File**; build it with `npm run package:vscode`.

The designer was called *Astro UI Designer* up to version 1.0.4; the submodule folder, the `astro-ui-designer`
Hermes skill, the `astroUIDesigner.*` command IDs and the `ASTRO_UI_DESIGNER_*` variables keep the old name.

## How embeddyn uses it

- The Lab's **UI** workspace runs the designer's host as a child process on a free port and shows it in a frame
  (`embeddyn/mechatronics/gui/uidesign.py`). The host starts with the Lab; **Start** does it for a host that was
  stopped or not autostarted. The Lab starts the host with `ASTRO_UI_DESIGNER_HOST`,
  `ASTRO_UI_DESIGNER_PORT` and `ASTRO_UI_DESIGNER_TOKEN` set, makes the launch token and opens the frame with it,
  and names its own origin in `ASTRO_UI_DESIGNER_EMBED_ORIGINS`, so only the Lab's page may frame the designer.
- **Open folder…** makes a folder the designer's workspace: the sources of an operator panel, or the LVGL screens
  of a display firmware. It starts on `~/.local/share/embeddyn/ui`.
- Inside the designer, **Sync → Open Workspace** has a **Browse…** button beside the path: the operating system's
  folder dialog on this computer (`POST /api/workspace/pick-folder`), which only fills the field; nothing is opened
  until you confirm.
- **Screens of displays.** In the board editor, **Design the screen (LVGL)…** on a display part makes a screen
  folder (`embeddyn-display.json`, the design `screen.astro-ui.json`, `ui.c` / `ui.h`) and opens the designer on it
  in display mode: the canvas is the glass at its size in pixels, with an LVGL palette group. **Save** generates
  `ui.c` / `ui.h` in LVGL 9 calls. Beside the designer the Lab draws the screen with LVGL on this computer, builds
  the firmware for the board's chip and runs it in Renode (`embeddyn/mechatronics/gui/lvglscreens.py`;
  `POST /api/lvgl/design`, `POST /api/lvgl/screen`). See [Screens of displays
  (LVGL)](../reference/lab.md#screens-of-displays-lvgl).
- A designer too old to know `ASTRO_UI_DESIGNER_EMBED_ORIGINS` refuses every frame; the workspace then offers
  **⧉ Window**.

| Variable | Default |
|---|---|
| `ASTRO_UI_DESIGNER_HOME` | `externals/astro_ui_designer` of this checkout |
| `ASTRO_UI_DESIGNER_NODE` | `node` from the path (22 or newer) |
| `EMBEDDYN_UI_HOME` | `~/.local/share/embeddyn/ui` |

The Lab API is in the [Lab reference](../reference/lab.md#ui-workspace).

## Its own documentation

The submodule has a full documentation site (`mkdocs serve` in its folder): `docs/index.md` with tutorials
(*zero to hero* videos, first design, importing a project, teaching it a framework), theory (system overview,
source round-trip, live previews), how-to guides and generated references (commands, MCP tools, backends).
