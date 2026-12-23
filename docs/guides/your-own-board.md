# Bring your own board into the Lab

A development or production board with its LEDs, buttons, displays, sensors and actuators becomes a part of the Lab: it
looks like the board, its controls work, and its real firmware runs on it in Renode. There are five ways in, all behind
**＋ Add component…**, **Board** in the Design workspace.

| You have | Take | You get |
| --- | --- | --- |
| a dev board one can buy | *A dev board, by its name* | its parts and pins, photo, datasheets and a 3-D model, all fetched for you |
| the KiCad project | *From the design files*: the folder, a `.zip` or the `.kicad_pcb` | outline, every part where it sits, its pins traced through resistors and transistors |
| a CubeMX project | the same, with the `.ioc` | the pins with a label (`LED_GREEN`, `B1`, `SERVO`), the bus of each chip |
| a board Renode knows | *A board Renode knows* | its LEDs, buttons and displays, to be placed |
| only the board | *From a photo* or *From scratch* | a straightened photo as background; you click the parts onto it |

The KiCad folder with the `.ioc` in it is the best start: the layout says where things are, CubeMX says what the pins do.

## A dev board by its name

Type part of the name (`nucleo f411`, `pico`, `frdm k64`) and pick the board; 1200 boards are known. embeddyn then

1. reads the board's description in the [Zephyr project](https://docs.zephyrproject.org/latest/boards/): microcontroller,
   LEDs, buttons, displays, sensors, console, and the pin of each;
2. fetches its **documents** from the makers' sites: user manual, schematic, the datasheet of the microcontroller and of
   each sensor and display. Reference manuals are listed, and fetched only when asked for;
3. looks in the manual for the size of the board and for the figure that names its parts, which tells where they are;
4. cuts the board out of the maker's photo, when that is a straight view from above;
5. builds the board and its **3-D model** from all that.

```bash
embeddyn mechatronics board find "stm32f4 disc"
```

```bash
embeddyn mechatronics board fetch stm32f4_disco
```

What no document says is reported, not made up: parts without a known place stand beside the board, to be dragged where they
belong, and an unknown size is marked as a guess (`--size 70x82.5` gives it). When Renode has no such microcontroller, the board
is kept with its picture, documents and 3-D model and says that its firmware cannot run yet.

Where the manual's layout figure is one flat picture, its names are read with the `tesseract` program and its lines are followed
in the pixels. That is a little less exact than a figure with real text and lines: a part may be a few millimetres off, and is dragged
to its place in the editor. Manuals and photos need a few more packages (`pip install 'embeddyn[boards]'`).
The installers bring them; an installation made before 2026-12-22 gets them by running the installer again.

### Datasheets

The documents are in `datasheets/` of the Studio's data folder (`$EMBEDDYN_DATASHEETS_DIR`), each once, whatever number of boards
use it. They belong to their makers: `board.yaml` only lists the addresses, so a board can be shared without them. **Datasheets**
on a board's card, or

```bash
embeddyn mechatronics board datasheets nucleo_l476rg
```

fetches them for the boards that come with embeddyn too. Some makers (Nordic, parts of NXP) only let a browser in; those are
listed with a link to open by hand.

### In three dimensions

**3-D** on the card turns the picture into a model: connectors, buttons, chips and displays have their height, and the photo is
on the board and on the tops of its parts. It is live: LEDs light, the display shows its frames, motors turn, buttons are pressed
with the mouse. Every board with a picture has it: the ones from KiCad or drawn by hand, and nine of the boards that come with
embeddyn (Arduino UNO and Mega, Pico, Nucleo-L476RG with and without its sensor shield, the L496 and L0538 Discovery, EK-LM3S2965 and its CAN board). `board fetch` writes it as `board.glb`;
for any other board:

```bash
embeddyn mechatronics board model ek_lm3s2965 -o ek-lm3s2965.glb
```

opens in Blender, a CAD program or a simulator. Heights are the usual ones of each kind of part, not measured.

