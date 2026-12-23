# How to troubleshoot common failures

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/astro_ui_designer/docs/how_to/troubleshooting.md. Do not edit here. -->
!!! info "This page belongs to Universal UI Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/how_to/troubleshooting.md`](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/how_to/troubleshooting.md). To change it, change it there.


Each heading below is a message or a symptom. Problems with starting come first, then problems inside the designer.

## "Node.js is required" or "Node.js 22 or newer is required, found v…"

The start scripts need Node.js 22 or newer on the path. Install it, open a new terminal and check with `node -v`.

## "Electron is not installed. Run npm install in the project folder, then retry."

You started the desktop app with `./start_designer.sh --desktop` before the dependencies were installed. Run `npm install`, or use `./start_electron.sh`, which installs them on its first start.

## "Electron cannot start its Chromium sandbox"

The system blocks unprivileged user namespaces (Ubuntu 23.10 and later do). `start_electron.sh` prints two one-time fixes: an AppArmor profile, or a setuid sandbox helper. You can also start with `./start_electron.sh --no-sandbox`. See [Install and start](tutorials-getting-started.md).

## "Refusing to listen on …"

`ASTRO_UI_DESIGNER_HOST` is set to an address that is not loopback. Unset it to use `127.0.0.1`. Set `ASTRO_UI_DESIGNER_ALLOW_REMOTE=1` only on a network you trust: the traffic, including the access token, is not encrypted.

## The port is already in use

Another program, or an earlier designer that is still running, holds the port. Stop it, or choose another port before the start: `ASTRO_UI_DESIGNER_PORT` for the browser host (default `8766`), `ASTRO_UI_DESIGNER_DESKTOP_PORT` for the desktop app (default `18766`).

## No browser window opens

On Linux the host looks for Chromium or Chrome first and then for `xdg-open`. If none is found, nothing opens. Copy the `Open http://127.0.0.1:8766/?token=…` link from the terminal into your browser.

## The designer stays empty inside another application's frame

Only the designer's own origin may show it in a frame. An application on the same computer that embeds it must be named in `ASTRO_UI_DESIGNER_EMBED_ORIGINS` (loopback `http` origins only) before the host starts, and must open the frame with the launch link. See the [security model](https://github.com/xsession/astro_ui_designer/blob/926649dac90b7e17c8987db74a205233423c90b4/docs/operations/security.md).

## Import says no adapter was detected

Check that supported source files are inside the selected directory and not only under ignored build/vendor directories. Use the import review dialog to override backend/entry file if detection is ambiguous.

## Visual source patch is stale

The source fingerprint changed after the plan was created. Reload/rescan the source, rebuild the plan and review again.

## A component will not move

Check Design mode, lock state and whether an editable control inside the component received the pointer event. Use the move affordance or Layout Tools. Flow items remain in flow until movement actually requires explicit coordinates.

## Preview does not start

The host can only launch a preview command if the target project dependencies/runtime are installed. Check the Console/Git/Problems panels and run the underlying framework command manually for its full error.

## QML generates but does not run

The structural adapter cannot substitute for a Qt 6 installation. Verify `Qt6Config.cmake`, CMake kit, QML imports and runtime modules with your Qt toolchain.

## MCP client receives invalid JSON

Ensure no wrapper writes banners/logs to stdout. stdio MCP stdout must be protocol data; diagnostics belong on stderr.

## The browser shows "This designer session is locked"

The address was opened without this start's token. Use the link the launcher printed (`http://127.0.0.1:8766/?token=…`), or paste the token into the field on the locked page. The token changes each time the host starts, so an old bookmark or a tab from a previous start stops working; that is intended.

## A saved project will not open

The message names the reason. "Not valid JSON" means the file is damaged or is not a project file. "No pages were found" means it is another kind of file: open source folders with **File → Import Existing Project…** and Draw.io or other design files in the **Interchange** panel. "Saved by a newer version" means the designer has to be updated first; the file is not changed.
