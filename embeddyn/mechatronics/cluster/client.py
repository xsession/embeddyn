"""Client side of a cluster node: `NodeClient` (one gRPC channel) and `RemoteAdapter`, a simulator adapter whose
work happens on the node. The orchestrator treats a `RemoteAdapter` like any other adapter; with parallel
stepping it uses `step_async`, so the adapters of one instant on different nodes advance at the same time."""
from __future__ import annotations

import hashlib
import math
import os
import queue
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Mapping

import grpc

from ..adapters.base import SimulatorAdapter, StepResult
from . import protocol as pb

CHUNK = 1 << 20

# gRPC codes that mean the node (or the way to it) is gone, not that an adapter failed.
_NODE_DOWN = {grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED, grpc.StatusCode.CANCELLED,
              grpc.StatusCode.UNKNOWN}


class NodeFailure(RuntimeError):
    """A node stopped answering. `node` is its name in the project; failover can move its adapters."""

    def __init__(self, node: str, message: str) -> None:
        super().__init__(f"node {node}: {message}")
        self.node = node


def _failure(client: "NodeClient", error: Exception) -> Exception:
    if isinstance(error, grpc.RpcError):
        code = error.code() if callable(getattr(error, "code", None)) else None
        details = error.details() if callable(getattr(error, "details", None)) else str(error)
        if code in _NODE_DOWN:
            return NodeFailure(client.name, f"{code.name if code else 'error'}: {details}")
        return RuntimeError(f"{client.name}: {details}")
    return error


class NodeClient:
    def __init__(self, address: str, token: str | None = None, tls_ca: str | None = None, name: str = "",
                 timeout: float = 120.0, max_message_mb: int = 256, step_timeout: float = 30.0) -> None:
        self.address = address
        self.name = name or address
        self.timeout = timeout
        self.step_timeout = step_timeout              # a step reply later than this counts as a dead node
        options = [("grpc.max_send_message_length", max_message_mb << 20),
                   ("grpc.max_receive_message_length", max_message_mb << 20),
                   # Pings find a peer whose host vanished (no reset ever arrives); the node accepts them.
                   ("grpc.keepalive_time_ms", 10000), ("grpc.keepalive_timeout_ms", 10000),
                   ("grpc.keepalive_permit_without_calls", 1), ("grpc.http2.max_pings_without_data", 0)]
        if tls_ca is not None:
            credentials = grpc.ssl_channel_credentials(Path(tls_ca).read_bytes() if tls_ca else None)
            self.channel = grpc.secure_channel(address, credentials, options=options)
        else:
            self.channel = grpc.insecure_channel(address, options=options)
        self.metadata = (("authorization", f"Bearer {token}"),) if token else ()
        self._calls = {}
        for method, (request_class, reply_class, request_stream, reply_stream) in pb.METHODS.items():
            factory = {(False, False): self.channel.unary_unary, (True, False): self.channel.stream_unary,
                       (True, True): self.channel.stream_stream}[(request_stream, reply_stream)]
            self._calls[method] = factory(pb.method_path(method), request_serializer=request_class.SerializeToString,
                                          response_deserializer=reply_class.FromString)
        self._info = None
        self._files: dict[str, str] = {}
        self._lock = threading.Lock()
        self._stream: _StepStream | None = None

    def call(self, method: str, request, timeout: float | None = None):
        try:
            return self._calls[method](request, timeout=timeout or self.timeout, metadata=self.metadata)
        except grpc.RpcError as error:
            failure = _failure(self, error)
            if isinstance(failure, NodeFailure):
                raise failure from error
            raise

    def future(self, method: str, request, timeout: float | None = None):
        return self._calls[method].future(request, timeout=timeout or self.timeout, metadata=self.metadata)

    def stream_batch(self, batch) -> "_StreamReply":
        """Send a StepBatch on the node's step stream (opened on first use); the reply comes back in order."""
        with self._lock:
            if self._stream is None:
                self._stream = _StepStream(self)
            stream = self._stream
        return stream.send(batch)

    def _drop_stream(self, stream: "_StepStream") -> None:
        with self._lock:
            if self._stream is stream:
                self._stream = None
        stream.close()

    def info(self, refresh: bool = False):
        if self._info is None or refresh:
            self._info = self.call("Info", pb.InfoRequest(), timeout=min(self.timeout, 15.0))
        return self._info

    def ping(self) -> float:
        self.call("Close", pb.CloseRequest(), timeout=10.0)      # closes nothing: a cheap round trip
        started = time.perf_counter()
        self.call("Close", pb.CloseRequest(), timeout=10.0)
        return time.perf_counter() - started

    def upload(self, path: Path) -> str:
        """Put a file in the node's cache (once per content) and return the node's path for it."""
        path = Path(path)
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(CHUNK), b""):
                digest.update(block)
        key = digest.hexdigest()
        with self._lock:
            if key in self._files:
                return self._files[key]
        found = self.call("HasFile", pb.HasFileRequest(digest=key, name=path.name)).path
        if not found:
            def chunks():
                with path.open("rb") as handle:
                    while True:
                        block = handle.read(CHUNK)
                        yield pb.FileChunk(digest=key, name=path.name, data=block, last=not block)
                        if not block:
                            return
            found = self.call("PutFile", chunks()).path
        with self._lock:
            self._files[key] = found
        return found

    def close_session(self, session: str) -> int:
        try:
            return self.call("Close", pb.CloseRequest(session=session), timeout=30.0).closed
        except grpc.RpcError:
            return 0

    def close(self) -> None:
        if self._stream is not None:
            self._stream.close()
            self._stream = None
        self.channel.close()


