"""An embeddyn cluster node: a gRPC server that hosts simulator adapters for runs on other machines.

    embeddyn mechatronics cluster node --listen 0.0.0.0:50551 --token-env EMBEDDYN_NODE_TOKEN

Every adapter a run places on the node is opened here (`Open`), driven step by step (`Step`, `StepMany`,
`StepStream`) and closed with its run (`Close`). An adapter given a GPU runs in its own process with
`CUDA_VISIBLE_DEVICES` and `EMBEDDYN_GPU` set to that GPU, so CUDA, MuJoCo/MJX or PyTorch code in it sees only that
device. Files a run needs (firmware, netlists, models) arrive by `PutFile` and are kept by content hash.

Security: the node builds whatever adapter class a client names, and adapters such as the Python plant run code
from the project, so a node is remote code execution for whoever holds its token. It refuses to listen beyond
loopback without a token (`--insecure` overrides), compares tokens in constant time, accepts only adapter modules
under the allowed prefixes (default `embeddyn.`), and can use TLS (`--tls-cert/--tls-key`).
"""
from __future__ import annotations

import hashlib
import hmac
import importlib
import importlib.util
import inspect
import ipaddress
import os
import platform
import shutil
import socket
import tempfile
import threading
import time
import traceback
import uuid
from concurrent import futures
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import grpc

from . import protocol as pb
from .gpu import list_gpus, visible_device_env

DEFAULT_PORT = 50551


@dataclass
class HostedAdapter:
    handle: str
    adapter: Any
    session: str
    gpu: int
    name: str
    lock: threading.Lock = field(default_factory=threading.Lock)
    inputs: dict[str, Any] = field(default_factory=dict)
    steps: int = 0
    busy_seconds: float = 0.0


def detect_simulators() -> list[str]:
    """Simulators this machine can run, for placement (`requires: {simulators: [...]}`)."""
    found = ["python", "replay", "gpu-ensemble", "mock"]
    if os.environ.get("RENODE_BIN") or shutil.which("renode"):
        found.append("renode")
    if shutil.which("ngspice") or os.environ.get("NGSPICE_LIBRARY"):
        found.append("ngspice")
    if os.environ.get("WEBOTS_HOME") or shutil.which("webots"):
        found.append("webots")
    for module, name in (("mujoco", "mujoco"), ("fmpy", "fmu")):
        if importlib.util.find_spec(module) is not None:
            found.append(name)
    if list_gpus():
        found.append("cuda")
    return sorted(set(found))


def _memory() -> tuple[int, int]:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, value = line.split(":", 1)
            info[key] = int(value.split()[0]) * 1024
        return info.get("MemTotal", 0), info.get("MemAvailable", 0)
    except (OSError, ValueError):
        return 0, 0


