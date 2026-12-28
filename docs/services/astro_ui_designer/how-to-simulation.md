# How to verify behavior with simulation

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/how_to/simulation.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/how_to/simulation.md`](https://github.com/xsession/astro_ui_designer/blob/73e96d979c5981a8d8045349f9119ba8dbbc7801/docs/how_to/simulation.md). To change it, change it there.


Use F7 or the Simulation workbench. Choose page or project scope, a start page/flow and viewport. Trigger click, hover, focus, input/submit and modeled delay events. Inspect navigation history, overlays, state variables and event log. Reset before reproducing a bug so the starting state is deterministic.

Simulation evaluates only the designer's declarative action/condition model. Run the exported application for behavior that depends on arbitrary framework code or external services.
