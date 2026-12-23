# Feature matrix

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/openhdl-designer/docs/FEATURE_MATRIX.md. Do not edit here. -->
!!! info "This page belongs to OpenHDL Designer"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/FEATURE_MATRIX.md`](https://github.com/xsession/openhdl-designer/blob/6a11af9067034326b89974d7e1a977947f538850/docs/FEATURE_MATRIX.md). To change it, change it there.


## Implemented in this repository

Model and generation
- Versioned schema v2, migration from schema v1, validation and stable IDs
- Hierarchical modules, ports, buses, instances, nets, parameters/generics and source anchors
- Components with VLNV, bus interfaces (master, slave, mirrored, system, monitor), port maps, memory maps, address blocks, registers, bit fields, address spaces, file sets
- Built-in bus definitions: clock, reset, interrupt, APB4, AXI4-Lite, AXI4-Stream, Wishbone, Avalon-MM, UART, SPI, I2C, GPIO; own bus definitions
- Bus interconnections expanded to nets at generation
- FSM and truth-table models with synthesizable generation
- Structural SystemVerilog/Verilog and VHDL generation
- Register bank (SystemVerilog; APB4, AXI4-Lite, Wishbone, Avalon-MM), C header, Markdown register page
- Testbench generation (clock, reset, stimulus list, VCD dump)
- Constraint writers: QSF, SDC, XDC, PCF, LPF, UCF, CST, PDC, and readers for all of them
- Projects of Vivado, ISE, Quartus Prime, Diamond and Radiant: import and export; the exported scripts were checked against the documented commands, not in the vendors' tools
- IP-XACT 1685-2014 export of components, designs, bus and abstraction definitions; import of 2009, 2014 and 2022 documents
- Integrity checks: bus and mode compatibility, port maps, fan-out, address and field overlaps, pin clashes

Workbench
- Library, component editor, design diagram, memory designer, pin planner with package view, HDL view, simulation with wave window, build flow with summary and netlist viewer
- State machines in CHSM's notation: drawing and linear outline, automatic arrangement and routing, checks (names, unreachable states, dead transitions); SystemVerilog with entry, do, exit and transition actions (one level of states; not in VHDL)
- Resizable and closable panes with remembered sizes, layout for narrow and low windows, navigator filter and folding
- Undo/redo, light and dark theme, messages dock, local autosave, server-side projects

Flows (with OSS CAD Suite)
- Debug sessions: emulator (decoded iCE40 image, ECP5, Artix-7 or Spartan-7 image through fpga_emulator, or the generated HDL, as a stepped co-process with live pins and waves) and hardware (openFPGALoader, cable and serial port detection)
- Debug models: decoded image, synthesised netlist on the family's cell models (Spartan-6, 7-series, Gowin), generated HDL; the first that the device allows
- Debug SPI master: frames sent on four pins of the running design, answers logged
- Debug probe: generated serial bridge around the top unit to read pins and force inputs on the device
- Simulation: Icarus Verilog, Verilator
- Elaboration and synthesis: Yosys for iCE40, ECP5, Gowin, Xilinx, Intel families
- Place and route and bitstream: nextpnr and icepack/ecppack for iCE40 and ECP5; nextpnr-xilinx and the X-Ray tools for Artix-7 and Spartan-7 (openXC7 package)
- Device and pin lists: icestorm chip database (iCE40), Trellis database (ECP5), Project Combine bond tables (Spartan-6), Project X-Ray package tables (Artix-7, Spartan-7)

Other
- Browser/Docker application and persistent `./data` storage
- VS Code custom editor, HDL import, generation command, CodeLens
- Windows/Linux CMake launcher boundary for the Cherry native host

## Limits

- The hardware target was written against openFPGALoader and the probe protocol and checked in simulation; no board was programmed during development
- The probe reaches the pins of the top unit only: no internal signals, no register access, no trigger or capture memory
- The emulator is an event simulator: small designs run at about a hundredth of real time, and it has no analogue or timing model
- The image model covers iCE40 logic, carry, registers and block RAM; PLLs and other hard blocks fall back to the HDL model
- The serial link of the probe uses `stty` and a device file, so it works on Linux and macOS, not on Windows
- VHDL is generated, but the simulation and synthesis flows run the SystemVerilog output only
- IP-XACT documents are not validated against the schema; vendor extensions, views, generators chains and configurable elements are not kept
- The register bank ignores byte strobes: a write stores the whole register
- Devices other than iCE40, ECP5, Spartan-6, Artix-7 and Spartan-7 get a generic package drawing without pin functions; give the pin names by hand or import a pin file
- No place and route for Intel parts or for Xilinx parts other than Artix-7 and Spartan-7 (Spartan-6 among them): synthesis stops at the netlist and the constraints are exported for the vendor tool
- The memory designer follows a master through one bridge
- The wave window reads VCD only (no FST), and has no signal forcing
- The netlist viewer draws the elaborated design before technology mapping
- No full IEEE grammar parsing; HDL import reads module and entity headers
- No timing analysis beyond the Fmax that nextpnr reports; no CDC/RDC, no formal flow in the UI
- No vendor encrypted IP, proprietary project files or commercial simulator integration
