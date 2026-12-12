"""Run one co-simulation across several machines and their GPUs.

Each machine runs a node (`embeddyn mechatronics cluster node`), a gRPC server that hosts simulator adapters. A
project's `cluster:` section lists the nodes, and each simulator instance's `placement:` says where it runs
(see `placement.py`). The run itself stays in one process: it steps the remote adapters through `RemoteAdapter`
proxies, in parallel when several are due at the same instant. `gpu.py` lists GPUs and holds a CUDA backend that
needs only the NVIDIA driver.

gRPC (`grpcio`, `protobuf`) is imported only when a cluster is used: `pip install "embeddyn[cluster]"`.
"""
from .gpu import GpuDevice, list_gpus

__all__ = ["GpuDevice", "list_gpus"]