class NodeService:
    """The adapters of one node and the gRPC methods that drive them."""

    def __init__(self, name: str | None = None, labels: Iterable[str] = (), cache_dir: Path | None = None,
                 allowed_modules: Iterable[str] = ("embeddyn.",), max_workers: int | None = None,
                 simulators: Iterable[str] | None = None) -> None:
        self.name = name or socket.gethostname()
        self.labels = sorted(set(labels))
        self.cache_dir = Path(cache_dir or Path(tempfile.gettempdir()) / "embeddyn-node-files").resolve()
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.allowed_modules = tuple(allowed_modules)
        self.worker_timeout = 120.0                    # seconds a process-isolated adapter may take per call
        self.simulators = sorted(simulators) if simulators is not None else detect_simulators()
        self.adapters: dict[str, HostedAdapter] = {}
        self._lock = threading.Lock()
        self._gpus = list_gpus()
        self._gpu_users: dict[int, int] = {gpu.index: 0 for gpu in self._gpus}
        self.pool = futures.ThreadPoolExecutor(max_workers=max_workers or max(4, (os.cpu_count() or 4) * 2),
                                               thread_name_prefix="embeddyn-node-step")

    # -- helpers ------------------------------------------------------------------------------------------------------
    def _get(self, handle: str, context) -> HostedAdapter:
        hosted = self.adapters.get(handle)
        if hosted is None:
            context.abort(grpc.StatusCode.NOT_FOUND, f"no adapter {handle} on node {self.name}")
        return hosted

    def _pick_gpu(self) -> int:
        if not self._gpus:
            return -1
        with self._lock:
            index = min(self._gpus, key=lambda g: (self._gpu_users[g.index], g.memory_used - g.memory_total)).index
            return index

    def _step(self, hosted: HostedAdapter, request) -> Any:
        with hosted.lock:
            if request.full:
                hosted.inputs = {}
            for key in request.removed:
                hosted.inputs.pop(key, None)
            hosted.inputs.update(pb.join_values(request.inputs, request.inputs_json))
            started = time.perf_counter()
            if request.events_json:
                hosted.adapter.receive_events(pb.event_objects(pb.loads(request.events_json)))
            result = hosted.adapter.step(request.time_seconds, request.step_seconds, hosted.inputs)
            elapsed = time.perf_counter() - started
            hosted.steps += 1
            hosted.busy_seconds += elapsed
        numbers, other = pb.split_values(result.outputs or {})
        reply = pb.StepReply(outputs_json=pb.dumps(other) if other else "",
                             diagnostics_json=pb.dumps(result.diagnostics) if result.diagnostics else "",
                             wall_seconds=elapsed)
        reply.outputs.update(numbers)
        return reply

    # -- RPCs ---------------------------------------------------------------------------------------------------------
    def Info(self, request, context):
        total, available = _memory()
        info = pb.NodeInfo(name=self.name, hostname=socket.gethostname(), protocol=pb.PROTOCOL_VERSION,
                           version=_version(), cpus=os.cpu_count() or 1, memory_total=total,
                           memory_available=available, adapters=len(self.adapters),
                           load=os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0)
        for gpu in list_gpus():
            info.gpus.add(index=gpu.index, name=gpu.name, uuid=gpu.uuid, memory_total=gpu.memory_total,
                          memory_used=gpu.memory_used, utilization=gpu.utilization,
                          compute_capability=gpu.compute_capability)
        info.simulators.extend(self.simulators)
        info.labels.extend(self.labels)
        return info

    def Open(self, request, context):
        module = request.module
        if not any(module == prefix.rstrip(".") or module.startswith(prefix) for prefix in self.allowed_modules):
            context.abort(grpc.StatusCode.PERMISSION_DENIED,
                          f"adapter module {module} is outside the allowed prefixes {list(self.allowed_modules)}")
        kwargs = pb.loads(request.kwargs_json) or {}
        gpu = request.gpu
        if gpu == -2:
            gpu = self._pick_gpu()
        if gpu >= 0 and gpu not in self._gpu_users:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"node {self.name} has no GPU {gpu}")
        try:
            cls = getattr(importlib.import_module(module), request.class_name) if not request.isolate else None
            takes_device = cls is not None and "device" in inspect.signature(cls).parameters
            if gpu >= 0 and takes_device and str(kwargs.get("device", "auto")) in ("auto", "cuda"):
                kwargs["device"] = gpu                   # the adapter selects its GPU itself: no extra process
            if request.isolate or (gpu >= 0 and not takes_device):
                from ..runtime import AdapterWorkerSpec, ProcessAdapterProxy
                env = {"EMBEDDYN_GPU": str(gpu)}
                if gpu >= 0:
                    env.update(visible_device_env(gpu))
                adapter = ProcessAdapterProxy(AdapterWorkerSpec(module, request.class_name, kwargs, env),
                                              timeout_seconds=self.worker_timeout)
                adapter._ensure_process()
            else:
                adapter = cls(**kwargs)
        except Exception as error:  # noqa: BLE001 - reported to the client
            context.abort(grpc.StatusCode.FAILED_PRECONDITION,
                          f"cannot build {module}.{request.class_name}: {error}\n{traceback.format_exc(limit=4)}")
        handle = uuid.uuid4().hex
        hosted = HostedAdapter(handle, adapter, request.session, gpu, request.name or getattr(adapter, "name", ""))
        with self._lock:
            self.adapters[handle] = hosted
            if gpu >= 0:
                self._gpu_users[gpu] += 1
        try:
            capabilities = adapter.capabilities()
        except Exception:  # noqa: BLE001
            capabilities = {}
        return pb.OpenReply(handle=handle, name=str(getattr(adapter, "name", "")), capabilities_json=pb.dumps(capabilities),
                            events_json=pb.dumps(_events_info(adapter)))

    def Call(self, request, context):
        hosted = self._get(request.handle, context)
        payload = pb.loads(request.payload_json) or {}
        command = request.command
        try:
            with hosted.lock:
                adapter = hosted.adapter
                if command == "prepare":
                    result = adapter.prepare(payload.get("context", {}))
                elif command == "start":
                    hosted.inputs = dict(payload.get("signals", {}))
                    result = adapter.start(hosted.inputs)
                elif command == "stop":
                    result = adapter.stop()
                elif command == "checkpoint":
                    result = adapter.checkpoint()
                elif command == "restore":
                    result = adapter.restore(payload.get("state"))
                elif command == "health":
                    result = adapter.health()
                    if isinstance(result, dict):
                        result = {**result, "node": self.name, "gpu": hosted.gpu, "steps": hosted.steps,
                                  "busy_seconds": hosted.busy_seconds}
                elif command == "capabilities":
                    result = adapter.capabilities()
                elif command == "receive_events":
                    deliver = getattr(adapter, "receive_events", None)
                    result = deliver(payload.get("events", [])) if deliver else None
                else:
                    context.abort(grpc.StatusCode.INVALID_ARGUMENT, f"unknown command {command}")
        except grpc.RpcError:
            raise
        except Exception as error:  # noqa: BLE001
            context.abort(grpc.StatusCode.INTERNAL, f"{command} failed: {error}\n{traceback.format_exc(limit=6)}")
        return pb.CallReply(result_json=pb.dumps(result))

    def Step(self, request, context):
        hosted = self._get(request.handle, context)
        try:
            return self._step(hosted, request)
        except Exception as error:  # noqa: BLE001
            context.abort(grpc.StatusCode.INTERNAL, f"step failed: {error}\n{traceback.format_exc(limit=6)}")

    def StepMany(self, request, context):
        hosted = [self._get(step.handle, context) for step in request.steps]
        reply = pb.StepBatchReply()
        if len(hosted) == 1:                           # no thread hop for a lone adapter
            try:
                reply.steps.append(self._step(hosted[0], request.steps[0]))
            except Exception as error:  # noqa: BLE001
                context.abort(grpc.StatusCode.INTERNAL, f"step failed: {error}\n{traceback.format_exc(limit=6)}")
            return reply
        jobs = [self.pool.submit(self._step, item, step) for item, step in zip(hosted, request.steps)]
        try:
            for job in jobs:
                reply.steps.append(job.result())
        except Exception as error:  # noqa: BLE001
            context.abort(grpc.StatusCode.INTERNAL, f"step failed: {error}")
        return reply

    def StepManyStream(self, request_iterator, context):
        for batch in request_iterator:
            yield self.StepMany(batch, context)

    def StepStream(self, request_iterator, context):
        for request in request_iterator:
            yield self.Step(request, context)

    def _cached(self, digest: str, name: str) -> Path:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("digest must be a sha256 hex string")
        safe = Path(name).name or "file"
        return self.cache_dir / digest / safe

    def HasFile(self, request, context):
        try:
            path = self._cached(request.digest, request.name)
        except ValueError as error:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))
        return pb.FileReply(path=str(path) if path.exists() else "")

    def PutFile(self, request_iterator, context):
        digest = hashlib.sha256()
        target: Path | None = None
        tmp = None
        try:
            for chunk in request_iterator:
                if target is None:
                    target = self._cached(chunk.digest, chunk.name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    expected = chunk.digest
                    tmp = tempfile.NamedTemporaryFile(dir=target.parent, delete=False)
                digest.update(chunk.data)
                tmp.write(chunk.data)
            if target is None:
                context.abort(grpc.StatusCode.INVALID_ARGUMENT, "empty upload")
            tmp.close()
            if digest.hexdigest() != expected:
                os.unlink(tmp.name)
                context.abort(grpc.StatusCode.DATA_LOSS, "uploaded data does not match its digest")
            os.replace(tmp.name, target)
        except ValueError as error:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(error))
        return pb.FileReply(path=str(target))

    def Close(self, request, context):
        with self._lock:
            chosen = [h for h in self.adapters.values()
                      if (request.handle and h.handle == request.handle) or (request.session and h.session == request.session)]
            for hosted in chosen:
                self.adapters.pop(hosted.handle, None)
                if hosted.gpu >= 0:
                    self._gpu_users[hosted.gpu] = max(0, self._gpu_users[hosted.gpu] - 1)
        for hosted in chosen:
            try:
                close = getattr(hosted.adapter, "_terminate", None)
                if close is not None:                  # isolated: stop the worker process
                    try:
                        hosted.adapter.stop()
                    finally:
                        close()
            except Exception:  # noqa: BLE001
                pass
        return pb.CloseReply(closed=len(chosen))

    def close_all(self) -> None:
        for handle in list(self.adapters):
            hosted = self.adapters.pop(handle)
            try:
                hosted.adapter.stop()
            except Exception:  # noqa: BLE001
                pass
        self.pool.shutdown(wait=False)


