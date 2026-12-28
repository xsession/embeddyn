# RouteCore automation: design rules, interchange, command line and MCP

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/route_core/docs/AUTOMATION.md. Do not edit here. -->
!!! info "This page belongs to RouteCore harness studio"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/AUTOMATION.md`](https://github.com/xsession/route_core/blob/4ac0f8ff4001c84e53c0a3c8edd5204bb6e1cae9/docs/AUTOMATION.md). To change it, change it there.


This document covers what sections 15 (import and export), 22 (design-rule checking) and 25 (CLI
and MCP) of the [clean-room specification](https://github.com/xsession/route_core/blob/4ac0f8ff4001c84e53c0a3c8edd5204bb6e1cae9/docs/CLEAN_ROOM_SPECIFICATION.md) ask for and the studio now has, and says
plainly what is still open. Everything here runs offline, needs no package and opens no network connection.

## 1. Design-rule checking

`apps/studio/server/design-rules.mjs`. A rule is a pure function over one editor document. A finding has a rule
id, a group, a severity, a message, the entities it is about, parameters, and a **fingerprint**: a short hash of the
rule and its entities that stays the same while the cause does.

| Rule | Severity | Finds |
|---|---|---|
| `RC-STR-001` | error | two components with one designator (an editor document can hold this; a project file refuses it) |
| `RC-STR-002` | warning | a pin without a label |
| `RC-STR-003` | warning | one pin label twice on a component |
| `RC-STR-004` | warning | a conductor end that is not connected |
| `RC-STR-005` | error | a conductor end on a pin that does not exist |
| `RC-STR-006` | error | a conductor from a pin to the same pin |
| `RC-STR-007` | info | a component without any conductor |
| `RC-ELE-001` | error | different signals joined on one net |
| `RC-ELE-002` | error | outputs driving each other, or a power output on ground |
| `RC-ELE-003` | warning | a power input or ground pin without a conductor |
| `RC-ELE-004` | error | more conductors on a pin than its rule allows |
| `RC-ELE-005` | warning | a net that has only inputs |
| `RC-MFG-001` | warning | a routed conductor of zero length (no cut length) |
| `RC-MFG-002` | warning | one conductor label on several conductors (other than the signal name) |
| `RC-BOM-001` | info | a component without a part number |
| `RC-CAB-001` | info | conductors without a wire size |
| `RC-CAB-002` | error | a current above what the conductor carries |
| `RC-CAB-003` | warning | a voltage drop above the limit |
| `RC-CAB-004` | error | a wire size that does not fit the contact |
| `RC-CAB-005` | error | a current above the rating of the contact |
| `RC-CAB-006` | error | a voltage above the rating of the connector |
| `RC-CAB-007` | info | conductors without an entered length |
| `RC-CAB-008` | error | a fuse that does not protect the conductor |
| `RC-CAB-009` | info | conductors without a current |
| `RC-DOC-001` | info | a conductor with neither label nor signal |

`routecore rules` prints this list from the code. The editor's own geometry and routing checks appear in the same report as `EDITOR-<code>`, group `geometry`.

**Nets** are derived, never stored: conductors that meet on a pin, a junction or an off-page reference are one
net, transitively (`deriveNets`). The net table, the wire list, the netlist export and the electrical rules use
them.

**Policy and waivers** are the project setting `designRules`:

```json
{ "severity": { "RC-BOM-001": "off", "RC-ELE-005": "error" },
  "waivers": [ { "fingerprint": "5f0c…", "reason": "bench fixture", "createdAt": "…" } ] }
