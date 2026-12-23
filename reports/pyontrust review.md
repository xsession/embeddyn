# pyontrust review

23 December 2026, submodule commit `d0266d7`. Four reviews (gateway, core, FlowLab/simulation/fixture, numerics) read the
code and reproduced most findings against stand-ins. **Fixed** means fixed in the working tree with a test, unless noted.

## Fixed

| Area | What was wrong |
|---|---|
| Security | Any web page open in the same browser could run commands through FlowLab, start tests and switch supplies |
| Security | FlowLab, bench load/save and artifact reads reached files outside their folders |
| Runner | Power was measured only after a step's action had ended |
| Runner | Limits were never evaluated and `verdict.json` never written |
| Runner | An instrument that failed to open or close left the others open, outputs possibly on, results lost |
| Runner | A hung action counted as done; Stop did nothing; charge was invented between steps |
| Limits | NaN, a misspelt metric, an empty limit and a step without samples all passed |
| Profiles | Shipped profiles had no steps and "succeeded"; shipped bench and limits files did not load |
| Profiles | Service and command line could not run any profile; one bad request locked the service |
| Profiles | Settings below `params` were ignored: a supply switched on at 3.3 V whatever the file said |
| Results | Simulated values were not marked as such |
| Bench | The Lab Bench page failed with every file; calibration was never applied |
| PPK2 | `set_voltage` took volts for millivolts; wrong time base below 100 kHz |
| Analog Discovery | A lost device read 0 A; cluster timestamps wrong; levels read without fetching them; SPI bit order and UART parity swapped (checked against a stand-in, not a device) |
| J-Link, HackRF, webcam | A failed flash, sweep or snapshot was recorded as done; a line break in a file name was a J-Link command |
| FlowLab | Verdict PASS although a check failed, a block raised or a loop was skipped; a failed assert did not stop the run |
| FlowLab | "Run as HIL" could never start |
| Simulation | Without Renode it invented signals and reported success; scenario errors ended with success; ADC values scaled twice |
| Repository | `editor-core` had no entry in `.gitmodules`: recursive submodule updates failed |
| Shell | Opening the gateway scanned all hardware, even for another page |

## Open: can give a wrong result

1. **AOI passes when nothing was inspected.** Thermal zone limits are not applied; NaN, off-frame zones and zero frames pass.
2. **FlowLab "Save as HIL" drops every limit** and check, and instrument settings; import and export lose supply actions.
3. **FlowLab's exported Python differs from the page:** threshold with nothing wired passes; filters, FFT and constants differ; PPK2, AD3 and seven CAN/display blocks do not export.
4. FlowLab's meter, sleep, TX and vision blocks make their data up (now marked).
5. FlowLab CAN blocks: decode and replay read the wrong field names, receive fails with its defaults, send ignores wired data.
6. FlowLab takes every CSV as 1000 Hz, so frequencies are wrong; text that is no number becomes 0.
7. **CANopen:** NMT, heartbeat, PDO and abort constants are not those of CiA 301; SDO upload framing is wrong and a test pins it; a late reply is taken for the next request.
8. Bus load reads 100 % at 2.6 %; the CAN simulation can deadlock.
9. Control analysis: gain margin missing for every stable loop; discretisation wrong for plants with direct feed-through; anti-windup acts on the wrong rail.
10. Vibration severity about 10 times too lenient; bearing faults missed.
11. Spectroscopy: wavelengths wrong after the range is changed; frames are each scaled by themselves.
12. Stereo: sign of the baseline, failures with 3×N points, depth not metric.
13. Metrics halve the amplitude and alias when decimated; CSV time units can be guessed 1000 times wrong; a steady LED passes the blink test.
14. Seek thermal: temperature jumps after a shutter correction. Missing cameras are replaced by simulated ones.
15. Fixture: I2C, SPI and UART ignore driver errors (a dead device "finds" 112 I2C addresses); PWM measurement wrong below 1 kHz; the shipped scenario names pins the board does not have.
16. Vision and thermal verdicts of a profile do not enter its verdict.
17. In ampere mode the PPK2 does not know the voltage and reports 3.3 V, so power and energy are assumptions.

## Open: pages and safety

1. The CSV plotter's custom code runs any Python, by design; the MCP server writes any file. Keep the gateway on localhost.
2. Text from files is put into pages as HTML (CSV plotter, thermal, FlowLab).
3. Opening the CSV page discards the loaded file; live samples are appended to it.
4. HIL live charts stay empty: the runner publishes nothing.
5. Waveforms: a continuous run cannot be stopped; a dead handle is never dropped.
6. CAN page: NMT codes, repeat count, hidden errors; stopping the simulation stops a real capture.
7. The phone shell command is not quoted.
8. The simulation's Renode start needs a package that is not declared, and does not read `RENODE_BIN`.

## Open: repository

- No licence file (`pyproject.toml` says MIT). About 216 MB of tracked binaries, with Digilent's WaveForms packages and
  vendor data sheets: check that they may be passed on.
- A second, older copy of the pin configurator in `externals/pin_configurator`.
- CI checks folders that no longer exist and runs two test folders. README and docker-compose name old paths.

## Not covered

- Real instruments. Fixes to drivers were checked against stand-ins.
- Tests that need pandas or OpenCV (CSV plotter, AOI, stereo, part of the power framework) and the browser tests.