def _events_info(adapter: Any) -> dict[str, Any]:
    info = getattr(adapter, "events_info", None)       # process-isolated: ask the worker
    if info is not None:
        return info()
    topics = getattr(adapter, "subscribed_topics", None)
    return {"receive": callable(getattr(adapter, "receive_events", None)),
            "topics": sorted(topics) if topics is not None else None}


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("embeddyn")
    except Exception:  # noqa: BLE001
        return "dev"


class _TokenInterceptor(grpc.ServerInterceptor):
    def __init__(self, token: str) -> None:
        self.expected = f"Bearer {token}".encode()

        def deny(request, context):
            context.abort(grpc.StatusCode.UNAUTHENTICATED, "missing or wrong node token")
        self._deny = grpc.unary_unary_rpc_method_handler(deny)

    def intercept_service(self, continuation, handler_call_details):
        for key, value in handler_call_details.invocation_metadata or ():
            if key == "authorization" and hmac.compare_digest(str(value).encode(), self.expected):
                return continuation(handler_call_details)
        return self._deny


def _is_loopback(address: str) -> bool:
    host = address.rsplit(":", 1)[0].strip("[]")
    if host in ("localhost", ""):
        return host == "localhost"
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def build_server(service: NodeService, listen: str = f"127.0.0.1:{DEFAULT_PORT}", token: str | None = None,
                 tls_cert: str | None = None, tls_key: str | None = None, insecure: bool = False,
                 max_message_mb: int = 256) -> tuple[grpc.Server, int]:
    if not token and not _is_loopback(listen) and not insecure:
        raise ValueError(f"refusing to listen on {listen} without a token (set one, or pass --insecure on a "
                         "network you trust)")
    options = [("grpc.max_send_message_length", max_message_mb << 20),
               ("grpc.max_receive_message_length", max_message_mb << 20),
               ("grpc.so_reuseport", 0),
               # Clients ping every 10 s to notice a lost node; without these the server answers GOAWAY
               # "too_many_pings" and drops their step streams.
               ("grpc.keepalive_permit_without_calls", 1),
               ("grpc.http2.min_recv_ping_interval_without_data_ms", 5000),
               ("grpc.http2.max_ping_strikes", 0)]
    interceptors = [_TokenInterceptor(token)] if token else []
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=max(16, (os.cpu_count() or 4) * 4)),
                         interceptors=interceptors, options=options)
    handlers = {}
    for name, (request_class, reply_class, request_stream, reply_stream) in pb.METHODS.items():
        function = getattr(service, name)
        kind = {(False, False): grpc.unary_unary_rpc_method_handler,
                (True, False): grpc.stream_unary_rpc_method_handler,
                (True, True): grpc.stream_stream_rpc_method_handler}[(request_stream, reply_stream)]
        handlers[name] = kind(function, request_deserializer=request_class.FromString,
                              response_serializer=reply_class.SerializeToString)
    server.add_generic_rpc_handlers((grpc.method_handlers_generic_handler(pb.SERVICE, handlers),))
    if tls_cert and tls_key:
        credentials = grpc.ssl_server_credentials([(Path(tls_key).read_bytes(), Path(tls_cert).read_bytes())])
        port = server.add_secure_port(listen, credentials)
    else:
        port = server.add_insecure_port(listen)
    if port == 0:
        raise OSError(f"cannot listen on {listen}")
    return server, port


def serve(listen: str = f"127.0.0.1:{DEFAULT_PORT}", token: str | None = None, name: str | None = None,
          labels: Iterable[str] = (), cache_dir: Path | None = None, allowed_modules: Iterable[str] = ("embeddyn.",),
          tls_cert: str | None = None, tls_key: str | None = None, insecure: bool = False,
          ready=None) -> None:
    service = NodeService(name=name, labels=labels, cache_dir=cache_dir, allowed_modules=allowed_modules)
    server, port = build_server(service, listen, token, tls_cert, tls_key, insecure)
    server.start()
    if ready is not None:
        ready(port, service)
    try:
        server.wait_for_termination()
    finally:
        service.close_all()
        server.stop(grace=2)


def platform_summary() -> dict[str, Any]:
    return {"host": socket.gethostname(), "system": platform.system(), "machine": platform.machine(),
            "cpus": os.cpu_count(), "gpus": [g.to_dict() for g in list_gpus()]}
