from __future__ import annotations

import asyncio
import json
import secrets
import threading
import time
from contextlib import asynccontextmanager
from importlib.resources import files
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import LocalConfig
from .emulation import EmulationManager
from .filtering import UnsafeFilterExpression, apply_filter, apply_pipeline, build_plot_data
from .firmware import FirmwareAnalyzer
from .firmware_compare import compare
from .models import TelemetryPoint
from .store import LocalStore
from .telemetry import TelemetryHub
from embeddyn.rf import (
    RFAnalysisError,
    analyze_touchstone,
    analyze_waveform_noise,
    load_waveform_csv,
    RectangularPatchSpec,
    rectangular_patch_seed,
    render_openems_patch_script,
    resolved_patch_geometry,
    solver_capabilities,
    waveform_from_points,
)


class ProjectPayload(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=200)
    graph: dict[str, Any]


class FirmwareAnalyzePayload(BaseModel):
    asset_id: int
    architecture: str | None = None
    base_address: int | None = Field(default=None, ge=0, le=0xFFFFFFFF)


class FirmwareComparePayload(BaseModel):
    asset_a: int
    asset_b: int
    base_a: int | None = Field(default=None, ge=0, le=0xFFFFFFFF)
    base_b: int | None = Field(default=None, ge=0, le=0xFFFFFFFF)


class SessionStartPayload(BaseModel):
    target: str = "renode"
    project_id: str | None = None
    firmware_asset_id: int | None = None
    platform_asset_id: int | None = None
    script_asset_id: int | None = None
    extra_args: list[str] = Field(default_factory=list)
    custom_command: list[str] | None = None
    load_address: int | None = Field(default=None, ge=0, lt=2**64)
    gdb_port: int | None = Field(default=None, ge=1024, le=65535)


class SessionInputPayload(BaseModel):
    line: str = Field(min_length=1, max_length=2000)


class TelemetryPayload(BaseModel):
    timestamp: float | None = None
    channel: str
    value: float | int | bool | str
    kind: str = "analog"
    metadata: dict[str, Any] = Field(default_factory=dict)


class TelemetryBatchPayload(BaseModel):
    points: list[TelemetryPayload]


class FilterPipelinePayload(BaseModel):
    expression: str = ""
    pipeline: list[dict[str, Any]] = Field(default_factory=list)


class RFPatchPayload(BaseModel):
    target_frequency_hz: float = Field(gt=0)
    dielectric_constant: float = Field(gt=1.0)
    substrate_thickness_m: float = Field(gt=0)
    loss_tangent: float = Field(default=0.002, ge=0, le=1)
    reference_impedance_ohms: float = Field(default=50.0, gt=0)
    width_m: float | None = Field(default=None, gt=0)
    length_m: float | None = Field(default=None, gt=0)
    feed_offset_m: float | None = None
    sweep_span_hz: float | None = Field(default=None, gt=0)
    sweep_points: int = Field(default=401, ge=51, le=5001)

    def as_spec(self) -> RectangularPatchSpec:
        return RectangularPatchSpec(
            target_frequency_hz=self.target_frequency_hz,
            dielectric_constant=self.dielectric_constant,
            substrate_thickness_m=self.substrate_thickness_m,
            loss_tangent=self.loss_tangent,
            reference_impedance_ohms=self.reference_impedance_ohms,
            width_m=self.width_m,
            length_m=self.length_m,
            feed_offset_m=self.feed_offset_m,
            sweep_span_hz=self.sweep_span_hz,
            sweep_points=self.sweep_points,
        )


class RFTouchstonePayload(BaseModel):
    asset_id: int
    target_frequency_hz: float | None = Field(default=None, gt=0)
    return_loss_threshold_db: float = Field(default=10.0, gt=0)
    reference_impedance_ohms: float | None = Field(default=None, gt=0)


class RFNoiseLimitPoint(BaseModel):
    frequency_hz: float = Field(gt=0)
    limit: float
    unit: str = "dBuV"


