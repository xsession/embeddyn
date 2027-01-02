"""The detector ring of a PET as a part of a machine: it counts the pairs of the body that the table holds in it.

What it counts depends on the machine as it is: where the tabletop truly is and how far it hangs, how warm each module is and which voltage it gets, and whether the coincidence processor's gate is open. The log for
the reconstruction has what the controllers say.

Two ways through the electronics run beside each other. The pairs of the image, millions of them, are drawn by petring.py in other processes, for a time that is `time_factor` longer than that of the machine. The
processor itself (petcore.py: the Verilog of the project) gets single photons at the true rate for 1 ms of every 10 ms, and gives the counters that the scan controller watches.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import time
from concurrent.futures import Future, ProcessPoolExecutor
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from ..adapters.engine import Engine
from . import petbody, petfile, pictures, workers as processes
from .blocks import BlockWriter
from .gammacamera import scans_folder
from .petcore import Settings, open_core, photons
from .petimage import service
from .petring import PAIR, Counter, Detector, Ring, Volume

SLICE, EVERY = 1e-3, 10                                          # s of photons for the processor, every so many steps
BLOCK = 0.25                                                     # s of the machine in a block of pairs
ANSWER = 2                                                       # steps until the processor answers
WARMER, SLOW = 7.0, 2.0                                          # degrees over the water with all of its flow; s, much shorter than a real detector's
Pose = tuple[float, float, float]


@lru_cache(maxsize=2)
def _volume(subject: str, settings: tuple[tuple[str, Any], ...]) -> Volume:
    return Volume.of(petbody.make(subject, **dict(settings)).phantom, long=400)


def _at(subject: str, settings: tuple[tuple[str, Any], ...], pose: Pose) -> Volume:
    body = _volume(subject, settings)
    return Volume((body.corner + np.array(pose)).astype(np.float32), body.cell, body.activity, body.mu, tuple((tuple(a + b for a, b in zip(at, pose)), much) for at, much in body.points))      # type: ignore[misc]


def _count(subject: str, settings: tuple[tuple[str, Any], ...], detector: Detector, pose: Pose, seconds: float, seed: tuple[int, ...], clock: np.ndarray, quiet: np.ndarray) -> tuple[np.ndarray, dict[str, Any]]:
    volume = _at(subject, settings, pose)
    return Counter(detector, volume).count(np.random.default_rng(seed), volume.near(-300, 300), seconds, clock, quiet=quiet)


def light(ring: Ring, warm: np.ndarray, volts: np.ndarray) -> np.ndarray:
    """What a module counts against its usual: a SiPM gives 3 % less light for each degree and 14 % more for each 0.1 V, and the energy window stays where it is."""
    high = np.maximum(1 - 0.03 * (warm - 25) + 0.03 / 0.021 * (volts - 28.0), 0.05)

    def part(h: float) -> float:
        width = 511 * h * ring.energy / 2.3548 * math.sqrt(2)
        return 0.5 * (math.erf((ring.high - 511 * h) / width) - math.erf((ring.low - 511 * h) / width))
    return np.array([part(float(h)) for h in high]) / part(1.0)


class PetScanner(Engine):
    inputs = ("arm", "table_ok", "chain", "clear", "use", "show", "bias", "bed", "images", "fault", "top", "height", "sag", "said_travel", "said_lift", "water", "flow", "silent", "clock_error", "hangs", "moved")
    outputs = ("gate", "shown", "singles", "led", "lead", "warm", "prompts", "delayed", "pairs", "module_rate", "scans", "detector", "serviced")
    units = {**dict.fromkeys(("top", "height", "sag", "said_travel", "said_lift", "hangs", "moved"), "mm"), "bias": "V", "water": "degC", "clock_error": "ns", "lead": "ns", "warm": "degC", "prompts": "1/s", "delayed": "1/s",
             "module_rate": "1/s"}
    event_outputs = ("pairs_picture", "scan", "blocks")
    text_outputs = ("pairs_picture",)                # pictures go straight to an instrument, the rest to other parts

    def __init__(self, subject: str = "chest", activity: float = 0.0, zero: float = 1910.0, level: float = 800.0, place_ct: float = 799.523, off_x: float = 0.0, off_y: float = 0.0, off_z: float = 0.0, time_factor: float = 8.0,
                 hdl: str = "", model: str = "auto", seed: int = 1, name: str = "pet", other: int = 0, workers: int = -1, record: int = 1) -> None:
        """``zero``: travel of the table at which the body's x 0 should be in the middle of the ring, by the drawings; ``level``: height of the table at which it lies on the axis; ``place_ct``: its height in
        the CT; ``off_x`` ...: how the ring is mounted off the CT's axis, mm; ``hdl``: folder of the processor's sources; ``other`` 1: the service tables are those of another detector;
        ``record`` 0: only the machine, no pairs for an image."""
        self.subject, self.settings = str(subject), (("activity", float(activity)),) if activity else ()
        petbody.make(self.subject, **dict(self.settings))
        self.zero, self.level, self.place_ct, self.off = float(zero), float(level), float(place_ct), (float(off_x), float(off_y), float(off_z))
        self.time_factor, self.hdl, self.model, self.seed, self.record = float(time_factor), str(hdl), str(model), int(seed), bool(int(record))
        self.name = re.sub(r"[^\w-]+", "-", str(name)).strip("-") or "pet"
        self.workers = int(workers) if int(workers) >= 0 else processes.spare(0.6)
        self.ring = Ring()
        self.detector = Detector.make(self.ring, self.seed)
        self.table = service(Detector.make(self.ring, self.seed + 1) if int(other) else self.detector, self.seed)
        n = self.ring.modules
        self.warm, self.volts = np.full(n, 25.0), np.full(n, 28.0)
        self.core: Any = None
        self.pool: ProcessPoolExecutor | None = None
        self.given = {**dict.fromkeys(self.outputs, 0.0), "detector": float(100 + self.seed), "serviced": float(100 + self.seed + (1 if int(other) else 0))}
        self.asked = [0] * ANSWER
        self.steps = self.cleared = self.scans = self.frames = self.images = 0
        self.epoch = 0                                           # of the processor's time, 10 ps
        self.told: Any = None
        self.pieces: tuple[Pose, np.ndarray, np.ndarray] | None = None                     # pairs and singles of this place, for the processor
        self.block: dict[str, Any] | None = None
        self.scan: dict[str, Any] | None = None
        self.root: Path | None = None
        self.jobs: list[tuple[dict[str, Any], Any]] = []
        self.events: list[tuple[float, str, Any]] = []
        self.shown: dict[str, np.ndarray] = {}
        self.rng = np.random.default_rng([self.seed, 24])

    # -- the engine ----------------------------------------------------------------------------------------------------------------------------
    def start(self, values: Mapping[str, float]) -> None:
        folder = Path(self.hdl) if self.hdl else None
        if folder is not None and not folder.is_absolute() and self.folder is not None:
            folder = Path(self.folder) / folder
        self.core = open_core(folder, self.model)
        self.warm[:] = values["water"] + WARMER / max(values["flow"], 0.05)
        self.images = round(values["images"])

    def _pose(self, values: Mapping[str, float]) -> Pose:
        """Where the body's middle is in the ring."""
        return (values["top"] - self.zero + self.off[0], self.off[1] + values["moved"], values["height"] - self.level - values["sag"] - values["hangs"] + self.off[2])

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        dt, out, n = until - now, self.given, self.ring.modules
        self.steps += 1
        self.warm += (values["water"] + WARMER / max(values["flow"], 0.05) - self.warm) * min(dt / SLOW, 1.0)
        show = round(values["show"])
        if 1 <= show <= n and values["bias"] > 0:
            self.volts[show - 1] = values["bias"]
        gate = values["arm"] > 0.5 and values["table_ok"] > 0.5 and values["chain"] > 0.5
        if (clear := round(values["clear"])) != self.cleared or self.told is None:
            self.cleared = clear
            self._run(values, False, True)
        elif self.steps % EVERY == 0 and gate:
            self._run(values, True, False)
        self.asked = [*self.asked[1:], show]
        if 1 <= (k := self.asked[0]) <= n:
            out["shown"], out["singles"], out["led"] = float(k), float(self.told.singles[k - 1]), float(self.told.led[k - 1])
            out["lead"], out["warm"] = float(self.told.lead[k - 1]) / 100, float(self.warm[k - 1])
        out["gate"] = float(gate)
        if not gate:
            out["prompts"] = out["delayed"] = out["module_rate"] = 0.0
        self._collect(now, until, values, gate)
        return out

    # -- the processor ------------------------------------------------------------------------------------------------------------------------------
    def _off(self, values: Mapping[str, float]) -> np.ndarray:
        """ns that each module's clock is ahead: module 5's is off by the fault"""
        out = self.detector.offset.copy()
        out[4] += values["clock_error"]
        return out

    def _quiet(self, values: Mapping[str, float]) -> np.ndarray:
        out = light(self.ring, self.warm, self.volts)
        if 1 <= (k := round(values["silent"])) <= self.ring.modules:
            out[k - 1] = 0.0
        return out

    def _run(self, values: Mapping[str, float], counts: bool, clear: bool) -> None:
        settings = Settings(int(values["arm"] > 0.5), int(values["table_ok"] > 0.5), int(values["chain"] > 0.5), use_module=round(values["use"]), clear=int(clear), clocks=tuple(int(v) for v in np.rint(self.table.clock * 100)))
        ring, given = self.ring, photons(np.zeros(0, PAIR), np.zeros(self.ring.count), 0.0, self.table.clock, self.rng)
        if counts:
            pairs, singles = self._pieces(self._pose(values))
            quiet, module = self._quiet(values), ring.module(np.arange(ring.count))
            some = pairs[self.rng.integers(0, len(pairs), self.rng.poisson(len(pairs) * SLICE / self.long))] if len(pairs) else pairs
            some = some[self.rng.random(len(some)) < np.minimum(quiet[ring.module(some["a"])] * quiet[ring.module(some["b"])], 1)]
            given = photons(some, singles * quiet[module], SLICE, self._off(values), self.rng, ring.around, ring.wide, self.epoch)
        self.epoch = (self.epoch + round(SLICE * 1e11)) % 2 ** 32
        found, self.told = self.core.run(given, settings)
        if counts:
            late = int(found["delayed"].sum())
            self.given["prompts"], self.given["delayed"] = (len(found) - late) / SLICE, late / SLICE
            self.given["module_rate"] = len(given) / SLICE / ring.modules

    def _pieces(self, pose: Pose) -> tuple[np.ndarray, np.ndarray]:
        """Some thousand true pairs of this place, with the clocks right, and counts/s of each crystal; made again when the body has moved by 2 mm."""
        if self.pieces is None or max(abs(a - b) for a, b in zip(pose, self.pieces[0])) > 2:
            plain = Detector(self.ring, self.detector.gain, np.zeros(self.ring.modules, np.float32))
            volume = _at(self.subject, self.settings, pose)
            counter, source, rng = Counter(plain, volume), volume.near(-300, 300), np.random.default_rng([self.seed, 25, 100000 + round(pose[0] * 10)])
            clock, sees = np.zeros(self.ring.modules, np.float32), plain.gain
            singles = counter.singles(rng, source, sees)
            alive = counter.alive(singles)
            self.long = 0.05
            pairs = [f(rng, source, self.long, alive, clock, sees) for f in (counter.straight, counter.scattered)] if source.total else []
            self.pieces = pose, np.concatenate(pairs) if pairs else np.zeros(0, PAIR), singles * alive[self.ring.module(np.arange(self.ring.count))]
        return self.pieces[1], self.pieces[2]

    long = 0.05                                                  # s of pairs in `pieces`

    # -- the pairs of the image ----------------------------------------------------------------------------------------------------------------------
    def _collect(self, now: float, until: float, values: Mapping[str, float], gate: bool) -> None:
        bed = round(values["bed"])
        if self.block is not None and (not gate or bed != self.block["bed"] or self.block["seconds"] >= BLOCK - 1e-9):
            self._send(now)
        if gate and self.record:
            if self.scan is None:
                self._begin(now)
            if self.block is None:
                self.block = {"bed": bed, "start": now, "seconds": 0.0, "use": (1 << self.ring.modules) - 1, "samples": [], "quiet": []}
            block = self.block
            block["seconds"] += until - now
            block["use"] &= round(values["use"])
            if len(block["samples"]) < 1 or self.steps % 10 == 0:
                block["samples"].append((*self._pose(values), values["said_travel"] - self.zero, 0.0, values["said_lift"]))
                block["quiet"].append(self._quiet(values))
                block["clock"] = self._off(values)
        while self.jobs and (len(self.jobs) > self.workers + 2):         # always the same number: what a run shows does not hang on the computer's speed
            self._take(until)
        if self.scan is not None and (round(values["images"]) != self.images or values["fault"] > 0.5):
            self._finish(until, round(values["images"]) != self.images)
        self.images = round(values["images"])

    def _begin(self, now: float) -> None:
        if self.root is None:
            wanted = scans_folder() / f"{self.name}-{time.strftime('%Y%m%d-%H%M%S')}"
            self.root = next(p for p in (wanted, *(wanted.with_name(f"{wanted.name}-{n}") for n in range(2, 1000))) if not p.exists())
        self.scans += 1
        folder = self.root / f"scan-{self.scans}"
        raw = BlockWriter(folder, "raw")
        petfile.save_table(folder, self.table)
        if self.workers and self.pool is None:
            self.pool = processes.pool(self.workers)
        self.scan = {"folder": folder, "raw": raw, "modules": BlockWriter(folder, "modules"), "log": petfile.PetLog(), "start": now, "truth": [], "pairs": 0, "bins": np.zeros((self.ring.rings, 180))}
        self.given["pairs"] = 0.0

    def _send(self, now: float) -> None:
        block, self.block = self.block, None
        if self.scan is None or block is None or block["seconds"] < 0.5e-3:
            return
        pose = np.array(block["samples"]).mean(0)
        quiet = np.mean(block["quiet"], 0) * (block["use"] >> np.arange(self.ring.modules) & 1)
        detector = Detector(self.ring, self.detector.gain, block["clock"].astype(np.float32))
        given = (self.subject, self.settings, detector, tuple(float(v) for v in pose[:3]), block["seconds"] * self.time_factor, (self.seed, self.scans, len(self.scan["log"]) + len(self.jobs)), self.table.clock,
                 quiet.astype(np.float32))
        self.jobs.append(({**block, "pose": pose}, self.pool.submit(_count, *given) if self.pool else _count(*given)))

    def _take(self, now: float) -> None:
        block, job = self.jobs.pop(0)
        events, facts = job.result() if isinstance(job, Future) else job
        scan, pose = self.scan, block["pose"]
        if scan is None:
            return
        row = scan["raw"].append(events, bed=block["bed"])
        scan["modules"].append(facts["singles"].astype(np.float32))
        delayed = int((events["kind"] == 1).sum())
        scan["log"].add(scan=self.scans, bed=block["bed"], block=row["block"], start=(block["start"] - scan["start"]) * self.time_factor, seconds=block["seconds"] * self.time_factor, use=block["use"],
                        prompts=len(events) - delayed, delayed=delayed, true_travel=pose[0], true_side=pose[1], true_lift=pose[2] + self.level - self.place_ct, said_travel=pose[3], said_side=pose[4], said_lift=pose[5])
        scan["truth"].append({k: int(facts[k]) for k in ("trues", "scattered", "randoms", "delayed")})
        scan["pairs"] += len(events) - delayed
        self.given["pairs"] = float(scan["pairs"])
        self.events.append((now, "blocks", {**row, "folder": scan["folder"].name}))
        # where the lines cross the middle, for the eye: ring of the mean place, against the angle
        some = events[events["kind"] == 0][::3]
        rows = (some["a"].astype(int) // self.ring.around + some["b"] // self.ring.around) // 2
        angle = (some["a"].astype(int) % self.ring.around + some["b"] % self.ring.around) % self.ring.around * 180 // self.ring.around
        scan["bins"] += np.bincount(rows * 180 + angle, minlength=self.ring.rings * 180).reshape(self.ring.rings, 180)
        if scan["raw"].count % 4 == 0:
            self._draw(now)

    def _draw(self, now: float, words: str = "") -> None:
        bins, truth = self.scan["bins"], self.scan["truth"]
        some = {k: sum(t[k] for t in truth) for k in truth[0]} if truth else {}
        words = words or f"{self.scan['pairs'] / 1e6:.2f} million pairs, {some.get('delayed', 0) / max(self.scan['pairs'], 1):.0%} by chance"
        picture = np.repeat(np.repeat(pictures.colours(bins, float(np.quantile(bins, 0.999)) or 1.0), 5, 0), 3, 1)
        self.frames += 1
        self.shown["pairs_picture"] = rgb = pictures.sheet([("pairs: rings of crystals down, angle of the line across (0 to 180 degrees)", picture)], 560, words)
        self.events.append((now, "pairs_picture", {"frame": self.frames, "width": rgb.shape[1], "height": rgb.shape[0]}))

    def _finish(self, now: float, complete: bool) -> None:
        if self.block is not None:
            self._send(now)
        while self.jobs:
            self._take(now)
        self._draw(now, "" if complete else "stopped by the controller")
        scan, self.scan = self.scan, None
        scan["raw"].close()
        scan["modules"].close()
        scan["log"].save(scan["folder"])
        subject = petbody.make(self.subject, **dict(self.settings))
        (scan["folder"] / "truth.json").write_text(json.dumps({"kinds": scan["truth"]}) + "\n", encoding="utf-8")
        petfile.write_json(scan["folder"] / "scan.json", {"kind": "PET", "name": self.name, "ring": asdict(self.ring), "subject": {"name": subject.name, "about": subject.phantom.about, "settings": dict(self.settings)},
                                                          "mounted_off_mm": list(self.off), "start_seconds": round(float(scan["start"]), 6), "level": self.level, "place_ct": self.place_ct, "time_factor": self.time_factor, "complete": complete, "blocks": scan["raw"].count, "pairs": scan["pairs"],
                                                          "logic": self.core.kind if self.core else "", "note": pictures.NOTE})
        self.given["scans"] = float(self.scans)
        self.events.append((now, "scan", {"finished": True, "complete": complete, "folder": str(scan["folder"])}))

    # -- the end -------------------------------------------------------------------------------------------------------------------------------------
    def stop(self) -> None:
        if self.scan is not None:                                # the run was ended in the middle of a scan: keep what there is
            self._finish(0.0, False)
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)
            self.pool = None
        if self.core is not None:
            self.core.close()
            self.core = None

    def close(self) -> None:
        """The adapter's word for a plant with pictures; `stop` does the work."""

    def picture(self, port: str) -> np.ndarray | None:
        return self.shown.get(port)

    def depth(self, port: str) -> None:
        return None

    track = shape = depth                                        # what the adapter keeps of a part with pictures; there is none

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.events = self.events, []
        return out


