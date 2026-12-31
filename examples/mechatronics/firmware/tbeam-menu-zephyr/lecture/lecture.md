# 1 The problem, and the parts that solve it

A LilyGO T-Beam has a small OLED display but hardly any buttons. We want a menu on the display, and four touch pads to
walk through it. This looks like a small task. It is a good lecture because it crosses every layer of an embedded
system: a physical effect, a bus, a driver, a data structure, a graphics library and, at the end, a measurement.

[[fig:wiring]]

| MPR121 board | T-Beam V1.x | Why |
|---|---|---|
| VCC | **3.3 V** | the ESP32's pins do not tolerate 5 V |
| GND, ADDR | GND | ADDR at GND gives the I²C address 0x5A |
| SDA, SCL | GPIO21, GPIO22 | the same two wires as the display |
| IRQ (optional) | GPIO25 | tells the ESP32 that a touch changed (chapter 8) |

**Two chips on two wires** works because I²C is a bus: every transfer begins with an address, and only the chip with
that address answers. The display is 0x3C, the touch chip 0x5A, and the board's own power chip 0x34.

<div class="warn" markdown="1">
**Check your board first.** These pins are those of the T-Beam V1.x. The T-Beam Supreme (ESP32-S3) uses others. The
touch pads are numbered by the electrode they are wired to, and that differs from keypad to keypad.
</div>

## How much time does the bus need?

Every byte on I²C takes nine clock periods: eight bits and an acknowledge. A whole picture for the display is
128 × 64 pixels of one bit:

<div class="calc" markdown="1">
128 × 64 / 8 = 1024 bytes  →  1024 × 9 = 9216 clock periods

at 100 kHz: **92 ms**&emsp;&emsp;at 400 kHz: **23 ms**
</div>

At 100 kHz the eye sees the picture being built, so we set the bus to 400 kHz. Reading the touch state takes only
5 bytes, or 0.11 ms. Keep both numbers in mind: they return in chapters 5 and 7.

<div class="check" markdown="1">
**Check yourself 1.** Could this display show 50 whole pictures a second at 400 kHz? Which clock would it need?
</div>

# 2 From a finger to a number

The pad is one plate of a capacitor. A finger near it adds capacitance. The MPR121 charges the pad with a constant
current *I* for a fixed time *T* and then measures the voltage:

<div class="calc" markdown="1">
V = I · T / C&emsp;&emsp;more capacitance → **lower** voltage → **smaller** number
</div>

So a touch makes the reading go *down*. This is the first thing many people get wrong.

How far down is "touched"? The chip keeps a slowly moving average of the untouched pad, the **baseline**, which follows
temperature and moisture. It compares the *difference* with two thresholds:

<div class="calc" markdown="1">
delta = baseline − data&emsp;&emsp;touched when delta > **12**&emsp;&emsp;released when delta < **6**
</div>

[[fig:touch]]

Two thresholds instead of one is called **hysteresis**. With a single threshold at 12, a finger that hovers around
delta = 12 would give a burst of presses. With two, noise must cross a gap of 6 counts to change the state.

## The state as bits

The chip puts the result for its 12 electrodes in registers 0x00 and 0x01, one bit for each. Electrode *n* has the
value 2ⁿ:

| Pad | Key | Bit | Value |
|---|---|---|---|
| 1 | Up | bit 1 | 2 = 0x002 |
| 3 | Back | bit 3 | 8 = 0x008 |
| 4 | Enter | bit 4 | 16 = 0x010 |
| 7 | Down | bit 7 | 128 = 0x080 |

## A press is a change, not a state

While your finger rests on Down, the chip says 0x080 at every reading: 50 times a second, if we read every 20 ms. The
menu should move *once*. We therefore need the bits that are set now and were not set before:

```cpp
uint16_t now  = touch.touched();
uint16_t down = now & ~last;      // set now, not set before: just pressed
last = now;
```

**Worked example.** Down is held (`last` = 0x080) and Enter is touched as well (`now` = 0x090). Then
`~last` clears bit 7, and `down` = 0x010: only Enter is new.

<div class="check" markdown="1">
**Check yourself 2.** The deltas of one pad are 0, 9, 14, 9, 7, 5. After which readings is it "touched"? What
would a single threshold of 8 have given?
</div>

# 3 Designing the menu before writing code

