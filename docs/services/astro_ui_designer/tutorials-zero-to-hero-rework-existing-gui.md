<!-- GENERATED FILE. Source: docs/scripts/tutorial_scenarios.cjs, recorded by docs/scripts/record_tutorials.mjs. Edit the scenario and re-record instead of editing this page. -->

# Zero to hero: rework an existing GUI

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/tutorials/zero_to_hero_rework_existing_gui.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorials/zero_to_hero_rework_existing_gui.md`](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/tutorials/zero_to_hero_rework_existing_gui.md). To change it, change it there.


This tutorial takes two existing apps and edits them visually: a hand-written HTML/CSS site, edited through reviewed source patches, and a shop whose interface is built by JavaScript at runtime, captured and edited with automatic write-back. Every edit ends up in the original source files.

<video controls preload="metadata" width="100%" poster="https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/assets/tutorials/rework_existing_gui_poster.png">
  <source src="https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/assets/tutorials/rework_existing_gui.mp4" type="video/mp4">
  <track kind="captions" src="https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/assets/tutorials/rework_existing_gui.vtt" srclang="en" label="English" default>
</video>

[![Video poster: Zero to hero: rework an existing GUI](assets/docs-assets-tutorials-rework-existing-gui-poster.png)](assets/docs-assets-tutorials-rework-existing-gui.mp4)

Video: [rework_existing_gui.mp4](assets/docs-assets-tutorials-rework-existing-gui.mp4) (2:39, captions in [rework_existing_gui.vtt](assets/docs-assets-tutorials-rework-existing-gui.vtt)).

## Chapters

| Time | Chapter |
|---|---|
| 0:04 | [Import an existing project](#1-import-an-existing-project) |
| 0:25 | [Edit text, review the patch](#2-edit-text-review-the-patch) |
| 0:49 | [Edit styles in the stylesheet](#3-edit-styles-in-the-stylesheet) |
| 1:16 | [Apps built at runtime](#4-apps-built-at-runtime) |
| 1:39 | [Automatic write-back](#5-automatic-write-back) |
| 2:22 | [See it live](#6-see-it-live) |

## 1. Import an existing project

*Connect a source folder*

- Choose Import existing project and pick the project folder.
- The designer finds the GUI entry point and the matching adapter: plain HTML, CSS and JavaScript here.

![The Import Existing Project dialog: Vanilla JS adapter, entry file index.html, live workspace](assets/docs-assets-tutorials-rework-existing-gui-01-import-review.png)

- The page opens on the canvas with its real styles. The folder stays connected, so edits can go back to disk.

## 2. Edit text, review the patch

*Reviewed source round trip*

- Open Round-trip Studio and build a review for the selected element.
- The patch is planned on the parsed source and shown as a diff. Nothing is written until you apply it.

![Visual to source review: a one-line diff in index.html changing the heading text](assets/docs-assets-tutorials-rework-existing-gui-02-review-text.png)

## 3. Edit styles in the stylesheet

*The patch lands in styles.css*

- Give the button more padding in the Layout panel.
- The page has no rule for .button, so the review targets the stylesheet that does.

![The review for the padding change targets styles.css and changes the .button rule](assets/docs-assets-tutorials-rework-existing-gui-03-review-css.png)

- The Git panel shows both files changed on disk, ready to commit.

![The Git panel listing index.html and styles.css as modified](assets/docs-assets-tutorials-rework-existing-gui-04-git-changes.png)

## 4. Apps built at runtime

*Import Rendered UI*

- This shop builds its whole interface with JavaScript. Import it the same way.
- The designer sees that the page is drawn by code, so a source import would be empty. It offers Import Rendered UI.

![The import dialog explains that this interface is built at runtime and offers Import rendered UI](assets/docs-assets-tutorials-rework-existing-gui-05-runtime-notice.png)

- It starts the app with its own dev server and captures what it draws.
- Every element of the running app is now an editable layer.

![The captured shop: header, intro and three product cards as editable layers](assets/docs-assets-tutorials-rework-existing-gui-06-rendered-import.png)

## 5. Automatic write-back

*Edits go straight to the source*

- Turn on automatic write-back from the Sync menu.
- The new text is written to src/strings.js, where the app keeps it.
- Recolour one Add to cart button. All three share the .add-button rule, so all three follow.

![All three Add to cart buttons recoloured after one edit, with automatic write-back on](assets/docs-assets-tutorials-rework-existing-gui-07-auto-writeback.png)

- Git shows exactly two small changes: the tagline in strings.js and the colour in styles.css.

![The Git panel listing src/strings.js and src/styles.css as modified](assets/docs-assets-tutorials-rework-existing-gui-08-shop-git.png)

## 6. See it live

*The running app picks up the change*

- Live view runs the real app: the new tagline and button colour come from the edited source.

![Live view of the running shop with the new tagline and button colour](assets/docs-assets-tutorials-rework-existing-gui-09-live-view.png)

## Next

- [Zero to hero: build a UI from zero](tutorials-zero-to-hero-build-from-zero.md)
- [Zero to hero overview](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/tutorials/zero_to_hero.md)
- [Import an existing project in depth](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/tutorials/02_import_existing_project.md)
