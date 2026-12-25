"""Cameras on a mechanism: what each one sees, rendered from the physics model in simulated time.

A mechanism (mechanism.py) lists them beside its links::

    cameras: [{name, kind: color | depth, link, at: [x, y, z], turn: [x, y, z], fov, width, height, rate, range, noise}]

``at`` (mm) is where the lens is, seen from the joint of ``link``. Not turned, a camera looks along x with y up, as everything
here does; ``turn`` (degrees) turns it like a shape. ``fov`` is the height of the picture in degrees, ``rate`` its pictures a
second of simulated time: the same run gives the same pictures, however fast the computer is.

Each camera is two pins of the placed part:

* ``uart:<name>``, the pictures: every one is an event ``{"frame", "width", "height"}``, as a display of an emulated board gives
  them, so that the LCD instrument, a recording and the live stream (gui/pictures.py) take them;
* ``<name>_feed``, the same pictures for the camera interface of an emulated microcontroller: a number that names a file with
  the bytes as the sensor sends them (RGB565, the high byte first). ``peripherals/CameraFeed.cs`` turns it into the file.

A camera of the kind ``depth`` is a time-of-flight camera: every pixel is the distance to what is there, in mm along the way
it looks, up to ``range``, with a scatter of ``noise`` (mm). Its picture is in false colours, near red, far blue, black where nothing is in reach;
:meth:`Eyes.depth` has the numbers, the feed has them as 16 bits, low byte first, and ``<name>_near`` is the nearest.

The pictures are drawn by OpenGL without a window (EGL), in a process of its own (cameradraw.py). Where that is not to be had, or fails, they are traced ray by ray: slower,
without shadows, but the same shapes in the same places.
"""
from __future__ import annotations

import getpass
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import weakref
from pathlib import Path
from typing import Any

import numpy as np

from .gui.builder import BuilderError, _identifier
from .senses import around, cast, reader, scatter

SKY = (0.62, 0.75, 0.90)
GROUND = ((0.50, 0.52, 0.55), (0.42, 0.44, 0.47))
KEPT = 8                                                         # pictures that stay on the disk: the emulator may be a step behind
SLOTS = 4095


