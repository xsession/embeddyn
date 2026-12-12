"""Cluster nodes over gRPC, placement, parallel stepping and the GPU ensemble."""
from __future__ import annotations

import copy
import hashlib
from pathlib import Path

import numpy as np
import pytest

from embeddyn.mechatronics.adapters.gpu_ensemble import GpuEnsembleAdapter
from embeddyn.mechatronics.cluster import gpu

grpc = pytest.importorskip("grpc")
pytest.importorskip("google.protobuf")

from embeddyn.mechatronics.cluster import client as cl  # noqa: E402
from embeddyn.mechatronics.cluster import node as nd  # noqa: E402
from embeddyn.mechatronics.cluster import protocol as pb  # noqa: E402
from embeddyn.mechatronics.cluster.placement import Placer, place_adapters  # noqa: E402

TOKEN = "test-token-123"
EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "mechatronics" / "cluster" / "conveyor-hall.yaml"
needs_cuda = pytest.mark.skipif(not gpu.cuda_available(), reason="no NVIDIA GPU / driver")


@pytest.fixture
def node(tmp_path):
    service = nd.NodeService(name="n1", cache_dir=tmp_path / "cache", simulators=["python", "gpu-ensemble"])
    server, port = nd.build_server(service, "127.0.0.1:0", token=TOKEN)
    server.start()
    client = cl.NodeClient(f"127.0.0.1:{port}", token=TOKEN, name="n1")
    yield service, client, port
    client.close()
    server.stop(0)
    service.close_all()


def test_protocol_roundtrip_and_values():
    request = pb.StepRequest(handle="h", time_seconds=0.5, full=True)
    request.inputs["a"] = 1.5
    request.removed.append("gone")
    again = pb.StepRequest.FromString(request.SerializeToString())
    assert again.inputs["a"] == 1.5 and list(again.removed) == ["gone"] and again.full
    numbers, other = pb.split_values({"x": 2, "flag": True, "frame": {"id": 1}, "nan": float("nan")})
    assert numbers == {"x": 2.0} and set(other) == {"flag", "frame", "nan"}
    assert pb.join_values(numbers, pb.dumps({"flag": True}))["flag"] is True
    assert "service Node" in pb.PROTO_TEXT and set(pb.METHODS) >= {"Open", "Step", "StepMany", "PutFile"}


def test_numpy_batch_matches_closed_form():
    A, B = np.array([[-2.0]]), np.array([[2.0]])
    Ad, Bd = gpu.discretize(A, B, 0.01)
    assert Ad[0, 0] == pytest.approx(np.exp(-0.02)) and Bd[0, 0] == pytest.approx(1 - np.exp(-0.02))
    stacked_Ad, _ = gpu.discretize(np.stack([A, 2 * A]), np.stack([B, B]), 0.01)
    assert stacked_Ad[1, 0, 0] == pytest.approx(np.exp(-0.04))
    engine = gpu.NumpyBatchLTI(Ad, Bd, np.eye(1), np.zeros((1, 1)), np.zeros((3, 1)))
    y = engine.step(np.ones((3, 1)), steps=100)
    assert y[:, 0] == pytest.approx([1 - np.exp(-2.0)] * 3)


@needs_cuda
def test_cuda_kernel_matches_numpy():
    rng = np.random.default_rng(3)
    count = 5000
    A = np.array([[0, 1], [-100, -4.0]]) * (1 + 0.05 * rng.standard_normal((count, 1, 1)))
    B = np.broadcast_to(np.array([[0], [100.0]]), (count, 2, 1))
    Ad, Bd = gpu.discretize(A, B, 1e-3)
    C, D = np.array([[1.0, 0.0], [0.0, 1.0]]), np.zeros((2, 1))
    x0 = rng.standard_normal((count, 2))
    u = rng.standard_normal((count, 1))
    for device in range(gpu.CudaDriver().device_count()):
        cuda, ref = gpu.CudaBatchLTI(Ad, Bd, C, D, x0, device=device), gpu.NumpyBatchLTI(Ad, Bd, C, D, x0)
        try:
            for _ in range(5):
                yc, yn = cuda.step(u, steps=7), ref.step(u, steps=7)
            assert np.allclose(yc, yn, rtol=1e-12, atol=1e-12)
            assert np.allclose(cuda.state(), ref.state(), rtol=1e-12, atol=1e-12)
        finally:
            cuda.close()