## The content is a tree

[[fig:tree]]

Every line of the menu is one of three things. It **opens** another menu, it **does** something, or it holds a
**number** to edit. Nothing else exists, so the structure fits in one small record, and the whole menu is a table:

```c
MENU(led_menu,  "LED",    MENU_NUMBER("LED on",   &led_on,   0,    1,    1,   NULL),
                          MENU_NUMBER("Blink ms", &blink_ms, 100,  2000, 100, NULL));
MENU(main_menu, "T-Beam", MENU_SUB("Display", display_menu), MENU_SUB("LED", led_menu),
                          MENU_SUB("Info", info_menu),       MENU_ACTION("Restart", restart));
```

This is the most important design decision of the lecture: **the menu is data, not code**. The alternative, a `switch`
with a case for each screen, grows with every entry. Here a new entry is a new line, and the code that walks through
the menu never changes.

## The behaviour is a state machine

Four keys must do everything, so a key's meaning depends on the state. Draw this before you program it:

[[fig:states]]

| Key | Walking | Editing a number | Message shown |
|---|---|---|---|
| Up / Down | previous / next line | more / less | close it |
| Enter | open, run or begin to edit | keep the value | close it |
| Back | menu above | **restore the old value** | close it |

Three small decisions in this table make the menu pleasant to use:

- At the end of a list the cursor goes **around** to the other end.
- Back remembers **where you were** in the menu above. This needs a stack of (menu, cursor), one for each level.
- While you edit, the value takes effect **at once**, so you see the contrast change. Back must therefore undo it, and
  the old value is saved when editing begins.

[[fig:screens]]

# 4 First version: Arduino

The first version is a sketch in three files, and the division is deliberate:

| File | Knows about | Does not know about |
|---|---|---|
| `menu.h` | the tree and the state machine | display, touch chip, Arduino |
| `mpr121.h` | the registers of the touch chip | the menu |
| `tbeam_menu.ino` | everything, and connects it | – |

The main loop then reads like a sentence:

```cpp
void loop()
{
  press(touchKey());            // a key from the pads, or none
  press(consoleKey());          // the same keys as letters: u d b e
  digitalWrite(LED_PIN, ledOn && millis() / blinkMs % 2 ? LOW : HIGH);   // low = lit
  delay(5);
}
```

`press()` gives the key to the state machine and draws the screen again. Notice `consoleKey()`: the letters `u`, `d`,
`b`, `e` from the serial console do the same as the pads. It costs a few lines and lets you test the menu
**without the touch chip**. In chapter 6 this will divide the search for an error in two.

## The benefit of separation: a test without hardware

As `menu.h` includes nothing from Arduino, it compiles on a PC. This is a complete test:

```cpp
#include <cassert>
#include <cstdio>
#include "menu.h"

static int contrast = 128;
static const Item items[] = {number("Contrast", &contrast, 0, 255, 15),
                             command("Restart", nullptr)};
static const Menu root = {"Test", items, 2};

int main()
{
  MenuWalker w(&root);
  w.press(Key::Up);     assert(w.cursor() == 1);                  // around the end
  w.press(Key::Down);   assert(w.cursor() == 0);
  w.press(Key::Enter);  assert(w.editing());
  w.press(Key::Up);     assert(contrast == 143);                  // changes at once
  w.press(Key::Back);   assert(contrast == 128 && !w.editing());  // Back undoes it
  puts("all passed");
}
```

Save it as `walk.cpp` beside `menu.h`, then compile and run it. It takes a second, not the minutes of building and
flashing:

```bash
g++ -std=c++17 walk.cpp -o walk && ./walk
```

<div class="check" markdown="1">
**Check yourself 3.** Which row of the key table in chapter 3 does each `assert` test? Which rows are not tested yet?
</div>

# 5 Second version: Zephyr and LVGL

The Arduino version does everything itself in one loop. Zephyr, a real-time operating system, gives ready-made layers
instead, and LVGL is a graphics library with labels, focus and scrolling. The same menu becomes:

[[fig:layers]]

| Question | Arduino | Zephyr |
|---|---|---|
| Where are the pins? | constants in the code | **devicetree**, outside the code |
| How does a key arrive? | our function is called in the loop | driver → input event → LVGL |
| Who draws? | we draw every line | LVGL redraws what changed |
| When does code run? | one after the other | several threads, by priority |

