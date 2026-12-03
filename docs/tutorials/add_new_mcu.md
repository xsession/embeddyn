Current support status
Already present:

MCU emulation profile:
mspm0c1103.json
Renode CPU/platform description:
mspm0c1103.repl
MSPM0C1103 firmware toolchain profile using the TI MSPM0 SDK.
A closely related LP-MSPM0C1104 board description exists at
e:\GIT\embeddyn/externals/renode/platforms/boards/ti/lp_mspm0c1104.repl.
Not currently present:

No MSPM0C1103 entry in the Lab’s Dev boards list.
No demo firmware target for a C1103 board.
No ready-made schematic component with LEDs/buttons/console automatically wired.
Important distinction: if you mean the LP-MSPM0C1104 LaunchPad, that is the C1104 variant, not the C1103. The two are close, but flash/SRAM and possibly pinout differ.

Option 1: Use MSPM0C1103 in the Lab today
You can use the existing Renode MCU (generic) component without changing Embeddyn.

1. Create a Renode script
For example, create mspm0c1103.resc:

mach create "c1103"
machine LoadPlatformDescription @platforms/cpus/ti/mspm0c1103.repl
sysbus LoadELF $bin
logLevel 3
Then in the Lab:

Drag Renode MCU (generic) onto the schematic.
Set:
script: path to mspm0c1103.resc
firmware: your .elf
machine: c1103
port: auto or a unique TCP port
bindings: your bindings YAML
2. Create bindings
Example mspm0c1103-bindings.yaml:

adapter: renode
machine: c1103
bindings:
  - signal: mcu.led
    endpoint:
      object: sysbus.iomux
      property: gpio_state
      pin: 0
      direction: output
 
  - signal: operator.button
    endpoint:
      object: sysbus.iomux
      property: gpio
      pin: 1
      direction: input
MSPM0 pin numbering in the Embeddyn/Renode integration is:

PA0..PA31 -> pins 0..31
PB0..PB31 -> pins 32..63
So:

PA5  -> pin 5
PB27 -> pin 59
That matches the existing MSPM0G3507 board definition.
devboards.py:169-176

3. Renode installation requirement
The .repl file alone is not enough. Your Renode executable must also contain the MSPM0.* peripheral models.

Those models exist in Embeddyn’s Renode fork under externals/renode. If Renode reports errors such as unknown types or constructors for MSPM0.MSPM0_IOMUX, MSPM0.MSPM0_UART, etc., you are using a Renode installation without those models.

Option 2: Add MSPM0C1103 as a proper Lab dev-board component
This makes it appear under Dev boards, with LEDs, buttons, sliders, console monitor, and wiring automatically created.

Step 1: Create or choose the board .repl
The generated Lab scripts expect a board file below Renode’s platforms/boards tree:

platforms/boards/ti/<your-board>.repl
For a custom C1103 board, create something like:

// My MSPM0C1103 board
using "platforms/cpus/ti/mspm0c1103.repl"
 
// Optional board-level LED/button aliases or external peripheral models can go here.
If the exact LaunchPad board uses C1104, adapt from:

externals/renode/platforms/boards/ti/lp_mspm0c1104.repl
but make sure the correct CPU platform is included:

using "platforms/cpus/ti/mspm0c1103.repl"
or use mspm0c1104.repl when actually targeting C1104.

Step 2: Add a DevBoard entry
Edit:

devboards.py

Add an entry to BOARDS, for example:

DevBoard(
    "mspm0c1103_custom",
    "Custom MSPM0C1103 board",
    "MSPM0C1103",
    "ti/mspm0c1103_custom",
    "c1103",
    "uart0",
    (
        Led("led1", "iomux", 0, color=GREEN, label="LED1 (PA0)"),
    ),
    (
        Button("s1", "iomux", 1, active_low=True, label="S1 (PA1)"),
    ),
    notes="Console on UART0.",
)
The constructor arguments are:

DevBoard(
    id,
    display_name,
    mcu_name,
    renode_board_platform,
    machine_name,
    console_uart,
    leds,
    buttons,
    ...
)
For MSPM0 pins:

