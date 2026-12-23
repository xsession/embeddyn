"""The Monitor's variable watch: a connection to the memory of each session (embeddyn/local/watch.py), made when it is
first asked for and kept until the session ends."""
from __future__ import annotations

import asyncio
import threading
import time
from typing import Any

from .studio import StudioError


class Watches:
    def __init__(self, studio: Any) -> None:
        self.studio, self.store = studio, studio.store
        self._open: dict[str, Any] = {}
        self._lock = threading.Lock()                            # of the two tables
        self._making: dict[str, threading.Lock] = {}

    # -- asking ---------------------------------------------------------------------------------------------------
    def variables(self, session_id: str, query: dict[str, list[str]]) -> dict[str, Any]:
        """``query``: part of a name; ``firmware``: another ELF file than the session's."""
        session = self._session(session_id)
        firmware = query.get("firmware", [""])[-1]
        symbols = self._symbols(int(firmware) if firmware.isdigit() else session["firmware_asset_id"])
        return {**symbols.search(query.get("query", [""])[-1]), "count": len(symbols.roots), "debug": symbols.debug}

    def status(self, session_id: str) -> dict[str, Any]:
        session = self._session(session_id)
        with self._lock:
            watch = self._open.get(session_id)
        if watch is not None and session["status"] != "running":
            self._drop(session_id)
            watch = None
        found = watch.status() if watch is not None else {"connected": False, "variables": [], "error": "", "firmware_asset_id": session["firmware_asset_id"]}
        return {**found, "session_status": session["status"], "target": session["target"]}

    def choose(self, session_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """The whole list of ``variables`` at ``rate`` readings per second; ``machine`` and ``firmware_asset_id`` where one is not enough.
        ``skip_missing``: names that this firmware does not have are left out and returned as ``missing`` (the list of an earlier build)."""
        names, rate = data.get("variables"), data.get("rate", 20)
        if not isinstance(names, list) or not isinstance(rate, (int, float)) or isinstance(rate, bool):
            raise StudioError(422, "variables is a list of names, rate a number")
        with self._lock:
            watch = self._open.get(session_id)
        if not names and watch is None:
            return self.status(session_id)
        firmware = data.get("firmware_asset_id")
        if "firmware_asset_id" in data:                          # none chosen is the session's own; not named is the one in use
            firmware = firmware or self._session(session_id)["firmware_asset_id"]
        watch = self._watch(session_id, firmware, str(data.get("machine") or ""))
        missing = []
        if data.get("skip_missing"):
            for name in map(str, names):
                try:
                    watch.symbols.resolve(name)
                except ValueError:
                    missing.append(name)
        names = [str(name) for name in names if str(name) not in missing]
        watch.choose(names, float(rate))
        deadline = time.monotonic() + 1
        while names and time.monotonic() < deadline and not watch.error and any(row["value"] is None for row in watch.status()["variables"]):
            time.sleep(0.02)                                     # the answer has the first values
        return {**self.status(session_id), "missing": missing}

    def write(self, session_id: str, data: dict[str, Any]) -> dict[str, Any]:
        value = data.get("value")
        if not data.get("variable") or not isinstance(value, (str, int, float, bool)):
            raise StudioError(422, "write a value to a variable")
        try:
            return self._watch(session_id, data.get("firmware_asset_id"), str(data.get("machine") or "")).write(str(data["variable"]), value)
        except (RuntimeError, OSError) as error:
            raise StudioError(502, str(error)) from error

    def attach(self, data: dict[str, Any]) -> dict[str, Any]:
        """A session for an OpenOCD that was started elsewhere (the Debug probe workspace, a terminal)."""
        from embeddyn.local.watch import LinkError, OpenOcdLink
        port = data.get("port", 6666)
        if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
            raise StudioError(422, "port is a number between 1 and 65535")
        firmware = data.get("firmware_asset_id")
        self.studio._asset_path(firmware)
        try:
            OpenOcdLink(port).close()
        except LinkError as error:
            raise StudioError(502, str(error)) from error
        session_id = self.store.create_session(target="openocd", firmware_asset_id=firmware, command=[f"attached to the OpenOCD on Tcl port {port}"],
                                               metadata={"tcl_port": port})
        self.store.update_session(session_id, status="running")
        return self.store.get_session(session_id)

    # -- connections ----------------------------------------------------------------------------------------------
    def _session(self, session_id: str) -> dict[str, Any]:
        session = self.store.get_session(session_id)
        if not session:
            raise StudioError(404, "Session not found")
        return session

    def _symbols(self, firmware: int | None) -> Any:
        from embeddyn.local.variables import variables
        return variables(self.studio._asset_path(firmware))

    def _watch(self, session_id: str, firmware: int | None, machine: str) -> Any:
        from embeddyn.local.watch import Watch
        session = self._session(session_id)
        with self._lock:
            making = self._making.setdefault(session_id, threading.Lock())
        with making:
            with self._lock:
                watch = self._open.get(session_id)
            wanted = firmware or (watch.firmware if watch else None) or session["firmware_asset_id"]
            if watch is not None and not watch.error and watch.firmware == wanted and machine in ("", watch.link.machine):
                return watch
            if session["status"] != "running":
                raise StudioError(409, "this session is not running: its memory is gone")
            symbols = self._symbols(wanted)
            machine = machine or (watch.link.machine if watch else "")
            self._drop(session_id)
            try:
                link = self._link(session, symbols.big, machine)
            except (RuntimeError, OSError) as error:
                raise StudioError(502, str(error)) from error
            watch = Watch(link, symbols, lambda points: asyncio.run_coroutine_threadsafe(self.studio.telemetry.publish(session_id, points), self.studio.loop), wanted)
            with self._lock:
                self._open[session_id] = watch
            return watch

    def _link(self, session: dict[str, Any], big: bool, machine: str) -> Any:
        from embeddyn.local.watch import OpenOcdLink, RenodeLink, started_machines, tcl_port
        target = session["target"].lower()
        if target not in ("openocd", "renode"):
            raise StudioError(409, "variables are read through Renode or OpenOCD: this session is a program of this computer")
        lines = [row["message"] for row in reversed(self.store.query_logs(session_id=session["id"], limit=20000))]
        if target == "openocd":
            port = session["metadata"].get("tcl_port") or tcl_port(lines)
            if not port:
                raise StudioError(409, "OpenOCD has not opened its Tcl port (yet): its log says \"Listening on port 6666 for tcl connections\"")
            return OpenOcdLink(port, machine, big)
        return RenodeLink(self._renode(session), started_machines(lines), machine, big)

    def _renode(self, session: dict[str, Any]) -> Any:
        """A client of a control server that is made in the running emulation."""
        from ..adapters.renode import _free_port, renode_version
        from ..adapters.renode_api import RenodeExternalControl
        from ..adapters.renode_api_v2 import RenodeMessageClient
        version = renode_version(session["command"][0])
        kind = RenodeMessageClient if version is None or version >= (1, 17, 0) else RenodeExternalControl
        port = _free_port()
        # it listens until the first connection, which is this one
        self.studio._run(self.studio.emulation.send(session["id"], f'emulation CreateExternalControlServer "variables_{port}" {port}'))
        deadline = time.monotonic() + 20
        while True:
            try:
                return kind.connect("127.0.0.1", port, timeout=5.0)
            except OSError as error:
                if time.monotonic() > deadline or self._session(session["id"])["status"] != "running":
                    raise StudioError(502, f"Renode opened no connection for the variables ({error}): see its console") from error
                time.sleep(0.05)

    def _drop(self, session_id: str) -> None:
        with self._lock:
            watch = self._open.pop(session_id, None)
        if watch is not None:
            watch.close()

    def end(self, session_id: str) -> bool:
        """Before a session stops. True for an attached one, which ends with its connection."""
        self._drop(session_id)
        session = self.store.get_session(session_id)
        if not session or not session["metadata"].get("tcl_port"):
            return False
        if session["status"] == "running":
            self.store.update_session(session_id, status="stopped", stopped=True)
        return True

    def close(self) -> None:
        with self._lock:
            names = list(self._open)
        names += [s["id"] for s in self.store.list_sessions(1000) if s["status"] == "running" and s["metadata"].get("tcl_port") and s["id"] not in names]
        for session_id in names:
            self.end(session_id)
