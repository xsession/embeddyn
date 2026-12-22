# Check a design against rules

The design rule check (DRC) answers two questions about a project: is everything connected as it should be, and does
everything fit where it sits? It comes with rules for both, every one of which you can change, and it takes rules of your own.

![The findings under the schematic](../images/lab-drc.png)

## In the Lab

* **Check** (F8) runs it and opens the **DRC** page under the schematic. With *after every change* on it also runs by
  itself half a second after each edit. The badge on the tab counts the errors (or the warnings, when there are no errors).
* A part with findings has a numbered mark on its corner and a wire is drawn red; click the mark to list only that part's.
* **Show** selects the part or wire. **Waive…** accepts one finding, with a reason: it stays in the list under *waived*
  and no longer counts. **⋯** (or a right click) changes the rule's severity or opens it in the editor.
* **Not checked, and notes** says what there was nothing to check on. No finding and no note means checked and good.

**Rules…** has the built-in rules with their severities and limits, your own rules, the waivers and the general settings.
Changes are part of the project: they are saved with it, and undo takes them back.

## Where the boards sit

A board's own parts are checked as they are placed on the board. For collisions between boards the Lab has to know where
the boards are: **Placement…** puts them in a row on the floor of an enclosure; then drag them in the view from above, lift
them in the view from the front, or type positions and angles. Add boxes and cylinders for what is no board: a battery, a
power supply, a motor, room for a plug. What collides turns red at once.

![Two boards that collide in an enclosure](../images/lab-drc-placement.png)

Positions are in millimetres from the inner lower front left corner, z up; a board's place is the middle of its underside.

## The rules

### Connections

| Rule | As shipped | Finds | Limits |
|---|---|---|---|
| `logic.project`<br>Project file | error | The project cannot be run as it is: a signal, coupling, parameter or binding is not valid. |  |
| `logic.drivers`<br>Two outputs on one signal | error | More than one output writes the same signal: on a real wire they would fight. |  |
| `logic.unconnected`<br>Input not connected | warning | An input of a part has no wire: the model's default value is used, a real input would float. | `except` \*.gate |
| `logic.undriven`<br>Input nobody drives | info | An input reads a signal that nothing writes, so it stays at its initial value. |  |
| `logic.units`<br>Units differ | warning | A wire joins pins with different units, without a coupling that converts. |  |
| `logic.range`<br>Value beyond the input's range | warning | What the source can give, after the coupling's gain and offset, is more than the target allows. |  |
| `logic.bus`<br>Bus with one side only | warning | A bus somebody sends on and nobody reads, or the other way round. A board's displays and speakers are not counted. |  |
| `logic.levels`<br>Logic levels differ | warning | A pin of one board is wired to a pin of another board that works at a different voltage: it needs a level shifter or a pin that tolerates it. | `volts` atmega\*: 5, attiny\*: 5, \*: 3.3<br>`tolerance_v` 0.4 |
| `circuit.floating`<br>Net with one end | warning | A net of a circuit that only one part pin is on (and no binding uses): the part hangs in the air. |  |
| `circuit.ground`<br>Circuit without ground | error | A circuit with no net 0 (or gnd): SPICE cannot solve it. |  |
| `circuit.breadboard`<br>Breadboard against its netlist | error | A saved breadboard joins nets that the circuit keeps apart, or splits one. |  |

### Boards

| Rule | As shipped | Finds | Limits |
|---|---|---|---|
| `board.file`<br>Board description | warning | What the board file itself gets wrong: a pin the chip does not have, a missing model or file. |  |
| `board.pin`<br>One pin, two parts | error | Two parts of a board are wired to the same microcontroller pin. | `shared` reset, rst, clk, clock, sck, mosi, miso, sda, scl, dc, data, latch, backlight |
| `board.i2c`<br>I2C address | error | Two devices on one I2C bus answer to the same address, or an address is one of those I2C reserves (0x00-0x07, 0x78-0x7F). |  |
| `board.access`<br>Net without test access | info | A supply, reset, debug, console or bus net that reaches no test point and no connector: a bring-up has to solder to it, a fixture cannot test it. Checked on boards that carry a test_access list (a KiCad import writes one). | `kinds` supply, reset, debug, console, bus<br>`size_mm` 1.0 |
| `board.connector`<br>Connector pins | warning | A connector that carries signals or power but no ground, or names something the board does not have. | `ground` GND, 0V, VSS, COM, AGND, DGND, PGND<br>`power` 3V3, 5V, 12V, 24V, V\*, \*VCC, \*VDD, \*VIN, NC, SHIELD, PE |

### Collisions

