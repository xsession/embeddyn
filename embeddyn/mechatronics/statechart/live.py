"""Live states in the editor from a run of the Lab: the lines that firmware writes to an emulated UART (or a drawing that
runs as a part), or the variable with the state, read out of the emulated memory after every step. The times are those of
the simulation. A new run is followed by itself.
"""
from __future__ import annotations

from typing import Any, Callable

from . import library, data_dir


def make_service(current: Callable[[], Any], extra_roots: list) -> Any:
    """``Service`` of CHSM for the Lab; ``current()`` gives its latest RunSession, or None."""
    chsm = library()
    live, Service = chsm.live, chsm.service.Service

    class _Run(live.Source):
        session = None
        seconds = 0.0

        def start(self) -> None:
            self.status(connected=False)
            self._thread(self._follow)

        def clock(self) -> float:
            return self.seconds

        def _follow(self) -> None:
            while not self.stopped.wait(0.04):
                session = current()
                if session is not self.session:
                    self.leave()
                    self.session, self.seconds, self.cursor = session, 0.0, 0
                    if session is not None:
                        self.report({"type": "reset"})
                        self.join()
                if session is None:
                    continue
                self.status(connected=not session.finished, error="")
                self.take()
                rows = session.rows
                if rows:
                    self.seconds = rows[-1][0]
            self.leave()

        def join(self) -> None: ...
        def leave(self) -> None: ...
        def take(self) -> None: ...

    class RunText(_Run):
        title = "Run of this Lab: serial text"
        fields = (("topic", "UART", "", "the signal of a UART or a trace; empty: whatever names a machine"),)
        heard = ""
        uarts: frozenset = frozenset()

        def join(self) -> None:
            instances = [node.get("spec") or {} for node in self.session.graph.get("nodes") or []]
            uarts = [u for spec in instances for u in (spec.get("options") or {}).get("uarts") or [] if isinstance(u, dict)]
            self.heard, self.uarts = "", frozenset(u.get("signal") or f"uart.{u.get('name')}" for u in uarts)

        def take(self) -> None:
            events, self.cursor = self.session.events_since(self.cursor)
            for event in events:
                payload, topic = event.get("payload"), str(event.get("topic") or "")
                if isinstance(payload, str) and topic.endswith(".tx") is False and self.options["topic"] in ("", topic):
                    message = live.parse(payload)
                    if message:
                        if topic in self.uarts:
                            self.heard = topic
                        elif self.uarts and message.get("machine"):
                            message["machine"] += f" ({topic})"     # a drawing that runs beside the firmware
                        message["t"] = float(event.get("time_seconds") or 0.0)
                        self.report(message)

        def send(self, text: str) -> bool:
            try:
                self.session.uart_write(self.options["topic"] or self.heard, text + "\n")
            except (AttributeError, LookupError, RuntimeError, ValueError):
                return False                              # no run, or what it heard was no UART
            return True

    class RunMemory(_Run):
        title = "Run of this Lab: state variable in memory"
        fields = (("elf", "Program (ELF)", "", "empty: the firmware of the run"), ("variable", "Machine", "", "name of the variable, or an address"),
                  ("offset", "Offset", 0, "of the state in it: 0 for the plain C of CHSM"), ("size", "Bytes", 1, "1, 2 or 4; 4 for CRF, whose state is a function"),
                  ("instance", "Instance", "", "which microcontroller; empty: the first"))
        watch = None

        def join(self) -> None:
            options = self.options
            elf = options["elf"] or self.session.firmware(options["instance"])
            memory = live.Memory(elf, options["variable"], options["offset"], options["size"])

            def seen(seconds: float, value: int) -> None:
                message = memory.seen(value)
                if message:
                    self.report({**message, "t": seconds})
            self.watch = self.session.watch(options["instance"], memory.address, memory.size, seen)

        def leave(self) -> None:
            if self.watch is not None:
                self.session.unwatch(self.watch)
                self.watch = None

    folder = data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    service = Service([folder, *(r for r in extra_roots if r.is_dir())])
    service.sources = {"run": RunText, "run-memory": RunMemory, **service.sources}
    return service
