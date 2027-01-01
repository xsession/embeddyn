"""Printers in the network that take a G-code file: Moonraker (Klipper: Mainsail, Fluidd), OctoPrint and PrusaLink.

Known ones are kept in one file, readable by the user alone, because it holds their keys."""
from __future__ import annotations

import json
import os
import re
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

KINDS = {"moonraker": "Klipper with Moonraker (Mainsail, Fluidd)", "octoprint": "OctoPrint", "prusalink": "PrusaLink"}
_lock = threading.Lock()


class _Straight(urllib.request.HTTPRedirectHandler):
    """The key goes to the printer that was named, and nowhere it may point to."""

    def redirect_request(self, *_: Any, **__: Any) -> None:
        return None


_OPEN = urllib.request.build_opener(_Straight(), urllib.request.ProxyHandler({}))


def known(file: Path) -> list[dict[str, Any]]:
    try:
        return json.loads(file.read_text("utf-8")).get("printers") or []
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as error:
        raise ValueError(f"the list of printers {file} cannot be read: {error}") from None


def shown(file: Path) -> list[dict[str, Any]]:
    """For the page: without the keys."""
    return [{**{k: v for k, v in p.items() if k != "key"}, "has_key": bool(p.get("key"))} for p in known(file)]


def keep(file: Path, printer: dict[str, Any] | None = None, gone: str = "") -> None:
    with _lock:
        rows = [p for p in known(file) if p["name"] != gone]
        if printer is not None:
            name, kind = str(printer.get("name") or "").strip(), printer.get("kind")
            if not name or kind not in KINDS:
                raise ValueError("a printer needs a name and its kind: " + ", ".join(KINDS))
            old = next((p for p in rows if p["name"] == name), {})
            made = {"name": name, "kind": kind, "address": _address(str(printer.get("address") or "")), "key": str(printer.get("key") or old.get("key") or "").strip()}
            rows = [p for p in rows if p["name"] != name] + [made]
        file.parent.mkdir(parents=True, exist_ok=True)
        draft = file.with_suffix(".new")
        draft.unlink(missing_ok=True)
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
            json.dump({"printers": rows}, out, indent=1)
        os.replace(draft, file)


def one(file: Path, name: str) -> dict[str, Any]:
    found = next((p for p in known(file) if p["name"] == name), None)
    if found is None:
        raise LookupError(f"there is no printer {name!r}")
    return found


def _address(text: str) -> str:
    text = text.strip().rstrip("/")
    text = text if "://" in text else f"http://{text}"
    parts = urlparse(text)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query:
        raise ValueError("the address of a printer is like 192.168.1.20 or http://printer.local:7125")
    return text


def _call(printer: dict[str, Any], path: str, data: bytes | None = None, kind: str = "", method: str = "", more: dict[str, str] | None = None, seconds: float = 6) -> dict[str, Any]:
    head = {"User-Agent": "embeddyn-lab", "Accept": "application/json", **(more or {})}
    if printer.get("key"):
        head["X-Api-Key"] = printer["key"]
    if kind:
        head["Content-Type"] = kind
    ask = urllib.request.Request(_address(printer["address"]) + path, data=data, headers=head, method=method or ("POST" if data is not None else "GET"))
    try:
        with _OPEN.open(ask, timeout=seconds) as reply:
            text = reply.read(4 << 20)
    except urllib.error.HTTPError as error:
        what = {401: "it wants an API key, or this one is wrong", 403: "it wants an API key, or this one is wrong", 404: "it is not of this kind", 409: "it is printing, or has a file of this name"}.get(error.code, error.reason)
        raise ConnectionError(f"{printer['name']}: {what} ({error.code})") from None
    except (urllib.error.URLError, OSError) as error:
        raise ConnectionError(f"{printer['name']} does not answer: {getattr(error, 'reason', error)}") from None
    try:
        made = json.loads(text) if text.strip() else {}
    except ValueError:
        raise ConnectionError(f"{printer['name']}: this is not {KINDS[printer['kind']]}") from None
    return made if isinstance(made, dict) else {}


