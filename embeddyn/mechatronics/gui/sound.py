"""The Lab's Speaker and Microphone parts: what they are wired to, and the samples between the run and the browser.

A **Speaker** plays its signal:

* a ``speakers`` entry of a Renode instance (a dev board with one, or your own): the samples come from the machine;
* a signal bound to a GPIO or PWM pin of a Renode machine the Lab launches: the speaker joins the pin by itself;
* any other signal: its recorded values, as fine as the project's step (0.1 ms or less for anything musical).

A **Microphone** gives its signal what it hears: the browser's microphone, a tone, noise or a WAV file.

* a ``microphones`` entry of a Renode instance: volts on the ADC channel named there;
* a signal bound to an ADC channel of a Renode machine: the same, with the part's own ``bias`` and ``swing``;
* any other signal: one sample per step, bias + swing * sample.
"""
from __future__ import annotations

import base64
from typing import Any

import numpy as np

from ..adapters.renode import load_renode_bindings
from ..sound import MIC_RATE, RATE, Microphone, signal_audio, wav_bytes

MICROPHONE_KEYS = ("mode", "frequency", "amplitude", "gain", "path", "loop")
CHUNK_SECONDS = 2.0          # the most one request hands out


def _nodes(graph: dict[str, Any], part: str) -> list[tuple[str, dict[str, Any]]]:
    """(signal, settings) of every wired node of a part, one per signal."""
    found: dict[str, dict[str, Any]] = {}
    for node in graph.get("nodes") or []:
        if node.get("part") == part and node.get("ports") and node["ports"][0].get("signal"):
            found.setdefault(str(node["ports"][0]["signal"]), dict(node.get("settings") or {}))
    return list(found.items())


def _source_settings(project, settings: dict[str, Any]) -> dict[str, Any]:
    result = {key: settings[key] for key in MICROPHONE_KEYS if settings.get(key) not in (None, "")}
    if result.get("path"):
        result["path"] = str(project.resolve(result["path"]))
    return result


