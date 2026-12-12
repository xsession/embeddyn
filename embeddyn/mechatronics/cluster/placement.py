"""Placing the simulator instances of a project on cluster nodes and their GPUs.

```yaml
cluster:
  nodes:
    rack1: {address: "10.0.0.11:50551", token_env: EMBEDDYN_NODE_TOKEN}
    gpu-box: {address: "10.0.0.20:50551", token_env: EMBEDDYN_NODE_TOKEN, tls_ca: certs/ca.pem}
  parallel: true          # instances due at the same instant step concurrently (default true with nodes)
  default_node: local     # where instances without `placement` run: local (this process), auto or a node name
  stage_files: auto       # upload referenced files to nodes on other hosts (auto), always (true) or never (false)

instances:
  ecu1:  {domain: firmware, placement: {node: rack1}, ...}
  fleet: {domain: mechanical, placement: {node: auto, gpu: auto, requires: {simulators: [cuda]}}, ...}
```

`placement` keys: `node` (local, auto or a node name), `gpu` (auto, none or an index on that node), `isolate`
(own process on the node; implied by a GPU), `requires` (`simulators`, `labels`, `gpu: true`, `min_memory_gb`) for
`node: auto`, and `kwargs` (constructor arguments that differ on the node, such as paths to its Renode).
"""
from __future__ import annotations

import socket
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from .client import NodeClient, RemoteAdapter, info_dict, token_from


@dataclass
class Assignment:
    instance: str
    node: str                    # "local" or a node name
    gpu: int = -1
    isolate: bool = False


@dataclass
class ClusterSession:
    """The node connections of one run; `close()` drops every adapter the run left on the nodes."""
    clients: dict[str, NodeClient] = field(default_factory=dict)
    session: str = field(default_factory=lambda: uuid.uuid4().hex)
    assignments: dict[str, Assignment] = field(default_factory=dict)
    adapters: dict[str, Any] = field(default_factory=dict)

    def report(self) -> dict[str, Any]:
        result = {}
        for name, assignment in self.assignments.items():
            entry: dict[str, Any] = {"node": assignment.node, "gpu": assignment.gpu, "isolate": assignment.isolate}
            adapter = self.adapters.get(name)
            if isinstance(adapter, RemoteAdapter):
                entry.update(adapter.stats())
            result[name] = entry
        return result

    def close(self) -> None:
        for client in self.clients.values():
            client.close_session(self.session)
            client.close()
        self.clients.clear()


def connect_nodes(cluster: Mapping[str, Any], root: Path | None = None) -> dict[str, NodeClient]:
    clients = {}
    for name, spec in dict(cluster.get("nodes") or {}).items():
        spec = dict(spec or {}) if not isinstance(spec, str) else {"address": spec}
        if "address" not in spec:
            raise ValueError(f"cluster node {name} needs an address (host:port)")
        tls_ca = spec.get("tls_ca")
        if tls_ca and root is not None and not Path(tls_ca).is_absolute():
            tls_ca = str(root / tls_ca)
        if spec.get("tls") and tls_ca is None:
            tls_ca = ""                                  # TLS with the system's root certificates
        clients[name] = NodeClient(str(spec["address"]), token=token_from(spec), tls_ca=tls_ca, name=name,
                                   timeout=float(spec.get("timeout", 120.0)))
    return clients


def _requirements_met(info: dict[str, Any], requires: Mapping[str, Any], wants_gpu: bool) -> bool:
    if not set(requires.get("simulators") or ()).issubset(info["simulators"]):
        return False
    if not set(requires.get("labels") or ()).issubset(info["labels"]):
        return False
    if (requires.get("gpu") or wants_gpu) and not info["gpus"]:
        return False
    min_memory = requires.get("min_memory_gb")
    if min_memory and info["memory_available"] < float(min_memory) * (1 << 30):
        return False
    return True