def test_gpu_ensemble_statistics_and_checkpoint():
    def make():
        return GpuEnsembleAdapter(A=[[-10.0]], B=[[10.0]], C=[[1.0]], count=400, spread={"A": 0.1}, seed=4,
                                  substep=1e-3, device="numpy", inputs=["u"],
                                  outputs={"m": {"output": 0, "stat": "mean"}, "lo": {"stat": "min"},
                                           "hi": {"stat": "max"}, "p50": {"stat": "p50"},
                                           "first": {"stat": "instance", "instance": 0}})
    a = make()
    a.start({})
    for k in range(1, 11):
        r = a.step(k * 0.01, 0.01, {"u": 1.0})
    assert r.outputs["lo"] <= r.outputs["p50"] <= r.outputs["hi"] and 0.5 < r.outputs["m"] < 1.0
    state = a.checkpoint()
    b = make()
    b.restore(state)
    assert b.step(0.11, 0.01, {"u": 1.0}).outputs == a.step(0.11, 0.01, {"u": 1.0}).outputs
    with pytest.raises(ValueError):
        a.step(0.12, 0.0105, {"u": 1.0})                # not a multiple of the substep


def test_node_rejects_wrong_token_and_foreign_modules(node):
    service, client, port = node
    bad = cl.NodeClient(f"127.0.0.1:{port}", token="wrong")
    with pytest.raises(grpc.RpcError) as error:
        bad.info()
    assert error.value.code() == grpc.StatusCode.UNAUTHENTICATED
    bad.close()
    with pytest.raises(grpc.RpcError) as error:
        cl.RemoteAdapter(client, "os", "system", {}).open()
    assert error.value.code() == grpc.StatusCode.PERMISSION_DENIED
    with pytest.raises(ValueError):
        nd.build_server(nd.NodeService(name="x", simulators=[]), "0.0.0.0:0")


def test_remote_adapter_steps_with_changed_inputs_only(node):
    service, client, _ = node
    remote = cl.RemoteAdapter(client, "embeddyn.mechatronics.adapters.gpu_ensemble", "GpuEnsembleAdapter",
                              {"A": [[-5.0]], "B": [[5.0]], "count": 10, "device": "numpy", "inputs": ["u"],
                               "outputs": {"y": {"stat": "mean"}}}, instance="e")
    local = GpuEnsembleAdapter(A=[[-5.0]], B=[[5.0]], count=10, device="numpy", inputs=["u"],
                               outputs={"y": {"stat": "mean"}})
    remote.start({"u": 0.0})
    for k in range(1, 6):
        inputs = {"u": 1.0, "unused": float(k % 2), **({"extra": "text"} if k < 3 else {})}
        assert remote.step(k * 0.01, 0.01, inputs).outputs == local.step(k * 0.01, 0.01, inputs).outputs
    hosted = next(iter(service.adapters.values()))
    assert "extra" not in hosted.inputs and hosted.inputs["unused"] == 1.0
    assert remote.health()["node"] == "n1"
    remote.stop()
    assert not service.adapters


def test_file_upload_is_content_addressed(node, tmp_path):
    service, client, _ = node
    source = tmp_path / "plant.py"
    source.write_text("x = 1\n")
    path = client.upload(source)
    assert Path(path).read_text() == "x = 1\n"
    assert hashlib.sha256(b"x = 1\n").hexdigest() in path
    assert client.call("HasFile", pb.HasFileRequest(digest=hashlib.sha256(b"x = 1\n").hexdigest(), name="plant.py")).path == path


def test_placer_spreads_gpus_by_uuid_and_honours_requirements():
    class Fake:
        def __init__(self, info):
            self._info = info

        def info(self):
            return self._info

    def info(name, gpus, simulators=("python",), labels=()):
        message = pb.NodeInfo(name=name, cpus=8, memory_available=8 << 30)
        for index, uuid in gpus:
            message.gpus.add(index=index, name="gpu", uuid=uuid, memory_total=1 << 30)
        message.simulators.extend(simulators)
        message.labels.extend(labels)
        return message

    shared = [(0, "GPU-a"), (1, "GPU-b")]               # two nodes on one machine see the same GPUs
    placer = Placer({"a": Fake(info("a", shared)), "b": Fake(info("b", shared, labels=("fast",)))})
    first = placer.place("f1", {"node": "a", "gpu": "auto"}, "local", "gpu-ensemble")
    second = placer.place("f2", {"node": "b", "gpu": "auto"}, "local", "gpu-ensemble")
    assert {first.gpu, second.gpu} == {0, 1} and not first.isolate
    assert placer.place("p", {"node": "auto", "requires": {"labels": ["fast"]}}, "local", "python").node == "b"
    assert placer.place("q", {}, "local", "python").node == "local"
    with pytest.raises(ValueError):
        placer.place("r", {"node": "auto", "requires": {"simulators": ["renode"]}}, "local", "python")
    with pytest.raises(ValueError):
        placer.place("s", {"node": "nowhere"}, "local", "python")


