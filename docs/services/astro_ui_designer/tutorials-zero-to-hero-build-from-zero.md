<!-- GENERATED FILE. Source: docs/scripts/tutorial_scenarios.cjs, recorded by docs/scripts/record_tutorials.mjs. Edit the scenario and re-record instead of editing this page. -->

# Zero to hero: build a UI from zero

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/tutorials/zero_to_hero_build_from_zero.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorials/zero_to_hero_build_from_zero.md`](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/tutorials/zero_to_hero_build_from_zero.md). To change it, change it there.


This tutorial starts from an empty project and ends with a responsive, themed, two-page site that you can preview, hand off and export. Every step below is also in the video.

<video controls preload="metadata" width="100%" poster="https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/assets/tutorials/build_from_zero_poster.png">
  <source src="https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/assets/tutorials/build_from_zero.mp4" type="video/mp4">
  <track kind="captions" src="https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/assets/tutorials/build_from_zero.vtt" srclang="en" label="English" default>
</video>

[![Video poster: Zero to hero: build a UI from zero](assets/docs-assets-tutorials-build-from-zero-poster.png)](assets/docs-assets-tutorials-build-from-zero.mp4)

Video: [build_from_zero.mp4](assets/docs-assets-tutorials-build-from-zero.mp4) (4:39, captions in [build_from_zero.vtt](assets/docs-assets-tutorials-build-from-zero.vtt)).

## Chapters

| Time | Chapter |
|---|---|
| 0:04 | [Start a project](#1-start-a-project) |
| 0:18 | [Build the layout](#2-build-the-layout) |
| 0:56 | [Edit content and style](#3-edit-content-and-style) |
| 1:56 | [Theme it](#4-theme-it) |
| 2:13 | [Reuse with components](#5-reuse-with-components) |
| 2:34 | [Responsive design](#6-responsive-design) |
| 2:57 | [Pages and prototype links](#7-pages-and-prototype-links) |
| 3:52 | [Code and hand-off](#8-code-and-hand-off) |
| 4:14 | [Check and export](#9-check-and-export) |

## 1. Start a project

*The start screen*

- The start screen offers a blank project, samples, and imports of existing code.

![The start screen with Blank project, Sample landing page and Import existing project](assets/docs-assets-tutorials-build-from-zero-01-start-screen.png)

- A blank project has one empty page. Panels sit around the canvas: palette and project on the left, inspectors on the right, workbenches below.

## 2. Build the layout

*Palette, layers and quick insert*

- Click a palette item to insert it into the selected element. Start with a Section.
- Heading, text and button land inside the section. Next, a row of cards.
- The Layers panel shows the structure. Selecting a layer selects it on the canvas too.

![A section with a heading, text, button and a row holding a card, shown in the Layers panel](assets/docs-assets-tutorials-build-from-zero-02-layers.png)

## 3. Edit content and style

*Properties, layout and CSS tools*

- Select the heading and type its text in the Properties panel.
- On the section, the Layout panel turns on auto layout: flex, gap and padding.
- CSS Tools edits any declaration. Add a larger font size to the heading.

![The heading, text and button with their new text; CSS Tools shows the heading declarations](assets/docs-assets-tutorials-build-from-zero-03-content-and-style.png)

## 4. Theme it

*Libraries and design tokens*

- Libraries holds ready colour themes. Applying one rewrites the project design tokens.
- Design Tokens lists colours, spacing, radii and type. Everything that uses a token follows a change.

![The Design Tokens workbench after applying a colour theme](assets/docs-assets-tutorials-build-from-zero-04-design-tokens.png)

## 5. Reuse with components

*Extract once, use everywhere*

- Turn the card into a reusable component from the command palette: Ctrl+Shift+P.
- Duplicate the instance with Ctrl+D. Every copy follows the component definition.

![Three card instances in a row, with the new component listed in the Components panel](assets/docs-assets-tutorials-build-from-zero-05-components.png)

## 6. Responsive design

*Breakpoints*

- Switch to the Mobile breakpoint. Edits made here only apply at that width.
- The cards now stack on phones. View → All breakpoints shows every width side by side.

![Desktop, tablet and mobile versions of the page side by side](assets/docs-assets-tutorials-build-from-zero-06-all-breakpoints.png)

## 7. Pages and prototype links

*Make it clickable*

- Add a second page from the Project panel.
- Select the button and add an interaction: on click, navigate to Pricing.
- Prototype mode draws the connection on the canvas. Preview runs the page for real.

![Prototype mode with an arrow from the button to the Pricing page](assets/docs-assets-tutorials-build-from-zero-07-prototype.png)

## 8. Code and hand-off

*Split view and Dev mode*

- Split view shows the generated source next to the design. It stays in sync with every edit.

![Split view: the design on one side and the generated Astro source on the other](assets/docs-assets-tutorials-build-from-zero-08-split-view.png)

- Dev mode is for developers: select anything to read sizes, spacing and ready-to-copy CSS.

![Dev mode showing measurements and CSS for the selected heading](assets/docs-assets-tutorials-build-from-zero-09-dev-mode.png)

## 9. Check and export

*Problems, audit and export*

- Problems and Audit check structure, accessibility and responsive issues before you ship.
- Export writes a runnable Astro project; Next.js, React and other targets are in the same menu.

![The export options](assets/docs-assets-tutorials-build-from-zero-10-export.png)

## Next

- [Zero to hero: rework an existing GUI](tutorials-zero-to-hero-rework-existing-gui.md)
- [Zero to hero overview](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/tutorials/zero_to_hero.md)
- [Import an existing project in depth](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/tutorials/02_import_existing_project.md)
