"""Speakers and microphones: samples, the Lab's wiring, and both models in Renode."""
import base64
import io
import os
import wave

import numpy as np
import pytest

from embeddyn.mechatronics import devboards
from embeddyn.mechatronics.adapters.renode import RenodeAdapter, _free_port
from embeddyn.mechatronics.gui.document import controls, project_from_graph
from embeddyn.mechatronics.gui.sound import Sound
from embeddyn.mechatronics.sound import Microphone, Track, read_wav, signal_audio, wav_bytes


def pitch(samples, rate):
    spectrum = np.abs(np.fft.rfft(np.asarray(samples, dtype=float) * np.hanning(len(samples))))
    return np.argmax(spectrum) * rate / len(samples)


def test_track_hands_out_any_stretch_and_forgets_the_oldest():
    track = Track(rate=1000, keep_seconds=1.0)
    for k in range(30):
        track.append(np.full(100, k, dtype=np.int16))
    assert len(track) == 3000
    first, samples = track.read(2950)
    assert first == 2950 and list(samples) == [29] * 50
    first, samples = track.read(0)
    assert 1900 <= first <= 2000 and samples[0] == first // 100
    assert track.read(3000) == (3000, pytest.approx(np.zeros(0)))
    with wave.open(io.BytesIO(track.wav())) as f:
        assert f.getframerate() == 1000 and f.getnframes() == len(samples)


def test_a_recorded_signal_sounds_the_same_however_it_is_asked_for():
    t = np.arange(0, 2, 1e-4)
    v = 3.0 + 0.5 * np.sin(2 * np.pi * 440 * t)                # the steady 3.0 is not sound
    whole = signal_audio(t, v)
    assert pitch(whole[48000:], 48000) == pytest.approx(440, abs=2)
    assert abs(np.mean(whole[48000:])) < 200
    late = t >= 0.5
    np.testing.assert_allclose(signal_audio(t[late], v[late], start=60000)[:1000], whole[60000:61000], atol=40)


def test_microphone_sources(tmp_path):
    tone = Microphone("tone", frequency=500, amplitude=0.5)
    parts = np.concatenate([tone.samples(0, 700, 8000), tone.samples(700, 900, 8000)])
    np.testing.assert_allclose(parts, 0.5 * np.sin(2 * np.pi * 500 * np.arange(1600) / 8000), atol=1e-9)
    (tmp_path / "a.wav").write_bytes(wav_bytes(np.full(800, 16384, np.int16), 8000))
    samples, rate = read_wav(tmp_path / "a.wav")
    assert rate == 8000 and samples[0] == 0.5
    tone.configure(mode="file", path=str(tmp_path / "a.wav"), gain=0.5)
    assert tone.samples(0, 4, 16000) == pytest.approx([0.25] * 4)
    with pytest.raises(ValueError):
        tone.configure(mode="radio")


def test_live_microphone_drops_what_a_slow_run_cannot_take():
    live = Microphone("live", backlog=0.2)
    live.push(np.full(16000, 0.1), 16000)                      # a second at once
    live.push(np.full(1600, 0.5), 16000)
    heard = live.samples(0, 8000, 16000)
    assert np.count_nonzero(heard) <= 3200 and heard.max() == pytest.approx(0.5)


def graph(nodes, options, signals=("mcu.pin", "mcu.volts", "plain")):
    return {"name": "t", "root": ".", "extra": {"step_seconds": 0.001, "duration_seconds": 1.0},
            "signals": {name: {"domain": "firmware", "unit": "", "initial": 0.0} for name in signals}, "wires": [],
            "nodes": [{"id": "mcu", "kind": "instance", "domain": "firmware", "spec": {"domain": "firmware", "options": options},
                       "ports": []}] + nodes}


def node(part, signal, **settings):
    return {"id": f"{part}_{signal}".replace(".", "_"), "kind": "source" if part == "microphone" else "instrument", "part": part,
            "settings": settings, "ports": [{"name": "A", "signal": signal}]}


