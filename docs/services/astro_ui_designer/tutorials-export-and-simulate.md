# Export and simulate

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/tutorials/export_and_simulate.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/tutorials/export_and_simulate.md`](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/tutorials/export_and_simulate.md). To change it, change it there.


1. Open a design project and choose a page.
2. Use **Simulate** to exercise supported declarative interactions, page navigation and state without treating the canvas as a running production application.
3. Inspect the Simulation workbench and correct any unexpected behavior.
4. Use **Check → Validate Project** and resolve relevant problems.
5. Choose **Export** and download the generated project. Inspect the files and run them with the target framework's own tools.
   For a Next.js App Router project with Tailwind CSS, choose **File → Export → Export Next.js + Tailwind ZIP** instead. To render your own React components in that export, set them up in **Code Component Mapping…** ([details](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/features/nextjs_tailwind_export.md)).

Simulation models the designer's supported interaction semantics; it does not execute every callback from an imported framework. Export creates a new generated project. For changes to an imported source-backed project, use reviewed source editing when the adapter supports it instead.
