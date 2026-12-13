"""Speakers and microphones of a Renode machine.

Options of a Renode instance::

    speakers:
      - {name: speaker, signal: mcu.speaker, source: "sysbus.pwm 1"}      # a PWM or GPIO output
      - {name: dac, source: "sysbus.dac.OutputVoltage*0.6", wav: out.wav} # a number times a scale (1 = full scale)
    microphones:
      - {name: mic, signal: mcu.mic, target: "sysbus.adc1 5"}             # volts on an ADC channel
      - {name: mic2, target: "sysbus.adc0.SetChannelVoltage(2)", bias: 1.65, swing: 1.0, mode: tone, frequency: 1000}

When embeddyn launches Renode it attaches both to the machine itself, so a project's script needs no change: the
models (``peripherals/AudioCapture.cs`` and ``AudioFeed.cs``, which describe sources and targets) are compiled at
start and take addresses the platform does not use. For a Renode that already runs, include them in its script and give
their ``base``.

A speaker's samples are taken off the pin's own edges, so a 4 kHz tone sounds right with a 10 ms step. ``signal`` gets
the loudness (RMS, 0..1) after each step; the samples come from :meth:`SpeakerTap.track`, or land in ``wav`` when the
run ends; ``high_pass`` (Hz) is where its bass ends: 20, or a few hundred for a small buzzer. A microphone's ``signal`` gets the loudness too; its
samples come from a :class:`~..sound.Microphone`, which the Lab feeds with the browser's microphone. Voltage = bias +
swing * sample. ``source`` and ``target`` may be left out when ``signal`` is bound to a pin or an ADC channel.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from ..sound import MIC_RATE, RATE, Microphone, Track

PERIPHERALS = Path(__file__).resolve().parents[1] / "peripherals"
SPEAKER_BASE, MICROPHONE_BASE, STRIDE = 0xF0B00000, 0xF0C00000, 0x40000
_SPEAKER_MAGIC, _MICROPHONE_MAGIC = 0x524B5053, 0x5243494D
_RING = 0x10000

ReadWord = Callable[[int], int]
ReadBytes = Callable[[int, int], bytes]
WriteWord = Callable[[int, int], None]
WriteBytes = Callable[[int, bytes], None]


def _address(value: Any) -> int:
    return int(value, 0) if isinstance(value, str) else int(value)


def _plain(text: str, what: str) -> str:
    """A source or target goes into a platform description: no quotes or line breaks."""
    if any(ch in text for ch in '"\n\r\\'):
        raise ValueError(f"{what}: invalid characters in {text!r}")
    return text


@dataclass
class SpeakerTap:
    name: str
    signal: str
    source: str = ""
    base: int = SPEAKER_BASE
    machine: str = ""
    rate: int = RATE
    high_pass: float = 20.0
    wav: str | None = None
    track: Track = field(default_factory=Track, repr=False)
    _seen: int | None = None
    _capacity: int = 65536

    @classmethod
    def from_spec(cls, spec: dict[str, Any], index: int = 0) -> "SpeakerTap":
        name = str(spec.get("name") or ("speaker" if index == 0 else f"speaker{index + 1}"))
        rate = int(spec.get("rate", RATE))
        return cls(name=name, signal=str(spec.get("signal") or f"speaker.{name}"),
                   source=_plain(str(spec.get("source") or ""), f"speaker {name}"),
                   base=_address(spec.get("base", SPEAKER_BASE + STRIDE * index)), machine=str(spec.get("machine") or ""),
                   rate=rate, high_pass=float(spec.get("high_pass", 20.0)), wav=str(spec["wav"]) if spec.get("wav") else None, track=Track(rate))

    def description(self, index: int) -> str:
        return (f"embeddynSpeaker{index}: Sound.AudioCapture @ sysbus 0x{self.base:08X}\n"
                f'    sources: "{self.source}"\n    sampleRate: {self.rate}\n'
                f"    highPass: {self.high_pass!r}\n")

    def connect(self, read_word: ReadWord) -> None:
        if read_word(self.base) != _SPEAKER_MAGIC:
            raise RuntimeError(f"speaker {self.name}: no Sound.AudioCapture at 0x{self.base:08X}")
        self._capacity = read_word(self.base + 0x0C)
        self._seen = read_word(self.base + 0x08)
        self.track = Track(read_word(self.base + 0x04))

    def collect(self, read_word: ReadWord, read_bytes: ReadBytes) -> float:
        """Fetch the samples of the last step; returns their loudness."""
        produced = read_word(self.base + 0x08)
        new = (produced - self._seen) & 0xFFFFFFFF
        if new > self._capacity:                       # a step longer than the ring
            self.track.skip(new - self._capacity)
            new = self._capacity
        position = (produced - new) % self._capacity
        while new:
            count = min(new, self._capacity - position)
            self.track.append(np.frombuffer(read_bytes(self.base + _RING + 2 * position, 2 * count), dtype="<i2"))
            new, position = new - count, (position + count) % self._capacity
        self._seen = produced
        return self.track.level


@dataclass
class MicrophoneFeed:
    name: str
    signal: str
    target: str = ""
    base: int = MICROPHONE_BASE
    machine: str = ""
    rate: int = MIC_RATE
    bias: float = 1.65
    swing: float = 1.65
    source: Microphone = field(default_factory=Microphone, repr=False)
    _written: int = 0
    _capacity: int = 65536

    @classmethod
    def from_spec(cls, spec: dict[str, Any], index: int = 0) -> "MicrophoneFeed":
        name = str(spec.get("name") or ("microphone" if index == 0 else f"microphone{index + 1}"))
        source = Microphone(**{k: spec[k] for k in ("mode", "frequency", "amplitude", "gain", "path", "loop") if k in spec})
        return cls(name=name, signal=str(spec.get("signal") or f"microphone.{name}"),
                   target=_plain(str(spec.get("target") or ""), f"microphone {name}"),
                   base=_address(spec.get("base", MICROPHONE_BASE + STRIDE * index)),
                   machine=str(spec.get("machine") or ""), rate=int(spec.get("rate", MIC_RATE)),
                   bias=float(spec.get("bias", 1.65)), swing=float(spec.get("swing", 1.65)), source=source)

    def description(self, index: int) -> str:
        return (f"embeddynMicrophone{index}: Sound.AudioFeed @ sysbus 0x{self.base:08X}\n"
                f'    targets: "{self.target}"\n    sampleRate: {self.rate}\n'
                f"    bias: {self.bias!r}\n    swing: {self.swing!r}\n")

    def connect(self, read_word: ReadWord) -> None:
        if read_word(self.base) != _MICROPHONE_MAGIC:
            raise RuntimeError(f"microphone {self.name}: no Sound.AudioFeed at 0x{self.base:08X}")
        self.rate, self._capacity = read_word(self.base + 0x04), read_word(self.base + 0x0C)
        self._written = 0

    def supply(self, until_seconds: float, write_word: WriteWord, write_bytes: WriteBytes) -> float:
        """Hand over the samples up to ``until_seconds`` of simulated time; returns their loudness."""
        end = int(round(until_seconds * self.rate))
        while self._written < end:
            position = self._written % self._capacity
            count = min(end - self._written, self._capacity - position)
            samples = self.source.samples(self._written, count, self.rate)
            write_bytes(self.base + _RING + 2 * position, np.round(samples * 32767).astype("<i2").tobytes())
            self._written += count
        write_word(self.base + 0x14, self._written & 0xFFFFFFFF)
        return self.source.level


def attach_commands(speakers: list[SpeakerTap], microphones: list[MicrophoneFeed], folder: Path, machine: str) -> str:
    """Monitor commands that add the sound models to the machines (the files they need are written to ``folder``)."""
    commands = []
    for kind, items in (("AudioCapture", speakers), ("AudioFeed", microphones)):
        if items:
            model = folder / f"{kind}.cs"              # a copy: Renode paths must not hold spaces
            model.write_text((PERIPHERALS / model.name).read_text(encoding="utf-8"), encoding="utf-8")
            commands.append(f"include @{model}")
    machines: dict[str, list[str]] = {}
    for items in (speakers, microphones):
        for index, item in enumerate(items):
            machines.setdefault(item.machine or machine, []).append(item.description(index))
    for number, (name, texts) in enumerate(machines.items()):
        description = folder / f"sound{number}.repl"
        description.write_text("\n".join(texts), encoding="utf-8")
        if name:
            commands.append(f'mach set "{name}"')
        commands.append(f"machine LoadPlatformDescription @{description}")
    return "; ".join(commands)