## Hardware is described, not programmed

The pins are chosen in embeddyn's **pin configurator** (Lab, *Pins* workspace), which reports conflicts and writes
`pins/pins.overlay`. A second overlay then says what hangs on those pins:

```dts
&i2c0 {
    clock-frequency = <I2C_BITRATE_FAST>;            /* 400 kHz, see chapter 1 */

    oled: ssd1306@3c       { compatible = "solomon,ssd1306fb"; reg = <0x3c>; ... };

    touch_keys: mpr121@5a  { compatible = "nxp,mpr121";        reg = <0x5a>;
        input-codes = <0              INPUT_KEY_UP    0      /* electrodes 0  1  2 */
                       INPUT_KEY_BACK INPUT_KEY_ENTER 0      /*            3  4  5 */
                       0              INPUT_KEY_DOWN  0      /*            6  7  8 */
                       0              0               0>; }; /*            9 10 11 */
};
```

If your keypad is wired differently, you change this table and nothing else. `compatible` connects the description with
a driver. This Zephyr version (3.6) has none for the MPR121, so the project brings its own, `src/input_mpr121.c`. Its
core is the line you know from chapter 2: `changed = now ^ data->touched`. It uses *exclusive or*, because Zephyr wants
to hear about releases as well.

## The trap: two threads and one bus

The first Zephyr version sometimes lost a key press. The console said:

```text
<err> mpr121: read failed: -16
```

−16 is `-EBUSY`: the bus was busy. But why, when I²C drivers have a lock for exactly this? The display was drawn in one
thread, the touch chip read in another. Zephyr 3.6's ESP32 driver first waits until the bus is free and *only then*
takes its lock:

[[fig:bus]]

The urgent thread waits for the bus and does not give up the processor. The other thread holds the bus and would need
the processor to finish. Neither goes on until the wait runs out, after half a second.

**The solution** is not a longer wait or a second attempt. It is to have only one thread that uses the bus: LVGL and the
touch driver both run on Zephyr's *system work queue*, one after the other.

<div class="rule" markdown="1">
**Rule.** A shared resource needs one owner, or a lock that is taken *before* anything is waited for. If only one
thread touches the bus, this kind of error cannot happen.
</div>

<div class="check" markdown="1">
**Check yourself 4.** The Arduino version uses the same two chips on the same bus. Why can it not have this error?
</div>

# 6 Run it without the board, and find errors layer by layer

embeddyn runs the *same binary* that goes into the flash in an emulated ESP32, with a model of the display and of the
touch chip on its bus. Open `examples/mechatronics/tbeam-menu.yaml` in the Lab, tick **real-time ×** and press **Run**.
Four push buttons under *Instruments* are the four pads.

[[fig:lab]]

Without *real-time*, simulated time runs much faster than your hand, and one short press counts as a long one. A press
shorter than about 20 ms can be missed, because the chip is read only every 20 ms.

What the emulator **can** show: whether the code, the registers, the bus addresses and the menu are right. What it
**cannot** show: weak pull-ups, long wires, electrical noise, and the right thresholds for *your* pads. Those are for
the real board.

## Search from the bottom up

A menu that does not react can be broken in six places. Trying things at random is slow. Instead, ask a question at
each layer, beginning at the bottom. The first "no" is where the error is. The letters are typed in the Arduino
version's console (115200 baud):

| | Question | How to ask | If not |
|---|---|---|---|
| 1 | Is there power? | measure 3.3 V at the MPR121 | wiring, power chip |
| 2 | Do the chips answer? | `i` → `0x3C`, `0x5A` (and `0x34` on the board) | SDA/SCL swapped, ADDR, pull-ups |
| 3 | Does the finger change the number? | `t` with and without a finger | pad not connected |
| 4 | Does the delta cross the thresholds? | `t`: above 12 touched, below 6 free | adjust the thresholds |
| 5 | Is it the right key? | touch, read `electrode 7` | correct the key table |
| 6 | Does the menu follow? | `u` `d` `b` `e` | the error is in the menu |

You may also cut the search in half: begin with line 6. If the letters work, menu and display are fine, and only lines
1 to 5 remain. This is a healthy board in the emulator:

```text
T-Beam menu. MPR121 found
touch 0x080                                     Down: bit 7
electrode 7
menu T-Beam > LED                               the menu followed
touch 0x000                                     released
electrode  7 baseline  720 data  720 delta    0      after t, no finger
i2c 0x3C
i2c 0x5A
i2c scan done                                   after i
```

The Zephyr version has no letters, but it logs each step, for example `<inf> menu: LED > Blink ms (editing)`.

<div class="check" markdown="1">
**Check yourself 5.** The scan shows `0x34` and `0x3C` only, and the letters move the menu. Which layers are proven
good? What do you check next?
</div>

# 7 Measure before you optimise

The menu works. Is it efficient? Do not guess: write down what you expect, then measure. In the Lab's **Performance**
tab, **Run and measure** counts every instruction of every function.

[[fig:perf]]

The Zephyr version, 1,232 functions, gave:

| Phase | Instructions |
|---|---|
| Start, first simulated second | 5.9 million |
| Nothing happens, per second | 1.18 million |
| One key press | 0.88 million |

[[fig:cost]]

## How to read this

**Idle.** Of the 1.18 million instructions a second, 0.63 million are the operating system's idle thread, which is only
waiting. The emulator probably wakes it more often than a real chip would, so we leave it out. Of the remaining
527,000 the touch chip takes 394,000:

<div class="calc" markdown="1">
394,000 / 527,000 = **75 %**&emsp;&emsp;394,000 / 50 readings = **7,900 instructions per reading**
</div>

That is a lot for five bytes. The Performance tab shows why: nearly half of it is the I²C driver, which resets
the whole I²C block in every reading. LVGL, which one might have suspected, draws *nothing* while nothing changes.

**A key press.** 96 % of it is drawing. The largest single item is a tiny function that sets one pixel. It is called
once per pixel, and that is what makes it expensive.

## Is it worth improving?

An ESP32 at 240 MHz executes up to 240 million instructions a second on one core. 1.18 million is about 0.5 %. **The
menu is not too slow, and needs no optimisation for speed.** For a device on a battery it is a different question: what
matters there is how often the processor is *woken*, and that is 50 times a second for a pad that nobody touches.

<div class="warn" markdown="1">
**What these numbers are not.** They are instructions, not time. A real ESP32 also waits for flash and memory, which the
emulator does not reproduce. Use the numbers to compare parts and versions; measure time on the real board.
</div>

# 8 One change, checked: interrupt instead of polling

**Polling** asks "has something changed?" again and again. The MPR121 can say so itself: its IRQ pin goes low when a
touch changes, and high again when the state is read. The driver already supports it. With IRQ wired to GPIO25, one line
in `app.overlay` is enough:

```dts
irq-gpios = <&gpio0 25 (GPIO_PULL_UP | GPIO_ACTIVE_LOW)>;
```

**Predict.** The 394,000 instructions a second for reading should disappear, so 527,000 − 394,000 = 133,000 should
remain. A key press should cost about the same as before.

**Measure.** The same firmware with only this line added. The emulated board already has the wire from IRQ to GPIO25:

| Instructions | Polling | Predicted | Interrupt |
|---|---|---|---|
| Reading the chip, per idle second | 394,000 | 0 | **0** |
| All work of the menu, per idle second | 527,000 | 133,000 | **110,000** |
| Everything with the idle thread, per second | 1,177,000 | – | **591,000** |
| One key press | 881,000 | 881,000 | **910,000** |

**Explain the difference.** The idle work fell even further than predicted, because each reading had also cost the
operating system work: waking a thread, setting the next timer. A key press became 3 % dearer: the chip is now read
twice for it, once for the touch and once for the release, and before these readings counted as idle work. A prediction
that is not quite right is not a failure. It shows what you had not yet understood.

<div class="check" markdown="1">
**Check yourself 6.** Someone adds the interrupt *and* a new menu entry, and measures 1,085,000 per key press. What can
they say about the interrupt?
</div>

# 9 On the real board

Flash the image at address 0. This **replaces the firmware on the board**. For a T-Beam on your own computer, `PORT` is
its serial port, such as `COM3` or `/dev/ttyACM0`:

```bash
esptool --chip esp32 --port PORT write-flash 0x0 tbeam-menu-zephyr.bin
```

```bash
python -m serial.tools.miniterm PORT 115200
```

If the board is on **another computer**, embeddyn can lend it over the network:

1. On that computer, run `embeddyn station serve`. It prints a line that begins with `embeddyn-station:`. Treat that
   line like a password.
2. In your Lab, choose **Hardware → ＋ Another computer…** and paste the line.
3. Press **For other programs** at the board. You get an address `rfc2217://127.0.0.1:…`, which takes the place of
   `PORT` in both commands.

Then go through the six questions of chapter 6 from the top. Expect to adjust two things: the **thresholds**, because
your pads and wires differ, and the **key table**, because your keypad may be numbered differently.

<div class="warn" markdown="1">
**What has been tested.** Both versions passed the same ten key presses in the emulator. Neither has run on a
real T-Beam yet, and the network route has not been tried with one. You may see the Zephyr version warn that the chip
"answers 0x…, an MPR121 0x10 0x24". This is probably a peculiarity of the I²C driver, and the keys should still work.
</div>

# Summary

1. **Touch** is a small drop below a moving baseline. Two thresholds keep noise from switching it.
2. **A press is a change:** `now & ~last`.
3. **The menu is data**, a tree in a table. Its behaviour is a state machine that you draw first.
4. **Separate** the menu from the hardware, and you can test it on a PC in a second.
5. **One owner for a shared bus** removes a whole class of errors.
6. **Search for errors from the bottom up**, with one question per layer.
7. **Predict, measure, change one thing, measure again.**

# For the teacher: a plan for 90 minutes

| Minutes | Chapter | Activity |
|---|---|---|
| 0–10 | 1 The parts | Find the two bus addresses in Figure 1. Calculate the bus time |
| 10–25 | 2 Touch | Go through a row of deltas together, first with one threshold, then with two |
| 25–40 | 3 Design | Pairs draw the state machine *before* they see Figure 4 |
| 40–60 | 4, 5 Two versions | Run the test on the PC. Discuss the error with two threads |
| 60–75 | 6 Debugging | Run it in the Lab. One hides an error, the other asks the six questions |
| 75–90 | 7, 8 Measuring | Everyone writes down a prediction, then measure |

Chapter 9 and the exercises are for afterwards.

<div class="break"></div>

# Exercises

The exercises go from understanding to design. Do 1 to 3 on paper. For the others you need the project.

**1. Read the bits** *(understand)*. The chip reports 0x012. Which pads are touched, and which keys are they? Then it
reports 0x082. Which key was just pressed, and which was released?

**2. How late is a key?** *(calculate)* The chip produces a result every 4 ms and wants two equal results before it
changes the state. The firmware reads every 20 ms. How long after the finger's arrival does the firmware know, in
the worst case? And how long until the picture is there, if the whole picture is sent?

**3. Find the layer** *(diagnose)*. For each board, name the layer of chapter 6 and the next step:
(a) `t` shows delta 8 with a finger and 0 without.
(b) Touching the upper pad logs `electrode 4`, and a menu opens.
(c) A single touch moves the cursor by two or three lines.

**4. A new menu** *(apply)*. Add a menu **Sound** with a number **Volume** from 0 to 10 to the Zephyr version, between
*LED* and *Info*. Each change shall write the new value to the log. How many lines of `menu.c` do you have to change?

**5. Extend the test** *(apply)*. The test in chapter 4 does not cover the limits of a number or keeping it with Enter.
Add both.

**6. Poll less often** *(analyse)*. Set `poll-interval-ms = <50>;` in the devicetree. Predict the instructions per idle
second for reading the chip. What do you pay for it? Then measure.

**7. Your own question** *(design)*. The display should go dark after 30 seconds without a key, and the first touch
should only light it again. Which state do you add to the state machine of chapter 3? Draw it with its transitions
before you write code. Which existing state already treats the first key in this way?

# Where everything is

| In the embeddyn repository | |
|---|---|
| `examples/mechatronics/tbeam-menu.yaml` | the Lab project of chapters 6 and 7 |
| `examples/mechatronics/firmware/tbeam-menu-zephyr/` | the Zephyr and LVGL version, with a README on building it |
| `examples/mechatronics/firmware/devboards/esp32/tbeam_menu/` | the Arduino version |
| `examples/mechatronics/boards/tbeam_touch/` | the emulated board |

