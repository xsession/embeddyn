"""The gamma camera of a SPECT gantry as a part of a project: it counts while the firmware holds its gate open.

It gets two versions of the same thing. The **true** pins come from the mechanics (angle, radius of each head, how far a head is off
its place) and make the raw data. The **said** pins come from the firmware (its encoder angle, its radius sensors, the centre of
rotation it measured) and go to the machine log for the reconstruction. Nothing is copied from one to the other.

A view begins when ``gate`` goes up or, with the gate up, when ``view`` changes (a scan in continuous motion); it ends when either
changes again. Gantry and firmware run in real detail for some seconds, a patient lies there for minutes: with ``time_factor`` 100
a gate of 0.2 s counts as 20 s of the scan, for the counts, the dead time and the decay.

What it calculates is in projector.py. It works with whole views, not with single photons: energy spectrum, light and phototube
signals are not in it. The raw data goes to files (scanfile.py) in ``EMBEDDYN_SCANS_DIR``, else ``scans`` of the Lab's data
folder; events tell of each block. When the firmware says the scan is done, the image is made and shown on ``image``.
"""
from __future__ import annotations

import os
import re
import time
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from ..adapters.engine import Engine
from . import phantoms, pictures, scanfile
from .blocks import BlockWriter
from .machinelog import FAULT, LATE, MachineLog
from .projector import Camera, Pose, crystal, expected, measure, weak_tube

HEADS = ("a", "b")
DONE, FAULTED = 6, 7                                              # the firmware's `state`
BEHIND = 2                                                       # in continuous motion a view is ready this many views later


def scans_folder() -> Path:
    named = os.environ.get("EMBEDDYN_SCANS_DIR")
    if named:
        return Path(named)
    from ...services import data_dir
    return data_dir() / "scans"


class _View:
    """What was sampled while the gate was open."""

    def __init__(self, scan: int, number: int, start: float) -> None:
        self.scan, self.number, self.start, self.end = scan, number, start, start
        self.true: list[tuple[float, ...]] = []
        self.said: list[tuple[float, ...]] = []
        self.late = False
        self.more: list[tuple[float, ...]] = []                  # what a camera on a table samples too, see hybrid.py