```

A waived finding stays in the report, marked, with its reason, and does not count. A waiver ends by itself when
the entities of the finding change, because the fingerprint changes.

![Findings in the Problems tab](assets/docs-tutorial-images-08-problems.png)

Where it shows: the Problems tab of the studio (under the editor's issues, for the saved model; a row selects
its entities, a button waives), `GET /api/project/validation`, the `validation-csv` and `validation-json`
exports, the Validation sheet of the workbook, `routecore project validate`, and the MCP tool `validate_design`.

## 2. Exports

Thirty-five formats (`GET /api/exports`, File → Export…, `routecore exports` prints them all). Added after
release 0.4.0:

| Id | Content |
|---|---|
| `wire-list-csv` | per conductor: label, signal, net, both ends as component, pin and function, colour, lengths |
| `termination-schedule-csv` | per conductor end on a pin: component, pin, wire, colour, contact part if one is assigned |
| `net-table-csv` | per derived net: signals, pins, conductors (continuity with transitive paths) |
| `validation-csv`, `validation-json` | the findings; JSON schema `routecore-validation/1` |
| `bom-json` | `routecore-bom/1` |
| `cut-list-json` | `routecore-cut-list/1` |
| `workbook-xlsx` | one workbook: BOM, Connection Table, Wire List, Cut List, Termination Schedule, Pinout, Net Table, Continuity, Tools, Validation, Revision Summary |
| `wireviz-yaml` | a WireViz harness: connectors, bundles, connection sets |
| `cabling-csv` | the cabling table: sizes, load, voltage drop, bundles |
| `wire-labels-csv` | wire labels, one row per wire end |
| `harness-test-csv` | a harness test program: continuity and isolation |
| `plant-book-html` | the drawing set: all sheets with title block and all lists, to print as PDF |
| `plant-devices-csv`, `plant-parts-csv`, `plant-connections-csv`, `plant-potentials-csv`, `plant-terminals-csv`, `plant-cables-csv`, `plant-cores-csv`, `plant-plc-csv`, `plant-cross-csv`, `plant-checks-csv` | the lists over all sheets: devices, parts, connections, potentials, terminal diagram, cable overview, cable diagram, PLC inputs and outputs, cross-references, checks |

`netlist-json` now carries `nets`. The workbook is written by `xlsx.mjs` (SpreadsheetML in a deflate ZIP, no
library); the header row is bold and frozen, numbers are numeric cells.

WireViz mapping limits: a component becomes a connector whose pins are numbered by position; the conductors
between one pair of components become one bundle; the base colour is mapped to the nearest WireViz colour code.
Routes, patterns beyond the base colour, labels, parts and conductors with a free end do not fit the format and
are left out, so the pair export/import keeps connectivity, not appearance.

## 3. Imports

`apps/studio/server/importers.mjs`. Every importer parses into the neutral netlist (see the README) in a staging
step that touches no project; the staged result is checked and shown; the commit is one operation.

| Format | Source | Notes |
|---|---|---|
| `csv` | a wiring schedule, one conductor per row | columns by header: From, From pin, To, To pin, Wire, Signal, Colour and common synonyms; `J1.3` or `J1:3` in the From/To column when there is no pin column; comma, semicolon or tab |
| `kicad` | a KiCad netlist (`.net`) | a net of n pins becomes n−1 chained conductors, with a remark; `refs` (a regular expression) keeps only matching references, for example `^J` for the connectors |
| `wireviz` | a WireViz YAML file | connectors, cables, connection sets with pin lists and ranges; read by a YAML subset reader (block and flow collections, plain and quoted scalars; no anchors, tags or multi-document files) |
| `netlist` | the neutral JSON netlist | |

Commit targets: a **new project**, or the **open model**, where the import is one saved change and so one entry
of the command history. Into an open model, a component whose id exists is kept and the new conductors are wired
to its pins (by pin id or pin label); a conductor id that is in use gets a new one. A file that cannot be parsed
changes nothing.

![The import preview](assets/docs-tutorial-images-15-import-step2.png)

In the studio: File → Import wiring data… (step 1 reads and checks, step 2 shows counts and remarks and
commits). API: `GET /api/imports`, `POST /api/import/preview`, `POST /api/import/commit` with
`{ text, filename | format, target: "new" | "current", path, replace, refs }`.

## 4. Command line

`node scripts/routecore.mjs …` (`npm run cli -- …`, or `routecore` when the package is linked).

```text
routecore project create <file> [--name N] [--template blank|sample]
routecore project summary <file>
routecore project validate <file> [--model ID] [--fail-on error|warning|info]
routecore project export <file> --format F[,F…]|all [--output DIR] [--model ID]
routecore project diff <a> <b>
routecore project list [DIR]
routecore import <source> --output <file> | --into <file> | --dry-run
                 [--format csv|kicad|wireviz|netlist] [--name N] [--refs REGEX] [--force]