class RFNoiseAssetPayload(BaseModel):
    asset_id: int
    sample_rate_hz: float | None = Field(default=None, gt=0)
    time_column: str | None = None
    value_column: str | None = None
    value_unit: str = "V"
    impedance_ohms: float = Field(default=50.0, gt=0)
    max_fft_points: int = Field(default=16384, ge=8, le=65536)
    top_peaks: int = Field(default=20, ge=1, le=200)
    limit_mask: list[RFNoiseLimitPoint] = Field(default_factory=list)


class RFNoiseSessionPayload(BaseModel):
    session_id: str
    channel: str = Field(min_length=1, max_length=200)
    since: float | None = None
    until: float | None = None
    value_unit: str = "V"
    impedance_ohms: float = Field(default=50.0, gt=0)
    max_fft_points: int = Field(default=16384, ge=8, le=65536)
    top_peaks: int = Field(default=20, ge=1, le=200)
    limit_mask: list[RFNoiseLimitPoint] = Field(default_factory=list)


class LabRuntime:
    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.host = host
        self.port = port
        self.server = None
        self.thread = None
        self.lock = threading.Lock()

    def _running_unlocked(self) -> bool:
        return bool(self.server is not None and self.thread is not None and self.thread.is_alive())

    def _status_unlocked(self) -> dict[str, Any]:
        running = self._running_unlocked()
        port = self.server.server_address[1] if running and self.server is not None else None
        return {
            "running": running,
            "host": self.host,
            "port": port,
            "url": f"http://{self.host}:{port}/" if running else None,
        }

    def status(self) -> dict[str, Any]:
        with self.lock:
            return self._status_unlocked()

    def start(self) -> dict[str, Any]:
        with self.lock:
            if self._running_unlocked():
                return {**self._status_unlocked(), "already_running": True}
            if self.server is not None:
                self.server.server_close()
                self.server = None
                self.thread = None
            from embeddyn.mechatronics.gui.server import autostart_enabled, serve

            server = serve(None, self.host, self.port)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
            try:
                thread.start()
            except Exception:
                server.server_close()
                raise
            if autostart_enabled():
                server.lab_state.autostart_workspace_services(server.server_address[1])
            self.server = server
            self.thread = thread
            return {**self._status_unlocked(), "already_running": False}

    def stop(self) -> bool:
        with self.lock:
            server = self.server
            thread = self.thread
            self.server = None
            self.thread = None
        if server is None:
            return False
        if thread is not None and thread.is_alive():
            server.shutdown()
            thread.join(timeout=2.0)
        server.server_close()
        server.lab_state.stop_all()
        return True


