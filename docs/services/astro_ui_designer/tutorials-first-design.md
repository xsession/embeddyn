# Make your first edit

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/tutorials/first_design.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorials/first_design.md`](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/tutorials/first_design.md). To change it, change it there.


This walkthrough uses the sample project and changes a heading without touching source files.

1. [Start the designer](tutorials-getting-started.md). On the start screen choose **Sample landing page**. You should see a page on the canvas in the centre, the palette on the left and the inspector on the right.
2. Select a heading on the canvas. Its name appears in the inspector on the right.
3. In **Properties → Content / props**, change **Text**. The canvas updates as the design model changes.
4. Use **Edit → Undo** or the toolbar Undo button, then redo the edit.
5. Save the designer project with **File → Save Project** (`Ctrl+S`). The first save asks where to put the `.astro-ui.json` file; later saves write to the same file, and **Save Project As…** chooses a new one. In browsers that cannot write files directly (Firefox, Safari) and in the VS Code view, each save downloads the file instead. Export is a separate action; it produces source files from the current design.

![Real capture of selecting a heading, editing its text, and undoing the change](assets/docs-assets-images-select-edit-undo.gif)

The animation shows the real editor: overview, selected heading, edited inspector value and undo. The left palette adds elements; the canvas shows the current page; the right inspector edits the selection; and the bottom workbenches provide history, problems and other tools.

![Heading selected with its properties visible](assets/docs-assets-images-designer-selection.png)

Try selecting the **Contact** page tab, then return to **Home**. For the name and purpose of every part of the window, read [A tour of the screen](tutorials-screen-tour.md). Next, [export and simulate](tutorials-export-and-simulate.md), or [import an existing project](tutorials-import-project.md).