class _StepStream:
    """One bidirectional StepManyStream: batches go out as they are sent, replies are read in the same order
    by a reader thread, so a node that hangs is noticed after `client.step_timeout` as well as one that dies."""

    def __init__(self, client: NodeClient) -> None:
        self.client = client
        self.requests: queue.Queue = queue.Queue()
        self.replies = client._calls["StepManyStream"](self._generate(), metadata=client.metadata)
        self.sent = 0
        self.received = 0
        self.buffer: dict[int, Any] = {}
        self.lock = threading.Lock()
        self.inbox: queue.Queue = queue.Queue()
        self.reader = threading.Thread(target=self._read, daemon=True, name=f"embeddyn-step-{client.name}")
        self.reader.start()

    def _read(self) -> None:
        try:
            for message in self.replies:
                self.inbox.put(("reply", message))
            self.inbox.put(("end", None))
        except grpc.RpcError as error:
            self.inbox.put(("error", error))
        except Exception as error:  # noqa: BLE001
            self.inbox.put(("error", error))

    def _generate(self):
        while True:
            item = self.requests.get()
            if item is None:
                return
            yield item

    def send(self, batch) -> "_StreamReply":
        with self.lock:
            number = self.sent
            self.sent += 1
        self.requests.put(batch)
        return _StreamReply(self, number)

    def reply(self, number: int):
        with self.lock:
            while number not in self.buffer:
                try:
                    kind, message = self.inbox.get(timeout=self.client.step_timeout)
                except queue.Empty:
                    self.client._drop_stream(self)
                    raise NodeFailure(self.client.name, f"no step reply within {self.client.step_timeout:g} s")
                if kind == "error":
                    self.client._drop_stream(self)
                    raise _failure(self.client, message) from message
                if kind == "end":
                    self.client._drop_stream(self)
                    raise NodeFailure(self.client.name, "step stream ended")
                self.buffer[self.received] = message
                self.received += 1
            return self.buffer.pop(number)

    def close(self) -> None:
        self.requests.put(None)
        cancel = getattr(self.replies, "cancel", None)
        if cancel is not None:
            cancel()


class _StreamReply:
    def __init__(self, stream: _StepStream, number: int) -> None:
        self.stream, self.number = stream, number

    def result(self):
        return self.stream.reply(self.number)


def info_dict(info) -> dict[str, Any]:
    return {"name": info.name, "hostname": info.hostname, "protocol": info.protocol, "version": info.version,
            "cpus": info.cpus, "memory_total": info.memory_total, "memory_available": info.memory_available,
            "gpus": [{"index": g.index, "name": g.name, "uuid": g.uuid, "memory_total": g.memory_total,
                      "memory_used": g.memory_used, "utilization": g.utilization,
                      "compute_capability": g.compute_capability} for g in info.gpus],
            "simulators": list(info.simulators), "labels": list(info.labels), "adapters": info.adapters,
            "load": info.load}


