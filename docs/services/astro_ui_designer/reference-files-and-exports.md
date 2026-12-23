# Files, export targets and host settings

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/reference/files_and_exports.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/reference/files_and_exports.md`](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/files_and_exports.md). To change it, change it there.


This page answers three questions in one place: which files the designer reads and writes, what it can produce from a design, and how the local host is started and configured. Each table names its source of truth.

## Three different ways to get code

The designer has three operations that are easy to confuse. Choose by what you start from.

| You have | You want | Use | Result |
|---|---|---|---|
| A design made in the designer | A new project | **Export** (toolbar button or **File → Export**) | A ZIP or HTML file that you download. No existing file is changed. |
| A design made in the designer | The same screen in another framework | **Round-trip Studio → Convert → Generate** | Generated source files for one backend, with **Download all as ZIP**. |
| An existing source project | A visual change in *that* source | **Sync → Import Existing Project…**, edit, then review the patch | A reviewed patch written into your own files. |

!!! note
    Export and Generate create new files. Only the third way edits your source, and only for the edits that the backend supports. See [Source and round-trip editing](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/theory/source_round_trip.md).

## Export menu

Source of truth: the `export` menu in `standalone/js/app.js` and [Commands and shortcuts](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/commands_and_hotkeys_generated.md).

| Menu entry | Shortcut | Produces |
|---|---|---|
| **Export Astro ZIP** | `Ctrl+Shift+E` | An Astro project. An example of the output is in `examples/generated-astro/`. |
| **Export Next.js + Tailwind ZIP** | — | A Next.js App Router project styled with Tailwind CSS. See [Next.js export](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/features/nextjs_tailwind_export.md). |
| **Export Next.js (plain CSS) ZIP** | — | The same Next.js project with plain CSS. |
| **Export with a Trained Plugin…** | — | The current page in a framework you taught the designer. See [Train a framework](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/how_to/train_framework.md). |
| **Export Prototype (HTML)** | `Ctrl+Alt+P` | One self-contained HTML file with every page, its interactions, state and images. It opens offline in any browser. See [Shareable prototype](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/how_to/share_prototype.md). |
| **Code Component Mapping…** | — | No file: it sets which of your own React components the Next.js export renders. |

## Generate for another framework

Open **Sync → Round-trip Studio** and choose the **Convert** tab. Pick a backend and press **Generate**. The studio checks the generated files before you download them; **Verify import** reads them back as a test without replacing your project.

Source of truth: [Round-trip backend matrix](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/roundtrip_backends_generated.md) and `standalone/js/roundtrip-builtins.js`.

| Family | Backend | Reads (import) | Generate | Typical generated entry file |
|---|---|---|---|---|
| web | Astro | `.astro`, CSS, SCSS, Sass, Less | yes | — |
| web | React | `.tsx`, `.jsx`, CSS | yes | — |
| web | Vue | `.vue`, CSS | yes | — |
| web | Svelte | `.svelte`, CSS | yes | — |
| web | Vanilla JS / Vanilla TS | `.html`, `.htm`, `.css`, `.js` or `.ts` | yes | `index.html` |
| Python | Tkinter | `.py` | yes | `main.py` |
| Python | NiceGUI | `.py` | yes | `main.py` |
| Python | pwtk Blocks | `.py`, `.pyi`, `.json`, `.html` | yes | `main.py` |
| Qt | Qt Quick / QML | `.qml`, `.qmltypes`, `.qrc`, `.qmlproject` | yes | `Main.qml` (an example with `CMakeLists.txt` and `main.cpp` is in `examples/generated-qml/`) |
| embedded | LVGL | `.c`, `.h`, `.cpp`, `.hpp` | yes | `ui.c` and `ui.h` |
| Rust | egui / eframe | `.rs` | **no** (import only) | — |

!!! warning
    Generated code is a starting point. The designer does not install or run the target toolchain: a QML project still needs Qt 6, LVGL code still needs your firmware build, and a Python file still needs its packages. What each backend can write back into existing source is a separate question; the matrix lists it per backend.

### LVGL code

The LVGL generator writes LVGL 9 C. `ui.c` contains a `build_ui` function, and `ui.h` declares one global handle `ui_<name>` for each element, so that your own firmware code can attach events and change values. Positions and sizes become `lv_obj_set_pos` and `lv_obj_set_size` calls. Background, text colour, radius, border, font size, padding and opacity become local style setters. Source of truth: `standalone/js/lvgl-generate.js`.

## Design interchange

The **Interchange** workbench in the bottom dock exchanges designs with other design tools. Source of truth: [Multi-platform import / export](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/features/platform_interchange.md).

| Format | Import | Export |
|---|:---:|:---:|
| Draw.io / diagrams.net (`.drawio`, XML) | yes | yes |
| Penpot v3 (`.penpot`) | yes | yes |
| Figma REST-style JSON bridge (not native `.fig`) | yes | yes |
| Neutral designer JSON (`.aui.json`) | yes | yes |
| Static HTML | yes | yes |
| SVG | yes | yes |
| React / JSX, Vue SFC, Svelte | — | yes |
| DTCG design tokens | yes | yes |
| Shared library snapshot (`.aui-library.json`) | yes | yes |

Sample files for these formats are in `examples/interchange/` and `examples/astro-ui-designer-sample.drawio`.

## Files the designer writes

| File | What it is |
|---|---|
| `*.astro-ui.json` | The design project: pages, components, assets, variables and settings. **File → Save Project** writes it. See [Project model](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/project_model.md). |
| `designer-project.json` | The same project model inside an exported project (see `examples/generated-astro/`). The MCP server also reads it. |
| `designer-source-map.json` | In an exported Astro project: which design node produced which source location. |
| Your source files | Changed only by a patch you reviewed, or by an automatic write-back you switched on. |

## Starting the host

Source of truth: `scripts/start_designer.mjs`, `launch-designer.mjs`, `start_electron.sh` and `package.json`.

| Command | What it starts |
|---|---|
| `./start_designer.sh` (Windows: `start_designer.bat`) | The local host, and a browser window on it. |
| `./start_designer.sh --no-browser` | The host only. Open the printed link yourself. |
| `./start_designer.sh --desktop` | The Electron desktop app. Run `npm install` first. |
| `./start_designer.sh --help` | The list of starter options. |
| `npm start` | The local host and a browser window, without the starter script. |
| `./start_electron.sh` (Windows: `start_electron.bat`) | The desktop app. Installs the dependencies on the first start. Options: `--install`, `--smoke-test`, `--no-sandbox`, `--help`. |
| `npm run mcp` | The MCP server for agents, on standard input and output. Set `ASTRO_UI_PROJECT_ROOT` to the project folder. See [MCP tools](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/mcp_tools_generated.md). |

The browser host listens on `http://127.0.0.1:8766`. The desktop app starts its own host on port `18766`. Both print a link that carries this start's access token.

