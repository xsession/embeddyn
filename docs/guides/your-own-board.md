# Bring your own board into the Lab

A development or production board with its LEDs, buttons, displays, sensors and actuators becomes a part of the Lab: it
looks like the board, its controls work, and its real firmware runs on it in Renode. There are four ways in, all behind
**＋ Board…** in the Design workspace.

| You have | Take | You get |
| --- | --- | --- |
| the KiCad project | *From the design files*: the folder, a `.zip` or the `.kicad_pcb` | outline, every part where it sits, its pins traced through resistors and transistors |
| a CubeMX project | the same, with the `.ioc` | the pins with a label (`LED_GREEN`, `B1`, `SERVO`), the bus of each chip |
| a board Renode knows | *A board Renode knows* | its LEDs, buttons and displays, to be placed |
| only the board | *From a photo* or *From scratch* | a straightened photo as background; you click the parts onto it |

The KiCad folder with the `.ioc` in it is the best start: the layout says where things are, CubeMX says what the pins do.

## In the editor

1. **Board** (left): name, microcontroller, size in millimetres. *Renode model* is what emulates the chip. When Renode
   does not have it, pick the closest relative.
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

LED, RGB LED, WS2812 strips, push button, slide switch, potentiometer, rotary encoder; OLEDs (SSD1306, SH1106, SSD1327,
SSD1351), TFTs (ILI9341, ST7789), Nokia 5110, character LCD, 7-segment digits, TM1637, MAX7219 matrix, a display of the
chip's own controller; RC servo, DC motor on an H-bridge, stepper, relay; speaker or buzzer, microphone; analog sensor,
DHT11/22, HC-SR04 and about a hundred I2C and SPI sensors. `board list --parts` shows the pins and options of each.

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

Boards are looked for in three places: `boards/` beside the open project, your own folder (`$EMBEDDYN_BOARDS_DIR`, or
`boards/` in the Studio's data folder) and `examples/mechatronics/boards`. The `.resc` and `.repl` beside a `board.yaml` are
generated from it.

`setup:` takes extra Renode lines for the start, `load:` another way to load the program than `sysbus LoadELF $bin`, `can:`
the controller a CAN bus hangs on, and a sensor can be any Renode model with its values named:
`{kind: sensor, model: Sensors.X, pins: {bus: i2c1}, address: "0x40", inputs: {level: [Level, "%", 50, 0, 100]}}`.

## What to expect

* Renode has to know the microcontroller, or a close relative of it. Peripherals it lacks stay silent.
* PWM from a timer reaches the pins on nearly all STM32 chips. Where Renode leaves that open (STM32F303xC, G4, H5, WB, WL)
  the editor says so; pins the program switches itself work everywhere.
* A KiCad layout without pin names (no schematic information in it) gives the pads only: the editor asks for the pins.
* A photo gives the background, not the parts. Reading parts and nets from photos is
  [another tool](pcb-photo.md).

To turn a KiCad schematic and its firmware sources into a complete simulated machine, motion included, see
[Import a board project](import-a-board.md).