class PetComputer(Engine):
    """The computer of the console: when a scan is finished it makes the image and tells the scan controller. The run waits for it, so it is the same each time."""
    inputs = ("align_x", "align_y", "align_z")
    outputs = ("ready", "failed", "brightest", "scatter")
    units = {**dict.fromkeys(inputs, "mm"), "brightest": "kBq/ml", "scatter": "%"}
    event_inputs = ("scan",)
    event_outputs = text_outputs = ("image", "fused")

    def __init__(self, map: str = "", iterations: int = 4, smooth: float = 5.0, time_of_flight: int = 0, corrected: int = 1, cut: str = "") -> None:
        """``map``: file of the CT map; ``cut``: "x y z", mm, the place that the pictures go through; ``corrected`` 0: the body's own absorption and the scatter stay in the image."""
        self.map, self.corrected = str(map), bool(int(corrected))
        self.more = ["--iterations", str(int(iterations)), "--smooth", str(float(smooth)), *(["--time-of-flight"] if int(time_of_flight) else []), *(["--cut", *(str(float(v)) for v in str(cut).split())] if cut else [])]
        self.given = dict.fromkeys(self.outputs, 0.0)
        self.waiting: list[Path] = []
        self.shown: dict[str, np.ndarray] = {}
        self.events: list[tuple[float, str, Any]] = []
        self.frames = 0

    def receive(self, now: float, port: str, payload: Any) -> None:
        if isinstance(payload, Mapping) and payload.get("finished") and payload.get("complete"):
            self.waiting.append(Path(payload["folder"]))

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        for folder in self.waiting:
            self._make(until, folder, [values[f"align_{a}"] for a in "xyz"])
        self.waiting.clear()
        return self.given

    def _make(self, now: float, folder: Path, align: list[float]) -> None:
        file = Path(self.map)
        if self.map and not file.is_absolute() and self.folder is not None:
            file = Path(self.folder) / file
        process = petfile.start(folder, file if self.map and self.corrected else None, align, self.more)
        try:
            _, said = process.communicate(timeout=1200)
        except BaseException as error:                           # also when the run is ended meanwhile: no process stays behind
            process.kill()
            process.communicate()
            if not isinstance(error, subprocess.TimeoutExpired):
                raise
            said = "it took more than 1200 s"
        failed = process.returncode != 0
        if failed:
            why = ((said or "").strip().splitlines() or ["the process ended"])[-1]
            self._show(now, "fused", pictures.sheet([("no image", np.zeros((160, 480, 3), np.uint8))], 960, why[:150]), folder=str(folder), why=why)
        else:
            from PIL import Image as Picture
            for port, name in (("image", "slices.png"), ("fused", "image.png")):
                self._show(now, port, np.asarray(Picture.open(folder / name).convert("RGB")), folder=str(folder), why="")
            image = petfile.load_image(folder)
            self.given |= {"brightest": float(image.values.max()) / 1000, "scatter": 100 * image.about["scatter_share"]}
        self.given["failed"] = float(failed)
        self.given["ready"] += 1

    def _show(self, now: float, port: str, rgb: np.ndarray, **more: Any) -> None:
        self.frames += 1
        self.shown[port] = rgb
        self.events.append((now, port, {"frame": self.frames, "width": rgb.shape[1], "height": rgb.shape[0], **more}))

    def close(self) -> None:
        """The adapter's word for a plant with pictures; there is nothing to end."""

    def picture(self, port: str) -> np.ndarray | None:
        return self.shown.get(port)

    def depth(self, port: str) -> None:
        return None

    track = shape = depth

    def pop_events(self) -> list[tuple[float, str, Any]]:
        out, self.events = self.events, []
        return out
