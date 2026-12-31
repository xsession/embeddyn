from __future__ import annotations

import re
from pathlib import Path

from .adapters import (
    LTspiceAdapter,
    MockElectricalAdapter,
    MockFirmwareAdapter,
    MockMechanicalAdapter,
    NgspiceAdapter,
    NgspiceSharedAdapter,
    PythonModelAdapter,
    RenodeAdapter,
    WebotsAdapter,
)
from .model import Domain, MechatronicProject, SimulatorConfig


def _port(options: dict) -> int:
    """The External Control port: as configured; for an instance embeddyn launches a free one when none is given or for
    `port: auto`, because two boards of a project on one port would both be connected to the same Renode."""
    value = options.get("port", "auto" if options.get("launch") else 21234)
    if str(value).lower() in ("auto", "0") and options.get("launch"):
        from .adapters.renode import _free_port
        return _free_port()
    return int(value)


def _loads_fpga(script: Path, depth: int = 4) -> str | None:
    """The Renode peripheral that loads ``$fpga``, in this script or in one it includes."""
    try:
        text = script.read_text(encoding="utf-8")
    except OSError:
        return None
    if found := re.search(r"^\s*(\S+) Load \$fpga\b", text, re.M):
        return found[1]
    for name in re.findall(r"^\s*(?:include|i) (?:@|\$ORIGIN/)(\S+\.resc)", text, re.M) if depth else []:
        if found := _loads_fpga(script.parent / name, depth - 1):
            return found
    return None


def renode_kwargs(project: MechatronicProject, cfg) -> dict:
    """Translate `simulators.firmware` options into RenodeAdapter keyword arguments."""
    options = dict(cfg.options)

    def path(key: str) -> str | None:
        resolved = project.resolve(options.get(key))
        return str(resolved) if resolved else None

    # `firmware_fallback`: the image to run while `firmware` is not there, e.g. a repository demo in place of an
    # image read from a real board that is kept out of git
    firmware = path("firmware")
    if options.get("firmware_fallback") and not (firmware and Path(firmware).exists()):
        firmware = path("firmware_fallback")

    if options.get("emulation") and options.get("launch"):
        # the emulation assigner's (boardkit/emulations.py): its script made again from the file, so an edit to the
        # platform or its monitor lines counts, and a project opened elsewhere finds one
        from .boardkit import emulations
        found = emulations.path_of(str(options["emulation"]))
        if found is not None:
            options["script"] = str(emulations.script_path(emulations.read(found)))

    variables, fpga_debug = dict(options.get("variables", {})), None
    if options.get("fpga") and options.get("launch"):
        # an FPGA beside the MCU: compile its model (cached) and hand the library to the board's script
        from . import fpga
        slot = options["fpga"]
        design = fpga.load(project.resolve(slot["design"]))
        if slot.get("model"):
            design = fpga.Design(**{**design.__dict__, "model": str(slot["model"])})
        debug = slot.get("debug")
        if debug:                                    # gui/fpgadebug.py: {wait: false} lets the design run from the start, {model: netlist} runs another model than the HDL
            debug = {} if isinstance(debug, bool) else dict(debug)
            design = fpga.debuggable(design, str(debug.get("model") or "") or True)
            script = project.resolve(options.get("script")) or project.resolve(cfg.model)
            peripheral = _loads_fpga(Path(script)) if script else None
            if not peripheral:
                raise ValueError(f"the FPGA cannot be debugged: {script} does not load $fpga")
            report = fpga.build(design, debug=design.model)
            fpga_debug = {"design": design, "report": report, "peripheral": peripheral, "wait": bool(debug.get("wait", True))}
        else:
            report = fpga.build(design)
        variables["fpga"] = report["library"]

    return {
        "host": str(options.get("host", "127.0.0.1")),
        "port": _port(options),
        "timeout": float(options.get("timeout", 10.0)),
        "machine": options.get("machine"),
        "bindings": path("bindings"),
        "inline_bindings": list(options.get("inline_bindings", [])),
        "launch": bool(options.get("launch", False)),
        "script": path("script") or (str(project.resolve(cfg.model)) if cfg.model else None),
        "firmware": firmware,
        "variables": variables,
        "executable": cfg.executable or options.get("executable"),
        "renode_args": options.get("renode_args"),
        "server_name": str(options.get("server_name", "embeddyn")),
        "startup_timeout": float(options.get("startup_timeout", 120.0)),
        "log_path": path("log"),
        "uarts": list(options.get("uarts", [])),
        "api": str(options.get("api", "auto")),
        "can": dict(options.get("can") or {}),
        "can_more": list(options.get("can_more") or []),
        "attached": list(options.get("attached") or []),
        "serial": list(options.get("serial") or []),
        "spi": list(options.get("spi") or []),
        "displays": list(options.get("displays") or []),
        "network": path("network"),
        "fpga_debug": fpga_debug,
        "advance_immediately": bool(options.get("advance_immediately", True)),
        "speakers": [{**spec, "wav": str(project.resolve(spec["wav"]))} if spec.get("wav") else dict(spec)
                     for spec in options.get("speakers") or []],
        "microphones": [{**spec, "path": str(project.resolve(spec["path"]))} if spec.get("path") else dict(spec)
                        for spec in options.get("microphones") or []],
    }


