# mspm0c1104-app: LP-MSPM0C1104 firmware, debugged in Renode, run in the embeddyn Lab

The worked example of [tutorial 13](../../../../docs/tutorials/mspm0c1104-pinout-debug.md): a pinout made in the
pin configurator (`lp_mspm0c1104.zpinproj`), exported as an MSPM0 DriverLib project, built with CMake, debugged with
cortex-debug against Renode, and run in the Lab with its pins as Lab parts.

| Pin | Function |
|---|---|
| PA22 | LED1 (output) |
| PA16 | S1 (input, pull-up, to GND) |
| PA17 / PA18 | UART0 TX / RX: console, 115200 8N1 |
| PA2 | PWM, TIMA0 CCP0 (24 kHz, duty sweeps 0-100 %) |
| PA25 | ADC0 channel 2 (10 bits) |
| PA0 / PA11 | I2C0 SDA / SCL (initialised, no device yet) |

```bash
# once per computer: env.sh (tool paths) and renode/lab.resc; from the embeddyn root, or with embeddyn on PYTHONPATH
python -m embeddyn.mechatronics.devboards setup lp_mspm0c1104 examples/mechatronics/firmware/mspm0c1104-app \
    --elf build/lp_mspm0c1104.elf --pinout lp_mspm0c1104.zpinproj
cd examples/mechatronics/firmware/mspm0c1104-app
./build.sh                    # build/lp_mspm0c1104.elf
code .                        # F5: build, Renode with a GDB server, cortex-debug attaches and stops in main
embeddyn lab lab.yaml --open  # or the Lab: Open > Project file > lab.yaml, Run
```

The console prints `tick N S1=up|down pwm=P% adc=A` every half second. `main.c` is the application; the pin and
peripheral setup (`pin_config.*`, `ti_msp_dl_config.*`, `lp_mspm0c1104.syscfg`) comes from the configurator: export
again with scope `init` after a pinout change. `env.sh` (tool paths) and `renode/lab.resc` (the board script's path)
are this computer's: `setup` makes them, and they are not committed.