| Rule | As shipped | Finds | Limits |
|---|---|---|---|
| `board.overlap`<br>Parts collide on a board | error | Two parts of a board take the same space. | `allow_mm` 0.1 |
| `board.clearance`<br>Parts too close on a board | warning | Parts closer than the assembly needs: the placer's nozzle, a soldering iron, heat. | `clearance_mm` 0.25<br>`except` (empty) |
| `board.edge`<br>Part at the board's edge | warning | A part sticks out over the board's edge or sits closer to it than the panel cut allows. Parts that hang on a cable are not counted. | `clearance_mm` 0.3<br>`overhang` usb\*, J\*, P\*, \*connector\*, \*plug\* |
| `board.screw`<br>Part over a mounting hole | error | A part stands where the screw's head or its washer goes. | `smallest_mm` 2.0<br>`head_mm` 2.0 |
| `board.height`<br>Part too tall | off | A part higher than the room over the board. Off until you set the height your case leaves. | `maximum_mm` 15.0<br>`except` (empty) |
| `assembly.overlap`<br>Things collide in the assembly | error | Two placed boards or bodies take the same space. | `allow_mm` 0.1 |
| `assembly.clearance`<br>Things too close in the assembly | warning | Two placed boards or bodies are closer than wanted. Set 0 for things that rest on each other, or waive the pair. | `clearance_mm` 1.0 |
| `assembly.enclosure`<br>Does not fit the enclosure | error | Something reaches into a wall, the floor or the lid of the enclosure. | `clearance_mm` 0.0<br>`allow_mm` 0.1 |
| `assembly.unplaced`<br>Board without a place | info | The assembly has places, but not for this board, so it was not checked against the rest. |  |
| `mechanism.overlap`<br>Mechanism collides at its start | warning | Bodies of a MuJoCo model are in each other where the project starts it (`initial`); the solver would throw them apart or clamp them. | `allow_mm` 0.5<br>`ground` False |

Severities are `error`, `warning`, `info` and `off`. Patterns take `*` and `?`, several with commas, upper and lower case
alike. A pin is `node.port`.

## Rules of your own

| `type` | Means | Fields |
|---|---|---|
| `forbid` | Must not be connected | `from` (needed), `to` |
| `require` | Must be connected | `from` (needed), `to` |
| `count` | Number of wires on a pin | `from` (needed), `minimum`, `maximum` |
| `range` | Range of a signal | `signal` (needed), `minimum`, `maximum` |
| `name` | Naming | `of`, `pattern` (needed), `except` |
| `clearance` | Distance between things | `a` (needed), `b`, `minimum_mm` |
| `keepout` | Area kept free on a board | `board` (needed), `x`, `y`, `width`, `height`, `except`, `above_mm` |
| `height` | Height of parts | `parts` (needed), `maximum_mm` |

A pin pattern also matches the signal's name, and a wire is found whichever way round it is drawn. A part is its name, or
`board/part`. A keep-out area is measured from the board's upper left corner, as in the board editor.

## In a file

```yaml
metadata:
  drc:
    extends: ../company-rules.yaml            # a shared file with the same keys, relative to the project
    before_run: warn                          # off | warn (ask when there are errors) | block
    rules:
      board.clearance: {severity: error, clearance_mm: 0.5}
      logic.undriven: "off"
    custom:
      - {id: no-mains, type: forbid, from: "mains.*", to: "mcu*.*", severity: error, title: Mains never on the MCU}
      - {id: antenna, type: keepout, board: radio, x: 0, y: 0, width: 15, height: 8, except: "antenna*"}
    waivers:
      "board.overlap|cap|panel|relay": the capacitor lies down under the relay
  physical:
    enclosure: {size: [160, 110, 45], wall: 2}
    bodies:
      panel: {at: [78, 53, 8], turn: [0, 0, 90]}
      battery: {shape: box, size: [60, 40, 12], at: [40, 30, 0]}
```

Settings add up, the later ones over the earlier: the built-in rules, your defaults (`drc.yaml` in the Lab's data folder;
*Save these rules as my defaults*), the shared file, the project. A mistyped rule or limit is an error, never ignored.

## In a build

```bash
embeddyn mechatronics drc project.yaml --fail-on warning
```

It exits with 1 when something at that severity or above is left, with 2 when the settings are wrong. `--json` gives the whole result.

## What it does not see

* The parts of a finished board from the list are not checked against each other (their pictures are drawings), but the whole
  board is checked in the assembly.
* Parts are boxes and cylinders, as in the board's 3-D view, not the exact STEP model of a package: hence `allow_mm`.
* `mechanism.overlap` looks at a MuJoCo model where the project starts it, not at its movement. Two parts that belong in each
  other, such as a link that turns inside its motor housing, are told apart from a fault in the model itself, with
  `<contact><exclude body1="base" body2="link"/></contact>`: then the solver does not press them apart either.
* Cables are checked on RouteCore's 3-D bench, and CAD assemblies with SolidCraft's interference check.