def ngspice_shared_kwargs(project: MechatronicProject, cfg) -> dict:
    """Translate `simulators.electrical` options into NgspiceSharedAdapter keyword arguments."""
    options = dict(cfg.options)
    bindings = project.resolve(options.get("bindings"))
    max_step = options.get("max_step")
    return {
        "netlist": str(project.resolve(cfg.model) or Path("circuit.cir")),
        "bindings": str(bindings) if bindings else None,
        "inline_bindings": list(options.get("inline_bindings", [])),
        "library": options.get("library") or cfg.executable,
        "max_step": float(max_step) if max_step is not None else project.step_seconds / 50,
        "duration": project.duration_seconds,
        "options": dict(options.get("spice_options", {})),
        "save": str(options.get("save", "bound")),
    }


def python_model_kwargs(project: MechatronicProject, cfg) -> dict:
    """Translate simulator options into PythonModelAdapter keyword arguments."""
    options = dict(cfg.options)
    if not cfg.model:
        raise ValueError("python backend needs `model: module:Class` or `file.py:Class`")
    return {
        "model": str(cfg.model),
        "root": str(project.root),
        "parameters": dict(options.get("parameters", {})),
        "inputs": dict(options.get("inputs", {})),
        "outputs": dict(options.get("outputs", {})),
        "max_step": float(options.get("max_step", project.step_seconds / 10)),
        "events": dict(options.get("events") or {}),
        "subscribe": dict(options.get("subscribe") or {}),
    }


