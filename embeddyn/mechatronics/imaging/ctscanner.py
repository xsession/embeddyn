"""The turning part of a CT as a part of a project: rotor, encoder, the FPGA's logic, high voltage, tube, detector, raw data, image.

As with the gamma camera there are two versions of everything. The **true** rotor angle, table place, voltage and current make the raw
data. What the machine **says** goes to the log for the reconstruction: the angle is only the number of the view that the FPGA counted, the
table's place is what its controller reports, voltage and current are what the generator's meters show. The table comes in late
by one step of the run (1 ms), as over a bus.

Within a step the FPGA runs with its own 4 MHz clock and the voltage in pieces of 50 us, so an exposure begins and ends to
the microsecond although the controllers' lines change once a millisecond. The rays are calculated in processes beside the run
and are written in the order of the views: the same run gives the same files.
"""
from __future__ import annotations

import math
import re
import time
from concurrent.futures import Future, ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, Mapping

import numpy as np

from ..adapters.engine import Engine
from . import ctbody, ctfile, pictures, workers as processes
from .blocks import BlockWriter
from .ctcore import ALL, PARTLY, TRIPS, Settings, open_core
from .ctdetector import Ct, Detector, Pose, pack
from .ctimage import service
from .cttube import Tube
from .gammacamera import scans_folder

INERTIA, DRAG, TORQUE, BRAKE = 570.0, 13.6, 480.0, 300.0         # kg m2, N m
PIECE = 50e-6                                                    # s
BATCH, BEHIND = 12, 8                                            # views in a job; jobs that may be on their way
RISING = ("arc", "lose")


def _work(body: ctbody.Body, ct: Ct, poses: list[Pose], fine: tuple[int, int, int]) -> list[tuple[np.ndarray, np.ndarray]]:
    global _detector
    try:
        detector = _detector
    except NameError:
        detector = _detector = Detector(ct)
    return [detector.signal(body, pose, fine) for pose in poses]


class Rotor:
    def __init__(self, speed: float = 0.0, angle: float = 0.02) -> None:
        self.turns, self.speed = angle, speed                    # turns, turns/s

    def step(self, dt: float, torque: float, braked: bool) -> float:
        torque = min(max(torque, -TORQUE), TORQUE)
        against = DRAG + (BRAKE if braked else 0.0)
        rate = self.speed * 2 * math.pi
        push = (0.0 if braked else torque) - math.copysign(against, rate) if rate else math.copysign(max(abs(torque) - against, 0.0), torque)
        after = rate + push / INERTIA * dt
        if rate and after * rate < 0 and abs(torque) <= against:
            after = 0.0                                          # it stands
        self.turns += (rate + after) / 2 * dt / (2 * math.pi)
        self.speed = after / (2 * math.pi)
        return self.turns


