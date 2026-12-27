---
name: import-a-machine
description: Make a digital twin of a whole machine from its CAD file and firmware settings in embeddyn. Use for "import a printer", "laser cutter", "CNC", "STEP file", "GLB", "printer.cfg", "$$ settings", "digital twin of my machine".
version: 1.0.0
metadata:
  hermes:
    tags: [embeddyn, simulation, mechatronics]
    category: embeddyn-lab
---

# A machine from its CAD

The user gives a file or folder on this computer. **Never invent a path and never download anything**: if there is no path, ask for one.

## Steps

1. Read it. Nothing is saved yet:

```
machine_import {"path": "/home/user/my-printer", "name": "My printer"}
```

   A folder may hold the CAD (STEP, zip or GLB) and the settings (Klipper's `printer.cfg`, or a text file with what Grbl lists for `$$`).
   If the settings lie elsewhere, give their path as `settings`.
2. `state` is `working`: call `machine_import_state` with the `cad` from the answer. A large STEP file takes minutes.
3. Read `look_at`, then `links`, `axes` and `programmable`. Tell the user what moves and what is doubtful.
4. Correct what is wrong. **Give all corrections again in each call**: only those of the last call count.
5. Only when the user agrees: the same call with `"save": true`.
6. `part_add` with the `part` of the answer. It brings all parts of the machine, wired.
7. `project_check`, then `run`.

## Corrections

| Wrong | Give |
|---|---|
| an assembly moves with the wrong part | `"links": {"/machine/Toolhead:1": "head"}`, with a `path` from `assemblies` |
| something is only there for show | `"links": {"/machine/Banana:1": ""}` leaves it out |
| travel is too short or too long | `"joints": {"head": {"low": -150, "high": 150}}`, in mm from where the CAD shows it |
| a door was not found | `"joints": {"door": {"parent": "frame", "joint": "hinge", "axis": "y", "low": 0, "high": 90}}` and its assembly in `links` |
| the zero of x or y is at the other end | `"flip": ["x"]` |
| wrong firmware | `"control": "klipper"`, `"grbl"`, or `"sweep"` for no firmware |

Here x is to the right, **y is up** and z is to the front. In the firmware z is up. `axes` says which link each firmware axis moves.

## Several boards: microcontrollers and FPGAs

`programmable` lists each board that takes a program: `id`, `kind` (mcu, fpga, computer), `chip`, `runs` and what it `says`.
Programs in the same folder are matched by name. Give the rest with `programs`, by `id`; a new id adds a board:

```
"programs": {
  "panel_pcb": {"chip": "STM32F405", "firmware": "/home/user/panel.elf"},
  "card": {"kind": "fpga", "chip": "XC7A35T", "design": "/home/user/gateware", "clock_hz": 100000000}
}
```

| To say | Give |
|---|---|
| this board moves the axes (only one can) | `"runs": "motion"` |
| this board does nothing | `"runs": "nothing"` |
| the firmware talks to the FPGA over SPI | on the FPGA: `"beside": "panel_pcb", "spi": "spi1", "select": "PA4"` (the pin that selects it; without it frames run together) |
| the serial port with its messages | `"console": "usart2"` |
| two boards are joined | `"wires": [["panel_pcb.usart1", "tool.usart1"]]`, beside `programs` |

`design` is a Verilog file, a folder of them, or a `design.json`. A bitstream alone is not enough. A Raspberry Pi is not emulated.
Boards that Klipper drives itself (`[mcu toolhead]` in printer.cfg) need nothing here: each gets a chip of its own.
A milling machine (`$32=0`, or a spindle in the CAD) mills a test plate: watch `plate_removed` (mm3), `plate_load` (W) and `plate_crash` (mm, must stay 0).
Each board becomes `<name>_<id>` in the project, and its messages are in `text_output` of the run.

## Say this to the user

- What the heaters, fans and motors can do is not in the CAD: those are usual values. Without a settings file so are speeds and scales.
- Cables are a first proposal. A warning about cracked strands comes from the proposed bend: a wider loop repairs it.
- Weights come from volume and material names.

## When it runs

A printer first homes and heats: the first plastic comes after about 40 s of simulated time. Ask for `<name>_controller.ready`,
`<name>_wiring.place_x` and, for a printer, `<name>_machine.part_height`. For a laser cutter: `<name>_controller.errors` and
`<name>_machine.plate_cut`. Give `run` a `wait_seconds` of 300 for a printer.