class Sound:
    """The sound of one run. Make it before the adapters: it adds speakers and microphones to the Renode instances."""

    def __init__(self, project, graph: dict[str, Any]) -> None:
        self.project = project
        self.adapters: dict[str, Any] = {}
        self.notes: list[str] = []
        self.sampled: dict[str, tuple[Microphone, float, float]] = {}      # signals without a machine: one value a step
        self._step = 0
        self._settings = dict(_nodes(graph, "microphone"))
        for kind, part in (("speakers", "speaker"), ("microphones", "microphone")):
            for signal, settings in _nodes(graph, part):
                owner = self._owner(kind, signal)
                if owner is None:
                    if part == "microphone":
                        self.sampled[signal] = (Microphone(), float(settings.get("bias", 0.0)), float(settings.get("swing", 1.0)))
                    continue
                name, entries = owner
                if any(str(entry.get("signal")) == signal for entry in entries):
                    continue
                entry = {"name": signal, "signal": signal}
                if part == "microphone":
                    entry.update(bias=float(settings.get("bias", 1.65)), swing=float(settings.get("swing", 1.65)))
                else:
                    entry["high_pass"] = float(settings.get("high_pass", 20.0))
                config = project.simulator_instances()[name]
                config.options[kind] = [*entries, entry]
                self.notes.append(f"{part} on {signal}: joined to {name}")

    def _owner(self, kind: str, signal: str) -> tuple[str, list[dict[str, Any]]] | None:
        """The Renode instance that plays or hears a signal, and its entries of that kind."""
        for name, config in self.project.simulator_instances().items():
            options = config.options
            if options.get("backend") != "renode":
                continue
            entries = list(options.get(kind) or [])
            if any(str(entry.get("signal")) == signal for entry in entries):
                return name, entries
            if not options.get("launch"):
                continue
            path = options.get("bindings")
            try:
                bindings = load_renode_bindings(self.project.resolve(path) if path else None, options.get("machine"),
                                                list(options.get("inline_bindings") or []))
            except (OSError, ValueError):
                continue                               # the adapter reports it
            fits = ("gpio_",) if kind == "speakers" else ("adc",)
            direction = "output" if kind == "speakers" else "input"
            if any(b.signal == signal and b.direction == direction and b.property.startswith(fits) for b in bindings):
                return name, entries
        return None

    def attach(self, adapters: dict[str, Any]) -> None:
        self.adapters = dict(adapters)
        for signal, settings in self._settings.items():
            try:
                microphone = self.microphone(signal)
            except LookupError:                        # mock hardware has no ears
                continue
            microphone.configure(**_source_settings(self.project, settings))

    # speaker ---------------------------------------------------------------
    def track(self, signal: str):
        for adapter in self.adapters.values():
            reader = getattr(adapter, "audio_track", None)
            if reader is not None:
                try:
                    return reader(signal)
                except KeyError:
                    continue
        return None

    def audio(self, signal: str, start: int, rows: list[dict[str, Any]], gain: float = 1.0) -> tuple[int, int, np.ndarray]:
        """(sample rate, number of the first sample, samples) from ``start`` on; a negative start means the latest."""
        track = self.track(signal)
        if track is not None:
            start = max(0, len(track) + start) if start < 0 else start
            first, samples = track.read(start, int(CHUNK_SECONDS * track.rate))
            return track.rate, first, samples
        if not rows or signal not in rows[-1]:
            raise LookupError(f"no signal {signal}")
        end = float(rows[-1]["time"])
        start = max(0, int(end * RATE) + start) if start < 0 else start
        step = max(self.project.step_seconds, 1e-9)
        low = max(0, int(start / RATE / step) - int(1.0 / step) - 2)      # a second before: the mean needs half of it
        part = rows[low:low + int((1.0 + CHUNK_SECONDS) / step) + 4]
        samples = signal_audio([row["time"] for row in part], [row.get(signal) for row in part], start, RATE, gain)
        return RATE, start, samples[:int(CHUNK_SECONDS * RATE)]

    def wav(self, signal: str, rows: list[dict[str, Any]], gain: float = 1.0) -> bytes:
        track = self.track(signal)
        if track is not None:
            return track.wav()
        if not rows or signal not in rows[-1]:
            raise LookupError(f"no signal {signal}")
        return wav_bytes(signal_audio([row["time"] for row in rows], [row.get(signal) for row in rows], 0, RATE, gain), RATE)

    # microphone ------------------------------------------------------------
    def microphone(self, signal: str) -> Microphone:
        if signal in self.sampled:
            return self.sampled[signal][0]
        for adapter in self.adapters.values():
            finder = getattr(adapter, "microphone", None)
            if finder is not None:
                try:
                    return finder(signal)
                except KeyError:
                    continue
        raise LookupError(f"no microphone drives {signal}")

    def hear(self, signal: str, settings: dict[str, Any] | None, pcm: str | None, rate: float) -> dict[str, Any]:
        """New settings and / or live sound (base64, 16 bit little endian) for a microphone."""
        microphone = self.microphone(signal)
        if settings:
            microphone.configure(**_source_settings(self.project, settings))
        if pcm:
            if not 4000 <= rate <= 192000:
                raise ValueError("the sample rate must be between 4000 and 192000")
            microphone.push(np.frombuffer(base64.b64decode(pcm), dtype="<i2") / 32768.0, rate)
        return {"signal": signal, "mode": microphone.mode, "level": microphone.level}

    def step(self, forced: dict[str, float]) -> None:
        """Called after each step: the next value of the microphones that drive a plain signal."""
        if not self.sampled:
            return
        self._step += 1
        for signal, (microphone, bias, swing) in self.sampled.items():
            sample = microphone.samples(self._step, 1, 1.0 / self.project.step_seconds)
            forced[signal] = bias + swing * float(sample[0])


__all__ = ["MIC_RATE", "Sound"]