def _build_instance(project: MechatronicProject, cfg: SimulatorConfig, mock: bool):
    """Adapter for one simulator instance, or None when the backend builds nothing."""
    domain = cfg.domain
    core = domain in (Domain.FIRMWARE, Domain.ELECTRICAL, Domain.MECHANICAL)
    backend = str(cfg.options.get("backend", "mock" if mock else "auto")).lower()
    options = dict(cfg.options)
    if mock and core:
        backend = "mock"
    if backend == "python":
        from .adapters.engine import python_adapter
        return python_adapter(timeout=float(options.get("worker_timeout", 30.0)), **python_model_kwargs(project, cfg))
    if backend == "fmu":
        from .adapters.fmu import FmuAdapter
        return FmuAdapter(**fmu_kwargs(project, cfg))
    if backend == "replay":
        from .adapters.replay import ReplayAdapter
        return ReplayAdapter(**replay_kwargs(project, cfg))
    if backend == "gpu-ensemble":
        from .adapters.gpu_ensemble import GpuEnsembleAdapter, gpu_ensemble_kwargs
        return GpuEnsembleAdapter(**gpu_ensemble_kwargs(project, cfg))
    if backend == "mujoco":
        from .adapters.mujoco_adapter import MujocoAdapter
        if not cfg.model:
            raise ValueError(f"{cfg.name}: mujoco backend needs `model: path/to/model.xml` (MJCF)")
        timestep = options.get("timestep")
        return MujocoAdapter(str(project.resolve(cfg.model)), inputs=dict(options.get("inputs", {})),
                             outputs=dict(options.get("outputs", {})),
                             timestep=float(timestep) if timestep is not None else None,
                             initial=dict(options.get("initial") or {}),
                             light_curtain=options.get("light_curtain"), clearance=options.get("clearance"))
    if not core:
        raise ValueError(f"{cfg.name}: {domain.value} instances support backends python, fmu, replay and gpu-ensemble (got {backend})")
    if domain is Domain.FIRMWARE:
        if backend == "mock":
            return MockFirmwareAdapter()
        if backend == "renode":
            return RenodeAdapter(**renode_kwargs(project, cfg))
        return None
    if domain is Domain.ELECTRICAL:
        if backend == "mock":
            return MockElectricalAdapter()
        if backend == "ltspice":
            return LTspiceAdapter(project.resolve(cfg.model) or Path("circuit.cir"), executable=cfg.executable,
                                  output_csv=str(options.get("output_csv", "cosim.csv")))
        if backend == "ngspice-shared":
            return NgspiceSharedAdapter(**ngspice_shared_kwargs(project, cfg))
        if backend in {"ngspice", "auto"}:
            return NgspiceAdapter(project.resolve(cfg.model) or Path("circuit.cir"), executable=cfg.executable,
                                  output_csv=str(options.get("output_csv", "cosim.csv")))
        return None
    if backend == "mock":
        return MockMechanicalAdapter()
    if backend in {"webots", "auto"}:
        return WebotsAdapter(
            world=project.resolve(cfg.model) or Path("world.wbt"),
            executable=cfg.executable,
            host=str(options.get("host", "127.0.0.1")),
            port=int(options.get("port", 8765)),
            headless=bool(options.get("headless", True)),
            launch=bool(options.get("launch", True)),
        )
    return None


def fmu_kwargs(project: MechatronicProject, cfg) -> dict:
    """Translate simulator options into FmuAdapter keyword arguments."""
    options = dict(cfg.options)
    if not cfg.model:
        raise ValueError(f"{cfg.name}: fmu backend needs `model: path/to/model.fmu`")
    return {
        "fmu": str(project.resolve(cfg.model)),
        "parameters": dict(options.get("parameters", {})),
        "inputs": dict(options.get("inputs", {})),
        "outputs": dict(options.get("outputs", {})),
        "max_step": float(options["max_step"]) if options.get("max_step") is not None else None,
        "instance_name": cfg.name or "fmu",
    }


def replay_kwargs(project: MechatronicProject, cfg) -> dict:
    options = dict(cfg.options)
    if not cfg.model:
        raise ValueError(f"{cfg.name}: replay backend needs `model: recording.csv`")
    return {
        "file": str(project.resolve(cfg.model)),
        "columns": dict(options.get("columns", {})),
        "interpolation": str(options.get("interpolation", "previous")),
        "time_column": str(options.get("time_column", "time")),
    }


def use_private_endpoints(project: MechatronicProject) -> None:
    """Give every simulator this project launches its own TCP port and log file, so several
    runs of the same project can go on at once (parallel tuning and tolerance evaluations).
    Only instances embeddyn launches itself change; attached ones keep their configured port."""
    import os
    from .adapters.renode import _free_port
    for cfg in project.simulator_instances().values():
        options = cfg.options
        if str(options.get("backend", "")).lower() != "renode" or not options.get("launch"):
            continue
        options["port"] = _free_port()
        if options.get("log"):
            log = Path(str(options["log"]))
            options["log"] = str(log.with_name(f"{log.stem}.{os.getpid()}{log.suffix or '.log'}"))


