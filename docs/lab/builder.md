# Builder: Add component

One window for getting a part onto the schematic: take a ready one from the library, or make your own. Every category
has an editor made for it.

| | |
|---|---|
| **Open it** | **＋ Add component…** above the parts list in [Design](design.md), or the plus button of the activity bar (**Alt+7**), where the same window fills the tab |
| **Needs** | nothing; circuits need ngspice, boards and emulations need Renode |
| **Works on** | your parts folder: `$EMBEDDYN_PARTS_DIR`, else `parts/` in the Studio data folder |

![Add component: the library, and an editor for every kind of part](../images/lab-add-component.png)

## Look through the library

| | |
|---|---|
| **Cards**, **Details**, **Large icons** | how the parts are shown: a small picture with two lines, one line with pins and values, or large pictures. The choice is kept, and the editors' start pages follow it |
| **Click a part** | the right side shows it in 3-D (drag to turn it, the slider moves what moves), its box with the pins, and its values |
| **Add to the schematic** | puts it there and closes the window. **Add, and choose another** stays |
| **✎ Edit its 3-D shape…** | opens its body; you get a version of your own |
| **‹ Back** | one step back: from an editor to where you came from |
| **✕ Cancel**, **Esc** | closes without adding anything. What you began is kept until you discard it |

![The same parts as large icons](../images/lab-library-icons.png)

## Which editor

Choose by what you have in hand. The rail on the left says the same.