class _StepFuture:
    def __init__(self, adapter: "RemoteAdapter", future, sent: dict[str, Any]) -> None:
        self.adapter, self.future, self.sent = adapter, future, sent

    def result(self) -> StepResult:
        try:
            reply = self.future.result()
        except grpc.RpcError as error:
            self.adapter._sent = None                  # resend everything next time
            raise _failure(self.adapter.client, error) from error
        return self.adapter._reply_to_result(reply)


class _SharedBatch:
    def __init__(self, future, adapters: list["RemoteAdapter"], started: float) -> None:
        self.future, self.adapters, self.started = future, adapters, started
        self._reply = None
        self._error: Exception | None = None

    def reply(self):
        if self._error is not None:                    # every adapter of the batch gets the same failure at once
            raise self._error
        if self._reply is None:
            try:
                self._reply = self.future.result()
            except (grpc.RpcError, RuntimeError) as error:
                for adapter in self.adapters:
                    adapter._sent = None
                self._error = _failure(self.adapters[0].client, error) if isinstance(error, grpc.RpcError) else error
                raise self._error from error
            elapsed = time.perf_counter() - self.started
            for adapter in self.adapters:
                adapter.wire_seconds += elapsed / len(self.adapters)
        return self._reply


class _BatchItem:
    def __init__(self, shared: _SharedBatch, index: int) -> None:
        self.shared, self.index = shared, index

    def result(self) -> StepResult:
        reply = self.shared.reply().steps[self.index]
        return self.shared.adapters[self.index]._reply_to_result(reply)


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, float) and isinstance(b, float) and math.isnan(a) and math.isnan(b):
        return True
    return type(a) is type(b) and a == b