class CtGantry(Engine):
    inputs = ("torque", "chain", "anode_on", "kv_ref", "heating", "generator_ready", "arm", "start", "reset", "table_ok", "views", "longest", "speed_set", "guards",
              "top", "height", "sag", "said_travel", "arc", "lose", "kv_error", "channel_fault")
    outputs = ("angle", "speed", "homed", "locked", "speed_ok", "xray", "done", "taken", "trip", "kv", "ma", "anode", "heat", "images")
    units = {"torque": "N*m", "kv_ref": "kV", "heating": "A", "longest": "s", "speed_set": "Hz", "top": "mm", "height": "mm", "sag": "mm", "said_travel": "mm", "kv_error": "%",
             "angle": "rad", "speed": "Hz", "kv": "kV", "ma": "mA", "anode": "Hz", "heat": "%"}
    event_outputs = ("projections", "image", "blocks")
    text_outputs = ("projections", "image")                # pictures go straight to an instrument, the rest to other parts

    def __init__(self, body: str = "chest", zero: float = 760.0, level: float = 800.0, speed: float = 0.0, heat: float = 5.0, hdl: str = "", model: str = "auto", seed: int = 1, name: str = "ct",
                 rows: int = 16, fine: str = "1 1 1", wobble: float = 0.0, bad_channel: int = 520, bad_left: float = 0.95, lost_counts: int = 324, image: int = 1, kernel: str = "standard", size: float = 360.0,
                 pixels: int = 320, thick: float = 2.0, bad: str = "", bridged: int = 1, workers: int = -1, record: int = 1, tube: float = 1.0, modules: str = "") -> None:
        """``zero``: travel of the table at which the body's middle (x 0) is in the scan plane; ``level``: height of the table at which it lies on
        the axis; ``speed``: turns/s of the rotor at the beginning; ``hdl``: folder of the FPGA's sources; ``wobble``: mm of the focus, twice a turn (once would only move the picture);
        ``bad_channel``, ``bad_left``: what `channel_fault` does; ``lost_counts``: what `lose` takes from the encoder;
        ``record`` 0: only the machine, no raw data; ``tube``: photons, against those chosen in xray.py; ``modules``: a detector built of real modules (detectors.py),
        such as "x-tile-hs 30x1": 30 across and 1 along the table; the rest is for the image."""
        self.body, self.zero, self.level = ctbody.make(body), float(zero), float(level)
        self.rotor, self.tube, self.ct = Rotor(float(speed)), Tube(float(heat) / 100), Ct(rows=int(rows), tube=float(tube))
        if str(modules).strip():
            self.ct = replace(self._of_modules(str(modules)), tube=float(tube))
        self.hdl, self.model, self.seed = str(hdl), str(model), int(seed)
        self.name = re.sub(r"[^\w-]+", "-", str(name)).strip("-") or "ct"
        self.fine = tuple(int(v) for v in str(fine).split())
        if len(self.fine) != 3 or min(self.fine) < 1:
            raise ValueError("fine: three numbers, rays over the focal spot, a cell and the turn in a view, such as '1 1 1'")
        self.wobble, self.bad_channel, self.bad_left, self.lost_counts = float(wobble), int(bad_channel), float(bad_left), int(lost_counts)
        self.wants_image, self.record = bool(int(image)), bool(int(record))
        self.image_settings = {"kernel": str(kernel), "size": float(size), "pixels": int(pixels), "thick": float(thick), "bad": str(bad), "bridged": bool(int(bridged))}
        self.workers = int(workers) if int(workers) >= 0 else processes.spare(0.4)
        self.settings = Settings(link_ok=1)
        self.core: Any = None
        self.pool: ProcessPoolExecutor | None = None
        self.root: Path | None = None
        self.scan: dict[str, Any] | None = None
        self.scans, self.frames, self.epoch = 0, 0, 0.0
        self.trace: list[tuple[float, ...]] = []                 # time, turns, travel, said travel, lift, mA s so far, kV mA s so far
        self.mas = self.kvmas = 0.0
        self.before: dict[str, float] = {}
        self.given = dict.fromkeys(self.outputs, 0.0)
        self.events: list[tuple[float, str, Any]] = []
        self.shown: dict[str, np.ndarray] = {}

    @staticmethod
    def _of_modules(text: str) -> Ct:
        from . import detectors
        found = re.fullmatch(r"\s*([\w-]+)\s+(\d+)(?:\s*x\s*(\d+))?\s*", text)
        if not found:
            raise ValueError("modules: a name and how many across and along, such as 'x-tile-hs 30x1'")
        design = {**detectors.START, "module": found[1], "across": int(found[2]), "along": int(found[3] or 1)}
        return detectors.build(design).ct()

    # -- the engine ------------------------------------------------------------------------------------------------------------
    def start(self, values: Mapping[str, float]) -> None:
        folder = Path(self.hdl) if self.hdl else None
        if folder is not None and not folder.is_absolute() and self.folder is not None:
            folder = Path(self.folder) / folder
        self.core = open_core(folder, self.model)
        self.detector = Detector(self.ct, self.seed)
        self.before = dict(values)
        self.given["speed"] = self.rotor.speed

    def step(self, now: float, until: float, values: Mapping[str, float]) -> Mapping[str, float]:
        dt, s, before = until - now, self.settings, self.before
        rise = {name: values[name] > 0.5 >= before[name] for name in RISING}
        speeds = {name: (values[name] - before[name]) / dt for name in ("top", "said_travel", "height", "sag")}
        self.before = dict(values)
        chain = values["chain"] > 0.5
        for name in ("arm", "start", "reset", "table_ok", "generator_ready"):
            setattr(s, name, int(values[name] > 0.5))
        s.chain, s.views, s.guards = int(chain), int(values["views"]), int(values["guards"]) & ALL
        s.longest = min(round(max(values["longest"], 0.0) * 4e6), 0xFFFFFFFF)
        s.turns(max(values["speed_set"], 0.0))
        if rise["arc"] and self.given["xray"]:
            self.tube.arc()
        busy = self.given["xray"] or self.tube.kv > 0.5 or (s.arm and s.start and not self.given["done"])
        count = max(1, round(dt / PIECE)) if busy else 1
        piece, lose, heads = dt / count, self.lost_counts if rise["lose"] else 0, []
        aim = values["kv_ref"] * (1 + values["kv_error"] / 100)
        for n in range(count):
            begin, at = self.rotor.turns, now + n * piece
            end = self.rotor.step(piece, values["torque"], not chain)
            s.kv_ok = int(self.tube.kv >= 0.75 * aim)
            state = self.core.run(begin, end, piece, s, lose if n == 0 else 0)
            on = bool(state.xray)
            amount, kv = self.tube.step(piece, on, aim, values["heating"], values["anode_on"] > 0.5)
            self.mas += amount
            self.kvmas += amount * kv
            if on or heads or self.scan is not None or busy:
                away = at + piece - now
                travel, said, height, sag = (values[k] + speeds[k] * away for k in ("top", "said_travel", "height", "sag"))
                self.trace.append((at + piece, end, travel, said, height - sag - self.level, self.mas, self.kvmas))
            heads += [(at + h.at, h) for h in state.heads]
        out = self.given
        for name in ("homed", "locked", "speed_ok", "xray", "done", "taken", "trip"):
            out[name] = float(getattr(state, name))
        out["angle"] = self.rotor.turns % 1.0 * 2 * math.pi
        out["speed"] = state.speed / 2 ** 38 * 4e6 / self.ct.views if state.homed else self.rotor.speed       # before the index: from the time between counts
        meter = 1 + values["kv_error"] / 100                     # the divider reads wrong, so the regulator does not see the error
        out["kv"], out["ma"], out["anode"], out["heat"] = self.tube.kv / meter, self.tube.ma, self.tube.anode, self.tube.heat * 100
        for ended, head in heads if self.record else ():
            self._view(ended, head, values, until)
        if self.scan is not None and not state.xray and not heads:
            self._finish(until, not state.done, state.trip)
        if len(self.trace) > 400:
            del self.trace[:200]
        return out

    def stop(self) -> None:
        if self.scan is not None:                                # the run was ended in the middle of a scan: keep what there is
            self._finish(self.trace[-1][0] if self.trace else 0.0, True, 0, image=False)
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

    # -- a view -------------------------------------------------------------------------------------------------------------------
    def _begin(self, start: float, values: Mapping[str, float]) -> None:
        if self.root is None:
            wanted = scans_folder() / f"{self.name}-{time.strftime('%Y%m%d-%H%M%S')}"
            self.root = next(p for p in (wanted, *(wanted.with_name(f"{wanted.name}-{n}") for n in range(2, 1000))) if not p.exists())
        self.scans += 1
        folder, kv = self.root / f"scan-{self.scans}", float(round(values["kv_ref"]))
        table = service(self.ct, self.detector, kv, self.seed)
        raw = BlockWriter(folder, "raw")
        ctfile.save_table(folder, table)
        self.detector.glowing = None
        if self.workers and self.pool is None:
            self.pool = processes.pool(self.workers)
        self.scan = {"number": self.scans, "folder": folder, "kv": kv, "raw": raw, "log": ctfile.ViewLog(), "start": start, "poses": [], "jobs": [], "rng": np.random.default_rng([self.seed, self.scans]), "lines": [], "dark": table.dark, "air": table.air}

    def _view(self, ended: float, head: Any, values: Mapping[str, float], now: float) -> None:
        columns = np.array(self.trace).T
        begin = max(head.time, float(columns[0][0]))             # the core's clock began with the run
        middle = (begin + ended) / 2
        if self.scan is None:
            self._begin(begin, values)
        at = lambda column, when: float(np.interp(when, columns[0], columns[column]))        # noqa: E731
        turns, mas = at(1, middle), max(at(5, ended) - at(5, begin), 0.0)
        kv = (at(6, ended) - at(6, begin)) / mas if mas > 1e-9 else 0.0
        scan, angle = self.scan, turns % 1.0 * 360
        lift, side = at(4, middle), self.wobble * math.sin(math.radians(2 * angle))
        pose = Pose(angle, self.zero - at(2, middle), kv or 1.0, mas if kv > 20 else 0.0, ended - begin, (at(1, ended) - at(1, begin)) * 360, side, self.tube.shift, lift)
        reference = self.detector.reference(pose, scan["rng"])
        meter = 1 + values["kv_error"] / 100
        scan["log"].add(scan=scan["number"], number=head.number, view=head.view, time=begin - scan["start"], marks=head.marks, reference=reference, true_angle=angle, said_angle=(head.view + 0.5) * 360 / self.ct.views,
                        true_travel=pose.travel, said_travel=self.zero - at(3, middle), true_kv=kv, said_kv=kv / meter, true_mas=mas, said_mas=mas, true_side=side, said_side=0.0, true_lift=lift, said_lift=0.0)
        scan["poses"].append((pose, values["channel_fault"] > 0.5))
        if len(scan["poses"]) == BATCH:
            self._send(now)

    def _send(self, now: float) -> None:
        scan = self.scan
        poses, scan["poses"] = scan["poses"], []
        given = [p for p, _ in poses]
        job: Any = self.pool.submit(_work, self.body, self.ct, given, self.fine) if self.pool else _work(self.body, self.ct, given, self.fine)
        scan["jobs"].append((poses, job))
        while len(scan["jobs"]) > BEHIND:                        # always the same number: what a run shows does not hang on the computer's speed
            self._take(now)

    def _take(self, now: float) -> None:
        scan = self.scan
        poses, job = scan["jobs"].pop(0)
        got = job.result() if isinstance(job, Future) else job
        counts = [self.detector.count(mean, variance, pose.seconds, scan["rng"], {self.bad_channel: self.bad_left} if fault else None) for (mean, variance), (pose, fault) in zip(got, poses)]
        first = scan["raw"].count * BATCH
        row = scan["raw"].append(pack(np.stack(counts)), scan=scan["number"], first=first, views=len(poses))
        row_ = self.ct.rows // 2
        for line, (pose, _) in zip(counts, poses):
            air = scan["air"][row_] * max(self.detector.reference(pose, None), 1e3)
            scan["lines"].append(np.clip(-np.log(np.maximum((line[row_] - scan["dark"][row_]) / air, 1e-5)), 0, 12)[::2])
        self.events.append((now, "blocks", {**row, "folder": scan["folder"].name}))
        if scan["raw"].count % 20 == 0:
            self._sinogram(now)

    def _sinogram(self, now: float, words: str = "") -> None:
        lines = np.array(self.scan["lines"])
        shown = lines[-self.ct.views:]                           # the last turn
        grey = np.repeat(np.round(255 * np.clip(shown / 8, 0, 1)).astype(np.uint8)[..., None], 3, -1)
        self._show(now, "projections", pictures.sheet([(f"last turn of the middle row: views down, channels across; {len(lines)} views, {self.scan['kv']:.0f} kV", grey)], 480, words or "bright: much of the beam is taken away"))

    def _show(self, now: float, port: str, rgb: np.ndarray, **more: Any) -> None:
        self.frames += 1
        self.shown[port] = rgb
        self.events.append((now, port, {"frame": self.frames, "width": rgb.shape[1], "height": rgb.shape[0], **more}))

    # -- the end of a scan ---------------------------------------------------------------------------------------------------------
    def _finish(self, now: float, broken: bool, trip: int, image: bool = True) -> None:
        scan = self.scan
        if scan["poses"]:
            self._send(now)
        while scan["jobs"]:
            self._take(now)
        why = [name for n, name in enumerate(TRIPS) if int(trip) >> n & 1]
        self._sinogram(now, f"stopped: {', '.join(why) or 'by the controller'}" if broken else "")
        self.scan = None
        scan["raw"].close()
        scan["log"].save(scan["folder"])
        rows, folder = scan["log"].rows, scan["folder"]
        whole = int((rows["marks"].astype(int) & PARTLY == 0).sum())
        ctfile.write_json(folder / "scan.json", ctfile.scan_json(self.ct, name=self.name, number=scan["number"], complete=not broken, stopped_by=why, start_seconds=round(float(scan["start"]), 6), views=len(rows), whole_views=whole, kv=scan["kv"], mas=round(float(rows["said_mas"].sum()), 3),
                                                             seconds=round(float(rows["time"][-1] - rows["time"][0]), 6), arcs=self.tube.arcs, seed=self.seed, logic=self.core.kind, body={"name": self.body.name, "about": self.body.about}, raw_sha256=scan["raw"].sha256))
        self.events.append((now, "blocks", {"finished": folder.name, "folder": str(folder), "complete": not broken, "raw_sha256": scan["raw"].sha256}))
        if image and self.wants_image and whole > self.ct.views // 2 + 175:
            made = ctfile.image_of(folder, **self.image_settings)
            self.given["images"] += 1
            self._show(now, "image", ctfile.overview(made), folder=str(folder))