# -- the description -----------------------------------------------------------------------------------------------------------
def written_out(doc: dict[str, Any], names: dict[str, float], by: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in doc.get("cameras") or []:
        name = _identifier(row.get("name"), "a camera's name")
        if name in {c["name"] for c in out}:
            raise BuilderError(f"two cameras are called {name}")
        if row.get("link") not in by:
            raise BuilderError(f"the camera {name}: on which link is it?" + (f" There is no {row['link']}" if row.get("link") else ""))

        number, three = reader(row, names, f"the camera {name}")
        kind = str(row.get("kind") or "color")
        if kind not in ("color", "depth"):
            raise BuilderError(f"the camera {name}: does it see colours or depth?")
        size = [int(number(key, usual, 8, most, what)) for key, usual, most, what in (("width", 160, 1280, "the width of the picture"), ("height", 120, 960, "the height of the picture"))]
        if any(v % 4 for v in size):
            raise BuilderError(f"the camera {name}: the size of the picture goes in steps of 4, as in the sensor")
        out.append({"name": name, "kind": kind, "link": row["link"], "at": three("at", "place"), "turn": three("turn", "turned"), "width": size[0], "height": size[1],
                    "fov": number("fov", 42, 5, 150, "how much it sees"), "rate": number("rate", 10, 0.1, 120, "pictures a second"),
                    "range": number("range", 4000, 10, 60000, "reach"), "noise": number("noise", 0, 0, 1000, "scatter")})
    return out


def outputs(plan: dict[str, Any]) -> list[dict[str, str]]:
    return [p for c in plan.get("cameras") or [] for p in ({"name": f"{c['name']}_feed", "unit": ""}, *([{"name": f"{c['name']}_near", "unit": "mm"}] if c["kind"] == "depth" else []))]


def pictures(plan: dict[str, Any]) -> list[str]:
    return [c["name"] for c in plan.get("cameras") or []]


# -- in the MuJoCo model ----------------------------------------------------------------------------------------------------------
def scenery(plan: dict[str, Any]) -> tuple[list[str], list[str]]:
    """What a model needs to be looked at: (before the world, in the world). Nothing for a mechanism without a camera."""
    if not plan.get("cameras"):
        return [], []
    wide, high = (max(c[k] for c in plan["cameras"]) for k in ("width", "height"))
    rgb = lambda c: " ".join(f"{v:g}" for v in c)                   # noqa: E731
    return ([f'<statistic extent="1" center="0 0 0"/><visual><global offwidth="{wide}" offheight="{high}"/><map znear="0.004" zfar="60"/><quality shadowsize="2048"/>'
             '<headlight ambient="0.35 0.35 0.35" diffuse="0.25 0.25 0.25" specular="0 0 0"/></visual>',
             f'<asset><texture type="skybox" builtin="flat" rgb1="{rgb(SKY)}" rgb2="{rgb(SKY)}" width="16" height="96"/>'
             f'<texture name="ground" type="2d" builtin="checker" rgb1="{rgb(GROUND[0])}" rgb2="{rgb(GROUND[1])}" width="256" height="256"/>'
             '<material name="ground" texture="ground" texrepeat="2 2" texuniform="true"/></asset>'],
            ['<light directional="true" pos="0 4 0" dir="-0.35 -1 -0.45" diffuse="0.65 0.65 0.62" specular="0.1 0.1 0.1" castshadow="true"/>'])


def on_link(plan: dict[str, Any], link: str) -> list[str]:
    from .mechanism import rotation
    out = []
    for c in plan.get("cameras") or []:
        if c["link"] == link:
            m = rotation(c["turn"])                              # MuJoCo's cameras look along -z: right is our z, up our y
            axes = " ".join(f"{v:.9g}" for v in (*m[:, 2], *m[:, 1]))
            out.append(f'<camera name="{c["name"]}" pos="{" ".join(f"{v / 1000:.9g}" for v in c["at"])}" xyaxes="{axes}" fovy="{c["fov"]:.9g}"/>')
    return out


# -- drawing --------------------------------------------------------------------------------------------------------------------
_DEVICES = ["", "1", "2"]                                        # MuJoCo's own choice of a graphics card, then the others


class Drawer:
    """The process that draws (cameradraw.py). :meth:`picture` gives None once it cannot: then the pictures are traced."""

    def __init__(self, mujoco: Any, model: Any, rows: list[dict[str, Any]]) -> None:
        self.size = {c["name"]: (n, c["height"], c["width"]) for n, c in enumerate(rows)}
        self.process: subprocess.Popen[bytes] | None = None
        self.folder = tempfile.mkdtemp(prefix="embeddyn-draw-")
        saved = str(Path(self.folder) / "model.mjb")
        self.close = weakref.finalize(self, _end, self.__dict__, self.folder)
        mujoco.mj_saveModel(model, saved)
        command = [sys.executable, str(Path(__file__).with_name("cameradraw.py")), saved, json.dumps([[c["name"], c["width"], c["height"]] for c in rows])]
        for device in list(_DEVICES):
            given = {"MUJOCO_EGL_DEVICE_ID": device} if device else {}
            try:
                self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={**os.environ, **given})
            except OSError:
                break
            if self._read(5, 30) == b"ready":
                _DEVICES.remove(device)                          # the next one starts with what worked
                _DEVICES.insert(0, device)
                return
            _stop(self.process)
            self.process = None
            if os.environ.get("MUJOCO_EGL_DEVICE_ID"):           # the user has chosen
                break

    def _read(self, size: int, seconds: float) -> bytes:
        """What the process says; it is ended when it takes too long, a driver may also hang."""
        process = self.process
        late = threading.Timer(seconds, process.kill)
        late.daemon = True
        late.start()
        try:
            return process.stdout.read(size)
        finally:
            late.cancel()

    def picture(self, name: str, data: Any) -> np.ndarray | None:
        if self.process is None:
            return None
        n, height, width = self.size[name]
        try:
            self.process.stdin.write(bytes([n]) + np.asarray(data.qpos, "<f8").tobytes())
            self.process.stdin.flush()
            got = self._read(height * width * 3, 15)
        except (OSError, ValueError):
            got = b""
        if len(got) != height * width * 3:
            _stop(self.process)
            self.process = None
            return None
        return np.frombuffer(got, np.uint8).reshape(height, width, 3)


def _stop(process: Any) -> None:
    if process is None:
        return
    process.kill()
    process.wait()
    for pipe in (process.stdin, process.stdout):
        try:
            pipe.close()
        except OSError:
            pass


def _end(drawer: dict[str, Any], folder: str) -> None:
    _stop(drawer.get("process"))
    drawer["process"] = None
    shutil.rmtree(folder, ignore_errors=True)


def before_mujoco() -> None:
    """MuJoCo chooses its way to OpenGL when it is loaded: on Linux the one that needs no screen."""
    if os.name == "posix" and os.uname().sysname == "Linux":
        os.environ.setdefault("MUJOCO_GL", "egl")


