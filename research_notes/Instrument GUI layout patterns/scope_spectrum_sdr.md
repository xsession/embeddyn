# GUI layout of PC oscilloscope, logic analyzer, spectrum analyzer and SDR software

Reading notes on source quality (applies to all sections):

- Fetched and read directly: Saleae support and forum pages, the SDR++ user guide PDF (text extracted locally), the Gqrx docs and shortcut file, the CubicSDR manual, the SDRangel wiki and `spectrum.md`, the PulseView manual sources, Pico Automotive help pages (PicoScope 7 Automotive shares the PicoScope 7 UI), a Pico training page, the Keysight BenchVue help page, the HDSDR shortcut page, a Tektronix 5 Series manual page, the rtl-sdr.com SDR# guide.
- Known only through search-result summaries (page itself blocked or timed out, so wording may be less exact): the element14 PicoScope 7 reviews, the picotech.com "PicoScope 7 suggestions" forum thread, the Digilent WaveForms pages, Keysight InfiniiVision guides, the R&S FSV/FSW getting-started manuals. These are marked "(search summary)".
- No percentages of window area are published by any vendor. Sizes below are stated only where a source gives them in words ("dominates", "largest item").

Tools covered and what they are:

| Tool | What it does |
|---|---|
| Digilent WaveForms | PC front end for Analog Discovery / ADP devices: scope, wavegen, logic analyzer, spectrum, network analyzer in one app |
| PicoScope 7 | PC software for Pico USB oscilloscopes (scope, spectrum, serial decode); also an Automotive edition with the same UI |
| Saleae Logic 2 | PC software for Saleae logic analyzers (digital + analog capture, protocol analyzers) |
| Tektronix TekScope PC | PC analysis software with the same UI as Tek 4/5/6 Series MSO scopes; can also control a scope remotely |
| Keysight InfiniiVision / BenchVue | Bench scopes with a physical front panel; BenchVue is the PC app that remote-controls them |
| sigrok PulseView | Open-source Qt GUI for logic analyzers, scopes and MSOs |
| R&S FSV/FSW, Keysight X-series | Bench spectrum analyzers with touchscreen + hard keys |
| SDR++ | Cross-platform open-source SDR receiver (spectrum + waterfall + demodulators) |
| SDR# (SDRSharp) | Windows SDR receiver from Airspy, plugin-based |
| Gqrx | Open-source Qt/GNU Radio SDR receiver |
| SDRangel | Open-source SDR receiver/transmitter "for the power user", multi-device, multi-channel |
| CubicSDR | Cross-platform open-source SDR receiver |
| HDSDR | Windows SDR receiver with separate RF and AF spectrum/waterfall |

## What layout do most of these share (name the regions and their typical sizes)?

### Takeaway
Nearly all of them use the same five regions: a thin top strip with run/stop and the two or three "always needed" values, one large plot area that takes most of the window, one collapsible side panel (left or right) with grouped settings, small per-channel/per-result boxes at the plot edge, and a thin strip for display scaling right next to the plot. SDR tools add a fixed vertical split inside the plot area: spectrum on top, waterfall below, with a draggable divider.

### Cited Findings

