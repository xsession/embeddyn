# Video tutorial recorder

Records the video tutorials of the docs (`docs/embeddyn-tutorial/`). `tutorial.py` records the Lab tutorial (program start, a firmware component in the Component builder, an MSPM0C1104 pinout
and bare-metal project in the pin configurator, the build and a Renode run, an ngspice current-sense circuit with a DC
motor and drivetrain, instruments and analysis) by driving a real Lab in headless Firefox through WebDriver. Clicks,
drags and typing are real pointer and keyboard actions; terminal scenes show the output of the commands run during the
take. No Python packages beyond the standard library.

Needs: Firefox and geckodriver, ffmpeg (libx264), Piper or espeak-ng (narration, below), Renode and the Arm GCC in
`~/.config/embeddyn/env.sh` (`python -m embeddyn.mechatronics.devboards user-env`), the MSPM0 SDK, libngspice
(`NGSPICE_LIBRARY`), and `externals/pin_configurator`.

```bash
geckodriver --port 4455 &                       # GECKODRIVER_URL to use another
tools/tutorial_video/reset.sh                   # clean ~/embeddyn-tutorial, a Lab on :8792
python3 tools/tutorial_video/tutorial.py /dev/shm/embeddyn-tutvid/take --dry    # selectors only, no frames
tools/tutorial_video/reset.sh
python3 tools/tutorial_video/tutorial.py /dev/shm/embeddyn-tutvid/take          # frames, narration, timeline.json
python3 tools/tutorial_video/assemble.py /dev/shm/embeddyn-tutvid/take embeddyn-lab-tutorial.mp4
```

`--until ch4_emulation` stops after a chapter; `OUT/checks/*.png` are screenshots at checkpoints (and `failure.png`).
Frames are PNG screenshots with nominal durations: animations are paced per step, simulation runs in real time.
`assemble.py` writes the MP4 (H.264, AAC narration, mov_text subtitles, chapters) and an `.srt` and `.vtt` beside
it; `--crf` trades size for quality, `--size 1280x720` scales the picture down.
The take uses its own data folder (`~/embeddyn-tutorial/data`), so it neither reads nor changes your parts.

`uartnet_tutorial.py` records the UART-network tutorial the same way (pinout, one firmware, `uartnet.yaml`, a run of
124 nodes with the line monitor, deploy to every node, VS Code tasks, the network in the Lab's Analyzer). It runs
the real `python -m embeddyn.mechatronics.uartnet` commands; slow parts (124 nodes loading, a poll round, the Lab
run) are shown as a time-lapse and say so on screen. About 15 minutes for a 6-minute video; Renode needs about
1 GB of RAM for the 124 nodes.

```bash
tools/tutorial_video/reset.sh
python3 tools/tutorial_video/uartnet_tutorial.py /dev/shm/embeddyn-tutvid/utake
python3 tools/tutorial_video/assemble.py /dev/shm/embeddyn-tutvid/utake docs/embeddyn-tutorial/video/embeddyn-uartnet-tutorial.mp4
```

The workspace (`~/embeddyn-tutorial`: the Lab's data, the projects made in the takes) can be a link to a RAM disk:
`ln -sfn /dev/shm/embeddyn-tutvid/ws ~/embeddyn-tutorial`.

## Narration: Piper or espeak-ng

`rec.py` speaks the captions with [Piper](https://github.com/rhasspy/piper) when it finds the program and a voice,
else with espeak-ng (the voice of the older videos). The published videos use the `en_US-ljspeech-medium` voice.

| variable | meaning |
|---|---|
| `EMBEDDYN_TTS` | `piper` or `espeak`; empty: Piper when the two below are found, else espeak-ng |
| `EMBEDDYN_PIPER` | the `piper` program (else `piper` on the PATH) |
| `EMBEDDYN_PIPER_VOICE` | the voice, an `.onnx` file with its `.onnx.json` beside it |
| `EMBEDDYN_PIPER_SPEED` | pace, 1.0 normal; 1.1 is 10 % faster |

`Recorder(..., tts="espeak")` forces an engine in a script; `Recorder.respell` is an optional function that turns the
caption text into what the voice should say (part numbers spelled out, "Gerber" with a hard G); `zero_to_hero.py`
has one. The first line a script prints names the engine and voice.

## Zero to hero series

`zero_to_hero.py OUT --video N` records the five "zero to hero" videos: 1 install and the Lab tour, 2 an Arduino
Uno with catalog parts, 3 an STM32 Nucleo built, run and debugged with GDB, 4 a board from its Gerbers to the exact
3-D board, 5 an own board, a new sensor and a chip check. Every command shown runs for real during the take.

So that no real user name or folder appears, the commands and the Lab run in `sandbox.sh` (bubblewrap): HOME is
`/home/demo`, the prompt `demo@lab`, the repository `/home/demo/embeddyn`, and each tool folder from `TUTVID_TOOLS`
(`name=/real/path ...`) is mounted at `/home/demo/tools/NAME`. `TUTVID_HOME` is the folder shown as `/home/demo`;
its `.config/embeddyn/env.sh` gives the tool paths as seen inside (`RENODE_BIN=/home/demo/tools/renode/renode`,
`ARM_GCC_PATH`, `EMBEDDYN_PYTHON` for a Python with the `boards` extra, `EMBEDDYN_KICAD_3D` for video 4, ...).
`lab.sh` honours `EMBEDDYN_PYTHON`. `TUTVID_LIM` names an optional wrapper for heavy commands (a memory limit).

```bash
export TUTVID_HOME=/work/videos/home TUTVID_TOOLS="renode=/opt/renode arm-gcc=/opt/arm-gcc venv=/opt/venv ..."
export TUTVID_FF_PROFILE=/work/videos/ffprof        # a snap Firefox needs its profile in a folder it may write
geckodriver --port 4455 &
tools/tutorial_video/sandbox.sh tools/tutorial_video/lab.sh 8771 &      # the Lab, as /home/demo sees it
python3 tools/tutorial_video/zero_to_hero.py /work/videos/v2 --video 2 --dry           # selectors only
python3 tools/tutorial_video/zero_to_hero.py /work/videos/v2 --video 2                 # frames and narration
python3 tools/tutorial_video/assemble.py /work/videos/v2 docs/embeddyn-tutorial/video/embeddyn-zero-to-hero-2-arduino-parts.mp4 --crf 30
```

`--start` starts and stops the Lab itself; `--only v4_ch2,v4_ch3` runs some chapters (tests). The firmware and
files the videos use are in `assets/` (`l476-chaser/`: a bare-metal STM32L476 LED chaser; `uno_bench.ino`), and
`demo_board.py OUT` writes the synthetic board of video 4: X2 Gerbers, drill, job file, placement and an assembly
PDF with its parts list. Video 3 never touches a real probe: it debugs Renode's GDB server only.

## Docs media

`stills.py` makes what the docs page needs from a finished video: a still per chapter and a poster
(`docs/embeddyn-tutorial/images/`), WebVTT subtitles next to the video, and the chapter table rows (Markdown) on
stdout for `docs/embeddyn-tutorial/index.md`:

```bash
python3 tools/tutorial_video/stills.py docs/embeddyn-tutorial/video/embeddyn-uartnet-tutorial.mp4 docs/embeddyn-tutorial
```
