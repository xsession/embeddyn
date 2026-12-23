"""The Studio workspaces of the Lab: component catalog, assets, firmware analysis, RF/EMC, emulation sessions,
telemetry and logs.

These were the Local Studio's (embeddyn.local, a FastAPI app); the Lab serves the same API itself under
``/api/studio/...`` with the same services (LocalStore, FirmwareAnalyzer, EmulationManager, TelemetryHub,
embeddyn.rf), so it needs no web framework. The services that are asyncio-based run on one background event loop.
Nothing starts until the first Studio request.
"""
from __future__ import annotations

import asyncio
import email.parser
import email.policy
import json
import threading
import time
from dataclasses import asdict
from importlib.resources import files
from pathlib import Path
from typing import Any, Callable


class StudioError(Exception):
    """A request the Studio refuses: ``status`` is the HTTP status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class Reply:
    """A non-JSON answer (a file download)."""

    def __init__(self, body: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
        self.body = body
        self.content_type = content_type
        self.headers = headers or {}


def _number(value: Any, name: str, *, minimum: float | None = None, exclusive: bool = False,
            maximum: float | None = None, optional: bool = False) -> float | None:
    if value is None or value == "":
        if optional:
            return None
        raise StudioError(422, f"{name} is required")
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise StudioError(422, f"{name} must be a number") from error
    if minimum is not None and (number <= minimum if exclusive else number < minimum):
        raise StudioError(422, f"{name} must be {'>' if exclusive else '>='} {minimum}")
    if maximum is not None and number > maximum:
        raise StudioError(422, f"{name} must be <= {maximum}")
    return number


def _address(value: Any, name: str) -> int | None:
    """A load address as a number, or as typed in the page: 0x08004000 or decimal; empty is None."""
    if isinstance(value, str):
        try:
            value = int(value, 0) if value.strip() else None
        except ValueError as error:
            raise StudioError(422, f"{name}: {value!r} is no number (0x08000000)") from error
    return None if value is None else _integer(value, name, 0, 0, 0xFFFFFFFF)


def _integer(value: Any, name: str, default: int, low: int, high: int) -> int:
    if value is None or value == "":
        return default
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise StudioError(422, f"{name} must be an integer") from error
    if not low <= number <= high:
        raise StudioError(422, f"{name} must be between {low} and {high}")
    return number


def _limit_mask(raw: Any) -> list[dict[str, Any]]:
    mask = []
    for point in raw or []:
        if not isinstance(point, dict):
            raise StudioError(422, "limit_mask entries must be objects")
        mask.append({"frequency_hz": _number(point.get("frequency_hz"), "frequency_hz", minimum=0, exclusive=True),
                     "limit": _number(point.get("limit"), "limit"), "unit": str(point.get("unit") or "dBuV")})
    return mask


def parse_multipart(content_type: str, body: bytes) -> dict[str, tuple[str | None, str | None, bytes]]:
    """The parts of a multipart/form-data body: field name -> (filename, content type, data)."""
    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
        b"Content-Type: " + content_type.encode() + b"\r\nMIME-Version: 1.0\r\n\r\n" + body)
    if not message.is_multipart():
        raise StudioError(400, "expected multipart/form-data")
    fields: dict[str, tuple[str | None, str | None, bytes]] = {}
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name:
            fields[name] = (part.get_filename(), part.get_content_type(), part.get_payload(decode=True) or b"")
    return fields


class Studio:
    """The Studio services and request routing (created lazily by the Lab server)."""

    def __init__(self, data_dir: Path | None = None, workspace: Path | None = None) -> None:
        from embeddyn.local.config import LocalConfig
        from embeddyn.local.emulation import EmulationManager
        from embeddyn.local.firmware import FirmwareAnalyzer
        from embeddyn.local.store import LocalStore
        from embeddyn.local.telemetry import TelemetryHub

        self.config = LocalConfig.from_env(data_dir=data_dir, workspace=workspace)
        self.store = LocalStore(self.config.data_dir)
        self.store.import_bundled_catalogs()
        self.analyzer = FirmwareAnalyzer()
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="studio-loop", daemon=True)
        self.thread.start()

        async def make() -> tuple[Any, Any]:
            telemetry = TelemetryHub(self.store)
            return telemetry, EmulationManager(self.store, telemetry)

        self.telemetry, self.emulation = self._run(make())
        from .variablewatch import Watches
        self.watches = Watches(self)

    def _run(self, coroutine: Any, timeout: float = 120.0) -> Any:
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)

    def close(self) -> None:
        self.watches.close()
        try:
            self._run(self.emulation.stop_all(), timeout=15.0)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)

    # -- routing ----------------------------------------------------------------------------------------------
    def handle(self, method: str, path: str, query: dict[str, list[str]], content_type: str,
               body: bytes) -> Any:
        """Answer one request (path without the /api/studio prefix): a JSON-able value or a Reply."""
        parts = [p for p in path.strip("/").split("/") if p]
        q = {k: v[-1] for k, v in query.items()}

        def json_body() -> dict[str, Any]:
            try:
                data = json.loads(body or b"{}")
            except json.JSONDecodeError as error:
                raise StudioError(400, f"invalid JSON: {error}") from error
            if not isinstance(data, dict):
                raise StudioError(400, "expected a JSON object")
            return data

        routes: dict[tuple[str, ...], Callable[[], Any]] = {
            ("GET", "health"): self.health,
            ("GET", "components"): lambda: self.components(q),
            ("GET", "components", "stats"): self.store.component_stats,
            ("POST", "components", "import"): lambda: self.import_components(content_type, body),
            ("GET", "bundled-assets"): self.bundled_assets,
            ("POST", "assets"): lambda: self.upload_asset(content_type, body),
            ("GET", "assets"): lambda: [self._asset_json(r) for r in self.store.list_assets(
                _integer(q.get("limit"), "limit", 100, 1, 1000))],
            ("GET", "projects"): self.store.list_projects,
            ("POST", "projects"): lambda: self.save_project(json_body()),
            ("POST", "firmware", "analyze"): lambda: self.analyze_firmware(json_body()),
            ("POST", "firmware", "chip"): lambda: self.firmware_chip(json_body()),
            ("POST", "firmware", "compare"): lambda: self.compare_firmware(json_body()),
            ("GET", "rf", "capabilities"): self.rf_capabilities,
            ("POST", "rf", "patch", "seed"): lambda: self.rf_patch_seed(json_body()),
            ("POST", "rf", "patch", "openems-script"): lambda: self.rf_patch_script(json_body()),
            ("POST", "rf", "touchstone", "analyze"): lambda: self.rf_touchstone(json_body()),
            ("POST", "rf", "noise", "asset"): lambda: self.rf_noise_asset(json_body()),
            ("GET", "rf", "limits"): self.rf_limits,
            ("POST", "rf", "spectrum"): lambda: self.rf_spectrum(json_body()),
            ("POST", "rf", "noise", "session"): lambda: self.rf_noise_session(json_body()),
            ("GET", "toolchain"): self.emulation.toolchain.as_dict,
            ("GET", "sessions"): lambda: self.store.list_sessions(_integer(q.get("limit"), "limit", 100, 1, 1000)),
            ("POST", "sessions"): lambda: self.start_session(json_body()),
            ("GET", "logs"): lambda: self.store.query_logs(
                session_id=q.get("session_id") or None, level=q.get("level") or None,
                source=q.get("source") or None, search=q.get("search") or None,
                limit=_integer(q.get("limit"), "limit", 5000, 1, 100000),
                after_id=_integer(q["after_id"], "after_id", 0, 0, 2**62) if q.get("after_id") else None),
            ("POST", "logs", "explain"): lambda: self.explain_crash(json_body()),
            ("POST", "logs", "locate"): lambda: self.locate(json_body()),
        }
        route = routes.get((method, *parts))
        if route:
            return route()
        if len(parts) == 2 and parts[0] == "bundled-assets" and method == "GET":
            return self.bundled_asset(parts[1])
        if len(parts) == 2 and parts[0] == "assets" and method == "GET":
            return self.download_asset(_integer(parts[1], "asset id", 0, 0, 2**62))
        if len(parts) == 2 and parts[0] == "projects":
            if method == "GET":
                record = self.store.get_project(parts[1])
                if not record:
                    raise StudioError(404, "Project not found")
                return record
            if method == "DELETE":
                return {"deleted": self.store.delete_project(parts[1])}
        if len(parts) == 3 and parts[0] == "sessions":
            if parts[2] == "stop" and method == "POST":
                return {"stopped": self.watches.end(parts[1]) or self._run(self.emulation.stop(parts[1]))}
            if parts[2] == "input" and method == "POST":
                return self.send_input(parts[1], json_body())
            if parts[2] == "telemetry" and method == "POST":
                return self.ingest_telemetry(parts[1], json_body())
            if parts[2] == "telemetry" and method == "GET":
                return self.query_telemetry(parts[1], query)
        if parts == ["sessions", "attach"] and method == "POST":
            return self.watches.attach(json_body())
        if len(parts) in (3, 4) and parts[0] == "sessions" and parts[2] in ("variables", "watch"):
            try:
                if parts[2:] == ["variables"] and method == "GET":
                    return self.watches.variables(parts[1], query)
                if parts[2:] == ["watch"]:
                    return self.watches.choose(parts[1], json_body()) if method == "POST" else self.watches.status(parts[1])
                if parts[2:] == ["watch", "write"] and method == "POST":
                    return self.watches.write(parts[1], json_body())
            except ValueError as error:
                raise StudioError(400, str(error)) from error
        if len(parts) == 4 and parts[0] == "sessions" and parts[2] == "telemetry" and method == "GET":
            return self.read_traces(parts[1], parts[3], query)
        raise StudioError(404, "not found")

    # -- endpoints --------------------------------------------------------------------------------------------
    def health(self) -> dict[str, Any]:
        return {"status": "ok", "local_only": True, "auth_required": False, "authenticated": True,
                "data_dir": str(self.config.data_dir), "workspace": str(self.config.workspace),
                "catalog": self.store.component_stats(), "toolchain": self.emulation.toolchain.as_dict()}

    def components(self, q: dict[str, str]) -> list[dict[str, Any]]:
        return [asdict(c) for c in self.store.search_components(
            q.get("query", ""), kind=q.get("kind") or None, bus=q.get("bus") or None, tier=q.get("tier") or None,
            limit=_integer(q.get("limit"), "limit", 100, 1, 1000), offset=_integer(q.get("offset"), "offset", 0, 0, 10**9))]

    def import_components(self, content_type: str, body: bytes) -> dict[str, Any]:
        filename, _, data = parse_multipart(content_type, body).get("file", (None, None, b""))
        suffix = Path(filename or "").suffix.lower() or ".json"
        if suffix not in {".json", ".csv"}:
            raise StudioError(400, "Component libraries must be .json or .csv")
        if not data:
            raise StudioError(400, "Uploaded component library is empty")
        if len(data) > 16 * 1024 * 1024:
            raise StudioError(413, "Component library exceeds the 16 MiB limit")
        imports = self.config.data_dir / "imports"
        imports.mkdir(parents=True, exist_ok=True)
        path = imports / f"component-library-{int(time.time() * 1000)}{suffix}"
        try:
            path.write_bytes(data)
            imported = self.store.import_component_library(path)
        except (ValueError, KeyError, json.JSONDecodeError) as error:
            raise StudioError(400, str(error)) from error
        finally:
            path.unlink(missing_ok=True)
        return {"imported": imported, "catalog": self.store.component_stats()}

    BUNDLED = {"components.csv": "text/csv", "renode-external-components-overlay.zip": "application/zip"}

    def bundled_assets(self) -> list[dict[str, Any]]:
        package = files("embeddyn.local.assets")
        return [{"name": name, "size": len(package.joinpath(name).read_bytes())} for name in self.BUNDLED]

    def bundled_asset(self, name: str) -> Reply:
        if name not in self.BUNDLED:
            raise StudioError(404, "Bundled asset not found")
        return Reply(files("embeddyn.local.assets").joinpath(name).read_bytes(), self.BUNDLED[name],
                     {"Content-Disposition": f'attachment; filename="{name}"'})

    def upload_asset(self, content_type: str, body: bytes) -> dict[str, Any]:
        filename, mime, data = parse_multipart(content_type, body).get("file", (None, None, b""))
        try:
            record = self.store.put_asset(data, name=filename or "asset.bin", mime=mime, max_bytes=512 * 1024 * 1024)
        except ValueError as error:
            raise StudioError(413, str(error)) from error
        return self._asset_json(record)

    def download_asset(self, asset_id: int) -> Reply:
        record = self.store.get_asset(asset_id)
        if not record or not record.stored_path.exists():
            raise StudioError(404, "Asset not found")
        return Reply(record.stored_path.read_bytes(), record.mime or "application/octet-stream",
                     {"Content-Disposition": f'attachment; filename="{record.name}"'})

    def save_project(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name") or "").strip()
        if not 1 <= len(name) <= 200 or not isinstance(data.get("graph"), dict):
            raise StudioError(422, "a project needs a name (1-200 characters) and a graph object")
        project_id = self.store.save_project(name, data["graph"], data.get("id"))
        return self.store.get_project(project_id) or {"id": project_id}

    def analyze_firmware(self, data: dict[str, Any]) -> dict[str, Any]:
        asset = self.store.get_asset(_integer(data.get("asset_id"), "asset_id", -1, 0, 2**62))
        if not asset:
            raise StudioError(404, "Firmware asset not found")
        architecture = data.get("architecture") or None
        base = _address(data.get("base_address"), "base_address")
        report = self.analyzer.analyze(asset.stored_path, architecture, base)
        report["name"] = asset.name                       # the store keeps the bytes under their hash
        analysis_id = self.store.save_analysis(asset.id, architecture, report)
        return {"id": analysis_id, "asset_id": asset.id, "report": report}

    def firmware_chip(self, data: dict[str, Any]) -> dict[str, Any]:
        """Register accesses of a stored file, chips it may be for, and names from ``svd_id`` (a stored SVD file) or ``chip``."""
        from embeddyn.local.firmware_chip import inspect
        asset = self.store.get_asset(_integer(data.get("asset_id"), "asset_id", -1, 0, 2**62))
        svd = self.store.get_asset(_integer(data["svd_id"], "svd_id", -1, 0, 2**62)) if data.get("svd_id") else None
        if not asset or (data.get("svd_id") and not svd):
            raise StudioError(404, "Firmware asset not found" if not asset else "SVD asset not found")
        try:
            return inspect(asset.stored_path, data.get("architecture") or None, _address(data.get("base_address"), "base_address"),
                           svd.stored_path if svd else None, str(data.get("chip") or "") or None, str(data.get("marking") or "")[:200])
        except ValueError as error:
            raise StudioError(422, str(error)) from error

    def compare_firmware(self, data: dict[str, Any]) -> dict[str, Any]:
        """Two stored files by address (``asset_a``, ``asset_b``; ``base_a``, ``base_b`` for raw files)."""
        from embeddyn.local.firmware_compare import compare
        assets = [self.store.get_asset(_integer(data.get(key), key, -1, 0, 2**62)) for key in ("asset_a", "asset_b")]
        if not all(assets):
            raise StudioError(404, "Firmware asset not found")
        try:
            report = compare(assets[0].stored_path, assets[1].stored_path, *(_address(data.get(key), key) for key in ("base_a", "base_b")))
        except ValueError as error:
            raise StudioError(422, str(error)) from error
        for key, asset in zip("ab", assets):
            report[key]["name"] = asset.name
        return report

    def rf_capabilities(self) -> dict[str, Any]:
        from embeddyn.rf import solver_capabilities
        return solver_capabilities()

    @staticmethod
    def _patch_spec(data: dict[str, Any]) -> Any:
        from embeddyn.rf import RectangularPatchSpec
        return RectangularPatchSpec(
            target_frequency_hz=_number(data.get("target_frequency_hz"), "target_frequency_hz", minimum=0, exclusive=True),
            dielectric_constant=_number(data.get("dielectric_constant"), "dielectric_constant", minimum=1.0, exclusive=True),
            substrate_thickness_m=_number(data.get("substrate_thickness_m"), "substrate_thickness_m", minimum=0,
                                          exclusive=True),
            loss_tangent=_number(data.get("loss_tangent", 0.002), "loss_tangent", minimum=0, maximum=1),
            reference_impedance_ohms=_number(data.get("reference_impedance_ohms", 50.0), "reference_impedance_ohms",
                                             minimum=0, exclusive=True),
            width_m=_number(data.get("width_m"), "width_m", minimum=0, exclusive=True, optional=True),
            length_m=_number(data.get("length_m"), "length_m", minimum=0, exclusive=True, optional=True),
            feed_offset_m=_number(data.get("feed_offset_m"), "feed_offset_m", optional=True),
            sweep_span_hz=_number(data.get("sweep_span_hz"), "sweep_span_hz", minimum=0, exclusive=True, optional=True),
            sweep_points=_integer(data.get("sweep_points"), "sweep_points", 401, 51, 5001),
        )

    def _rf(self, work: Callable[[], Any]) -> Any:
        from embeddyn.rf import RFAnalysisError
        try:
            return work()
        except RFAnalysisError as error:
            raise StudioError(400, str(error)) from error

    def rf_patch_seed(self, data: dict[str, Any]) -> dict[str, Any]:
        from embeddyn.rf import resolved_patch_geometry
        spec = self._patch_spec(data)
        return self._rf(lambda: resolved_patch_geometry(spec))

    def rf_patch_script(self, data: dict[str, Any]) -> dict[str, Any]:
        from embeddyn.rf import render_openems_patch_script, resolved_patch_geometry
        spec = self._patch_spec(data)
        return self._rf(lambda: {"filename": "embeddyn_openems_patch.py", "geometry": resolved_patch_geometry(spec),
                                 "script": render_openems_patch_script(spec)})

    def rf_touchstone(self, data: dict[str, Any]) -> dict[str, Any]:
        from embeddyn.rf import analyze_touchstone
        asset = self.store.get_asset(_integer(data.get("asset_id"), "asset_id", -1, 0, 2**62))
        if not asset:
            raise StudioError(404, "RF asset not found")
        report = self._rf(lambda: analyze_touchstone(
            asset.stored_path,
            target_frequency_hz=_number(data.get("target_frequency_hz"), "target_frequency_hz", minimum=0,
                                        exclusive=True, optional=True),
            return_loss_threshold_db=_number(data.get("return_loss_threshold_db", 10.0), "return_loss_threshold_db",
                                             minimum=0, exclusive=True),
            reference_impedance_ohms=_number(data.get("reference_impedance_ohms"), "reference_impedance_ohms",
                                             minimum=0, exclusive=True, optional=True),
            filename_hint=asset.name))
        report["source"] = asset.name
        return report

    def _noise_options(self, data: dict[str, Any]) -> dict[str, Any]:
        return {"impedance_ohms": _number(data.get("impedance_ohms", 50.0), "impedance_ohms", minimum=0, exclusive=True),
                "max_fft_points": _integer(data.get("max_fft_points"), "max_fft_points", 16384, 8, 65536),
                "top_peaks": _integer(data.get("top_peaks"), "top_peaks", 20, 1, 200),
                "limit_mask": _limit_mask(data.get("limit_mask"))}

    def rf_noise_asset(self, data: dict[str, Any]) -> dict[str, Any]:
        from embeddyn.rf import analyze_waveform_noise, load_waveform_csv
        asset = self.store.get_asset(_integer(data.get("asset_id"), "asset_id", -1, 0, 2**62))
        if not asset:
            raise StudioError(404, "Waveform asset not found")
        options = self._noise_options(data)

        def work() -> dict[str, Any]:
            waveform = load_waveform_csv(
                asset.stored_path, time_column=data.get("time_column"), value_column=data.get("value_column"),
                sample_rate_hz=_number(data.get("sample_rate_hz"), "sample_rate_hz", minimum=0, exclusive=True,
                                       optional=True),
                value_unit=str(data.get("value_unit") or "V"))
            return analyze_waveform_noise(waveform, **options)

        report = self._rf(work)
        report["source"] = asset.name
        return report

    def rf_limits(self) -> list[dict[str, Any]]:
        from embeddyn.rf.limits import describe
        return describe()

    def rf_spectrum(self, data: dict[str, Any]) -> dict[str, Any]:
        """A measured trace (CSV of a spectrum analyzer) against a limit line."""
        from embeddyn.rf import analyze_spectrum, load_spectrum_csv
        asset = self.store.get_asset(_integer(data.get("asset_id"), "asset_id", -1, 0, 2**62))
        if not asset:
            raise StudioError(404, "Spectrum asset not found")
        options = self._noise_options(data)
        correction = _number(data.get("correction_db") or 0, "correction_db")
        report = self._rf(lambda: analyze_spectrum(
            load_spectrum_csv(asset.stored_path, level_unit=data.get("level_unit") or None, correction_db=correction, impedance_ohms=options["impedance_ohms"]),
            limit_mask=options["limit_mask"], top_peaks=options["top_peaks"], correction_db=correction))
        return {**report, "source": asset.name}

    def rf_noise_session(self, data: dict[str, Any]) -> dict[str, Any]:
        from embeddyn.rf import analyze_waveform_noise, waveform_from_points
        session_id, channel = str(data.get("session_id") or ""), str(data.get("channel") or "")
        if not self.store.get_session(session_id):
            raise StudioError(404, "Session not found")
        if not 1 <= len(channel) <= 200:
            raise StudioError(422, "channel is required")
        options = self._noise_options(data)
        points = self.store.query_telemetry(session_id, channels=[channel], since=data.get("since"),
                                            until=data.get("until"), limit=200000)
        report = self._rf(lambda: analyze_waveform_noise(
            waveform_from_points(points, value_unit=str(data.get("value_unit") or "V")), **options))
        report["source"] = {"session_id": session_id, "channel": channel}
        return report

    def _asset_path(self, asset_id: Any) -> Path | None:
        if asset_id is None or asset_id == "":
            return None
        record = self.store.get_asset(_integer(asset_id, "asset id", -1, 0, 2**62))
        if not record:
            raise StudioError(404, f"Asset {asset_id} not found")
        return record.stored_path

    def start_session(self, data: dict[str, Any]) -> dict[str, Any]:
        extra = data.get("extra_args") or []
        custom = data.get("custom_command")
        if not isinstance(extra, list) or (custom is not None and not isinstance(custom, list)):
            raise StudioError(422, "extra_args and custom_command must be lists")
        try:
            session_id = self._run(self.emulation.start(
                target=str(data.get("target") or "renode"),
                firmware=self._asset_path(data.get("firmware_asset_id")),
                platform=self._asset_path(data.get("platform_asset_id")),
                script=self._asset_path(data.get("script_asset_id")),
                project_id=data.get("project_id"), firmware_asset_id=data.get("firmware_asset_id"),
                extra_args=[str(a) for a in extra], custom_command=[str(a) for a in custom] if custom else None,
                load_address=_integer(data.get("load_address"), "load_address", None, 0, 2**64 - 1) if data.get("load_address") is not None else None,
                gdb_port=_integer(data.get("gdb_port"), "gdb_port", None, 1024, 65535) if data.get("gdb_port") else None))
        except (ValueError, FileNotFoundError) as error:
            raise StudioError(400, str(error)) from error
        return self.store.get_session(session_id) or {"id": session_id}

    def send_input(self, session_id: str, data: dict[str, Any]) -> dict[str, bool]:
        try:
            self._run(self.emulation.send(session_id, str(data.get("line") or "")))
        except ValueError as error:
            raise StudioError(409, str(error)) from error
        return {"sent": True}

    def ingest_telemetry(self, session_id: str, data: dict[str, Any]) -> dict[str, int]:
        from embeddyn.local.models import TelemetryPoint
        if not self.store.get_session(session_id):
            raise StudioError(404, "Session not found")
        now = time.time()
        points = []
        for point in data.get("points") or []:
            if not isinstance(point, dict) or "channel" not in point or "value" not in point:
                raise StudioError(422, "each point needs a channel and a value")
            points.append(TelemetryPoint(timestamp=point.get("timestamp") if point.get("timestamp") is not None else now,
                                         channel=str(point["channel"]), value=point["value"],
                                         kind=str(point.get("kind") or "analog"), metadata=dict(point.get("metadata") or {})))
        return {"inserted": self._run(self.telemetry.publish(session_id, points))}

    def query_telemetry(self, session_id: str, query: dict[str, list[str]]) -> dict[str, Any]:
        from embeddyn.local.filtering import UnsafeFilterExpression, apply_filter, apply_pipeline, build_plot_data
        q = {k: v[-1] for k, v in query.items()}
        wanted: dict[str, Any] = {
            "channels": query.get("channel") or None,
            "since": _number(q.get("since"), "since", optional=True), "until": _number(q.get("until"), "until", optional=True)}
        limit = _integer(q.get("limit"), "limit", 10000, 1, 200000)
        points = self.store.query_telemetry(session_id, limit=limit, **wanted)
        total = len(points) if len(points) < limit else self.store.count_telemetry(session_id, **wanted)
        try:
            filtered = apply_filter(points, q.get("expression", ""))
            stages = json.loads(q.get("pipeline", "[]") or "[]")
            if not isinstance(stages, list):
                raise ValueError("pipeline must be a JSON list")
            filtered = apply_pipeline(filtered, stages)
            return {"points": filtered, "plot": build_plot_data(filtered, q.get("plot", "time"),
                                                                bins=_integer(q.get("bins"), "bins", 64, 2, 2048)),
                    "read": len(points), "total": total}
        except (UnsafeFilterExpression, ValueError, json.JSONDecodeError) as error:
            raise StudioError(400, str(error)) from error

    def read_traces(self, session_id: str, what: str, query: dict[str, list[str]]) -> Any:
        """What the Monitor plots (traces.py): channels | newer | view | measure | triggers | csv."""
        from . import traces
        if not self.store.get_session(session_id):
            raise StudioError(404, "Session not found")
        q, names = {k: v[-1] for k, v in query.items()}, query.get("channel") or []
        row = _integer(q.get("after"), "after", 0, 0, 2**62)
        if what == "channels":
            return traces.channels(self.store, session_id)
        if what == "newer":
            return traces.newer(self.store, session_id, row)
        try:
            if what == "triggers":
                if not names:
                    raise ValueError("a trigger needs a channel")
                return traces.triggers(self.store, session_id, names[-1], _number(q.get("level"), "level"), q.get("slope", "rising"),
                                       _number(q.get("hysteresis") or 0, "hysteresis"), _number(q.get("hold") or 0, "hold"), row,
                                       _number(q.get("previous"), "previous", optional=True))
            since, until = _number(q.get("since"), "since"), _number(q.get("until"), "until")
            if what == "view":
                return traces.view(self.store, session_id, names, since, until, _integer(q.get("pieces"), "pieces", 2000, 10, 20000),
                                   _integer(q.get("upto"), "upto", 0, 0, 2**62) if q.get("upto") else None)
            if what == "measure":
                return traces.measure(self.store, session_id, names, since, until)
            if what == "csv":
                return Reply("\n".join([*traces.csv_lines(self.store, session_id, names, since, until), ""]).encode(), "text/csv",
                             {"Content-Disposition": 'attachment; filename="telemetry.csv"'})
        except ValueError as error:
            raise StudioError(400, str(error)) from error
        raise StudioError(404, "not found")

    def explain_crash(self, data: dict[str, Any]) -> dict[str, Any]:
        """Why it crashed: from ``text``, else from the last crash report in the log of ``session_id``."""
        from embeddyn.local import crash
        text, firmware = str(data.get("text") or ""), data.get("firmware_asset_id")
        session = self.store.get_session(str(data.get("session_id") or "")) if data.get("session_id") else None
        if not text.strip():
            if not session:
                raise StudioError(422, "choose a session, or paste the crash report")
            rows = self.store.query_logs(session_id=session["id"], limit=20000)[::-1]
            lines = [row["message"] for row in rows]
            starts = crash.crash_lines(lines)
            if not starts:
                return {"found": False, "searched": len(lines)}
            text = "\n".join(lines[max(0, starts[-1] - 3):starts[-1] + 30])
        report = crash.explain(text[:100_000], self._asset_path(firmware or (session or {}).get("firmware_asset_id")))
        return {**report, "text": text[:4000]}

    def locate(self, data: dict[str, Any]) -> dict[str, Any]:
        """Function and source line of code addresses, for the log lines on screen."""
        from embeddyn.local import crash
        addresses = data.get("addresses")
        if not isinstance(addresses, list) or len(addresses) > 5000:
            raise StudioError(422, "addresses is a list of at most 5000 numbers")
        symbols = crash.symbolizer(self._asset_path(data.get("firmware_asset_id")))
        if symbols is None:
            return {"symbols": False, "places": {}}
        found = {str(a): symbols.find(a & ~1) for a in addresses if isinstance(a, int) and 0 <= a < 2**64}
        return {"symbols": True, "places": {a: place["text"] for a, place in found.items() if place}}

    @staticmethod
    def _asset_json(record: Any) -> dict[str, Any]:
        return {"id": record.id, "sha256": record.sha256, "name": record.name, "mime": record.mime,
                "size": record.size, "created_at": record.created_at}
