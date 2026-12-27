# Import your own machine

**Machine from CAD** turns the CAD of a printer, a laser cutter or another machine with moving axes into a machine that runs in the Lab. It finds
what moves, draws the cables, and starts firmware on every board that has some: a microcontroller runs in Renode, an FPGA as a model compiled
from its HDL.

![The Voron printer in the import window: moving parts on the left, the see-through machine in the middle, boards on the right](img/import-machine.png)

## You need

| | |
|---|---|
| **The CAD** | a STEP file, a zip with one, or a GLB. The parts should have names, as they come out of a CAD program |
| **The firmware settings** | Klipper's `printer.cfg`, or a text file with what Grbl lists for `$$`. Without them, usual values are taken |
| **Programs of other boards** | firmware as `.elf`, `.hex` or `.bin`; gateware as Verilog or a `design.json` |

Put it all in one folder. File and folder names help: `firmware/panel/panel.elf` goes to the board called *Panel*.

STEP files need SolidCraft, emulated boards need Renode, and an FPGA needs the OSS CAD Suite. The command
`embeddyn services install fpga-tools` brings the last one; for the others see [Standalone installation](../getting-started/standalone.md).

## Do it

1. In [Design](../lab/design.md), press **＋ Add component…** and choose **Machine from CAD**.
2. Choose the file or the folder and press **Read it**. A large STEP file takes some minutes the first time.
3. Read **Look at this** on the right: that is what the import is not sure of.
4. Move the sliders under the picture. Does each part move the right way, and does it stop in time?
5. Correct what is wrong and press **Work it out again**.
6. Press **Add to the schematic**, then **▶ Run**.

Nothing is saved before step 6 (or **Save**). Importing the same file again under the same name replaces the first import.

## Correct what is wrong

| What you see | What to do |
|---|---|
| a part moves with the wrong axis | choose another link for it under **Assemblies** |
| something is only decoration | choose *left out* for it |
| an axis goes too far, or not far enough | click it under **What moves** and set **From** and **To** |
| a door or an axis is missing | **＋ Moving part**, then give it its assemblies |
| the zero of an axis is at the wrong end | tick **Other end** beside the axis |

## More than one programmable part { #programmable-parts }

**Programmable parts** lists every board that takes a program. They are found by the names of boards (*SKR Pico*, *EBB36*, *Arty*, *iCEBreaker*, …)
and of the chips on them (*STM32F405*, *RP2040*, *XC7A35T*, *iCE40*, *LFE5U*, …).

| It is | What happens |
|---|---|
| **Microcontroller that moves the axes** | Klipper or grblHAL runs in its place, set up from your settings file |
| **Microcontroller with its own program** | its firmware runs in Renode on that chip, or on its nearest relative, which is then said |
| **FPGA** | its Verilog is compiled to a model and runs with the rest. Its pins and its serial port are on the schematic |
| **Computer**, such as a Raspberry Pi | drawn, not emulated |
| anything without a program | drawn, and marked as such |

Click a board to set its chip, its program or its part in the machine. **＋ Board** adds one that the CAD does not show.

**An FPGA beside a microcontroller:** choose the board under **Beside**, the SPI controller under **On** and the pin that selects the FPGA under
**Chip select**. The firmware then talks to the FPGA over SPI. Several FPGAs can be beside one microcontroller, each on an SPI controller of its own.

**Klipper on several boards**, such as a tool head with its own chip (`[mcu toolhead]`): each board becomes a chip of its own, and Klipper drives them together
as `printer.cfg` says. A board on a CAN bus is reached over a serial line instead.

**A milling machine** (`$32=0` in the settings, or a spindle in the CAD): its z axis looks for its upper end first, then the test job mills a round plate with a
pocket and four holes from a block. The picture shows what is cut away; `plate_load` is the power at the cutter, `plate_crash` tells when the tool goes
through material without turning. It needs its own build of grblHAL: `make -C examples/mechatronics/milling/grblhal`.

**Boards that talk to each other:** open **Wires between them** and join two pins, such as `tool.usart1` and `panel.usart1`. Serial and CAN lines work.

??? note "How plain Verilog is understood"
    The top module is the one that no other module uses. Its clock, reset, SPI and serial pins are known by their usual names (`clk`, `rst_n`,
    `spi_sclk`, `rx`, `tx`), the rest become pins on the schematic. The speed of the clock comes from a constraints file beside the HDL
    (`.xdc`, `.sdc`, `.pcf`, `.lpf`), or else 12 MHz is taken and said. Ports need their direction in the module's heading. For VHDL, a bitstream or
    two-way pins, write a [design description](../guides/fpga-mcu-spi.md).

## What is guessed

- **Strength and heat.** The CAD does not say how strong a motor or a heater is. Usual values are taken.
- **Weight** comes from the volume and from materials in the names.
- **Cables** are a first proposal. A warning about cracked strands belongs to that proposal: give the cable a wider loop in [Harness](../lab/harness.md).
- **Rails or carriages.** On most axes the carriages move; on some z axes the rails do. The import tells them apart by where they are bolted, and says so.
- **The bed.** When the tool of the CAD does not reach the bed, a board is put under the block and said.
- **Names.** Rails, motors and boards are known by their names and shapes. A file whose parts are called *Solid 1* … *Solid 900* needs your help.

## What it does not do

- Milling is geometry and energy: the cutter does not bend, chatter or get dull, and it is flat at its end.
- Every board that Klipper drives is emulated as an STM32F407, whatever chip is on the real one.
- Two FPGAs cannot share one SPI controller.
- It downloads nothing.

## With the AI assistant

Ask the [assistant](../lab/assistant.md): *“Import the machine in /home/me/my-printer and tell me what is doubtful.”* It uses the same import, shows you the draft and
saves only when you agree.