routecore parts search [text]
routecore assembly generate <file> --name N [--components A,B] [--wires W1,W2]
routecore revision create <file> --name N [--message M]
routecore exports | imports | rules
```

`--json` prints one JSON document, `--jsonl` one object per line. Exit codes: `0` done, `1` findings at or above
`--fail-on`, `2` wrong usage or input that cannot be read or parsed, `3` a conflict (the target exists), `70` an
internal failure. A project file should not be open in the studio while the tool writes to it.

## 5. MCP server

`node scripts/mcp-server.mjs [--root DIR] [--read-only]` speaks the Model Context Protocol over stdio. It works
only on project files below the root (default: the `projects` folder of `ROUTECORE_HOME`), offers no SQL and no
free file access, opens no network connection and calls no model.

| Tool | Writes | Does |
|---|---|---|
| `list_projects` | | the project files below the root |
| `get_project_summary` | | name, models, counts, validation totals |
| `get_model_state` | | components with pins, conductors with ends, nets |
| `validate_design` | | findings |
| `search_local_parts` | | the local component and cable libraries |
| `list_formats` | | export and import formats |
| `preview_import` | | parse and check a file's text |
| `preview_assembly_sync` | | what a synchronisation would change |
| `import_design` | yes | commit an import into a new project, or into one as a single change |
| `export_documents` | yes | write exports to `exports/<project>` below the root |
| `generate_assembly` | yes | an assembly model from components and conductors |
| `create_revision` | yes | a named, immutable revision |
| `undo_batch` | yes | list the recent commands, or go back to one (adds a history entry, removes nothing) |
| `set_waiver` | yes | waive a finding, or remove the waiver |

`--read-only` leaves out the writing tools. A client configuration:

```json
{ "mcpServers": { "routecore": { "command": "node", "args": ["/path/to/route_core/scripts/mcp-server.mjs"] } } }
```

## 6. Parts store and BOM

`apps/studio/server/catalogue.mjs`, `parts-store.mjs`; tables `part`, `bom_assembly` and `bom_line` of the
application database (`database/application.sql`).

**The catalogue** is written for RouteCore from the manufacturers' published numbering schemes (no distributor or
datasheet data copied): JST PH, XH, SH, GH, VH; Molex PicoBlade, KK 254, Micro-Fit 3.0 (single and dual row),
Mini-Fit Jr.; TE Deutsch DT; Phoenix Contact MSTB 2,5 5.08; Würth WR-PHD 2.54 headers; their crimp contacts,
Phoenix ferrules, UL1007/UL1015 hook-up wire, Belden 9841 and 3105A, 3M 3365 flat cable. Each connector has its
family, pins, rows, pitch, gender, mount, rating, the MPNs it mates with, its crimp contacts (with the AWG range they
take), accessories (DT wedgelocks) and a datasheet link. `checked` says how sure a number is: `listed` (a single
number as the maker lists it), `scheme` (built from the family's scheme: check it before ordering), `generic`. At
every start the catalogue's rows follow the version in the code, and its connectors and cables are in the placeable
library (`CAT-<MPN>` components, the catalogue cables).

**The store** also takes parts from other tools (`source`), and each part has links back to them.

**A BOM** belongs to an assembly (a name; the embeddyn Lab uses its project's) and is made of lines `(origin, ref,
part, quantity, unit, links)`. An origin's lines are replaced as a whole when it sends them again, so the lines of
several tools live side by side. `POST /api/bom/NAME/harness` makes the origin `harness` from the open project: a
line per component with a part number (`metadata.bom: false` leaves one out), the crimp contacts of its wired pins,
its accessories, and the wire by length per wire part (`metadata.lengthMm`, else the routed length), in metres.
The grouped view adds up one row per part.

| Endpoint | Does |
|---|---|
| `GET /api/parts?q&kind&family&mates&pins&source&limit` | search; every word must match (a number matches pins, AWG or cores) |
| `GET /api/parts/{id or MPN}` | a part with `mateParts`, `contactParts` and `usedIn` |
| `PUT /api/parts` | add or change parts (`{parts, source}`) |
| `GET /api/bom` | the assemblies |
| `GET /api/bom/{name}[?q]` | `lines` and grouped `rows` |
| `PUT /api/bom/{name}` | `{origin, title, links, lines: [{ref, partId | mpn | part, quantity, unit, links}]}` |
| `POST /api/bom/{name}/harness` | the open harness project's lines |
| `GET /api/bom/{name}.csv` | the grouped BOM as CSV (cells that start like a formula are quoted) |

The netlist importer takes a component's `manufacturer`, `mpn`, `description`, `contact`, `bom` and `links`, and a
wire's `part`, `length_mm`, `gauge_awg`, `signal`, `links` and `cable` (`scripts/import-netlist.mjs`). Wires with the
same `cable.tag` are the cores of one cable, which the BOM counts once, by its longest core. The netlist's `bodies` put boards on the 3D bench (with a `place`, the parts of a machine, whose `cables` and `mount`s say how its cables run); cables without a
length get the one they need there, as an estimate (`RC-CAB-007` says so until it is changed). A body's `sockets` are the board's connectors; the component named as `plug`
sits in it, and can be pulled out and plugged in by hand on the bench. In the studio a component with
a part number shows its record (mates, contacts, datasheet, use), and `metadata.links` appear as buttons: framed,
the studio posts `{type: "routecore:link", link}` to its parent; alone, it opens the link's `href`. A host selects
with `?select=component:ID` or `postMessage({type: "embeddyn:select", select: "wire:W3"})`.

**Reading data sheets**: `POST /api/parts/read` takes a PDF and answers with the parts found in it, each value with its
source, without storing anything; `PUT /api/parts` stores the ones that were checked. `GET /api/parts/picture` draws a part
from its sizes. The reader is `part-document.mjs` (text by `pdf-text.mjs`), the sizes are in `part-sizes.mjs`.

## 7. Still open against the specification

- **Section 15:** PNG and multi-page drawing PDF; BOM, cut list and wire list as PDF; splice, bundle and covering
  schedules and the ICD workbook (the model has no splices, bundles or coverings as entities yet); label printer
  data; XLSX import (CSV is read); a column-mapping wizard in the studio (the API and the tool take `columns`).
- **Section 22:** rules that need data the model does not hold: contact and cavity compatibility, wire gauge,
  seals, current and voltage ratings, bundle fill, lifecycle states, title blocks. Fix actions. Incremental runs
  (the rules run on request over the whole model; they take milliseconds at the sizes tested).
- **Section 25:** MCP `open_project`, `get_selection`, `execute_commands`, `get_job_status` and the two
  `create_*_definition` tools (they need the running studio's session or a typed command set; the server works on
  files); the Python and TypeScript SDKs; the plugin host; `routecore schema validate`.
- **Section 26** (synchronisation and collaboration) is untouched.