### Environment variables

| Variable | Default | Effect |
|---|---|---|
| `ASTRO_UI_DESIGNER_HOST` | `127.0.0.1` | Address to listen on. Anything that is not loopback also needs `ASTRO_UI_DESIGNER_ALLOW_REMOTE=1`. |
| `ASTRO_UI_DESIGNER_PORT` | `8766` | Port of the browser host. |
| `ASTRO_UI_DESIGNER_DESKTOP_PORT` | `18766` | Port of the host that the desktop app starts. |
| `ASTRO_UI_DESIGNER_TOKEN` | random | A fixed access token, for a program that starts the host itself. |
| `ASTRO_UI_DESIGNER_EMBED_ORIGINS` | empty | Loopback origins, separated by spaces, whose pages may show the designer in a frame. |
| `ASTRO_UI_DESIGNER_ALLOW_REMOTE` | unset | `1` allows a non-loopback address. Traffic is not encrypted. |
| `ASTRO_UI_DESIGNER_TRUST_LOCAL_CLIENTS` | unset | `1` serves the page to any local client without the launch link. For development machines only. |
| `ASTRO_UI_PROJECT_ROOT` | — | The project folder for the MCP server. |

The [security model](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/operations/security.md) explains why each of these exists.

!!! note "The old name"
    The designer was called *Astro UI Designer* before. The `ASTRO_UI_DESIGNER_*` variables, the `astroUIDesigner.*` command IDs of the VS Code extension and the `.astro-ui.json` file extension keep the old name.

## HTTP API of the host

The page talks to its host through `/api/*` on the same port. Every call needs the access token in the `X-AUD-Token` header, must come from the designer's own origin, and a `POST` must carry a JSON body. The API is made for the designer's own page, not as a public interface.

| Group | Path prefix | Used for |
|---|---|---|
| Workspace | `/api/workspace/` | Open, browse, rescan, read, write and stat files of the workspace; pick a folder. |
| Git | `/api/git/` | Status, diff, stage, commit, branches, push. |
| Preview | `/api/preview/` | Start, stop and connect a running preview; plan edits of displayed values. |
| Round-trip | `/api/roundtrip/` | Source graph, patch planning and history. |
| Agent | `/api/agent/` | The design agent's models, context and chat. |

The client functions and their endpoints are listed in [Workspace API](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/workspace_api_generated.md).
