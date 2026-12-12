# One system across several servers and GPUs

A large system, such as a hall of production lines, a vehicle network or a fleet of drives, can outgrow one machine:
too many emulated MCUs, plants or Monte Carlo copies for its cores, memory or GPU. embeddyn can spread **one**
co-simulation over several machines. Each machine runs a **node**, a gRPC server that hosts simulator adapters.
The run stays on one machine, where the couplings, signals, events and telemetry live. It steps the adapters on
the nodes over the network, and steps everything due at the same instant at the same time.

This is different from [running many simulations in parallel](parallel-runs.md), where independent runs share out
CPU cores.

```mermaid
flowchart LR
  run["embeddyn mechatronics run<br/>(couplings, signals, telemetry)"]
  run -- "gRPC stream, one batch per instant" --> a["node a<br/>Renode, Python plants"]
  run -- "gRPC stream, one batch per instant" --> b["node b<br/>GPU ensembles on 2 GPUs"]
  run -- in process --> s["local instances"]
```

## 1. Start a node on every machine

```bash
pip install "embeddyn[cluster]"                   # grpcio + protobuf
export EMBEDDYN_NODE_TOKEN=$(openssl rand -hex 16)   # the same token on every node and on the machine that runs
embeddyn mechatronics cluster node --listen 0.0.0.0:50551 --name rack1 --label fast
```

The node prints its name, address, GPUs and the simulators it found (Renode from `RENODE_BIN` or `PATH`, ngspice,
Webots, MuJoCo, FMI, CUDA). It refuses to listen beyond loopback without a token. Add
`--tls-cert/--tls-key` for TLS. Use `--allow-module` to accept adapter classes from modules other than `embeddyn.`.

!!! warning "A node runs code for whoever holds its token"
    Adapters such as the Python plant execute code from the project. Treat the token like an SSH key, keep nodes
    on a private network or behind TLS, and give each cluster its own token.

## 2. Describe the cluster in the project

```yaml
cluster:
  nodes:
    rack1:   {address: "10.0.0.11:50551", token_env: EMBEDDYN_NODE_TOKEN, step_timeout: 30}
    gpu-box: {address: "10.0.0.20:50551", token_env: EMBEDDYN_NODE_TOKEN, tls_ca: certs/ca.pem}
  parallel: true          # default once there are nodes
  default_node: local     # instances without placement: local, auto or a node name
  stage_files: auto       # upload referenced files to nodes on other hosts
  failover: {interval_steps: 100, to: auto, max_failovers: 3}   # on by default; false turns it off

instances:
  ecu1:
    domain: firmware
    placement: {node: rack1, kwargs: {renode: /opt/renode/renode}}    # the node's own paths
    options: {backend: renode, ...}
  fleet:
    domain: mechanical
    placement: {node: auto, gpu: auto, requires: {simulators: [cuda]}}
    options: {backend: gpu-ensemble, count: 50000, ...}
```

| `placement` key | Meaning |
|---|---|
| `node` | `local` (this process), `auto` (the least loaded node that meets `requires`), or a node name |
| `gpu` | `auto` (the node GPU with the fewest instances, then the most free memory), `none`, or an index as `nvidia-smi` numbers it |
| `isolate` | run the adapter in its own process on the node. This is the default for GPU adapters that cannot pick a device themselves, which then see only their GPU through `CUDA_VISIBLE_DEVICES` |
| `requires` | for `node: auto`: `simulators`, `labels`, `gpu: true`, `min_memory_gb` |
| `kwargs` | constructor arguments that differ on the node (executables, install paths) |
| `weight` | how much load the instance adds when spreading `auto` instances (default 1) |

Events reach adapters on nodes as they reach local ones. CAN frames, radio packets and UART traffic travel with
the next step message, so they cost no extra round trip. The CANopen/BLE/Wi-Fi example with its boards spread
over two nodes records the same frames, in the same order, as a local run.

Files that the adapters' arguments name (firmware ELFs, netlists, FMUs, single-file Python plants) are uploaded once
per content and kept in the node's cache by SHA-256. Installed tools (Renode, ngspice, Webots) must exist on the node;
point at them with `placement.kwargs`.

Check the nodes and where each instance would go before running:

```bash
embeddyn mechatronics cluster info project.yaml --place
embeddyn mechatronics run project.yaml
```

The run's summary gains a `cluster` section: node and GPU per instance, round trips, and time spent on the node
compared with time spent on the wire.

## 3. GPU ensembles

The `gpu-ensemble` backend advances thousands of copies of a linear plant (`dx/dt = A x + B u`, `y = C x + D u`), each
with its own parameter spread, one per GPU thread. Its kernel is PTX that the NVIDIA driver compiles when it is
loaded, so it needs no CUDA toolkit, CuPy or PyTorch. Without a GPU it runs the same arithmetic in numpy. The
project sees statistics over the copies:

```yaml
fleet:
  domain: mechanical
  options:
    backend: gpu-ensemble
    count: 50000
    A: [[0, 1], [-400, -12]]
    B: [[0], [400]]
    C: [[1, 0]]
    spread: {A: 0.05}            # relative standard deviation per entry, seeded
    seed: 1
    substep: 1.0e-4
    device: auto                 # auto, cuda, numpy or a GPU index
    inputs: [motor.command]
    outputs:
      fleet.position_mean: {output: 0, stat: mean}
      fleet.position_p99:  {output: 0, stat: p99}
      fleet.position_0:    {output: 0, stat: instance, instance: 0}
```

Statistics: `mean`, `std`, `min`, `max`, `pNN` (any percentile) and `instance`. Other GPU code (MuJoCo MJX, PyTorch
models in a Python plant) runs on a node with `placement: {gpu: auto}`. The node gives it its own process with only
that GPU visible.

## Node failover

A node that stops answering does not end the run. Its instances move to another node, and the whole run rolls
back to its last capture and continues.

- **Detection.** A crashed node is noticed at once, because its connection resets. A node that hangs (a frozen
  host, a stopped process) is noticed when a step reply takes longer than the node's `step_timeout` (30 s by
  default), or when the 10 s keepalive pings go unanswered.
- **Capture.** Every `interval_steps` macro steps (100 by default), the run keeps the complete state in memory:
  every adapter's checkpoint, the signals and their history, pending events, fault and medium state. That costs
  one checkpoint call per remote adapter per capture, and bounds how much is replayed.
- **Moving.** With `to: auto`, each instance of the lost node is placed again on a surviving node that meets its
  `requires`, GPUs included; if none fits, it runs in this process. `to: local` always brings them here, and a
  node name sends them there.
- **Replay.** Every adapter, not only the moved ones, is restored to the capture, and the steps since then run
  again. The run is deterministic, so they come out the same. Rows, telemetry and recorded events of steps that
  were already reported are not written twice.

The run's `cluster` report lists each failover under `__failover__`: the node, when it was lost, the time rolled
back to, and where the instances went. After `max_failovers` (3) the next failure ends the run.

Failover needs every adapter in the run to support checkpoints: Python plants, MuJoCo, GPU ensembles, the
mocks, and FMUs that can save their state do. If one does not, the report says `failover off: <instances> cannot checkpoint`, and a lost node
fails the run as before.

Measured with the conveyor-hall example and node `b` killed half-way (two node processes on this laptop):

| How node `b` was lost | noticed by | run held up by | final values against a local run |
|---|---|---|---|
| `kill -9` (crash) | connection reset | 0.8 s | identical |
| `kill -STOP` (hang), `step_timeout: 3` | step timeout | 3.8 s | identical |

## Determinism

With `parallel: true`, the instances due at the same instant step concurrently. Each sees the signal values from
before that instant: a Jacobi step, where the sequential default is Gauss–Seidel. Outputs are applied in schedule
order, so a run gives the same result whatever the network or node speed, and a cluster run equals a local run
with `scheduler: {parallel: true}`. The test suite checks this on the example below (to the last bit of a
percentile).

A coupling between two instances that step at the same instant therefore lags by one step in parallel mode. Where
that matters, give the faster loop its own smaller step (`step:` on the instance); the multirate schedule then
orders the activations.

## Example and measurements

`examples/mechatronics/cluster/conveyor-hall.yaml` runs four conveyor lines (Python plants) on nodes `a` and `b`,
two fleets of 20,000 drives as GPU ensembles (one per node, on different GPUs), and the supervisor locally. These
figures are the best of three runs on one laptop (12 threads, GTX 1050 Ti and Tesla V100), with both nodes on
loopback:

| Case (1 ms macro step) | local, parallel | cluster, 2 nodes |
|---|---|---|
| light lines (10 RK4 substeps per step) | 3.2 ms per step | 3.2 ms per step |
| heavy lines (100 RK4 substeps per step) | 6.0 ms per step | 5.0 ms per step |

Each node keeps one bidirectional gRPC stream open (`StepManyStream`), and all its adapters due at an instant
travel in one message. A round trip costs about 0.3 ms on loopback, once per node and instant, not once per
adapter. On a single machine the nodes share its cores and GPUs, so a cluster there mostly costs nothing and gains
little. It pays off when the adapters of one instant need more cores, memory or GPUs than one machine has, or
more than one Python interpreter can give: plants on different nodes, or with `isolate: true`, do not share a
GIL. On the V100, a 100,000-instance ensemble takes about 2 ms per step: 0.8 ms in the kernel, the rest in
statistics.

## Limits

- Failover moves the instances of a lost node; it does not recover this process. If the machine running
  `embeddyn mechatronics run` fails, resume from a checkpoint file (`--checkpoint-interval`, then
  `--resume-from`). Remote adapters checkpoint like local ones.
- A run with adapters that cannot checkpoint (Renode machines, for one) has no failover.
- Python plants are staged as single files. Plants that import their own modules need them installed on the node.
- Real time: the round trip sets a floor on the macro step. Below about 1 ms, keep tightly coupled loops on one
  node or local.
