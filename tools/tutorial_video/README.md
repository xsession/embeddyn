# Video tutorial recorder

Records the Lab video tutorial (program start, a firmware component in the Component builder, an MSPM0C1104 pinout
and bare-metal project in the pin configurator, the build and a Renode run, an ngspice current-sense circuit with a DC
motor and drivetrain, instruments and analysis) by driving a real Lab in headless Firefox through WebDriver. Clicks,
drags and typing are real pointer and keyboard actions; terminal scenes show the output of the commands run during the
take. No Python packages beyond the standard library.

Needs: Firefox and geckodriver, ffmpeg (libx264), espeak-ng (narration), Renode and the Arm GCC in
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
`assemble.py` writes the MP4 (H.264, AAC narration, mov_text subtitles, chapters) and an `.srt` beside it.
The take uses its own data folder (`~/embeddyn-tutorial/data`), so it neither reads nor changes your parts.