def _run(raw, root, mutate=None):
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    project = MechatronicProject.from_mapping(raw, root, "hall")
    adapters = build_adapters(project)
    adapters, session = place_adapters(project, adapters)
    try:
        rows = CoSimulationOrchestrator(project, adapters).run()
    finally:
        if session is not None:
            report = session.report()
            session.close()
        else:
            report = None
    return rows[-1], report


def test_cluster_run_matches_local_parallel_run(tmp_path, monkeypatch):
    import yaml
    raw = yaml.safe_load(EXAMPLE.read_text())
    raw["duration_seconds"] = 0.05
    for spec in raw["instances"].values():          # CPU backend so the test runs without a GPU too
        if spec["options"].get("backend") == "gpu-ensemble":
            spec["options"]["count"] = 200
            spec["options"]["device"] = "numpy"
    local = copy.deepcopy(raw)
    local.pop("cluster")
    local["scheduler"] = {"parallel": True}
    expected, _ = _run(local, EXAMPLE.parent)

    services, servers = [], []
    nodes = {}
    for name in ("a", "b"):
        service = nd.NodeService(name=name, cache_dir=tmp_path / name, simulators=["python", "gpu-ensemble"])
        server, port = nd.build_server(service, "127.0.0.1:0", token=TOKEN)
        server.start()
        services.append(service)
        servers.append(server)
        nodes[name] = {"address": f"127.0.0.1:{port}", "token_env": "TEST_NODE_TOKEN"}
    monkeypatch.setenv("TEST_NODE_TOKEN", TOKEN)
    raw["cluster"]["nodes"] = nodes
    try:
        final, report = _run(raw, EXAMPLE.parent)
    finally:
        for server, service in zip(servers, services):
            server.stop(0)
            service.close_all()
    for key, value in expected.items():
        if isinstance(value, float):
            assert final[key] == pytest.approx(value, rel=1e-12, abs=1e-15), key   # numpy may round the last bit
    assert report["line1"]["node"] == "a" and report["line3"]["node"] == "b" and report["supervisor"]["node"] == "local"
    assert report["line1"]["round_trips"] == 50
    # the plant file was staged to the nodes (stage_files: true)
    assert any(p.name == "line_plants.py" for p in (tmp_path / "a").rglob("*.py"))


def test_event_traffic_crosses_nodes_unchanged(tmp_path, monkeypatch):
    """The CANopen/BLE/Wi-Fi example with its boards on two nodes: same frames, same order, same end state."""
    import yaml
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator

    example = EXAMPLE.parents[1] / "multiboard-canopen-ble.yaml"
    raw = yaml.safe_load(example.read_text())
    raw["duration_seconds"] = 0.3
    raw.setdefault("scheduler", {})["parallel"] = True

    def run(document):
        project = MechatronicProject.from_mapping(copy.deepcopy(document), example.parent, "multiboard")
        adapters, session = place_adapters(project, build_adapters(project))
        try:
            rows = CoSimulationOrchestrator(project, adapters).run()
        finally:
            if session is not None:
                session.close()
        events = [(e["time_seconds"], e["topic"], e["source"], yaml.safe_dump(e["payload"]))
                  for r in rows for e in r.get("__events__", [])]
        return rows[-1], events

    expected_final, expected_events = run(raw)
    servers, nodes = [], {}
    for name in ("a", "b"):
        service = nd.NodeService(name=name, cache_dir=tmp_path / name, simulators=["python"])
        server, port = nd.build_server(service, "127.0.0.1:0", token=TOKEN)
        server.start()
        servers.append((server, service))
        nodes[name] = {"address": f"127.0.0.1:{port}", "token_env": "TEST_NODE_TOKEN"}
    monkeypatch.setenv("TEST_NODE_TOKEN", TOKEN)
    raw["cluster"] = {"nodes": nodes}
    placement = {"master": "a", "axis": "a", "can": "b", "sensor": "b", "gateway": "b"}
    for name, node_name in placement.items():
        raw["instances"][name]["placement"] = {"node": node_name}
    try:
        final, events = run(raw)
    finally:
        for server, service in servers:
            server.stop(0)
            service.close_all()
    assert len(expected_events) > 200
    assert events == expected_events
    assert {k: v for k, v in final.items() if k != "__events__"} == \
        {k: v for k, v in expected_final.items() if k != "__events__"}


