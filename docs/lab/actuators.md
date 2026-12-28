# Actuators, drivers and power supplies

Eighteen kinds of motors and actuators, each with the driver that switches it and the supply that feeds it, ready to place and run. The choice follows the
video [18 Motors & Actuators Explained](https://www.youtube.com/watch?v=yeg2dRH84S4) by Technifyi. The parts behave as the real ones do when something is
wrong as well: a battery sags, a MOSFET without its diode dies, a relay welds, a stepper loses steps, and a board restarts when a servo starts.

![A servo on the supply of its board: at each start the 5 V break down and the board restarts](../images/lab-actuators.png)

## Try one

1. Open **＋ Add component… › System** and type `set` into the search.
2. Choose a card, for example **Servo set**, and press **Add to the schematic**.
3. Press **Run** and drag the slider.

In the servo set the 5 V fall to about 3.2 V each time the servo starts. The ESP32 restarts, its pulse is gone, and the servo never arrives. The
**[Power](power.md)** tab names the supply and the moment. Give the servo a supply of its own, and it turns.

The parts are also in the library one by one, under **Actuators**, **Drivers** and **Power supplies**.

## The eighteen sets

| Set | Actuator | Driver | Supply | What to try |
|---|---|---|---|---|
| **DC motor set** | DC motor, 385 size | MOSFET IRLZ44N | adapter 12 V | set `diode` of the driver to 0 and hold the shaft: the MOSFET dies and the motor cannot be switched off. Or take an IRFZ44N: at 3.3 V it is barely on |
| **Gear motor set** | yellow TT motor, 48:1 | TB6612FNG | two 18650 cells | hold the wheel: the current then is what sizes the driver |
| **Drone motor set** | coreless 8520 | MOSFET AO3400A | one LiPo cell | full throttle for a minute: it has no iron that takes the heat |
| **Vibration set** | coin of 10 mm | MOSFET AO3400A | 3.3 V | its current is too much for a processor's pin |
| **Servo set** | MG996R | none, it is inside | USB, shared with the ESP32 | move it quickly: the board restarts |
| **Endless servo set** | FS90R | none, it is inside | USB | it creeps at 1500 µs: find the pulse at which it stands |
| **Bus servo set** | three STS3215 | their own protocol on one wire | 12 V | give two the same `unit`: nobody understands them any more |
| **Geared stepper set** | 28BYJ-48 | ULN2003 | USB | faster than about 800 half steps a second it only hums |
| **NEMA 17 set** | 17HS4401 | A4988 | adapter 12 V | `vref` too low: the load wins. Too high: the driver switches off, hot |
| **Brushless set** | outrunner 2212, 920 KV | speed controller, 30 A | LiPo, 3 cells | start above 1000 µs: it does not arm |
| **Haptic knob set** | GM2804 | SimpleFOC driver | adapter 12 V | feel clicks that are only software, with a hand on a slider |
| **Linear actuator set** | 12 V, 100 mm | BTS7960 | lead battery | at its end switch the current falls to nothing |
| **Solenoid set** | JF-0530B | MOSFET IRLZ44N | adapter 12 V | leave it on: it overheats. 0.4 of the duty is enough to hold it |
| **Pump set** | pump, 240 L/h | MOSFET IRLZ44N | adapter 12 V | let the tank run empty: the pump runs dry and is stuck for good. Then again with the `guard` at 1 |
| **Valve set** | pilot valve, 1/2 inch | MOSFET IRLZ44N | adapter 12 V | pressure 0.05 bar: it clicks and stays closed |
| **Mains motor set** | single-phase, 0.55 kW | relay, contactor, overload relay | socket 230 V | put the motor on the small relay alone: its contacts weld |
| **Three-phase set** | 0.75 kW, 4 poles | frequency converter over Modbus | 400 V | 25 Hz: about 720 rpm under load, not 750 |
| **Servo drive set** | industrial servo, 400 W | servo drive | socket 230 V | too much load: it stops with an alarm instead of losing steps |

!!! danger "Mains voltage"
    The sets with 230 V and 400 V show how such machines behave. They are no instructions for wiring one: that is work for an electrician.

## Other parts of the library

- **Actuators:** DC motor of 130 size, SG90, direct-acting valve; a **brake on a shaft** as a load that never pushes back, and a **water tank**.
- **Drivers:** L298N, DRV8833, DRV8871, DRV8825; and small **programs** that stand for the processor: direction for an H-bridge, steps with a ramp, a pump with its
  guard, a master for bus servos and one for a frequency converter.
- **Power supplies:** bench supply, 24 V supply, four AA cells, 9 V block, step-down converter LM2596, linear regulator 7805.

## Belts

| Part | What it is |
|---|---|
| **Toothed belt GT2** | 20 to 60 teeth, 6 mm wide |
| **Flat or round belt** | 20 to 60 mm pulleys |
| **V-belt of a machine** | 63 to 160 mm pulleys |
| **Belt axis with a carriage** | a loop round a motor pulley and an idler, as in a printer |

The torque of a motor goes to `motor_torque`, the load to `load_torque`. The ratio is that of the pulleys. The belt is a spring, so three things can go wrong:

- **It stretches.** `slack` (or `deviation` of the axis) is how far the load is behind.
- **It slips or jumps.** More pull than the tension can hold makes a smooth belt slip and a toothed one jump whole teeth. `skipped` counts them, and the position
  is wrong from then on, as in a real printer.
- **It is loose or too tight.** `tone` is the note of the belt when you pluck it: compare it with the real one.

On the axis a carriage far from the motor hangs on a longer piece of belt, so it swings slower and further there.

**Left out:** the belt has no wear, does not climb off its pulleys, and does not get warm.

## Their 3-D shapes

Every actuator, driver, supply and belt has a body. It is drawn from its usual size, not from the maker's CAD. In the library, **✎ Edit its 3-D shape…** opens it in the
[3-D body editor](builder.md#the-3-d-body-editor), and what you save is a version of your own. Shafts, rods and carriages follow the signals.

## Wire your own

| From | To | What it is |
|---|---|---|
| supply `voltage` | driver `supply` | what is left of the voltage at this moment |
| driver `voltage` and `conducts` | motor, pins of the same name | what the motor gets, and whether its current can flow back |
| motor `current` | driver, pin of the same name | the driver warms up, and its limits act |
| driver `supply_current` | supply `load1` to `load4` | the supply sags, limits, or switches off |

Leave out the last wire and the supply is a perfect one. Most trouble with motors begins there, so draw it.

A slider can have the unit `us`: its wire to a servo's `pulse_width` converts to seconds by itself.

To let **real firmware** drive a part, place a board and wire its pins in the place of the slider or the program. The sets themselves run without firmware.

## How far to trust the numbers

Electrical values come from data sheets where there is one, otherwise from what shops write and hobbyists measure. The same name covers different goods:

- **28BYJ-48:** 63.684:1 here, with coils of 50 ohm. Some are 64:1, and some have other coils.
- **JF-0530B:** shops write 0.3 A, a buyer measured 0.9 A. This one has 13 ohm, so 0.9 A.
- **17HS4401:** sold as 1.7 A and as 1.5 A.
- **GM2804:** sold with 5.57 ohm and with 9 ohm.

**Estimated, not looked up:** inertias, friction, heat capacities and thermal resistances, most inductances, and the values of the DRV8833, DRV8871, BTS7960,
contactor, pump, coreless motor and single-phase motor. Times until something overheats are therefore the right order of size, no more. If you have the real one,
[measure it](identify.md), or put a single value into the part with **✎ Change…**.

**Left out:**

- PWM is its average value: no ripple, no noise, no switching edges.
- The board restarts by the voltage alone; its own capacitors are one value.
- The frequency converter knows the registers for run, frequency and status of Delta's drives, not the whole list.
- Two **Bus servo sets** or two **Three-phase sets** in one project share the same wire. Wire the second one to a bus of its own.

### Sources

- **Drivers:** [TB6612FNG](https://toshiba.semicon-storage.com/info/docget.jsp?did=10660), [L298](https://www.st.com/en/product/L298),
  [IRLZ44N](https://www.infineon.com/assets/row/public/documents/24/49/infineon-irlz44npbf-datasheet-en.pdf), [IRFZ44N](https://www.farnell.com/datasheets/1445136.pdf),
  [AO3400A](https://www.aosmd.com/res/datasheets/AO3400A.pdf), [A4988 on its board](https://reprap.org/wiki/Pololu_boards),
  [DRV8825 on its board](https://reprap.org/wiki/A4988_vs_DRV8825_Chinese_Stepper_Driver_Boards),
  [Delta's registers](https://forum.linuxcnc.org/media/kunena/attachments/25835/DELTAMS300RS485ParametersLinuxCNC.pdf)
- **Motors:** [TT motor](https://www.adafruit.com/products/3777), [28BYJ-48](https://datasheetspdf.com/pdf/1006817/Kiatronics/28BYJ-48/1),
  [17HS4401](https://tinkered.ai/components/stepper-17hs4401s), [2212, 920 KV](https://www.getfpv.com/tiger-motor-mn2212-920kv-v2-0.html),
  [GM2804](https://shop.iflight.com/ipower-gm2804-gimbal-motor-pro1153)
- **Servos:** [MG996R](https://people.ece.cornell.edu/land/courses/ece4760/FinalProjects/f2017/kmv48_rp625/kmv48_rp625/kmv48_rp625/MG996RTowerPro.pdf),
  [SG90](https://tams.informatik.uni-hamburg.de/lehre/2023ss/vorlesung/es/doc/sg90.pdf), [FS90R](https://www.pololu.com/category/23/servos),
  [ST3215](https://www.dfrobot.com/product-2962.html) and [its registers](https://docs.waveshare.com/Memory_Map_Explanation/ST_Servo_Memory_Map_Explanation)
- **Others:** [water valve](https://www.adafruit.com/products/997), [JF-0530B](https://www.kiwi-electronics.com/en/jf-0530b-dc12v-5n-solenoid-3710),
  [linear actuator](https://www.walmart.com/ip/1476971324),
  [ESP32 brown-out](https://docs.zephyrproject.org/latest/build/dts/api/bindings/misc/espressif,esp32-brownout.html)
