"""The pictures of a run: the cameras of its machines (cameras.py) and the displays of its boards, recorded to a file and streamed.

Both go by events ``{"frame", "width", "height"}`` on a signal and :meth:`RunSession.display_png`. A recording is made as the run
goes, one picture of the film for each picture of the camera, so it lasts as long as the simulated time however fast the run was. It is an MP4
(H.264, by ffmpeg) or, without ffmpeg, an AVI (Motion JPEG, by OpenCV), in ``recordings`` of the Studio's data folder.

The stream is Motion JPEG over HTTP, ``/api/camera.mjpg?signal=<signal>``: a browser, VLC, ffmpeg and OpenCV's VideoCapture play it. It
goes on over the end of a run into the next one.
"""
from __future__ import annotations

import io
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Iterator

BOUNDARY = "embeddynframe"


def folder() -> Path:
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "recordings"


def _rgb(png: bytes) -> Any:
    from PIL import Image
    return Image.open(io.BytesIO(png)).convert("RGB")


class Film:
    """A file that pictures are added to; all of the size of the first."""

    def __init__(self, path: Path, rate: float) -> None:
        self.base, self.rate, self.size = path, rate, None
        self.path = path
        self.frames = 0
        self._ffmpeg: subprocess.Popen | None = None
        self._writer: Any = None

    def _open(self, size: tuple[int, int]) -> None:
        self.size = size
        self.base.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            self.path = self.base.with_suffix(".mp4")
            self._ffmpeg = subprocess.Popen(
                [ffmpeg, "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}", "-r", f"{self.rate:g}", "-i", "-",
                 "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(self.path)],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            return
        import cv2
        self.path = self.base.with_suffix(".avi")
        self._writer = cv2.VideoWriter(str(self.path), cv2.VideoWriter_fourcc(*"MJPG"), self.rate, size)
        if not self._writer.isOpened():
            raise OSError("this computer can write no video: install ffmpeg")

    def add(self, png: bytes) -> None:
        image = _rgb(png)
        if self.size is None:
            self._open(image.size)
        if image.size != self.size:
            image = image.resize(self.size)
        if self._ffmpeg is not None:
            try:
                self._ffmpeg.stdin.write(image.tobytes())
            except BrokenPipeError:
                raise OSError(f"ffmpeg: {self._ffmpeg.stderr.read().decode(errors='replace').strip()[-300:] or 'it ended'}") from None
        else:
            import cv2
            import numpy as np
            self._writer.write(cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGR))
        self.frames += 1

    def close(self) -> None:
        if self._ffmpeg is not None:
            _, said = self._ffmpeg.communicate(timeout=60)
            if self._ffmpeg.returncode:
                raise OSError(f"ffmpeg: {said.decode(errors='replace').strip()[-300:]}")
        elif self._writer is not None:
            self._writer.release()


class Pictures:
    """The recordings of one run. ``png(signal)`` is the latest picture."""

    def __init__(self, png: Callable[[str], bytes | None], log: list[str]) -> None:
        self.png, self.log = png, log
        self.films: dict[str, Film] = {}
        self.wanted: dict[str, float] = {}                       # signal -> pictures a second, before its first picture
        self.done: list[dict[str, Any]] = []
        self._times: dict[str, float] = {}
        self._first: dict[str, bytes | None] = {}

    def record(self, signal: str, rate: float = 0) -> None:
        if signal not in self.films:
            self.wanted[signal] = float(rate or 0)

    def finish(self, signal: str) -> dict[str, Any] | None:
        self.wanted.pop(signal, None)
        self._times.pop(signal, None)
        film = self.films.pop(signal, None)
        if film is None:
            return None
        film.close()
        made = {"signal": signal, "file": str(film.path), "name": film.path.name, "pictures": film.frames, "seconds": round(film.frames / film.rate, 3)}
        self.done.append(made)
        self.log.append(f"recorded {signal}: {film.frames} pictures in {film.path}")
        return made

    def step(self, events: list[dict[str, Any]]) -> None:
        """In the run's thread, after each step."""
        if not self.wanted and not self.films:
            return
        for event in events:
            signal, payload = event.get("topic"), event.get("payload")
            if not isinstance(payload, dict) or "frame" not in payload or "width" not in payload or (signal not in self.wanted and signal not in self.films):
                continue
            t = float(event.get("time_seconds") or 0)
            try:
                if signal in self.wanted:
                    rate, before = self.wanted[signal], self._times.get(signal)
                    if not rate:                                 # as often as they come: known with the second picture
                        if before is None:
                            self._times[signal] = t
                            self._first[signal] = self.png(signal)
                            continue
                        rate = min(120.0, max(0.5, round(1 / max(t - before, 1e-6), 2)))
                    self.wanted.pop(signal, None)
                    name = f"{re.sub(r'[^A-Za-z0-9_-]+', '_', str(signal))}-{time.strftime('%Y%m%d-%H%M%S')}"
                    film = self.films[signal] = Film(folder() / name, rate)
                    first = self._first.pop(signal, None)
                    if first:
                        film.add(first)
                picture = self.png(signal)
                if picture:
                    self.films[signal].add(picture)
            except (OSError, LookupError) as error:
                self.films.pop(signal, None)
                self.wanted.pop(signal, None)
                self.log.append(f"{signal} is not recorded: {error}")

    def close(self) -> None:
        for signal in [*self.films, *self.wanted]:
            try:
                self.finish(signal)
            except (OSError, subprocess.SubprocessError) as error:
                self.log.append(f"recording {signal}: {error}")

    def told(self) -> dict[str, Any]:
        return {"recording": [*self.films, *self.wanted], "recordings": list(self.done)}


def recorded(name: str) -> Path:
    """A recording by its file name, never anything outside the folder."""
    path = folder() / Path(name).name
    if path.suffix not in (".mp4", ".avi") or not path.is_file():
        raise LookupError(f"there is no recording {name}")
    return path


def jpeg(png: bytes, scale: int = 1) -> bytes:
    from PIL import Image
    image, out = _rgb(png), io.BytesIO()
    if scale > 1:
        image = image.resize((image.width * scale, image.height * scale), Image.NEAREST)
    image.save(out, "JPEG", quality=90)
    return out.getvalue()


def stream(latest: Callable[[], Any], signal: str, scale: int = 1) -> Iterator[bytes]:
    """The parts of a Motion JPEG stream, for ever: ``latest()`` is the newest run, or None. Every five seconds without a new
    picture the last one is sent again, so that a player that has gone away is noticed."""
    shown, last, sent = None, b"", time.monotonic()
    while True:
        run = latest()
        png = None
        if run is not None:
            try:
                png = run.display_png(signal)
            except LookupError:
                png = None
        key = (getattr(run, "id", None), hash(png)) if png else shown
        if key != shown or (last and time.monotonic() - sent > 5):
            if key != shown:
                last, shown = jpeg(png, scale), key
            sent = time.monotonic()
            yield b"--" + BOUNDARY.encode() + b"\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(last)).encode() + b"\r\n\r\n" + last + b"\r\n"
        elif not last and time.monotonic() - sent > 600:
            return                                               # nobody runs anything: the player may have gone long ago
        else:
            time.sleep(0.02)
