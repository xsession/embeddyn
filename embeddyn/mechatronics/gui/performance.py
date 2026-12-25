"""The Performance workspace: where the firmware of a run, or of an emulation session, spends its instructions.

A run of the Design workspace is measured from its start (``measure`` of the run); an emulation session of the Emulation
workspace can be measured at any moment. The counts and the code are embeddyn/local/codeheat.py's."""
from __future__ import annotations

import threading
from typing import Any


class Performance:
    def __init__(self, state: Any) -> None:
        self.state = state
        self._meters: dict[str, Any] = {}                        # emulation session -> Meter
        self._lock = threading.Lock()

    # -- what there is ----------------------------------------------------------------------------------------------
    def sources(self) -> dict[str, Any]:
        """What can be looked at, the newest first."""
        found = []
        with self.state.lock:
            runs = list(self.state.sessions.values())
        for run in reversed(runs):
            for name in getattr(run, "meters", {}):
                found.append({"id": f"run:{run.id}:{name}", "kind": "run", "label": f"Run {run.id[:6]}: {name}", "status": run.status, "measured": True})
        studio = self.state._studio                              # not started for this: then it has no sessions
        for session in studio.store.list_sessions(50) if studio is not None else []:
            measured = session["id"] in self._meters
            if session["target"].lower() == "renode" and (session["status"] == "running" or measured):
                found.append({"id": f"session:{session['id']}", "kind": "session", "label": f"Emulation {session['id'][:8]}",
                              "status": session["status"], "measured": measured})
        return {"sources": found}

    def _meter(self, source: str) -> Any:
        kind, _, rest = source.partition(":")
        if kind == "run":
            run, _, name = rest.partition(":")
            meter = getattr(self.state.session(run), "meters", {}).get(name)
        else:
            meter = self._meters.get(rest)
        if meter is None:
            raise LookupError("this has not been measured")
        return meter

    def _failed(self, source: str) -> str:
        """Why an emulation session tells nothing: what its Renode said."""
        kind, _, session = source.partition(":")
        if kind != "session":
            return ""
        rows = self.state._studio.store.query_logs(session_id=session, limit=300)
        return next((row["message"] for row in rows if "CodeHeat" in row["message"] and ("error" in row["message"].lower() or "Could not" in row["message"])), "")

    # -- the page's questions ---------------------------------------------------------------------------------------
    def get(self, what: str, query: dict[str, str]) -> dict[str, Any]:
        from embeddyn.local import codeheat
        if what == "sources":
            return self.sources()
        if what not in ("map", "heat", "source"):
            raise LookupError(f"no such question: {what}")
        source = query.get("source", "")
        data = self._meter(source).read()
        if data is None:
            return {"waiting": True, "error_text": self._failed(source)}
        cores = [{"name": core["name"].removeprefix("sysbus."), "machine": core["machine"], "model": core["model"]} for core in data["cores"]]
        if not cores:
            return {"waiting": True, "error_text": f"Renode cannot count the code of this core: {', '.join(data['skipped'])}"}
        at = int(query.get("core") or 0)
        if not 0 <= at < len(cores):
            raise LookupError("no such core")
        core = data["cores"][at]
        code = codeheat.code_map(core["files"], core["architecture"])
        if what == "source":
            return codeheat.source_heat(core, code, query.get("file", ""))
        if what == "map":
            return {"key": code.key, "functions": code.functions, "files": [str(p) for p in code.elfs], "loaded": core["files"]}
        return {"key": code.key, "cores": cores, "skipped": data["skipped"], **codeheat.picture(core, code)}

    def do(self, source: str, what: str) -> dict[str, Any]:
        """``measure`` begins to count in a running emulation session, ``clear`` begins anew."""
        if what == "clear":
            if not self._meter(source).ask("clear"):
                raise ValueError("this emulation has ended: its counts stay as they are")
            return {"ok": True}
        kind, _, session = source.partition(":")
        if what != "measure" or kind != "session":
            raise ValueError(f"cannot {what or 'do nothing'} here")
        from embeddyn.local.codeheat import Meter
        with self._lock:
            if session not in self._meters:
                meter = Meter()
                studio = self.state.studio()
                for command in meter.commands().split("; "):
                    studio._run(studio.emulation.send(session, command))
                self._meters[session] = meter
        return {"ok": True}
