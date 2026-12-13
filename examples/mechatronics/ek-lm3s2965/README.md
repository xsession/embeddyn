# EK-LM3S2965 evaluation kit

`../ek-lm3s2965.yaml` is the Luminary Micro / TI EK-LM3S2965 Rev C board and the kit's LM3S2110 CAN device board, joined
by the CAN cable. Open it in the Lab and press Run:

```bash
python -m embeddyn mechatronics gui examples/mechatronics/ek-lm3s2965.yaml
```

| On the board | In the Lab |
|---|---|
| Select, up, down, left, right, reset | Click them on the board card, or click the card and use Space, the arrow keys and R |
| OLED, status LED, speaker | Live; the speaker button on the card mutes it |
| JTAG/SWD header | Click it to plug in a board to debug: DEBUG OUT lights and the LM3S2965 is held in reset |
| CAN device board, up and down | The volume, with TI's quickstart game on the main board |
| CAN device board, status LED | Flashes with every shot |

## Firmware

The project runs `firmware/firmware.elf`, the program read out of a real board. It is TI's, so it is not in this
repository: `firmware/` is ignored by git. Read your own board through J-Link (this only reads the chip):

```bash
openocd -c "adapter driver jlink; transport select swd; set CHIPNAME lm3s2965" -f target/ti/stellaris.cfg -c "adapter speed 2000; init; dump_image flash.bin 0 0x40000; shutdown"
```

```bash
python -m embeddyn.mechatronics.flashdump flash.bin examples/mechatronics/ek-lm3s2965/firmware/firmware.elf
```

Without a board, write the project again: it then runs the repository's demo firmware (blink, console, button).

```bash
python examples/mechatronics/ek-lm3s2965/make_project.py
```

The CAN device board runs `../firmware/devboards/boards/lm3s2110_can.c`, which speaks the messages of TI's
`can_device_qs`. To run TI's own program instead, set it as that board's firmware in the inspector.