class GammaCamera(Engine):
    inputs = ("angle", "radius_a", "radius_b", "shift_a", "shift_b", "said_angle", "said_radius_a", "said_radius_b", "said_centre_a", "said_centre_b", "state", "scan", "view", "gate", "fault")
    outputs = ("views", "middle_a", "middle_b", "rate_a", "rate_b", "counts", "images")
    units = {"angle": "rad", "radius_a": "m", "radius_b": "m", "shift_a": "mm", "shift_b": "mm", "said_angle": "rad", "said_radius_a": "m", "said_radius_b": "m",
             "said_centre_a": "mm", "said_centre_b": "mm", "middle_a": "mm", "middle_b": "mm", "rate_a": "1/s", "rate_b": "1/s"}
    event_outputs = ("projections", "image", "blocks")
    text_outputs = ("projections", "image")                # pictures go straight to an instrument, the rest to other parts
    log_class = MachineLog

    def __init__(self, phantom: str = "torso", activity: float = 0.0, time_factor: float = 100.0, seed: int = 1, name: str = "scan", weak_tube_head: int = 0, weak_tube_across: float = 60.0,
                 weak_tube_along: float = 0.0, weak_tube_left: float = 0.5, image: int = 1, iterations: int = 4, smooth: float = 6.0) -> None:
        if not time_factor > 0:
            raise ValueError("time_factor: how many seconds of the scan one simulated second stands for, above 0")
        self.phantom_settings = {"activity": float(activity)} if activity else {}
        self.phantom = phantoms.make(phantom, **self.phantom_settings)
        self.factor, self.seed, self.name = float(time_factor), int(seed), re.sub(r"[^\w-]+", "-", str(name)).strip("-") or "scan"
        self.weak = {"head": int(weak_tube_head), "across": float(weak_tube_across), "along": float(weak_tube_along), "left": float(weak_tube_left)}
        self.wants_image, self.image_settings = bool(int(image)), {"iterations": int(iterations), "smooth": float(smooth)}
        self.camera = Camera()
        self.root: Path | None = None
        self.pool: ThreadPoolExecutor | None = None
        self.open: _View | None = None
        self.scan: dict[str, Any] | None = None                   # the scan that is being written
        self.waiting: list[tuple[_View, list[Future]]] = []
        self.given = dict.fromkeys(self.outputs, 0.0)
        self.events: list[tuple[float, str, Any]] = []
        self.shown: dict[str, np.ndarray] = {}
        self.frames = 0

    # -- the engine ------------------------------------------------------------------------------------------------------------
    def start(self, values: Mapping[str, float]) -> None:
        self.pool = ThreadPoolExecutor(min(4, max(1, (os.cpu_count() or 2) // 3)), thread_name_prefix="gamma-camera")
        self.base = [crystal(self.camera, self.seed * 10 + h) for h in range(2)]
        self.real = [s * weak_tube(self.camera, self.weak["across"], self.weak["along"], self.weak["left"]) if self.weak["head"] == h + 1 else s for h, s in enumerate(self.base)]

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        gate, state = values["gate"] > 0.5, round(values["state"])
        key = (round(values["scan"]), round(values["view"]))
        if self.open is not None and (not gate or key != (self.open.scan, self.open.number)):
            self.open.end = now
            self._close(now, moving=gate)
        if self.scan is not None and (state in (DONE, FAULTED) or key[0] != self.scan["number"]):
            self._finish(until, state == FAULTED)
        if gate and state not in (DONE, FAULTED):
            if self.open is None:
                self.open = _View(*key, now)
            self.open.true.append(tuple(values[k] for k in ("angle", "radius_a", "radius_b", "shift_a", "shift_b")))
            self.open.said.append(tuple(values[k] for k in ("said_angle", "said_radius_a", "said_radius_b", "said_centre_a", "said_centre_b", "fault")))
            self.open.more.append(self._sample(values))
            self.open.end = until
        return self.given

    # -- what a camera with a moving table does in another way (hybrid.py) -----------------------------------------------------------
    def _sample(self, values: Mapping[str, float]) -> tuple[float, ...]:
        return ()

    def _body(self, view: _View) -> phantoms.Phantom:
        """What lies before the heads in this view, in the scanner's frame."""
        return self.phantom

    def _columns(self, view: _View) -> dict[str, float]:
        """More columns of the machine log."""
        return {}

    def _described(self) -> dict[str, Any]:
        return {"name": self.phantom.name, "about": self.phantom.about, "settings": self.phantom_settings}

    def stop(self) -> None:
        if self.scan is not None:                                # the run was ended in the middle of a scan: keep what there is
            if self.open is not None and self.open.true:
                self._close(self.open.end, moving=False, late=True)
            self._finish(self.open.end if self.open else 0.0, True, image=False)
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)
            self.pool = None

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

    # -- a view -------------------------------------------------------------------------------------------------------------------
    def _begin_scan(self, view: _View) -> None:
        if self.root is None:
            wanted = scans_folder() / f"{self.name}-{time.strftime('%Y%m%d-%H%M%S')}"
            self.root = next(p for p in (wanted, *(wanted.with_name(f"{wanted.name}-{n}") for n in range(2, 1000))) if not p.exists())
        folder = self.root / f"scan-{view.scan}"
        flood = BlockWriter(folder, "uniformity")                # the service scan of before the fault: 30 million counts in each head
        rng = np.random.default_rng([self.seed, 555])
        level = 30e6 / (self.camera.along * self.camera.across)
        flood.append(np.stack([rng.poisson(s * level) / level for s in self.base]).astype("<f4"))
        flood.close()
        self.scan = {"number": view.scan, "folder": folder, "raw": BlockWriter(folder, "raw"), "log": self.log_class(), "start": view.start, "counts": 0.0, "last": {}}
        self.given["views"] = 0.0

    def _close(self, now: float, moving: bool, late: bool = False) -> None:
        view, self.open = self.open, None
        if self.scan is None:
            self._begin_scan(view)
        true, body = np.array(view.true), self._body(view)
        view.late, jobs = late, []
        for head in range(2):
            turned = np.ptp(true[:, 0]) * 57.29578
            parts = np.array_split(np.arange(len(true)), 1 if turned < 0.3 else 3)       # a head that moves sees the average
            poses = [Pose(head, float(np.degrees(true[p, 0].mean())), float(true[p, 1 + head].mean() * 1000), -float(true[p, 3 + head].mean())) for p in parts if len(p)]
            jobs.append(self.pool.submit(self._count, view, head, poses, body))
        self.waiting.append((view, jobs))
        while len(self.waiting) > (BEHIND if moving else 0):
            self._take(now)

    def _count(self, view: _View, head: int, poses: list[Pose], body: phantoms.Phantom) -> tuple[np.ndarray, float]:
        both = [expected(body, self.camera, pose) for pose in poses]
        primary, scattered = (sum(b[k] for b in both) / len(both) for k in range(2))
        exposure = (view.end - view.start) * self.factor
        weaker = 0.5 ** (view.start * self.factor / self.camera.half_life)                 # the activity is that of the run's start
        return measure(primary * weaker, scattered * weaker, self.camera, self.real[head], exposure, np.random.default_rng([self.seed, view.scan, view.number, head]))

    def _take(self, now: float) -> None:
        view, jobs = self.waiting.pop(0)
        scan, exposure = self.scan, (view.end - view.start) * self.factor
        true, said = np.array(view.true), np.array(view.said)
        halves = []
        for head, job in enumerate(jobs):
            counts, live = job.result()
            total = float(counts[0].sum())
            row = scan["raw"].append(counts, scan=view.scan, view=view.number, head=head)
            pose = self._columns(view)
            for side, got, sign in (("true", true, -1.0), ("said", said, 1.0)):
                pose |= {f"{side}_angle": np.degrees(got[:, 0].mean()), f"{side}_sweep": np.degrees(got[-1, 0] - got[0, 0]), f"{side}_radius": got[:, 1 + head].mean() * 1000, f"{side}_centre": sign * got[:, 3 + head].mean()}
            scan["log"].add(scan=view.scan, view=view.number, head=head, start=(view.start - scan["start"]) * self.factor, end=(view.end - scan["start"]) * self.factor, exposure=exposure, live=live,
                            counts=total, status=(FAULT if said[:, 5].any() else 0) | (LATE if view.late else 0), **pose)
            scan["counts"] += total
            self.given[f"rate_{HEADS[head]}"] = total / exposure / live if exposure else 0.0
            self.given[f"middle_{HEADS[head]}"] = self._middle(counts[0])
            self.events.append((now, "blocks", {**row, "folder": scan["folder"].name}))
            halves.append(counts[0])
        self.given["counts"], self.given["views"] = scan["counts"], self.given["views"] + 1
        top = max(float(np.quantile(p, 0.999)) for p in halves) or 1.0
        self._show(now, "projections", pictures.sheet([(f"head {n}, view {view.number + 1}, {p.sum() / 1000:.0f} thousand counts", pictures.colours(p[::-1, ::-1], top, "grey")) for n, p in zip("AB", halves)], 640))

    def _middle(self, picture: np.ndarray) -> float:
        """The centre of the counts across the head, within 30 mm of the brightest line: what the detector tells the gantry."""
        line, places = picture.sum(0).astype(float), self.camera.places[1]
        if not line.any():
            return 0.0
        near = np.abs(places - places[int(np.argmax(line))]) <= 30
        return float((line[near] * places[near]).sum() / line[near].sum())

    def _show(self, now: float, port: str, rgb: np.ndarray, **more: Any) -> None:
        self.frames += 1
        self.shown[port] = rgb
        self.events.append((now, port, {"frame": self.frames, "width": rgb.shape[1], "height": rgb.shape[0], **more}))

    # -- the end of a scan ---------------------------------------------------------------------------------------------------------
    def _finish(self, now: float, broken: bool, image: bool = True) -> None:
        while self.waiting:
            self._take(now)
        scan, self.scan = self.scan, None
        scan["raw"].close()
        scan["log"].save(scan["folder"])
        scanfile.write_json(scan["folder"] / "scan.json", scanfile.scan_json(self.camera, name=self.name, number=scan["number"], complete=not broken, views=len(scan["log"]), counts=scan["counts"], seed=self.seed, start_s=scan["start"] * self.factor,
                                                                           time_factor=self.factor, phantom=self._described(), faults={"weak_tube": self.weak} if self.weak["head"] else {},
                                                                           raw_sha256=scan["raw"].sha256))
        self.events.append((now, "blocks", {"finished": scan["folder"].name, "folder": str(scan["folder"]), "complete": not broken, "raw_sha256": scan["raw"].sha256}))
        if image and self.wants_image and len(scan["log"]) >= 8:
            made = scanfile.image_of(scan["folder"], **self.image_settings)
            self.given["images"] += 1
            self._show(now, "image", scanfile.overview(made), folder=str(scan["folder"]))
