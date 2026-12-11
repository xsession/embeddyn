# Video tutorials

Narrated recordings of a real Lab session: every click, drag and keystroke is a real pointer or keyboard action in
the Lab, and the terminal scenes show the output of the commands, run during the take. Captions are part of the picture;
the CC button adds the same text as a subtitle track. Click a chapter time to jump to it.

The recorder that makes them is in `tools/tutorial_video/`: re-record after a GUI change with the commands in its
README.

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
