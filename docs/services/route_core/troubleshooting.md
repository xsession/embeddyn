# RouteCore troubleshooting

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/route_core/docs/TROUBLESHOOTING.md. Do not edit here. -->
!!! info "This page belongs to RouteCore harness studio"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/TROUBLESHOOTING.md`](https://github.com/xsession/route_core/blob/44a17403661b08b492dd7e6fc1776cf1dd30f2a8/docs/TROUBLESHOOTING.md). To change it, change it there.


Each entry gives the message as the program prints or shows it, why it comes, and what to do. Messages of the
studio appear as a small notice at the bottom right, in the status bar, and in the **Output** tab. Messages of the
server and the command line appear in the terminal.

## Starting

| Message | Cause | Fix |
|---|---|---|
| `RouteCore requires Node.js 22 or newer.` | the launcher found no `node` command | Install Node.js 22.5 or newer and open a new terminal. |
| `RouteCore requires Node.js 22 or newer; found v…` | the installed Node is too old | Update Node.js. Check with `node --version`. |
| `No such built-in module: node:sqlite` | Node is older than 22.5, so it has no built-in SQLite | Update Node.js to 22.5 or newer. |
| `For offline security the studio may only bind to a loopback address.` | `--host` was given an address other than `127.0.0.1` or `::1` | Leave `--host` out. The studio is not made to be reached from another computer. |
| `Project file does not exist: …` | the path after `--project` is wrong. The README's example file `RouteCore-Demonstration.routecore` is only in a packaged release, not in a fresh clone. | Start without `--project` (the demonstration is made for you), or make the file with `npm run demo:project -- --output ./RouteCore-Demonstration.routecore`. |
| `listen EADDRINUSE: address already in use 127.0.0.1:…` | another program uses the port given with `--port` | Choose another port, or leave `--port` out to get a free one. |
| The terminal prints the address but no browser opens | `--open` was left out, or the system has no default browser command | Copy the address from the first line of the terminal into a browser. |
| The address of yesterday does not answer | without `--port` the port is new at every start | Read the address from the terminal again, or start with `--port 4173`. |
| The page shows `Application assets are missing.`, or the server stops at once with `The application import map is missing from index.html.` | the files under `apps/studio/public` are missing or damaged | Restore them from the repository, or run `npm install` and `npm run build`. |

!!! note "Clone with the submodule"
    To run the studio the repository alone is enough. To **rebuild** it you also need the editor engine in
    `references/editor-core`: `git submodule update --init --recursive`.

## Projects

| Message | Cause | Fix |
|---|---|---|
| `Project already exists: …` | **New** was given the path of a file that is there | Choose another name or path, or open the existing file with **Open**. |
| `This file is not a RouteCore project, or it is damaged.` and `The selected file is not a RouteCore project database.` | the file is not a RouteCore SQLite project | Open a `.routecore` (or old `.ohcad`) file. To bring in other data use **File → Import wiring data…**. |
| `This project was written by a newer RouteCore (format …; this one knows …). It was not changed.` | the file comes from a newer version | Update RouteCore. The file is safe: nothing was written to it. |
| `This drawing was changed in another window or program since it was loaded here.` (**Save failed**) | the same project is open in two browser windows, or the command line or MCP server wrote to it | Reload the page to get the current state. Work on a project in one place at a time. |
| Save indicator shows **Save failed**, notice `Local save failed` | the server stopped, or the file cannot be written | Look at the **Output** tab for the reason. Check that the terminal with the server still runs and that the disk is writable. |
| `Checkpoint warning`: `The database integrity check reported a problem.` | the check of the project file after a checkpoint failed | Open **Tools → Database integrity…** to see the detail. Restore a revision (**File → Revision history…**) or a backup copy of the file. |
| Files named `…routecore-wal` and `…routecore-shm` lie beside the project | they belong to SQLite while the project is open | Leave them. Stop the studio before you copy the project to another computer. |

## Drawing and sheets

| Message | Cause | Fix |
|---|---|---|
| `Library is empty`: `Create a component definition first.` | **Component** or `C` was used with no component in the library | Make one with **Creator** and **Save to local library**. |
| `Edit was rejected` or `Command failed` | the editor refused a change; the text after it says why | Read the text; undo with `Ctrl+Z` if the drawing is not what you wanted. |
| `Reconnect failed` | the editor did not accept the new end of the wire; the text after it says why | Choose another pin. |
| `There is a sheet named … already.` | two sheets of one kind cannot share a name | Give another name. |
| `This is the last sheet of its kind.` | a model keeps at least one layout and one schematic | Add another sheet first, then remove this one. |
| `An assembly is made from its plan and keeps its two sheets. Add sheets to the plan.` | **New sheet…** was used in an assembly | Switch to **Project Builder** and add the sheet there. |
| The **Product fit** and **Bench** tabs are missing | they appear only when the model has at least one wire | Draw a wire. |
| `Select an entity` (BOM) | **Add for selection** needs a selected component, conductor, pin or label | Select one, then press the button again. |

## Assembly, history and 3D

| Message | Cause | Fix |
|---|---|---|
| `Select at least one component before generating an assembly.` | the assembly would be empty | Select the components for it, or draw some first. |
| `The plan or assembly changed after this preview. Review the synchronization diff again.` | the plan was edited between the preview and **Apply** | Open the synchronisation again and apply the new preview. |
| `Resolve conflicted entities before applying synchronization.` | a part was changed in both the plan and the assembly | Change the plan or the assembly so that they agree again, then open the synchronisation again. |
| `Snapshot unavailable`: `Command #… is outside the retained recovery window.` | the History tab keeps a snapshot only for recent changes | Go back to a newer change, or restore a revision. |
| `3D import failed` | the product model could not be read | **Product fit** takes a GLB file; the **Bench** takes GLB or STL. Export a STEP file to one of them first. |
| `Auto route failed`: `No feasible path …` | the 3D router found no way that keeps the clearance | Widen the clearance or move the end points. |
| `Bundle auto route unavailable` | it needs a loaded product and two cables | Load a product model and add a second cable. |