def test_speakers_and_microphones_join_the_pins_their_signals_are_bound_to():
    options = {"backend": "renode", "launch": True, "machine": "m", "script": "x.resc", "inline_bindings": [
        {"signal": "mcu.pin", "object": "sysbus.gpioPortA", "property": "gpio_state", "pin": 3, "direction": "output"},
        {"signal": "mcu.volts", "object": "sysbus.adc1", "property": "adc", "channel": 5, "direction": "input"}]}
    g = graph([node("speaker", "mcu.pin"), node("speaker", "plain"), node("microphone", "mcu.volts", bias=1.0, swing=0.5),
               node("microphone", "plain", mode="tone", frequency=250.0, amplitude=1.0, bias=2.0, swing=0.5)], options)
    assert controls(g) == {}                                   # a microphone's signal is no operator control
    project = project_from_graph(g)
    sound = Sound(project, g)
    made = project.simulator_instances()["mcu"].options
    assert [s["signal"] for s in made["speakers"]] == ["mcu.pin"]
    assert [(m["signal"], m["bias"], m["swing"]) for m in made["microphones"]] == [("mcu.volts", 1.0, 0.5)]
    assert "speakers" not in options                           # the document stays as it was

    adapter = RenodeAdapter(machine="m", inline_bindings=made["inline_bindings"], speakers=made["speakers"],
                            microphones=made["microphones"])
    adapter.prepare({})
    adapter.prepare({})
    assert adapter.speakers[0].source == "sysbus.gpioPortA 3"
    assert adapter.microphones[0].target == "sysbus.adc1 5"
    assert [b.signal for b in adapter.bindings] == ["mcu.pin"]  # the microphone has taken the channel over

    sound.attach({"mcu": adapter})
    forced = {}
    values = []
    for _ in range(4):
        sound.step(forced)
        values.append(forced["plain"])
    assert values == pytest.approx([2.5, 2.0, 1.5, 2.0], abs=1e-9)
    pcm = base64.b64encode(np.full(1600, 8192, "<i2").tobytes()).decode()
    assert sound.hear("mcu.volts", {"mode": "live"}, pcm, 16000)["mode"] == "live"
    assert adapter.microphone("mcu.volts").samples(0, 100, 16000).max() == pytest.approx(0.25)
    rows = [{"time": k * 0.001, "plain": float(np.sin(2 * np.pi * 100 * k * 0.001))} for k in range(1500)]
    rate, first, samples = sound.audio("plain", 48000, rows)
    assert (rate, first) == (48000, 48000) and pitch(samples, rate) == pytest.approx(100, abs=3)
    with pytest.raises(LookupError):
        sound.audio("nothing", 0, rows)


def test_a_source_cannot_break_out_of_the_description():
    with pytest.raises(ValueError):
        RenodeAdapter(speakers=[{"name": "s", "source": 'x"\nevil: Y'}])


def adapter_for(board_id, **options):
    if os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("EMBEDDYN_SKIP_RENODE")
    b = devboards.board(board_id)
    adapter = RenodeAdapter(port=_free_port(), machine=b.machine, launch=True, script=str(b.script), firmware=str(b.firmware),
                            executable=devboards.renode_executable(), **options)
    adapter.prepare({})
    return adapter


needs_renode = pytest.mark.skipif(not devboards.renode_executable(), reason="Renode not installed (RENODE_BIN)")


@needs_renode
def test_a_microphone_puts_its_tone_on_the_adc_channel():
    adapter = adapter_for("nucleo_l476rg", microphones=[{"name": "mic", "target": "sysbus.adc1 5", "mode": "tone",
                                                         "frequency": 100, "amplitude": 0.5}])
    try:
        adapter.start({})
        volts = []
        for k in range(1, 21):
            adapter.step(k * 1e-3, 1e-3, {})
            volts.append(adapter.client.adc_get(adapter.machine, "sysbus.adc1", 5) / 1e6)
    finally:
        adapter.stop()
    expected = 1.65 + 1.65 * 0.5 * np.sin(2 * np.pi * 100 * (np.arange(1, 21) * 1e-3 - 1 / 16000))
    np.testing.assert_allclose(volts, expected, atol=0.04)


@needs_renode
def test_the_board_speaker_plays_a_pwm_tone_at_its_pitch(tmp_path):
    adapter = adapter_for("ek_lm3s2965", speakers=[{"name": "spk", "source": "sysbus.pwm 1", "wav": str(tmp_path / "s.wav")}])
    try:
        adapter.start({})
        write = lambda address, value: adapter.client.bus_write(adapter.machine, address, value)      # noqa: E731
        write(0x400FE100, 1 << 20)                             # RCGC0: PWM
        now, tones = 0, []
        for load in (50000, 25000):                             # square waves, high for half of each period
            for offset, value in ((0x40, 0), (0x50, load - 1), (0x58, load // 2), (0x5C, load // 2), (0x64, 0x80C),
                                  (0x40, 1), (0x08, 2)):
                write(0x40028000 + offset, value)
            for _ in range(50):
                now += 1
                result = adapter.step(now * 0.01, 0.01, {})
            assert result.outputs["speaker.spk"] > 0.2
            track = adapter.audio_track("spk")
            assert len(track) == pytest.approx(now * 480, abs=2)
            tones.append(pitch(track.read(len(track) - 19200)[1], track.rate))
    finally:
        adapter.stop()
    assert 100 < tones[0] < 10000, tones
    assert tones[1] == pytest.approx(2 * tones[0], rel=0.01)
    assert read_wav(tmp_path / "s.wav")[1] == 48000