Led("led1", "iomux", pa_pin_number, ...)
Button("s1", "iomux", pa_pin_number, ...)
For PB pins use 32 + pin.

The DevBoard machinery automatically creates:

the Renode instance;
LED instruments;
push-button controls;
serial-monitor instrument;
inline Renode GPIO bindings.
devboards.py:191-260
Step 3: Add demo firmware
Copy the MSPM0G3507 demo hardware layer:

examples/mechatronics/firmware/devboards/boards/mspm0g3507.c
to something like:

examples/mechatronics/firmware/devboards/boards/mspm0c1103.c
Then adapt:

board_name
LED GPIO/pins
button GPIO/pin
UART TX pin
UART clock/divider for the 24 MHz C1103
available GPIO ports
Important: the C1103 platform currently declares GPIOA; unlike the G3507 example, do not assume GPIOB exists unless the datasheet says your exact package/device has it.

The existing MSPM0G3507 implementation is here:
mspm0g3507.c

Step 4: Add the firmware target
Edit:

Makefile

Add the board id to BOARDS, then add a row similar to:

mspm0c1103_custom = mspm0c1103.c cortex-m0plus 0x00000000 8K 0x20000000 1K -DDELAY=100000
The existing MSPM0G3507 row is:

lp_mspm0g3507 = mspm0g3507.c cortex-m0plus 0x00000000 128K 0x20200000 32K -DDELAY=150000
Build only that firmware with:

make -C examples/mechatronics/firmware/devboards bin/mspm0c1103_custom.elf
Step 5: Regenerate the Renode scripts
python -m embeddyn.mechatronics.devboards scripts
This writes:

examples/mechatronics/renode/devboards/mspm0c1103_custom.resc
Step 6: Verify headlessly
With RENODE_BIN pointing to a Renode build containing the MSPM0 models:

python -m embeddyn.mechatronics.devboards check mspm0c1103_custom
A passing check boots the demo and looks for the blink-count output on the console.

Adding a general reusable Lab component
The Lab part library is centralized in:

parts.py

There are several component kinds.

Python simulation component
Use this for a motor, sensor, controller, thermal model, or other mathematical plant.

Implement a class with inputs and outputs, normally in:
e:\GIT\embeddyn/embeddyn/mechatronics/plants.py, or
embeddyn/mechatronics/comms/*.py for communication devices.
Add it to _PLANTS or _BOARDS in parts.py.
Add port units to PORT_UNITS if needed.
Example shape:

class MyPlant:
    inputs = ("command",)
    outputs = ("position", "current")
 
    def __init__(self, gain=1.0):
        self.gain = gain
 
    def step(self, dt, inputs, state):
        ...
Then register it in _PLANTS:

("embeddyn.mechatronics.plants:MyPlant",
 "my_plant",
 "My plant",
 "Mechanical",
 "mechanical",
 "motor",
 "Description shown in the part browser."),
After restarting the Lab, it appears in the corresponding category.

Instrument or control
Simple instruments and controls are declared in parts.py:

_INSTRUMENTS: oscilloscope, meter, LED, table, display, etc.
source parts such as slider and switch.
If the existing instrument behavior is sufficient, registration is easy. Completely new visual behavior requires frontend support as well.

Firmware/board component
For MCU boards, prefer the DevBoard path rather than adding directly to parts.py. The dev-board abstraction already handles:

Renode bindings;
UART console;
LED/button companion nodes;
generated .resc scripts;
headless verification.
Practical recommendation
For a quick experiment, use Renode MCU (generic) with a small .resc and bindings file.

For long-term support, add a proper DevBoard entry. To do that accurately, the required board-specific information is:

exact board or custom PCB name;
LED pins and active level;
button pins and active level;
UART TX/RX pins;
whether the target is really C1103 or the C1104 LaunchPad;
which MSPM0 SDK version you use;
whether you want the simple demo firmware or your own firmware only.
The core MSPM0C1103 emulation support is already present; the work is mostly board definition, firmware adaptation, and Lab registration.