## Import

| Message | Cause | Fix |
|---|---|---|
| `The schedule needs a header row and at least one conductor row.` | the CSV is empty or has only a header | Add the header and one line per wire. |
| `The schedule needs "From" and "To" columns; found: …` | the header names were not recognised | Name the columns `From`, `From pin`, `To`, `To pin` (also `Wire`, `Signal`, `Colour`). `J1.3` or `J1:3` in `From`/`To` works without pin columns. |
| `This is not a KiCad netlist: no (export …) form.` | the file is not a KiCad `.net` netlist | Export the netlist from KiCad again, in KiCad's own format. |
| `This is not a WireViz file: no "connectors" section.` | the YAML has no `connectors:` | Check the file; choose the right format in step 1. |
| `YAML: tabs are not allowed for indentation` and other `YAML: …` | the WireViz reader knows a subset of YAML: no tabs, anchors, tags or several documents | Indent with spaces and write the file without those features. |
| `The netlist needs a "components" list.` or `The file has no components.` | the JSON netlist is empty or has another shape | See the example in the [README](https://github.com/xsession/route_core/blob/44a17403661b08b492dd7e6fc1776cf1dd30f2a8/README.md#import-a-netlist). |
| `Unsupported import format: …` | the format name is not one of `csv`, `kicad`, `wireviz`, `netlist` | Use one of the four; `node scripts/routecore.mjs imports` lists them. |

A file that cannot be read changes nothing in the project. Wires that name a missing pin are skipped and listed
as remarks in step 2.

## Command line and MCP

| What you see | Cause | Fix |
|---|---|---|
| exit code `1` from `project validate` | there are findings at or above `--fail-on` | Fix or waive the findings; the output lists them. |
| exit code `2` | wrong usage, or the input cannot be read | Run `node scripts/routecore.mjs --help`. |
| exit code `3`, `… exists: pass --force to replace it` | the output file of `import --output` is there | Add `--force`, or use `--into` to add to the existing project. |
| exit code `3`, `… exists.` | `project create` was given an existing file | Choose another file name. |
| exit code `70` | an internal failure | Report it with the command and the message. |
| The MCP client does not find a project | the server works only on files below its root: the `projects` folder of the home folder, or `--root DIR` | Put the project below the root, or start the server with `--root`. |
| The MCP client shows no writing tools | the server was started with `--read-only` | Start it without that option. |

Do not write to a project with the command line while it is open in the studio.

## Over HTTP and in a frame

| Message | Cause | Fix |
|---|---|---|
| `403` `This request came from another site.` | a page that the studio did not serve called the API, or the `Host` is not `127.0.0.1`, `[::1]` or `localhost` | Call the API from a script or from the studio's own page, with one of those host names. |
| `403` `Folder listings are only for the studio itself.` | `GET /api/fs` was called from outside the studio's page | That route is only for the **Browse…** panel. |
| `404` `API route not found.` | the path or the method is wrong | The routes are in `apps/studio/server/http-server.mjs`. |
| The browser refuses to show the studio in a frame | the studio forbids frames unless the host page is allowed | Start it with `ROUTECORE_EMBED_ORIGINS="http://127.0.0.1:8700"` (the origin of the host page). Only loopback HTTP origins with a port are accepted. |

## Still stuck

1. Read the last lines in the terminal where the server runs, and the **Output** tab.
2. Check the file: **Tools → Database integrity…**.
3. Ask the server whether it runs: open `/api/health` at the studio's address. It answers `"ok": true`.
4. Run the tests of your copy: `npm test`.
