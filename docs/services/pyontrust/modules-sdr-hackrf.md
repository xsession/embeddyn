# SDR: HackRF One and the flowgraph runtime

<!-- Fetched by tools/docs/fetch_service_docs.py from externals/pyontrust/docs/modules/sdr-hackrf.md. Do not edit here. -->
!!! info "This page belongs to Test bench (pyontrust)"
    It is the tool's own documentation, shown here as it is in its repository: [`docs/modules/sdr-hackrf.md`](https://github.com/xsession/pyontrust/blob/1776a0ac4827fdb2c27314651eef9e0fcd4a66c5/docs/modules/sdr-hackrf.md). To change it, change it there.


pyontrust receives with a **HackRF One** and processes the samples itself. GNU Radio, gr-osmosdr and SoapySDR are
not needed: the signal processing is the package `pyontrust.sdr` (NumPy and SciPy), and the radio is driven through
its own command line tools.

Three ways to use it, all on the same code:

| Where | What |
|---|---|
| **SDR** page, `/sdr/` | live spectrum and waterfall, wide sweeps, IQ recordings, FM / AM reception to a WAV file |
| **FlowLab**, category *SDR* | 17 blocks: receive, select a channel, filter, demodulate, measure, save |
| Python, `pyontrust.sdr` | a flowgraph of blocks in the manner of GNU Radio |

## What it needs

- the tools `hackrf_info`, `hackrf_transfer` and `hackrf_sweep`: the package `hackrf` on Linux (`sudo apt install
  hackrf`), the release of Great Scott Gadgets on Windows. If they are not on the `PATH`, set `HACKRF_BIN` to their
  folder.
- `pip install -e ".[sdr]"` (NumPy and SciPy).
- on Linux, the udev rule of the `hackrf` package, so that the radio opens without `sudo`.

Without a radio, the source **Simulated band** gives an FM station with a 1 kHz tone 200 kHz above every round
0.5 MHz, two carriers and noise. Everything made from it is marked as simulated: the page shows a banner, a FlowLab
run says "simulated" beside its verdict, a recording has `"simulated": true` in its JSON file.

Levels are in **dBFS**, relative to the full scale of the 8-bit converter. A HackRF is not a calibrated receiver, so
they are not dBm.

## The SDR page

Set the centre frequency (1 MHz … 6000 MHz), the sample rate (2 … 20 MS/s) and the gains, and press **Start**. The
yellow line is the peak hold. *Clipped samples* above 0 % means too much gain. A click into the spectrum puts the
station marker there; **Receive and play** demodulates a few seconds of it. **Record** writes an IQ file and a JSON
file beside it with the rate and the frequency into `artifacts/sdr/`. **Sweep** runs `hackrf_sweep` over up to
0 … 7250 MHz; the live view stops for it and comes back.

The radio can be opened by one program at a time. While the live view runs, recordings, reception and FlowLab's
*HackRF One* block take their samples from the running stream (retuning it for the moment if they ask for other
settings).

## FlowLab blocks

Radio samples travel on `iq` wires together with their sample rate and centre frequency. Audio leaves the
*Demodulator* as an ordinary trace, so *Plot Trace*, *FFT Spectrum*, *Stats* and the rest take it.

| Block | Does |
|---|---|
| HackRF One | receives for up to 10 s; fails if there is no radio, it never makes samples up |
| HackRF Sweep | power over a wide band, with its peaks |
| IQ File | reads `.cs8` (HackRF), `.cu8` (RTL-SDR), `.cs16`, `.cf32` (GNU Radio) |
| Simulated Band, IQ Signal Source | samples without a radio |
| Channel Select | tunes to a channel, filters it out, lowers the rate |
| IQ Filter, IQ Resample, AGC, DC Block | the usual conditioning |
| Demodulator | broadcast FM, narrow-band FM, AM |
| RF Spectrum, RF Waterfall | charts in the node; the spectrum also gives its peaks as data |
| Channel Power | a number in dBFS: feed a *Threshold Check* to get a verdict |
| IQ → Trace | magnitude, real, imaginary, phase or power for the trace blocks |
| IQ File Sink, WAV File Sink | save |

The diagram `sdr_fm_receiver` (Import → saved diagrams) receives 0.5 s, shows spectrum and waterfall, demodulates
one FM station and passes if the station is stronger than -45 dBFS. **Export .py** gives a script that runs the same
blocks without the browser.

## In Python