def create_app(config: LocalConfig | None = None) -> FastAPI:
    config = config or LocalConfig.from_env()
    store = LocalStore(config.data_dir)
    store.import_bundled_catalogs()
    telemetry = TelemetryHub(store)
    emulation = EmulationManager(store, telemetry)
    analyzer = FirmwareAnalyzer()
    lab_runtime = LabRuntime()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        try:
            yield
        finally:
            await asyncio.to_thread(lab_runtime.stop)
            await emulation.stop_all()

    app = FastAPI(
        title="Embeddyn Local Studio",
        version="1.0.0",
        docs_url="/api/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.config = config
    app.state.store = store
    app.state.telemetry = telemetry
    app.state.emulation = emulation
    app.state.analyzer = analyzer
    app.state.lab_runtime = lab_runtime

    # every error as problem details (embeddyn/problems.py), the same shape the Lab answers with
    from fastapi.exceptions import RequestValidationError
    from starlette.exceptions import HTTPException as StarletteHTTPException

    from embeddyn.problems import CONTENT_TYPE as PROBLEM_TYPE, problem

    @app.exception_handler(StarletteHTTPException)
    async def http_problem(request, error: StarletteHTTPException):  # noqa: ANN001
        return JSONResponse(problem(error.status_code, error.detail, instance=request.url.path), error.status_code,
                            headers=getattr(error, "headers", None), media_type=PROBLEM_TYPE)

    @app.exception_handler(RequestValidationError)
    async def validation_problem(request, error: RequestValidationError):  # noqa: ANN001
        errors = json.loads(json.dumps(error.errors(), default=str))
        return JSONResponse(problem(422, errors, instance=request.url.path, errors=errors), 422,
                            media_type=PROBLEM_TYPE)

    static_dir = files("embeddyn.local.static")
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    def token_is_valid(authorization: str | None) -> bool:
        if not config.api_token:
            return True
        prefix = "Bearer "
        if not authorization or not authorization.startswith(prefix):
            return False
        supplied = authorization[len(prefix):]
        return secrets.compare_digest(supplied, config.api_token)

    async def require_token(authorization: str | None = Header(default=None)) -> None:
        if not token_is_valid(authorization):
            raise HTTPException(status_code=401, detail="A valid local studio token is required")

    @app.get("/", include_in_schema=False)
    async def root() -> Response:
        """The Studio's workspaces now live in the Lab (Monitor, RF / EMC, Firmware RE, Emulation, Catalog, Builder,
        Logs): start it and go there. This API stays for scripts and the desktop wrapper."""
        try:
            status = await asyncio.to_thread(lab_runtime.start)
        except OSError as error:
            return Response(f"<!DOCTYPE html><title>embeddyn</title><p>Could not start embeddyn Lab: {error}</p>",
                            media_type="text/html", status_code=503)
        return RedirectResponse(status["url"], status_code=307)

    @app.get("/api/health")
    async def health(authorization: str | None = Header(default=None)) -> dict[str, Any]:
        base = {
            "status": "ok",
            "local_only": not config.allow_remote,
            "auth_required": bool(config.api_token),
            "authenticated": token_is_valid(authorization),
        }
        if config.api_token and not base["authenticated"]:
            return base
        return {
            **base,
            "data_dir": str(config.data_dir),
            "workspace": str(config.workspace),
            "catalog": store.component_stats(),
            "toolchain": emulation.toolchain.as_dict(),
        }

    @app.get("/api/lab/status", dependencies=[Depends(require_token)])
    async def lab_status() -> dict[str, Any]:
        return lab_runtime.status()

    @app.post("/api/lab/start", dependencies=[Depends(require_token)])
    async def start_lab() -> dict[str, Any]:
        try:
            return await asyncio.to_thread(lab_runtime.start)
        except OSError as error:
            raise HTTPException(status_code=409, detail=f"Could not start Embeddyn Lab: {error}") from error

    @app.get("/api/components", dependencies=[Depends(require_token)])
    async def components(
        query: str = "",
        kind: str | None = None,
        bus: str | None = None,
        tier: str | None = None,
        limit: int = Query(default=100, ge=1, le=1000),
        offset: int = Query(default=0, ge=0),
    ) -> list[dict[str, Any]]:
        return [asdict(component) for component in store.search_components(
            query, kind=kind, bus=bus, tier=tier, limit=limit, offset=offset
        )]

    @app.get("/api/components/stats", dependencies=[Depends(require_token)])
    async def component_stats() -> dict[str, Any]:
        return store.component_stats()

    @app.post("/api/components/import", dependencies=[Depends(require_token)])
    async def import_components(file: UploadFile = File(...)) -> dict[str, Any]:
        suffix = Path(file.filename or "").suffix.lower() or ".json"
        if suffix not in {".json", ".csv"}:
            raise HTTPException(status_code=400, detail="Component libraries must be .json or .csv")
        imports_dir = config.data_dir / "imports"
        imports_dir.mkdir(parents=True, exist_ok=True)
        path = imports_dir / f"component-library-{int(time.time() * 1000)}{suffix}"
        size = 0
        try:
            with path.open("wb") as output:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > 16 * 1024 * 1024:
                        raise HTTPException(status_code=413, detail="Component library exceeds the 16 MiB limit")
                    output.write(chunk)
            if not size:
                raise HTTPException(status_code=400, detail="Uploaded component library is empty")
            try:
                imported = await asyncio.to_thread(store.import_component_library, path)
            except (ValueError, KeyError, json.JSONDecodeError) as error:
                raise HTTPException(status_code=400, detail=str(error)) from error
        except Exception:
            path.unlink(missing_ok=True)
            raise
        finally:
            path.unlink(missing_ok=True)
        return {"imported": imported, "catalog": store.component_stats()}

    @app.get("/api/bundled-assets")
    async def bundled_assets() -> list[dict[str, Any]]:
        package = files("embeddyn.local.assets")
        names = ("components.csv", "renode-external-components-overlay.zip")
        return [
            {"name": name, "size": len(package.joinpath(name).read_bytes())}
            for name in names
        ]

    @app.get("/api/bundled-assets/{name}")
    async def bundled_asset(name: str) -> Response:
        allowed = {
            "components.csv": "text/csv",
            "renode-external-components-overlay.zip": "application/zip",
        }
        if name not in allowed:
            raise HTTPException(status_code=404, detail="Bundled asset not found")
        content = files("embeddyn.local.assets").joinpath(name).read_bytes()
        return Response(
            content=content,
            media_type=allowed[name],
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @app.post("/api/assets", dependencies=[Depends(require_token)])
    async def upload_asset(file: UploadFile = File(...)) -> dict[str, Any]:
        try:
            record = await asyncio.to_thread(
                store.put_asset,
                file.file,
                name=file.filename or "asset.bin",
                mime=file.content_type,
                max_bytes=512 * 1024 * 1024,
            )
        except ValueError as error:
            raise HTTPException(status_code=413, detail=str(error)) from error
        return _asset_json(record)

    @app.get("/api/assets", dependencies=[Depends(require_token)])
    async def assets(limit: int = Query(default=100, ge=1, le=1000)) -> list[dict[str, Any]]:
        return [_asset_json(record) for record in store.list_assets(limit)]

    @app.get("/api/assets/{asset_id}", dependencies=[Depends(require_token)])
    async def download_asset(asset_id: int) -> FileResponse:
        record = store.get_asset(asset_id)
        if not record or not record.stored_path.exists():
            raise HTTPException(status_code=404, detail="Asset not found")
        return FileResponse(record.stored_path, filename=record.name, media_type=record.mime)

    @app.get("/api/projects", dependencies=[Depends(require_token)])
    async def projects() -> list[dict[str, Any]]:
        return store.list_projects()

    @app.get("/api/projects/{project_id}", dependencies=[Depends(require_token)])
    async def project(project_id: str) -> dict[str, Any]:
        record = store.get_project(project_id)
        if not record:
            raise HTTPException(status_code=404, detail="Project not found")
        return record

    @app.post("/api/projects", dependencies=[Depends(require_token)])
    async def save_project(payload: ProjectPayload) -> dict[str, Any]:
        project_id = store.save_project(payload.name, payload.graph, payload.id)
        return store.get_project(project_id) or {"id": project_id}

    @app.delete("/api/projects/{project_id}", dependencies=[Depends(require_token)])
    async def delete_project(project_id: str) -> dict[str, bool]:
        return {"deleted": store.delete_project(project_id)}

    @app.post("/api/firmware/analyze", dependencies=[Depends(require_token)])
    async def analyze_firmware(payload: FirmwareAnalyzePayload) -> dict[str, Any]:
        asset = store.get_asset(payload.asset_id)
        if not asset:
            raise HTTPException(status_code=404, detail="Firmware asset not found")
        report = await asyncio.to_thread(analyzer.analyze, asset.stored_path, payload.architecture, payload.base_address)
        analysis_id = store.save_analysis(asset.id, payload.architecture, report)
        return {"id": analysis_id, "asset_id": asset.id, "report": report}

    @app.post("/api/firmware/compare", dependencies=[Depends(require_token)])
    async def compare_firmware(payload: FirmwareComparePayload) -> dict[str, Any]:
        first, second = store.get_asset(payload.asset_a), store.get_asset(payload.asset_b)
        if not first or not second:
            raise HTTPException(status_code=404, detail="Firmware asset not found")
        try:
            report = await asyncio.to_thread(compare, first.stored_path, second.stored_path, payload.base_a, payload.base_b)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        report["a"]["name"], report["b"]["name"] = first.name, second.name
        return report



    @app.get("/api/rf/capabilities", dependencies=[Depends(require_token)])
    async def rf_capabilities() -> dict[str, Any]:
        return await asyncio.to_thread(solver_capabilities)


    @app.post("/api/rf/patch/seed", dependencies=[Depends(require_token)])
    async def rf_patch_seed(payload: RFPatchPayload) -> dict[str, Any]:
        try:
            geometry = await asyncio.to_thread(resolved_patch_geometry, payload.as_spec())
        except RFAnalysisError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return geometry

    @app.post("/api/rf/patch/openems-script", dependencies=[Depends(require_token)])
    async def rf_patch_openems_script(payload: RFPatchPayload) -> dict[str, Any]:
        try:
            spec = payload.as_spec()
            geometry = await asyncio.to_thread(resolved_patch_geometry, spec)
            script = await asyncio.to_thread(render_openems_patch_script, spec)
        except RFAnalysisError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return {"filename": "embeddyn_openems_patch.py", "geometry": geometry, "script": script}

    @app.post("/api/rf/touchstone/analyze", dependencies=[Depends(require_token)])
    async def rf_touchstone_analyze(payload: RFTouchstonePayload) -> dict[str, Any]:
        asset = store.get_asset(payload.asset_id)
        if not asset:
            raise HTTPException(status_code=404, detail="RF asset not found")
        try:
            report = await asyncio.to_thread(
                analyze_touchstone,
                asset.stored_path,
                target_frequency_hz=payload.target_frequency_hz,
                return_loss_threshold_db=payload.return_loss_threshold_db,
                reference_impedance_ohms=payload.reference_impedance_ohms,
                filename_hint=asset.name,
            )
        except RFAnalysisError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        report["source"] = asset.name
        return report

    @app.post("/api/rf/noise/asset", dependencies=[Depends(require_token)])
    async def rf_noise_asset(payload: RFNoiseAssetPayload) -> dict[str, Any]:
        asset = store.get_asset(payload.asset_id)
        if not asset:
            raise HTTPException(status_code=404, detail="Waveform asset not found")
        try:
            waveform = await asyncio.to_thread(
                load_waveform_csv,
                asset.stored_path,
                time_column=payload.time_column,
                value_column=payload.value_column,
                sample_rate_hz=payload.sample_rate_hz,
                value_unit=payload.value_unit,
            )
            report = await asyncio.to_thread(
                analyze_waveform_noise,
                waveform,
                impedance_ohms=payload.impedance_ohms,
                max_fft_points=payload.max_fft_points,
                top_peaks=payload.top_peaks,
                limit_mask=[point.model_dump() for point in payload.limit_mask],
            )
        except RFAnalysisError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        report["source"] = asset.name
        return report

    @app.post("/api/rf/noise/session", dependencies=[Depends(require_token)])
    async def rf_noise_session(payload: RFNoiseSessionPayload) -> dict[str, Any]:
        if not store.get_session(payload.session_id):
            raise HTTPException(status_code=404, detail="Session not found")
        points = store.query_telemetry(
            payload.session_id,
            channels=[payload.channel],
            since=payload.since,
            until=payload.until,
            limit=200000,
        )
        try:
            waveform = waveform_from_points(points, value_unit=payload.value_unit)
            report = await asyncio.to_thread(
                analyze_waveform_noise,
                waveform,
                impedance_ohms=payload.impedance_ohms,
                max_fft_points=payload.max_fft_points,
                top_peaks=payload.top_peaks,
                limit_mask=[point.model_dump() for point in payload.limit_mask],
            )
        except RFAnalysisError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        report["source"] = {"session_id": payload.session_id, "channel": payload.channel}
        return report

    @app.get("/api/toolchain", dependencies=[Depends(require_token)])
    async def toolchain() -> dict[str, str | None]:
        return emulation.toolchain.as_dict()

    @app.get("/api/sessions", dependencies=[Depends(require_token)])
    async def sessions(limit: int = Query(default=100, ge=1, le=1000)) -> list[dict[str, Any]]:
        return store.list_sessions(limit)

    @app.post("/api/sessions", dependencies=[Depends(require_token)])
    async def start_session(payload: SessionStartPayload) -> dict[str, Any]:
        firmware = _asset_path(store, payload.firmware_asset_id)
        platform = _asset_path(store, payload.platform_asset_id)
        script = _asset_path(store, payload.script_asset_id)
        try:
            session_id = await emulation.start(
                target=payload.target,
                firmware=firmware,
                platform=platform,
                script=script,
                project_id=payload.project_id,
                firmware_asset_id=payload.firmware_asset_id,
                extra_args=payload.extra_args,
                custom_command=payload.custom_command,
                load_address=payload.load_address,
                gdb_port=payload.gdb_port,
            )
        except (ValueError, FileNotFoundError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return store.get_session(session_id) or {"id": session_id}

    @app.post("/api/sessions/{session_id}/stop", dependencies=[Depends(require_token)])
    async def stop_session(session_id: str) -> dict[str, bool]:
        return {"stopped": await emulation.stop(session_id)}

    @app.post("/api/sessions/{session_id}/input", dependencies=[Depends(require_token)])
    async def session_input(session_id: str, payload: SessionInputPayload) -> dict[str, bool]:
        try:
            await emulation.send(session_id, payload.line)
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        return {"sent": True}

    @app.post("/api/sessions/{session_id}/telemetry", dependencies=[Depends(require_token)])
    async def ingest_telemetry(session_id: str, payload: TelemetryBatchPayload) -> dict[str, int]:
        if not store.get_session(session_id):
            raise HTTPException(status_code=404, detail="Session not found")
        now = time.time()
        points = [
            TelemetryPoint(
                timestamp=point.timestamp if point.timestamp is not None else now,
                channel=point.channel,
                value=point.value,
                kind=point.kind,
                metadata=point.metadata,
            )
            for point in payload.points
        ]
        return {"inserted": await telemetry.publish(session_id, points)}

    @app.get("/api/sessions/{session_id}/telemetry", dependencies=[Depends(require_token)])
    async def query_telemetry(
        session_id: str,
        channel: list[str] | None = Query(default=None),
        since: float | None = None,
        until: float | None = None,
        limit: int = Query(default=10000, ge=1, le=200000),
        expression: str = "",
        pipeline: str = "[]",
        plot: str = "time",
        bins: int = Query(default=64, ge=2, le=2048),
    ) -> dict[str, Any]:
        points = store.query_telemetry(
            session_id, channels=channel or None, since=since, until=until, limit=limit
        )
        try:
            total = len(points) if len(points) < limit else store.count_telemetry(session_id, channels=channel or None, since=since, until=until)
            filtered = apply_filter(points, expression)
            stages = json.loads(pipeline)
            if not isinstance(stages, list):
                raise ValueError("pipeline must be a JSON list")
            filtered = apply_pipeline(filtered, stages)
            return {"points": filtered, "plot": build_plot_data(filtered, plot, bins=bins),
                    "read": len(points), "total": total}
        except (UnsafeFilterExpression, ValueError, json.JSONDecodeError) as error:
            raise HTTPException(status_code=400, detail=str(error)) from error

    @app.get("/api/logs", dependencies=[Depends(require_token)])
    async def logs(
        session_id: str | None = None,
        level: str | None = None,
        source: str | None = None,
        search: str | None = None,
        limit: int = Query(default=5000, ge=1, le=100000),
        after_id: int | None = Query(default=None, ge=0),
    ) -> list[dict[str, Any]]:
        return store.query_logs(
            session_id=session_id, level=level, source=source, search=search, limit=limit, after_id=after_id
        )

    @app.websocket("/ws/telemetry/{session_id}")
    async def telemetry_socket(websocket: WebSocket, session_id: str) -> None:
        if config.api_token:
            token = websocket.query_params.get("token") or ""
            if not secrets.compare_digest(token, config.api_token):
                await websocket.close(code=4401)
                return
        if not store.get_session(session_id):
            await websocket.close(code=4404)
            return
        await websocket.accept()
        queue = await telemetry.subscribe(session_id)
        try:
            while True:
                point = await queue.get()
                await websocket.send_json(point)
        except WebSocketDisconnect:
            pass
        finally:
            await telemetry.unsubscribe(session_id, queue)

    return app


def _asset_json(record) -> dict[str, Any]:
    return {
        "id": record.id,
        "sha256": record.sha256,
        "name": record.name,
        "mime": record.mime,
        "size": record.size,
        "created_at": record.created_at,
    }


def _asset_path(store: LocalStore, asset_id: int | None) -> Path | None:
    if asset_id is None:
        return None
    record = store.get_asset(asset_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Asset {asset_id} not found")
    return record.stored_path