def state(printer: dict[str, Any]) -> dict[str, Any]:
    """{state, share, file, nozzle: [now, wanted], bed: [now, wanted], ready}"""
    kind = printer["kind"]
    if kind == "moonraker":
        rows = _call(printer, "/printer/objects/query?print_stats&display_status&extruder&heater_bed").get("result", {}).get("status", {})
        job, nozzle, bed = rows.get("print_stats", {}), rows.get("extruder", {}), rows.get("heater_bed", {})
        now = job.get("state", "unknown")
        return {"state": now, "share": rows.get("display_status", {}).get("progress") or 0, "file": job.get("filename") or "", "nozzle": [nozzle.get("temperature"), nozzle.get("target")],
                "bed": [bed.get("temperature"), bed.get("target")], "ready": now in ("standby", "complete", "cancelled")}
    if kind == "octoprint":
        now = _call(printer, "/api/job")
        text = str(now.get("state") or "unknown")
        heat = _call(printer, "/api/printer").get("temperature", {}) if text.startswith(("Operational", "Printing", "Paused")) else {}
        return {"state": text, "share": ((now.get("progress") or {}).get("completion") or 0) / 100, "file": ((now.get("job") or {}).get("file") or {}).get("name") or "",
                **{a: [heat.get(b, {}).get("actual"), heat.get(b, {}).get("target")] for a, b in (("nozzle", "tool0"), ("bed", "bed"))}, "ready": text.startswith("Operational")}
    now = _call(printer, "/api/v1/status")
    row = now.get("printer", {})
    return {"state": str(row.get("state", "unknown")).lower(), "share": (now.get("job", {}).get("progress") or 0) / 100, "file": "", "nozzle": [row.get("temp_nozzle"), row.get("target_nozzle")],
            "bed": [row.get("temp_bed"), row.get("target_bed")], "ready": row.get("state") in ("IDLE", "READY", "FINISHED", "STOPPED")}


def send(printer: dict[str, Any], file: Path, name: str, start: bool = False) -> dict[str, Any]:
    """Uploads a G-code file, and starts it only if asked to."""
    name = re.sub(r"[^\w .()+-]+", "-", name).strip(" .") or "plate"
    name = name if name.lower().endswith((".gcode", ".bgcode")) else f"{name}.gcode"
    if start and not (now := state(printer))["ready"]:
        raise RuntimeError(f"{printer['name']} is not ready to print: {now['state']}")
    data = file.read_bytes()
    if printer["kind"] == "prusalink":
        _call(printer, f"/api/v1/files/usb/{quote(name)}", data, "application/octet-stream", "PUT", {"Overwrite": "?1", "Print-After-Upload": "?1" if start else "?0"}, 600)
        return {"name": name, "started": start}
    mark = uuid.uuid4().hex
    fields = {"print": "true" if start else "false"} | ({"select": "true" if start else "false"} if printer["kind"] == "octoprint" else {"root": "gcodes"})
    body = b"".join(f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items())
    body += f'--{mark}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + data + f"\r\n--{mark}--\r\n".encode()
    said = _call(printer, "/server/files/upload" if printer["kind"] == "moonraker" else "/api/files/local", body, f"multipart/form-data; boundary={mark}", seconds=600)
    begun = bool((said.get("result") or said).get("print_started")) if printer["kind"] == "moonraker" else start
    if start and not begun:
        raise RuntimeError(f"{name} is on {printer['name']}, but it did not start the print")
    return {"name": name, "started": begun}


def command(printer: dict[str, Any], what: str) -> None:
    """pause, go on or stop the print that runs."""
    if what not in ("pause", "resume", "cancel"):
        raise ValueError("pause, resume or cancel")
    if printer["kind"] == "moonraker":
        _call(printer, f"/printer/print/{what}", b"", method="POST")
    elif printer["kind"] == "octoprint":
        _call(printer, "/api/job", json.dumps({"command": "cancel"} if what == "cancel" else {"command": "pause", "action": what}).encode(), "application/json")
    else:
        number = _call(printer, "/api/v1/status").get("job", {}).get("id")
        if number is None:
            raise RuntimeError(f"{printer['name']} prints nothing")
        _call(printer, f"/api/v1/job/{number}" + ("" if what == "cancel" else f"/{what}"), b"", method="DELETE" if what == "cancel" else "PUT")
