# SDR

See what a HackRF One receives, record it, listen to it, and build radio tests from blocks.

| | |
|---|---|
| **Open it** | the **SDR** button of the activity bar (the antenna on a mast, in the group **TEST**), or search for "SDR" (++ctrl+k++) |
| **Needs** | the test bench, as the [Bench](bench.md) tab does (`externals/pyontrust`, `pip install -e '.[bench]'`), and the `hackrf` tools of your system (`sudo apt install hackrf`). Without a radio, the source **Simulated band** works |
| **Works on** | recordings and audio files in `artifacts/sdr` of the bench's data folder (`EMBEDDYN_BENCH_DIR`) |

This tab is a frame around two pages of the test bench, [pyontrust](../tools/pyontrust.md): its **SDR** page and
**FlowLab**. It uses the bench process the Bench tab starts, so there is one process and one radio for both tabs.

## When to use it

- Is my transmitter on the air, on which frequency, how strong?
- What else is in the band: a wide sweep, up to 0 … 7250 MHz.
- Record a few seconds of a band as an IQ file, to look at later or to replay through a diagram.
- Turn "the board transmits at least this strong" into a test with a verdict.

## Your first five minutes

1. Press **▶ Start** in the toolbar of the tab. The bench starts; the page of the radio appears.
2. With a HackRF plugged in, its name stands at the top. Without one, choose the source **Simulated band**.
3. Set a centre frequency, for example 100 MHz, and press **▶ Start** on the page. The spectrum and, below it, the
   waterfall run. The yellow line is the peak hold.
4. Click on a station in the spectrum, then **Receive and play**: a few seconds of it are demodulated and played.
5. Switch to **FlowLab** in the toolbar of the tab, **Import** the diagram `sdr_fm_receiver`, and press **▶ Run**:
   the same reception as a diagram, with a PASS or FAIL for the strength of the station.

## What is on the screen

- **Radio / FlowLab** switches between the two pages.
- **▶ Start** starts the bench if it does not run. **⟳** reloads the page, **⧉ Window** opens it in a browser
  window of its own.
- On the radio page: the receiver settings at the left; the spectrum, the waterfall, the peaks and the levels in
  the middle; sweep and recordings below.

Levels are in dBFS, relative to the full scale of the HackRF's converter. They are not dBm: a HackRF is not a
calibrated receiver.

## Receiving, with pictures

The picture of the page, with the simulated band:

![Spectrum, waterfall and levels of the simulated band](../images/lab-sdr.png)

![The receiver runs: spectrum with peak hold, waterfall below](../images/lab/sdr-receive.gif)

A click in the spectrum moves the receiver to that frequency; the table of peaks does the same.

In **FlowLab** a reception is a diagram of blocks: a source, filters, a demodulator, a level with a limit. That is
how "the board transmits at least this strong" becomes a test:

![The radio blocks in FlowLab](../images/lab/sdr-flowlab.png)

## Read more

- [pyontrust](../tools/pyontrust.md), the test bench and its pages.
- [RF / EMC](rf.md), for designing the filter or the antenna whose result you measure here.
