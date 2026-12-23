# GUI layout of professional automated-test, HIL and lab-bench software

Reading note on evidence quality. Three grades of evidence are used below and marked on each line:
- **[page]** = the cited page was fetched and read.
- **[snippet]** = the fact comes from a search-result extract of the cited page; the page itself could not be fetched (NI's docs portal `ni.com/docs` returns only site navigation to automated fetches, the GNU Radio wiki returns 403, two Qoitech pages return 404).
- **[old]** = source is a forum post, a course tutorial or a 2017-era guide; verify against the current version.

Vendor screenshots could not be read (images only), so pixel-level facts (exact colours, font sizes, exact dock side) are missing for most commercial tools. Where a position is not in the text of a source it is listed under Gaps, not guessed.

## What screen regions do most of these share, and what is the single most prominent element on a run screen?

### Takeaway
Almost every tool uses the same five regions: a top bar holding the run/stop control, a left list or tree (steps, project files, devices, recordings), a large centre area (step list, plot or canvas), a right-hand settings/properties area, and a bottom log/output strip. The most prominent element depends on the user: for an operator it is one start button plus one result indicator; for an engineer it is the step list (test executives) or the waveform (power analyzers); in data-logging/HIL tools it is the screen of live graphs.

### Cited Findings

#### Test executives (sequence = list of steps)

**NI TestStand** (test executive: runs sequences of test steps against a unit under test, logs results, creates reports; ships a Sequence Editor and example operator interfaces).
- Ships two example UIs in several languages: a *full-featured* UI that "displays more information, includes a menu bar, and provides debugging capabilities", and a *simple* UI that "has a minimal display, does not include a menu bar" and is meant for operators on deployed stations. [page] — [NI, TestStand User Interface Development Best Practices](https://ni.com/en/support/documentation/supplemental/08/teststand-user-interface-development-best-practices.html)
- The simple LabVIEW UI is built from: a Sequence File combo box (shows the most recently opened file), an Execution View control (displays the current execution), and buttons Login/Logout, Terminate All, Exit. [page] — [NI, Working with the TestStand Simple User Interface – LabVIEW](https://www.ni.com/en/support/documentation/supplemental/14/working-with-the-teststand-simple-user-interface---labview.html)
- "Test UUTs" and "Single Pass" are not fixed buttons; they are *execution entry points* defined by the process model, and the UI just shows a button for each. [snippet, forum] — [NI forum, SequenceFileViewMgr missing Test UUTs](https://decibel.ni.com/t5/NI-TestStand/TestStand-UI-SequenceFileViewMgr-missing-quot-Test-UUTs-quot-and/m-p/3918236)
- Sequence Editor panes (all dockable, restorable with "Reset UI Configuration"): **Steps pane** (step lists for the Setup, Main and Cleanup groups), **Step Settings pane** (module and settings of the selected step; view configurations Default / Requirements / Large), **Sequences pane** (sequences in the file), **Variables pane** (locals, parameters, file globals, station globals), **Insertion Palette** (a Step Types list and a Templates list; steps, variables and sequences can be dragged onto Templates for reuse), **Output pane** (output messages). [snippet] — [NI, Steps Pane](https://www.ni.com/docs/es-PE/bundle/teststand-api-reference/page/tsref/steps-pane-sequence-file-window.html); [NI, Insertion Palette Pane](https://www.ni.com/docs/ar-MA/bundle/teststand-api-reference/page/tsref/insertion-palette-pane.html); [NI, View menu](https://www.ni.com/docs/ar-SA/bundle/teststand-api-reference/page/tsref/view-menu.html)
- Visible "Execution View and Report View" controls are connected to manager controls and update automatically; the Execution View "shows the current execution status". [page] — [NI, UI Development Best Practices](https://ni.com/en/support/documentation/supplemental/08/teststand-user-interface-development-best-practices.html)

**Keysight PathWave Test Automation / OpenTAP Editor** (test sequencer on the open-source OpenTAP engine; test plan = tree of steps; instruments, DUTs and result listeners are "resources").
- Keysight's own annotated screenshot names five regions: **Test Plan Control** ("Add, remove, run and stop the test plan"), **Test Step Panel** ("View the sequence of test steps that comprise the test plan"), **Step Settings Panel** ("Configure the selected step"), **Log Panel** ("View messages related to test plan execution"), **Resource Bar** ("Configure Instruments, DUTs and Result Listeners"). [page, PDF text] — [Keysight, Using the OpenTAP SDK quick start (9018-07609)](https://www.keysight.com/ch/de/assets/9018-07609/quick-start-guides/9018-07609.pdf.html)
- Same list in the OpenTAP docs: Test Plan panel, Step Settings panel, Log panel, Menu bar, Resource bar; panels are dockable and custom panels can be added. [snippet] — [OpenTAP, Overview](https://doc.opentap.io/Developer%20Guide/What%20is%20OpenTAP/Readme.html)
- Log panel classifies messages as Error, Warning, Information, Debug. [snippet] — [OpenTAP, Overview](https://doc.opentap.io/Developer%20Guide/What%20is%20OpenTAP/Readme.html)
- OpenTAP states what any editor must offer: edit test plans, give an overview of steps, run plans, show which steps passed or failed, display log output during a run, output data for a results viewer. A terminal UI (`tap tui`) exists beside the GUI (`tap editor`). [page] — [OpenTAP, Editors](https://doc.opentap.io/User%20Guide/Editors/Readme.html)

**OpenHTF web GUI** (Google's open-source Python hardware-test framework; a test is a list of *phases* with *measurements*; a "station" is a test name).
- OpenHTF writes a breadcrumb file per running test in a `--rundir` directory "so the web frontend can display a consolidated list of known tests as a list of stations". [page] — [google/openhtf README](https://github.com/google/openhtf)
- The spintop-openhtf fork documents the web page as numbered sections: (1) Operator Input – prompts and forms; (2) Okay button to continue; (3) test state and a running timer; (4) phase display – current phase, and in longer plans the completed and upcoming phases; (5) test logs; plus a **History panel on the right** showing the five most recent results with an *Expand* button for the full list; selecting a past test loads its phases and logs. The page opens automatically in the default browser when the test script runs. [page] — [spintop-openhtf, Web Interface Tutorial](https://spintop-openhtf.readthedocs.io/en/latest/docs/web-app/ref.html)

**Vector CANoe test units / vTESTstudio** (vTESTstudio = authoring tool for test sequences; CANoe executes them as "test units" inside a "test configuration").
- A test unit is run from CANoe via Test | Test Setup | Test Configurations: add a test configuration, then add test units to it. [snippet] — [Vector application note copy, Testing with CANoe](https://es.scribd.com/document/239821246/An-IND-1-002-Testing-With-CANoe)
- Parallel test threads are shown in the *Test Trace Window* and in the timeline of the *Test Report Viewer*; reports can be viewed during a run (refresh by user action) and exported to PDF. [snippet] — [CANoe/CANalyzer New Features](https://manuals.plus/m/756351c31db4d2252517a0cc9608fb25f13c35332dfd02e1741a956377ed0ae9)

#### HIL / data-logging workbenches (project tree + screens of live widgets)

**NI VeriStand** (HIL test software: deploys a "system definition" of models, hardware channels and mappings to a real-time target; "screens" hold controls and indicators).
- A **Project Files pane** opens, creates and organises all project files including the system definition (.nivssdf); a **Configuration pane** edits aspects of the current item. [snippet] — [NI, Viewing, Creating, and Interacting with Screens](https://ni.com/docs/en-US/bundle/veristand/page/screens.html)
- A **System Definition palette** lists targets and channels; dragging a channel onto a screen creates a control or indicator bound to it. [snippet] — [NI, Adding and Configuring Components of a Screen](https://www.ni.com/docs/en-US/bundle/veristand/page/adding-ctrls.html)
- The system definition itself is edited in *System Explorer*, with the configuration tree on the left. [snippet] — [NI, System Explorer Window](https://www.ni.com/docs/cs-CZ/bundle/veristand-system-explorer-docs/page/topics/system-explorer-window.html)
- A project file defines which screen and system definition files run and which services start on deploy. [snippet] — [NI, VeriStand host](https://www.ni.com/docs/en-US/bundle/veristand/page/host.html)

**NI FlexLogger** (no-code data-acquisition logging for DAQ hardware).
- Left **Navigation pane** with two tabs: *Project Files* (the documents) and *Data* (logged files of past runs). Documents: Channel Specification (.flxio, hardware I/O), Logging Specification (.flxcfg, file name/location/triggers), Test Specification (.flxtest, automation), Screen (.flxscr, live displays). [snippet] — [NI, Navigating FlexLogger](https://ni.com/docs/en-US/bundle/flexlogger/page/interface.html)
- A test is started with **RUN** on the toolbar, which starts the test and logging. [snippet] — [NI, Running a Test in FlexLogger](https://www.ni.com/docs/en-US/bundle/flexlogger/page/running-a-test.html); a community example places the Run button "on the middle top portion of the window" [old] — [NI forum, FlexLogger Mixed Measurement Template](https://forums.ni.com/t5/Example-Code/FlexLogger-Mixed-Measurement-Template/ta-p/4170481)
- The Screen document carries custom graphs, alarms and gauges for watching key measurements during a run. [snippet] — [NI, Running a Test in FlexLogger white paper](https://www.ni.com/en-ca/innovations/white-papers/18/running-a-test-in-flexlogger-.html)

**dSPACE ControlDesk** (experiment and instrumentation software for dSPACE HIL/RCP hardware).
- Workflow on the ribbon's Home panel: **Go Online**, then **Start Measuring** (starts the plotters); Go Offline disengages. [snippet] — [HBM tech note, ControlDesk integration](https://www.Hbm.com/fileadmin/mediapool/files/technical-articles-technotes-white-papers/2020/TECH-NOTE_HBM_QuantumX_SomatXR_ControlDesk-integration_xCP-on-Ethernet.pdf)
- dSPACE keeps an FAQ titled "Why is the 'Start Measuring' button not active?". [snippet, title only] — [dSPACE FAQ 050](https://www.dspace.com/en/inc/home/support/kb/faqs/faq050.cfm)
- Older versions: a Navigator with tabs Experiment / Instrumentation / Platform, a bottom Tool Window with Log Viewer and one Variable Manager tab per loaded variable file, an Instrument Selector from which instruments are dragged onto *layouts* (.lay), and two modes – *Edit mode* to change a layout, *Animation mode* to operate the live system. [old] — [Univ. of Utah, dSPACE tutorial](https://my.ece.utah.edu/~ece3510/dSpace%20Tutorial%2001172007.pdf)

#### Bench instrument panels

**NI InstrumentStudio** (interactive soft front panels for PXI instruments).
- A layout has exactly **one large panel** and up to **four small panels**. The large panel holds the measurement graph in the centre; small panels hold channel settings in a **right sidebar**. Oscilloscopes can only go in the large panel; devices of the same type can share one panel. [snippet] — [NI, Configure Panels and Layouts](https://www.ni.com/docs/en-US/bundle/instrumentstudio/page/edit-layout.html)
- Layouts are created from the Home screen, the document toolbar or any instrument header menu; **Auto Create Layout** on the Home screen makes a panel for each compatible installed device (it may not show every device), **Manual layout…** opens an Edit Layout window with per-device "Create large panel / Create small panel". [snippet] — [NI, Creating a Layout Automatically](https://www.ni.com/docs/en-US/bundle/instrumentstudio/page/auto-create-layout.html); [NI, Creating a Layout Manually](https://www.ni.com/docs/en-US/bundle/instrumentstudio/page/manual-create-layout.html)

**Keysight PathWave BenchVue** (bench-instrument control, one "app" per instrument class, plus Test Flow for no-code sequences).
- Opens on a **Home Page** view; a **Bench** button at the top opens the Bench view. Instruments found on the PC populate the **Instrument Panel** automatically; an instrument is opened by double-click or by dragging its icon onto the bench desktop. [page] — [Keysight, BenchVue help: Step 1](https://helpfiles.keysight.com/BenchVueSoftware_HDML5HelpFiles/PlatformApp/English/Content/Step1.htm)
- Position of the Instrument Panel: the current help page says along the **right** side [page, same link]; the BenchVue 2017 guide says along the **bottom** [old] — [Keysight, BenchVue 2017 configuration guide](https://www.keysight.com/ch/tw/assets/7018-05808/configuration-guides/5992-2410.pdf). The sources conflict; likely a version difference.
- **Test Flow** is opened with a button near the top and occupies the right-hand panel; instrument controls are dragged from the bench app (left) into the Sequence Workspace. [page + old] — [Keysight, BenchVue help: Test Flow](https://helpfiles.keysight.com/BenchVueSoftware_HDML5HelpFiles/PlatformApp/English/Content/Display/Test%20Flow.htm); [Keysight, BenchVue 2017 Test Flow guide](https://www.keysight.com/ch/de/assets/7018-05853/configuration-guides/5992-2461.pdf)

#### Power-trace tools

**Nordic Power Profiler (PPK2 app in nRF Connect for Desktop)** (current measurement and source for low-power boards).
- **Select Device** is in the top-left corner. After selection, a device/side panel offers Mode (Source meter / Ampere meter) and sampling mode (Data logger / Scope). **Start** begins sampling and becomes **Stop**; **Enable power output** is a separate toggle; **Save/Export** (.ppk2 or .csv) is only available after stopping. [page] — [Nordic, Using the Power Profiler app](http://docs.nordicsemi.com/r/bundle/nrf-connect-for-desktop/page/app/pc-nrfconnect-ppk/using_ppk_app.html)
- Documented panel order after device selection: Power supply mode, Sampling parameters, Data logger parameters, Scope parameters, Trigger settings, Display options, Save options, Export options, Advanced configuration (Gains, Spike filter, Voltage limit). Before selection the panel shows only Load and Temp disk. Main display parts: sampling mode tabs, sampling chart, chart settings, minimap, Window and Selection, digital channels. [page, table of contents] — [Nordic, Power Profiler overview and user interface](https://docs.nordicsemi.com/r/bundle/nrf-connect-for-desktop/page/app/pc-nrfconnect-ppk/overview.html)
- Below the chart, **Window** shows average and maximum for the visible span and **Selection** for a Shift+drag selection. [snippet] — [Nordic, Window and selection](https://docs.nordicsemi.com/r/3UdYcHb18pLvU3MrUZhwBQ/U6225VcOJKrPCZUfSAhgTA)

**Qoitech Otii 3** (power analyzer/source with synchronised UART logs).
- The toolbar is divided into three parts: record & stop buttons, graph manipulation tools, battery tools; a Monitor view shows connected hardware. [snippet] — [Qoitech, Main window layout](https://docs.qoitech.com/user-manual/otii-setup/getting-started/user-interface/main-window)
- **Left sidebar**: a Control section where hardware is added and configured, and a RECORDINGS section listing each saved recording. [snippet] — [Qoitech, Recordings](https://docs.qoitech.com/user-manual/otii3/recordings); [Qoitech, Control](https://docs.qoitech.com/user-manual/otii3/control)
- A statistics window computes values for the active recording by default; an arrow in its top-left corner switches to all visible recordings (side-by-side comparison of runs). [snippet] — [Qoitech, Measurements](https://docs.qoitech.com/user-manual/otii3/measurements)

**Joulescope UI** (open-source Qt UI for Joulescope energy analyzers).
- Uses a dock-window system (Qt Advanced Docking System) with a **sidebar** that replaced older fixed control widgets; widgets include *Value* (serves as multimeter and single-value display), *Waveform* (with summary plot), and developer widgets Log View and PubSub Explorer. The memory buffer has "Clear" and "Clear on play" buttons; a statistics "hold" freezes the multimeter display. [snippet, changelog] — [joulescope-ui changelog](https://pyup.io/changelogs/joulescope-ui/)
- Product documentation describes two views: Multimeter (instantaneous voltage, current, power, energy) and Oscilloscope (waveforms over time). [snippet] — [Joulescope JS220 User's Guide](https://assets.testequity.com/te1/Documents/pdf/joulescope/Joulescope_JS220_Users_Guide-v1_9_0125.pdf)

#### Flow / block-diagram editors

**Node-RED** (browser flow editor for event-driven wiring).
- Four areas: **header** on top with the **Deploy** button and main menu; **workspace** in the centre; a **sidebar on each side**; the **palette** of nodes starts in the left sidebar. Panels (Explorer, Information, Help, Debug, Config nodes, Context data) can be moved between left and right. [page] — [Node-RED, Editor guide](https://nodered.org/docs/user-guide/editor/)
- Each sidebar can be split to show two panels at once. [snippet] — [Node-RED, Sidebar](https://nodered.org/docs/user-guide/editor/sidebar/)
- Properties are **not** in a permanent inspector: double-click (or Enter) opens an edit dialog with three tabs – Properties, Description (Markdown, also shown in the Information sidebar), Appearance. [page] — [Node-RED, Nodes](https://nodered.org/docs/user-guide/editor/workspace/nodes)
- Quick-add: Ctrl/Cmd-click on the canvas opens a searchable list (five core nodes first, then recently used, then alphabetical); done on a wire it splices the node in. [page] — [Node-RED, Nodes](https://nodered.org/docs/user-guide/editor/workspace/nodes)
- With nothing selected, the Information sidebar shows the description of the current flow, plus an outline of all flows and nodes. [snippet] — [Node-RED, Information sidebar](https://nodered.org/docs/user-guide/editor/sidebar/info)

**GNU Radio Companion** (flowgraph editor for signal processing; generates Python).
- Five parts: Library, Toolbar, Terminal, Workspace, Variables. [snippet] — [GNU Radio wiki, GRC](https://wiki.gnuradio.org/index.php?title=GRC)
- Block library is on the **right**, in expandable categories, with a search icon at its upper right; double-clicking a library block adds it to the workspace; double-clicking a placed block opens a **properties dialog**; a new flowgraph already contains an Options block and a variable block (sample rate 32000); Generate (F5) and Execute (F6) are toolbar buttons; the bottom of the window shows the saved file path. [page] — [UVic, GRC tutorial 1](https://mistic-lab.github.io/ece-communications-labs/GRC-tutorials/tutorial1)

**Simulink Editor** (MathWorks block-diagram modelling).
- **Toolstrip** on top with tabs Simulation, Debug, Modeling, Format, Apps, plus a contextual tab for the selected element; **Run** is on the Simulation tab. A narrow **palette on the left edge of the canvas** has annotation and zoom shortcuts. **Model Browser** = tree of the model hierarchy (toggle). **Property Inspector** stays open and follows the selection (Ctrl+Shift+I). **Model Data Editor** = table of signals, states, parameters (Ctrl+Shift+E). **Diagnostic Viewer** under Debug > Diagnostics. [page] — [MathWorks, Simulink Editor](https://www.mathworks.com/help/simulink/slref/simulinkeditor.html)
- The Library Browser docks as a panel beside the canvas by default so that it does not cover the edited area. [snippet] — [MathWorks, Library Browser](https://www.mathworks.com/help/simulink/slref/librarybrowser.html)

**NI LabVIEW front panel** (the user-facing window of a LabVIEW program).
- NI's own guidelines: group controls by how users interact; leave blank space ("helps prevent wrong clicks"); do not overlap objects; avoid hidden controls ("confuse users"); use colour sparingly ("bright colors can distract"), and remember colour-blind users; aim for panels that resemble instruments. [snippet] — [NI, Guidelines for Designing Front Panels](https://www.ni.com/docs/ca-ES/bundle/labview/page/guidelines-designing-front-panels.html)

#### Report viewers

**Allure Report** (open-source HTML test report).
- Tests are browsable by three trees: **Suites** (parent suite / suite / sub-suite), **Behaviors** (epic / feature / story), **Packages**. [page] — [Allure 2, Navigation](https://allurereport.org/docs/v2/navigation/)
- Allure 2 has an **Overview** page of summary widgets, a **Graphs** tab with all trend charts (history trend, duration, retries, categories), a **Timeline** tab and **Categories** (custom defect classes). Trends need history files carried over from the previous run. [snippet] — [Allure, Visual analytics](https://allurereport.org/docs/visual-analytics/)
- Per-test detail: steps, attachments (logs, screenshots), history of previous outcomes, retries. [page] — [Allure, Features overview](https://allurereport.org/docs/features-overview/)

**pytest-html** (single-file HTML report for pytest).
- Environment table on top, a summary section, a sortable results table (sort keys result / testId / duration / original). **All rows start expanded except Passed rows**, i.e. failures open by default; `?collapsed=` and `?visible=` URL parameters control which outcomes are collapsed or shown; `--self-contained-html` gives one file. [page] — [pytest-html, User guide](https://pytest-html.readthedocs.io/en/latest/user_guide.html)

**Robot Framework** report/log.
- `report.html` = overview with statistics by tag and suite plus list of executed tests; `log.html` = keyword-level detail in a hierarchy; the report links into the log. [snippet] — [Robot Framework User Guide (ja mirror), Created outputs](https://robotframework-ja.readthedocs.io/ja/latest/userguide/ExecutingTestCases/OutputFiles.html)

### Inferences
- Shared skeleton across the surveyed tools: **top** = run/stop + mode; **left** = "what exists" (steps, files, devices, recordings); **centre** = the thing being run or drawn; **right** = settings of the selected thing; **bottom** = log. OpenTAP, TestStand Sequence Editor, VeriStand, InstrumentStudio, Simulink and Otii all fit this.
- Two different answers exist for "where do properties go": a docked, always-visible pane that follows the selection (TestStand Step Settings, OpenTAP Step Settings, Simulink Property Inspector, VeriStand Configuration pane) versus a modal dialog on double-click (Node-RED, GNU Radio Companion). The test executives all use the docked pane.
- Past runs are placed beside the live view in the tools aimed at operators or repeated measurement (OpenHTF history panel right; Otii recordings list left; FlexLogger Data tab left) rather than on a separate page only.
- For the HIL dashboard in question, the pattern closest to it is the OpenHTF page: state + timer, phase list, log, history column.

### Gaps
- Exact dock sides of the OpenTAP/Keysight editor panels, TestStand Sequence Editor default layout, VeriStand panes and FlexLogger configuration pane: the docs name the panes but the positions are only in screenshots that could not be read.
- InstrumentStudio panel header controls (run/stop, device status): not retrieved.
- Current dSPACE ControlDesk pane names and layout (Project, Variables, Measurement Data Pool, Instrument Selector): only pre-ribbon tutorials and one third-party note were found; the vendor documentation is not public.
- vTESTstudio editor layout and the CANoe Test Trace window verdict display: no primary Vector source retrieved.
- LabVIEW block diagram / Functions palette layout: no source retrieved.
- Joulescope UI: only changelogs and product guide summaries, no layout description page.
- Otii 3: positions partly from search extracts; two overview pages returned 404.

## Which controls are always visible and which are behind a click?

### Takeaway
Always visible: the run/stop control, the step list or plot, the current status, and (in engineer views) the log. Behind a click: instrument/bench configuration, result storage configuration, report viewing, detailed properties in flow editors, and anything that edits the test. Tools that serve both roles do not hide things per widget; they switch whole layouts or modes.

### Cited Findings
- OpenTAP/Keysight: run and stop sit in the "Test Plan Control" strip above the step list, always visible. Instruments, DUTs and result listeners are reached through the Resource Bar and through the Settings > Bench menu, i.e. dialogs. Result listeners are under Settings > Results and none is configured by default. [page + snippet] — [Keysight quick start](https://www.keysight.com/ch/de/assets/9018-07609/quick-start-guides/9018-07609.pdf.html); [OpenTAP, Component Setting](https://doc.opentap.io/Developer%20Guide/Component%20Setting/Readme.html); [OpenTAP, Overview](https://doc.opentap.io/Developer%20Guide/What%20is%20OpenTAP/Readme.html)
- OpenTAP Operator Panel: a separate panel opened from the View menu and docked next to the test plan panel. **Focus mode** (Alt+Shift+Enter) "minimizes the number of interactions with Test Automation"; in it the operator cannot change the test plan run except through a few intended methods. Layouts are saved as presets and the docs recommend separate "developer" and "operator" presets switched by Alt+Shift+1..4. The panel shows results from step properties marked `[Result]` (step name = result name, property name = column name) and can prompt for a serial number at run start. Any number of panels can run in parallel on the same plan with their own parameters. [page] — [OpenTAP, Operator Panel](https://doc.opentap.io/operator-panel/)
- TestStand: the full-featured UI runs in *operator mode* or *editor mode*; editor mode is entered with Ctrl+Shift+Alt+Insert. Controls enable or disable themselves according to the logged-in user's privileges; a login dialog is shown at start by default. Technicians get execution view and report view; operators typically do not. [page] — [NI, UI Development Best Practices](https://ni.com/en/support/documentation/supplemental/08/teststand-user-interface-development-best-practices.html)
- ControlDesk (older versions): editing a layout and operating it are separate modes (Edit mode / Animation mode). [old] — [Univ. of Utah, dSPACE tutorial](https://my.ece.utah.edu/~ece3510/dSpace%20Tutorial%2001172007.pdf)
- VeriStand: a deployed system definition is locked; only non-active mapping diagrams can be edited while deployed. [snippet] — [NI community, DOC-49047](https://decibel.ni.com/content/docs/DOC-49047)
- Nordic PPK app: Start/Stop and the sampling parameters stay in the side panel; gains, spike filter and voltage limit are under "Advanced configuration"; Save/Export is unavailable while sampling. [page] — [Nordic, PPK overview](https://docs.nordicsemi.com/r/bundle/nrf-connect-for-desktop/page/app/pc-nrfconnect-ppk/overview.html); [Nordic, Using the app](http://docs.nordicsemi.com/r/bundle/nrf-connect-for-desktop/page/app/pc-nrfconnect-ppk/using_ppk_app.html)
- Node-RED: Deploy is permanently in the header; node properties need a double-click. [page] — [Node-RED, Editor guide](https://nodered.org/docs/user-guide/editor/); [Node-RED, Nodes](https://nodered.org/docs/user-guide/editor/workspace/nodes)
- Simulink: Property Inspector, Model Browser, Model Data Editor and status bar are optional panes toggled from the Modeling tab; Run is always on the Simulation tab. [page] — [MathWorks, Simulink Editor](https://www.mathworks.com/help/simulink/slref/simulinkeditor.html)
- InstrumentStudio: channel settings stay visible in the right-hand small panels; choosing which device sits in which panel is behind the Edit Layout window. [snippet] — [NI, Configure Panels and Layouts](https://www.ni.com/docs/en-US/bundle/instrumentstudio/page/edit-layout.html)

### Inferences
- The operator/engineer split is done three ways: a separate minimal program (TestStand simple UI), a mode switch inside one program gated by login or a key chord (TestStand full-featured, ControlDesk), or saved layout presets plus a lock (OpenTAP focus mode). None of them relies on the operator ignoring controls that are present.
- State acts as a gate: while a run is active, editing and export controls are disabled or locked (VeriStand deploy lock, PPK Save/Export, OpenTAP focus mode).
- Configuration of instruments is consistently one click away from the run view, not on it; the run view only carries a compact entry point (OpenTAP Resource Bar, BenchVue Instrument Panel).

### Gaps
- No source found that lists which FlexLogger or VeriStand toolbar buttons are disabled during a run.
- OpenTAP Operator Panel button set and sizes: only in a screenshot.

## How do they present PASS/FAIL and limits so an operator cannot miss them?

### Takeaway
The documented pattern is two-level: a per-step status column with a fixed colour per status, and one overall verdict that is the worst step result, shown as a banner or single indicator at the end of the run. Green = passed and red = failed everywhere; other statuses get their own colours. Report files repeat the verdict as the page background or lead with failures expanded.

### Cited Findings
- TestStand step statuses: Passed, Failed, Error, Done, Terminated (also Skipped). Stock Execution View Status-column colours as quoted by a user from the control's colour expression: Failed = red, Passed = green, Skipped = gray, Done = cyan. [snippet + old forum] — [NI, Step Status](https://www.ni.com/docs/en-US/bundle/teststand/page/step-status.html); [NI forum, Status column has no background color](https://decibel.ni.com/t5/NI-TestStand/Status-column-in-Execution-View-has-no-background-color/m-p/3874141)
- TestStand: after MainSequence finishes, the process model shows a pass/fail **banner** with the UUT result; with "Step Failure Causes Sequence Failure" a failed step sets the sequence to Failed; if any UUT fails in an execution, the execution status is Failed. [snippet, forum] — [NI forum, Execution status confusion](https://forums.ni.com/t5/NI-TestStand/Execution-status-confusion/m-p/2053054)
- TestStand: custom UIs obtain the overall result in the Post UUT callback (`Parameters.Result.Status` = Passed/Failed, plus serial number) to drive their own status panel. [snippet, forum] — [NI forum, Best way to get UUT result to custom UI](https://forums.ni.com/t5/NI-TestStand/Best-way-to-get-UUT-result-to-Custom-TestStand-UI/td-p/3001193)
- NI's recommendation for the operator screen: only "a button to start testing, and an indicator showing the result of the test". [page] — [NI, UI Development Best Practices](https://ni.com/en/support/documentation/supplemental/08/teststand-user-interface-development-best-practices.html)
- OpenTAP verdict scale with severity numbers: NotSet (0), Pass (10), Inconclusive (20), Fail (30), Aborted (40), Error (50). Each step has a verdict; "TestPlan verdict is the max of all TestStep verdicts". [page, PDF text] — [Keysight quick start](https://www.keysight.com/ch/de/assets/9018-07609/quick-start-guides/9018-07609.pdf.html)
- OpenTAP limits in the log: a `TraceBar` prints one text line per result with a bar showing the value between lower and upper limit and the word "Fail" when outside, e.g. `MyResult: 4.00 - 3------------------------------ > 3 Fail`; it remembers failures and yields a combined verdict. [page, PDF text] — [Keysight quick start](https://www.keysight.com/ch/de/assets/9018-07609/quick-start-guides/9018-07609.pdf.html)
- OpenTAP Operator Panel: each result row is marked pass or fail from its step's verdict. [page] — [OpenTAP, Operator Panel](https://doc.opentap.io/operator-panel/)
- OpenTAP Test Plan Run Explorer: lists runs with Run ID, plan name, verdict and tags; limits can be applied to runs after the fact. [page, PDF text] — [Keysight quick start](https://www.keysight.com/ch/de/assets/9018-07609/quick-start-guides/9018-07609.pdf.html)
- Robot Framework: `report.html` has a green background when all (critical) tests pass; the historical failed example is titled "Status: 6 critical tests failed". [snippet] — [Robot Framework, Created outputs (ja mirror)](https://robotframework-ja.readthedocs.io/ja/latest/userguide/ExecutingTestCases/OutputFiles.html); [Robot Framework 2.0 failed report example](https://robotframework.org/robotframework/2.0/images/report_failed.html)
- pytest-html: failed, error and skipped rows are expanded by default, passed rows collapsed. [page] — [pytest-html, User guide](https://pytest-html.readthedocs.io/en/latest/user_guide.html)
- Allure: "the more green color there is on the charts, the better"; status charts and trend charts follow that rule; Categories separate kinds of failure. [snippet] — [Allure, Visual analytics](https://allurereport.org/docs/visual-analytics/)
- Node-RED and GNU Radio Companion mark configuration problems on the block itself: Node-RED shows a red triangle on a mis-configured node and a blue circle on an undeployed one, plus a status text and icon under the node at runtime (for example connected/disconnected); GRC draws red port arrowheads on a type mismatch. [page] — [Node-RED, Nodes](https://nodered.org/docs/user-guide/editor/workspace/nodes); [UVic, GRC tutorial 1](https://mistic-lab.github.io/ece-communications-labs/GRC-tutorials/tutorial1)
- FlexLogger shows hardware sync state as a green SYNC indicator in the Channel Specification ribbon, and alarms are widgets on the Screen. [snippet] — [NI, Verifying FlexLogger Configuration](https://www.ni.com/docs/en-US/bundle/static-structural-test/page/verifying-flexlogger-configuration.html)
- LabVIEW guidance warns that colour alone is not reliable for colour-blind users. [snippet] — [NI, Guidelines for Designing Front Panels](https://www.ni.com/docs/ca-ES/bundle/labview/page/guidelines-designing-front-panels.html)

### Inferences
- More than two verdict states are standard: at least "not run", "pass", "fail", "error/aborted" are kept apart (TestStand Error/Terminated, OpenTAP Inconclusive/Aborted/Error). A dashboard with only PASS/FAIL loses the "test itself broke" case.
- The overall verdict is always a worst-of roll-up of the steps; the tools show the roll-up and the failing step together (status column plus banner).
- Limits are shown next to the measured value on the same row (value, low limit, high limit, status), and OpenTAP additionally draws the value's position between the limits.
- Since NI itself points out colour-blindness, the verdict needs the word (PASS/FAIL) as well as the colour.

### Gaps
- No source gave the size or screen position of the TestStand pass/fail banner or the OpenTAP verdict indicator.
- OpenTAP GUI verdict colours per step: not in text sources.
- Allure and pytest-html exact status colours: not stated in the documentation text retrieved.
- OpenHTF web GUI pass/fail presentation: the tutorial text retrieved mentions only the "running" state.
- CANoe/vTESTstudio verdict display: not found.

## How do they handle the empty state (no profile, no instrument)?

### Takeaway
The documented answers are: start on a home screen that offers to build the layout from what is detected; offer simulated/demo devices; pre-fill a new document with working defaults; remember the last opened file; and disable hardware-dependent controls instead of hiding them. Few vendors document an explicit "nothing here yet" message.

### Cited Findings
- InstrumentStudio: the Home screen offers **Auto Create Layout** (a panel for each compatible installed device) and **Manual layout…**. [snippet] — [NI, Creating a Layout Automatically](https://www.ni.com/docs/en-US/bundle/instrumentstudio/page/auto-create-layout.html)
- BenchVue: opens on a Home Page; the Instrument Panel fills itself with connected instruments (refreshable from Keysight Connection Expert); with no instruments the help recommends **Demo Mode** ("Enter Demo Mode" in the Manage Instrument Panel menu), which supplies simulated instruments and data, with not all functions supported. [page] — [Keysight, BenchVue help: Step 1](https://helpfiles.keysight.com/BenchVueSoftware_HDML5HelpFiles/PlatformApp/English/Content/Step1.htm); [Keysight, Manage Instrument Panel](https://helpfiles.keysight.com/BenchVueSoftware_HDML5HelpFiles/PlatformApp/English/Content/Display/Manage%20Instrument%20Panel.htm)
- Nordic PPK app: before a device is selected the side panel offers only **Load** (open a saved capture) and Temp disk; the full parameter list appears after selecting a device. [page, table of contents] — [Nordic, PPK overview](https://docs.nordicsemi.com/r/bundle/nrf-connect-for-desktop/page/app/pc-nrfconnect-ppk/overview.html)
- Nordic PPK app: on unexpected close, a Session recovery window offers unsaved sessions. [page] — [Nordic, Using the app](http://docs.nordicsemi.com/r/bundle/nrf-connect-for-desktop/page/app/pc-nrfconnect-ppk/using_ppk_app.html)
- Joulescope UI: sidebar buttons are disabled when no Joulescope is connected; recorded files are opened via View → File. [snippet, changelog] — [joulescope-ui changelog](https://pyup.io/changelogs/joulescope-ui/)
- TestStand simple UI: the Sequence File combo box shows the most recently opened file. [page] — [NI, Working with the Simple UI](https://www.ni.com/en/support/documentation/supplemental/14/working-with-the-teststand-simple-user-interface---labview.html)
- GNU Radio Companion: a new flowgraph is not empty; it contains an Options block and a sample-rate variable. [page] — [UVic, GRC tutorial 1](https://mistic-lab.github.io/ece-communications-labs/GRC-tutorials/tutorial1)
- Node-RED: with nothing selected the Information sidebar shows the flow's own description, so the side area is never blank. [snippet] — [Node-RED, Information sidebar](https://nodered.org/docs/user-guide/editor/sidebar/info)
- OpenTAP: no result listener is configured by default; a test uses the first configured instrument that matches the type it needs. [snippet] — [OpenTAP, Overview](https://doc.opentap.io/Developer%20Guide/What%20is%20OpenTAP/Readme.html); [OpenTAP forum, Instrument opening using bench settings](https://forum.opentap.io/t/instrument-opening-using-bench-settings/1323)
- FlexLogger: a new project is created from documents (Channel Specification first); live data should populate per module in the Channel Specification as the check that hardware is seen. [snippet] — [NI, Verifying FlexLogger Configuration](https://www.ni.com/docs/en-US/bundle/static-structural-test/page/verifying-flexlogger-configuration.html)

### Inferences
- The strongest pattern for "no instrument" is a simulated device or demo mode (BenchVue) combined with offline analysis of saved data (PPK Load, Joulescope File view): the tool stays usable without hardware.
- For "no profile", the equivalents are remember-last (TestStand) and pre-filled templates (GRC), not a blank list.
- Auto-discovery plus one-click layout (InstrumentStudio, BenchVue) is how bench tools avoid making the user type instrument addresses before seeing anything.

### Gaps
- No vendor text describing an explicit empty-state message or illustration was found for TestStand, VeriStand, ControlDesk, OpenTAP or OpenHTF.
- How InstrumentStudio shows a panel whose device is missing was not retrieved.

## What do users complain about in these GUIs?

### Takeaway
Documented complaints are: operator screens that show too much and expose too many controls, engineer GUIs that are slow or fragile, flow canvases that turn unreadable when wires multiply, states that silently block the run button, and status colours or panes that vanish. Evidence is mostly forum threads, some of them old.

### Cited Findings
- NI itself: a more complicated operator UI "can be problematic" because it needs extra training and is more error prone. [page] — [NI, UI Development Best Practices](https://ni.com/en/support/documentation/supplemental/08/teststand-user-interface-development-best-practices.html)
- TestStand Idea Exchange request for a "bare bones" operator interface: only run via Test UUTs, perhaps select sequence, perhaps view report; commenters note the shipped interfaces offer more than many stations need. [snippet, forum] — [NI Idea Exchange, Include bare-bones operator interface example](https://forums.ni.com/t5/NI-TestStand-Idea-Exchange/Include-Bare-bones-operator-interface-example/idi-p/2625617)
- A TestStand user removed the per-step pass/fail display from the operator screen and kept one LED for the overall result, arguing operators do not need to watch every step. [snippet, old forum] — [NI forum, Using customised operator interface](https://forums.ni.com/t5/NI-TestStand/Using-customise-operator-interface/m-p/3831)
- The shipped TestStand simple and full-featured UIs show one UUT at a time, which does not suit batch testing of several DUTs. [snippet, 2016 forum] — [NI forum, Feedback on TestStand Performance](https://forums.ni.com/t5/NI-TestStand/Feedback-on-TestStand-Performance/m-p/3258507)
- TestStand execution status vs UUT status confused users (execution shows Failed if any UUT failed). [old forum] — [NI forum, Execution status confusion](https://forums.ni.com/t5/NI-TestStand/Execution-status-confusion/m-p/2053054)
- A customised Execution View lost its status background colours, leaving only the text. [forum] — [NI forum, Status column has no background color](https://decibel.ni.com/t5/NI-TestStand/Status-column-in-Execution-View-has-no-background-color/m-p/3874141)
- Stability: stock simple operator interface hanging on Exit after a version upgrade; LabVIEW-built operator interfaces "might be slow to exit" listed as a known issue across 2016–2019 releases. [forum + vendor] — [NI forum, Simple operator interface TS2021 does not close](https://forums.ni.com/t5/LabVIEW/Teststand-simple-operator-interface-TS2021-does-not-close/td-p/4213812); [NI, TestStand 2019 Known Issues](https://www.ni.com/product-documentation/55166/en)
- ControlDesk: "Why is the 'Start Measuring' button not active?" is an official FAQ; in old versions the Instrument Selector could disappear and had to be restored via View > Controlbars. [snippet + old] — [dSPACE FAQ 050](https://www.dspace.com/en/inc/home/support/kb/faqs/faq050.cfm); [Univ. of Utah, dSPACE tutorial](https://my.ece.utah.edu/~ece3510/dSpace%20Tutorial%2001172007.pdf)
- FlexLogger known issue: the Navigation pane holding Project Files and Data can be collapsed; users are told to confirm it is expanded before starting a test. [snippet] — [NI, FlexLogger 2021 R1 Known Issues](https://www.ni.com/en/support/documentation/bugs/20/flexlogger-2021-r1-known-issues.html)
- Node-RED: a flow with many switch/change nodes is "impossible to debug" because of the number of wires; picking the right wire to delete is nearly impossible; debugging by "a bunch of debug nodes" does not scale. Requests: straight/right-angle wires, wire colours, wire jumps at crossings, hiding long wires. Maintainers' docs answer with layout advice: minimise crossings, split into tabs, group nodes, use link nodes (which users say can make flows harder to follow). [snippet, forum] — [Node-RED forum, Visual clutter in flows](https://discourse.nodered.org/t/visual-clutter-in-flows/88992); [Node-RED forum, Straight lines and right angles](https://discourse.nodered.org/t/allow-wires-to-be-rendered-as-straight-lines-and-right-angles/75403); [Node-RED, Flow structure](https://nodered.org/docs/developing-flows/flow-structure)
- Node-RED: output of `node.log()` goes to the server console, not to the Debug sidebar, which surprises users. [snippet, forum] — [Node-RED forum, How to debug a function node](https://discourse.nodered.org/t/how-to-debug-a-function-node/38024)
- InstrumentStudio: Auto layout "may not show every available device". [snippet] — [NI, Creating a Layout Automatically](https://www.ni.com/docs/en-US/bundle/instrumentstudio/page/auto-create-layout.html)
- BenchVue: connecting sets the instrument to remote and stops readings it was taking. [page] — [Keysight, BenchVue help: Step 1](https://helpfiles.keysight.com/BenchVueSoftware_HDML5HelpFiles/PlatformApp/English/Content/Step1.htm)
- Joulescope UI early 1.0 alphas: the sidebar flyout did not show which flyout was active (later fixed). [snippet, changelog] — [joulescope-ui changelog](https://pyup.io/changelogs/joulescope-ui/)

### Inferences
- The recurring failure is one screen trying to serve operator and engineer at once; the vendor's own advice and the user requests point the same way (start button + result for the operator, everything else in another mode).
- A disabled run button with no stated reason is common enough to need a vendor FAQ; stating the reason next to the button would remove that class of complaint.
- Collapsible panes that hold needed information (FlexLogger Navigation pane, ControlDesk Instrument Selector) produce "it is gone" problems; a reset-layout command (TestStand "Reset UI Configuration") is the documented remedy.
- For the flow editor: wire clutter, not the palette or inspector, is what users complain about; grouping, tabs and a per-node status line are the mitigations that exist.

### Gaps
- No usability reviews or user complaints were found for OpenTAP/PathWave Test Automation, VeriStand, InstrumentStudio, vTESTstudio/CANoe, Otii, Nordic PPK or Allure within the search budget.
- No independent usability study (as opposed to forum posts) of any of these tools was found.
- "Looks outdated" style complaints about TestStand/LabVIEW UIs were searched for and not found as a citable thread.
