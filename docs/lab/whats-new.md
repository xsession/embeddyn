# What is new in the Lab

What was added to the Lab in December 2026 and January 2027, by what you can do with it. Each part links to its page.

| New | In one line | Where |
|---|---|---|
| **Gears and pulleys** | gears, racks, planetary sets and belts that run together; teeth for a speed; STL, STEP, DXF and SVG | [Gears](gears.md) |
| **Mechanical watch** | train, lever escapement, balance and springs that run; rate, amplitude and power reserve; the stress in each part, from a tooth to the balance in a fall; listens to a real watch; STL, STEP, DXF and SVG | [Watch](watch.md) |
| **Laser cutter** | draw, import, engrave pictures, test cards, preview with times, and run a GRBL machine | [Laser](laser.md) |
| **3-D printing slicer** | OrcaSlicer behind a page of the Lab: 1,248 printer profiles, painting, layers, and sending to Klipper, OctoPrint and PrusaLink | [Slicer](slicer.md) |
| **Debug the FPGA** | hold the emulated FPGA at any clock, watch all its signals, step through the C program of a processor inside it, also from GDB and VS Code | [FPGA debug](fpga-debug.md) |
| **The source of a firmware part** | right button › **Edit the source in VS Code** or **Open in the pin configurator**; also in its properties | [Firmware](firmware.md#the-source-of-a-program) |
| **Close** | closes the project; the Lab stays empty, also the next time it starts | [Finding your way](index.md#finding-your-way) |
| **Source of the examples** | every complete project has the source of its firmware and `firmware/build.sh` | `examples/mechatronics/projects` |
| **Program a board there** | an ESP8266 or an nRF52840 SuperMini at another computer, step by step | [Hardware at another computer](stations.md#put-a-program-on-an-esp8266-there) |
| **Modules** | install only what you want to do; the Lab shows only those tabs | [Choose what you install](../getting-started/modules.md) |
| **Names in the left bar** | the button at its top shows the names beside the symbols, in the Lab and its tools | [Finding your way](index.md#finding-your-way) |
| **Plugins** | add parts, simulators, workspaces, checks, AI tools and commands without changing embeddyn | [Plugins](../guides/plugins.md) |
| **Machines** | a walking robot cat, a 3-D printer and a laser cutter, on video | [Machines](../machines/index.md) |
| **A bad spool** | print with filament that is damp, full of bubbles, too thick or stuck, and see whether Klipper notices | [The 3-D printer](../machines/printer/index.md#print-with-a-bad-spool) |
| **Disc writer** | burn CDs, DVDs and Blu-rays in an emulated writer, zoom to the marks, lend the drive to programs | [Disc](disc.md) |
| **Floppy drive** | floppies with real tracks: files, damage, the magnetisation up close, the drive for programs, virtual machines and the desktop | [Floppy](floppy.md) |
| **Actuators and drivers** | 18 motors and actuators with driver and supply, ready wired, and the mistakes that destroy them | [Actuators](actuators.md) |
| **Identify** | measure a real motor, gearbox, servo or belt, or fit it to a recording, and get its model | [Identify a real actuator](identify.md) |
| **Antenna designer** | an antenna from its sizes or wire by wire: match, beam, tuning, and a part with a 3-D body that sends to and hears others | [Antenna designer](antenna.md) |
| **Radar and arrays** | a rotating dish that finds and follows aircraft, a beam-forming array with a null against a jammer, a radar screen, and the pages to design them | [Radar and beam-forming arrays](radar.md) |
| **Cryogenics** | design MRI magnets, dilution refrigerators and cryostats: heat loads, magnet, materials, how to build them; 13 simulated parts, from the cooler to the qubit; a 4 K cryostat with its workshop drawings and the firmware that runs it | [Cryogenics](cryo.md) |
| **Medical scanner** | a dual-head SPECT camera with real firmware: calibration of the centre of rotation, contour following, raw data, and the image calculated from what the firmware reports | [Medical scanner](scanner.md) |
| **Patient table** | a scanner's table with lift and travel, real firmware, and a safety node on a second chip; break brakes and couplings and see who notices | [Patient table](patient-table.md) |
| **CT scanner** | a 16-row helical CT: rotor, generator, table and enable chain with real firmware and Verilog, 20 guards, and the image calculated from what the controllers report | [CT scanner](ct.md) |
| **SPECT/CT scanner** | one table and six controllers for two scanners: the CT corrects the absorption of the gamma image, three capsules align both, and both images are laid over each other | [SPECT/CT scanner](spect-ct.md) |
| **PET scanner** | a ring of 24 detector modules, the pair finder in Verilog, a controller that leaves out dead modules and checks every clock, and an image corrected with a CT | [PET scanner](pet.md) |
| **CT, PET and SPECT in one machine** | seven controllers, one table, one machine log: three images in one frame, a scan viewer with three cuts, and DICOM files for other viewers | [CT, PET and SPECT](whole-scanner.md) |
| **X-ray detectors of real modules** | choose modules of Detection Technology, set how many and how far, and see the picture, the checks and where each number comes from; then use it as a part or in the CT | [X-ray detector of real modules](detectors.md) |
| **CT against a real scanner** | the image calculation reads the raw data of real scanners, the CT scans the accreditation phantom, and a test card shows each value beside its limit and a real scanner | [Is the CT realistic?](ct-phantom.md) |
| **Instruments that fit** | all instruments of a project at once, also on a small display | [Their size](builder.md#the-instrument-editor) |
| **Radio networks** | emulated ESP32, ESP8266 and nRF52840 with working Wi-Fi and Bluetooth, a BLE range test, a mesh of all three, and a map of who hears whom | [Radio networks](radio.md) |
| **LoRa and GPS** | the TTGO LoRa32 (433/470 MHz) and the NEO-6M GPS module, and a tracker made of them that you drag over the map | [LoRa and GPS](lora-gps.md) |
| **Mobile network modems** | the SIM900 and the BG96, with an emulated network for text messages, TCP, HTTP and MQTT | [Modems](modems.md) |
| **Check a KiCad board** | impedance and length matching of fast traces, voltage drop and impedance of the supplies, from a file or straight from KiCad | [Fast signals and supplies](board.md) |
| **USB and USB-C analysers** | what goes over USB, in words, and what a USB-C charger and a device agree on, on the Bench tab | [USB analysers](../services/pyontrust/modules-usb.md) |
| **USB devices of another computer** | plugged in here with one click: both sides are set up by themselves | [Whole USB devices](stations.md#whole-usb-devices) |
| **Belts** | toothed, flat and V-belts and a belt axis that stretch, slip and jump teeth | [Belts](actuators.md#belts) |
| **Parts with pictures** | the library and the catalog show every part in 3-D beside its pins, as cards, details or large icons | [Look through the library](builder.md#look-through-the-library) |
| **Spelling** | the desktop app checks what you write in several languages at once | [Spelling in your languages](settings.md#spelling-in-your-languages) |
| **Machine from CAD** | a printer or a laser cutter from its STEP file and settings, with every microcontroller and FPGA in it | [Import your own machine](../machines/import.md) |
| **Haptic panel** | 64 electroosmotic pumps that firmware shapes into keys and waves | [The haptic panel](../machines/haptic-panel/index.md) |
| **Laptop cooling** | two simulated blowers, heat pipes, and firmware that keeps a gaming laptop cool and quiet | [A quieter laptop](../machines/laptop-cooling/index.md) |
| **Small CNC** | an open-source router whose firmware mills a plate from a block | [The small CNC](../machines/small-cnc/index.md) |
| **3, 4 and 5 axes** | one part milled in seven, two and one clampings, by real firmware | [One part on three mills](../machines/mills/index.md) |
| **Heat, coolant, chips** | what a cut does to part and tool, from foam to titanium, where chips clog, and G-code fitted to it | [Heat, coolant and chips](../machines/mills/index.md#heat-coolant-and-chips) |
| **Gears, ropes, springs** | complex mechanics, with the force and torque in every part of it | [Gears and forces](builder.md#gears-ropes-springs) |
| **Flow solver, checked** | SolidCraft against published numbers | [Guide](../guides/mechanical-multiphysics.md#how-good-is-the-flow-solver) |
| **Add component** | one window for every part, with an editor for each kind | [Builder](builder.md) |
| **System editor** | many parts as one machine, repeated and wired by patterns | [Build a whole machine](builder.md#build-a-whole-machine) |
| **Mechanism editor** | links, joints, drives and contact with the floor | [The mechanism editor](builder.md#the-mechanism-editor) |
| **3-D body editor** | shapes with parameters, constraints and joints | [The 3-D body editor](builder.md#the-3-d-body-editor) |
| **Instrument editor** | front panels of your own | [The instrument editor](builder.md#the-instrument-editor) |
| **Boards that talk** | serial and CAN links between emulated boards | [Design](design.md) |
| **Cables** | between boards, over moving joints, and laid by hand | [Harness](harness.md) |
| **Senses** | camera, ToF camera, lidar, microphone | [A camera, a lidar, a microphone](builder.md#a-camera-a-lidar-a-microphone) |
| **Loads for field studies** | a run as the loads of a heat or flow study; a CT scan and its anode, there and back; the printer's fan from an air flow study | [Guide](../guides/mechanical-multiphysics.md#loads-from-a-run) |
| **Power** tab | where, when and for what a machine needs power, as a tree | [Power](power.md) |
| **Hardware** tab | real boards, chips, serial ports and CAN adapters beside the emulated and simulated ones | [Real hardware](hardware.md) |
| **Hardware at another computer** | boards, debug probes, CAN adapters and instruments of a computer in your VPN, used as if they were here; the **Station ▾** menu shares this one | [At another computer](stations.md) |
| **Hall** tab | a whole production hall over weeks: when the orders are ready, the tools they take, what holds them up; with people who walk, rest and make mistakes, and a heavy hall of large lasers and CNC machines | [Production hall](hall.md) |
| **Drone** tab | a flying school, races, freestyle, track builder and workshop for FPV drones; by gamepad, radio or keys, by your firmware or a learning program | [Drone](drone.md) |
| **Fan** tab | shape blades and chamber of a blower, simulate the noise, let a search find a quieter one | [Quieter fan](fan.md) |
| **Performance** tab | which code runs, how often, and when | [Performance](performance.md) |
| **AI assistant** | explains, wires and runs the open project, with a model on this computer | [AI assistant](assistant.md) |
| **SDR** tab | the radio spectrum with a HackRF One | [SDR](sdr.md) |
| **Computer** tab | temperatures, load, disk space, bad sectors, drivers, health and stability tests of the computer the simulations run on | [Computer](computer.md) |

## Machines at work

[![The robot cat walks to a ball: watch the video](../machines/video/robot-cat-poster.jpg)](../machines/index.md)

**[Watch the three videos](../machines/index.md)**: the robot cat, the printer and the laser cutter.

The [3-D printer](../machines/printer/index.md) and the [laser cutter](../machines/laser-cutter/index.md) work with real firmware: the first runs Klipper and the second
grblHAL, both on an emulated STM32, and what they make lies on their table in the 3-D view.

## Build parts and machines

### One window for every part

**＋ Add component…** holds the library and, on the left, an editor for each kind of part. Choose by what you have in hand: a circuit, a
datasheet, a weight, a firmware file. Checks on the right say what is missing before the part goes onto the schematic.

![Add component: the library, and an editor for every kind of part](../images/lab-add-component.png)

- **Better 3-D pictures.** Parts, modules and boards show their chips, pins, sockets, screws and print, from every side. The
  humanoid, the cat body, the robot arm and the finger of the haptic panel have covers, joint housings, a face and hands; what they weigh is as it was. The picture stays
  clean while you turn it, also in a browser without WebGL.
- **Every part can be changed.** **✎ Change…** opens a placed part in its editor. A ready part stays as it is; you get one of your own.
- **Parameters and formulas** work in every number field: `radius^2 * mass / 2`.

### Whole machines

A leg is a system of joints, a robot a system of legs. Write the leg once and say `4`.

![The system editor with the humanoid robot](../images/lab-system-editor.png)

- **Open ▾ › Complete projects** has these machines ready to run, a touch menu for the T-Beam (ESP32, MPR121), and a
  wireless bridge from RS-232 to Modbus on RS-485 (2 × ESP32).
- **Starts:** humanoid robot, three robot cats, CT scanner twin, 3-D printer, laser cutter, four CNC mills, a crane, an excavator arm, robot arm with firmware, and an empty one.
- **⌂ Whole machine** in the status bar is the tree of all its parts. A click on a subsystem shows only that one: in the schematic, the 3-D
  view, the instruments, the design rule check, **Metrics** and **Runs**.
- **Twin monitor** compares a measured signal with the model and raises an alarm when they part.

![The machine tree of the CT scanner](../images/lab-machine-tree.png)

### Mechanisms and 3-D bodies

The **mechanism editor** makes what moves under load: MuJoCo works out weight, drives, contact and friction. **What it makes** gives a
machine a nozzle or a laser beam. The **3-D body editor** makes what only has to be seen: shapes held by constraints, moved by signals. It also
reads assemblies from STEP, part by part.

Links can be held together by gears, racks, belts, screws, ropes, rods and springs. Arrows and a table show **what each of them bears**, live.

![A crane at work: the force at every tooth and bearing, and the greatest of each](../images/lab-forces.png)

![The 3-D body editor with a robot arm of two links](../images/lab-body-editor.png)

### Instruments

Build a front panel from traces, dials, bars, lamps, spectra and tables, with channels that are calculated (`U*I`). The **LED array** has a
lamp, a label and a time plot for each signal. Every instrument can be resized while the simulation runs: drag its edge.

![The instrument editor with a dashboard for a machine](../images/lab-instrument-editor.png)

## Boards and firmware

- **The properties of a board are a form:** firmware, signals, communication, displays. A **pin map** and a search keep a board with a
  hundred signals readable.
- **＋ CAN, ＋ I2C, ＋ SPI, ＋ LINK** add communication to a placed board without a Renode script.
- **Two boards talk to each other** over a serial line or a CAN bus. The **Analyzer** shows who sent what, and can zoom and filter by sender.
- **Firmware in a machine:** a member of a system can be a board whose program runs in Renode.

## Cables

- **Between boards.** Boards that share a bus get a real cable in the [Harness](harness.md#cables-between-boards) tab, with type, length and BOM line.
- **Plugged by hand.** Drag a plug on the 3-D bench: connectors it fits turn green. See [Plug in by hand](harness.md#plug-in-by-hand).
- **Over joints.** The mechanism editor says for each cable whether it is too short, bent too tightly, or will crack, and after how many
  movements. In a run it ages, and when its copper cracks the drive goes limp. See [Cables over the joints](builder.md#cables-over-the-joints).
- **Laid by hand.** A machine stands on RouteCore's bench with all its cables. Drag a clip, and read how long the cable lasts now.

![The servo cat on the 3-D bench; beside it every cable, and how long it lasts](../images/lab-harness-machine.png)

## Senses

A camera, a ToF camera, a lidar or a microphone sits on a link of a machine and gives what it would see or hear from there. The picture of a camera
can go three ways: to an instrument, into an MP4 file or a live stream, and into the camera interface of an emulated microcontroller.

## See what the firmware does

The [Performance](performance.md) tab counts every instruction in Renode: a map of the code, a flame graph, a timeline of tasks and
interrupts, and what never ran. On a real chip it samples through the debug probe, without stopping it.

![The Performance tab](../images/lab-performance.png)

## The Lab itself

- **A tab in a window of its own**, for a second screen, and **several Labs** side by side: [The Lab, tab by tab](index.md#a-tab-in-a-window-of-its-own).
- **A light theme**, and pages that fit one screen.
- **Tools set themselves up** when their tab is first used, and a Lab that was updated offers to start itself again.
- **SolidCraft** whole in the [Mechanical](mechanical.md) tab.
- **[RF / EMC](rf.md):** fields in 3-D, a layout editor and a KiCad plugin.

## Good to know

These are models. Each page says what it leaves out; the three that matter most:

- Step motors in the printer and the laser cutter do not lose steps.
- The life of a cable is an estimate, often within a factor of 100.
- Emulated firmware runs slower than real time, and each processor in a machine makes it slower again.