class Placer:
    """Deterministic placement: explicit nodes first, then `auto` instances on the least loaded suitable node,
    GPUs spread over each node's devices by how many instances already use them, then by free memory."""

    def __init__(self, clients: Mapping[str, NodeClient]) -> None:
        self.clients = dict(clients)
        self.infos = {name: info_dict(client.info()) for name, client in self.clients.items()}
        self.node_load = {name: 0.0 for name in self.clients}
        self.gpu_users: dict[tuple[str, Any], int] = {}

    def _pick_node(self, requires: Mapping[str, Any], wants_gpu: bool, instance: str) -> str:
        candidates = [name for name, info in self.infos.items() if _requirements_met(info, requires, wants_gpu)]
        if not candidates:
            raise ValueError(f"no cluster node meets the placement requirements of {instance}: {dict(requires)}")
        return min(candidates, key=lambda name: ((self.node_load[name] + self.infos[name]["load"])
                                                 / max(1, self.infos[name]["cpus"]), name))

    def _pick_gpu(self, node: str, instance: str) -> int:
        gpus = self.infos[node]["gpus"]
        if not gpus:
            raise ValueError(f"{instance}: node {node} has no GPU")
        best = min(gpus, key=lambda g: (self.gpu_users.get(self._gpu_key(node, g["index"]), 0),
                                        g["memory_used"] - g["memory_total"], g["index"]))
        return int(best["index"])

    def _gpu_key(self, node: str, index: int) -> tuple[str, Any]:
        """GPUs are told apart by UUID, so nodes sharing a machine (or a GPU) do not crowd onto the same one."""
        for gpu in self.infos[node]["gpus"]:
            if gpu["index"] == index and gpu.get("uuid"):
                return ("uuid", gpu["uuid"])
        return (node, index)

    def place(self, instance: str, placement: Mapping[str, Any], default_node: str, backend: str) -> Assignment:
        node = str(placement.get("node", default_node))
        gpu_spec = placement.get("gpu", "auto" if backend == "gpu-ensemble" else "none")
        wants_gpu = gpu_spec not in ("none", None, False, -1)
        if node == "local":
            return Assignment(instance, "local")
        requires = dict(placement.get("requires") or {})
        if node == "auto":
            node = self._pick_node(requires, wants_gpu and gpu_spec != "auto", instance)
        elif node not in self.clients:
            raise ValueError(f"{instance}: unknown cluster node {node} (known: {', '.join(self.clients) or 'none'})")
        gpu = -1
        if gpu_spec == "auto":
            gpu = self._pick_gpu(node, instance) if self.infos[node]["gpus"] else -1
        elif wants_gpu:
            gpu = int(gpu_spec)
            if gpu not in {g["index"] for g in self.infos[node]["gpus"]}:
                raise ValueError(f"{instance}: node {node} has no GPU {gpu}")
        if gpu >= 0:
            key = self._gpu_key(node, gpu)
            self.gpu_users[key] = self.gpu_users.get(key, 0) + 1
        self.node_load[node] += float(placement.get("weight", 1.0))
        # A GPU adapter gets its own process (CUDA_VISIBLE_DEVICES) unless it picks the device itself.
        isolate = placement.get("isolate", gpu >= 0 and backend != "gpu-ensemble")
        return Assignment(instance, node, gpu, bool(isolate))


def _stage(value: Any, client: NodeClient, root: Path, key: str = "") -> Any:
    """Upload files the constructor arguments name and point the arguments at the node's copies."""
    if isinstance(value, dict):
        return {k: _stage(v, client, root, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_stage(v, client, root, key) for v in value]
    if isinstance(value, str) and value:
        if key == "model" and ":" in value and value.rsplit(":", 1)[0].endswith(".py"):
            location, class_name = value.rsplit(":", 1)
            path = Path(location) if Path(location).is_absolute() else root / location
            if path.is_file():
                return f"{client.upload(path)}:{class_name}"
            return value
        try:
            path = Path(value)
            if path.is_absolute() and path.is_file():
                return client.upload(path)
        except (OSError, ValueError):
            return value
    return value


def _same_host(client: NodeClient) -> bool:
    return client.info().hostname == socket.gethostname()


def place_adapters(project, adapters, mock: bool = False):
    """Replace the adapters of instances placed on nodes with `RemoteAdapter`s. Returns (adapters, session);
    the session is None for a project without a `cluster:` section."""
    cluster = dict(getattr(project, "cluster", {}) or {})
    if not cluster.get("nodes"):
        return adapters, None
    from ..factory import worker_spec
    from ..runtime import InstanceMap
    session = ClusterSession(clients=connect_nodes(cluster, project.root))
    try:
        placer = Placer(session.clients)
        default_node = str(cluster.get("default_node", "local"))
        stage_policy = cluster.get("stage_files", "auto")
        configs = project.simulator_instances()
        placed = InstanceMap()
        for name, adapter in adapters.items():
            cfg = configs[name]
            backend = str(cfg.options.get("backend", "mock" if mock else "auto")).lower()
            assignment = placer.place(name, cfg.placement, default_node, backend)
            session.assignments[name] = assignment
            if assignment.node == "local":
                placed[name] = adapter
                continue
            client = session.clients[assignment.node]
            spec = worker_spec(project, cfg, adapter)
            kwargs = dict(spec.kwargs)
            stage = stage_policy is True or (stage_policy == "auto" and not _same_host(client))
            if stage:
                kwargs = _stage(kwargs, client, project.root)
            kwargs.update(dict(cfg.placement.get("kwargs") or {}))
            remote = RemoteAdapter(client, spec.module, spec.class_name, kwargs, gpu=assignment.gpu,
                                   isolate=assignment.isolate, session=session.session, instance=name)
            placed[name] = remote
            session.adapters[name] = remote
        if "parallel" not in cluster and project.scheduler is not None and not project.scheduler.parallel:
            from dataclasses import replace
            project.scheduler = replace(project.scheduler, parallel=True)
        return placed, session
    except Exception:
        session.close()
        raise
