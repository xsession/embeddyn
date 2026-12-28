# Edit a running Tkinter UI

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/tutorials/tkinter_live_editing.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorials/tkinter_live_editing.md`](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/tutorials/tkinter_live_editing.md). To change it, change it there.


This tutorial requires Python with Tkinter and a working graphical display. Starting live preview runs the selected project's Python code.

1. Open and import a Tkinter project as a live workspace. Choose the correct Python entry file in the import review.
2. Choose **Tools → Live Preview**. The designer starts the application and shows a reconstructed interactive view backed by the running Tk process.
3. Invoke a supported button or menu. Bound variables and supported dialogs can update on the canvas as their real callbacks run.
4. Enable **Select element**, then select a uniquely source-mapped widget. Change a supported text property in the inspector and review the source edit before applying it.
5. For a represented Tk Canvas drawing item, select the item and edit its text or fill in the canvas-item controls. These item edits are **runtime only** and are not written to Python source.

![Tkinter Canvas, scale, and listbox in the live editor](assets/docs-assets-images-tkinter-canvas-edit.png)

The canvas reconstructs common controls and basic `pack`/`grid` placement. It does not faithfully render every custom widget, image, layout or native event. File dialogs use a path-entry view. Read [live previews](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/theory/live_previews.md) for the current limitations.