**Plot dominates the window**
- PicoScope 7: "The highly flexible waveform, or graph, area still dominates most of the application window. At the top are control boxes for the timebase (called Scope in the software) and the trigger system. These are more apparent compared to version 6's layout." (search summary) — [element14 Workbench Wednesdays 86](https://community.element14.com/challenges-projects/element14-presents/workbenchwednesdays/w/documents/71842/hands-on-with-picoscope-7-pico-technology-s-latest-oscilloscope-software----workbench-wednesdays-86)
- PicoScope 7: the left panel "holds the instrument's channels and a variety of functions such as Measurements, Math equations, Mask Testing, Serial Decodes"; the panel can be placed on the left or the right side of the window. (search summary) — [element14 Workbench Wednesdays 86](https://community.element14.com/challenges-projects/element14-presents/workbenchwednesdays/w/documents/71842/hands-on-with-picoscope-7-pico-technology-s-latest-oscilloscope-software----workbench-wednesdays-86)
- SDR++: the menu button "reveals the side menu to show all the modules and allow you to make changes, or hides it so you have more screen space for the spectrum display and waterfall." — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- HDSDR advertises "separate large spectrum and waterfall display for input and output signals", optically zoomed to fit the window width. — [hdsdr.de](https://www.hdsdr.de/)

**Top strip: run/stop plus the most-used values**
- SDR++: "The top bar contains the most important controls." In order: menu toggle button, play/stop button, volume slider, frequency selector (digit display), tuning-mode toggle, SNR meter. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR#: top area holds the play/stop button, the Source drop-down, a cog ("configure") button, the frequency digits and volume. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)
- Gqrx: menu bar (File, Tools, View, Help), under it a row of shortcut buttons: start/stop, configure I/O devices, load/save configuration, I/Q record/play, remote control, full screen. — [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips)
- PulseView: Run button "at the top left of the window"; the toolbar also carries the device selector, device settings, channel settings, number of samples, sample rate, and zoom-to-fit / zoom in / zoom out / cursor buttons; "New View" button at the far left. — [PulseView manual, acquisition](https://sources.debian.org/src/pulseview/0.4.2-5/manual/acquisition.txt); [PulseView manual, analysis](https://sources.debian.org/src/pulseview/0.4.2-5/manual/analysis.txt)
- PicoScope 7: running/stopped button "at the top left of the screen, above the channels". — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php)
- Saleae Logic 2 (since 2.4.11): toolbar at top centre with the capture button and buttons for measurements, timing markers and analyzers; device settings flyout at top left; device list menu at bottom left; session tabs with a "+" button. — [Saleae forum, Logic 2.4.11](https://discuss.saleae.com/t/logic-2-4-11/2520); [Saleae: Navigating the Software](https://www.saleae.com/support/logic-software/viewing-and-analyzing-data/navigating-the-software)

**Side panel with grouped settings**
- SDR++: side menu on the left by default; it "shows all the different settings and modules"; modules can be reordered by drag and drop. Modules include Source, Radio, Recorder, Display, Band plan, Frequency Manager. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR#: left side has the groups Radio, Audio, AGC, FFT Display; later guides describe a "Left Menu (example: Source, Radio, various plugins)" and dockable panels whose layout can be saved as a profile. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/); (search summary) [SDRSharp Big Book](https://airspy.com/downloads/SDRSharp_Big_Book_v5.5.pdf)
- Gqrx: plot column on the left (frequency display, RF spectrum, waterfall, top to bottom); settings on the right as two tabbed frames: upper right "Receiver Options" and "Input controls", lower right "Audio" and "FFT Settings". — [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips)
- Saleae Logic 2: side panel buttons Device Settings, Analyzers, Measurements, Timing Markers & Notes, Extensions; older builds had the side panel on the right. — [Saleae: Navigating the Software](https://www.saleae.com/support/logic-software/viewing-and-analyzing-data/navigating-the-software); [Saleae: Device Settings](https://www.saleae.com/support/logic-software/capturing-data/capture-settings)
- Keysight BenchVue scope app: an "Instrument Settings" panel with sections Default Setup, Auto Scale, Trigger Settings, Measurement Settings, Statistics, Cursors Settings, WaveGen; trigger reference indicator "at the right of the trace display"; statistics "located below the chart". — [Keysight BenchVue help](https://helpfiles.keysight.com/Standalone_BenchVueSoftware_PW_HelpFiles/PWScopeApp/Content/GUI/Instrument%20Settings/Instrument%20Settings%20Panel.htm)

**Per-channel / per-result boxes at the plot edge ("badges", "lozenges")**
- Tektronix (4/5/6 Series UI, shared by TekScope PC): a Settings Bar holds "System badges for setting Horizontal, Trigger, Acquisition, and Date/Time parameters", inactive-channel buttons, add-waveform buttons and channel/waveform badges; a Results Bar holds cursor/Measure/Results Table/Search/Plot controls and the measurement and search badges. A related manual places channel and waveform badges "along the bottom left of the screen". — [Tektronix 5 Series manual p.25](https://www.manualslib.de/manual/854375/Tektronix-5-Serie.html?page=25); (search summary) [Tektronix 2 Series manual](https://www.manualslib.de/manual/906282/Tektronix-2-Serie.html?page=27)
- PicoScope 7: each channel has a button ("lozenge"); clicking it opens the Channel options panel with tabs Vertical, Probes, DSP, Display. — [Pico: Channel options](https://www.picoauto.com/library/picoscope/channel-options)
- PulseView: signal labels (D0, D1 ...) sit at the left edge of the trace area and are the entry point for per-signal settings; the chosen trigger shows as an icon on the trace. — [PulseView manual, acquisition](https://sources.debian.org/src/pulseview/0.4.2-5/manual/acquisition.txt)

**Display-scaling strip beside the plot (SDR)**
- SDR++: Zoom, Max and Min sliders in a narrow "right menu" beside the spectrum/waterfall. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR#: right-hand sliders Zoom, Contrast, Range, Offset. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)
- CubicSDR: spectrum averaging meter to the right of the main spectrum, waterfall speed meter to the right of the main waterfall; both are click/drag meters. — [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html)
- SDRangel: the control area sits below the spectrum, "organized in 7 blocks arranged in a flow layout so that the size of the control area can adapt to the width of the spectrum" (1 line when wide, up to 5 when narrow), with a visibility selector Min / Std / All. — [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md)

**Spectrum above waterfall**
- SDR++: the FFT display "is at the top"; "You can adjust the size of each by dragging the dividing line up or down". — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- Gqrx: frequency display, RF spectrum, waterfall from top to bottom. — [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips)
- SDR#: waterfall shows "new data at the top and old data at the bottom". — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)
- HDSDR: key S swaps waterfall and spectrum, Ctrl+S swaps the RF and AF displays. — [HDSDR keyboard shortcuts](https://hdsdr.de/hdsdr_keyboard_shortcuts.htm)
- SDRangel: a control flips whether the spectrum sits on top or at the bottom. — [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md)

**Multiple plots**
- PicoScope 7: a Views panel adds "Scope" (time) or "Frequency" views; each view has its own channels, rulers and zoom; up to 8 views per window; "View per ch." gives each channel its own view; measurements, notes and serial decoding can be docked on any side of a view or added as a tab; F11 shows the active view full screen. — [Pico: Views](https://www.picoauto.com/library/picoscope/views)
- SDRangel: everything is a sub-window (device, main spectrum, channel, feature) inside workspaces; workspaces are stacked and switched by side tabs; a Stack button auto-arranges sub-windows. — [SDRangel Quick start](https://github.com/f4exb/sdrangel/wiki/Quick-start)

**Bench front panels**
- Keysight InfiniiVision: controls are grouped as run control, horizontal, vertical, trigger, tools; six softkeys sit directly below the display. (search summary) — [Keysight 1000 X-Series user guide](https://people.ece.ubc.ca/eng-services/files/manuals/Man_DSO_KEY-EDUX1052G.pdf)
- R&S FSV3000/FSVA3000: the getting-started manual lists the front-panel parts as touchscreen, system keys, function keys, keypad, rotary knob, navigation keys. (search summary, table of contents only) — [R&S FSV3000 Getting Started](https://scdn.rohde-schwarz.com/ur/pws/dl_downloads/pdm/cl_manuals/getting_started/1330_8073_01/FSV_A3000_GettingStarted_en_14.pdf)

### Inferences
- The shared skeleton for a web tool is: top strip (run/stop, device status, 2-3 key values), plot filling the rest, one side panel that can be hidden with a single button, and scaling controls attached to the plot edge instead of buried in the panel.
- Tools split settings by "what the hardware does" (source/device, acquisition) versus "how it is drawn" (display, FFT, colours). SDR++, SDR#, Gqrx and SDRangel all keep these in separate groups.
- One settings panel with collapsible groups (SDR++, SDR#) is the pattern reviewers call clean; free-floating windows (SDRangel) is the one they call overwhelming (see the complaints section).

### Gaps
- No source gives pixel or percentage sizes for the regions.
- Digilent WaveForms layout (which side the time and channel boxes sit, the control bar order) could not be confirmed: digilent.com and files.digilent.com returned HTTP 403 to every fetch. Only search-summary facts are available (see next section).
- R&S and Keysight spectrum analyzer screen regions (channel bar, softkey column, diagram footer) could not be read: the R&S PDF and manualmachine pages were blocked. The FREQ / SPAN / AMPT / BW key arrangement is therefore not sourced here.
- TekScope PC has no dedicated public UI page that could be fetched; the description relies on the scope manuals whose UI it shares.
- HDSDR's default arrangement (which display is on top, where the control block sits) is not described in text on its site.

## Which settings are always visible and which are behind a click?

### Takeaway
Always visible: run/stop, the tuned or centre frequency (SDR) or timebase and trigger summary (scope), device status, and display scaling. One click away: per-channel settings (click the channel's box), device/hardware settings (gear or flyout), measurements and cursors (side panel or toolbar toggle). Two or more clicks away: FFT window type, colour maps, calibration, probe definitions.

### Cited Findings

**Always visible**
- SDR++ top bar: play/stop, volume, frequency digits, tuning mode, SNR meter; Zoom/Min/Max sliders at the right of the plot. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR#: play/stop, source drop-down, frequency digits, volume; Zoom/Contrast/Range/Offset sliders. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)
- PicoScope 7: timebase ("Scope") and trigger control boxes at the top; channel lozenges; the running/stopped button. (search summary for the first item) — [element14 Workbench Wednesdays 86](https://community.element14.com/challenges-projects/element14-presents/workbenchwednesdays/w/documents/71842/hands-on-with-picoscope-7-pico-technology-s-latest-oscilloscope-software----workbench-wednesdays-86); [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php)
- Tektronix: Horizontal, Trigger and Acquisition each have a permanently shown system badge with the current values; channels have badges. — [Tektronix 5 Series manual p.25](https://www.manualslib.de/manual/854375/Tektronix-5-Serie.html?page=25)
- PulseView toolbar: number of samples and sample rate are always shown as toolbar controls. — [PulseView manual, acquisition](https://sources.debian.org/src/pulseview/0.4.2-5/manual/acquisition.txt)
- WaveForms scope: the trigger options sit to the right of the Single and Run buttons; Condition and Level drop-downs describe the trigger event. (search summary) — [Digilent: Using the Oscilloscope](https://digilent.com/reference/test-and-measurement/guides/waveforms-oscilloscope)
- SDRangel device window: start button with the receiver bandwidth shown just below it, main dial for centre frequency; each channel window has its own offset dial and shows the absolute channel frequency in its bottom-left corner. — [SDRangel Quick start](https://github.com/f4exb/sdrangel/wiki/Quick-start)

**One click**
- PicoScope 7: click the Trigger control to open the Trigger panel (Mode, Source, Pre-trigger, Type, type-specific options such as Threshold and Direction); click a channel lozenge for Channel options. — [Pico: Trigger](https://www.picoauto.com/library/picoscope/trigger); [Pico: Channel options](https://www.picoauto.com/library/picoscope/channel-options)
- PicoScope 7: a "More" panel is displayed to the right; starred controls can be moved to the main menu panel ("Move features you use most often to the Main Menu Panel"). — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php)
- Tektronix: "You can open configuration menus by double-tapping on badges, screen objects, or screen areas." — [Tektronix 5 Series manual p.25](https://www.manualslib.de/manual/854375/Tektronix-5-Serie.html?page=25)
- SDR#: hardware settings (RF gain, sample rate) are in a separate window behind the cog button. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)
- Saleae Logic 2: device settings (channels on/off, sample rate) in a flyout from the top left; Saleae said it wanted to "elevate the device settings above the rest of the application features" and that the button is now the largest item in the application. — [Saleae forum, Logic 2.4.11](https://discuss.saleae.com/t/logic-2-4-11/2520)
- Saleae Logic 2: clicking the connection-status button shows device type, serial number and calibration status. — [Saleae: Navigating the Software](https://www.saleae.com/support/logic-software/viewing-and-analyzing-data/navigating-the-software)
- PulseView: device-specific settings and channel settings are two toolbar buttons that open pop-ups; per-channel trigger is set from the signal label. — [PulseView manual, acquisition](https://sources.debian.org/src/pulseview/0.4.2-5/manual/acquisition.txt)
- WaveForms: the FFT view is opened from the scope's View menu (View -> FFT), with its own Start/Stop/Top/Bottom settings. (search summary) — [Digilent: Measuring harmonics](https://digilent.com/reference/test-and-measurement/analog-discovery-2/demos/measuring-harmonics)

**Deeper**
- SDR++ Display module: Show waterfall, Full waterfall update, FFT Hold and FFT Hold Speed and other FFT/waterfall options live in the side menu, not on the top bar. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDRangel spectrum: markers, measurements, calibration and display settings each open a dialog from the "miscellaneous" block; the Min/Std/All selector hides whole control blocks. — [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md)
- CubicSDR: manual gain sliders appear only when Automatic Gain is turned off. — [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html)
- PicoScope 7 Trigger panel: the trigger type is shown as one line; a "Change type" icon opens a separate Trigger type dialog with an icon per type. — [Pico: Trigger](https://www.picoauto.com/library/picoscope/trigger)

**Measurements and cursors**
- PulseView cursors: toggled by a toolbar button; shown as two blue flags in the time scale; the label between them shows time distance, frequency and sample count, configurable by right-click; dragging the label moves both. Markers are created by double-clicking the time scale. — [PulseView manual, analysis](https://sources.debian.org/src/pulseview/0.4.2-5/manual/analysis.txt)
- BenchVue: measurements and cursor readouts appear next to the chart; statistics in a collapsible table below the chart (^ / v icon in its title bar); cursor modes Off, Manual, Measurement, Track Waveform, X Only, Y Only. — [Keysight BenchVue help](https://helpfiles.keysight.com/Standalone_BenchVueSoftware_PW_HelpFiles/PWScopeApp/Content/GUI/Instrument%20Settings/Instrument%20Settings%20Panel.htm)
- Tektronix: each measurement is a badge in the Results Bar whose default readout is the mean value; double-tap opens its configuration; flick it off the screen to delete. — [Tektronix 5 Series manual p.25](https://www.manualslib.de/manual/854375/Tektronix-5-Serie.html?page=25)
- SDRangel: Shift + left click sets a marker (two allowed; the second shows the difference from the first); right click removes the last, Shift + right click removes all; the measurements table can be placed left, right, top or bottom of the plot with a splitter. — [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md)
- SDR++: hovering the VFO band with Ctrl pressed shows frequency, bandwidth, bandwidth lock and live SNR. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)

### Inferences
- The rule the tools follow: a value that changes what you are looking at (frequency, span/timebase, level/range, trigger, gain) is visible without opening anything; a value that changes how it is processed or drawn (window, averaging, colours, calibration) sits in a group that is closed by default.
- Showing the current value on the closed control (Tek badges, PicoScope lozenges and trigger box, PulseView toolbar) removes the need to open the panel just to read a setting.
- Conditional controls (CubicSDR manual gain only when AGC is off) keep the panel short.

### Gaps
- Which SDR++ / SDR# side-menu groups are expanded by default is not stated in the sources read.
- WaveForms measurement and cursor presentation could not be sourced (site blocked).

## How do they keep the plot visible while settings are edited?

### Takeaway
Four techniques recur: settings open as a panel or flyout beside the plot, not as a modal page; the panel closes on a click outside; many values are edited directly on the plot (drag a marker, scroll a digit); and one key or button hides all chrome.

### Cited Findings
- PicoScope 7: "If you click outside the Settings Panel, e.g. on the display area, the panel will disappear", described as "the easiest method to regain the screen space used by any open panel"; side panels can be moved to the left or right. — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php)
- PicoScope 7: "Use F11 to toggle Full-Screen Mode for the Waveform Area." — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php)
- PicoScope 7: a yellow diamond on the graph shows trigger threshold and pre-trigger and can be dragged to change both. — [Pico: Trigger](https://www.picoauto.com/library/picoscope/trigger)
- BenchVue: trigger level can be typed in the Level field or set by dragging the trigger reference indicator at the right of the trace display. — [Keysight BenchVue help](https://helpfiles.keysight.com/Standalone_BenchVueSoftware_PW_HelpFiles/PWScopeApp/Content/GUI/Instrument%20Settings/Instrument%20Settings%20Panel.htm)
- SDR++: one button hides the whole side menu; F11 toggles full screen; Home toggles the waterfall. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR++: tune by clicking the spectrum or waterfall, by dragging the frequency scale, or by dragging the VFO band; change filter width by dragging the edge of the VFO band. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- Gqrx: F11 full screen; filter width with Ctrl + wheel over the grey band, offset with Shift + wheel, or drag the band's edge. — [Gqrx kbd-shortcuts.txt](https://sources.debian.org/src/gqrx-sdr/2.17.6-2/resources/kbd-shortcuts.txt); [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips)
- CubicSDR: a status display shows a tip for whatever element is hovered; values are edited in place (hover + SPACE opens a small input dialog). — [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html)
- SDRangel: the control area under the spectrum reflows from 1 to 5 lines with width, and a Min/Std/All selector shrinks it. — [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md)
- Saleae Logic 2: device settings became a flyout (2.4.11); Saleae staff stated "Efficient use of vertical space is very important for us" and planned to make "Fit all Rows to Window Height" the automatic default. — [Saleae forum, Logic 2.4.11](https://discuss.saleae.com/t/logic-2-4-11/2520)
- Tektronix: configuration menus open from a double-tap on a badge and act on the selected item, while the badge keeps showing the current values. — [Tektronix 5 Series manual p.25](https://www.manualslib.de/manual/854375/Tektronix-5-Serie.html?page=25)

### Inferences
- None of the tools read uses a separate full-page "settings" screen for acquisition values. Settings pages exist only for application preferences (theme, start-up behaviour).
- Vertical space is treated as scarcer than horizontal space: side panels and edge strips are accepted, extra horizontal toolbars are the change users pushed back on (see complaints).

### Gaps
- Whether PicoScope 7 panels overlay the plot or shrink it is not stated in text; the phrase "regain the screen space used by any open panel" suggests they take space from the plot, but this is not confirmed.

## What do they do at start-up: connect, auto-run, or wait?

### Takeaway
Scope and logic tools connect by themselves and fall back to a demo/simulated device when no hardware is found, so the screen is never empty. SDR receivers pick the last or chosen source but wait for the user to press play; auto-start is an opt-in flag.

### Cited Findings
- PulseView: when no earlier session is restored "it will come up with a session that has the demo device selected". A USB device session is reopened on the next launch; serial and Ethernet sessions are not. The `-d` option scans for a device at start. — [PulseView manual, acquisition](https://sources.debian.org/src/pulseview/0.4.2-5/manual/acquisition.txt)
- PulseView: if the device is not in the selector list, "Connect to Device" opens a scan dialog (driver, interface, scan, pick from the result list). — [PulseView manual, acquisition](https://sources.debian.org/src/pulseview/0.4.2-5/manual/acquisition.txt)
- Saleae Logic 2: with no device connected, the Start button "will generate simulation data as if a logic analyzer was collecting real world data"; a device list at the bottom left shows whether a device is connected. — [Saleae: Navigating the Software](https://www.saleae.com/support/logic-software/viewing-and-analyzing-data/navigating-the-software); [Saleae forum, Logic 2.4.11](https://discuss.saleae.com/t/logic-2-4-11/2520)
- PicoScope 7: without hardware a dialog offers a Demo Device ("Select the Demo Device and click OK"); with a scope attached "it may start up automatically"; the run button is green while running and red when stopped; a setting chooses whether to start from the last session. — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php)
- Keysight InfiniiVision: Run is the default mode; Run/Stop toggles continuous acquisition; Single captures one waveform. (search summary) — [Keysight 1000 X-Series user guide](https://people.ece.ubc.ca/eng-services/files/manuals/Man_DSO_KEY-EDUX1052G.pdf)
- SDR++: the user picks the receiver type in the Source module (drop-down), then "You can now use the play button to start receiving. On its first run, SDR++ should open in the FM broadcast band." A device plugged in later needs the "Refresh" button. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR++: `--autostart` — "Autostart the SDR when SDR++ starts up. This may be useful for those using SDR++ as a permanent display. It will only work for sources that do not require connection prior to starting." — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR++ missing device: an SDRplay receiver whose service is not running "will not appear in the list of sources, or you may get a message that no device was found"; the manual's remedy is to wait and press Refresh. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- Gqrx: the first window to appear is the I/O device configuration dialog; the user checks the Device line and clicks OK, then presses the start/stop button (Ctrl+D). — [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips); [Gqrx kbd-shortcuts.txt](https://sources.debian.org/src/gqrx-sdr/2.17.6-2/resources/kbd-shortcuts.txt)
- SDRangel: starts with an empty workspace; the user clicks the antenna icon, picks a device in a "Choose a receiving device..." dialog, then presses the device window's start button. The arrangement is saved and restored as the default configuration; `--scratch` starts clean. — [SDRangel Quick start](https://github.com/f4exb/sdrangel/wiki/Quick-start)
- SDR#: the user selects the source in a drop-down and presses Play; the guide's first steps after opening are to raise RF gain from zero in the configure menu and to lower the Range slider. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)

**Run / Single / Stop presentation**
- One toggle button whose icon changes: SDR++ (play triangle becomes a white square stop), Gqrx, SDR#, HDSDR (F1 "Start/Stop HDSDR"). — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf); [HDSDR keyboard shortcuts](https://hdsdr.de/hdsdr_keyboard_shortcuts.htm)
- Colour as state: PicoScope 7 green = running, red = stopped. — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php)
- Separate Single and Run buttons: WaveForms ("The Single button can be used to capture a buffer of data based around the first occurrence of a pre-defined trigger"; a Control menu repeats Single/Stop/Run and lists their hotkeys). (search summary) — [Digilent: Using the Oscilloscope](https://digilent.com/reference/test-and-measurement/guides/waveforms-oscilloscope)
- Run mode folded into trigger mode: PicoScope 7 trigger modes Auto, Repeat, Single. — [Pico: Trigger](https://www.picoauto.com/library/picoscope/trigger)
- Space bar toggles acquisition in PicoScope 7 and PulseView. — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php); [pulseview(1) man page](https://man.archlinux.org/man/pulseview.1.en)
- Stopping keeps the data: Saleae — a capture stopped early keeps the data up to that point. — [Saleae: Navigating the Software](https://www.saleae.com/support/logic-software/viewing-and-analyzing-data/navigating-the-software)
- SDRangel has a second, display-only play/pause on the spectrum, separate from the device start button. — [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md)

### Inferences
- Three start-up behaviours exist: (a) connect and run (bench scopes, PicoScope with hardware), (b) connect and wait for Start (Saleae, PulseView, SDR++, SDR#), (c) ask first (Gqrx dialog, SDRangel empty workspace). Reviews rank (c) as the least friendly (see complaints).
- A demo or simulated source when hardware is absent is standard in the scope/logic tools (PicoScope, Saleae, PulseView) and absent in the SDR tools, which show an empty list plus a Refresh button instead.
- Restoring the last session/device is the default in PulseView (USB), SDRangel and optional in PicoScope 7.

### Gaps
- WaveForms start-up (Device Manager dialog, demo devices) could not be sourced because Digilent's site blocked fetches; the only cited fact is that a Device Manager exists under the Device menu ([Digilent WaveForms reference manual](https://digilent.com/reference/software/waveforms/waveforms-3/reference-manual), search summary).
- CubicSDR's start-up device dialog and HDSDR's first-run behaviour are not described in the pages read.
- Whether SDR# or SDR++ show an explicit error banner when the selected device disappears mid-run was not found.

## What do users and reviewers complain about in these GUIs (so it can be avoided)?

### Takeaway
The recurring complaints are: moving the start button, toolbars that eat vertical space, a side panel that can show only one thing at a time, too many clicks and missing keyboard shortcuts, slow or unpredictable zoom, settings that cannot be found, and multi-window layouts that need several steps before any signal appears.

### Cited Findings

**Saleae Logic 2**
- 2.4.11 added a top-centre toolbar and moved the capture button there; users: "I am not a big fan of the new toolbar eating vertical space"; "It messes with my muscle memory!"; "Vertical space is much more important than any possible gain from relocating the buttons"; several reverted to 2.4.10; one asked to "please move it back to top-right corner" and to restore green Start / red Stop. — [Saleae forum, Logic 2.4.11](https://discuss.saleae.com/t/logic-2-4-11/2520)
- The same release split timing markers, measurements and notes into separate sidebar sections to fix sizing problems; staff acknowledged the drawback that they can no longer be viewed at the same time. — [Saleae forum, Logic 2.4.11](https://discuss.saleae.com/t/logic-2-4-11/2520)
- Duplicate icons (toolbar plus sidebar) were called confusing; users asked for a single command area. (search summary) — [Saleae forum, Logic 2.4.14](https://discuss.saleae.com/t/logic-2-4-14/2746/3)
- "Logic 2 UX is a regression from Logic 1": "The right panel only shows one thing at a time (analyzers, measurements, timing markers)"; "The scroll zoom is really slow now"; "you have to individually click every channel"; Enter no longer saves and closes the analyzer dialog; ESC and DEL behave inconsistently; drag-to-zoom needs repeating; "W and S zoom about the middle of the screen rather than where the cursor is"; no mouse panning while placing a marker. Staff agreed to adjust wheel sensitivity and called the drag-to-zoom bug "super annoying". — [Saleae forum, Logic 2 UX regression](https://discuss.saleae.com/t/logic-2-ux-is-a-regression-from-logic-1/2752)
- At minimum window height the Notes and menu icons get hidden. (search summary) — [Saleae forum, Logic 2.4.11](https://discuss.saleae.com/t/logic-2-4-11/2520/18)

**PicoScope 7**
- A reviewer "spent the best part of half an hour trying to locate where the spectrum settings were" and said the manual did not help. (search summary) — [element14: PicoScope 7, overall I am impressed](https://community.element14.com/technologies/test-and-measurement/b/blog/posts/picoscope-7-overall-i-am-impressed-but-what-s-your-opinion)
- Forum user: "The user interface in Version 7 looks very pretty to the non-scope user but is difficult and slow for someone who has been using oscilloscopes (digital, analog and usb) for decades"; the post lists missing analog trace names and keyboard shortcuts. (search summary; page returned 403 to direct fetch) — [Pico forum: PicoScope 7 suggestions](https://www.picotech.com/support/viewtopic.php?t=42303)
- Lag with filters and math channels reported by one user; another reported newer builds faster. (search summary) — [Pico forum: Why PicoScope 7 Automotive is so slow](https://www.picoauto.com/support/viewtopic.php?t=23726)
- Selecting a 10:1 attenuator left limited range choices compared with the x10 option of PicoScope 6; staff promised changes to make it clearer. — [Pico forum: PicoScope 7 feedback](https://www.picoauto.com/support/viewtopic.php?t=22199)
- Praise for the redesign: larger controls suit touchscreens where "hitting those tiny icons in Picoscope 6 was tricky without a mouse"; PicoScope 6 feedback had asked for a clearer, less cluttered display. (search summary) — [Pico forum: PicoScope 7 Automotive Software](https://www.picoauto.com/support/viewtopic.php?t=22097)

**SDR software**
- SDRangel: "can feel overwhelming if you only want to listen to FM radio or airband", "Requires more time to learn", "Not always the fastest path for simple listening". — [sdrstore.eu comparison](https://www.sdrstore.eu/sdrplusplus-vs-sdrsharp-vs-sdrangel-which-sdr-software/)
- SDRangel: "there are many steps between selecting your sampling device, finding the right frequency, and decoding a signal"; the project itself says it is "intended for the power user". (search summary) — [Linux Magazine FOSSPicks](https://www.linux-magazine.com/Issues/2020/235/FOSSPicks/(offset)/18); [SDRangel GitHub](https://github.com/f4exb/sdrangel)
- SDR++: "designed to be fast, lightweight, and easy to use without feeling overloaded"; first session is "connect the device, pick the frequency, adjust gain, and see signals". — [sdrstore.eu comparison](https://www.sdrstore.eu/sdrplusplus-vs-sdrsharp-vs-sdrangel-which-sdr-software/)
- SDR#: "plugin setup and driver details can sometimes confuse new users". — [sdrstore.eu comparison](https://www.sdrstore.eu/sdrplusplus-vs-sdrsharp-vs-sdrangel-which-sdr-software/)
- SDR#: RF gain starts at zero and is hidden behind the cog button; the standard guide's first instruction is to raise it. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)
- SDR++: End toggles play/stop but "In Linux this may close SDR++"; on Android, tapping small menu and waterfall targets needs precision. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDRuno: forum users call it not user friendly. (search summary) — [SDRplay forum: SDRuno frustration](https://www.sdrplay.com/community/viewtopic.php?p=7518)

### Inferences
- Avoid: relocating run/stop between releases; adding a second horizontal bar above the plot; a side panel where measurements, markers and decoders exclude each other; the same command in two places; zoom that centres on the window instead of the pointer; dialogs that ignore Enter/Esc; a key default (gain 0) that shows an empty plot.
- Keep: a start path of at most "pick device, press start"; a visible reason when nothing is shown; large click targets; keyboard shortcuts for run/stop and zoom.
- The sdrstore.eu comparison is a shop blog and the other 2026 "best SDR software" roundups found look like SEO pages; their rankings are opinion. The Saleae and Pico forum posts are first-hand user reports.

### Gaps
- No usability study or survey with numbers was found for any of these tools; all evidence is forum posts and reviews.
- No reliable complaint threads were found for WaveForms, PulseView, Gqrx, CubicSDR, HDSDR or bench spectrum analyzer GUIs within the searches made.
- The element14 review pages timed out on direct fetch, so their detailed pros and cons are only known from search summaries.

## Cross-cutting details: number entry, units, mouse and keyboard on the plot

### Takeaway
Frequency is entered through a per-digit display (click top/bottom half, wheel over a digit, type over it) in every SDR tool; zoom is the mouse wheel over the plot; dragging something on the plot edits the matching value; Space or one function key is run/stop.

### Cited Findings

**Number entry and units**
- SDR++ frequency selector: wheel over a digit; click the upper part of a digit to add 1, the lower part to subtract 1; hover the largest digit to change and type the whole frequency; left/right arrows move between digits, up/down change them. Groups are separated by decimal points (93.200.000 = 93.2 MHz). — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDR#: four groups of three digits (GHz, MHz, kHz, Hz); "click on the tops and bottoms of each individual number", or wheel over a digit. — [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/)
- Gqrx: wheel over a digit, click upper/lower part, or Up/Down keys; key F focuses the frequency controller. — [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips); [Gqrx kbd-shortcuts.txt](https://sources.debian.org/src/gqrx-sdr/2.17.6-2/resources/kbd-shortcuts.txt)
- CubicSDR: hover a value and press SPACE (or just type a digit) to open an input dialog; accepts Hz, KHz, MHz, GHz suffixes; with no suffix the number is MHz unless above 3000, then Hz; right-click on a tuning-bar digit sets the snap step. — [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html)
- SDR++ sliders: Tab moves between slider controls so a figure can be typed into the box, Enter applies, Shift+Tab goes back. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- SDRangel: rotary-style dials for centre frequency and channel offset; hovering the offset label shows the valid range. — [SDRangel Quick start](https://github.com/f4exb/sdrangel/wiki/Quick-start)
- Saleae Logic 2: a time-scale control sets an exact time value per 100 pixels as an alternative to wheel zoom. — [Saleae: Navigating the Software](https://www.saleae.com/support/logic-software/viewing-and-analyzing-data/navigating-the-software)
- SDR++ levels are in dBFS, stated as uncalibrated and relative to full scale; the SNR meter is explicitly "not a calibrated S-meter". — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- HDSDR: quick tune by typing kHz and Enter; numeric keypad entry. (search summary) — [G4ZFQ: Installing and using HDSDR](https://www.sites.google.com/site/g4zfqradio/installing-and-using-hdsdr)

**Mouse on the plot**
- Wheel = zoom: PulseView (wheel or pinch), CubicSDR (wheel or up/down arrows), Gqrx (wheel stretches the display; drag the frequency scale to stretch), SDRangel (wheel zooms the frequency axis 1x to 10x in 0.5 steps; wheel over the power scale changes the range). — [PulseView manual, analysis](https://sources.debian.org/src/pulseview/0.4.2-5/manual/analysis.txt); [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html); [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips); [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md)
- Wheel = tune (exception): in SDR++ the wheel over spectrum or waterfall tunes by the snap interval; zoom is a slider. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf)
- Click = tune; drag the band = move it; drag the band edge = change bandwidth: SDR++, SDR#, CubicSDR, Gqrx. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf); [rtl-sdr.com SDR# Users Guide](https://www.rtl-sdr.com/sdrsharp-users-guide/); [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html)
- Drag the axis = pan: SDR++ (drag the frequency scale), CubicSDR (drag left/right on the main spectrum tunes centre frequency; right-drag adjusts visual gain; right-click resets it and clears peak hold). — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf); [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html)
- Drag the trigger marker: PicoScope 7 yellow diamond (threshold and pre-trigger), BenchVue trigger reference indicator. — [Pico: Trigger](https://www.picoauto.com/library/picoscope/trigger); [Keysight BenchVue help](https://helpfiles.keysight.com/Standalone_BenchVueSoftware_PW_HelpFiles/PWScopeApp/Content/GUI/Instrument%20Settings/Instrument%20Settings%20Panel.htm)
- Reset buttons next to the plot: Gqrx zoom "R" (reset), "C" (centre on original frequency), "D" (centre on demodulator); squelch "A" sets the level from the current noise. — [Gqrx practical tricks and tips](https://gqrx.dk/doc/practical-tricks-and-tips)
- Auto controls: SDRangel Autoscale in the scaling block; Keysight Auto Scale sets vertical, horizontal and trigger in one press and can be undone; BenchVue has Auto Scale and Default Setup at the top of its settings panel; PulseView zoom-to-fit (key F) with an "always zoom-to-fit during acquisition" option. — [SDRangel spectrum.md](https://github.com/f4exb/sdrangel/blob/master/sdrgui/gui/spectrum.md); (search summary) [Keysight Infiniium help: Auto Scale](https://helpfiles.keysight.com/csg/d9300a/Help/Infiniium-UG/Content/Topics/Home/Front_Panel/autoscale.htm); [Keysight BenchVue help](https://helpfiles.keysight.com/Standalone_BenchVueSoftware_PW_HelpFiles/PWScopeApp/Content/GUI/Instrument%20Settings/Instrument%20Settings%20Panel.htm); [PulseView manual, acquisition](https://sources.debian.org/src/pulseview/0.4.2-5/manual/acquisition.txt)

**Keyboard**
- Run/stop: Space (PicoScope 7, PulseView), End (SDR++), Ctrl+D (Gqrx), F1 (HDSDR). — [Pico Automotive SA training page](https://www.pico-automotive.co.za/demo/pico-setup.php); [pulseview(1) man page](https://man.archlinux.org/man/pulseview.1.en); [SDR++ User Guide](https://www.sdrpp.org/manual.pdf); [Gqrx kbd-shortcuts.txt](https://sources.debian.org/src/gqrx-sdr/2.17.6-2/resources/kbd-shortcuts.txt); [HDSDR keyboard shortcuts](https://hdsdr.de/hdsdr_keyboard_shortcuts.htm)
- Full screen: F11 in PicoScope 7, SDR++ and Gqrx. — same sources as above
- Tune: left/right arrows by the snap step (SDR++, CubicSDR; Shift speeds up in CubicSDR); Ctrl+Up/Down tune and Ctrl+Left/Right LO in HDSDR. — [SDR++ User Guide](https://www.sdrpp.org/manual.pdf); [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html); [HDSDR keyboard shortcuts](https://hdsdr.de/hdsdr_keyboard_shortcuts.htm)
- Zoom: Ctrl +/- and F (fit) in PulseView; Ctrl +/- and Ctrl+Del (reset) in HDSDR; up/down arrows in CubicSDR. — [pulseview(1) man page](https://man.archlinux.org/man/pulseview.1.en); [HDSDR keyboard shortcuts](https://hdsdr.de/hdsdr_keyboard_shortcuts.htm); [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html)
- Single-letter mode keys: Gqrx (A = AM, N = NFM, W = WFM, S = LSB ...), CubicSDR (A, F, L, U), HDSDR (Ctrl+A/C/F/L/U). — [Gqrx kbd-shortcuts.txt](https://sources.debian.org/src/gqrx-sdr/2.17.6-2/resources/kbd-shortcuts.txt); [CubicSDR manual](https://cubicsdr.readthedocs.io/en/latest/application-window.html); [HDSDR keyboard shortcuts](https://hdsdr.de/hdsdr_keyboard_shortcuts.htm)
- Cursors: PulseView C toggles cursors, 1 / 2 attach the left / right cursor to the mouse. — [pulseview(1) man page](https://man.archlinux.org/man/pulseview.1.en); [PulseView manual, analysis](https://sources.debian.org/src/pulseview/0.4.2-5/manual/analysis.txt)
- Recording: Gqrx R starts/stops audio recording, Ctrl+I opens the I/Q recorder, Ctrl+W saves the waterfall as an image, Delete clears the waterfall. — [Gqrx kbd-shortcuts.txt](https://sources.debian.org/src/gqrx-sdr/2.17.6-2/resources/kbd-shortcuts.txt)

### Inferences
- A web tool can adopt without conflict: wheel = zoom at the pointer, drag = pan, click = place/tune, drag marker = edit trigger level or band, Space = run/stop, F = fit, F11 or a button = hide panels.
- Frequency entry needs two paths: per-digit stepping for small moves and typed entry with unit suffixes for jumps; CubicSDR's suffix rule shows the ambiguity a bare number creates.
- Wheel meaning differs between SDR++ (tune) and the rest (zoom); zoom at the pointer is the majority behaviour and the one Saleae users demanded.

### Gaps
- Engineering-notation entry on scopes (typing "10m", "2.5k"), stepper 1-2-5 sequences, and on-screen knobs are standard on WaveForms and bench instruments but no fetched source documents them; this is not cited here.
- Bench spectrum analyzer data entry (keypad plus unit keys, knob stepping) could not be sourced because the R&S and Keysight manuals were not retrievable.
- Mouse conventions for HDSDR and SDR# beyond those listed were not found in text form.