| You… | Editor | What it makes |
|---|---|---|
| have its circuit | **Electrical** | a circuit, **drawn** or as a **SPICE script**, run by ngspice |
| build a whole machine | **System** | many parts as one: a robot, a scanner, a test bench. See [Build a whole machine](#build-a-whole-machine) |
| have the CAD of a machine | **Machine from CAD** | its moving parts, cables and boards with their firmware or FPGA design. See [Import your own machine](../machines/import.md) |
| have links and joints that move in space | **Mechanism** | a robot, a gantry, a table: weight, drives, contact with the floor, and its 3-D body. See [The mechanism editor](#the-mechanism-editor) |
| know what it weighs | **Mechanical** | inertias or masses on shafts, springs, dampers and gears |
| have its datasheet | **Actuator** | a servo, motor, stepper, linear actuator or solenoid |
| have it in your hand | **Identify** | a motor, gearbox, servo or belt from what you measure on it. See [Identify a real actuator](identify.md) |
| want to send or hear radio | **Antenna** | an antenna from its sizes or wire by wire, solved and tuned, with its 3-D body. See [Antenna designer](antenna.md) |
| look with X-rays | **X-ray detector** | real modules on an arc, over a belt or as a panel, with what they see. See [X-ray detector of real modules](detectors.md) |
| see something get warm | **Thermal** | bodies with a heat capacity, and the ways their heat takes |
| know what acts from outside | **Environment** | signals over the time: points to drag, sine, step, ramp, pulse, noise, a smooth move, or a formula that may use inputs |
| know how it behaves | **Equation part** | inputs, parameters, states and outputs as equations |
| want a ready part with other values | **Your version** | this motor with that resistance, this board with that firmware |
| have a board, a screen, a firmware file | **Board**, **Display module**, **Emulation** | hardware that runs firmware, or belongs to it |
| set it by hand, watch it, see it move | **Source**, **Instrument**, **3-D body** | one of the Lab's own, set up, tried and named |
| let parts talk to each other | **Bus** | a named line or radio channel, with the parts that speak on it |
| only want to draw it | **Symbol only** | a box with pins; it is not simulated |

Going from one editor to another keeps what you began; a dot on the rail marks what is not saved. The steps at the top
(choose, describe, check, add) say how far you are.

A new part gets an ID that none of yours has (`micro_servo_2`). If you give it the ID of a saved one yourself, the Lab asks
before it replaces that one.

### The editors in pictures

Each editor opens with ready starts, because changing something that runs is easier than an empty page.

**System** has whole machines: robots, a CT scanner, printers, mills, a laser cutter, cranes.

![The ready machines of the System editor](../images/lab/builder-system.png)

**Mechanism** has the moving parts alone, without their firmware:

![The ready mechanisms](../images/lab/builder-mechanism.png)

**Electrical** begins with a filter, an amplifier or a transistor switch, drawn, or with a SPICE script:

![Starts for a circuit](../images/lab/builder-electrical.png)

**Actuator** asks which kind is closest to your datasheet:

![Eleven kinds of actuators](../images/lab/builder-actuator.png)

**Emulation** lists chips and firmware that Renode runs:

![Emulations that come with embeddyn](../images/lab/builder-emulation.png)

**Instrument** and **3-D body** are for watching: scopes, gauges, cameras and lidars, and bodies that move with a
signal.

![The instruments](../images/lab/builder-instrument.png)

![The 3-D bodies](../images/lab/builder-3-d-body.png)

**Machine from CAD** reads a STEP or GLB file, finds rails, hinges, motors and boards by their names and shapes, and
gives you a draft to correct:

![The files of a machine](../images/lab/builder-machine-from-cad.png)

## Change a part

| The part is… | Do this |
|---|---|
| in the library | choose it and press **✎ Change it into my own…** (your own parts: **✎ Change it…**). In Design, the **✎** beside a part in the list opens the library at it |
| on the schematic | select it and press **✎ Change…** in the panel on the right, or the right mouse button, **Change…**. **Apply to** *its name* changes the placed part; **Save** also keeps it in the library |

A ready part itself is never changed: you get one of your own. Motors, sensors, controllers and boards on a bus open in
**Your version**: grey is what the ready part has, and you write over what is different. A ready dev board opens as a
copy in the board editor, with its LEDs and buttons; **Only other firmware…** keeps the board and changes its program.
Instruments, sources and 3-D bodies open in their own editors.

When a part of your own is saved again, the ones made from it on the open schematic change with it: they take its new
pins, and keep their wires and the values set on them.

A few parts have no values here because a file says what they are: a Webots world, a MuJoCo model, an FMU, a CSV
record. Their file is chosen in the panel on the right.

## What the colours mean

- A **square** is the colour the part's box has on the schematic: purple firmware, orange electrical, blue mechanical,
  red thermal, green environment, as in the drawing's own legend.
- A **bar beside a heading** is what the fields are about, the same in every editor: what it is, how it connects, how
  it behaves, how it looks, is it right.

## Build a whole machine

A humanoid, a robot cat or a CT scanner has too many parts to place and wire one by one. In **Add component › System** a
machine is made from **members**, and what is the same is written once.

1. Choose **System** and a start: **Humanoid robot**, **Robot cat**, **CT scanner twin**, **Robot arm with firmware**, **Joint with
   firmware**, **Joint as a model**, **Boards on a serial line**, **Power unit**, or **My system** for an empty one.
2. **Members**: each is a part of the library or another system. **How many** makes it many: `leg` × 4 gives `leg_1` to `leg_4`.
   **Set a value…** gives a member its own values, also as a formula: `400*size`, or `i*90` for the i-th of many.
3. **Wires**: drag from the dot of one box to another to join the pins of the same name. A wire drawn in the picture stands on the
   left too; a click on it shows you where. By hand:

| Write | It joins |
|---|---|
| `motor.speed` → `control.speed` | one pin to one pin |
| `motion.*` → `robot.*_target` | every pin of `motion` to the pin of `robot` with that name and `_target` behind it |
| `knob.value` → `zone.heat` | with 3 zones: one to each of them |
| `servo_{i}.angle` → `body.joint_{i}` | the i-th to the i-th |

4. **Pins** are what the system shows when it is itself a member of a larger one. A leg is a system of joints, a robot a system of
   legs.
5. **Add to the schematic** places all of it at once, wired, with a group for each subsystem. Units that differ (mm to m, °C
   to K) are converted on the way.

An input that is fed twice, a pin that is not there, a unit that does not fit: **Checks** on the right names it before anything is
placed. The parts a machine brings along stand in the library under **Parts of** *its name*.

![The system editor with the humanoid robot: its members, their wires, and the checks](../images/lab-system-editor.png)

What the starts do, and what they do not:

| Start | What it shows |
|---|---|
| **Humanoid robot** | 1.6 m, 45 kg, 18 drives on a free body. It balances while it squats and waves; the drives draw on a battery and get warm. It does **not** walk |
| **Robot cat** | 13 driven joints. It trots, and turns to the heading of a slider. It walks backwards at half speed at most |
| **Servo cat that follows a ball** | the cat below, with a camera, a lidar and a microphone: an emulated STM32H747 finds a red ball in the picture and steers to it. See [The robot cat](../machines/robot-cat/index.md) |
| **Servo cat with cables** | the same gait on twelve MG996R and one MG90S, with the cables over its joints, which age. See [Cables over the joints](#cables-over-the-joints) |
| **CT scanner twin** | gantry, table and scan protocol of a helical scan, and the heat of the X-ray tube computed twice: as it should be, and as "measured" on a worn tube. The **Twin monitor** sees them part and raises an alarm |
| **Boards on a serial line** | two emulated STM32F405 with the same program: each tells on its console what the other one sent. It needs Renode |
| **Robot arm with firmware** | three joints. In the shoulder and the elbow an emulated STM32 runs the controller's program, the base is a model with the same pins. It needs Renode |
| **Laser cutter with grblHAL** | an open-source desktop laser cutter that homes, engraves and cuts a coaster from G-code. See [A printer and a laser cutter](#a-printer-and-a-laser-cutter) |
| **3-D printer with Klipper** | an open-source CoreXY printer that homes, warms up and prints a small tag. See the same section |

### Firmware inside a machine

A member can be a dev board, a board of your own or an **Emulation**: Renode runs its firmware, and its pins are wired like
any other. **Joint with firmware** shows how: a voltage and an encoder go in, two PWM pins drive the H-bridge of the motor.

- **Set a value…** on an emulation gives an input its value until something is wired to it: a gain, a set-point. The emulation
  has values of its own for that: **unwired** in **Add component › Emulation**.
- **Step** at the bottom of the form is the coarsest step the firmware can live with: 1 ms for a control loop of 1 kHz. A project
  with a coarser step gets this one when the machine is placed.
- Boards talk to each other over a **link**: `master.can` → `pump.can` puts both on one CAN bus, `left.usart1` → `right.usart1` on one
  serial line. Boards that are linked, also over a third one, share a bus; every other link is a bus of its own. A board offers the
  CAN controllers and serial ports of its chip, except the one of its console. Serial lines run at 115200 bit/s: change it on the
  placed board under **Communication**. The [Harness](harness.md#cables-between-boards) tab makes the real cables of the links. Dev boards with CAN that are not linked all stay on the project's bus `can`.
- A wire to a button of a dev board takes the place of the button.
- Each processor is a Renode of its own; several of them step side by side. It is slower than real time: the arm with two of them
  takes about ten seconds for one. So give firmware to the joints you look at and take **Joint as a model** for the others: the pins
  are the same, and the arm moves the same way.

### A printer and a laser cutter

Two open-source machines with their own CAD, their own firmware and their cabling. Each has a page with a video, first steps and what is
not as in the original:

- **[Laser cutter with grblHAL](../machines/laser-cutter/index.md)**: the OLSK Small Laser V2 engraves and cuts a coaster out of plywood.
- **[3-D printer with Klipper](../machines/printer/index.md)**: the Voron V0.2 homes, warms up and prints a small tag.

**What it makes** in the mechanism editor gives any mechanism of yours a picture of its work: a laser needs a pin for its power (W), a nozzle
one for the filament (mm), a milling cutter one for its speed (rpm). Under a nozzle, **Filament** makes it
[damp, bubbly, too thick or stuck](../machines/printer/index.md#print-with-a-bad-spool). A [haptic panel](../machines/haptic-panel/index.md) is made there too. For a block that is milled from all sides, choose its **material** and **coolant** to get [heat, coolant and chips](../machines/mills/index.md#heat-coolant-and-chips). The instrument **Camera** shows it, and in the 3-D view it lies on its table, with the light of the laser when it is on.

### A digital twin

The part **Twin monitor** compares what is measured with what the model says: `error`, its RMS, the slow `offset`, a `match` in
percent and an `alarm` from the tolerance on. In the CT start the measured side is a second model. For a real machine put a
**CSV replay** or a signal of the test bench in its place.

### One subsystem alone

**⌂ Whole machine** in the status bar opens the machine tree: machine, subsystems, parts, with a search, the marks of the design rule
check and a red dot where an alarm pin is on. A click on a subsystem shows it alone: the schematic steps back around it, and the 3-D
view, the instruments, the design rule check, the LED chains, the list of signals, **Metrics** and **Runs** keep to it. A click on a part shows it. A group
made by hand (**Group**) is a subsystem too, and so is a block of a system file.

![The machine tree of the CT scanner](../images/lab-machine-tree.png)

From the command line:

```bash
embeddyn mechatronics machine list
embeddyn mechatronics machine new "CT scanner twin" ct.yaml --set patient=120
embeddyn mechatronics machine tree ct.yaml
embeddyn mechatronics run ct.yaml
```

## Parameters and formulas

**Mechanical**, **Thermal**, **Environment**, **Electrical**, **Mechanism** and **System** have **Parameters**: name a value once and write it in any
number field, alone or in a formula (`radius^2 * mass / 2`). When the part is placed, its parameters are in the panel on the right,
and in a system each member can get others. In a row that stands for many, `i` is 1, 2, 3 … and `n` is how many.

| Editor | Also |
|---|---|
| **Thermal** | heat takes its way by conduction, convection, radiation or a flow (a pump, a fan); a way can be set by a pin; a body can have heat of its own and an alarm temperature |
| **Mechanical** | play in a joint, end stops, weight |
| **Electrical** | battery, transformer and a load that takes constant power; `{parameter}` in a value and in a SPICE script |

## The mechanism editor

A mechanism is a tree of **links**. Each hangs on another by a joint: fixed, a hinge, a slide, or free in space. Its **parts**
(boxes, cylinders, balls) give it its weight and its looks. A part can be drawn as something you know, a joint housing, a thigh, a
gripper or a servo; that changes only the picture, not the weight or the contact. [MuJoCo](../reference/mujoco.md) works out the motion, with contact and
friction on the floor; the Lab installs it the first time you need it.

- x is forward, y is up, z is to the right; mm, kg and degrees.
- A **drive** turns a joint to a position, to a speed or with a torque; it has a strength. Its input pin is `knee_target`, its
  outputs `knee_angle` and, if you ask for them, `knee_speed` and `knee_load`.
- The picture plays the **test run** with the values you give its pins on the right. A click on the machine chooses the link.
- On the schematic it comes with its 3-D body, which follows it. In the 3-D view **Follow** keeps a machine that walks in sight.

### Gears, ropes, springs

Under **Ties** two links are held together by more than a joint. To begin with: **Winch crane**, **Excavator arm**, **Differential** and **Steered front axle**. As a
system, **Winch crane with levers** and **Excavator arm with levers** have sliders to work them while they run.

![The differential in the mechanism editor: the test run plays in the picture](../images/lab-gears.png)

| Tie | What it needs |
|---|---|
| **Gears: their teeth meet** | a **Gear** among the shapes of both links: teeth and module. The ratio comes from the teeth |
| **Gear on a rack**, **Worm and gear**, **Screw and nut** | a gear and a **Rack**, the starts of the worm, the lead of the screw |
| **Belt or chain** | the two pulleys in mm; without them the gears are the sprockets |
| **Rope** | its two ends, guides it runs over; on a **drum** that winds it up, or with its length on a pin |
| **Rod**, **Spring and damper** | two points; stiffness and damping |
| **Moves with**, **Pinned together** | only a ratio; only a place |

- **Planets and differentials** need nothing more than their gears: put the axles of the planets on the carrier.
- **Gears must touch.** Two that do not are told how far apart their axles have to be. Two at a right angle meet where their pitch circles touch.
- **Play at the teeth**, a friction that does not depend on the load, and a rated force can be given for each.
- **Six ways** is a joint for the rest: each direction and each turn is held, limited, or on a spring.

**Forces and torques.** Tick **Forces and torques at its joint** on a link, and what carries it is measured: six pins (`drum_fx` … `drum_tz`), an arrow for the force and a bent
arrow for the torque. Teeth, ropes and springs always say theirs. The button **Forces** shows or hides arrows and table, in the editor and in the 3-D view.

- **The table** has the value now, the greatest so far, and what the part is rated for: orange from 70 %, red above it.
- **The force** is what the carrier gives the link, in the directions of the room. Teeth push gears apart as well, at the usual angle of 20°.
- **A step on a drive is a jerk.** The greatest value often comes from the first moment, as on a real machine without a ramp.

What to know: teeth do not bend or wear, there is no efficiency, and gears at a right angle are drawn with straight teeth. A drive without a **Rotor** gets one from its
strength when there are gears or ropes. The physics then takes steps of 0.5 ms.

### Cables over the joints

A cable that runs over a joint is bent at every movement, and its copper cracks in time. Under **Cables** in the mechanism
editor you say where each cable is held; the panel under the picture shows, for every joint it crosses, whether it lasts.
**Servo cat body** and the system **Servo cat with cables** are ready examples: twelve MG996R, one MG90S, and 20 cables.

![The mechanism editor: under the picture the cables over the joints, and how long each lasts](../images/lab-mechanism-cables.png)

- **Places:** on which link the cable is held, where, and which way it runs there. **Free cable to the next** is the length
  between two places. Empty, the Lab takes a good one. Hold the cable once between two joints.
- **Over two slides at once** a cable may hang free, as the one to the head of a printer: when it leaves and arrives square to both
  slides, it is reckoned by how far its ends come apart.
- **In a drag chain (mm across)** on a place lays the cable in a chain of that width to the next one: twice the radius of the chain.
  The bend then has that radius wherever the slide is, and wanders along the cable.
- **The panel** lists the crossings, the worst first: ✕ too short, ! will crack, · bent under the usual rule but lasts, ✓ lasts. A click shows the
  cable with the joint at its lowest, in the middle and at its highest; **Use 82 mm** puts in a length that lasts.
- **At work:** *from*, *to* and *a minute* under **Friction, stiffness, readings** of a link say how it moves. Without them its whole
  travel counts, and there are no hours.
- **In a run** every cable has a pin `knee_lead_1_left`: how much of its life is left, in %. **Feeds the drive of** names the drive that goes
  limp when the copper has cracked. **Ages faster by** 5000 shows in seconds what takes hours.
- **In the 3-D view** the cables are drawn wire by wire and bend with the joints; what cracks turns red. **Here it is** says what holds
  the cable: a tie, a 2.54 mm plug, an XT60, a socket for a flat cable.
- **In the Harness workspace** the cables become wires with their cut lengths, and the servos go into the BOM. There you can also
  [change them by hand](harness.md#the-cables-of-a-machine-by-hand), in 3-D.

What to know when you lay a cable:

- **It is the change of the bend that wears copper out,** not the bend. A little too short is the worst: the cable is drawn straight and
  folds at its clamps. At the hip of the cat 84 mm lasts; 79 mm cracks after some hours of walking; 74 mm is pulled off.
- **Measure the length over the whole travel,** not with the leg as it stands.
- **Cross the joint from one side to the other,** and tie the cable down well away from it: 25 to 50 mm, not 10.
- **Thin strands:** 30 x 0.08 mm lasts far longer than 7 x 0.16 mm. Solid wire breaks within hours.

!!! warning "An estimate"
    The life is that of the copper alone, by the equation of IPC-TM-650 2.4.2.1, which is made for copper foil. How far the strands of a wire
    slide on each other is not known without a test, so the panel gives a range, often of a factor of 100 and more. Use it to compare
    two ways to lay a cable; test the one you build. If you have tested your wire, put its figure in **Strands hold on**
    (`flexlife.grip_of_test` works it out from the radius and the count). Not reckoned: insulation, rubbing, twisting, the weight of the cable
    and what it lies against. The figures of the wires are typical ones: measure yours.

### A camera, a lidar, a microphone

Under **Senses** in the mechanism editor you put them on a link. The system **Servo cat that follows a ball** has them all: the picture of
the camera in its head goes to an emulated STM32H747, whose program finds the red ball and steers the cat to it.

| Sense | What it gives | Instrument |
|---|---|---|
| **Camera** | pictures from the place of its lens, by simulated time: 10 a second are 10 a second however fast the run is | **Camera** |
| **Camera**, sees depth | the distance at every pixel: a time-of-flight (ToF) camera; `<name>_near` is the nearest | **ToF camera** |
| **Lidar** | the distances around it in one plane; `<name>_near` and `<name>_way`, the nearest and where it is | **Lidar** |
| **Microphone** | what the **Sounds** of the machine send through the air, with delay and distance; `<name>_level` in dB | **Microphone analyser** |

- **To a microcontroller:** wire the camera's pin `<name>_feed` to the `feed` of an emulated board with a camera interface. The program gets
  the bytes as from an OV2640 (RGB565, 160 x 120) over DCMI and DMA. The example is `examples/mechatronics/firmware/cat-eye-h747`
  (`make` builds it, with `arm-none-eabi-gcc`).
- **● Record** on the Camera and on the LCD writes an MP4 into `recordings` of the Lab's data folder, as long as the simulated time.
  **Photo** saves one picture. The name of the file appears on the card, with a link to it.
- **Stream** shows the address, `http://127.0.0.1:8765/api/camera.mjpg?signal=<signal>` (with your Lab's port): Motion JPEG for a
  browser, VLC, `ffmpeg -i`, or OpenCV's `cv2.VideoCapture`. It goes on over the end of a run into the next one.

!!! note "What is simplified"
    The lens has no blur, no distortion and no noise, and every pixel is taken at the same instant. Sound has no echo, and nothing stands in its
    way. The emulated OV2640 needs only size and format; a real one wants the maker's table of registers first.

## The 3-D body editor

**Add component › 3-D body** starts from a template (one box, robot arm, gripper, box with a lid, pan and tilt) or a ready
body: **✎ Edit its shape** makes its shapes yours. A lamp, a bar and a part with a live picture have no shapes to edit.

![The 3-D body editor with a robot arm of two links](../images/lab-body-editor.png)

| Tab | What you do there |
|---|---|
| **Shapes** | add box, cylinder, tube, cone, ball, wedge, prism or a model file; set size, place, turn, colour. **Drawn as** turns a box into a part you know (a board, a chip, a motor, a fan, a screen), **Printed on it** writes on it |
| **Parameters** | name a measure (`length = 120`), give it limits, move it with a slider |
| **Constraints** | say what must stay true: *stands in the middle of*, *is right of*, a distance |
| **Motion** | add a **Hinge** or a **Slide**, tick what rides on it. Each one moved by a signal is a pin on the schematic |

- **Every measure can be a formula** over parameters and other shapes: `length/2 + 5`, `case.x*0.8`. Angles are in degrees.
- **In the picture:** click a shape, drag its arrows (**✥ Move**) or its squares (**⤢ Size**); **Alt** is fine steps, the
  arrow keys nudge, **Ctrl+Z** takes back, a double click shows all of it. Dragging a size that is a parameter changes the parameter.
- **⊹ Snap** brings two faces together: click a face of the shape that is to move, then the face it goes to. A second click on
  the first face takes the one opposite: an underside, say. Faces that look at each other touch, and with **and centre it** their
  middles meet too; faces that look the same way become level. It is a constraint like any other: its distance is under
  **Constraints**. Only faces that look along x, y or z can be snapped; a round side counts as flat.
- **A shape that is held follows the one it is held to.** A constraint that cannot be, with those before it, is red and says so;
  the body cannot be saved until it is put right.
- **A joint** can also follow a formula: `-open` is the other jaw of a gripper, `motor/3` a gear. *Carried by* puts a joint on another one.
- **On the schematic** the parameters are in the panel on the right; **✎ Change…** opens the editor on the placed body. A
  hinge takes rad or degrees as the signal says; a slide takes metres, or millimetres when the signal says mm.

**An assembly from a CAD program:** **＋ Assembly, part by part…** reads STEP, SolidCraft, GLB, OBJ, STL or VRML; every part
becomes a shape in its place, to put on a joint. In a file that names no parts, the pieces that do not touch are the parts.
At most 400 parts and 400 000 triangles: leave out screws. **＋ Model file** takes the whole file as one shape. STL and OBJ do
not say their unit; choose it beside the button if it is not mm. A model that lies on its side has y up in
its file: take it back with Ctrl+Z, choose **y up** beside the unit, and read it again. GLB needs no choice.

**✎ Edit in SolidCraft** opens the design of a shape in the [Mechanical](mechanical.md) workspace; a box, cylinder or tube
becomes a design first, a STEP file is copied into one. Save there with Ctrl+S, then **↩ Back to the body**: sizes and places
follow, new parts are added, joints and constraints stay. A mesh (STL, OBJ, GLB) has no exact shape to edit: bring the STEP file.
STEP and SolidCraft files need SolidCraft to be built, which the Lab does when the Mechanical workspace is first used.

## The instrument editor

**Add component › Instrument** starts from a front panel of your own (marked ▤: scope that measures, power meter, machine
dashboard, control loop, LED array with time plot, empty panel) or from a ready instrument; **✎ Edit its front panel** makes
the ready one a panel of yours, where that is possible.

![The instrument editor with a dashboard for a machine](../images/lab-instrument-editor.png)

| Tab | What you do there |
|---|---|
| **Displays** | add and set what is on the panel, see the table below |
| **Channels** | name them, give unit and colour, scale and offset. Each one is a pin on the schematic |
| **Calculated** | a channel made by a formula: `U*I`, `ddt(A)`, `integral(P)`, `lowpass(A, 0.01)`. It can be shown and measured like any other |
| **Screen** | the grid, the time across, roll or sweep |

| Display | Shows |
|---|---|
| **Trace** | signals over the time, over each other or one below the other, with a trigger |
| **Value**, **Gauge**, **Bar** | what a channel is now, or its mean, RMS, frequency, duty and more; red outside the limits you set |
| **Lamp**, **LED array** | on above a level. The array has a lamp, a label and a time plot for each signal |
| **Logic**, **X-Y**, **Spectrum**, **Table**, **Text** | digital lines, one signal against another, frequencies, all measurements in rows, a caption |

- **In the picture:** drag a display to its place, drag its edge or corner for the size. The arrow keys move it, **Shift** and
  an arrow size it, **Ctrl+D** copies it, **Delete** removes it, **Ctrl+Z** takes back.
- **The signals are made up** until the instrument is on the schematic. **✎ Change…** on a placed one shows it with the
  signals of the last run, or of the one that is going on. **Apply to** keeps its wires.
- **LED array** is also in the parts list, ready to wire, with 8 signals. **✎ Change…** is for the labels, and for more signals (up to 16).

**The Instruments page** below the schematic arranges itself: all instruments are to be seen at once as long as they fit. Sliders,
switches and meters take one line, and the rest goes to maps, displays and consoles. Pull the top edge of the page up for more room.

![Eleven instruments of one project on the Instruments page](../images/lab/lora-gps.png)

- **⛶** fills the page with one instrument and goes back. What a narrow one leaves out, such as its settings, is there again.
- **Another size:** drag its right edge, its bottom edge or its corner, also while the simulation runs. It keeps that size, and the
  others make room. A double click on the edge gives it back. The size is saved with the project. The corner also takes the arrow keys.
- **fit** off, at the right above the page: every instrument in its own size, one after the other, and you scroll.

## The electrical editor

**Drawing:** click an element to put it on the sheet; click a pin, then another pin, to wire them (or drag from one to
the other). ++r++ turns, ++f++ mirrors, ++delete++ removes, ++ctrl+z++ undoes. Every circuit needs a **Ground**. The
**Input voltage**, **Input current** and **Output voltage** elements are the part's pins; an ammeter with a name is a
pin for its current.

**SPICE script:** write or paste a netlist, or press **Take it from the drawing**. Under **Pins of the part**, an input
*drives* a voltage or current source of the script, an output *reads* `V(node)`, `V(a,b)` or `i(Vsource)`. Leave out
`.tran` and `.end`. `.include` and `.control` are refused: a part must carry everything itself.

The **test run** switches the inputs on after a tenth of the time, so that a filter shows how it responds. In a project
with several circuits each one after the first runs in a process of its own.

## Your first thermal part

1. **Thermal**, **Chip on a heat sink**. Two bodies, a path between them, and one to the surroundings.
2. The test run shows both temperatures for 10 W. Double the resistance to the air: the end temperature rises.
3. Drag from a body's ○ to another body, or to the bar at the foot, for a further heat path.
   A fan or a pump sets a path by a pin, 0 to 1. **Power of the pin** says how the heat follows it: 1 in step, 0.5 to 0.8 for
   air that a fan blows at a hot body.
4. **Add to the schematic** saves it under **My parts** and places it. Wire a power in W to `chip_heat`.

## The equation part

### When to use it

- The library has no part for your sensor, filter or load, and its behaviour fits in a few equations.
- You want to try an idea quickly: a first-order lag, a gain with an offset, a body that heats up.
- You want a part with the interface of a real component from the [Catalog](catalog.md).

The Builder makes *equation* parts. It does not run a firmware file: for that, use a dev board or **Emulation**
in [Design](design.md).

### Your first five minutes

1. Press **Alt+7** and choose **Equation part**. On the left, under **Templates**, click **First-order lag**. The form fills in: an input pin,
   an output pin, the parameters `tau` and `k`, one state and one output equation.
2. Read the **States** row: a state has a derivative, written as an expression, here `(k * u - x) / tau`. The Lab
   integrates it for you. The **Output equations** say how each output pin follows from pins, parameters and states.
3. Look right: **Symbol** shows the part as the schematic will draw it.
4. Press **▶ Test** (Ctrl+Enter). The part runs alone with its inputs held, and the plot shows its outputs. Change
   the parameter and test again: the curve rises faster or slower.
5. Give the part an **ID** and a **Name** of your own, then press **Save part** (Ctrl+S). It now stands under
   **My parts**, here and in the Design library.
6. Press **Add to the schematic**. The Lab saves the part, places it on the open project's sheet and shows it there.

![The equation part "First-order lag": pins, parameters, the state and its derivative, and the symbol](../images/lab/builder-equation-part.png)

## What is on the screen

| Area | What it does |
|---|---|
| **Parts** (left) | **New**, **Copy**, **Delete**; the lists **My parts** and **Templates**; the folder the parts are kept in |
| **Identity** | **ID** (the file name), **Name**, **Category** (where it stands in the library), **Domain**, **Icon**, **Description** |
| **Input pins**, **Output pins** | the pins, with units |
| **Parameters** | values you can change later in the inspector |
| **States** | variables with a derivative; integrated with RK4 |
| **Output equations** | one expression per output. The names and functions you may use are listed below the fields |
| **Import…**, **Export** | a part as its `.json` file |
| **▶ Test** | runs the part alone (Ctrl+Enter); **duration s** sets how long |
| **Save part** | writes the files and adds the part to the library (Ctrl+S) |
| **Add to the schematic** | saves it and places it in the open project |
| **Symbol**, **Test** (right) | the preview, the values of the test inputs and the plot |

Expressions are arithmetic over the pins, parameters, states and `t`, with `sin cos tan atan2 sqrt exp log abs min
max clamp sign step` and `a if cond else b`. Anything else is refused, with the reason below the equations.

## How it connects to the rest

- A saved part appears in the parts library of [Design](design.md) under its category and simulates with the
  python backend, also from the command line.
- A double-click on a component in the [Catalog](catalog.md) opens the Builder with it: the bus gives the pins.
- The parts folder is set in [Settings](settings.md) under Saving locations.
- A controller is better made in [Control](control.md), and a state machine in [States](states.md).

## Go deeper

- Reference: [Component builder](../reference/lab.md#component-builder).
- [Lecture 2: Python plants](../lectures/02-python-plants/index.md) and the guide
  [Write a Python plant](../guides/python-plant.md), for models that need more than equations.
- [A private library](../guides/private-library.md): share parts inside your company.