```python
from pyontrust.sdr import Flowgraph, blocks, dsp
from pyontrust.sdr.hackrf import HackRFConfig

rate = 2_000_000
source = blocks.HackRFSource(HackRFConfig(freq_hz=100.4e6, sample_rate_hz=rate, lna_gain_db=24, vga_gain_db=30))
channel = blocks.FreqXlatingFirFilter(dsp.low_pass(1, rate, 100e3, 50e3), 8, 398e3, rate)   # 100.798 MHz, 250 kS/s
audio = blocks.WbfmReceive(rate / 8, 50_000)
Flowgraph().connect(source, blocks.Head(4 * rate), channel, audio, blocks.WavFileSink("fm.wav", 50_000)).run()
```

| GNU Radio | `pyontrust.sdr.blocks` |
|---|---|
| `osmosdr.source`, `osmosdr.sink` | `HackRFSource`, `HackRFSink` |
| `analog.sig_source_c`, `analog.noise_source_c`, `blocks.vector_source_c`, `blocks.file_source` | `SignalSource`, `NoiseSource`, `VectorSource`, `FileSource` |
| `filter.firdes.low_pass` … | `dsp.low_pass`, `high_pass`, `band_pass`, `band_reject`, `complex_band_pass`, `root_raised_cosine`, `gaussian` |
| `filter.fir_filter_ccf`, `low_pass_filter`, `band_pass_filter` | `FirFilter`, `LowPassFilter`, `BandPassFilter` |
| `filter.freq_xlating_fir_filter_ccf` | `FreqXlatingFirFilter` |
| `filter.rational_resampler_ccc` | `RationalResampler` |
| `blocks.rotator_cc`, `blocks.multiply_cc`, `blocks.add_cc`, `blocks.multiply_const_cc`, `blocks.complex_to_mag` … | `Rotator`, `Multiply`, `Add`, `MultiplyConst`, `ComplexToMag` … |
| `analog.quadrature_demod_cf`, `analog.wfm_rcv`, `analog.nbfm_rx`, `analog.am_demod_cf` | `QuadratureDemod`, `WbfmReceive`, `NbfmReceive`, `AmDemod` |
| `analog.agc_cc`, `filter.dc_blocker_cc`, `analog.pwr_squelch_cc` | `Agc`, `DcBlocker`, `PowerSquelch` |
| `blocks.head`, `blocks.throttle` | `Head`, `Throttle` |
| `blocks.file_sink`, `blocks.wavfile_sink`, `blocks.vector_sink_c`, `blocks.null_sink` | `FileSink`, `WavFileSink`, `VectorSink`, `NullSink` |
| `qtgui.freq_sink_c`, `qtgui.waterfall_sink_c` | `SpectrumProbe`, `WaterfallProbe` (data, no window) |

Not there: synchronisation loops and digital modems (Costas loop, clock recovery, PSK / OFDM), message passing and
tagged streams, `.grc` files. A flowgraph is written in Python or drawn in FlowLab.

### Why it is fast

GNU Radio passes a few thousand samples at a time from thread to thread. Here one scheduler hands each block a
quarter of a million samples, so the time goes into NumPy and SciPy, not into Python:

- a decimating filter computes only the samples it keeps (polyphase), and switches to FFT filtering when it has more
  than about three taps per kept sample;
- the channel filter moves its taps to the channel once, and turns the signal back after the decimation, at the low
  rate;
- AGC, squelch, DC blocker and de-emphasis are single-pole filters done in C, not loops per sample;
- samples stay `complex64` from the radio to the sink.

Measured on a desktop PC, in million samples per second: 8-bit samples to complex about 450; channel selection
2 MS/s → 250 kS/s (97 taps) about 40; a 513-tap filter about 45; a whole FM receiver (channel, demodulator,
de-emphasis, audio resampler) about 33, which is more than the 20 MS/s a HackRF can deliver. GNU Radio was not
installed on that PC, so there is no side-by-side figure. Every kernel gives the same result whatever the
chunks, which the tests check against `scipy.signal.upfirdn`.

Transmitting is in the driver only (`HackRFOne.transmit`, `HackRFSink`), not on the page and not in FlowLab. It
puts a signal on the air: use a cable or a shielded box, or a frequency and power you are licensed for.

## Tests

```bash
python -m pytest tests/sdr_tests                              # no radio needed
PYONTRUST_TEST_HACKRF=1 python -m pytest tests/sdr_tests      # with a HackRF One plugged in
```