def _rays(model: Any, data: Any, camera: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(where the lens is, a ray for each pixel, how much of its length goes along the way the camera looks)."""
    w, h, ident = camera["width"], camera["height"], model.camera(camera["name"]).id
    tall = math.tan(math.radians(camera["fov"]) / 2)
    x, y = np.meshgrid((np.arange(w) + 0.5 - w / 2) / (h / 2) * tall, (h / 2 - np.arange(h) - 0.5) / (h / 2) * tall)
    rays = np.stack([x, y, -np.ones_like(x)], -1).reshape(-1, 3)
    rays = rays / np.linalg.norm(rays, axis=1, keepdims=True)
    return data.cam_xpos[ident].copy(), rays @ data.cam_xmat[ident].reshape(3, 3).T, -rays[:, 2]


def _case(mujoco: Any, model: Any, camera: dict[str, Any]) -> np.ndarray:
    """The shapes its lens is in, its own case: it sees through them, as in the drawn picture."""
    if "case" not in camera:
        ident = model.camera(camera["name"]).id
        camera["case"] = around(mujoco, model, int(model.cam_bodyid[ident]), model.cam_pos[ident])
    return camera["case"]


def depths(mujoco: Any, model: Any, data: Any, camera: dict[str, Any], chance: Any = None) -> np.ndarray:
    """The distances of a time-of-flight camera, mm; 0 where nothing is in reach."""
    eye, rays, along = _rays(model, data, camera)
    hit, far, _ = cast(mujoco, model, data, eye, rays, camera["range"] / 1000 / float(along.min()), _case(mujoco, model, camera))
    mm = far * along * 1000 + (chance.normal(0, camera["noise"], len(far)) if chance is not None and camera["noise"] else 0)
    return np.where((hit >= 0) & (mm <= camera["range"]), np.clip(mm, 1, 65535), 0).astype(np.uint16).reshape(camera["height"], camera["width"])


def colored(mm: np.ndarray, reach: float) -> np.ndarray:
    """Depth in false colours: near red, far blue, black where there is nothing."""
    x = np.clip(mm / reach, 0, 1)[..., None]
    stops = np.array([[0.85, 0.05, 0.10], [1.0, 0.60, 0.05], [0.95, 0.95, 0.20], [0.20, 0.80, 0.45], [0.10, 0.45, 0.90], [0.15, 0.10, 0.45]])
    place = x[..., 0] * (len(stops) - 1)
    k = np.minimum(place.astype(int), len(stops) - 2)
    rgb = stops[k] + (stops[k + 1] - stops[k]) * (place - k)[..., None]
    return (np.where(mm[..., None] > 0, rgb, 0) * 255).astype(np.uint8)


def traced(mujoco: Any, model: Any, data: Any, camera: dict[str, Any]) -> np.ndarray:
    """The picture ray by ray, for a computer without OpenGL."""
    w, h = camera["width"], camera["height"]
    eye, rays, _ = _rays(model, data, camera)
    hit, far, facing = cast(mujoco, model, data, eye, rays, 60.0, _case(mujoco, model, camera))
    light = np.clip(0.55 + 0.45 * (facing @ np.array([0.30, 0.86, 0.39])), 0.3, 1.0) if facing.any() else np.full(w * h, 0.85)
    colors = np.where((hit >= 0)[:, None], model.geom_rgba[np.maximum(hit, 0), :3], np.array(SKY))
    floor = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_GEOM, "floor")
    ground = hit == floor if floor >= 0 else np.zeros(w * h, bool)
    if ground.any():
        place = eye + rays[ground] * far[ground, None]
        colors[ground] = np.array(GROUND)[(np.floor(place[:, 0] * 4) + np.floor(place[:, 2] * 4)).astype(int) % 2]
    colors = np.where((hit >= 0)[:, None], colors * light[:, None], colors)
    return (np.clip(colors, 0, 1) * 255).astype(np.uint8).reshape(h, w, 3)


def raw565(rgb: np.ndarray) -> bytes:
    """As the sensor sends them: RGB565, the byte with the red first."""
    v = (rgb[..., 0].astype(np.uint16) >> 3 << 11) | (rgb[..., 1].astype(np.uint16) >> 2 << 5) | (rgb[..., 2].astype(np.uint16) >> 3)
    return v.astype(">u2").tobytes()


# -- the way to the emulator --------------------------------------------------------------------------------------------------------
def shared_folder() -> Path:
    """Where the feeds are; ``peripherals/CameraFeed.cs`` works out the same place."""
    given = os.environ.get("EMBEDDYN_CAMERAS")
    return Path(given) if given else Path(tempfile.gettempdir()) / f"embeddyn-cameras-{getpass.getuser()}"


def _alive(pid: int) -> bool:
    if os.name != "posix":
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


class Feed:
    """A folder of its own with the newest pictures; the number on the pin is its number and the picture's."""

    def __init__(self) -> None:
        base = shared_folder()
        base.mkdir(parents=True, exist_ok=True)
        for slot in range(1, SLOTS + 1):
            folder = base / f"{slot:04d}"
            try:
                folder.mkdir()
            except FileExistsError:
                try:                                             # one that a crashed run has left behind
                    owner = int((folder / "owner").read_text())
                except (OSError, ValueError):
                    continue
                if _alive(owner):
                    continue
                shutil.rmtree(folder, ignore_errors=True)
                try:
                    folder.mkdir()
                except OSError:
                    continue
            (folder / "owner").write_text(str(os.getpid()))
            self.slot, self.folder = slot, folder
            break
        else:
            raise OSError(f"{base}: every place for a camera is taken")
        self.close = weakref.finalize(self, shutil.rmtree, str(folder), True)

    def put(self, number: int, data: bytes) -> float:
        temporary = self.folder / "next"
        temporary.write_bytes(data)
        os.replace(temporary, self.folder / f"{number % KEPT}.raw")
        return float(self.slot << 20 | number & 0xFFFFF)


class Eyes:
    """The cameras of a running mechanism."""

    def __init__(self, plan: dict[str, Any], mujoco: Any, model: Any, feed: bool = True) -> None:
        self.mujoco, self.model = mujoco, model
        self.rows = [{**c, "taken": 0, "rgb": None, "pin": 0.0, "feed": Feed() if feed else None, "mm": None, "near": 0.0, "chance": scatter(c["name"])} for c in plan.get("cameras") or []]
        self.events: list[tuple[float, str, dict[str, Any]]] = []
        self.drawer: Drawer | None = None

    def look(self, t: float, data: Any) -> None:
        """Takes the pictures that are due. ``data`` is the state at ``t``."""
        for c in self.rows:
            if t + 1e-9 < (c["taken"] - 1) / c["rate"]:          # the run was set back in time
                c["taken"] = 0
            if t + 1e-9 < c["taken"] / c["rate"]:
                continue
            c["taken"] = math.floor(t * c["rate"] + 1e-6) + 1    # a coarse step skips pictures, it does not pile them up
            c["frame"] = c.get("frame", 0) + 1
            c["rgb"] = self.draw(c, data)
            more = {}
            if c["kind"] == "depth":
                more = {"kind": "depth", "range": c["range"], "near": c["near"]}
            if c["feed"] is not None:
                c["pin"] = c["feed"].put(c["frame"], raw565(c["rgb"]) if c["kind"] == "color" else c["mm"].astype("<u2").tobytes())
            self.events.append((t, c["name"], {"frame": c["frame"], "width": c["width"], "height": c["height"], "camera": c["name"], **more}))

    def draw(self, c: dict[str, Any], data: Any) -> np.ndarray:
        if c["kind"] == "depth":
            c["mm"] = depths(self.mujoco, self.model, data, c, c["chance"])
            c["near"] = float(c["mm"][c["mm"] > 0].min()) if c["mm"].any() else c["range"]
            return colored(c["mm"], c["range"])
        if self.drawer is None:
            self.drawer = Drawer(self.mujoco, self.model, [row for row in self.rows if row["kind"] == "color"])
        rgb = self.drawer.picture(c["name"], data)
        return traced(self.mujoco, self.model, data, c) if rgb is None else rgb

    def pins(self) -> dict[str, float]:
        return {**{f"{c['name']}_feed": c["pin"] for c in self.rows}, **{f"{c['name']}_near": c["near"] for c in self.rows if c["kind"] == "depth"}}

    def pop(self) -> list[tuple[float, str, dict[str, Any]]]:
        events, self.events = self.events, []
        return events

    def picture(self, name: str) -> np.ndarray | None:
        return next((c["rgb"] for c in self.rows if c["name"] == name), None)

    def depth(self, name: str) -> np.ndarray | None:
        """The latest distances of a time-of-flight camera, mm (rows, columns)."""
        return next((c["mm"] for c in self.rows if c["name"] == name), None)

    def close(self) -> None:
        for c in self.rows:
            if c["feed"] is not None:
                c["feed"].close()
        if self.drawer is not None:
            self.drawer.close()
