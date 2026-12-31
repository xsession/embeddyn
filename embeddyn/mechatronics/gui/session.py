"""A co-simulation run driven from the Lab: background thread, pause/stop, live controls."""
from __future__ import annotations

import math
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable

from .document import controls, project_from_graph
from .pictures import Pictures


class RunSession:
    """Runs one project in a thread and keeps every row for streaming.

    `rows` holds ``[time, value...]`` in the order of `names` (numeric signals
    only). Readers poll `snapshot(cursor)`; the lock only guards list growth.
    """

    def __init__(self, graph: dict[str, Any], mock: bool = False, realtime: bool = False, speed: float = 1.0,
                 duration: float | None = None, measure: bool | str = False, debug: str = "", debug_model: str = "") -> None:
        self.id = uuid.uuid4().hex[:12]
        self.graph = graph
        self.mock, self.realtime, self.speed = bool(mock), bool(realtime), max(float(speed or 1.0), 1e-3)
        self.duration = duration
        self.measure = measure                         # count what the emulated chips execute (performance.py); "memory": also what they read and write
        self.meters: dict[str, Any] = {}               # instance -> its Meter
        self.debug, self.debug_model = str(debug or ""), str(debug_model or "")      # the part whose FPGA is debugged in this run, and as rtl, netlist or image (fpgadebug.py)
        self.status = "starting"
        self.error: str | None = None
        self.log: list[str] = []
        self.names: list[str] = []
        self.units: dict[str, str] = {}
        self.rows: list[list[float | None]] = []
        self.dict_rows: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []        # UART lines and other adapter events, in order
        self.metrics: dict[str, Any] = {}
        self.wall_seconds = 0.0
        self.forced: dict[str, float] = controls(graph)
        self.injections: dict[str, dict[str, Any]] = {}  # frame sender: id -> {topic, payload, period, ...}
        self._lock = threading.Lock()
        self._resume = threading.Event()
        self._resume.set()
        self._stop = threading.Event()
        self._orchestrator = None
        self.history = None                            # keeps the run when it has ended (runs.py)
        self._sound = None
        self.pictures = Pictures(self.display_png, self.log)
        for node in graph.get("nodes") or []:          # a camera instrument that was told to record before the run
            if (node.get("settings") or {}).get("record") and node.get("ports") and node["ports"][0].get("signal"):
                self.pictures.record(str(node["ports"][0]["signal"]))
        self._watches: dict[int, tuple] = {}
        self._watch_count = 0
        self._orders: list[Callable[[], None]] = []    # what the run's own thread is to do between two steps
        self._thread = threading.Thread(target=self._run, name=f"embeddyn-lab-{self.id}", daemon=True)

    # control ---------------------------------------------------------------
    def start(self) -> "RunSession":
        self._thread.start()
        return self

    def pause(self) -> None:
        if self.status == "running":
            self._resume.clear()
            self.status = "paused"

    def resume(self) -> None:
        if self.status == "paused":
            self.status = "running"
        self._resume.set()

    def stop(self) -> None:
        self._stop.set()
        self._resume.set()
        fpga = self.fpga()
        if fpga is not None:                           # the emulation may wait for its debugger
            fpga.close()

    def fpga(self) -> Any:
        """The debugger of the FPGA of this run (fpga/attached.py); None before it is there and after the run."""
        return next((a.fpga for a in (self._orchestrator.adapters.values() if self._orchestrator else ()) if getattr(a, "fpga", None) is not None), None)

    def join(self, timeout: float | None = None) -> None:
        self._thread.join(timeout)

    def set_speed(self, speed: float, realtime: bool | None = None) -> None:
        self.speed = max(float(speed), 1e-3)
        if realtime is not None:
            self.realtime = bool(realtime)

    def force(self, signal: str, value: float | None) -> None:
        if value is None:
            self.forced.pop(signal, None)
        else:
            if not math.isfinite(float(value)):
                raise ValueError("forced value must be finite")
            self.forced[signal] = float(value)

    @property
    def finished(self) -> bool:
        return self.status in {"done", "stopped", "error"}

    def events_since(self, cursor: int) -> tuple[list[dict[str, Any]], int]:
        with self._lock:
            items = self.events[cursor:]
            return items, cursor + len(items)

    def uart_write(self, signal: str, text: str) -> dict[str, Any]:
        """Send text to the UART whose events go to `signal`. Logged as a `<signal>.tx` event."""
        orchestrator = self._orchestrator
        if orchestrator is None or self.finished:
            raise LookupError("the run is not active")
        for name, adapter in orchestrator.adapters.items():
            writer = getattr(adapter, "uart_write", None)
            if writer is None:
                continue
            try:
                count = writer(signal, text)
            except KeyError:
                continue
            with self._lock:
                self.events.append({"time_seconds": orchestrator.current_time, "topic": f"{signal}.tx",
                                    "payload": text, "source": "lab"})
            return {"instance": name, "bytes": count}
        raise LookupError(f"no UART publishes {signal}")

    def _microcontroller(self, instance: str = "") -> Any:
        for name, adapter in (self._orchestrator.adapters.items() if self._orchestrator else ()):
            if hasattr(adapter, "read_memory") and instance in ("", name):
                return adapter
        raise LookupError(f"the run has no microcontroller {instance} whose memory can be read".replace("  ", " "))

    def firmware(self, instance: str = "") -> str:
        """The program file of a Renode instance of this run."""
        for spec in project_from_graph(self.graph).simulator_instances().items():
            options = spec[1].options
            if options.get("backend") == "renode" and instance in ("", spec[0]) and options.get("firmware"):
                path = Path(str(options["firmware"]))
                return str(path if path.is_absolute() else Path(str(self.graph.get("root") or ".")) / path)
        raise LookupError("the run has no firmware")

    def watch(self, instance: str, address: int, size: int, seen: Callable[[float, int], None]) -> int:
        """Call ``seen(time, value)`` after every step with what is in the memory of a microcontroller; a number for ``unwatch``."""
        self._watch_count += 1
        self._watches[self._watch_count] = (instance, address, size, seen)
        return self._watch_count

    def unwatch(self, number: int) -> None:
        self._watches.pop(number, None)

    def _pump_watches(self, now: float) -> None:
        for number, (instance, address, size, seen) in list(self._watches.items()):
            try:
                seen(now, self._microcontroller(instance).read_memory(address, size))
            except (LookupError, OSError, RuntimeError, ValueError) as error:
                self._watches.pop(number, None)
                self.log.append(f"memory at {address:#x}: {error}")

    def display_png(self, signal: str) -> bytes | None:
        """The latest frame of the display that publishes `signal` (a Renode `displays` binding), as PNG.

        Frames stay readable after the run ends; None until the firmware showed its first frame."""
        orchestrator = self._orchestrator
        if orchestrator is None:
            raise LookupError("the run has not started")
        for adapter in orchestrator.adapters.values():
            reader = getattr(adapter, "display_png", None)
            if reader is None:
                continue
            try:
                return reader(signal)
            except KeyError:
                continue
        raise LookupError(f"no display publishes {signal}")

    def solid_shape(self, signal: str, view: str = "") -> bytes | None:
        """The surface of a block that is milled from several sides, for the 3-D view (solidwork.py). Readable after the run too."""
        for adapter in (self._orchestrator.adapters if self._orchestrator else {}).values():
            try:
                if hasattr(adapter, "solid_shape"):
                    return adapter.solid_shape(signal, view)
            except KeyError:
                continue
        raise LookupError(f"nothing is milled on {signal}")

    def record(self, signal: str, on: bool) -> dict[str, Any]:
        """Begin or end recording the pictures on ``signal``: {recording, recordings, made}."""
        if on:
            if self.finished:
                raise LookupError("the run has ended: its pictures are gone. Press Run, and record")
            self.pictures.record(signal)
            return {**self.pictures.told(), "made": None}
        done, made = threading.Event(), {}

        def finish() -> None:
            try:
                made["it"] = self.pictures.finish(signal)
            except (OSError, ValueError) as error:
                made["error"] = str(error)
            done.set()
        self._orders.append(finish)
        if self.finished and not self._thread.is_alive():
            while self._orders:
                self._orders.pop(0)()
        if not done.wait(30):
            raise OSError("the recording could not be ended")
        if made.get("error"):
            raise OSError(made["error"])
        return {**self.pictures.told(), "made": made.get("it") or next((r for r in reversed(self.pictures.done) if r["signal"] == signal), None)}

    def depth(self, signal: str) -> Any:
        """The latest distances of a time-of-flight camera, mm (rows, columns); None before the first."""
        for adapter in (self._orchestrator.adapters.values() if self._orchestrator else ()):
            reader = getattr(adapter, "depth_picture", None)
            if reader is not None:
                try:
                    return reader(signal)
                except KeyError:
                    continue
        raise LookupError(f"no camera publishes {signal}")

    @property
    def sound(self):
        if self._sound is None:
            raise LookupError("the run has not started")
        return self._sound

    def audio(self, signal: str, start: int, gain: float = 1.0):
        """(sample rate, number of the first sample, samples) that the speaker on ``signal`` plays."""
        with self._lock:
            rows = self.dict_rows
        return self.sound.audio(signal, start, rows, gain)

    def audio_wav(self, signal: str, gain: float = 1.0) -> bytes:
        with self._lock:
            rows = list(self.dict_rows)
        return self.sound.wav(signal, rows, gain)

    def inject(self, topic: str, payload: Any, period: float = 0.0, count: int = 0) -> dict[str, Any]:
        """Send an event into the running simulation (a CAN frame, a radio packet...).

        `period` > 0 repeats it every `period` seconds of simulated time (`count` times, 0 = until
        stopped); the returned id stops it (`stop_injection`)."""
        if self._orchestrator is None or self.finished:
            raise LookupError("the run is not active")
        if not topic:
            raise ValueError("a topic is needed")
        if period < 0 or (period and period < 1e-5):
            raise ValueError("period must be 0 (once) or at least 10 us")
        self._injection_count = getattr(self, "_injection_count", 0) + 1
        ident = f"i{self._injection_count}"
        with self._lock:
            self.injections[ident] = {"id": ident, "topic": topic, "payload": payload, "period": float(period),
                                      "left": int(count), "next": None, "sent": 0}
        return {"id": ident, "injections": self.injection_list()}

    def stop_injection(self, ident: str | None = None) -> dict[str, Any]:
        with self._lock:
            if ident:
                self.injections.pop(ident, None)
            else:
                self.injections.clear()
        return {"injections": self.injection_list()}

    def injection_list(self) -> list[dict[str, Any]]:
        return [{k: v for k, v in item.items() if k != "next"} for item in self.injections.values()]

    def _pump_injections(self, now: float) -> None:
        """Called in the run thread after each step: hand due injections to the orchestrator."""
        if not self.injections:
            return
        with self._lock:
            for ident, item in list(self.injections.items()):
                if item["next"] is None:
                    item["next"] = now
                if item["next"] > now + 1e-12:
                    continue
                payload = dict(item["payload"]) if isinstance(item["payload"], dict) else item["payload"]
                if isinstance(payload, dict):
                    payload.setdefault("src", "lab")
                self._orchestrator.inject(item["topic"], payload)
                item["sent"] += 1
                if item["period"] <= 0 or (item["left"] and item["sent"] >= item["left"]):
                    self.injections.pop(ident)
                else:
                    item["next"] += item["period"]

    def snapshot(self, cursor: int) -> tuple[list[list[float | None]], int]:
        with self._lock:
            rows = self.rows[cursor:]
            return rows, cursor + len(rows)

    def info(self) -> dict[str, Any]:
        return {"session": self.id, "status": self.status, "error": self.error, "names": self.names,
                "units": self.units, "rows": len(self.rows), "metrics": self.metrics,
                "wall_seconds": round(self.wall_seconds, 3), "forced": dict(self.forced),
                "speed": self.speed, "realtime": self.realtime, **self.pictures.told(), "log": self.log[-50:]}

    # worker ------------------------------------------------------------------
    def _emit(self, row: dict[str, Any]) -> None:
        values: list[float | None] = [float(row["time"])]
        for name in self.names:
            value = row.get(name)
            try:
                number = float(value)
                values.append(number if math.isfinite(number) else None)
            except (TypeError, ValueError):
                values.append(None)
        with self._lock:
            self.rows.append(values)
            self.dict_rows.append({k: v for k, v in row.items() if k != "__events__"})
            for event in row.get("__events__", []):
                self.events.append({k: event.get(k) for k in ("time_seconds", "topic", "payload", "source")})

    def _run(self) -> None:
        from ..factory import build_adapters
        from ..orchestrator import CoSimulationOrchestrator
        started = time.monotonic()
        generator = begun = None
        if self.history is not None:
            try:
                begun = self.history.begin(self)
            except Exception as error:       # noqa: BLE001 - the run matters more than its record
                self.log.append(f"this run is not kept: {error}")
        try:
            project = project_from_graph(self.graph)
            if self.duration:
                project.duration_seconds = float(self.duration)
            if self.debug:
                chosen = project.simulator_instances().get(self.debug)
                if chosen is None or not chosen.options.get("fpga"):
                    raise ValueError(f"{self.debug} has no FPGA")
                chosen.options["fpga"] = {**chosen.options["fpga"], "debug": {"wait": True, "model": self.debug_model}}
                self.log.append(f"building the FPGA design of {self.debug} for the debugger" + (f" ({self.debug_model})" if self.debug_model else ""))
            from ..model import SignalKind
            self.names = [name for name, sig in project.signals.items()
                          if sig.kind in (SignalKind.CONTINUOUS, SignalKind.DISCRETE)]
            self.units = {name: signal.unit for name, signal in project.signals.items()}
            self.log.append(f"building adapters for {', '.join(project.simulator_instances()) or 'no instances'}"
                            + (" (mock hardware)" if self.mock else ""))
            from .sound import Sound
            sound = Sound(project, self.graph)           # before the adapters: it joins speakers to their pins
            self.log.extend(sound.notes)
            adapters = build_adapters(project, mock=self.mock)
            if self.measure:
                for name, adapter in adapters.items():
                    meter = adapter.measure_code(memory=self.measure == "memory") if hasattr(adapter, "measure_code") else None
                    if meter is not None:
                        self.meters[name] = meter
                self.log.append(f"counting the code that runs in {', '.join(self.meters)}" if self.meters
                                else "no code to measure: this run starts no Renode")
            orchestrator = CoSimulationOrchestrator(project, adapters)
            orchestrator.forced = self.forced            # shared dict: live controls apply at the next step
            sound.attach({name: a for name, a in orchestrator.adapters.items()})
            from ... import plugins
            plugins.tell("run_started", self)
            self._sound = sound
            self._orchestrator = orchestrator
            generator = orchestrator.iterate()
            self.log.append("starting simulators")
            t0 = None
            for row in generator:
                if t0 is None:
                    t0 = time.monotonic()
                    self.status = "running" if self._resume.is_set() else "paused"
                    self.log.append(f"running {project.duration_seconds:g} s at {project.step_seconds:g} s steps")
                self._emit(row)
                self.pictures.step(row.get("__events__") or [])
                while self._orders:
                    self._orders.pop(0)()
                sound.step(self.forced)
                self._pump_injections(float(row["time"]))
                if self._watches:
                    self._pump_watches(float(row["time"]))
                if self._stop.is_set():
                    break
                if not self._resume.is_set():
                    paused_at = time.monotonic()
                    while not self._resume.wait(0.1):
                        while self._orders:
                            self._orders.pop(0)()
                    t0 += time.monotonic() - paused_at
                    if self._stop.is_set():
                        break
                if self.realtime:
                    ahead = float(row["time"]) / self.speed - (time.monotonic() - t0)
                    if ahead > 0:
                        time.sleep(min(ahead, 0.5))
                    elif self.debug and ahead < -0.5:
                        t0 -= ahead                    # the debugger held it: it does not hurry afterwards
            stopped = self._stop.is_set()
            generator.close()
            generator = None
            if project.metrics:                 # also of a run that was stopped: up to there
                from ..metrics import evaluate
                try:
                    for name, found in evaluate(self.dict_rows, project.metrics).items():
                        self.metrics.update({f"{name}.{key}": value for key, value in found.get("figures", {}).items()})
                        if "error" in found:
                            self.log.append(f"metric {name}: {found['error']}")
                except Exception as error:   # noqa: BLE001 - metrics are a bonus, keep the run
                    self.log.append(f"metrics: {error}")
            plugins.tell("run_finished", self)     # before the run is kept: a plugin may add metrics
            self.status = "stopped" if stopped else "done"
        except Exception as error:           # noqa: BLE001 - reported to the UI
            self.error = f"{type(error).__name__}: {error}"
            self.log.append(traceback.format_exc(limit=6))
            self.status = "error"
        finally:
            if generator is not None:
                try:
                    generator.close()
                except Exception:            # noqa: BLE001
                    pass
            self.pictures.close()
            while self._orders:
                self._orders.pop(0)()
            self.wall_seconds = time.monotonic() - started
            self.log.append(f"{self.status} after {self.wall_seconds:.2f} s wall time")
            if begun is not None:
                try:
                    self.history.keep(self, begun)
                except Exception as error:   # noqa: BLE001 - a full disk must not hide the result
                    self.log.append(f"this run is not kept: {error}")

    def csv(self) -> str:
        lines = [",".join(["time", *self.names])]
        with self._lock:
            for row in self.rows:
                lines.append(",".join("" if v is None else repr(v) for v in row))
        return "\n".join(lines) + "\n"


class CaptureSession:
    """A recorded capture (candump log, pcap, pcapng) opened in the analyzer, without a run.

    It answers what the analyzer endpoints ask of a `RunSession`: id, graph (for the
    decoder settings), events and status.
    """

    finished = True

    def __init__(self, graph: dict[str, Any], events: list[dict[str, Any]], path: str) -> None:
        self.id = "cap" + uuid.uuid4().hex[:9]
        self.graph = graph
        self.events = events
        self.path = path
        self.status = "done"
        self.injections: dict[str, Any] = {}

    def events_since(self, cursor: int) -> tuple[list[dict[str, Any]], int]:
        items = self.events[cursor:]
        return items, cursor + len(items)

    def info(self) -> dict[str, Any]:
        return {"session": self.id, "status": "done", "capture": self.path, "events": len(self.events)}

    def stop(self) -> None:
        pass

    def join(self, timeout: float | None = None) -> None:
        pass

    def injection_list(self) -> list[dict[str, Any]]:
        return []
