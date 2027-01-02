"""The timing machine: the sounds of a watch, and what a recording of them tells - rate, beat error and amplitude.

Each beat makes three sounds: the pin meets the fork, the stone lets the tooth go and is pushed, the next tooth drops on the other stone (the loudest)."""
from __future__ import annotations

import io
import math
import wave
from typing import Any

import numpy as np

from .design import Watch
from .escapement import RAD
from .physics import DAY

BEATS = (14400, 16200, 18000, 19800, 21600, 25200, 28800, 36000)
MOST = 64 << 20


def times(watch: Watch, seconds: float, scatter: float = 0.0, seed: int = 1, **state: Any) -> list[tuple[float, float, float]]:
    """(pin, impulse, drop) of each beat, in seconds. ``scatter``: how unevenly it ticks, s."""
    now = watch.at(**state)
    if now["amplitude"] is None:
        return []
    b, a = now["balance"], now["amplitude"]
    w = 2 * math.pi * watch.train["hz"] * (1 + now["rate"] / DAY)
    draw = np.random.default_rng(seed)
    rows = []
    for n in range(int(seconds * w / math.pi)):
        k = n % 2
        way = (-1, 1)[k]
        u, _, _, i1, _ = b.beats[k]
        x0 = -b.lift / 2 + way * b.off
        middle = (n + 0.5) * math.pi / w + (float(draw.normal(0, scatter)) if scatter else 0.0)
        rows.append(tuple(middle + math.asin(x / a) / w for x in (x0, x0 + u, x0 + i1)))
    return rows