class RemoteAdapter(SimulatorAdapter):
    """Adapter on a cluster node, built there from `module.class_name(**kwargs)`."""

    def __init__(self, client: NodeClient, module: str, class_name: str, kwargs: Mapping[str, Any] | None = None,
                 gpu: int = -1, isolate: bool = False, session: str | None = None, instance: str = "") -> None:
        self.client = client
        self.module, self.class_name = module, class_name
        self.kwargs = dict(kwargs or {})
        self.gpu, self.isolate = gpu, isolate
        self.session = session or uuid.uuid4().hex
        self.instance = instance
        self.name = f"{instance or class_name}@{client.name}"
        self.handle: str | None = None
        self._capabilities: dict[str, bool] | None = None
        self._events_info: dict[str, Any] = {"receive": False, "topics": []}
        self._outbox: list[dict[str, Any]] = []        # events for the node, sent with the next step
        self._sent: dict[str, Any] | None = None       # inputs the node has, for sending only changes
        self.round_trips = 0
        self.wire_seconds = 0.0                        # time spent in step round trips
        self.node_seconds = 0.0                        # of which the adapter itself on the node

    def open(self) -> None:
        if self.handle is not None:
            return
        reply = self.client.call("Open", pb.OpenRequest(
            module=self.module, class_name=self.class_name, kwargs_json=pb.dumps(self.kwargs), gpu=self.gpu,
            isolate=self.isolate, name=self.instance, session=self.session))
        self.handle = reply.handle
        if reply.name:                                 # recorded events name their source like a local run
            self.name = reply.name
        self._capabilities = pb.loads(reply.capabilities_json) or {}
        self._events_info = pb.loads(reply.events_json) or {"receive": False, "topics": []}

    def _call(self, command: str, **payload: Any) -> Any:
        self.open()
        try:
            reply = self.client.call("Call", pb.CallRequest(handle=self.handle, command=command,
                                                            payload_json=pb.dumps(payload)))
        except grpc.RpcError as error:
            raise RuntimeError(f"{command} of {self.name}: {error.details()}") from error
        return pb.loads(reply.result_json)

    # -- SimulatorAdapter ---------------------------------------------------------------------------------------------
    def prepare(self, context: Mapping[str, Any]) -> None:
        self._call("prepare", context=dict(context))

    def start(self, initial_signals: Mapping[str, float]) -> None:
        signals = dict(initial_signals)
        self._call("start", signals=signals)
        self._sent = dict(signals)

    def _request(self, time_seconds: float, step_seconds: float, inputs: Mapping[str, Any]):
        request = pb.StepRequest(handle=self.handle, time_seconds=time_seconds, step_seconds=step_seconds)
        if self._sent is None:
            changed, request.full = dict(inputs), True
        else:
            changed = {k: v for k, v in inputs.items() if k not in self._sent or not _same(self._sent[k], v)}
            removed = [k for k in self._sent if k not in inputs]
            request.removed.extend(removed)
        numbers, other = pb.split_values(changed)
        request.inputs.update(numbers)
        if other:
            request.inputs_json = pb.dumps(other)
        if self._outbox:
            request.events_json = pb.dumps(self._outbox)
            self._outbox = []
        self._sent = dict(inputs)
        return request

    def _reply_to_result(self, reply) -> StepResult:
        outputs = pb.join_values(reply.outputs, reply.outputs_json)
        self.node_seconds += reply.wall_seconds
        return StepResult(outputs, pb.loads(reply.diagnostics_json))

    def step(self, time_seconds: float, step_seconds: float, inputs: Mapping[str, Any]) -> StepResult:
        return RemoteAdapter.step_batch([(self, time_seconds, step_seconds, inputs)])[0].result()

    def step_async(self, time_seconds: float, step_seconds: float, inputs: Mapping[str, Any]) -> _StepFuture:
        self.open()
        request = self._request(time_seconds, step_seconds, inputs)
        started = time.perf_counter()
        future = self.client.future("Step", request)
        self.round_trips += 1
        future.add_done_callback(lambda _: self._account(started))
        return _StepFuture(self, future, self._sent)

    @property
    def batch_key(self) -> int:
        """Adapters with the same key share one `StepMany` call per instant."""
        return id(self.client)

    @staticmethod
    def step_batch(items: list[tuple["RemoteAdapter", float, float, Mapping[str, Any]]]) -> list["_BatchItem"]:
        """Step several adapters of one node in one round trip on the node's step stream; the node runs them
        in parallel."""
        client = items[0][0].client
        batch = pb.StepBatch()
        for adapter, t, h, inputs in items:
            adapter.open()
            batch.steps.append(adapter._request(t, h, inputs))
            adapter.round_trips += 1
        started = time.perf_counter()
        future = client.stream_batch(batch)
        shared = _SharedBatch(future, [item[0] for item in items], started)
        return [_BatchItem(shared, index) for index in range(len(items))]

    def _account(self, started: float) -> None:
        self.wire_seconds += time.perf_counter() - started

    @property
    def subscribed_topics(self) -> set[str] | None:
        """Topics the adapter on the node takes (None: every topic); empty when it takes no events."""
        self.open()
        if not self._events_info.get("receive"):
            return set()
        topics = self._events_info.get("topics")
        return None if topics is None else set(topics)

    def receive_events(self, events: list[Any]) -> None:
        """Queue events for the node; they travel with the next step, so they cost no extra round trip."""
        if self._events_info.get("receive"):
            self._outbox.extend(pb.event_dicts(events))

    def stop(self) -> None:
        if self.handle is None:
            return
        try:
            self._call("stop")
        finally:
            try:
                self.client.call("Close", pb.CloseRequest(handle=self.handle), timeout=30.0)
            except grpc.RpcError:
                pass
            self.handle = None
            self._sent = None

    def checkpoint(self) -> object:
        return self._call("checkpoint")

    def restore(self, checkpoint: object) -> None:
        self._call("restore", state=checkpoint)

    def health(self) -> dict[str, object]:
        if self.handle is None:
            return {"name": self.name, "healthy": False, "reason": "not-open"}
        health = dict(self._call("health") or {})
        health.update({"round_trips": self.round_trips, "wire_seconds": self.wire_seconds,
                       "node_seconds": self.node_seconds})
        return health

    def capabilities(self) -> dict[str, bool]:
        if self._capabilities is None:
            self.open()
        return dict(self._capabilities or {})

    def stats(self) -> dict[str, Any]:
        return {"node": self.client.name, "gpu": self.gpu, "round_trips": self.round_trips,
                "wire_seconds": round(self.wire_seconds, 6), "node_seconds": round(self.node_seconds, 6),
                "overhead_ms_per_step": round(1000 * (self.wire_seconds - self.node_seconds) / self.round_trips, 4)
                if self.round_trips else None}


def token_from(spec: Mapping[str, Any]) -> str | None:
    """A node's token: `token_env` names an environment variable; a literal `token` is accepted but discouraged."""
    if spec.get("token_env"):
        value = os.environ.get(str(spec["token_env"]))
        if not value:
            raise ValueError(f"environment variable {spec['token_env']} (node token) is not set")
        return value
    return spec.get("token")
