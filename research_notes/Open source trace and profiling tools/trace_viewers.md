# Open-source timeline trace viewers and their file formats

State as of 25 December 2026. Dates come from GitHub release and commit feeds read that day. "Archived" comes from the GitHub API or repository page. Nothing was installed or run; claims about behaviour are from documentation or source code.

## Perfetto: licence, embedding, self-hosting, formats, limits, plugins

### Takeaway
Perfetto is the strongest fit. It is Apache-2.0, very active, has a documented iframe + postMessage API, and every release now ships a prebuilt static UI (`perfetto-ui.zip`, 17.2 MB), so no build is needed. Emit TrackEvent protobuf rather than JSON.

### Cited Findings

**Licence and activity**
- Apache-2.0, not archived; last commit 24 Dec 2026 — [GitHub API](https://api.github.com/repos/google/perfetto)
- v60.0 published on GitHub 18 Dec 2026 (changelog date 9 Dec); v59.2 before it — [Releases](https://github.com/google/perfetto/releases), [CHANGELOG](https://github.com/google/perfetto/blob/main/CHANGELOG)

**Self-hosting offline**
- Every GitHub release ships `perfetto-ui.zip`, "the exact UI build deployed to `ui.perfetto.dev` for that release". Unzip it and serve with any static server (`python3 -m http.server` is the documented smoke test); there is no server-side logic — [Embedding the UI](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-the-ui.md)
- The v60.0 zip is 18,024,090 bytes, 121 files, 69.9 MB unpacked. The largest files are three ~15 MB files (`trace_processor.wasm`, `trace_processor_memory64.wasm`, `traceconv.wasm`) and a 14 MB JS bundle. Fonts are bundled. (Read from the zip's directory over HTTP.) — [perfetto-ui.zip v60.0](https://github.com/google/perfetto/releases/download/v60.0/perfetto-ui.zip)
- Serve `.wasm` as `application/wasm`. The service worker (offline cache) registers only when the UI is served from `/`; from a subdirectory the UI still works, without that optimisation. The zip pins the version; there is no auto-update — [Embedding the UI](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-the-ui.md)
- Building from source is needed only for changes to the UI: `tools/install-build-deps --ui`, then `ui/build`. Native Windows builds are unsupported (WSL 2 works) — [UI getting started](https://github.com/google/perfetto/blob/main/docs/contributing/ui-getting-started.md)
- The hosted `ui.perfetto.dev` also works offline after one visit, through its service worker — [service_worker.ts](https://github.com/google/perfetto/blob/main/ui/src/service_worker/service_worker.ts)

**Embedding (iframe + postMessage)**
- Use `<iframe src=".../#!/?mode=embedded">`: the sidebar is disabled and file drop is off. Post `'PING'` repeatedly until the UI replies `'PONG'`, then post `{perfetto: {buffer | stream, title, ...}}` — [Embedding API reference](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-api-reference.md)
- `keepApiOpen: true` is needed to post a second trace; otherwise the listener is removed after the first — [same](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-api-reference.md)
- The host can zoom by posting `{perfetto: {timeStart, timeEnd, viewPercentage}}`, in absolute trace **seconds**. URL parameters use **nanoseconds**: `visStart`/`visEnd` (viewport), `ts`/`dur` (select a slice), plus `query` (SQL), `startupCommands`, `enablePlugins`, `hideStatusbar` — [same](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-api-reference.md)
- `localhost`, `127.0.0.1`, `[::1]` and same-origin hosts are trusted, so there is no consent prompt. Other origins get a one-time modal — [post_message_handler.ts](https://github.com/google/perfetto/blob/main/ui/src/frontend/post_message_handler.ts)
- The host page must not send `Cross-Origin-Opener-Policy: same-origin`, and `file://` does not work — [Embedding the UI](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-the-ui.md)
- Posted traces stay in browser memory and are not uploaded. Streamed traces are not retained, so they cannot be downloaded or shared — [Embedding API reference](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-api-reference.md)
- The documented message list has only host-to-UI commands plus `PONG`; it says anything unlisted is unsupported. No "user selected slice X" event is listed — [same](https://github.com/google/perfetto/blob/main/docs/visualization/embedding-api-reference.md)
- A helper wrapper exists: `perfetto-embed`, dependency-free, with a runnable demo — [perfetto-embed](https://github.com/LalitMaganti/perfetto-embed)
- Startup commands with stability guarantees include pin/expand/collapse tracks by regex, add debug slice/counter tracks from SQL, create workspaces, run queries, add notes — [Commands reference](https://github.com/google/perfetto/blob/main/docs/visualization/commands-automation-reference.md)

**trace_processor (SQL) and Python**
- Trace Processor is a C++ library and shell that ingests many formats and exposes them as SQL tables — [Trace Processor](https://github.com/google/perfetto/blob/main/docs/analysis/trace-processor.md)
- `pip install perfetto` (0.60.0, 18 Dec 2026, 368 kB wheel) depends only on `protobuf`; numpy/pandas/polars/pyarrow are extras — [PyPI](https://pypi.org/project/perfetto/)
- `TraceProcessor(trace=...)` accepts a path, file object or byte generator; results convert to pandas. The native binary is **downloaded on first use** unless `bin_path` is set — [Python API](https://github.com/google/perfetto/blob/main/docs/analysis/trace-processor-python.md)
- The same package writes traces: `TraceProtoBuilder` (in memory) and `StreamingTraceProtoBuilder` (packet by packet to a file, for millions of events) — [Converting](https://github.com/google/perfetto/blob/main/docs/getting-started/converting.md), [Advanced guide](https://github.com/google/perfetto/blob/main/docs/reference/synthetic-track-event.md)

**TrackEvent protobuf vs legacy JSON**
- JSON is "considered a legacy trace format and is supported on a best-effort basis"; users are told to emit TrackEvent — [FAQ](https://github.com/google/perfetto/blob/main/docs/faq.md)
- JSON covers `B`/`E`/`X` slices, `I` instants, `C` counters, `M` metadata and `s`/`t`/`f` flows. Timestamps are in microseconds. Slices must nest; overlapping ones go to an overflow track — [Other formats](https://github.com/google/perfetto/blob/main/docs/getting-started/other-formats.md)
- TrackEvent adds track hierarchies, state tracks, counters, 64-bit flow IDs, debug annotations and callstacks — [Converting](https://github.com/google/perfetto/blob/main/docs/getting-started/converting.md)
- It also adds string/callstack interning (smaller files), track ordering, correlation IDs and `callstack_weight`, which gives weighted flame graphs, e.g. by cycles instead of samples — [Advanced guide](https://github.com/google/perfetto/blob/main/docs/reference/synthetic-track-event.md)
- Perfetto also opens collapsed stacks (as a flame graph), pprof, `perf script` text, Firefox Profiler JSON, Fuchsia FXT, ftrace text and ZIP/TAR archives of several traces — [Other formats](https://github.com/google/perfetto/blob/main/docs/getting-started/other-formats.md)

**Custom clocks**
- Producer-defined clocks are supported: IDs 64-127 are per-sequence, 128 and above are global. A `ClockSnapshot` packet must link the custom clock to a clock that resolves to trace time — [Clock sync](https://github.com/google/perfetto/blob/main/docs/concepts/clock-sync.md)
- A clock can declare `unit_multiplier_ns`, a uint64 (whole nanoseconds per tick) — [clock_snapshot.proto](https://github.com/google/perfetto/blob/main/protos/perfetto/trace/clock_snapshot.proto)
- The official Python examples write plain integer timestamps with no clock setup — [Converting](https://github.com/google/perfetto/blob/main/docs/getting-started/converting.md)

**Size limits**
- The browser limit is runtime memory, "2GB is typical", not file size. Memory use is about 2-4x the size of an uncompressed proto trace — [Large traces](https://github.com/google/perfetto/blob/main/docs/visualization/large-traces.md)
- For larger traces run `trace_processor server http trace` natively. The UI probes `127.0.0.1:9001` and offers to use it. Other ports need the "Relax CSP" flag and `?rpc_port=` — [same](https://github.com/google/perfetto/blob/main/docs/visualization/large-traces.md)

**Plugins**
- Plugins can add tracks, tabs, pages, commands, overlays and selection panels. All plugins are in-tree: a private one means forking and hosting your own build; there is no side-loading — [UI plugins](https://github.com/google/perfetto/blob/main/docs/contributing/ui-plugins.md)
- Extension servers are the light alternative: an HTTP endpoint that supplies macros, SQL modules and proto descriptors, with no JavaScript — [Extension servers](https://github.com/google/perfetto/blob/main/docs/visualization/extension-servers.md)

### Inferences
- An app on localhost can unzip the release asset, serve it on its own port (or a subpath), and embed it with no prompt and no Node toolchain.
- Emulated time in integer nanoseconds from 0 should be the simplest clock choice. `unit_multiplier_ns` cannot express a cycle that is not a whole number of ns (e.g. 180 MHz = 5.56 ns), so cycle counts are better carried as counters or annotations.
- Click-to-source from a Perfetto slice back to the host page is not covered by the documented API; it would need a plugin in a forked build. Host-to-Perfetto linking (zoom, select on load) is covered.
- Offline use of the Python SQL API requires bundling `trace_processor` and setting `bin_path`. Writing traces does not need the binary.

### Gaps
- Whether a self-hosted copy sends Google Analytics was not settled. The page's CSP allows Google Analytics and Tag Manager hosts ([index.ts](https://github.com/google/perfetto/blob/main/ui/src/frontend/index.ts)), and analytics start-up takes embedded mode, a user setting and an analytics ID as inputs ([app_impl.ts](https://github.com/google/perfetto/blob/main/ui/src/core/app_impl.ts)). Check the network log before shipping.
- On `http://localhost:*` the UI starts a dev live-reload client unless it is in embedded mode ([index.ts](https://github.com/google/perfetto/blob/main/ui/src/frontend/index.ts)). The effect on a non-embedded self-hosted copy was not tested.
- No official maximum event count was found.

## Renode's profiler outputs and which viewer reads each

### Takeaway
Each of Renode's three documented formats has a named viewer in Renode's own docs: Perfetto, speedscope and Zephelin.

### Cited Findings
- The command is `cpu EnableProfiler <output-format> @file <flushInstantly> <enableMultipleTracks> <fileSizeLimit> <maximumNestedContexts> <enableFrameTracking>`, for RISC-V, Cortex-A, Cortex-R and Cortex-M — [Renode docs](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- `CollapsedStack` is documented for speedscope, `Perfetto` (binary) for Perfetto, `TraceEvent` (JSON) for Zephelin — [same](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- Contexts go on separate tracks by default for Perfetto and TraceEvent. `enableFrameTracking` follows the stack pointer and is recommended for RTOS programs with the Perfetto profiler, but can miss functions that do not move the stack pointer — [same](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- `cpu FlushProfiler`, `cpu DisableProfiler` and `cpu GetProfilerStack` control it at run time — [same](https://renode.readthedocs.io/en/latest/execution-tracing/metrics-and-profiling.html)
- Renode 1.17.1 was released 25 Nov 2026 — [Releases](https://github.com/renode/renode/releases)

### Inferences
- The shortest path to a timeline is Renode's Perfetto file posted into an embedded Perfetto UI. Extra tracks (interrupts, peripherals, counters) could be a second trace merged through a ZIP archive, if both use the same time base.

### Gaps
- The docs page is "latest"; whether a given local Renode build has all these arguments was not checked. The time base of Renode's Perfetto output was not checked.

## Other viewers: comparison

### Takeaway
Best secondary choice: speedscope, for a small offline flame graph. d3-flame-graph suits a flame graph drawn inside the app's own page. Firefox Profiler is a capable alternative but has no prebuilt bundle that I found. Tracy, Hotspot, Magic Trace and VizTracer are of little use for embedding here.

### Cited Findings

| Tool | Licence | Latest release / last commit | Input | Web-embeddable | Offline |
|---|---|---|---|---|---|
| Firefox Profiler | MPL-2.0 | web app deployed continuously; CLI 0.19.0, 18 Dec 2026 / 23 Dec 2026 | Gecko and processed JSON, Chrome trace, collapsed stacks, `perf script`, simpleperf, ART, DHAT | yes, postMessage | yes, own build |
| speedscope | MIT | 1.25.0, 3 Dec 2025 / 15 May 2026 | own JSON, collapsed stacks, Trace Event (`B`/`E`/`X`/`M`), many profilers | yes, by URL | yes, prebuilt |
| Zephelin Trace Viewer | Apache-2.0 | no release checked / 20 Oct 2026 | Zephelin traces (built on speedscope) | web app | yes, single-file build |
| d3-flame-graph | Apache-2.0 | 5.0.0, 4 Mar 2026 / 10 May 2026 | `{name, value, children}` JSON | yes, JS library | yes |
| @grafana/flamegraph | Apache-2.0 | 13.4.1, 22 Dec 2026 | not checked | npm package | not checked |
| Trace Compass (desktop) | EPL-2.0 | 12.2.0, 10 Dec 2026 / same | CTF, Linux kernel traces, pcap, others | no (Eclipse app) | yes |
| VS Code trace extension | MIT | 0.8.0, 19 Dec 2025 / 26 Nov 2026 | whatever its trace server reads | VS Code/Theia webview | yes, with local server |
| Theia trace extension | MIT | 0.9.1, 9 Jul 2025 / **archived** Dec 2026 | same | Theia only | - |
| Tracy | BSD-3-Clause | 0.15.1, 18 Dec 2026 / 23 Dec 2026 | `.tracy`; Chrome JSON and Fuchsia via converters | WASM app, see below | yes |
| Catapult trace-viewer | BSD-3-Clause | no releases / GitHub mirror **archived** | Chrome JSON, ftrace | yes | yes |
| FlameScope | Apache-2.0 | 0.2.0, 1 Mar 2019 / 21 Apr 2022 | `perf script` | local Flask app | yes |
| FlameGraph (Perl) | CDDL-1.0 (`flamegraph.pl`) | 2017 tag / 20 Oct 2024 | collapsed stacks | SVG output | yes |
| inferno | CDDL | 0.12.8, 18 Jul 2026 / 15 Nov 2026 | collapsed stacks; perf, DTrace | SVG output | yes |
| Hotspot | GPL-2.0-or-later | 1.6.0, 12 May 2026 / 15 Nov 2026 | `perf.data` | no (desktop GUI) | yes |
| magic-trace | MIT | 1.2.4, 13 Apr 2025 / 29 May 2026 | records Intel PT | Perfetto fork | yes |
| VizTracer | Apache-2.0 | 1.1.1, 10 Nov 2025 / 23 Dec 2026 | Python programs | bundled Perfetto UI via `vizviewer` | yes |
| Spall (web) | MIT | none / **archived** 13 Jan 2026 | `.spall`, Chrome JSON `B`/`E`/`X` | web app | not checked |
| samply | MIT or Apache-2.0 | CLI 0.13.1 / 17 Dec 2026 | records processes; perf.data | uses Firefox Profiler | partly |
| Orbit | not checked | **archived** 31 Jan 2025 | - | no | - |
| Surfer (waveforms) | EUPL-1.2 | 0.7.0, 27 Apr 2026 / active 21 Dec 2026 | VCD, FST, GHW, FTR | yes, iframe + postMessage | yes, prebuilt WASM |

Sources for the table, unless linked below: each project's GitHub `releases` and `commits` feeds and README/LICENSE: [profiler](https://github.com/firefox-devtools/profiler), [speedscope](https://github.com/jlfwong/speedscope), [zephelin-trace-viewer](https://github.com/antmicro/zephelin-trace-viewer), [d3-flame-graph](https://github.com/spiermar/d3-flame-graph), [@grafana/flamegraph](https://www.npmjs.com/package/@grafana/flamegraph), [Trace Compass](https://github.com/eclipse-tracecompass/org.eclipse.tracecompass), [vscode-trace-extension](https://github.com/eclipse-cdt-cloud/vscode-trace-extension), [theia-trace-extension](https://github.com/eclipse-cdt-cloud/theia-trace-extension), [Tracy](https://github.com/wolfpld/tracy), [Catapult](https://github.com/catapult-project/catapult), [FlameScope](https://github.com/Netflix/flamescope), [FlameGraph](https://github.com/brendangregg/FlameGraph), [inferno](https://github.com/jonhoo/inferno), [Hotspot](https://github.com/KDAB/hotspot), [magic-trace](https://github.com/janestreet/magic-trace), [VizTracer](https://github.com/gaogaotiantian/viztracer), [spall-web](https://github.com/colrdavidson/spall-web), [samply](https://github.com/mstange/samply), [Orbit](https://github.com/google/orbit), [Surfer](https://gitlab.com/surfer-project/surfer).

**Firefox Profiler**
- Client-side React app that can visualise data from any profiler able to output JSON — [README](https://github.com/firefox-devtools/profiler/blob/main/README.md)
- Accepts a profile by postMessage at `/from-post-message/`: exchange `ready:request` / `ready:response`, then send `{name: 'inject-profile', profile}`. The documented example uses `window.open`, not an iframe — [Loading profiles](https://github.com/firefox-devtools/profiler/blob/main/docs-developer/loading-in-profiles.md)
- The deployed CSP has no `frame-ancestors` rule, although its comment mentions one; no `X-Frame-Options` header was returned — [_headers](https://github.com/firefox-devtools/profiler/blob/main/res/_headers)
- Import converters live in one folder and include collapsed stacks and Chrome traces — [process-profile.ts](https://github.com/firefox-devtools/profiler/blob/main/src/profile-logic/process-profile.ts). The Chrome importer handles `X`, `B`/`E`, async, instant events as markers; no counter (`C`) case was seen — [chrome.ts](https://github.com/firefox-devtools/profiler/blob/main/src/profile-logic/import/chrome.ts)
- The native format has counters, markers and (format version 79) cause/effect flow IDs — [Format changelog](https://github.com/firefox-devtools/profiler/blob/main/docs-developer/CHANGELOG-formats.md), [profile.ts](https://github.com/firefox-devtools/profiler/blob/main/src/types/profile.ts)
- Its importer guide says stack data is sample-based: each sample counts as one interval, with no variable durations — [Custom importer](https://github.com/firefox-devtools/profiler/blob/main/docs-developer/custom-importer.md)
- Building needs Node 24 and Yarn 1 — [package.json](https://github.com/firefox-devtools/profiler/blob/main/package.json), [README](https://github.com/firefox-devtools/profiler/blob/main/README.md)

**speedscope**
- Three views: Time Order, Left Heavy, Sandwich (callers/callees). Offline by npm or a release zip opened from `index.html`. Loads a profile from `#profileURL=...&title=...`, subject to CORS — [README](https://github.com/jlfwong/speedscope/blob/main/README.md)
- The npm package is 987 kB unpacked — [npm](https://registry.npmjs.org/speedscope)
- Its own format has "evented" profiles (open/close frame at a time) and "sampled" profiles (stack + weight), each with a declared unit — [file-format-spec.ts](https://github.com/jlfwong/speedscope/blob/main/src/lib/file-format-spec.ts)
- From Trace Event files it uses only slices; counters, flows and instants are ignored, and each process/thread becomes a separate profile — [trace-event.ts](https://github.com/jlfwong/speedscope/blob/main/src/import/trace-event.ts)
- No `postMessage` handler was found in its main application file — [application.tsx](https://github.com/jlfwong/speedscope/blob/main/src/views/application.tsx)

**Zephelin Trace Viewer (Antmicro)**
- Built on speedscope, for Zephyr RTOS traces, sensor readings and AI statistics; `yarn build-singlefile` inlines everything into HTML — [README](https://github.com/antmicro/zephelin-trace-viewer)

**Trace Compass and the Trace Server Protocol (TSP)**
- TSP is a REST/HTTP protocol, specified in OpenAPI 3.0, that keeps traces and analysis on a server and sends view models to clients. The reference server is Trace Compass's. Spec release 0.3.0 (21 Jan 2025), last commit 17 Oct 2025 — [TSP](https://github.com/eclipse-cdt-cloud/trace-server-protocol)
- The Trace Compass server is in the incubator project, which states it has no releases and no stable API — [Incubator README](https://github.com/eclipse-tracecompass-incubator/org.eclipse.tracecompass.incubator). Its Linux build of 3 Dec 2026 is 103.7 MB, version 0.20.0 — [Downloads](https://download.eclipse.org/tracecompass.incubator/trace-server/rcp/)
- The server's default bind address is `0.0.0.0`, port 8080 — [Server README](https://github.com/eclipse-tracecompass-incubator/org.eclipse.tracecompass.incubator/blob/master/trace-server/README.md)
- The Theia extension was archived in December 2026 in favour of the VS Code extension, which also installs in Theia — [Theia README](https://github.com/eclipse-cdt-cloud/theia-trace-extension)

**Tracy**
- Chrome JSON and Fuchsia traces must be converted first (`tracy-import-chrome`, `tracy-import-fuchsia`); a custom `loc` field (`file.c:42`) carries source lines — [Manual source](https://github.com/wolfpld/tracy/blob/master/manual/tracy.tex)
- The web version loads a trace from `?t=<URL>`; the manual warns that large traces will likely fail in a browser — [same](https://github.com/wolfpld/tracy/blob/master/manual/tracy.tex)
- The hosted web build sends `Cross-Origin-Opener-Policy: same-origin` and `Cross-Origin-Embedder-Policy: require-corp` — [tracy.nereid.pl](https://tracy.nereid.pl/)

**Catapult / chrome://tracing**
- The GitHub mirror is marked archived, with its last commit on 18 Nov 2025 — [GitHub](https://github.com/catapult-project/catapult). The upstream repository is still active (23 Dec 2026), though the commits seen were for the performance dashboard, not the trace viewer — [Chromium Git](https://chromium.googlesource.com/catapult/+log/refs/heads/main)
- `trace2html` turns a trace into one standalone HTML file, and the viewer can be embedded as a component — [tracing README](https://github.com/catapult-project/catapult/blob/main/tracing/README.md)
- Perfetto's docs call `chrome://tracing` legacy — [Other formats](https://github.com/google/perfetto/blob/main/docs/getting-started/other-formats.md)

**Others**
- FlameScope shows a subsecond-offset heat map and draws a flame graph for the selected time range — [README](https://github.com/Netflix/flamescope)
- magic-trace needs an Intel CPU (Skylake or later) and Linux; its UI is a lightly modified Perfetto fork — [README](https://github.com/janestreet/magic-trace)
- VizTracer's front end is Perfetto; `vizviewer` serves it on `localhost:9001` and can use an external trace processor for large files — [README](https://github.com/gaogaotiantian/viztracer)
- Hotspot's export can be read only by the same Hotspot version; export to Perfetto or Firefox Profiler is planned, not implemented — [README](https://github.com/KDAB/hotspot)
- Spall's author archived it because he cannot maintain it — [README](https://github.com/colrdavidson/spall-web)
- Surfer is designed to be embedded as an iframe, from a local copy or the hosted app, and controlled by postMessage; a prebuilt WASM build is downloadable — [README](https://gitlab.com/surfer-project/surfer)

### Inferences
- speedscope and d3-flame-graph answer "where did the time go"; they cannot show interrupts, peripherals and counters on one time axis. Perfetto and Firefox Profiler can.
- VizTracer is a working precedent for a Python tool that ships and serves the Perfetto UI locally. Its default port, 9001, is also the port Perfetto probes for a native trace processor, so avoid 9001 for other services.
- FlameScope's idea (time heat map, then a flame graph of the selected range) is worth copying; its code is dormant and reads only `perf script`.
- Surfer complements a trace viewer for pin and bus signals; it does not replace one.
- The Trace Compass route adds a separate ~100 MB server process to an app that only needs a viewer.
- Serving Tracy's web build in an iframe would probably need cross-origin isolation headers on the host page. Those include the COOP header that Perfetto says not to use.

### Gaps
- No prebuilt static bundle of Firefox Profiler was found in the sources read; iframe use of `/from-post-message/` was not tested.
- The size of the speedscope release zip was not obtained (the npm size is given instead).
- Trace Compass support for Chrome Trace Event JSON was not confirmed; only the incubator's OpenTracing, ftrace, perf and similar plug-ins were seen.
- The GitHub page for Catapult also shows an "archived Dec 3, 2019" banner date, which conflicts with mirror commits up to Nov 2025. Treat the archive date as unknown.
- The FlameGraph repository's licence was read only for `flamegraph.pl`; other scripts may differ.

## Maintained or archived, December 2026

### Takeaway
Theia trace extension, Spall (web), Orbit and Catapult's GitHub mirror are archived. FlameScope and the Perl FlameGraph are dormant but not archived.

### Cited Findings
- **Active** (commit within about two months of 25 Dec 2026): [Perfetto](https://github.com/google/perfetto/commits), [Firefox Profiler](https://github.com/firefox-devtools/profiler/commits), [Tracy](https://github.com/wolfpld/tracy/commits), [Trace Compass](https://github.com/eclipse-tracecompass/org.eclipse.tracecompass/commits), [VS Code trace extension](https://github.com/eclipse-cdt-cloud/vscode-trace-extension/commits), [Hotspot](https://github.com/KDAB/hotspot/commits), [inferno](https://github.com/jonhoo/inferno/commits), [VizTracer](https://github.com/gaogaotiantian/viztracer/commits), [samply](https://github.com/mstange/samply/commits), [Surfer](https://gitlab.com/surfer-project/surfer)
- **Slow** (last commit 2 to 14 months ago, not archived): [Zephelin Trace Viewer](https://github.com/antmicro/zephelin-trace-viewer/commits) (Oct 2026), [speedscope](https://github.com/jlfwong/speedscope/commits), [d3-flame-graph](https://github.com/spiermar/d3-flame-graph/commits) and [magic-trace](https://github.com/janestreet/magic-trace/commits) (May 2026), [TSP specification](https://github.com/eclipse-cdt-cloud/trace-server-protocol/commits) (Oct 2025)
- **Dormant**, not archived: [FlameGraph](https://github.com/brendangregg/FlameGraph/commits) (Oct 2024), [FlameScope](https://github.com/Netflix/flamescope/commits) (Apr 2022)
- **Archived**: [Theia trace extension](https://github.com/eclipse-cdt-cloud/theia-trace-extension) (Dec 2026), [Spall web](https://github.com/colrdavidson/spall-web) (13 Jan 2026), [Orbit](https://github.com/google/orbit) (31 Jan 2025), [Catapult GitHub mirror](https://github.com/catapult-project/catapult) (upstream still active)

### Inferences
- speedscope's slower pace is a small risk: it is a finished static app under MIT that can be vendored.

### Gaps
- Activity was judged by the last commit on the default branch only, not by issue response or number of maintainers.