def test_cluster_run_resumes_from_checkpoint(tmp_path, monkeypatch):
    import yaml
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    from embeddyn.mechatronics.runtime import CheckpointManager

    raw = yaml.safe_load(EXAMPLE.read_text())
    raw["duration_seconds"] = 0.04
    for spec in raw["instances"].values():
        if spec["options"].get("backend") == "gpu-ensemble":
            spec["options"].update(count=100, device="numpy")
    servers, nodes = [], {}
    for name in ("a", "b"):
        service = nd.NodeService(name=name, cache_dir=tmp_path / name, simulators=["python", "gpu-ensemble"])
        server, port = nd.build_server(service, "127.0.0.1:0", token=TOKEN)
        server.start()
        servers.append((server, service))
        nodes[name] = {"address": f"127.0.0.1:{port}", "token_env": "TEST_NODE_TOKEN"}
    monkeypatch.setenv("TEST_NODE_TOKEN", TOKEN)
    raw["cluster"]["nodes"] = nodes

    def run(**kwargs):
        project = MechatronicProject.from_mapping(copy.deepcopy(raw), EXAMPLE.parent, "hall")
        adapters, session = place_adapters(project, build_adapters(project))
        try:
            return CoSimulationOrchestrator(project, adapters).run(**kwargs)[-1]
        finally:
            session.close()

    try:
        manager = CheckpointManager(tmp_path / "checkpoints")
        full = run(checkpoint_manager=manager, checkpoint_interval_seconds=0.02)
        checkpoint = sorted((tmp_path / "checkpoints").glob("*.json"))[0]
        resumed = run(resume_from=checkpoint)
    finally:
        for server, service in servers:
            server.stop(0)
            service.close_all()
    assert {k: v for k, v in resumed.items() if isinstance(v, float)} == \
        {k: v for k, v in full.items() if isinstance(v, float)}


@pytest.mark.parametrize("target", ["auto", "local"])
def test_node_failover_moves_instances_and_matches(tmp_path, monkeypatch, target):
    """Node b dies mid-run: its instances move (to node a, or into this process), the run rolls back to the last
    capture and replays; the rows come out once each and equal an undisturbed run."""
    import yaml
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator

    raw = yaml.safe_load(EXAMPLE.read_text())
    raw["duration_seconds"] = 0.06
    for spec in raw["instances"].values():
        if spec["options"].get("backend") == "gpu-ensemble":
            spec["options"].update(count=100, device="numpy")

    def project(document):
        return MechatronicProject.from_mapping(copy.deepcopy(document), EXAMPLE.parent, "hall")

    local = copy.deepcopy(raw)
    local.pop("cluster")
    local["scheduler"] = {"parallel": True}
    reference = CoSimulationOrchestrator(project(local), build_adapters(project(local))).run()

    servers = {}
    nodes = {}
    for name in ("a", "b"):
        service = nd.NodeService(name=name, cache_dir=tmp_path / name, simulators=["python", "gpu-ensemble"])
        server, port = nd.build_server(service, "127.0.0.1:0", token=TOKEN)
        server.start()
        servers[name] = (server, service)
        nodes[name] = {"address": f"127.0.0.1:{port}", "token_env": "TEST_NODE_TOKEN", "step_timeout": 2}
    monkeypatch.setenv("TEST_NODE_TOKEN", TOKEN)
    raw["cluster"]["nodes"] = nodes
    raw["cluster"]["failover"] = {"interval_steps": 20, "to": target}
    placed_project = project(raw)
    adapters, session = place_adapters(placed_project, build_adapters(placed_project))
    on_b = sorted(name for name, a in session.assignments.items() if a.node == "b")
    assert on_b
    orchestrator = CoSimulationOrchestrator(placed_project, adapters)
    rows = []
    try:
        for row in orchestrator.iterate():
            rows.append(row)
            if len(rows) == 31:                        # between captures at steps 20 and 40
                servers["b"][0].stop(0)
                servers["b"][1].close_all()
    finally:
        session.close()
        servers["a"][0].stop(0)
        servers["a"][1].close_all()
    assert len(orchestrator.failovers) == 1
    record = orchestrator.failovers[0]
    assert record["node"] == "b" and record["rolled_back_to"] == pytest.approx(0.02)
    assert {session.assignments[name].node for name in on_b} == {"a" if target == "auto" else "local"}
    assert [r["time"] for r in rows] == [r["time"] for r in reference]
    for got, want in zip(rows, reference):
        for key, value in want.items():
            if isinstance(value, float):
                assert got[key] == pytest.approx(value, rel=1e-12, abs=1e-12), key
    assert session.report()["__failover__"][0]["node"] == "b"
