# Video tutorials

Narrated recordings of a real Lab session: every click, drag and keystroke is a real pointer or keyboard action in
the Lab, and the terminal scenes show the output of the commands, run during the take. Captions are part of the picture;
the CC button adds the same text as a subtitle track. Click a chapter time to jump to it.

The recorder that makes them is in `tools/tutorial_video/`: re-record after a GUI change with the commands in its
README.

Short films without narration, of a walking robot cat, a printer and a laser cutter, are under [Machines](../machines/index.md).

## Zero to hero

Five short videos from installing embeddyn to your own board, narrated (Piper, `en_US-ljspeech-medium` voice). Every command shown runs during the take, in a demo home folder. Re-record them with `tools/tutorial_video/zero_to_hero.py --video N` (see its README).

### 1 · Install and the Lab

Get embeddyn and start the Lab with `./run.sh`, record your tool paths once with `user-env`, a tour of the workspaces, the **Browse…** buttons for files and folders, and a first demo project (an own board with LEDs, a knob, an OLED, a servo and a motor) running in Renode.

<figure class="video" markdown="span">
<video id="vid-z2h-1" controls preload="metadata" poster="images/embeddyn-zero-to-hero-1-install-and-lab-poster.png">
<source src="video/embeddyn-zero-to-hero-1-install-and-lab.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-zero-to-hero-1-install-and-lab.vtt">
</video>
<figcaption>5 min 11 s · 8.0 MB · <a href="video/embeddyn-zero-to-hero-1-install-and-lab.mp4" download>MP4</a> ·
<a href="video/embeddyn-zero-to-hero-1-install-and-lab.srt" download>subtitles (SRT)</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-z2h-1" markdown>