def worker_spec(project: MechatronicProject, cfg, adapter):
    """How to build `adapter` again in another process or on another machine: module, class and keyword arguments."""
    from .runtime import AdapterWorkerSpec, ProcessAdapterProxy
    if isinstance(adapter, ProcessAdapterProxy):           # an engine that runs in a process of its own anyway
        return adapter.spec
    kwargs = {}
    if isinstance(adapter, (LTspiceAdapter, NgspiceAdapter)):
        kwargs = {"netlist": adapter.netlist, "executable": adapter.executable,
                  "output_csv": adapter.output_csv, "timeout": adapter.timeout}
    elif isinstance(adapter, WebotsAdapter):
        kwargs = {"world": adapter.world, "executable": adapter.executable, "host": adapter.host,
                  "port": adapter.port, "headless": adapter.headless, "launch": adapter.launch,
                  "timeout": adapter.timeout}
    elif isinstance(adapter, NgspiceSharedAdapter):
        kwargs = ngspice_shared_kwargs(project, cfg)
    elif isinstance(adapter, PythonModelAdapter):
        kwargs = python_model_kwargs(project, cfg)
    elif isinstance(adapter, RenodeAdapter):
        kwargs = renode_kwargs(project, cfg)
    elif adapter.__class__.__name__ == "FmuAdapter":
        kwargs = fmu_kwargs(project, cfg)
    elif adapter.__class__.__name__ == "ReplayAdapter":
        kwargs = replay_kwargs(project, cfg)
    elif adapter.__class__.__name__ == "GpuEnsembleAdapter":
        from .adapters.gpu_ensemble import gpu_ensemble_kwargs
        kwargs = gpu_ensemble_kwargs(project, cfg)
    elif adapter.__class__.__name__ == "MujocoAdapter":
        options = dict(cfg.options)
        timestep = options.get("timestep")
        kwargs = {"model": str(project.resolve(cfg.model)), "inputs": dict(options.get("inputs", {})),
                  "outputs": dict(options.get("outputs", {})),
                  "timestep": float(timestep) if timestep is not None else None,
                  "initial": dict(options.get("initial") or {}),
                  "light_curtain": options.get("light_curtain"), "clearance": options.get("clearance")}
    return AdapterWorkerSpec(adapter.__class__.__module__, adapter.__class__.__name__, kwargs)


def build_adapters(project: MechatronicProject, mock: bool = False, isolate: bool = False):
    """Adapters keyed by simulator instance name (legacy instances are named
    after their domain, and Domain keys work for lookups)."""
    from .runtime import InstanceMap
    adapters = InstanceMap()
    configs = project.simulator_instances()
    for name, cfg in configs.items():
        if not cfg.enabled:
            continue
        adapter = _build_instance(project, cfg, mock)
        if adapter is not None:
            adapters[name] = adapter
    if isolate:
        from .runtime import ProcessAdapterProxy
        isolated = InstanceMap()
        for name, adapter in adapters.items():
            cfg = configs[name]
            timeout = float(cfg.options.get("worker_timeout", 30.0))
            isolated[name] = ProcessAdapterProxy(worker_spec(project, cfg, adapter), timeout_seconds=timeout)
        return isolated
    # libngspice holds one circuit per process: the first stays here, every further one gets a process of its own
    for name in [name for name, adapter in adapters.items() if isinstance(adapter, NgspiceSharedAdapter)][1:]:
        from .runtime import ProcessAdapterProxy
        adapters[name] = ProcessAdapterProxy(worker_spec(project, configs[name], adapters[name]),
                                             timeout_seconds=float(configs[name].options.get("worker_timeout", 30.0)))
    return adapters
