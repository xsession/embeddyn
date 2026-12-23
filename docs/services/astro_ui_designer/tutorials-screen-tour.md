# A tour of the screen

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/tutorials/screen_tour.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorials/screen_tour.md`](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/tutorials/screen_tour.md). To change it, change it there.


This page names the parts of the designer window and says what each one is for. Read it once after [your first edit](tutorials-first-design.md); later use it as a map.

![The designer with its canvas, palette, inspector, and workbenches](assets/docs-assets-images-designer-overview.png)

## The start screen

A new session opens with the start screen. **Help → Start Screen** shows it again.

| Card | What it does |
|---|---|
| **Resume last session** | Restores the recovery snapshot of an interrupted session. Shown only when one exists. |
| **Blank project** | One empty page, ready for your layout. |
| **Sample landing page** | A responsive sample page to explore the tools. |
| **Desktop tool example** | A multi-page desktop tool that was converted from a Draw.io diagram. |
| **Open project file…** | Opens a saved `.astro-ui.json` design project. |
| **Import existing project…** | Connects a source folder so you can edit it visually. |

## The four areas

| Area | Where | What it is for |
|---|---|---|
| Canvas | centre | Shows the current page. Click an element to select it; the inspector then shows its values. |
| Left dock | left | **Palette** (add elements), **Project** (pages and routes), **Components**, **Assets** and **Sources** (files of the connected workspace). |
| Right dock (inspector) | right | Edits the selection: **Properties**, **Layout**, **Actions**, **Bindings**, **Code**, **States**, **Data**, **Effects**. |
| Bottom dock (workbenches) | bottom | Tools that need room: **Problems**, **History**, **Layers**, **Simulation**, **Round-trip**, **Interchange**, **Git** and more. `Ctrl+J` shows or hides it. |

Every panel can be moved to another dock or floated. **Tools → Panels…** (`Ctrl+Alt+L`) finds a panel by name. The full list of 45 panels, each with one line of purpose, is in [Docks and workbenches](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/docks_and_workbenches_generated.md).

## The menus

| Menu | Holds |
|---|---|
| **File** | New, open and save the project; import an existing project; the exports. |
| **Edit** | Undo and redo, clipboard, copy and paste format, quick insert, find and replace. |
| **Object** | Group and ungroup, wrap in a row or column, extract a component, order, flip, lock. |
| **Arrange** | Align, distribute and tidy; open the layout tools. |
| **Page** | New, edit, duplicate and delete pages; responsive breakpoints. |
| **Sync** | The source workspace: import, rescan, source → design, design → source, Round-trip Studio, live preview. |
| **Check** | Validate the project; open Problems, Audit, Tests and Simulation. |
| **Help** | Start screen, documentation, tutorials, hotkey editor, about. |

The blue **Export** button at the right end of the toolbar opens the same exports as **File → Export**. The **⌘** button beside it opens the command palette (`Ctrl+Shift+P`), which finds every command by name.

## The editor modes

The mode switch in the toolbar changes what the centre area shows.

| Mode | Key | What you see |
|---|---|---|
| **Design** | `F2` | The editable canvas. |
| **Prototype** | `F3` | Interaction wires and named flows between pages, drawn over the canvas. |
| **Split** | `F4` | Canvas and code side by side. |
| **Code** | `F5` | The source of the current document. |
| **Preview** | `F6` | The page without editing handles. |
| **Live** | — | The running application, when a preview is connected. See [Live previews](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/theory/live_previews.md). |
| **Simulate** | `F7` | A deterministic run of the designed interactions, for one page or the whole project. |
| **Lab** | `F8` | The Component Lab: one component in its stories and states. |
| **Dev** | `F9` | A read-only canvas for handoff: inspect specs and code, measure distances. See [Dev mode and handoff](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/how_to/dev_handoff.md). |

## Breakpoints and zoom

The breakpoint selector in the toolbar chooses the screen width you design for; the **…** button beside it manages the list. `Ctrl+Alt+B` shows all breakpoints side by side. **Fit** (`Ctrl+Shift+0`) fits the artboard into the window; `Ctrl+0` resets the zoom.

## The Sync menu and its status

The Sync menu shows the state of the source workspace. It reads **Not connected** until you import a project or open a workspace. After that it tells you whether the source, the design or both have changes that are not synchronized. [Source and round-trip editing](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/theory/source_round_trip.md) explains the states.

## Where to look things up

- Every command and its default shortcut: [Commands and shortcuts](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/commands_and_hotkeys_generated.md). Change shortcuts in the **Hotkeys** workbench (`Ctrl+Alt+K`).
- Every palette element: [Components](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/reference/component_registry_generated.md).
- File types and export targets: [Files and export targets](reference-files-and-exports.md).
