# Codebase maps, size maps and runtime overlays for C/C++ firmware

State: 25 December 2026. "Last commit" and "release" dates were read from each repository's public Atom feeds (`/commits.atom`, `/releases.atom`), licences from the LICENSE file, README or source headers. No tool was installed or run: fit judgements come from documentation, not tests.

## 1. Code maps and software cities

### Takeaway
CodeCharta is the strongest active map tool: BSD-3, local, reads C/C++, git history, LCOV coverage and arbitrary CSV, and renders a 3D treemap. For a browser app, the practical embeds are layout/rendering libraries (elkjs, Cytoscape.js, Sigma.js, viz-js) fed with one's own graph. Sourcetrail is alive only as forks and is a desktop app.

### Cited Findings

**Map tools**

| Tool | Licence | Activity | Input | Web / offline | Firmware fit |
|---|---|---|---|---|---|
| CodeCharta | [BSD-3-Clause](https://github.com/MaibornWolff/codecharta) | [Visualization 2.12.0, 2026-12-18](https://github.com/MaibornWolff/codecharta/releases) | [C and C++ among parsed languages; git/SVN log; Sonar, coverage, Tokei, Code Maat, CSV](https://github.com/MaibornWolff/codecharta#what-codecharta-can-read) | Browser app, Docker, desktop; [all analysis and visualization local, no telemetry](https://github.com/MaibornWolff/codecharta#your-data-stays-local) | No ELF importer listed; use CSV |
| Sourcetrail (original) | [GPL-3.0](https://github.com/CoatiSoftware/Sourcetrail) | [Archived; last release 2021.4.19](https://github.com/CoatiSoftware/Sourcetrail/releases) | Source | Desktop | Superseded by forks |
| Sourcetrail, petermost fork | [GPL-3.0](https://github.com/petermost/Sourcetrail) | [2026.12, 2026-12-20](https://github.com/petermost/Sourcetrail/releases) | C/C++ via [Clang/LLVM 22.1.2; SQLite3](https://github.com/petermost/Sourcetrail) | Desktop (Linux/Windows packages) | Source only. Maintainer has less time but is [committed to keeping it up to date and buildable](https://github.com/petermost/Sourcetrail) |
| Sourcetrail, OpenSourceSourceTrail fork | [GPL-3.0](https://github.com/OpenSourceSourceTrail/Sourcetrail) | [3.0.0 on 2026-09-05](https://github.com/OpenSourceSourceTrail/Sourcetrail/releases), repository now [archived](https://github.com/OpenSourceSourceTrail/Sourcetrail) | Source | Desktop | Avoid: archived |
| NumbatUI (Quarkslab fork) | [GPL-3.0](https://github.com/quarkslab/NumbatUI) | [commit 2026-10-23](https://github.com/quarkslab/NumbatUI/commits) | [Any graph written with the Numbat Python API](https://github.com/quarkslab/NumbatUI) | Desktop; self-described [unstable](https://github.com/quarkslab/NumbatUI) | A custom ELF/runtime graph could be written to it; adds custom node/edge colours and tooltips |
| CodeCompass (Ericsson) | [GPL-3.0](https://github.com/Ericsson/CodeCompass/blob/master/LICENSE.txt) | [commit 2026-11-11](https://github.com/Ericsson/CodeCompass/commits) | [Deep parsing for C, C++](https://github.com/Ericsson/CodeCompass); [SQLite (trial/small projects) or PostgreSQL](https://github.com/Ericsson/CodeCompass/blob/master/doc/usage.md) | [Web UI with call-path, inheritance and "CodeBites" diagrams](https://github.com/Ericsson/CodeCompass) | Good source match, heavy server |
| Emerge | [MIT](https://github.com/glato/emerge/blob/master/LICENSE) | [release 2024-07-13](https://github.com/glato/emerge/releases); [commit 2026-08-07](https://github.com/glato/emerge/commits) | [C/C++ file scan; entity (class) extraction list omits C/C++](https://github.com/glato/emerge) | [Generates an HTML/D3 force-graph app; Louvain cluster colours; heatmap by SLOC/fan-out or git churn](https://github.com/glato/emerge) | File-level only for C/C++ |
| ExplorViz | Not verified | [commit 2026-12-23](https://github.com/ExplorViz/frontend/commits) | Runtime traces of software, city metaphor ([ICPC 2015 study](https://oceanrep.geomar.de/28324)) | Web | Design reference for runtime city |
| Gource | [GPL-3.0](https://github.com/acaudwell/Gource/blob/master/COPYING) | [0.56, 2026-03-06](https://github.com/acaudwell/Gource/releases) | VCS logs or [pipe-delimited custom log: timestamp, user, A/M/D, path, optional hex colour](https://github.com/acaudwell/Gource/wiki/Custom-Log-Format) | [OpenGL desktop, needs a 3D card](https://github.com/acaudwell/Gource) | Animation of history, not a map to work in |
| code-maat | [GPL-3.0](https://github.com/adamtornhill/code-maat) | [release 2023-02-20](https://github.com/adamtornhill/code-maat/releases); [commit 2025-07-03](https://github.com/adamtornhill/code-maat/commits) | [git, svn, hg, p4, tfs logs](https://github.com/adamtornhill/code-maat) | [CLI jar, CSV out](https://github.com/adamtornhill/code-maat) | Language-independent |
| repo-visualizer (GitHub OCTO) | [MIT](https://github.com/githubocto/repo-visualizer/blob/main/LICENSE) | [last commit 2023-04-18](https://github.com/githubocto/repo-visualizer/commits) | Repository files | [GitHub Action producing an SVG](https://github.com/githubocto/repo-visualizer) | Dormant; idea only |

- CodeCharta's own analyses beyond size: temporal-coupling edges ([files that change together without an import](https://github.com/MaibornWolff/codecharta)), dependency graph stacked by folder level with cycles and upward dependencies, domain-word map, and a two-version delta where growth is green and shrinkage red — [README](https://github.com/MaibornWolff/codecharta).
- CodeCharta's CSV importer takes any CSV with a header: one column is the path, numeric columns become metrics — [CSV importer docs](https://codecharta.com/docs/importer/csv).
- The CodeCharta analysis CLI needs Node >= 22.19 and Java 22 or newer — [Quickstart](https://github.com/MaibornWolff/codecharta#quickstart).
- code-maat analyses include abs-churn, age, coupling, entity-ownership, main-dev and communication — [README](https://github.com/adamtornhill/code-maat). Its default minimum coupling is 30 % and default maximum changeset size 30 — [README](https://github.com/adamtornhill/code-maat).

**Call graph and index producers**

| Tool | Licence | Activity | What it yields | Limits |
|---|---|---|---|---|
| GCC `-fcallgraph-info[=su,da]` | Compiler option | Current GCC docs | [Per-object call graph in VCG format; `su` adds stack usage, `da` dynamic allocations](https://gcc.gnu.org/onlinedocs/gcc/Developer-Options.html) | [With `-flto` nothing is written next to the object; files appear at LTO link time](https://gcc.gnu.org/onlinedocs/gcc/Developer-Options.html) |
| Egypt | Not verified | [1.11 is the latest](https://www.gson.org/egypt/) | [Perl script: GCC RTL dump (`-fdump-rtl-expand`) to Graphviz DOT; callers/callees filters, cluster by file, "summarize-callers n"](https://www.gson.org/egypt/egypt.html) | [No indirect or virtual calls; inlined functions may merge into callers; address-taken shown dotted](https://www.gson.org/egypt/egypt.html) |
| GNU cflow | Not verified | [latest archive dated 2025-07-30](https://ftp.gnu.org/gnu/cflow/) | C call flow | See Gaps |
| clangd | LLVM project | [LLVM 12 added call hierarchy](https://releases.llvm.org/12.0.0/tools/clang/tools/extra/docs/ReleaseNotes.html); [LLVM 20 added outgoing calls](https://releases.llvm.org/20.1.0/tools/clang/tools/extra/docs/ReleaseNotes.html) | Callers/callees over LSP, [project-wide background index](https://clangd.llvm.org/design/indexing) | Query protocol, no drawing |
| Doxygen | [GPL-2.0](https://github.com/doxygen/doxygen/blob/master/LICENSE) | [1.18.0, 2026-08-13](https://github.com/doxygen/doxygen/releases) | [CALL_GRAPH / CALLER_GRAPH per function, off by default, need Graphviz; INTERACTIVE_SVG for zoom and pan](https://www.doxygen.nl/manual/config.html); [include and directory dependency graphs](https://www.doxygen.nl/manual/diagrams.html) | [Call graphs significantly lengthen the run](https://www.doxygen.nl/manual/config.html) |
| scip-clang | [Apache-2.0](https://github.com/sourcegraph/scip-clang/blob/main/LICENSE) | [0.4.3, 2026-11-24](https://github.com/sourcegraph/scip-clang/releases) | [Precise C/C++ index based on Clang 21; status beta](https://github.com/sourcegraph/scip-clang) | Index only |
| Kythe | [Apache-2.0](https://github.com/kythe/kythe/blob/master/LICENSE) | [0.0.76, 2026-07-16](https://github.com/kythe/kythe/releases) | [C++ indexer, cmake extractor, sample cross-reference service](https://kythe.io/) | An ecosystem for building tools, not a viewer |
| Joern | [Apache-2.0](https://github.com/joernio/joern/blob/master/LICENSE) | [4.0.718, 2026-12-23](https://github.com/joernio/joern/releases) | [Analyses source, bytecode and binary](https://github.com/joernio/joern) | Security-analysis platform, heavy |

**Newer tools**

- code_tograph (MIT, [v0.3.5 on 2026-12-23](https://github.com/Gavin-Dementia/code_tograph/releases)): libclang over `compile_commands.json`; writes an interactive HTML viewer. Ideas worth copying: calls numbered in execution order, callers left / callees right, folder-to-folder call counts with cycle marks, changed and moved functions since a git ref — [README](https://github.com/Gavin-Dementia/code_tograph).
- CoGraph (MIT, [commit 2026-12-01](https://github.com/thraenbe/cograph/commits)): VS Code extension for C/C++ and others via tree-sitter. By default draws only same-file calls to avoid a "hairball", gives each open folder its own frame, collapses library calls into clusters, and saves node positions — [README](https://github.com/thraenbe/cograph).

**Browser layout and rendering libraries**

| Library | Licence | Release | Role |
|---|---|---|---|
| elkjs | [EPL-2.0](https://github.com/kieler/elkjs/blob/master/LICENSE.md) | [0.12.2, 2026-11-25](https://github.com/kieler/elkjs/releases) | [Layout only; "layered" algorithm; Web Worker support; generated from ELK's Java code](https://github.com/kieler/elkjs) |
| dagre | [MIT-style text](https://github.com/dagrejs/dagre/blob/master/LICENSE) | [3.1.5, 2026-12-11](https://github.com/dagrejs/dagre/releases) | Directed graph layout |
| viz-js | [MIT](https://github.com/mdaines/viz-js/blob/v3/LICENSE) | [3.32.0, 2026-12-09](https://github.com/mdaines/viz-js/releases) | [WebAssembly build of Graphviz: DOT to SVG in the browser](https://github.com/mdaines/viz-js) |
| Graphviz | [EPL](https://graphviz.org/license/) | [16.1.3, 2026-12-06](https://gitlab.com/graphviz/graphviz/-/releases) | Native layout engine |
| Cytoscape.js | [MIT](https://github.com/cytoscape/cytoscape.js) | [3.35.1, 2026-12-09](https://github.com/cytoscape/cytoscape.js/releases) | Interactive graph component |
| Sigma.js | [MIT-style text](https://github.com/jacomyal/sigma.js/blob/main/LICENSE.txt) | [4.1.4, 2026-12-22](https://github.com/jacomyal/sigma.js/releases) | [WebGL; claims hundreds of thousands of nodes and edges](https://www.sigmajs.org/) |
| d3-hierarchy | [ISC-style text](https://github.com/d3/d3-hierarchy/blob/main/LICENSE) | [3.1.3, 2026-11-03](https://github.com/d3/d3-hierarchy/releases) | Treemap, icicle (partition), circle pack layouts |
| 3d-force-graph | [MIT](https://github.com/vasturiano/3d-force-graph/blob/master/LICENSE) | [1.81.9, 2026-12-24](https://github.com/vasturiano/3d-force-graph/releases) | [ThreeJS/WebGL 3D graph](https://github.com/vasturiano/3d-force-graph) |

### Inferences
- An app that already has functions, sizes and call edges needs a layout library more than another analyser. elkjs layered layout suits a focused neighbourhood; Sigma suits whole-program overviews.
- GPL tools (code-maat, CodeCompass, Sourcetrail) are simplest to run as separate processes and read their output; whether bundling is acceptable depends on the host app's licence, which was not assessed.
- Change coupling and churn are simple enough to compute directly from `git log`; code-maat's thresholds are a sensible starting point.

### Gaps
- Licences of ExplorViz and Egypt, and cflow's licence, version and output formats, were not confirmed; their pages did not return the text.
- The original CodeCity repository was not found at the address tried, so its status is unknown. CodeSee was not researched.
- Whether the CodeCharta viewer can be embedded with a preloaded map in another local page was not checked.

## 2. Binary size maps and stack tools for firmware

### Takeaway
puncover is the closest existing tool (ELF in, local web app out, code + static RAM + stack). Bloaty gives the best scriptable size data, elf-size-analyze the easiest JSON tree by source path.

### Cited Findings

| Tool | Licence | Activity | Input | Output / web |
|---|---|---|---|---|
| Bloaty | [Apache-2.0](https://github.com/google/bloaty/blob/main/LICENSE) | [last release v1.1, 2020-05-24](https://github.com/google/bloaty/releases), but [commit 2026-12-18](https://github.com/google/bloaty/commits) | [ELF, DWARF, Mach-O; PE and WebAssembly experimental](https://github.com/google/bloaty) | [CLI, CSV; by section, symbol, compile unit, inlines; separate debug file; vm vs file domain](https://github.com/google/bloaty/blob/main/doc/using.md) |
| puncover | [MIT](https://github.com/HBehrens/puncover/blob/master/LICENSE.txt) | [0.8.0, 2026-04-26](https://github.com/HBehrens/puncover/releases) | [ELF; `.su` files through `--build_dir`](https://github.com/HBehrens/puncover) | [Local web server; disassembly and call-stack analysis per directory, file, function; non-interactive JSON report](https://github.com/HBehrens/puncover) |
| Zephyr ram_report / rom_report | [Apache-2.0](https://github.com/zephyrproject-rtos/zephyr/blob/main/LICENSE) | [Zephyr 4.4.3, 2026-12-17](https://github.com/zephyrproject-rtos/zephyr/releases) | ELF + DWARF via [pyelftools](https://github.com/zephyrproject-rtos/zephyr/blob/main/scripts/footprint/size_report) | [Text tree; ram_plot / rom_plot open a sunburst](https://docs.zephyrproject.org/latest/develop/optimizations/tools.html); [plot script reads the JSON and needs plotly](https://github.com/zephyrproject-rtos/zephyr/blob/main/scripts/footprint/plot.py) |
| elf-size-analyze | [Apache-2.0](https://github.com/jedrzejboczar/elf-size-analyze/blob/master/LICENSE) | [0.3.1, 2025-12-13; commit 2026-07-29](https://github.com/jedrzejboczar/elf-size-analyze) | [ELF through readelf, nm, c++filt; needs `-g` for paths](https://github.com/jedrzejboczar/elf-size-analyze) | [ASCII tree, JSON, HTML table, Plotly treemap and sunburst](https://github.com/jedrzejboczar/elf-size-analyze) |
| ELF Dissector (KDE) | [LGPL-2.0-or-later header](https://github.com/KDE/elf-dissector/blob/master/src/ui/main.cpp) | [commit 2026-12-08](https://github.com/KDE/elf-dissector/commits) | ELF, DWARF | [Desktop: size treemap, relocation heatmap, type layouts, dependency viewer; disassembler covers x86 and AArch64](https://github.com/KDE/elf-dissector) |
| Nesiac | [MIT](https://github.com/Eekle/Nesiac/blob/main/LICENSE) | [commit 2025-01-07](https://github.com/Eekle/Nesiac/commits) | [ELF plus GCC-style map (memory regions)](https://github.com/Eekle/Nesiac) | Terminal viewer |
| linkermapviz | [MIT-style text](https://github.com/PromyLOPh/linkermapviz/blob/master/COPYING) | [last commit 2023-04-19](https://github.com/PromyLOPh/linkermapviz/commits) | GNU ld map | Treemap; dormant |
| otm | [GPL-3.0](https://github.com/LudwigKnuepfer/otm/blob/master/LICENSE) | [last commit 2015-10-17](https://github.com/LudwigKnuepfer/otm/commits) | ELF | Treemap; abandoned |
| WorstCaseStack | [BSD-style text](https://github.com/PeterMcKinnis/WorstCaseStack/blob/master/LICENSE.txt) | [commit 2025-10-14](https://github.com/PeterMcKinnis/WorstCaseStack/commits) | [`.o`, `.su`, RTL dfinish dump; `.msu` for hand-supplied values](https://github.com/PeterMcKinnis/WorstCaseStack) | CLI; [C sources only; library and assembly calls become unbounded; inline assembly on the stack gives undetected errors](https://github.com/PeterMcKinnis/WorstCaseStack) |

- `-fstack-usage` writes one `.su` file per unit with function and location, bytes, and a qualifier: static, dynamic, bounded — [GCC docs](https://gcc.gnu.org/onlinedocs/gcc/Developer-Options.html).
- Zephyr's puncover target takes both `CONFIG_STACK_USAGE` and `CONFIG_CALLGRAPH_INFO`, and can fail-check named functions against a maximum stack size in a non-interactive JSON report — [Zephyr docs](https://docs.zephyrproject.org/latest/develop/optimizations/tools.html).

### Inferences
- `-fcallgraph-info=su` gives static call edges and stack bytes in one build step, which is the cheapest new data source for a map that already has size and execution counts.
- Showing static worst-case stack next to a measured high-water mark would be a natural firmware-specific overlay; no reviewed tool's documentation described this.
- Bloaty's old release tag means building from source or using a distribution package.

### Gaps
- Bloaty's support for each embedded architecture, and its accuracy on `-flto` firmware, were not tested.
- One forum report says Zephyr's ram_report total exceeds the linker's figure ([Nordic DevZone](https://devzone.nordicsemi.com/f/nordic-q-a/107594/ram_report-results-seem-to-be-inaccurate/465540)); seen in a search summary only.

## 3. Runtime data on a map or call graph

### Takeaway
gprof2dot and KCachegrind are the established runtime-on-call-graph tools. Exporting the callgrind format, gprof2dot JSON and LCOV would open the app's data to all of them. No reviewed tool was found that overlays emulated-firmware execution on a code map.

### Cited Findings
- **gprof2dot** — [LGPL-3.0](https://github.com/jrfonseca/gprof2dot/blob/main/LICENSE.txt), [release 2026.12.05](https://github.com/jrfonseca/gprof2dot/releases). Single Python script producing DOT. Reads axe, bpftrace, callgrind, collapse, dtrace, json, perf, prof, pstats, sleepy; colours nodes by heat, optionally by self time; compares two graphs — [README](https://github.com/jrfonseca/gprof2dot). The author says he has little or no time for it — [README](https://github.com/jrfonseca/gprof2dot).
- gprof2dot's JSON input is small: `version`, `costs`, `functions` (name, module, process) and `events` (callchain as function indexes, callee to caller, plus costs) — [schema.json](https://github.com/jrfonseca/gprof2dot/blob/main/schema.json).
- **KCachegrind / QCachegrind** — [GPL-2.0-only header](https://github.com/KDE/kcachegrind/blob/master/kcachegrind/main.cpp), [v26.12.0, 2026-12-10](https://github.com/KDE/kcachegrind/releases). Qt desktop. Function list grouped by ELF object, source file or symbol namespace; caller/callee treemap; call graph around the selected function; source and assembly annotation; arbitrary event types — [README](https://github.com/KDE/kcachegrind).
- **Callgrind format** is plain text: cost lines hold positions followed by event counters; `fl=`/`fn=` set context; `calls=` lines record call count and target — [Valgrind format spec](https://valgrind.org/docs/manual/cl-format.html).
- **CodeCharta coverage import** accepts LCOV, JaCoCo, Cobertura, PHPUnit and Clover, and yields file-level percentages (line, branch, statement, method...) — [CoverageImporter README](https://github.com/MaibornWolff/codecharta/blob/main/analysis/analysers/importers/CoverageImporter/README.md).
- **gcovr** ([BSD-3-Clause](https://github.com/gcovr/gcovr/blob/main/LICENSE.txt), [8.9, 2026-12-01](https://github.com/gcovr/gcovr/releases)) and **LCOV** ([GPL-2.0](https://github.com/linux-test-project/lcov/blob/master/COPYING), [2.6, 2026-10-03](https://github.com/linux-test-project/lcov/releases)) are active gcov report generators.
- Coverage-coloured treemaps do exist in commercial tools (size = lines, colour = coverage), for example [NDepend](https://ndepend.com/docs/treemap-visualization-of-code-metrics) and [SciTools Understand](https://docs.scitools.com/help/metrics/test-coverage.html). Not open source; listed as design precedent, from search summaries.

### Inferences
- CodeCharta's coverage importer drops counts and function detail (percentages per file). Execution counts should go through its CSV importer instead.
- Execution counts per line map directly to callgrind cost lines, so an export is likely small work. Inclusive cost needs real caller/callee call counts, not only a static graph.
- KCachegrind's pair of views (callee treemap plus call graph around the selection) is the best pattern to copy for a function detail panel.
- A static edge never taken at run time versus a taken edge (including function-pointer calls that Egypt cannot see) is information a trace-based app can show and the static tools here cannot.

### Gaps
- No systematic search was made for web-based callgrind viewers.

## 4. Evidence on which visualisations help comprehension

### Takeaway
Controlled studies favour city maps and trace views over a plain IDE, and focused call-graph navigation shows promise. But samples are small, baselines weak, mostly Java or student participants, and none covers C firmware. 3D itself has no demonstrated benefit over 2D. Treemaps are weak for showing hierarchy; icicle plots do better.

### Cited Findings
- **City vs Eclipse + Excel**: 24.26 % higher correctness and 12.01 % less time overall — [Wettel, Lanza, Robbes, USI report 2010/05](https://www.inf.usi.ch/faculty/lanza/PUBS/M/Wett2010a.pdf). In one task (finding the class with most methods, medium system) Excel was slightly better — [same report](https://www.inf.usi.ch/faculty/lanza/PUBS/M/Wett2010a.pdf).
- **City on screen and in VR vs Eclipse**: both improved correctness significantly; VR was faster than on-screen — [Romano et al. 2019](https://www.inf.usi.ch/faculty/lanza/PUBS/J/Roma2019a.pdf).
- **2D vs 2.5D vs VR city (EvoStreets), 34 participants**: no support for 3D giving more correct answers on edge-related tasks, nor for 2D being faster, nor for a 2.5D/VR difference — [Steinbeck, Koschke, Rüdel](https://see.uni-bremen.de/wp-content/uploads/2021/03/Comparing-the-EvoStreets-Visualization-Technique.pdf).
- **3D usability problems** named in the literature: navigation, selection, occlusion, text readability — [Merino et al. 2018](https://scg.unibe.ch/download/merino/Meri18c.pdf).
- **Treemap vs icicle vs sundown, 12 participants**: treemap slower on basic navigation, slower and less accurate on hierarchy understanding, least preferred; icicle slightly preferred. Data were randomised quantities, not code — [Woodburn, Yang, Marriott](https://arxiv.org/pdf/1908.01277).
- **Call-graph neighbourhood (Stacksplorer), 16 participants (14 students, 2 professionals)**: callers left, callees right of the editor. The abstract reports three of four tasks faster with higher success, but in the results the success difference was significant only for task 1 and the authors call it not conclusive for their success hypothesis; time gains were significant for task 1 and subtask 2.2 — [Karrer et al. 2011](https://almeida.informatik.rwth-aachen.de/publications/karrer2011b.pdf).
- **Execution-trace visualisation (Extravis + Eclipse vs Eclipse)**: 22 % less time, 43 % more correctness — [Cornelissen, Zaidman, van Deursen](https://azaidman.github.io/publications/cornelissenTSE2010.pdf).
- **ExplorViz (city) vs Extravis (circular bundling + sequence view)**: correctness up 39 % and 61 % on the two systems; 28 % less time on the larger system, similar time on the smaller — [Fittkau et al. ICPC 2015](https://oceanrep.geomar.de/28324) (figures from a search summary of the abstract; the PDF did not download).
- **Free code canvas vs tabs, 20 developers**: no significant effect on comprehension performance — [Bouraffa et al. 2023](https://arxiv.org/pdf/2304.09301).
- **State of the evidence**: of 181 full SOFTVIS/VISSOFT papers, 62 % of approaches had no evaluation per the authors' [project page](https://scg.unibe.ch/research/softvis-eval); the journal version reportedly counts approaches with no or only weak evaluation ([Merino et al. 2018](https://boris.unibe.ch/126936), search summary).

### Inferences
- Dynamic data has the best-supported benefit in this set, which supports keeping execution data central.
- A 2D treemap for overview plus an icicle or tree for structure and a small callers/callees view for navigation is better supported than a 3D city or a whole-program node-link graph.
- Percentages from different studies are not comparable: tasks, systems and baselines differ.

### Gaps
- No controlled study was found that compares treemap, city and call graph directly, or that uses C/C++ firmware or an execution heat map on a treemap.
- A graph-visualisation study with 20 students (Cárdenas and Aponte; reported +21.45 % correctness, no time gain) was seen only in a [search summary](https://repositorioslatinoamericanos.uchile.cl/handle/2250/8823965).

## 5. What to embed, feed or copy (inference, for the report writer)

### Takeaway
Feed existing viewers through three small exports, embed one layout library, and copy a handful of proven views.

### Cited Findings
- All underlying facts are cited in sections 1 to 4.

### Inferences
- **Embed**: elkjs (layered call neighbourhood, EPL-2.0) or viz-js (DOT to SVG, MIT); d3-hierarchy for an icicle alternative to the treemap; Sigma.js only if a whole-program graph is wanted.
- **Feed (exports)**: callgrind format for KCachegrind and gprof2dot; CSV for CodeCharta; LCOV for coverage tools.
- **Ingest**: `-fcallgraph-info=su` / `.su` files for static edges and stack; `git log` for churn and change coupling.
- **Copy**: callers-left / callees-right (Stacksplorer, code_tograph); folder-to-folder call counts with cycle marks (code_tograph); layered folder dependencies with upward edges flagged and two-version delta colours (CodeCharta); many-caller utilities collapsed into one count node (Egypt `--summarize-callers`); same-file edges by default and remembered positions (CoGraph).
- **Avoid as a main view**: 3D city, whole-program force graph.

### Gaps
- None of these integrations was prototyped; effort is unestimated.
