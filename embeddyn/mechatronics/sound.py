"""Sound for any co-simulation: what a speaker plays and what a microphone hears.

* :class:`Track` collects the samples a speaker played (16 bit, mono) and hands them out from any position, or as WAV.
* :func:`signal_audio` makes sound of a recorded signal, for projects without firmware (a plant's pressure, a circuit's
  output voltage): it is as good as the signal's sample rate, the project's step.
* :class:`Microphone` is a source of samples: the browser's microphone (``live``), a test tone, noise, a WAV file or
  silence. It answers with the samples of any stretch of simulated time.

The Renode adapter takes speakers and microphones as options (see ``adapters/renode_sound.py``); the Lab's Speaker and
Microphone parts use both kinds (``gui/sound.py``).
"""
from __future__ import annotations

import io
import math
import threading
import wave
from pathlib import Path
from typing import Any, Sequence

import numpy as np

RATE = 48000                  # samples per second of a speaker
MIC_RATE = 16000              # and of a microphone
KEEP_SECONDS = 600.0          # a track keeps the last ten minutes
MODES = ("silence", "live", "tone", "noise", "file")


def wav_bytes(samples: np.ndarray, rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(int(rate))
        f.writeframes(np.asarray(samples, dtype="<i2").tobytes())
    return out.getvalue()


def read_wav(path: Path | str) -> tuple[np.ndarray, int]:
    """A PCM WAV file as one channel of floats (-1..1) and its sample rate."""
    with wave.open(str(path), "rb") as f:
        channels, width, rate, data = f.getnchannels(), f.getsampwidth(), f.getframerate(), f.readframes(f.getnframes())
    if width == 1:
        samples = (np.frombuffer(data, np.uint8).astype(np.float64) - 128) / 128
    elif width == 2:
        samples = np.frombuffer(data, "<i2").astype(np.float64) / 32768
    elif width == 3:
        raw = np.frombuffer(data, np.uint8).reshape(-1, 3).astype(np.int32)
        samples = (((raw[:, 0] << 8) | (raw[:, 1] << 16) | (raw[:, 2] << 24)) >> 8).astype(np.float64) / 8388608
    elif width == 4:
        samples = np.frombuffer(data, "<i4").astype(np.float64) / 2147483648
    else:
        raise ValueError(f"{path}: {8 * width}-bit samples are not supported")
    return samples.reshape(-1, channels).mean(axis=1), rate


class Track:
    """Samples in the order they were played; one thread appends, others read."""

    def __init__(self, rate: int = RATE, keep_seconds: float = KEEP_SECONDS) -> None:
        self.rate = int(rate)
        self.level = 0.0                               # RMS of the latest samples, 0..1
        self._keep = int(keep_seconds * self.rate)
        self._chunks: list[tuple[int, np.ndarray]] = []    # (number of the first sample, samples)
        self._count = 0
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return self._count

    def append(self, samples: np.ndarray) -> None:
        samples = np.array(samples, dtype=np.int16)
        if not len(samples):
            return
        self.level = float(np.sqrt(np.mean((samples / 32768.0) ** 2)))
        with self._lock:
            self._chunks.append((self._count, samples))
            self._count += len(samples)
            while self._count - self._chunks[0][0] - len(self._chunks[0][1]) > self._keep:
                self._chunks.pop(0)

    def skip(self, count: int) -> None:
        """Silence for samples that were lost."""
        self.append(np.zeros(max(0, int(count)), dtype=np.int16))

    def read(self, start: int, limit: int | None = None) -> tuple[int, np.ndarray]:
        """(number of the first sample, samples) from ``start`` on, or from the oldest one still kept."""
        with self._lock:
            parts, first = [], None
            for number, chunk in reversed(self._chunks):
                if number + len(chunk) <= start:
                    break
                offset = max(0, start - number)
                parts.append(chunk[offset:])
                first = number + offset
            end = self._count
        if first is None:
            return min(max(0, start), end), np.zeros(0, dtype=np.int16)
        samples = np.concatenate(parts[::-1])
        return first, samples if limit is None else samples[:limit]

    def wav(self) -> bytes:
        return wav_bytes(self.read(0)[1], self.rate)


def signal_audio(times: Sequence[float], values: Sequence[float | None], start: int = 0, rate: int = RATE,
                 gain: float = 1.0) -> np.ndarray:
    """The samples from number ``start`` on of a recorded signal (1.0 = full scale), its mean taken off."""
    if len(times) < 2:
        return np.zeros(0, dtype=np.int16)
    t = np.asarray(times, dtype=np.float64)
    v = np.array([0.0 if x is None else float(x) for x in values], dtype=np.float64)
    at = np.arange(start, int(math.floor(t[-1] * rate)) + 1) / rate
    # the steady part, over the half second before each point: the same samples come out however they are asked for
    total = np.concatenate(([0.0], np.cumsum((v[1:] + v[:-1]) / 2 * np.diff(t))))
    since = np.maximum(t - 0.5, t[0])
    span = np.maximum(t - since, 1e-12)
    mean = (total - np.interp(since, t, total)) / span
    mean[0] = v[0]
    return np.clip(np.interp(at, t, v - mean) * gain * 32767, -32767, 32767).astype(np.int16)


class Microphone:
    """Samples (-1..1) for a stretch of simulated time, at the rate the consumer asks for."""

    def __init__(self, mode: str = "silence", frequency: float = 440.0, amplitude: float = 0.5, gain: float = 1.0,
                 path: Path | str | None = None, loop: bool = True, backlog: float = 0.4) -> None:
        self.frequency, self.amplitude, self.gain, self.loop = float(frequency), float(amplitude), float(gain), bool(loop)
        self.backlog = float(backlog)                  # seconds of live sound kept at most: more would lag behind
        self._path, self._wave, self._wave_rate = None, np.zeros(0), RATE
        self._live: list[np.ndarray] = []
        self._live_rate = float(MIC_RATE)
        self._live_at = 0.0                            # position in the first waiting block, in its samples
        self._primed = False
        self._lock = threading.Lock()
        self.level = 0.0
        self.mode = "silence"
        self.configure(mode=mode, path=path)

    def configure(self, **settings: Any) -> None:
        """Change settings while the simulation runs."""
        if settings.get("path"):
            path = str(settings["path"])
            if path != self._path:
                self._wave, self._wave_rate = read_wav(path)
                self._path = path
        for name in ("frequency", "amplitude", "gain"):
            if settings.get(name) is not None:
                setattr(self, name, float(settings[name]))
        if settings.get("loop") is not None:
            self.loop = bool(settings["loop"])
        if settings.get("mode") is not None:
            mode = str(settings["mode"])
            if mode not in MODES:
                raise ValueError(f"microphone mode {mode!r}: one of {', '.join(MODES)}")
            if mode == "file" and not len(self._wave):
                raise ValueError("microphone mode 'file' needs the path of a WAV file")
            self.mode = mode

    def push(self, samples: np.ndarray, rate: float) -> None:
        """Live sound, as it arrives."""
        block = np.asarray(samples, dtype=np.float64)
        with self._lock:
            if rate != self._live_rate:
                self._live, self._live_at, self._live_rate = [], 0.0, float(rate)
            self._live.append(block)
            waiting = sum(map(len, self._live)) - self._live_at
            excess = waiting - self.backlog * rate
            if excess > 0:                             # the simulation is slower than real time: drop the oldest
                self._skip(excess)

    def _skip(self, count: float) -> None:
        self._live_at += count
        while self._live and self._live_at >= len(self._live[0]):
            self._live_at -= len(self._live.pop(0))

    def _live_samples(self, count: int, rate: float) -> np.ndarray:
        with self._lock:
            step = self._live_rate / rate
            waiting = sum(map(len, self._live)) - self._live_at
            if not self._primed and waiting < 0.06 * self._live_rate:
                return np.zeros(count)                 # gather a little first, so the sound does not stutter
            self._primed = True
            have = min(count, int(max(0.0, waiting - 1) / step))
            if have < count:
                self._primed = False
            out = np.zeros(count)
            if have:
                line = np.concatenate(self._live)
                out[:have] = np.interp(self._live_at + step * np.arange(have), np.arange(len(line)), line)
                self._skip(have * step)
            return out

    def samples(self, start: int, count: int, rate: float) -> np.ndarray:
        """``count`` samples from number ``start`` on (sample n is at n / rate seconds of simulated time)."""
        if count <= 0:
            return np.zeros(0)
        if self.mode == "live":
            out = self._live_samples(count, rate)
        elif self.mode == "tone":
            out = self.amplitude * np.sin(2 * np.pi * np.mod(self.frequency * np.arange(start, start + count) / rate, 1.0))
        elif self.mode == "noise":
            out = self.amplitude * np.random.default_rng(start).uniform(-1, 1, count)
        elif self.mode == "file" and len(self._wave):
            at = np.arange(start, start + count) * (self._wave_rate / rate)
            if self.loop:
                at = np.mod(at, len(self._wave))
            out = np.interp(at, np.arange(len(self._wave)), self._wave, right=0.0)
        else:
            out = np.zeros(count)
        out = np.clip(out * self.gain, -1.0, 1.0)
        self.level = float(np.sqrt(np.mean(out ** 2)))
        return out