def sound(rows: list[tuple[float, float, float]], seconds: float, noise: float = 0.02, rate: int = 48000) -> bytes:
    """A WAV file with these beats."""
    t = np.arange(int(0.0035 * rate)) / rate
    data = np.random.default_rng(2).normal(0, noise, int(seconds * rate)) if noise else np.zeros(int(seconds * rate))
    for row in rows:
        for at, loud, tone in zip(row, (0.45, 0.25, 0.8), (7200, 9100, 6100)):
            n = math.ceil(at * rate)
            shape = loud * np.exp(-(t + n / rate - at) / 0.0006) * np.sin(2 * math.pi * tone * (t + n / rate - at))
            if 0 <= n < len(data) - len(t):
                data[n:n + len(t)] += shape
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes((np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


def _samples(data: bytes) -> tuple[np.ndarray, int]:
    try:
        with wave.open(io.BytesIO(data), "rb") as f:
            count, wide, rate, frames = f.getnchannels(), f.getsampwidth(), f.getframerate(), f.readframes(f.getnframes())
    except (wave.Error, EOFError) as error:
        raise ValueError(f"this is no WAV file that can be read{f' ({error})' if str(error) else ''}: save the recording as WAV, 16 bit PCM") from None
    if wide == 2:
        x = np.frombuffer(frames[:len(frames) // 2 * 2], "<i2") / 32768
    elif wide == 1:
        x = np.frombuffer(frames, "u1") / 128 - 1
    elif wide == 4:
        x = np.frombuffer(frames[:len(frames) // 4 * 4], "<i4") / 2 ** 31
    else:
        raw = np.frombuffer(frames[:len(frames) // 3 * 3], "u1").reshape(-1, 3).astype(np.int32)
        x = ((raw[:, 0] | raw[:, 1] << 8 | raw[:, 2] << 16) ^ 0x800000) / 2 ** 23 - 1.0
    x = x[:len(x) // count * count].reshape(-1, count).mean(1)
    if rate < 16000:
        raise ValueError(f"the recording has {rate} samples a second; the ticks need 44100 or more")
    if len(x) < 4 * rate:
        raise ValueError("the recording is too short: 20 seconds or more are good")
    return x[:180 * rate], rate


def listen(data: bytes, lift: float = 52.0, beats: int | None = None) -> dict[str, Any]:
    """Rate (s/day), beat error (ms) and amplitude (degrees) of a recorded watch; ``rows``: [time, deviation in ms] of each beat for the strip."""
    from scipy.ndimage import uniform_filter1d
    from scipy.signal import butter, sosfiltfilt
    if not 20 <= lift <= 80:
        raise ValueError("the lift angle lies between 20 and 80 degrees")
    x, rate = _samples(data)
    high = sosfiltfilt(butter(4, min(3000, 0.3 * rate), "highpass", fs=rate, output="sos"), x)
    loud = uniform_filter1d(np.abs(high), max(1, int(0.00015 * rate)))
    ground = float(np.median(loud))
    quick = max(1, int(rate * 0.0005))
    coarse = loud[:len(loud) // quick * quick].reshape(-1, quick).max(1)
    step = quick / rate
    over = np.clip(coarse - 2 * ground, 0, np.percentile(coarse, 99.5) or 1)
    if not over.any():
        raise ValueError("there is only silence in this recording")
    # the beat: with the right one the sounds gather at the same place of each beat
    spectrum = np.abs(np.fft.rfft(over - over.mean(), 1 << math.ceil(math.log2(len(over)) + 2)))
    line = np.fft.rfftfreq(1 << math.ceil(math.log2(len(over)) + 2), step)

    def power(bph: float) -> float:
        here = [(np.abs(line - k * bph / 3600) < 0.0012 * k * bph / 3600 + 0.02) for k in (1, 2, 3)]
        return float(sum(spectrum[q].max() for q in here if q.any()))
    found = beats or max(BEATS, key=power)
    near = np.abs(line - found / 3600) < 0.003 * found / 3600
    if not beats and spectrum[near].max() < 6 * np.median(spectrum[(line > 1) & (line < 20)]):
        raise ValueError("no steady ticking is heard: hold the microphone to the watch, in a quiet room")
    period = 3600 / found
    # the loudest sound of each beat, followed from beat to beat
    fold = np.zeros(int(round(period / step)))
    np.add.at(fold, ((np.arange(min(len(over), int(12 / step))) * step % period) / step).astype(int) % len(fold), over[:int(12 / step)])
    at, marks, count = float(np.argmax(fold) * step), [], int(len(x) / rate / period) - 1
    for n in range(count):
        a, b = int((at - 0.22 * period) * rate), int((at + 0.22 * period) * rate)
        if a >= 0 and b < len(loud):
            k = a + int(np.argmax(loud[a:b]))
            if loud[k] > 4 * ground:
                marks.append((n, k / rate))
                at += 0.25 * (k / rate - at)
        at += period
    if len(marks) < 12:
        raise ValueError("too few clear ticks are heard: hold the microphone closer to the watch")
    n, t = np.array(marks).T
    keep = np.ones(len(n), bool)
    for _ in range(5):                                          # a line through all beats, with an offset for every other one
        sides = np.c_[n, np.ones(len(n)), np.where(n % 2 == 0, 0.5, -0.5)]
        line_, *_ = np.linalg.lstsq(sides[keep], t[keep], rcond=None)
        off = t - sides @ line_
        spread = 1.4826 * float(np.median(np.abs(off[keep]))) + 1e-5
        keep = np.abs(off) < 4 * spread
    if keep.sum() < 0.5 * count:
        raise ValueError("the ticks are too uneven to measure: another sound may be louder than the watch")
    beat = float(line_[0])
    # all beats on top of each other show where the first sound is
    wide, ahead = int(0.0235 * rate) if period > 0.11 else int(0.017 * rate), {}
    for k in (0, 1):
        rows = [loud[i - wide:i + int(0.002 * rate)] for i in (int(round(v * rate)) for v in (sides @ line_)[keep & (n % 2 == k)]) if i - wide >= 0 and i + int(0.002 * rate) < len(loud)]
        if len(rows) < 4:
            continue
        mean = np.median(rows, axis=0)
        floor = float(np.percentile(mean, 15))
        top = float(mean[wide - int(0.001 * rate):].max())
        level = floor + max(0.1 * (top - floor), 0.35 * floor)
        early = np.flatnonzero(mean > level)
        last = wide + int(np.argmax(mean[wide - int(0.0005 * rate):])) - int(0.0005 * rate)
        rise = last
        while rise > 0 and mean[rise - 1] > floor + 0.5 * (mean[last] - floor):
            rise -= 1
        if len(early) and rise - early[0] > 0.001 * rate:
            ahead[k] = (rise - early[0]) / rate
    amplitude = None
    if ahead:
        bend = math.sin(math.pi * float(np.mean(list(ahead.values()))) / (2 * beat))
        amplitude = lift / 2 / bend if bend > 0 else None
        if amplitude is not None and not 90 <= amplitude <= 380:
            amplitude = None
    # the two stones let their teeth drop at different angles, so the evenness of the beat is taken from the first sounds
    error = (float(line_[2]) - (ahead[0] - ahead[1] if len(ahead) == 2 else 0.0)) * 1e3
    if len(ahead) == 2:
        t = t - np.where(n % 2 == 0, ahead[0], ahead[1])
    strip = [[round(float(v), 4), round(float((v - t[0] - (k - n[0]) * period) * 1e3), 3)] for k, v, ok in zip(n, t, keep) if ok]
    return {"beats": int(found), "rate": (period / beat - 1) * DAY, "error": abs(error), "amplitude": amplitude, "count": int(keep.sum()), "missed": int(count - keep.sum()), "seconds": len(x) / rate,
            "sure": 2 * spread / math.sqrt(keep.sum()) / (float(n[-1] - n[0]) * beat / math.sqrt(12)) * DAY, "lift": lift, "rows": strip}


def strip(watch: Watch, seconds: float = 30, scatter: float = 0.00004, **state: Any) -> list[list[float]]:
    """What a timing machine draws: [time, deviation in ms] of each beat of this watch."""
    rows, period = times(watch, seconds, scatter, **state), 3600 / watch.train["beats"]
    return [[round(q[0], 4), round((q[0] - rows[0][0] - k * period) * 1e3, 3)] for k, q in enumerate(rows)]            # the first sound: the stones drop their teeth at different angles


__all__ = ["BEATS", "MOST", "listen", "sound", "strip", "times"]
