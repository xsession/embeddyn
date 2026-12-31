# Dev boards in the Lab

The bench's development boards are parts of their own in the Lab: drag one from **Dev boards** onto the schematic
and it arrives as a working board. You get:

* the board itself, a Renode machine built from the board file in the Renode tree, running a demo program;
* an **LED** instrument for every LED on the board;
* a **push button** for every user button;
* a **serial monitor** on the console UART (the board's virtual COM port where it has one);
* a **display** card for every screen on the board (OLED, TFT, e-paper, LED matrix);
* a **slider** for every physical value a sensor on the board measures (temperature, pressure, tilt...).

All of them are already wired. Press **Run**: the demo blinks the first LED and counts the blinks on the console,
and while you hold the button, the second LED lights (on one-LED boards the first stays on) and the console says
so. Boards with a screen show the blink count on it; boards with sensors print their readings after each
blink, and the sliders change what the sensors measure while it runs.

| Board | MCU | LEDs | Buttons | Console | Display, sensors | Demo |
|---|---|---|---|---|---|---|
| NUCLEO-L476RG | STM32L476RG | LD2 | B1 | USART2 | — | yes |
| NUCLEO-L476RG + X-NUCLEO-IKS01A2 | STM32L476RG | LD2 | B1 | USART2 | LSM6DSL, LSM303AGR, HTS221, LPS22HB (8 sliders) | yes |
| 32L496GDISCOVERY | STM32L496AG | LD2 | joystick SEL, UP, DOWN | USART2 | TFT 240×240 (ST7789H2 on FMC) | yes |
| 32L0538DISCOVERY | STM32L053C8 | LD4, LD3 | B1 | USART1 | e-paper 172×72 (GDE021A1) | yes |
| Arduino UNO Q (STM32U585 half) | STM32U585AI | LED3 red, green | — | USART1 (Serial1) | LED matrix 13×8 | yes |
| nRF52840 SuperMini | nRF52840 | blue LED | — | UART0 (P0.06) | — | yes |
| Raspberry Pi Pico | RP2040 | LED (GPIO25) | — | UART0 | — | yes |
| SAMD10 Xplained Mini | ATSAMD10D14AM | LED0 | SW0 | SERCOM2 | — | yes |
| LP-MSPM0G3507 | MSPM0G3507 | LED1, LED2 RGB | S2, S1 | UART0 | — | yes |
| LP-MSPM0C1104 | MSPM0C1104 | LED1 | S1 | UART0 | — | yes |
| EK-LM3S2965 (Rev C) | LM3S2965 | status | up, down, left, right, select, reset | UART0 | OLED 128×96 (SSD1329), speaker, CAN | yes |
| LM3S2110 CAN device board | LM3S2110 | status | up, down, reset | UART0 | CAN | yes |
| LPCXpresso LPC812 | LPC812M101 | RGB | SW1 | USART0 | — | yes |
| FRDM-KL05Z | MKL05Z32 | RGB | — | UART0 | — | yes |
| Renesas SK-S7G2 | Synergy S7G2 | LED1, LED2, LED3 | S4, S5 | SCI3 (RS-232 header) | TFT 240×320 (ILI9341V) | yes |
| Renesas YRPBRL78G13 | R5F100LEA (RL78/G13) | LED D2 (P77) | — | UART2 (SAU1) | — | yes |
| CH32V003F4P6 board | CH32V003F4P6 (RISC-V) | LED (PD0, assumed) | — | USART1 | — | yes |
| LAUNCHXL-F28069M | TMS320F28069M | LD2, LD3 | — | SCI-A | — | yes |
| F28069M + Spartan-6 (SPI) | TMS320F28069M + XC6SLX9 | LD2, LD3, the FPGA's outputs | the FPGA's inputs | SCI-A | an FPGA design as a compiled model on SPI-A: [guide](fpga-mcu-spi.md) | yes |
| F28069M + Artix-7 (SPI) | TMS320F28069M + XC7A100T | LD2, LD3, the FPGA's outputs | the FPGA's inputs | SCI-A | the same design on a 7-series FPGA (netlist model, or the bitstream read back): [guide](fpga-mcu-spi.md) | yes |
| F28069M + Spartan-7 (SPI) | TMS320F28069M + XC7S50 | LD2, LD3, the FPGA's outputs | the FPGA's inputs | SCI-A | as the Artix-7 pair | yes |
| Artix-7 with a RISC-V processor in it | XC7A100T (PicoRV32 in the FPGA) | four, on the FPGA | — | the processor's serial port | no other MCU: [guide](soft-mcu-in-fpga.md) | in the design |
| LilyGO T-Beam V1.1 | ESP32 | LED (GPIO4) | IO38 | UART0 | OLED 128×64 (SSD1306) | yes (flash image) |
| TTGO LoRa32 V2.1 433/470 MHz | ESP32 + SX1278 | LED (GPIO25) | reset | UART0 | OLED 128×64 (SSD1306), LoRa: [guide](../lab/lora-gps.md) | yes (flash image) |
| TTGO LoRa32 V2.0 433/470 MHz | ESP32 + SX1278 | — | reset | UART0 | the same | yes (flash image) |
| TTGO LoRa32 V1 433/470 MHz | ESP32 + SX1278 | LED (GPIO2) | PRG (GPIO0), reset | UART0 | the same | yes (flash image) |
| Arduino Uno R3 | ATmega328P | L (D13) | — | USART0 (Serial) | — | no: your sketch's `.elf` (arduino-cli) |
| Arduino Nano | ATmega328P | L (D13) | — | USART0 | — | no |
| Arduino Mega 2560 | ATmega2560 | L (D13) | — | USART0 (Serial1-3 on USART1-3) | — | no |

## The board card

The EK-LM3S2965 and its CAN device board also bring a **board card**: the real board, drawn to scale, with its OLED, LEDs and buttons live
in their real places. **Large** fills the window with it (Esc closes it). Press the buttons with the mouse, or click
the card and use the arrow keys, Space (select) and R (reset). A press lasts at least 80 ms of simulated time, so
firmware that debounces sees it. The POWER LED is on while the simulation runs, and a LED that the firmware dims with
PWM glows as bright as its duty.

DEBUG OUT is the red LED of the on-board debugger: it lights when the debugger works on another board, plugged into the
JTAG/SWD header. Click the header to plug one in. As on the real board, the LM3S2965 is then held in reset, so the
screen goes dark; click again and it starts afresh.

The layout is data, in `embeddyn/mechatronics/board_panels.py`: add an entry named after a board's id to give another
board its card.

## The EK-LM3S2965 kit

`examples/mechatronics/ek-lm3s2965.yaml` is the whole kit: the main board, the small LM3S2110 CAN device board, and the
CAN cable between them (the Lab's shared bus `can`). With TI's quickstart game on the main board, the device board's two
buttons set the volume and its LED flashes with every shot. [Its README](https://github.com/xsession/embeddyn/blob/main/examples/mechatronics/ek-lm3s2965/README.md)
says where the firmware comes from.

## Sound

The **Speaker** part (Instruments) plays its signal through your computer while the simulation runs. Wire it to

- a board's own speaker: the EK-LM3S2965 brings one;
- a signal bound to a GPIO or PWM pin of a Renode MCU, such as a buzzer: the speaker joins the pin by itself and hears
  every edge at its exact time, whatever the project's step;
- any other signal. It is then only as fine as the project's step: 0.1 ms or less for anything musical.

**Save WAV** keeps the last ten minutes. The Lab turns **real-time** on for a project with sound. A run that cannot keep
up plays slower and lower instead of in shreds, and the card says so. `high_pass` (Hz) is where the speaker's bass ends:
try 200 for a small buzzer.

The **Microphone** part (Sources) gives its signal what it hears: your microphone (press **Listen**; the browser asks
first), a tone, noise, or a WAV file beside the project. Wired to a signal bound to an ADC channel of a Renode MCU it
becomes the voltage of that pin, `bias + swing × sound`, at 16,000 samples a second. On any other signal it sets one
value per step.

Without the Lab, a Renode instance takes the same as options:

```yaml
options:
  speakers:
    - {name: buzzer, signal: mcu.buzzer, source: "sysbus.pwm 1", high_pass: 200, wav: buzzer.wav}
    - {name: dac, source: "sysbus.dac.OutputVoltage*0.6"}          # a number a model shows, times a scale
  microphones:
    - {name: mic, signal: mcu.mic, target: "sysbus.adc1 5", mode: file, path: speech.wav}
```

`signal` gets the loudness (RMS, 0 to 1) after each step, and `wav` the sound when the run ends. The models are in
`embeddyn/mechatronics/peripherals/`; `adapters/renode_sound.py` describes every option.

Not in the list? [Bring your own board](your-own-board.md): from KiCad, CubeMX, a photo or by hand.

## Your own firmware

Select the board and set **Firmware** in the inspector: an ELF for the ARM boards (a normal flash build; for the
Pico an SDK flash build), an EABI ELF from `cl2000` for the F28069, and a merged 4 MB flash image for the ESP32
(bootloader at 0x1000, partition table at 0x8000, app at 0x10000). **Demo** puts the demo back. Paths are relative
to the project folder or absolute.

A raw flash image read out of a real Cortex-M board works too, once it is wrapped in an ELF. For the EK-LM3S2965 with a
J-Link (this only reads the chip, and does not halt it):

```bash
openocd -c "adapter driver jlink; transport select swd; set CHIPNAME lm3s2965" -f target/ti/stellaris.cfg -c "adapter speed 2000; init; dump_image flash.bin 0 0x40000; shutdown"
```

```bash
python -m embeddyn.mechatronics.flashdump flash.bin firmware.elf
```

The LEDs read the pin level the firmware drives (lit = 1, active-low LEDs inverted), the buttons drive the pin
as the real switch would (active-low ones pulled low while held), and the console shows what the firmware sends.
Anything else the board offers is reachable the usual Renode way: add bindings in the options (ADC channels,
more pins, `sysbus` addresses), UARTs, SPI or CAN.

A display card shows what the panel shows (the Lab reads the picture from a `Video.DisplayFrame` next to the
display model, only while the card is open). A slider writes its value into the sensor model (a
`Miscellaneous.PropertyFeed` slot), so the firmware reads it the next time it asks the sensor.

The SK-S7G2's and the YRPBRL78G13's LEDs are assumed active low. The CH32V003 board's LED pin is an assumption (PD0, as on WCH's evaluation board); rebind it in the options if
yours is wired elsewhere.

Several boards can sit in one project, even two of the same kind: each launched board gets a free External
Control port (`port: auto`).

## Behind the parts

* `embeddyn/mechatronics/devboards.py` lists the boards: board file, machine name, console UART, LEDs and buttons
  with the GPIO block and pin they hang on, the demo and the extra start-up lines (the Pico's and the ESP32's
  boot ROMs).
  Shields are board files loaded on top (`shields`), displays name their model (`displays`), and sensor values
  are property paths (`feeds`).
* `examples/mechatronics/renode/devboards/<board>.resc` (and, for boards with displays or sensors,
  `<board>.repl` with the frames and the feed) are generated from it:
  `python -m embeddyn.mechatronics.devboards scripts`.
* `examples/mechatronics/firmware/devboards/` is the demo: one program (`common/demo.c`) on a small hardware layer
  per family (`boards/`: STM32 L0/L4/U5, nRF52, RP2040 with its own boot stage 2, SAMD10, MSPM0, LM3S, LPC8xx,
  Kinetis L, Synergy S7G2, CH32V003, C28x, RL78/G13) plus the screens and the shield (`epd_l053.c`, `lcd_l496.c`, `unoq_matrix.c`,
  `iks01a2.c`), bare metal, built with `make` (arm-none-eabi-gcc; the CH32V003 needs the xPack
  riscv-none-elf-gcc, found on `PATH` or through `RISCV_GCC_HOME`; the F28069 TI cl2000, through `C2000_CGT`; the RL78 GNU rl78-elf-gcc, through `RL78_GCC_HOME`);
  the ELFs are kept in `bin/`. The T-Beam's demo is an Arduino sketch (`esp32/tbeam_demo`), built by
  `esp32/build.sh` with arduino-cli into `bin/ttgo_t_beam.bin`, a flash image cut after the app.
* `python -m embeddyn.mechatronics.devboards check` boots every demo headless in Renode (needs `RENODE_BIN`) and
  checks the console counted at least two blinks.

## Not there yet

* The WS2812B 8×8 matrix board is not a part: it needs a board to drive it, and the Lab cannot yet wire one
  machine's pin into a part on another.
* The RL78/G13 runs about 25 times slower than real time (its core is an interpreter), and its timer array
  units, ADC, I2C and DMA are not modelled yet.