**Further reading:** NXP, *MPR121 data sheet* and application note *AN3944* (baseline filters) · Solomon Systech,
*SSD1306 data sheet* · Zephyr documentation, *Devicetree* and *Input* · LVGL documentation, *Groups* and *Keypad*

<div class="break"></div>

# Solutions

## Check yourself

**1.** No. 50 pictures need 50 × 9216 = 460,800 clock periods a second, more than 400 kHz provides, even without
addresses and commands. The bus would need at least 461 kHz. This is why drawing only what changed is worthwhile.

**2.** Touched after the third (14 > 12), fourth (9) and fifth reading (7), because it is released only below 6. The
sixth (5) releases it. A single threshold of 8 would have given touched, touched, touched, free, free for readings
two to six: earlier, but with a finger that hovers around 8 it would flicker.

**3.** Up at the first line: walking, Up (around the end). Down: walking, Down. Enter: walking, begin to edit. Up:
editing, more. Back: editing, restore. Not tested: opening a menu and going back, running an action, Enter and Down
while editing, and the message, which belongs to the sketch and not to `menu.h`.

**4.** Reading and drawing are both called from the one `loop()`, so the second cannot begin before the first is done.
It has one owner for the bus, without anyone having planned it.

**5.** The letters prove the menu and the display. The scan proves that the bus works, as two chips answer. Missing is
only 0x5A: check the MPR121's power (layer 1), then its SDA and SCL wires, then ADDR. With ADDR elsewhere than at GND
the chip would answer at 0x5B, 0x5C or 0x5D.

**6.** Nothing about key presses: two things changed at once. (This happened while the lecture was written. The longer list
costs more to draw, not the interrupt.) Change one thing, then measure.

## Exercises

**1.** 0x012 = 16 + 2: pads 4 and 1, Enter and Up. 0x082 = 128 + 2: pads 7 and 1. New is 0x082 & ~0x012 = 0x080, so
**Down was pressed**. Gone is 0x012 & ~0x082 = 0x010, so **Enter was released**. Up is still held.

**2.** Just after a result, a finger waits 4 ms for the next one and 4 ms for the second: 8 ms. Just after a reading it
waits another 20 ms: about **28 ms** in the worst case. A whole picture adds 23 ms on the bus, so about **51 ms**, plus
the calculation. This feels immediate; people notice delays from about 100 ms.

**3.** (a) Layer 4: the finger is seen, but 8 does not cross 12. Set the touch threshold to 6 and release to 3, for
example, or use a larger pad. (b) Layer 5: the pad works but is wired to electrode 4. Change the key table. (c) The
state is right but several presses are recognised. Either the code uses the state and not the change (chapter 2), or
the delta flickers around the thresholds: look at `t`, and move them further apart.

**4.** In `main.c`:

```c
static int volume = 5;

static void set_volume(int value)
{
    LOG_INF("volume %d", value);
}

MENU(sound_menu, "Sound", MENU_NUMBER("Volume", &volume, 0, 10, 1, set_volume));
```

and `MENU_SUB("Sound", sound_menu),` in `main_menu` after *LED*. In `menu.c` you change **no line**: this is the
benefit of a menu that is data. With five entries the list no longer fits on the screen, and LVGL scrolls it.

[[fig:sound]]

**5.** For example, before `puts`:

```cpp
  w.press(Key::Enter);
  for (int i = 0; i < 20; i++)
    w.press(Key::Up);
  assert(contrast == 255);                         // stops at the limit
  w.press(Key::Enter);
  assert(contrast == 255 && !w.editing());         // Enter keeps it
```

**6.** 20 readings a second instead of 50: 394,000 × 20 / 50 ≈ **158,000**, a saving of about 236,000 a second. The
price is delay: the worst case of exercise 2 grows from 28 ms to 58 ms, and presses shorter than about 50 ms can be
missed. The interrupt of chapter 8 has neither disadvantage, but needs a wire.

<div class="warn" markdown="1">
**A trap in chapter 8.** With `irq-gpios` in the devicetree but no wire on the board, no key ever arrives, and no error is
shown: the firmware waits for a signal that never comes.
</div>

**7.** A state **Dark**. Transition into it: 30 s without a key, from any state. Transition out: any key, back to the
state before. The key itself does nothing else. *Message shown* already works like this: its first key only closes the
message. Decide also what happens to a number that is being edited: keep it, or treat the timeout like Back?
