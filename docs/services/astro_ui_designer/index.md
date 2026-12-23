# Universal UI Designer

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/index.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/index.md`](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/index.md). To change it, change it there.


Design interfaces visually while keeping the project and its source files understandable and editable. Use the designer in a browser, in its Electron desktop window, or in a VS Code webview.
{: .lead }

![The designer with its canvas, palette, inspector, and workbenches](assets/docs-assets-images-designer-overview.png)

## Who it is for

- **Front-end developers** who want to change layout, text and style visually and still own readable source.
- **Designers** who want a prototype that can be simulated, shared as one HTML file and handed to developers.
- **Embedded and desktop developers** who build screens with LVGL, Qt Quick or a Python toolkit.

## What it can do

- **Design** pages on a canvas with a palette, an inspector, reusable components, responsive breakpoints and undo history.
- **Import** an existing project (Astro, React, Vue, Svelte, plain HTML, Qt Quick, LVGL, Tkinter, NiceGUI, pwtk, egui) and show it on the canvas.
- **Edit source safely**: where a backend supports it, a visual change becomes a patch that you review before it is written.
- **Simulate** navigation, state and interactions of one page or the whole project before any code exists.
- **Preview live**: connect a running web application or a Tkinter window.
- **Export** an Astro or Next.js project, or one self-contained HTML prototype.
- **Generate** the same screen for another framework: web, Python, Qt Quick or LVGL C code.
- **Exchange** designs with Draw.io, Penpot, a Figma-style JSON bridge, HTML, SVG and design tokens.
- **Automate** with an MCP server for agents and a design agent that can use a local language model.

What works for each framework differs. The [backend matrix](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/roundtrip_backends_generated.md) and the [export targets](reference-files-and-exports.md) say exactly what is supported.

## Choose a path

| If you want to… | Start here |
| --- | --- |
| See every major feature in two short videos | [Zero to hero](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/tutorials/zero_to_hero.md) |
| Install and launch the application | [Install and start](tutorials-getting-started.md) |
| Learn the editor through a small example | [Make your first edit](tutorials-first-design.md) |
| Know what every part of the window is for | [A tour of the screen](tutorials-screen-tour.md) |
| See which files and frameworks it reads and writes | [Files and export targets](reference-files-and-exports.md) |
| Fix a start or import problem | [Troubleshooting](how-to-troubleshooting.md) |
| Bring an existing application onto the canvas | [Import a project](tutorials-import-project.md) |
| Understand source mappings and reviewed edits | [Source and round-trip editing](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/theory/source_round_trip.md) |
| Understand what live preview can and cannot edit | [Live previews](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/theory/live_previews.md) |
| Create a reusable framework importer | [Learn a framework](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/tutorials/learn_framework.md) |

## What the designer does

The canvas edits a structured project model. Adapters interpret supported source files and map visual nodes back to source. When source-backed editing is available, changes are planned and reviewed before writing. Preview modes can also connect to a running application. Each framework has different coverage; check its capability report before relying on a particular workflow.

Read the [system overview](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/theory/system_overview.md) for the architecture, or browse the [historical material](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/archive/index.md) for earlier audits, research and design-history records.

## Inside embeddyn

The designer is a project of its own and runs without any other tool. The embeddyn Lab can also show it in its **UI** workspace: the Lab starts the designer's host and frames it, with the Lab's origin named in `ASTRO_UI_DESIGNER_EMBED_ORIGINS`. When the Lab opens a folder that holds an `embeddyn-display.json` file, the designer starts in display mode: the canvas is the glass of that display at its size in pixels, the palette gains LVGL widgets, and **Save** writes the design (`screen.astro-ui.json`) and generates `ui.c` and `ui.h`.

## Licence

Universal UI Designer is distributed under the MIT License; see `LICENSE` and `LICENSE-NOTICE.md` in the repository root.