| Time | Chapter | |
|---|---|---|
| [0:00](#){ data-seek="0.0" } | Introduction | ![Introduction](images/embeddyn-zero-to-hero-1-install-and-lab-00.jpg){ loading=lazy } |
| [0:19](#){ data-seek="19.4" } | 1 · Get embeddyn and start the Lab | ![1 · Get embeddyn and start the Lab](images/embeddyn-zero-to-hero-1-install-and-lab-01.jpg){ loading=lazy } |
| [1:29](#){ data-seek="89.4" } | 2 · A tour of the workspaces | ![2 · A tour of the workspaces](images/embeddyn-zero-to-hero-1-install-and-lab-02.jpg){ loading=lazy } |
| [3:09](#){ data-seek="189.4" } | 3 · Browse… for files and folders | ![3 · Browse… for files and folders](images/embeddyn-zero-to-hero-1-install-and-lab-03.jpg){ loading=lazy } |
| [4:04](#){ data-seek="244.3" } | 4 · Open a demo project and run it | ![4 · Open a demo project and run it](images/embeddyn-zero-to-hero-1-install-and-lab-04.jpg){ loading=lazy } |
| [5:02](#){ data-seek="302.5" } | Summary | ![Summary](images/embeddyn-zero-to-hero-1-install-and-lab-05.jpg){ loading=lazy } |

</div>

### 2 · An Arduino Uno with catalog parts

Popular parts from the catalog (BME280, SSD1306 OLED, MAX7219 LED matrix, a fan on an L298N) wired to an Uno in the board editor, a real sketch built with `arduino-cli`, **Try in Renode**, the run with the display, matrix, fan and serial monitor live, then an oscilloscope and a multimeter.

<figure class="video" markdown="span">
<video id="vid-z2h-2" controls preload="metadata" poster="images/embeddyn-zero-to-hero-2-arduino-parts-poster.png">
<source src="video/embeddyn-zero-to-hero-2-arduino-parts.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-zero-to-hero-2-arduino-parts.vtt">
</video>
<figcaption>4 min 40 s · 7.4 MB · <a href="video/embeddyn-zero-to-hero-2-arduino-parts.mp4" download>MP4</a> ·
<a href="video/embeddyn-zero-to-hero-2-arduino-parts.srt" download>subtitles (SRT)</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-z2h-2" markdown>

| Time | Chapter | |
|---|---|---|
| [0:00](#){ data-seek="0.0" } | Introduction | ![Introduction](images/embeddyn-zero-to-hero-2-arduino-parts-00.jpg){ loading=lazy } |
| [0:13](#){ data-seek="14.0" } | 1 · The parts in the catalog | ![1 · The parts in the catalog](images/embeddyn-zero-to-hero-2-arduino-parts-01.jpg){ loading=lazy } |
| [0:57](#){ data-seek="57.5" } | 2 · An Uno in the board editor | ![2 · An Uno in the board editor](images/embeddyn-zero-to-hero-2-arduino-parts-02.jpg){ loading=lazy } |
| [2:11](#){ data-seek="132.0" } | 3 · The sketch: arduino-cli, then Try in Renode | ![3 · The sketch: arduino-cli, then Try in Renode](images/embeddyn-zero-to-hero-2-arduino-parts-03.jpg){ loading=lazy } |
| [2:59](#){ data-seek="179.6" } | 4 · Run it | ![4 · Run it](images/embeddyn-zero-to-hero-2-arduino-parts-04.jpg){ loading=lazy } |
| [3:39](#){ data-seek="219.3" } | 5 · Instruments | ![5 · Instruments](images/embeddyn-zero-to-hero-2-arduino-parts-05.jpg){ loading=lazy } |
| [4:28](#){ data-seek="269.0" } | Summary | ![Summary](images/embeddyn-zero-to-hero-2-arduino-parts-06.jpg){ loading=lazy } |

</div>

### 3 · An STM32 Nucleo: build, run, debug

A bare-metal STM32L476 LED chaser built with `make`, **Pins ▸ Firmware project: emulation setup** (debug.sh, gdb.sh, VS Code tasks and launch, lab.yaml), the emulated NUCLEO-L476RG in the Lab, and GDB on Renode's GDB server: breakpoints, backtrace, registers, a watchpoint, changing a variable. Everything is emulated; no probe is used.

<figure class="video" markdown="span">
<video id="vid-z2h-3" controls preload="metadata" poster="images/embeddyn-zero-to-hero-3-stm32-debug-poster.png">
<source src="video/embeddyn-zero-to-hero-3-stm32-debug.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-zero-to-hero-3-stm32-debug.vtt">
</video>
<figcaption>4 min 5 s · 5.8 MB · <a href="video/embeddyn-zero-to-hero-3-stm32-debug.mp4" download>MP4</a> ·
<a href="video/embeddyn-zero-to-hero-3-stm32-debug.srt" download>subtitles (SRT)</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-z2h-3" markdown>

| Time | Chapter | |
|---|---|---|
| [0:00](#){ data-seek="0.0" } | Introduction | ![Introduction](images/embeddyn-zero-to-hero-3-stm32-debug-00.jpg){ loading=lazy } |
| [0:11](#){ data-seek="11.4" } | 1 · The firmware project | ![1 · The firmware project](images/embeddyn-zero-to-hero-3-stm32-debug-01.jpg){ loading=lazy } |
| [0:49](#){ data-seek="49.8" } | 2 · Emulation setup for the project | ![2 · Emulation setup for the project](images/embeddyn-zero-to-hero-3-stm32-debug-02.jpg){ loading=lazy } |
| [1:32](#){ data-seek="93.0" } | 3 · Run it in the Lab | ![3 · Run it in the Lab](images/embeddyn-zero-to-hero-3-stm32-debug-03.jpg){ loading=lazy } |
| [2:06](#){ data-seek="126.1" } | 4 · Breakpoints with GDB on Renode | ![4 · Breakpoints with GDB on Renode](images/embeddyn-zero-to-hero-3-stm32-debug-04.jpg){ loading=lazy } |
| [3:14](#){ data-seek="194.1" } | 5 · The same in VS Code | ![5 · The same in VS Code](images/embeddyn-zero-to-hero-3-stm32-debug-05.jpg){ loading=lazy } |
| [3:56](#){ data-seek="236.3" } | Summary | ![Summary](images/embeddyn-zero-to-hero-3-stm32-debug-06.jpg){ loading=lazy } |

</div>

### 4 · From Gerber files to the exact 3-D board

A board's fabrication files (X2 Gerbers, drill, placement, assembly PDF) read in **Scan ▸ Board files**: parts, pins and nets, **Import & open** as an emulated board running its firmware, the exact 3-D board with its LEDs lit by the firmware, and `pcb_files` / `board exact` on the command line. The board is synthetic (`tools/tutorial_video/demo_board.py`).

<figure class="video" markdown="span">
<video id="vid-z2h-4" controls preload="metadata" poster="images/embeddyn-zero-to-hero-4-board-scan-to-3d-poster.png">
<source src="video/embeddyn-zero-to-hero-4-board-scan-to-3d.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-zero-to-hero-4-board-scan-to-3d.vtt">
</video>
<figcaption>4 min 11 s · 5.7 MB · <a href="video/embeddyn-zero-to-hero-4-board-scan-to-3d.mp4" download>MP4</a> ·
<a href="video/embeddyn-zero-to-hero-4-board-scan-to-3d.srt" download>subtitles (SRT)</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-z2h-4" markdown>

| Time | Chapter | |
|---|---|---|
| [0:00](#){ data-seek="0.0" } | Introduction | ![Introduction](images/embeddyn-zero-to-hero-4-board-scan-to-3d-00.jpg){ loading=lazy } |
| [0:11](#){ data-seek="11.9" } | 1 · The board's fabrication files | ![1 · The board's fabrication files](images/embeddyn-zero-to-hero-4-board-scan-to-3d-01.jpg){ loading=lazy } |
| [0:40](#){ data-seek="40.4" } | 2 · Scan the board files in the Lab | ![2 · Scan the board files in the Lab](images/embeddyn-zero-to-hero-4-board-scan-to-3d-02.jpg){ loading=lazy } |
| [2:13](#){ data-seek="133.2" } | 3 · Import & open: an emulated board | ![3 · Import & open: an emulated board](images/embeddyn-zero-to-hero-4-board-scan-to-3d-03.jpg){ loading=lazy } |
| [2:59](#){ data-seek="179.9" } | 4 · The exact 3-D board, lit by the firmware | ![4 · The exact 3-D board, lit by the firmware](images/embeddyn-zero-to-hero-4-board-scan-to-3d-04.jpg){ loading=lazy } |
| [3:38](#){ data-seek="218.1" } | 5 · From the command line, and a .glb | ![5 · From the command line, and a .glb](images/embeddyn-zero-to-hero-4-board-scan-to-3d-05.jpg){ loading=lazy } |
| [4:02](#){ data-seek="242.1" } | Summary | ![Summary](images/embeddyn-zero-to-hero-4-board-scan-to-3d-06.jpg){ loading=lazy } |

</div>

### 5 · Your own board, a new sensor and a chip

`target find` and `target check` for a microcontroller, a board from scratch in **＋ Add component…**, **Board** (STM32L476RG, four LEDs, a button, the chaser firmware), `sensor new` and `sensor try` for a sensor embeddyn lacks (MAX31875), and the board running in the Lab and checked with `board check`.

<figure class="video" markdown="span">
<video id="vid-z2h-5" controls preload="metadata" poster="images/embeddyn-zero-to-hero-5-own-board-and-chip-poster.png">
<source src="video/embeddyn-zero-to-hero-5-own-board-and-chip.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-zero-to-hero-5-own-board-and-chip.vtt">
</video>
<figcaption>4 min 1 s · 4.9 MB · <a href="video/embeddyn-zero-to-hero-5-own-board-and-chip.mp4" download>MP4</a> ·
<a href="video/embeddyn-zero-to-hero-5-own-board-and-chip.srt" download>subtitles (SRT)</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-z2h-5" markdown>

| Time | Chapter | |
|---|---|---|
| [0:00](#){ data-seek="0.0" } | Introduction | ![Introduction](images/embeddyn-zero-to-hero-5-own-board-and-chip-00.jpg){ loading=lazy } |
| [0:11](#){ data-seek="11.7" } | 1 · Is the microcontroller there? | ![1 · Is the microcontroller there?](images/embeddyn-zero-to-hero-5-own-board-and-chip-01.jpg){ loading=lazy } |
| [0:38](#){ data-seek="38.0" } | 2 · A board from scratch | ![2 · A board from scratch](images/embeddyn-zero-to-hero-5-own-board-and-chip-02.jpg){ loading=lazy } |
| [2:04](#){ data-seek="124.5" } | 3 · A sensor embeddyn does not have yet | ![3 · A sensor embeddyn does not have yet](images/embeddyn-zero-to-hero-5-own-board-and-chip-03.jpg){ loading=lazy } |
| [3:01](#){ data-seek="181.1" } | 4 · Run your board | ![4 · Run your board](images/embeddyn-zero-to-hero-5-own-board-and-chip-04.jpg){ loading=lazy } |
| [3:49](#){ data-seek="229.5" } | Summary | ![Summary](images/embeddyn-zero-to-hero-5-own-board-and-chip-05.jpg){ loading=lazy } |

</div>

## The Lab: from firmware to a working motor drive

From starting the Lab to an emulated LP-MSPM0C1104 that drives a DC motor and measures its current through an
analog circuit: a firmware component in the Component builder, a bare-metal project from a pinout, the build and
a Renode run, ngspice electronics and actuators wired to the MCU, and the signals analysed. The written version of
the pinout and debugging part is [tutorial 13](../tutorials/mspm0c1104-pinout-debug.md).

<figure class="video" markdown="span">
<video id="vid-lab" controls preload="metadata" poster="images/embeddyn-lab-tutorial-poster.jpg">
<source src="video/embeddyn-lab-tutorial.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-lab-tutorial.vtt">
</video>
<figcaption>9 min 18 s · <a href="video/embeddyn-lab-tutorial.mp4" download>MP4</a> ·
<a href="video/embeddyn-lab-tutorial.srt" download>subtitles (SRT)</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-lab" markdown>

| Time | Chapter | |
|---|---|---|
| [0:00](#){ data-seek="0" } | Introduction | ![Title card](images/embeddyn-lab-tutorial-00.jpg){ loading=lazy } |
| [0:21](#){ data-seek="21.7" } | 1 · Start the Lab: `./run.sh`, tool paths, the workspaces | ![Start the Lab](images/embeddyn-lab-tutorial-01.jpg){ loading=lazy } |
| [1:07](#){ data-seek="67.8" } | 2 · A firmware component from zero (Component builder) | ![Component builder](images/embeddyn-lab-tutorial-02.jpg){ loading=lazy } |
| [2:20](#){ data-seek="140.5" } | 3 · Pinout and bare-metal project (pin configurator) | ![Pin configurator](images/embeddyn-lab-tutorial-03.jpg){ loading=lazy } |
| [3:57](#){ data-seek="237.0" } | 4 · Build and run it in Renode | ![Renode run](images/embeddyn-lab-tutorial-04.jpg){ loading=lazy } |
| [5:25](#){ data-seek="325.4" } | 5 · Analog electronics and actuators: ngspice current sense, DC motor, drivetrain | ![Circuit and actuators](images/embeddyn-lab-tutorial-05.jpg){ loading=lazy } |
| [7:15](#){ data-seek="435.2" } | 6 · Instruments and analysis: scope, multimeter, 3-D, replay, CSV | ![Instruments](images/embeddyn-lab-tutorial-06.jpg){ loading=lazy } |
| [9:05](#){ data-seek="545.8" } | Summary | ![Summary](images/embeddyn-lab-tutorial-07.jpg){ loading=lazy } |

</div>

## A UART network of 124 MCUs

124 emulated LP-MSPM0C1104 boards on one multi-drop UART line, all running the same firmware: a pinout and a
bare-metal project, a firmware whose node address comes from a configuration word, the network file, a run with the
line monitor, a new build deployed to every node in one step, the VS Code tasks, and the network in the Lab with its
frames decoded in the Analyzer. The slow parts (Renode loading 124 nodes, a poll round, the Lab run) are shown as a
time-lapse. The written version is the [UART network guide](../guides/uart-network.md).

<figure class="video" markdown="span">
<video id="vid-uartnet" controls preload="metadata" poster="images/embeddyn-uartnet-tutorial-poster.jpg">
<source src="video/embeddyn-uartnet-tutorial.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-uartnet-tutorial.vtt">
</video>
<figcaption>6 min 2 s · <a href="video/embeddyn-uartnet-tutorial.mp4" download>MP4</a> ·
<a href="video/embeddyn-uartnet-tutorial.srt" download>subtitles (SRT)</a></figcaption>
</figure>

<div class="video-chapters" data-video="vid-uartnet" markdown>

| Time | Chapter | |
|---|---|---|
| [0:00](#){ data-seek="0" } | Introduction | ![Title card](images/embeddyn-uartnet-tutorial-00.jpg){ loading=lazy } |
| [0:23](#){ data-seek="23.3" } | 1 · Pinout and bare-metal project: UART 0 on PA17/PA18, LED on PA22 | ![Pinout](images/embeddyn-uartnet-tutorial-01.jpg){ loading=lazy } |
| [1:21](#){ data-seek="81.9" } | 2 · One firmware for every node: frames, the address word at 0x3FF8, master and slaves | ![Firmware](images/embeddyn-uartnet-tutorial-02.jpg){ loading=lazy } |
| [2:13](#){ data-seek="133.9" } | 3 · The network file: `uartnet.yaml` and the Renode script | ![Network file](images/embeddyn-uartnet-tutorial-03.jpg){ loading=lazy } |
| [2:53](#){ data-seek="173.6" } | 4 · Run and monitor 124 nodes | ![Run](images/embeddyn-uartnet-tutorial-04.jpg){ loading=lazy } |
| [3:51](#){ data-seek="231.5" } | 5 · Change the code, deploy to every node | ![Deploy](images/embeddyn-uartnet-tutorial-05.jpg){ loading=lazy } |
| [4:22](#){ data-seek="262.5" } | 6 · In VS Code: the network tasks | ![VS Code tasks](images/embeddyn-uartnet-tutorial-06.jpg){ loading=lazy } |
| [4:33](#){ data-seek="274.0" } | 7 · The network in the Lab: frames in the Analyzer | ![Analyzer](images/embeddyn-uartnet-tutorial-07.jpg){ loading=lazy } |
| [5:48](#){ data-seek="348.9" } | Summary | ![Summary](images/embeddyn-uartnet-tutorial-08.jpg){ loading=lazy } |

</div>

## An FPGA beside an MCU on SPI

A Spartan-6 (XC6SLX9) SPI register bank in the HDL workspace: its ports, Verilog and pins, synthesis to device
cells, a debug session on the emulator with an SPI master, then the same design as a compiled model next to
TMS320F28069 firmware in the Lab, up to the interrupt line reaching the firmware. The written version is the
[FPGA and MCU guide](../guides/fpga-mcu-spi.md).

This one is recorded by a script (`tools/docs/fpga_spi_tutorial.mjs`) in a headless Chrome: it has captions and
no narration, the board is dropped by a scripted drag event, and waits (the build, the runs) are shortened.

<figure class="video" markdown="span">
<video id="vid-fpga-spi" controls preload="metadata" poster="images/embeddyn-fpga-spi-tutorial-poster.jpg">
<source src="video/embeddyn-fpga-spi-tutorial.mp4" type="video/mp4">
<track kind="subtitles" srclang="en" label="English" src="video/embeddyn-fpga-spi-tutorial.vtt">
</video>
<figcaption>1 min 58 s · <a href="video/embeddyn-fpga-spi-tutorial.mp4" download>MP4</a> ·
<a href="video/embeddyn-fpga-spi-tutorial.vtt" download>subtitles (WebVTT)</a></figcaption>
</figure>