A board made from a `.kicad_pcb` is shown **exact** instead: the board cut from its outline with its holes, the copper,
mask and silk of its faces, and each part from KiCad's 3-D model (from the folder in `EMBEDDYN_KICAD_3D`) or from its
package. It is just as live: LEDs glow through their lens, buttons go down, displays show their frames.
`embeddyn mechatronics board exact board.kicad_pcb -o board.glb` writes it; see
[the exact 3-D board](pcb-files.md#the-exact-3-d-board) for what it reads and the licence of KiCad's models.

![The 3-D view of a board made from a .kicad_pcb, every body made from its package](../images/pcb-files/exact3d-board.png)

## In the editor

1. **Board** (left): name, microcontroller, size in millimetres. *Renode model* is what emulates the chip. When Renode
   does not have it, pick the closest relative.
   A **photo** becomes the background: a rectangular board is straightened, a round one is cut at its edge and not turned.
   When no board stands out in it, or the packages for photos are missing, the picture is used as it is: then take one
   that is a straight view from above and cut at the board's edge.
2. **Parts**: *＋ Add a part…*, then give it its pins. Drag it to its place; arrow keys move it by 1 mm, with Shift by
   0.1 mm. Parts without a place of their own (a servo, a motor) sit beside the board.
3. The list below the picture says what is missing. A dashed red part is only drawn: it has no pin yet, or a wrong one.
   It does not keep the rest of the board from working.
4. **Try in Renode** loads the board, asks every part for an answer and starts the firmware. A check mark means it answered.
5. **Save and add to the schematic** puts it into the project. From then on it is in *Dev boards* with the others. The
   monitor, the speaker and the controls come wired.

On the card, buttons are pressed with the mouse or their key, knobs and sensors are dragged or scrolled, and a knob's
push button is a click on it.

## Parts

LED, RGB LED, WS2812 strips, push button, slide switch, potentiometer, rotary encoder; OLEDs (SSD1306, SSD1305, SH1106, SSD1327,
SSD1351), TFTs (ILI9341, ST7789), Nokia 5110, character LCD, 7-segment digits, TM1637, MAX7219 matrix, a display of the
chip's own controller; RC servo, DC motor on an H-bridge, stepper, relay; speaker or buzzer, microphone; analog sensor,
DHT11/22, HC-SR04 and about a hundred I2C and SPI sensors (the CCS811 air quality sensor among them); serial flash
memory. `board list --parts` shows the pins and options of each.

`{kind: flash, chip: MT25QL256ABA, pins: {bus: spi1, cs: PA4}, image: data.bin}` is a serial flash that starts with a
file in it. 65 chips by Micron, Winbond, Macronix, Spansion, ISSI, Microchip and others are known by name, each with its own ID, sizes,
protection and programming times. The marking RW161 on a Micron chip stands for MT25QL256ABA1EW9-0SIT.

A part takes the pins as the schematic names them: `PA5`, `P0.13`, `GPIO25`, `PTB3`. An analog input is the pin (`PA1`)
or converter and channel (`adc1 1`).

## On the command line

```bash
embeddyn mechatronics board import path/to/kicad-project --photo top.jpg --firmware build/app.elf
```

```bash
embeddyn mechatronics board check my_board --seconds 2
```

`board new STM32F411CEU6 --name "My board"` writes a description to fill in, `board list --chips f4` finds the Renode
model of a chip. `board check` ends with 1 when something does not work, so it can run in CI.

## The file

A board is a folder with a `board.yaml` (and its photo and firmware). The Lab's editor and a text editor both work on it:

```yaml
id: motion_panel
name: Motion panel
mcu: STM32F411CEU6
size: [120, 78]
firmware: motion_panel.elf
parts:
  - {id: run, kind: led, pin: PC13, active_low: true, color: green, at: [99, 13]}
  - {id: start, kind: button, pin: PA0, key: s, at: [60, 51]}
  - {id: angle, kind: potentiometer, pin: PA1, at: [15, 55]}
  - {id: screen, kind: oled, pins: {bus: i2c1}, address: "0x3C", at: [30, 22]}
  - {id: valve, kind: servo, pin: PB6}
  - {id: motor, kind: dc_motor, pins: {in1: PB1, in2: PB2, enable: PB0}, supply: 12, rpm: 300}
```

The complete one is `examples/mechatronics/boards/motion_panel`, with the source of its firmware; the project
`examples/mechatronics/motion-panel.yaml` runs it. Press Start, turn the knobs, warm the thermometer.

Boards are looked for in `boards/` beside the open project, in your own folder (`$EMBEDDYN_BOARDS_DIR`, or `boards/` in the
Studio's data folder), in your [private libraries](private-library.md) and in `examples/mechatronics/boards`. The `.resc` and `.repl` beside a `board.yaml` are
generated from it.

`setup:` takes extra Renode lines for the start, `load:` another way to load the program than `sysbus LoadELF $bin` (or `LoadHEX`:
see below), `can:`
the controller a CAN bus hangs on, and a sensor can be any Renode model with its values named:
`{kind: sensor, model: Sensors.X, pins: {bus: i2c1}, address: "0x40", inputs: {level: [Level, "%", 50, 0, 100]}}`.

## What to expect

* Renode has to know the microcontroller, or a close relative of it. Peripherals it lacks stay silent.
* The program is an ELF file; for PIC10/12/16/18, AT89 (8051) and STM8 chips it is the Intel HEX file their compilers make (a
  `.hex` or `.ihx` in `firmware:` works for every chip).
* Chips that Renode describes but cannot run programs on yet are not in the list: only the dsPIC33CK now. Its platform file says
  why in the first line. The header of every other file lists what is not modelled; the ESP32-C3, -C6 and -H2 and the RP2350, for example, run bare programs but not the
  makers' frameworks, which need the chip's own boot ROM.
* PWM from a timer reaches the pins on nearly all STM32 chips. Where Renode leaves that open (STM32F303xC, G4, H5, WB, WL)
  the editor says so; pins the program switches itself work everywhere.
* A KiCad layout without pin names (no schematic information in it) gives the pads only: the editor asks for the pins.
* A photo gives the background, not the parts. Reading parts and nets from photos is
  [another tool](pcb-photo.md).

To turn a KiCad schematic and its firmware sources into a complete simulated machine, motion included, see
[Import a board project](import-a-board.md).
