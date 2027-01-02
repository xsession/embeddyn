from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Optional

import typer

from .compiler import ProjectCompiler
from .factory import build_adapters
from .kicad import KiCadBridge
from .catalog import ComponentCatalog
from .integration import validate_integrations
from .metrics import compute_metrics, parse_metric_specs, select_metrics
from .model import MechatronicProject
from .orchestrator import CoSimulationOrchestrator
from .runtime import CheckpointManager, verify_replay
from .storage import ContentAddressedStore, MetadataDatabase, StructuredRecordWriter, TelemetryWriter, export_telemetry_csv
from .distributed import DistributedCoordinator, JobSpec, WorkerAgent, WorkerCapabilities, WorkerRecord, load_experiment
from .hil import HilSafetyPolicy
import platform
import uuid
import yaml

mechatronics_app = typer.Typer(name="mechatronics", help="Coupled firmware, electrical and mechanical simulation.", no_args_is_help=True)


@mechatronics_app.command("compile")
def compile_project(
    project_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    output_root: Path = typer.Option(Path(".embeddyn/runs"), "--output-root"),
) -> None:
    project = MechatronicProject.load(project_file)
    compiled = ProjectCompiler().compile(project, output_root)
    typer.echo(json.dumps({"run_id": compiled.run_id, "directory": str(compiled.directory),
                           "manifest": str(compiled.manifest_path), "lock": str(compiled.lock_path)}, indent=2))


def add_faults(project: MechatronicProject, specs: list[str]) -> None:
    """Append faults given on the command line (YAML/JSON mappings) to the project's faults."""
    from .faults import parse_faults

    items = []
    for spec in specs:
        try:
            item = yaml.safe_load(spec)
        except yaml.YAMLError as error:
            raise typer.BadParameter(f"invalid --fault {spec!r}: {error}") from error
        if not isinstance(item, dict):
            raise typer.BadParameter(f"--fault must be a mapping such as '{{signal: x, type: stuck}}', got {spec!r}")
        items.append(item)
    try:
        project.faults = project.faults + parse_faults(items, project.signals, start_index=len(project.faults))
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error


@mechatronics_app.command("run")
def run_project(
    project_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Optional CSV export path."),
    output_root: Path = typer.Option(Path(".embeddyn/runs"), "--output-root"),
    mock: bool = typer.Option(False, help="Use deterministic built-in simulators for all domains."),
    isolate_adapters: bool = typer.Option(False, "--isolate-adapters", help="Run supported adapters in supervised child processes."),
    checkpoint_interval: Optional[float] = typer.Option(None, "--checkpoint-interval", help="Checkpoint interval in seconds."),
    resume_from: Optional[Path] = typer.Option(None, "--resume-from", exists=True, dir_okay=False),
    parameter_overrides: Optional[str] = typer.Option(None, "--parameter-overrides", help="JSON object of resolved parameter overrides."),
    fault: Optional[list[str]] = typer.Option(None, "--fault", help="Inject a fault, as in the project's faults: list, written as a YAML/JSON mapping, e.g. '{signal: servo.feedback_voltage, type: stuck, start: 1.2 s}'. Repeatable."),
) -> None:
    project = MechatronicProject.load(project_file)
    if fault:
        add_faults(project, fault)
    if parameter_overrides:
        try:
            overrides = json.loads(parameter_overrides)
        except json.JSONDecodeError as error:
            raise typer.BadParameter(f"invalid --parameter-overrides JSON: {error}") from error
        if not isinstance(overrides, dict):
            raise typer.BadParameter("--parameter-overrides must decode to a JSON object")
        project.apply_parameter_overrides(overrides, source="cli-override")
    compiler = ProjectCompiler()
    compiled = compiler.compile(project, output_root)
    writer = TelemetryWriter(compiled.directory / "signals" / "telemetry")
    event_writer = StructuredRecordWriter(compiled.directory / "signals" / "events")
    bus_writer = StructuredRecordWriter(compiled.directory / "signals" / "buses")
    try:
        adapters = build_adapters(project, mock=mock, isolate=isolate_adapters)
        cluster_session = None
        if project.cluster.get("nodes"):
            from .cluster.placement import place_adapters
            adapters, cluster_session = place_adapters(project, adapters, mock=mock)
        runtime = CoSimulationOrchestrator(project, adapters)
        checkpoint_manager = CheckpointManager(compiled.directory / "checkpoints") if checkpoint_interval else None
        try:
            rows = runtime.run(
                telemetry_writer=writer,
                checkpoint_manager=checkpoint_manager,
                checkpoint_interval_seconds=checkpoint_interval,
                resume_from=resume_from,
                event_writer=event_writer,
                bus_writer=bus_writer,
            )
        finally:
            cluster_report = cluster_session.report() if cluster_session else None
            if cluster_session is not None:
                cluster_session.close()
        database = MetadataDatabase(compiled.database_path)
        database.register_telemetry(compiled.run_id, "combined", writer.format, writer.path, writer.row_count, writer.schema)
        database.register_telemetry(compiled.run_id, "events", event_writer.format, event_writer.path, event_writer.row_count, event_writer.schema)
        database.register_telemetry(compiled.run_id, "buses", bus_writer.format, bus_writer.path, bus_writer.row_count, bus_writer.schema)
        artifact_store = ContentAddressedStore(compiled.artifact_root)
        telemetry_artifact = artifact_store.add_file(writer.path, created_by="telemetry-writer")
        database.register_artifact(telemetry_artifact)
        database.link_artifact(compiled.run_id, telemetry_artifact.digest, "telemetry", "combined")
        extra_telemetry = {}
        for logical_name, structured_writer in (("events", event_writer), ("buses", bus_writer)):
            record = artifact_store.add_file(structured_writer.path, created_by=f"{logical_name}-writer", media_type="application/x-ndjson")
            database.register_artifact(record)
            database.link_artifact(compiled.run_id, record.digest, "telemetry", logical_name)
            extra_telemetry[logical_name] = {"path": str(structured_writer.path), "format": structured_writer.format,
                                            "rows": structured_writer.row_count, "artifact": record.to_dict()}
        if checkpoint_manager is not None:
            for checkpoint_path in sorted((compiled.directory / "checkpoints").glob("*.json")):
                record = artifact_store.add_file(checkpoint_path, created_by="checkpoint-manager", media_type="application/json")
                database.register_artifact(record)
                database.link_artifact(compiled.run_id, record.digest, "checkpoint", checkpoint_path.name)
                try:
                    checkpoint_time = float(json.loads(checkpoint_path.read_text(encoding="utf-8"))["time_seconds"])
                except Exception:
                    checkpoint_time = 0.0
                database.register_checkpoint(compiled.run_id, checkpoint_time, record.digest, checkpoint_path)
        csv_export = None
        if output is not None:
            csv_export = export_telemetry_csv(writer.path, output.resolve())
        metrics = compute_metrics(rows, parse_metric_specs(project.metrics)) if project.metrics else {}
        if metrics:
            (compiled.directory / "metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")
        compiler.update_status(
            compiled,
            "completed",
            telemetry={
                "combined": {
                    "path": str(writer.path), "format": writer.format, "rows": writer.row_count,
                    "artifact": telemetry_artifact.to_dict(),
                },
                **extra_telemetry,
            },
            csv_export=str(csv_export) if csv_export else None,
            steps=len(rows),
            metrics=metrics,
            runtime={
                "activation_count": dict(runtime.activation_count),
                "isolated_adapters": isolate_adapters,
                "resumed_from": str(resume_from) if resume_from else None,
                "cluster": cluster_report,
            },
        )
    except Exception as exc:
        writer.close()
        compiler.update_status(compiled, "failed", error=str(exc))
        raise
    typer.echo(json.dumps({
        "project": project.name,
        "run_id": compiled.run_id,
        "steps": len(rows),
        "telemetry": str(writer.path),
        "telemetry_format": writer.format,
        "csv_export": str(csv_export) if csv_export else None,
        "database": str(compiled.database_path),
        "manifest": str(compiled.manifest_path),
        "final": rows[-1] if rows else {},
        "metrics": metrics,
        "activation_count": dict(runtime.activation_count),
        "isolated_adapters": isolate_adapters,
        **({"cluster": cluster_report} if cluster_report else {}),
    }, indent=2))


@mechatronics_app.command("metrics")
def metrics_command(
    project_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    run_csv: Path = typer.Argument(..., exists=True, dir_okay=False, help="CSV from `run --output`."),
) -> None:
    """Compute the project's declared metrics from an exported run CSV."""
    import csv as _csv
    project = MechatronicProject.load(project_file)
    with run_csv.open(newline="", encoding="utf-8") as handle:
        rows = [{key: float(value) for key, value in row.items() if value not in ("", None)}
                for row in _csv.DictReader(handle)]
    typer.echo(json.dumps(compute_metrics(rows, parse_metric_specs(project.metrics)), indent=2, sort_keys=True))


@mechatronics_app.command("tune")
def tune_command(
    spec_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Tuning spec (YAML)."),
    output: Path = typer.Option(Path(".embeddyn/tuning/result.json"), "--output", "-o"),
    max_evaluations: Optional[int] = typer.Option(None, "--max-evaluations"),
    workers: Optional[int] = typer.Option(None, "--workers", help="Parallel evaluations (overrides the spec)."),
    method: Optional[str] = typer.Option(None, "--method", help="nelder-mead or cmaes (overrides the spec)."),
) -> None:
    """Tune project parameters by repeated co-simulation (bounded Nelder-Mead or CMA-ES)."""
    from .tuning import load_tuning_spec, tune, write_result
    spec = load_tuning_spec(spec_file)
    if max_evaluations is not None:
        spec.max_evaluations = max_evaluations
    if workers is not None:
        spec.workers = max(1, workers)
    if method is not None:
        from .tuning import _method
        spec.method = _method(method)

    def progress(record):
        values = ", ".join(f"{name}={value:.5g}" for name, value in record["parameters"].items())
        note = record.get("error") or "; ".join(record["violations"]) or "ok"
        typer.echo(f"[{record['evaluation']:3d}] objective={record['objective']:.6g}  {values}  ({note}, {record['seconds']} s)", err=True)

    result = tune(spec, progress)
    write_result(result, output)
    typer.echo(json.dumps({"output": str(output), "evaluations": result["evaluations"], "runs": result["runs"],
                           "wall_seconds": result["wall_seconds"], "feasible": result["feasible"],
                           "initial": {"parameters": result["initial"]["parameters"], "objective": result["initial"]["objective"]},
                           "best": {key: result["best"][key] for key in ("parameters", "objective", "violations")}},
                          indent=2, default=lambda value: None))


@mechatronics_app.command("verify")
def verify_command(
    project_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    check: Optional[list[str]] = typer.Option(None, "--check", help="Run only these checks: energy, convergence, golden, scenarios."),
    mock: bool = typer.Option(False, help="Use the built-in simulators for the core domains."),
    update_golden: bool = typer.Option(False, "--update-golden", help="Rewrite the golden waveform file."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Write the JSON report here."),
) -> None:
    """Verify a model: energy balance, step-size convergence, golden waveforms, scenario matrix.
    Exits with status 1 when a check fails."""
    from .verification import verify

    def progress(name, result):
        if name == "scenario":
            note = result.get("error") or ", ".join(
                f"{c['metric']}={c['value'] if c['value'] is None else round(c['value'], 4)}" for c in result["checks"])
            typer.echo(f"  scenario {result['name']}: {'PASS' if result['passed'] else 'FAIL'} ({note})", err=True)
        else:
            typer.echo(f"{name}: {'PASS' if result['passed'] else 'FAIL'}", err=True)

    report = verify(project_file, mock=mock, only=check, update_golden=update_golden, progress=progress)
    text = json.dumps(report, indent=2, default=lambda value: None)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text, encoding="utf-8")
    typer.echo(text)
    if not report["passed"]:
        raise typer.Exit(1)


@mechatronics_app.command("estimate")
def estimate_command(
    spec_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Estimation spec (YAML)."),
    output: Path = typer.Option(Path(".embeddyn/estimation/result.json"), "--output", "-o"),
) -> None:
    """Estimate physical parameters from bench measurements (Levenberg-Marquardt, 95 % confidence intervals)."""
    from .estimation import estimate, load_estimation_spec, write_result
    spec = load_estimation_spec(spec_file)

    def progress(record):
        values = ", ".join(f"{name}={value:.5g}" for name, value in record["parameters"].items())
        typer.echo(f"[{record['iteration']:2d}] cost={record['cost']:.6g}  {values}  ({record['evaluations']} runs)", err=True)

    result = estimate(spec, progress)
    write_result(result, output)
    summary = {name: {"estimate": item["estimate"], "ci95": item["ci95"], "at_bound": item["at_bound"]}
               for name, item in result["parameters"].items()}
    typer.echo(json.dumps({"output": str(output), "parameters": summary, "fit": result["fit"],
                           "cost": result["cost"], "evaluations": result["evaluations"]},
                          indent=2, default=lambda value: None))


@mechatronics_app.command("tolerance")
def tolerance_command(
    spec_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Tolerance spec (YAML)."),
    output: Path = typer.Option(Path(".embeddyn/tolerance/result.json"), "--output", "-o"),
    workers: Optional[int] = typer.Option(None, "--workers", help="Parallel processes (overrides the spec)."),
    samples: Optional[int] = typer.Option(None, "--samples", help="Monte Carlo samples (overrides the spec)."),
) -> None:
    """Monte Carlo yield and Sobol sensitivity over component tolerances."""
    from .tolerance import analyse, load_tolerance_spec, write_result
    spec = load_tolerance_spec(spec_file)
    if workers is not None:
        spec.workers = max(1, workers)
    if samples is not None and spec.monte_carlo is not None:
        spec.monte_carlo["samples"] = samples
    step = {"monte_carlo": 0, "sensitivity": 0}

    def progress(phase, index, total):
        if index == total or index - step[phase] >= max(1, total // 10):
            step[phase] = index
            typer.echo(f"{phase}: {index}/{total} runs", err=True)

    result = analyse(spec, progress)
    write_result(result, output)
    summary = {"output": str(output), "seconds": result["seconds"]}
    if "monte_carlo" in result:
        mc = result["monte_carlo"]
        summary["monte_carlo"] = {key: mc.get(key) for key in ("samples", "errors", "yield", "yield_ci95", "limits")}
        summary["monte_carlo"]["outputs"] = {name: {k: v for k, v in stats.items() if k in ("mean", "std", "p05", "p95", "missing")}
                                             for name, stats in mc["outputs"].items()}
    if "sensitivity" in result:
        summary["sensitivity"] = {name: ({"ranking": item["ranking"],
                                          "total": {p: round(i["total"], 3) for p, i in item["indices"].items()},
                                          "first_order": {p: round(i["first_order"], 3) for p, i in item["indices"].items()}}
                                         if "indices" in item else item)
                                  for name, item in result["sensitivity"]["outputs"].items()}
    typer.echo(json.dumps(summary, indent=2, default=lambda value: None))


@mechatronics_app.command("validate")
def validate_project(project_file: Path = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    project = MechatronicProject.load(project_file)
    typer.echo(json.dumps({"valid": True, "name": project.name, "schema_version": project.schema_version,
                           "signals": len(project.signals), "couplings": len(project.couplings),
                           "scheduler": project.scheduler.algorithm if project.scheduler else None}, indent=2))


@mechatronics_app.command("drc")
def design_rule_check(
    project_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    fail_on: str = typer.Option("error", "--fail-on", help="Exit with 1 from this severity on: error, warning, info or never"),
    as_json: bool = typer.Option(False, "--json", help="The whole result as JSON"),
) -> None:
    """Check a project's connections and collisions against the design rules (its own, yours and the built-in ones)."""
    from . import drc
    from .gui.document import load_graph
    if fail_on not in {"error", "warning", "info", "never"}:
        raise typer.BadParameter("--fail-on is error, warning, info or never")
    try:
        result = drc.run(load_graph(project_file))
    except ValueError as error:                            # settings that do not make sense
        typer.echo(f"design rules: {error}", err=True)
        raise typer.Exit(2) from None
    if as_json:
        typer.echo(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        for item in result["findings"]:
            typer.echo(f"{'waived' if 'waived' in item else item['severity']:8}{item['rule']:22}{item['text']}" + (f"  [{item['waived']}]" if "waived" in item else ""))
        for note in result["notes"]:
            typer.echo(f"{'note':8}{note}")
        for key in result["unused"]:
            typer.echo(f"{'note':8}waiver without a finding: {key}")
        typer.echo(", ".join(f"{n} {name}" for name, n in result["counts"].items()))
    reached = {"error": ("error",), "warning": ("error", "warning"), "info": ("error", "warning", "info"), "never": ()}[fail_on]
    if any(result["counts"][level] for level in reached):
        raise typer.Exit(1)


@mechatronics_app.command("runs-list")
def runs_list(
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
    limit: int = typer.Option(50, min=1, max=1000),
) -> None:
    typer.echo(json.dumps(MetadataDatabase(database).list_runs(limit), indent=2))


@mechatronics_app.command("runs-inspect")
def runs_inspect(
    run_id: str = typer.Argument(...),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    record = MetadataDatabase(database).get_run(run_id)
    if record is None:
        raise typer.BadParameter(f"unknown run id: {run_id}")
    typer.echo(json.dumps(record, indent=2))


@mechatronics_app.command("runs-export")
def runs_export(
    run_id: str = typer.Argument(...),
    output: Path = typer.Option(..., "--output", "-o"),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    record = MetadataDatabase(database).get_run(run_id)
    if record is None or not record.get("telemetry"):
        raise typer.BadParameter(f"run has no telemetry: {run_id}")
    source = Path(record["telemetry"][0]["path"])
    typer.echo(str(export_telemetry_csv(source, output.resolve())))


@mechatronics_app.command("loadcase")
def loadcase_make(
    run: str = typer.Argument(..., help="A run of the Lab (latest, its name or id), or a telemetry file (.parquet, .jsonl, .csv)."),
    mapping: Path = typer.Argument(..., exists=True, dir_okay=False, help="Which signal acts on what (.yaml), see embeddyn/mechatronics/loadcase.py."),
    out: Path = typer.Argument(..., help="The load case to write (.json, its rows beside it as .csv)."),
    design: Optional[Path] = typer.Option(None, "--design", exists=True, dir_okay=False, help="The model it is for: a change of it changes the hash."),
) -> None:
    """Turn a run into the loads of a field study: energy, mean, rms, extremes or pulses for each stretch of time."""
    from . import loadcase
    try:
        case = loadcase.make(loadcase.read_run(run), yaml.safe_load(mapping.read_text(encoding="utf-8")) or {}, design)
        made = loadcase.write(case, out)
    except (ValueError, LookupError, OSError, RuntimeError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    for load in case["loads"]:
        typer.echo(f"{load['signal']}: {load['statistic']} {load['total']:.6g}" + (f", {len(load['pulses'])} pulses" if "pulses" in load else ""))
    typer.echo(f"{made}  {len(case['table']['start_s'])} windows, hash {case['hash'][:16]}")


@mechatronics_app.command("anode-heat")
def anode_heat(
    run: str = typer.Argument(..., help="A run of a CT scan: latest, its name or id in the Lab, a telemetry file, or a load case (.json)."),
    design: str = typer.Argument(..., help="The SolidCraft design to write the two studies into."),
    kilovolt: float = typer.Option(120.0, "--kv", help="The tube's voltage [kV]."),
    signal: str = typer.Option("tube_power", "--signal", help="The tube's electric power in the run [W]."),
    tube: Optional[Path] = typer.Option(None, "--tube", exists=True, dir_okay=False, help="The data of your tube (.yaml): anode, focal_spot_m, housing, ambient_c."),
    replace: bool = typer.Option(False, "--replace", help="Write over a design of this name."),
    as_json: bool = typer.Option(False, "--json", help="Print everything as JSON."),
) -> None:
    """Solve the heat of a scan in the X-ray tube's anode with SolidCraft, and find the values of the Lab's tube from it."""
    from . import loadcase
    from .gui import fieldlink
    from .gui.mechanical import Mechanical
    try:
        case = (loadcase.read(Path(run)) if run.endswith(".json") else
                loadcase.make(loadcase.read_run(run), {"loads": [{"signal": signal, "statistic": "pulses", "quantity": "electron_power_w"}]}))
        found = fieldlink.anode_circle(Mechanical(), case, design, kilovolt, fieldlink.read_tube(tube), replace)
    except (ValueError, LookupError, OSError, RuntimeError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from error
    if as_json:
        typer.echo(json.dumps(found, indent=2))
        return
    scan, error = found["scan"], found["error"]
    typer.echo(f"{len(found['exposures'])} exposures, {found['electric_energy_j'] / 1000:.2f} kJ of electrons")
    typer.echo(f"hottest: focal spot {scan['hottest_focal_c']:.0f} degC, anode {scan['hottest_anode_c']:.0f} degC, housing {scan['hottest_housing_c']:.1f} degC")
    for passed in scan["passed"]:
        typer.echo(f"! {passed['limit']} passed its limit at {passed['at_s']:.2f} s")
    typer.echo("the Lab's tube: " + ", ".join(f"{k}={v:g}" for k, v in found["values"].items())
               + f"  (at most {100 * max(e['worst'] for e in error.values()):.1f} % of the rise from the studies)")
    typer.echo('use them: embeddyn mechatronics machine new "CT scanner twin" ct.yaml ' + " ".join(f"--set {k}={v:g}" for k, v in found["values"].items()))


@mechatronics_app.command("artifacts-verify")
def artifacts_verify(
    root: Path = typer.Option(Path(".embeddyn/artifacts"), "--root"),
) -> None:
    results = ContentAddressedStore(root).verify_all()
    valid = all(item["valid"] for item in results)
    typer.echo(json.dumps({"valid": valid, "count": len(results), "artifacts": results}, indent=2))
    if not valid:
        raise typer.Exit(2)


@mechatronics_app.command("replay")
def replay(
    run_directory: Path = typer.Argument(..., exists=True, file_okay=False),
) -> None:
    result = verify_replay(run_directory)
    typer.echo(json.dumps(result, indent=2))
    if not result["monotonic_time"]:
        raise typer.Exit(2)


@mechatronics_app.command("gui")
def gui_command(
    project_file: Optional[Path] = typer.Argument(None, dir_okay=False, help="Project to open at start."),
    host: str = typer.Option("127.0.0.1", "--host", help="Interface to bind (keep it local: the API runs simulators)."),
    port: Optional[int] = typer.Option(None, "--port", help="Port to listen on. Without it: 8710, or the next free port "
                                                             "when another Lab already runs there."),
    name: Optional[str] = typer.Option(None, "--name", envvar="EMBEDDYN_LAB_NAME",
                                       help="What this Lab is called in its windows, to tell several apart "
                                            "(default: Lab, Lab 2, Lab 3 …)."),
    open_browser: bool = typer.Option(False, "--open", help="Open the Lab in the default browser."),
    allow_remote: bool = typer.Option(False, "--allow-remote",
                                      help="Allow a non-loopback --host (a server or container); needs a token."),
    token: Optional[str] = typer.Option(None, "--token", envvar="EMBEDDYN_LAB_TOKEN",
                                        help="Access token every request must carry (generated with --allow-remote)."),
    token_file: Optional[Path] = typer.Option(None, "--token-file", envvar="EMBEDDYN_LAB_TOKEN_FILE", dir_okay=False,
                                              help="Read the token from this file; a generated one is kept there."),
    services: bool = typer.Option(True, "--services/--no-services",
                                  help="Start the workspace tools (pin configurator, HDL, harness, UI designer, OpenOCD Studio, "
                                       "openFPGALoader) with the Lab. Also EMBEDDYN_AUTOSTART_SERVICES=0."),
) -> None:
    """Embeddyn Lab: schematic editor, virtual instruments and 3-D view in the browser."""
    import secrets
    from .gui.server import autostart_enabled, serve
    loopback = host in {"127.0.0.1", "localhost", "::1"}
    if not loopback and not allow_remote:
        raise typer.BadParameter(f"--host {host} exposes the Lab (it runs simulators and tools): add --allow-remote",
                                 param_hint="--host")
    if not token and token_file and token_file.is_file():          # a token that survives restarts (containers, services)
        token = token_file.read_text(encoding="utf-8").strip() or None
    if not loopback and not token:
        token = secrets.token_hex(24)
        if token_file:
            token_file.parent.mkdir(parents=True, exist_ok=True)
            token_file.touch(mode=0o600)
            token_file.write_text(token + "\n", encoding="utf-8")
        typer.echo(f"access token: {token}" + (f"  (kept in {token_file})" if token_file else ""))
    from .gui import instances
    if port is None:                                    # several Labs side by side: each takes a port of its own
        port = instances.free_port(host)
        if port != instances.DEFAULT_PORT:
            typer.echo(f"port {instances.DEFAULT_PORT} is taken (another Lab?): this one uses {port or 'a free port'}")
    try:
        server = serve(project_file.resolve() if project_file else None, host, port, token=token, name=name)
    except OSError as error:
        there = next((card for card in instances.running() if card["port"] == port), None)
        raise typer.BadParameter(f"port {port} is in use" + (f" by the Lab \"{there['name']}\" (process {there['pid']})" if there else f" ({error})")
                                 + ": leave --port out and the Lab takes a free one", param_hint="--port") from error
    me = server.lab_state.instance
    if me.number > 1:
        typer.echo(f"this Lab is \"{me.name}\"; also running: "
                   + ", ".join(f"\"{o['name']}\" on port {o['port']}" for o in me.info()["others"]))
    shown = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    url = f"http://{shown}:{server.server_address[1]}/" + (f"?token={token}" if token else "")
    if project_file:
        url += f"#open={project_file.resolve()}"
    typer.echo(f"embeddyn Lab on {url}  (Ctrl+C to stop)")
    if services and autostart_enabled():
        server.lab_state.autostart_workspace_services(server.server_address[1])
    if open_browser:
        import webbrowser
        webbrowser.open(url)
    # SIGTERM (a service manager, the desktop app, `kill`) takes the Ctrl+C path, so the tools the Lab started
    # (OpenOCD Studio, the FPGA loader, pin_configurator, ...) stop with it instead of running on as orphans
    import signal

    def _terminate(_signum, _frame):
        raise KeyboardInterrupt

    server.lab_state.can_restart = os.name != "nt"       # there a new process would leave this terminal

    previous_term = signal.signal(signal.SIGTERM, _terminate)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGTERM, previous_term)
        server.lab_state.stop_all()
        server.server_close()
    if server.lab_state.restarting:
        typer.echo("the Lab starts again")
        instances.start_again(me.port, {"EMBEDDYN_LAB_TOKEN": token} if token else {})


def _key_values(items: list[str] | None) -> dict[str, object]:
    result: dict[str, object] = {}
    for item in items or []:
        key, sep, value = item.partition("=")
        if not sep:
            raise typer.BadParameter(f"expected name=value, got {item!r}")
        try:
            result[key] = float(value)
        except ValueError:
            result[key] = value
    return result


@mechatronics_app.command("fmu-export")
def fmu_export(
    plant: str = typer.Argument(..., help="Plant class: package.module:Class or file.py:Class."),
    output: Path = typer.Option(Path("."), "--output", "-o", help="Directory for <name>.fmu."),
    name: Optional[str] = typer.Option(None, "--name", help="Model name (default: the class name)."),
    param: Optional[list[str]] = typer.Option(None, "--param", "-p", help="Parameter default, name=value (repeat)."),
    input_start: Optional[list[str]] = typer.Option(None, "--input-start", help="Input start value, name=value."),
    max_step: float = typer.Option(1e-4, "--max-step", help="RK4 sub-step inside each doStep [s]."),
    check: bool = typer.Option(True, "--check/--no-check", help="Validate and simulate the result with FMPy."),
) -> None:
    """Export a python plant as an FMI 3.0 co-simulation FMU (PythonFMU3), with state save/restore."""
    from .fmi_export import check_fmu, export_plant
    path = export_plant(plant, output, name=name, parameters=_key_values(param),
                        input_start={k: float(v) for k, v in _key_values(input_start).items()},
                        max_step=max_step, root=Path.cwd())
    typer.echo(f"wrote {path}")
    if check:
        report = check_fmu(path)
        typer.echo(json.dumps({k: v for k, v in report.items() if k != "variables"}, indent=2))
        if not report["valid"]:
            raise typer.Exit(1)


@mechatronics_app.command("fmu-check")
def fmu_check(fmu: Path = typer.Argument(..., exists=True, dir_okay=False),
              stop_time: float = typer.Option(0.01, "--stop-time")) -> None:
    """Validate an FMU (FMPy model-description checks) and run a short co-simulation."""
    from .fmi_export import check_fmu
    report = check_fmu(fmu, stop_time=stop_time)
    typer.echo(json.dumps(report, indent=2, default=str))
    if not report["valid"]:
        raise typer.Exit(1)


@mechatronics_app.command("bindings-from-pinplan")
def bindings_from_pinplan(
    plan_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Forge pin plan (.pinplan.json)."),
    device_file: Path = typer.Option(..., "--device", exists=True, dir_okay=False, help="Device with renode pin data."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Bindings YAML to write (default: stdout)."),
    merge: Optional[Path] = typer.Option(None, "--merge", exists=True, dir_okay=False,
                                         help="Existing bindings whose non-pin entries (sysbus...) are kept."),
    machine: Optional[str] = typer.Option(None, "--machine"),
) -> None:
    """Generate Renode GPIO/PWM/ADC bindings from a CodeLayer Forge pin plan."""
    from .pinplan import load_json_or_yaml, merge_bindings, renode_bindings, to_yaml
    generated = renode_bindings(load_json_or_yaml(plan_file), load_json_or_yaml(device_file), machine)
    for item in generated["diagnostics"]:
        typer.echo(f"{item['severity']}: {item['message']}", err=True)
    manifest = merge_bindings(generated, load_json_or_yaml(merge) if merge else None) if merge else generated
    text = to_yaml(manifest, plan_file.name)
    if output:
        output.write_text(text, encoding="utf-8")
        typer.echo(f"wrote {output} ({len(generated['bindings'])} pin bindings)")
    else:
        typer.echo(text)
    if any(item["severity"] == "error" for item in generated["diagnostics"]):
        raise typer.Exit(1)


@mechatronics_app.command("curtain-run")
def curtain_run(
    bench_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Light-curtain bench YAML"),
    scenario: Optional[str] = typer.Option(None, "--scenario", help="static, approach, rod or orbit"),
    algorithm: Optional[str] = typer.Option(None, "--algorithm", help="sequential, crossed, group or module:Class"),
    set_values: Optional[list[str]] = typer.Option(None, "--set", "-p", help="dotted.key=value, e.g. emitter.half_angle='20 deg'"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="CSV of per-frame rows"),
) -> None:
    """Run a light-curtain scan algorithm against a scene (no Webots needed)."""
    from .lightcurtain.bench import load_bench, run_bench, set_path
    raw = load_bench(bench_file)
    if scenario:
        raw["scenario"] = {**(raw.get("scenario") or {}), "type": scenario} if (raw.get("scenario") or {}).get("type") == scenario else {"type": scenario}
    if algorithm:
        set_path(raw, "scan.algorithm", algorithm)
    for key, value in _key_values(set_values).items():
        set_path(raw, key, value)
    result = run_bench(raw)
    if output:
        rows = result["rows"]
        keys = list(dict.fromkeys(k for row in rows for k in row))
        import csv
        with output.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=keys)
            writer.writeheader()
            writer.writerows(rows)
    extra = {k: result[k] for k in ("approaches", "rods") if k in result}
    typer.echo(json.dumps({"metrics": result["metrics"], **extra}, indent=2, default=float))


@mechatronics_app.command("curtain-sweep")
def curtain_sweep(
    bench_file: Path = typer.Argument(..., exists=True, dir_okay=False, help="Bench YAML with a sweep: grid"),
    grid: Optional[list[str]] = typer.Option(None, "--grid", "-g", help="key=v1,v2,... (replaces the file's sweep)"),
    workers: int = typer.Option(1, "--workers", "-j"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="CSV with one row per variant"),
) -> None:
    """Sweep LED angle, intensity, algorithm, ... and tabulate the bench metrics."""
    from .lightcurtain.bench import load_bench, sweep
    raw = load_bench(bench_file)
    table = None
    if grid:
        table = {}
        for item in grid:
            key, _, values = item.partition("=")
            table[key.strip()] = [yaml.safe_load(v) for v in values.split(",")]
    rows = sweep(raw, table, workers)
    keys = list(dict.fromkeys(k for row in rows for k in row))
    if output:
        import csv
        with output.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=keys)
            writer.writeheader()
            writer.writerows(rows)
    typer.echo(json.dumps(rows, indent=2, default=float))


@mechatronics_app.command("curtain-webots")
def curtain_webots(
    bench_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    output: Path = typer.Option(..., "--output", "-o", help="World file, in a Webots project's worlds/ folder"),
    controller_args: Optional[list[str]] = typer.Option(None, "--arg", help="extra controller argument"),
) -> None:
    """Write a Webots world (IrLightCurtain PROTOs + light_curtain supervisor) for a bench file."""
    from .lightcurtain.webots_world import write_world
    path = write_world(bench_file, output, controller_args)
    protos = path.resolve().parent.parent / "protos" / "IrLightCurtain.proto"
    controller = path.resolve().parent.parent / "controllers" / "light_curtain" / "light_curtain.py"
    typer.echo(json.dumps({"world": str(path), "proto_found": protos.exists(), "controller_found": controller.exists()}, indent=2))


@mechatronics_app.command("doctor")
def doctor() -> None:
    tools = {name: shutil.which(name) for name in ("webots", "ngspice", "ltspice", "kicad-cli", "renode")}
    typer.echo(json.dumps({"tools": tools, "notes": {
        "ltspice": "Windows/macOS executable may need --executable in project YAML",
        "kicad": "KiCad IPC plugin integration is generated separately",
    }}, indent=2))


@mechatronics_app.command("kicad-export")
def kicad_export(
    schematic: Path = typer.Argument(..., exists=True, dir_okay=False),
    output: Path = typer.Option(Path("artifacts/kicad/circuit.cir"), "--output", "-o"),
    executable: Optional[str] = typer.Option(None),
) -> None:
    result = KiCadBridge(executable).export_spice(schematic, output)
    typer.echo(str(result))


@mechatronics_app.command("kicad-plugin")
def kicad_plugin(destination: Path = typer.Argument(Path("plugins/kicad-embeddyn-bridge"))) -> None:
    typer.echo(str(KiCadBridge().write_plugin_skeleton(destination)))


@mechatronics_app.command("integration-validate")
def integration_validate(project_file: Path = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    report = validate_integrations(MechatronicProject.load(project_file))
    typer.echo(json.dumps(report, indent=2))
    if not report["valid"]:
        raise typer.Exit(2)


@mechatronics_app.command("catalog-list")
def catalog_list(root: Path = typer.Option(Path("components/mechatronics"), "--root")) -> None:
    records = ComponentCatalog([root]).scan()
    typer.echo(json.dumps([{
        "id": item.component_id, "version": item.version, "category": item.category,
        "fidelity_levels": item.fidelity_levels, "source": str(item.source),
    } for item in records], indent=2))


@mechatronics_app.command("kicad-inspect")
def kicad_inspect(netlist: Path = typer.Argument(..., exists=True, dir_okay=False)) -> None:
    report = KiCadBridge().validate_spice_netlist(netlist)
    typer.echo(json.dumps(report, indent=2))
    if not report["valid"]:
        raise typer.Exit(2)


@mechatronics_app.command("worker-register")
def worker_register(
    name: str = typer.Option(..., "--name"),
    endpoint: str = typer.Option("local://worker", "--endpoint"),
    worker_id: Optional[str] = typer.Option(None, "--worker-id"),
    simulators: str = typer.Option("", "--simulators", help="Comma-separated simulator names."),
    hardware: str = typer.Option("", "--hardware", help="Comma-separated hardware capabilities."),
    labels: str = typer.Option("", "--labels", help="Comma-separated scheduling labels."),
    max_parallel_jobs: int = typer.Option(1, min=1),
    real_time: bool = typer.Option(False, "--real-time"),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    caps = WorkerCapabilities(
        simulators=tuple(x.strip() for x in simulators.split(",") if x.strip()),
        hardware=tuple(x.strip() for x in hardware.split(",") if x.strip()),
        labels=tuple(x.strip() for x in labels.split(",") if x.strip()),
        operating_system=platform.system().lower(),
        architecture=platform.machine().lower(),
        max_parallel_jobs=max_parallel_jobs,
        real_time=real_time,
    )
    worker = WorkerRecord(worker_id or uuid.uuid4().hex, name, endpoint, caps)
    DistributedCoordinator(database).register_worker(worker)
    typer.echo(json.dumps(worker.to_dict(), indent=2))


@mechatronics_app.command("workers-list")
def workers_list(
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
    stale_after: Optional[float] = typer.Option(None, "--stale-after"),
) -> None:
    coordinator = DistributedCoordinator(database)
    if stale_after is not None:
        coordinator.mark_stale_workers(stale_after)
    typer.echo(json.dumps(coordinator.list_workers(), indent=2))


@mechatronics_app.command("job-submit")
def job_submit(
    project_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    requirements_file: Optional[Path] = typer.Option(None, "--requirements", exists=True, dir_okay=False),
    priority: int = typer.Option(0, "--priority"),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    requirements = yaml.safe_load(requirements_file.read_text(encoding="utf-8")) if requirements_file else {}
    spec = JobSpec(str(project_file.resolve()), requirements=dict(requirements or {}), priority=priority)
    DistributedCoordinator(database).submit_job(spec)
    typer.echo(json.dumps(spec.to_dict(), indent=2))


@mechatronics_app.command("jobs-list")
def jobs_list(
    status: Optional[str] = typer.Option(None, "--status"),
    limit: int = typer.Option(100, min=1, max=10000),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    typer.echo(json.dumps(DistributedCoordinator(database).list_jobs(status=status, limit=limit), indent=2))


@mechatronics_app.command("job-cancel")
def job_cancel(
    job_id: str = typer.Argument(...),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    coordinator = DistributedCoordinator(database)
    coordinator.request_cancel(job_id)
    typer.echo(json.dumps(coordinator.get_job(job_id), indent=2))


@mechatronics_app.command("experiment-expand")
def experiment_expand(
    experiment_file: Path = typer.Argument(..., exists=True, dir_okay=False),
) -> None:
    expansion = load_experiment(experiment_file)
    typer.echo(json.dumps({
        "experiment_id": expansion.experiment_id,
        "name": expansion.name,
        "job_count": len(expansion.jobs),
        "jobs": [job.to_dict() for job in expansion.jobs],
    }, indent=2))


@mechatronics_app.command("experiment-submit")
def experiment_submit(
    experiment_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    expansion = load_experiment(experiment_file)
    coordinator = DistributedCoordinator(database)
    coordinator.register_experiment(expansion.experiment_id, expansion.name, expansion.source)
    for job in expansion.jobs:
        coordinator.submit_job(job)
    typer.echo(json.dumps({
        "experiment_id": expansion.experiment_id,
        "name": expansion.name,
        "job_count": len(expansion.jobs),
        "status": coordinator.experiment_status(expansion.experiment_id),
    }, indent=2))


@mechatronics_app.command("experiment-status")
def experiment_status(
    experiment_id: str = typer.Argument(...),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    status = DistributedCoordinator(database).experiment_status(experiment_id)
    if status is None:
        raise typer.BadParameter(f"unknown experiment: {experiment_id}")
    typer.echo(json.dumps(status, indent=2))


@mechatronics_app.command("hil-validate")
def hil_validate(
    policy_file: Path = typer.Argument(..., exists=True, dir_okay=False),
) -> None:
    raw = yaml.safe_load(policy_file.read_text(encoding="utf-8")) or {}
    policy = HilSafetyPolicy.from_dict(raw)
    typer.echo(json.dumps({
        "valid": True,
        "watchdog_timeout_seconds": policy.watchdog_timeout_seconds,
        "emergency_stop_input": policy.emergency_stop_input,
        "outputs": sorted(policy.outputs),
        "trip_on_deadline_miss": policy.trip_on_deadline_miss,
    }, indent=2))


@mechatronics_app.command("worker-run")
def worker_run(
    worker_id: str = typer.Argument(...),
    once: bool = typer.Option(False, "--once"),
    poll_interval: float = typer.Option(1.0, "--poll-interval", min=0.05),
    output_root: Path = typer.Option(Path(".embeddyn/worker-runs"), "--output-root"),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    agent = WorkerAgent(DistributedCoordinator(database), worker_id, output_root, poll_interval)
    agent.serve(once=once)

@mechatronics_app.command("twin-state")
def twin_state(
    measurements: Path = typer.Argument(..., exists=True, dir_okay=False),
    output: Path = typer.Option(Path(".embeddyn/digital-twin/state.json"), "--output", "-o"),
) -> None:
    from .digital_twin import create_state_snapshot
    snapshot = create_state_snapshot(measurements)
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(snapshot, indent=2, sort_keys=True), encoding="utf-8")
    typer.echo(json.dumps({"state": str(output), "signals": len(snapshot["state"]), "source_time": snapshot["source_time"]}, indent=2))


@mechatronics_app.command("twin-compare")
def twin_compare(
    simulation: Path = typer.Argument(..., exists=True, dir_okay=False),
    measurements: Path = typer.Argument(..., exists=True, dir_okay=False),
    mapping_file: Optional[Path] = typer.Option(None, "--mapping", exists=True, dir_okay=False),
    output: Path = typer.Option(Path(".embeddyn/digital-twin/comparison.json"), "--output", "-o"),
    aligned_output: Optional[Path] = typer.Option(None, "--aligned-output"),
) -> None:
    from .digital_twin import compare_files, write_rows_csv
    mapping = None
    if mapping_file:
        raw_mapping = yaml.safe_load(mapping_file.read_text(encoding="utf-8")) or {}
        mapping = raw_mapping.get("signals", raw_mapping)
    aligned, comparison = compare_files(simulation, measurements, mapping)
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(comparison, indent=2, sort_keys=True), encoding="utf-8")
    aligned_path = write_rows_csv(aligned, aligned_output.resolve()) if aligned_output else None
    typer.echo(json.dumps({"comparison": str(output), "aligned": str(aligned_path) if aligned_path else None, **comparison}, indent=2))


@mechatronics_app.command("twin-calibrate")
def twin_calibrate(
    simulation: Path = typer.Argument(..., exists=True, dir_okay=False),
    measurements: Path = typer.Argument(..., exists=True, dir_okay=False),
    mapping_file: Optional[Path] = typer.Option(None, "--mapping", exists=True, dir_okay=False),
    output: Path = typer.Option(Path(".embeddyn/digital-twin/calibration.yaml"), "--output", "-o"),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
) -> None:
    from .digital_twin import compare_files, fit_all
    mapping = None
    if mapping_file:
        raw_mapping = yaml.safe_load(mapping_file.read_text(encoding="utf-8")) or {}
        mapping = raw_mapping.get("signals", raw_mapping)
    aligned, comparison = compare_files(simulation, measurements, mapping)
    calibrations = fit_all(aligned)
    calibration_id = uuid.uuid4().hex
    document = {
        "schema_version": 1,
        "calibration_id": calibration_id,
        "simulation": str(simulation.resolve()),
        "measurements": str(measurements.resolve()),
        "models": {name: value.to_dict() for name, value in calibrations.items()},
        "comparison": comparison,
    }
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    MetadataDatabase(database).register_calibration(calibration_id, document)
    typer.echo(json.dumps({"calibration_id": calibration_id, "output": str(output), "signals": list(calibrations)}, indent=2))


@mechatronics_app.command("uncertainty-run")
def uncertainty_run(
    specification: Path = typer.Argument(..., exists=True, dir_okay=False),
    samples: int = typer.Option(1000, "--samples", min=2, max=1000000),
    seed: int = typer.Option(1, "--seed"),
    output: Path = typer.Option(Path(".embeddyn/digital-twin/uncertainty.json"), "--output", "-o"),
) -> None:
    from .digital_twin import run_uncertainty
    result = run_uncertainty(specification, samples, seed)
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    typer.echo(json.dumps({"output": str(output), "samples": samples, "seed": seed, "parameters": result["parameters"]}, indent=2))


@mechatronics_app.command("requirements-verify")
def requirements_verify(
    requirements: Path = typer.Argument(..., exists=True, dir_okay=False),
    metrics: Path = typer.Argument(..., exists=True, dir_okay=False),
    output: Path = typer.Option(Path(".embeddyn/evidence/traceability.json"), "--output", "-o"),
) -> None:
    from .digital_twin import verify_requirements
    result = verify_requirements(requirements, metrics)
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True), encoding="utf-8")
    typer.echo(json.dumps({"output": str(output), **result["summary"]}, indent=2))
    if result["summary"]["failed"] or result["summary"]["unresolved"]:
        raise typer.Exit(2)


@mechatronics_app.command("evidence-report")
def evidence_report(
    traceability: Path = typer.Argument(..., exists=True, dir_okay=False),
    comparison: Optional[Path] = typer.Option(None, "--comparison", exists=True, dir_okay=False),
    output: Path = typer.Option(Path(".embeddyn/evidence/report.md"), "--output", "-o"),
    run_id: Optional[str] = typer.Option(None, "--run-id"),
    database: Path = typer.Option(Path(".embeddyn/database/metadata.sqlite3"), "--database"),
    artifact_root: Path = typer.Option(Path(".embeddyn/artifacts"), "--artifact-root"),
) -> None:
    from .digital_twin import render_evidence_markdown
    traceability_data = json.loads(traceability.read_text(encoding="utf-8"))
    comparison_data = json.loads(comparison.read_text(encoding="utf-8")) if comparison else None
    rendered = render_evidence_markdown(traceability_data, comparison_data)
    output = output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(rendered, encoding="utf-8")
    report_id = uuid.uuid4().hex
    artifact_store = ContentAddressedStore(artifact_root)
    artifact = artifact_store.add_file(output, created_by="phase6-evidence-report", media_type="text/markdown")
    database_service = MetadataDatabase(database)
    database_service.register_artifact(artifact)
    status = "passed" if traceability_data.get("summary", {}).get("failed", 0) == 0 and traceability_data.get("summary", {}).get("unresolved", 0) == 0 else "failed"
    database_service.register_evidence_report(report_id, output, status, traceability_data.get("summary", {}), run_id, artifact.digest)
    if run_id:
        database_service.link_artifact(run_id, artifact.digest, "evidence", output.name)
    typer.echo(json.dumps({"report_id": report_id, "status": status, "output": str(output), "artifact": artifact.to_dict()}, indent=2))


@mechatronics_app.command("import")
def import_command(
    source: Path = typer.Argument(..., exists=True, help="Hardware project folder or .zip (KiCad schematic + CubeMX/CubeIDE firmware)."),
    output: Path = typer.Option(Path(".embeddyn/imports/board"), "--output", "-o", help="Folder for the generated files."),
    title: Optional[str] = typer.Option(None, "--title", help="Project title (default: the source folder name)."),
    gcc: Optional[Path] = typer.Option(None, "--gcc", help="GNU Arm toolchain folder (default: $GCC_ARM or PATH)."),
    no_build: bool = typer.Option(False, "--no-build", help="Do not compile: use the firmware ELFs shipped with the project."),
    firmware: Optional[list[str]] = typer.Option(None, "--firmware", help="Only these firmware projects (name or folder). Repeatable."),
    substitute: Optional[list[str]] = typer.Option(None, "--substitute", help="Emulate a part as another library part: REF=PART_ID, e.g. U300=goertek-spl06-001. Repeatable."),
    parts: Optional[list[Path]] = typer.Option(None, "--parts", help="Extra part library YAML (same format as importer/parts.yaml). Repeatable."),
    renode_root: Optional[Path] = typer.Option(None, "--renode-root", help="Renode source tree with the platform files (default: $RENODE_ROOT)."),
) -> None:
    """Turn a board project into an emulated mechatronic system: Renode board, firmware, motion plant, report."""
    from .importer import import_project

    substitutions = {}
    for item in substitute or []:
        if "=" not in item:
            raise typer.BadParameter(f"--substitute needs REF=PART_ID, got {item!r}")
        ref, part = item.split("=", 1)
        substitutions[ref.strip()] = part.strip()
    result = import_project(source, output, title=title, gcc=gcc, build_firmware=not no_build,
                            firmware_filter=firmware, substitutions=substitutions, parts=parts, renode_root=renode_root)
    typer.echo(json.dumps({
        "output": str(result.out),
        "mcu": f"{result.plan.mcu_ref} {result.plan.mcu_part}",
        "devices": [f"{d.ref} {d.name} -> {d.model} on {d.bus}" for d in result.plan.devices],
        "firmware": [str(p) for p in result.firmware],
        "build_errors": result.build_errors,
        "findings": [f"{f.level}: {f.message}" for f in result.plan.findings],
        "files": sorted(result.files),
    }, indent=2))


board_app = typer.Typer(name="board", help="Bring a development or production board into embeddyn (KiCad, CubeMX, Renode, photo, YAML).",
                        no_args_is_help=True)
mechatronics_app.add_typer(board_app)


def _show_findings(findings: list[dict[str, str]]) -> None:
    for row in findings:
        typer.echo(f"  {row['level']:7} {row['message']}")


def _board_folder(board: str) -> Path:
    """A board folder, its board.yaml, or the id of a board the Lab lists."""
    from .boardkit import library, spec
    path = Path(board).expanduser()
    if path.is_file():
        return path.parent
    if (path / spec.FILE).is_file():
        return path
    for row in library.listing():
        if board in (row["id"], Path(row["folder"]).name):
            return Path(row["folder"])
    raise typer.BadParameter(f"{board}: neither a folder with {spec.FILE} nor a board of `board list`")


@board_app.command("list")
def board_list(
    chips_like: Optional[str] = typer.Option(None, "--chips", help="Instead list the Renode chips and boards whose name contains this."),
    parts: bool = typer.Option(False, "--parts", help="Instead list the kinds of parts a board can have, with their pins and options."),
) -> None:
    """Show your boards, the chips Renode can emulate, or the parts a board can have."""
    from .boardkit import chips, library
    from .boardkit.kinds import KINDS
    if parts:
        for kind in KINDS.values():
            pins = ", ".join(role.name if role.required else f"[{role.name}]" for role in kind.roles)
            options = ", ".join(f"{option.name}={option.default!r}" for option in kind.options)
            typer.echo(f"{kind.id:18} {kind.title}\n{'':18} pins: {pins or '-'}" + (f"\n{'':18} options: {options}" if options else ""))
        return
    if chips_like is not None:
        for row in chips.library():
            if chips_like.lower() in row["platform"].lower():
                typer.echo(f"{row['kind']:5} {row['platform']}")
        return
    for row in library.listing():
        typer.echo(f"{row['id']:24} {row['name']}  [{row.get('mcu', '')}]  {row['library'] + ': ' if row['library'] else ''}{row['folder']}" + (f"  ! {row['error']}" if row["error"] else ""))


@board_app.command("import")
def board_import(
    source: str = typer.Argument(..., help="A project folder, .zip, .kicad_pcb, .ioc, or the name of a Renode board."),
    mcu: str = typer.Option("", "--mcu", help="The microcontroller, when the files do not say."),
    platform: str = typer.Option("", "--platform", help="The Renode platform that emulates it, e.g. cpus/st/stm32f405."),
    board_id: str = typer.Option("", "--id", help="Id of the new board (default: from its name)."),
    photo: Optional[Path] = typer.Option(None, "--photo", exists=True, dir_okay=False, help="A photo from above: straightened, it becomes the background."),
    firmware: Optional[Path] = typer.Option(None, "--firmware", exists=True, dir_okay=False, help="The program it runs; copied into the board's folder."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Board folder to write (default: your boards folder, where the Lab finds it)."),
    to_library: Optional[str] = typer.Option(None, "--library", "-L", help="Save it in this private library (\"\" for your own boards folder; default: see `library use`)."),
    overwrite: bool = typer.Option(False, "--overwrite", help="Replace a board.yaml that exists."),
) -> None:
    """Read a board from its design files and save it as a board of the Lab."""
    import tempfile
    from .boardkit import importers, library, spec
    with tempfile.TemporaryDirectory(prefix="embeddyn-board-") as work:
        path = Path(source).expanduser()
        try:
            draft = importers.from_path(path, Path(work), mcu, platform) if path.exists() else importers.from_renode(source)
            raw, files = draft.raw, dict(draft.files)
            if board_id:
                raw["id"] = board_id
            if firmware:
                raw["firmware"], files[firmware.name] = firmware.name, firmware
            if photo:
                sized = raw.get("size") or (0, 0)
                made = importers.straighten_photo(photo, Path(work) / "photo.jpg", *(float(v) for v in sized))
                raw["photo"], files["photo.jpg"] = "photo.jpg", Path(work) / "photo.jpg"
                raw.setdefault("size", made["size"])
            folder = output or library.home(to_library) / str(raw["id"])
            if (folder / spec.FILE).exists() and not overwrite:
                raise typer.BadParameter(f"{folder / spec.FILE} exists: choose --id or --output, or pass --overwrite")
            folder, built = library.save(raw, files, folder)
        except (spec.BoardError, ValueError, LookupError, OSError) as error:
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from None
    _show_findings([*draft.findings, *(f for f in built.findings if f not in draft.findings)])
    typer.echo(f"{built.board.name}: {folder / spec.FILE}")
    typer.echo(f"next: embeddyn mechatronics board check {folder}   (or edit it in the Lab: + Board...)")


@board_app.command("find")
def board_find(
    text: str = typer.Argument(..., help="Part of the board's name, its maker or its microcontroller."),
    limit: int = typer.Option(20, "--limit", min=1, help="How many to show."),
) -> None:
    """Search the dev boards `board fetch` can bring in by name."""
    from .boardkit import chips, zephyr
    found = zephyr.search(text, limit)
    for entry in found:
        chip = next((f for f in (chips.find(s) for s in entry.socs) if f), None) if chips.platforms_root() else None
        state = "" if chips.platforms_root() is None else "runs in Renode" if chip and chip[1] else "a similar chip runs in Renode" if chip else "no chip in Renode yet"
        typer.echo(f"{entry.name:34} {entry.title}  [{', '.join(entry.socs[:3])}]  {state}")
    if not found:
        typer.echo(f"nothing called {text!r} among {len(zephyr.boards())} boards", err=True)
        raise typer.Exit(1)


def _show_documents(found: list) -> None:
    for d in found:
        if d.file:
            typer.echo(f"  {d.kind:9} {d.title}: {d.file}" + (f" ({d.pages} pages)" if d.pages else ""))
        elif d.kind != "page":
            typer.echo(f"  {d.kind:9} {d.title}: {d.problem or 'not fetched'}" + ("" if d.problem and d.urls and d.urls[0] in d.problem or not d.urls else f"  {d.urls[0]}"))


def _size(text: str) -> Optional[tuple[float, float]]:
    if not text:
        return None
    try:
        width, height = (float(v) for v in text.lower().replace("×", "x").split("x"))
    except ValueError:
        raise typer.BadParameter(f"{text}: write the size as 70x82.5, in millimetres") from None
    return width, height


@board_app.command("fetch")
def board_fetch(
    name: str = typer.Argument(..., help="The board's name, e.g. nucleo_f411re or rpi_pico (see `board find`)."),
    size: str = typer.Option("", "--size", help="Its size in mm, e.g. 70x82.5, when no document says."),
    variant: str = typer.Option("", "--variant", help="Which processor or revision of the board, when it has several."),
    everything: bool = typer.Option(False, "--all", help="Also fetch the reference manuals (often 1000 pages and more)."),
    documents: bool = typer.Option(True, "--documents/--no-documents", help="Fetch the manual, datasheets and schematic."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Board folder to write (default: your boards folder, where the Lab finds it)."),
    to_library: Optional[str] = typer.Option(None, "--library", "-L", help="Save it in this private library (\"\" for your own boards folder; default: see `library use`)."),
    overwrite: bool = typer.Option(False, "--overwrite", help="Replace a board.yaml that exists."),
) -> None:
    """Bring a dev board in by its name: datasheets, parts, pins, photo and 3-D model from the internet."""
    import tempfile
    from .boardkit import library, net, online, solid, spec
    with tempfile.TemporaryDirectory(prefix="embeddyn-board-") as work:
        try:
            draft, found = online.bring(name, Path(work), variant, _size(size), documents, everything, lambda text: typer.echo(f"  {text}", err=True))
            folder = output or library.home(to_library) / str(draft.raw["id"])
            if (folder / spec.FILE).exists() and not overwrite:
                raise typer.BadParameter(f"{folder / spec.FILE} exists: choose --output, or pass --overwrite")
            folder, built, problem = online.store(draft, folder)
        except (spec.BoardError, net.FetchError, ValueError, LookupError, OSError) as error:
            typer.echo(f"error: {error}", err=True)
            raise typer.Exit(1) from None
    made, photo = online.solid_of(folder)
    (folder / "board.glb").write_bytes(solid.glb(made, photo))
    _show_findings([*draft.findings, *(f for f in (built.findings if built else []) if f not in draft.findings)])
    if documents:
        typer.echo("documents:")
        _show_documents(found)
    typer.echo(f"{draft.raw['name']}: {folder / spec.FILE}")
    typer.echo(f"3-D model: {folder / 'board.glb'}")
    typer.echo(f"it does not run yet: {problem}" if problem else f"next: embeddyn mechatronics board check {folder}   (or open it in the Lab: + Board...)")


@board_app.command("datasheets")
def board_datasheets(
    board: str = typer.Argument(..., help="A board of `board list`, one that comes with embeddyn, or one of `board find`."),
    everything: bool = typer.Option(False, "--all", help="Also the reference manuals."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Only show where they are."),
) -> None:
    """Fetch the manual, schematic and datasheets of a dev board into the datasheet folder."""
    from .boardkit import documents, net, online, spec
    try:
        title, found = online.documents_of_board(board)
    except (spec.BoardError, net.FetchError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    found = [d for d in found if d.kind in online.NECESSARY or everything and d.kind == "reference"]
    typer.echo(f"{title}: {len(found)} documents" + ("" if found else ", no address is known"))
    if not dry_run:
        documents.get_all(found)
    _show_documents(found)
    if any(d.file for d in found):
        typer.echo(f"in {documents.folder()}")
    raise typer.Exit(0 if dry_run or not found or any(d.file for d in found) else 1)


@board_app.command("model")
def board_model(
    board: str = typer.Argument(..., help="A board folder, its board.yaml, or the id of any board of the Lab that has a picture."),
    output: Path = typer.Option(Path("board.glb"), "--output", "-o", help="The glTF file to write."),
) -> None:
    """Write the 3-D model of a board as .glb, for Blender, a CAD program or a simulator."""
    from .boardkit import online, solid
    from .devboards import BY_ID
    own = BY_ID.get(board)
    if own is not None and not own.panel:
        typer.echo(f"error: embeddyn has no picture of {own.name} yet: bring it in with `board fetch`", err=True)
        raise typer.Exit(1)
    made, photo = (solid.model(own.panel), None) if own else online.solid_of(_board_folder(board))
    output.write_bytes(solid.glb(made, photo))
    typer.echo(f"{output}: {made['size'][0]:g} x {made['size'][2]:g} mm, {made['size'][1]:g} mm high, {len(made['shape'])} pieces")


@board_app.command("exact")
def board_exact(
    files: list[Path] = typer.Argument(..., help="A .kicad_pcb, or Gerber and drill files (a folder, a .zip or the files)."),
    pos: list[Path] = typer.Option([], "--pos", help="Pick-and-place file (else one among the files is used)."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="The .glb to write (default: beside the board)."),
    picture: Optional[Path] = typer.Option(None, "--png", help="Also write a picture of it (PNG)."),
    mask: str = typer.Option("", "--mask", help="Solder mask colour (green, blue, red, black, white, #rrggbb); default: from the files."),
    finish: str = typer.Option("", "--finish", help="Pad finish: ENIG (gold), HASL (silver), OSP (copper); default: from the files."),
    texture: int = typer.Option(4096, "--texture", help="Longest side of the face pictures, px."),
) -> None:
    """Write the exact 3-D board (outline, holes, copper, mask, silk, parts) as .glb. KiCad's 3-D models come from
    the folder in EMBEDDYN_KICAD_3D; parts without one get a body made from their package."""
    from .exact3d.__main__ import main as exact
    args = [str(f) for f in files] + [a for p in pos for a in ("--pos", str(p))] + ["--texture", str(texture)]
    args += ["--glb", str(output)] if output else []
    args += ["--png", str(picture)] if picture else []
    args += ["--mask", mask] if mask else []
    args += ["--finish", finish] if finish else []
    try:
        raise typer.Exit(exact(args))
    except (OSError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None


@board_app.command("new")
def board_new(
    mcu: str = typer.Argument(..., help="The microcontroller, e.g. STM32F411CEU6."),
    name: str = typer.Option("My board", "--name", help="What the board is called."),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Board folder to write (default: your boards folder)."),
    to_library: Optional[str] = typer.Option(None, "--library", "-L", help="Save it in this private library (\"\" for your own boards folder; default: see `library use`)."),
) -> None:
    """Start a board.yaml with one LED and one button to fill in."""
    from .boardkit import chips, library, spec
    found = chips.find(mcu)
    if found is None:
        typer.echo(f"error: Renode has no chip called {mcu} (see `board list --chips ...`)", err=True)
        raise typer.Exit(1)
    chip, board_id = chips.load(found[0]), spec.identifier(name)
    port = next(iter(chip.names("gpio")), "gpio")
    raw = {"id": board_id, "name": name, "mcu": mcu, "platform": found[0], "size": [80, 50], "parts": [
        {"id": "led1", "kind": "led", "label": "LED 1", "pin": f"{port} 0", "color": "green", "at": [12, 10]},
        {"id": "button1", "kind": "button", "label": "Button 1", "pin": f"{port} 1", "at": [12, 25]}]}
    try:
        folder = output or library.home(to_library) / board_id
    except ValueError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    if (folder / spec.FILE).exists():
        raise typer.BadParameter(f"{folder / spec.FILE} exists")
    try:
        folder, built = library.save(raw, None, folder)
    except spec.BoardError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    _show_findings(built.findings)
    typer.echo(str(folder / spec.FILE))


@board_app.command("check")
def board_check(
    board: str = typer.Argument(..., help="A board folder, its board.yaml, or a board's id."),
    firmware: Optional[Path] = typer.Option(None, "--firmware", exists=True, dir_okay=False, help="Run this program instead of the board's own."),
    seconds: float = typer.Option(1.0, "--seconds", min=0.001, help="Virtual time to run the firmware for."),
    as_json: bool = typer.Option(False, "--json", help="Print everything as JSON."),
) -> None:
    """Load the board in Renode, ask every part for an answer and start its firmware."""
    from .boardkit import check, library, spec
    try:
        built = library.load(_board_folder(board))
    except spec.BoardError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    result = check.run(built.board, firmware, seconds)
    failed = not result["ok"] or bool(built.errors)
    if as_json:
        typer.echo(json.dumps({**result, "findings": built.findings}, indent=2))
        raise typer.Exit(1 if failed else 0)
    _show_findings(built.findings)
    typer.echo(f"Renode: {result['error']}" if result["error"] else f"Renode: ok, {len(result['parts'])} signals answer")
    for line in result["console"]:
        typer.echo(f"  | {line}")
    raise typer.Exit(1 if failed else 0)


machine_app = typer.Typer(name="machine", help="Whole machines: a system of parts as a project, and the tree of what is in one.", no_args_is_help=True)
mechatronics_app.add_typer(machine_app)


@machine_app.command("list")
def machine_list() -> None:
    """The machines to begin with, and the systems you saved (Add component > System)."""
    from .gui import machines, partkinds
    for start in machines.starts()["system"]:
        if start["doc"]["members"]:
            typer.echo(f"{start['doc']['name']:24} start   {start['text']}")
    for part in partkinds.library_parts():
        if part.get("made") == "system":
            typer.echo(f"{part['id']:24} saved   {part.get('label') or part.get('name') or ''}")


@machine_app.command("new")
def machine_new(
    system: str = typer.Argument(..., help="A name from 'machine list', or a .part.json file of a system."),
    project_file: Path = typer.Argument(..., help="The project to write (.yaml)."),
    values: list[str] = typer.Option([], "--set", help="A value of the system: --set mass=60. As often as needed."),
    duration: float = typer.Option(20.0, "--duration", help="How long a run lasts [s]."),
    step: float = typer.Option(0.004, "--step", help="The macro step [s]."),
) -> None:
    """Make a project of a whole machine: every part of it placed, wired and grouped."""
    from .gui import machines, partkinds, systemparts
    from .gui.document import raw_from_graph, to_yaml
    if project_file.suffix not in {".yaml", ".yml"}:
        raise typer.BadParameter("the project is a .yaml file")
    if project_file.exists():
        raise typer.BadParameter(f"{project_file} is there already")

    def make() -> dict[str, Any]:
        wanted, doc, part = system.strip().lower(), None, None
        if system.endswith(".json"):
            doc = json.loads(Path(system).expanduser().read_text(encoding="utf-8"))
        else:
            doc = next((s["doc"] for s in machines.starts()["system"] if s["doc"]["members"] and s["doc"]["name"].lower() == wanted), None)
            part = next((p for p in partkinds.library_parts() if p.get("made") == "system" and wanted in (p["id"].lower(), p["id"].lower().removeprefix("user_"))), None)
        if doc is None and part is None:
            raise ValueError(f"there is no machine {system}: see 'machine list'")
        given = {}
        for text in values:
            name, eq, value = text.partition("=")
            if not eq:
                raise ValueError(f"--set {text}: write name=value")
            given[name.strip()] = float(value)
        if given or doc is not None:
            doc = json.loads(json.dumps(doc if doc is not None else part["system"]))
            known = {v["name"]: v for v in doc.get("values") or []}
            for name, value in given.items():
                if name not in known:
                    raise ValueError(f"{doc.get('name') or system} has no value {name}: it has {', '.join(known) or 'none'}")
                known[name]["value"] = value
            found = partkinds.check({"id": "machine", **doc})
            if found["errors"]:
                raise ValueError("; ".join(found["errors"]))
            base = re.sub(r"[^a-z0-9]+", "_", str(doc.get("name") or "machine").lower()).strip("_") or "machine"
            base = f"machine_{base}" if base[0].isdigit() else base          # a name such as 3-D printer
            taken, k = {p["id"] for p in partkinds.library_parts()}, 1
            while f"user_{base}{k if k > 1 else ''}" in taken:                # a machine you saved stays as it is
                k += 1
            part_id = partkinds.save({**doc, "id": f"{base}{k if k > 1 else ''}"})["part"]
        else:
            part_id = part["id"]
        root = project_file.expanduser().resolve().parent
        root.mkdir(parents=True, exist_ok=True)
        graph = {"name": project_file.stem, "description": str((doc or {}).get("description") or ""), "duration_seconds": duration, "step_seconds": step,
                 "root": str(root), "path": None, "nodes": [], "wires": [], "signals": {}, "extra": {}}
        return systemparts.place(graph, part_id)

    try:
        made = make()
    except (ValueError, LookupError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    project_file.write_text(to_yaml(raw_from_graph(made["graph"])), encoding="utf-8")
    typer.echo(f"{project_file}: {len(made['graph']['nodes'])} parts, {len(made['graph']['wires'])} wires")
    typer.echo(f"next: embeddyn mechatronics run {project_file}")


@machine_app.command("tree")
def machine_tree(
    project_file: Path = typer.Argument(..., exists=True, dir_okay=False),
    parts: bool = typer.Option(True, "--parts/--no-parts", help="Also the parts, not only the subsystems."),
    as_json: bool = typer.Option(False, "--json", help="Print the tree as JSON."),
) -> None:
    """The tree of a project: machine, subsystems, parts (the same as in the Lab's status bar)."""
    from .gui import systemparts
    from .gui.document import load_graph
    tree = systemparts.tree(load_graph(project_file))
    if as_json:
        typer.echo(json.dumps(tree, indent=2, ensure_ascii=False))
        return

    def show(at: dict[str, Any], depth: int) -> None:
        typer.echo(f"{'  ' * depth}{at['name']}  ({len(at['all'])})")
        for child in at["children"]:
            show(child, depth + 1)
        for part in at["parts"] if parts else []:
            typer.echo(f"{'  ' * (depth + 1)}- {part}")
    show(tree, 0)


library_app = typer.Typer(name="library", help="Private libraries: your company's boards, parts and designs, in a repository of their own.",
                          no_args_is_help=True)
mechatronics_app.add_typer(library_app)


def _library(action):
    """Run it; a LibraryError becomes a message and exit code 1."""
    try:
        return action()
    except (ValueError, OSError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None


@library_app.command("new")
def library_new(
    folder: Path = typer.Argument(..., help="Where it goes: any folder outside embeddyn."),
    name: str = typer.Option("", "--name", help="What it is called (default: the folder's name)."),
    git: bool = typer.Option(True, "--git/--no-git", help="Make the folder a git repository."),
    use: bool = typer.Option(False, "--default", help="Save new boards and parts there from now on."),
) -> None:
    """Start a private library and use it."""
    from . import libraries
    made = _library(lambda: libraries.new(folder, name, git=git, make_default=use))
    typer.echo(f"{made.name} ({made.id}): {made.path}")
    typer.echo(f"next: embeddyn mechatronics board new STM32F411CEU6 --name \"My board\" --library {made.id}")


@library_app.command("add")
def library_add(
    source: str = typer.Argument(..., help="The folder of a library, or the address of its git repository."),
    folder: Optional[Path] = typer.Option(None, "--folder", help="Where to clone a repository to (default: the Studio's data folder)."),
    use: bool = typer.Option(False, "--default", help="Save new boards and parts there from now on."),
) -> None:
    """Use a library that exists: a folder, or a git repository to clone."""
    from . import libraries
    here = Path(source).expanduser()
    made = _library(lambda: libraries.add(here, use) if here.is_dir() and not folder else libraries.clone(source, folder, use))
    count = made.as_dict()
    typer.echo(f"{made.name} ({made.id}): {count['boards']} boards, {count['parts']} parts, {count['designs']} designs in {made.path}")


@library_app.command("list")
def library_list(as_json: bool = typer.Option(False, "--json", help="Print everything as JSON.")) -> None:
    """Show your private libraries and the state of their repositories."""
    from . import libraries
    rows = [{**x.as_dict(), **({} if x.problem else libraries.state(x))} for x in libraries.libraries(usable=False, plugins=False)]
    if as_json:
        typer.echo(json.dumps(rows, indent=2))
        return
    for row in rows:
        typer.echo(f"{row['id']:20} {row['name']}{'  (default)' if row['default'] else ''}\n{'':20} {row['path']}")
        if row["problem"]:
            typer.echo(f"{'':20} ! {row['problem']}")
            continue
        git = "not in git" if not row["git"] else ", ".join(filter(None, [
            f"{row['changed']} files not committed" if row["changed"] else "", f"{row['ahead']} commits not pushed" if row["ahead"] else "",
            "" if row["remote"] else "no remote: only on this computer"])) or "in step with git"
        typer.echo(f"{'':20} {row['boards']} boards, {row['parts']} parts, {row['designs']} designs; {git}")
    if not rows:
        typer.echo("no library yet: embeddyn mechatronics library new ~/company-boards --name \"Company boards\"")


@library_app.command("use")
def library_use(library: str = typer.Argument("", help="Its id; leave out to go back to your personal folders.")) -> None:
    """Choose where new boards and parts are saved."""
    from . import libraries
    chosen = _library(lambda: libraries.use(library))
    typer.echo(f"new boards and parts go to {chosen.path}" if chosen else "new boards and parts go to your personal folders")


@library_app.command("remove")
def library_remove(library: str = typer.Argument(..., help="Its id or folder.")) -> None:
    """Stop using a library. Nothing is deleted."""
    from . import libraries
    typer.echo(f"no longer used; its files stay in {_library(lambda: libraries.forget(library))}")


@library_app.command("update")
def library_update(library: Optional[str] = typer.Argument(None, help="Its id (default: every library that is in git).")) -> None:
    """Get what others pushed to a library (git pull, fast-forward only)."""
    from . import libraries
    chosen = [_library(lambda: libraries.find(library))] if library else [x for x in libraries.libraries(plugins=False) if libraries.state(x).get("remote")]
    for one in chosen:
        typer.echo(f"{one.name}: {_library(lambda: libraries.update(one))}")


@mechatronics_app.command("hall")
def production_hall(
    hall: str = typer.Argument("", help="A hall's file (.hall.yaml), or the name of one of the Lab's halls."),
    example: Optional[Path] = typer.Option(None, "--example", help="Write the example hall into this file, to begin from."),
    kind: str = typer.Option("shop", "--kind", help="Which example: shop (44 machines), or heavy (large CNC machines and lasers, with people who walk, rest, tire and make mistakes)."),
    compare: bool = typer.Option(True, help="Also say what one more machine, other cutting speeds and so on would do."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """When the orders of a production hall are ready, and how many tools they take."""
    import yaml
    from .gui import hall as halls
    from .hall import ready, study
    if example:
        if example.exists():
            raise typer.BadParameter(f"{example} is there already")
        try:
            doc = ready.of(kind)
        except ValueError as error:
            raise typer.BadParameter(str(error)) from None
        example.write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True), encoding="utf-8")
        typer.echo(f"wrote {example}")
        return
    if not hall:
        typer.echo("\n".join(halls.names()) or "no hall is saved yet: --example FILE writes one to begin from")
        return
    path = Path(hall)
    try:
        path = path if path.is_file() else halls.path_of(hall)
        said = {"what": ""}

        def tell(what: str, share: float) -> None:
            if what != said["what"]:
                said["what"] = what
                typer.echo(f"working out {what} ...", err=True)
        answer = study.study(halls.read(path), path.parent, tell, compare=compare)
    except (LookupError, ValueError, FileNotFoundError) as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(json.dumps({k: v for k, v in answer.items() if k not in ("trace", "moves")}, indent=1) if as_json else "\n".join(study.lines(answer)))


@mechatronics_app.command("cryo")
def cryogenics(
    design: str = typer.Argument("", help="A design's file (.cryo.yaml), the name of one of the Lab's, or a ready one (none: lists them)."),
    example: Optional[Path] = typer.Option(None, "--example", help="Write the ready design into this file, to begin from."),
    parts: Optional[Path] = typer.Option(None, "--parts", help="Write its material list into this CSV file."),
    steps: bool = typer.Option(False, "--steps", help="Also say how to build it, step by step."),
    drawings: Optional[Path] = typer.Option(None, "--drawings", help="Write its workshop drawings (SVG) and flat parts (DXF) into this folder; for a closed 4 K cryostat."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """A cryostat (MRI magnet, dilution refrigerator, 4 K, dewar): temperatures, heat loads, magnet, material list."""
    from .cryo import build, ready, study
    from .cryo import drawings as sheets
    from .gui import cryo as lab
    if not design:
        typer.echo("\n".join([*(f"{c['id']}: {c['name']}" for c in ready.cards()), *(f"yours: {n}" for n in lab.names())]))
        return
    try:
        doc = ready.design(design) if design in ready.READY else lab.read(Path(design) if Path(design).is_file() else lab.path_of(design))
        if example:
            if example.exists():
                raise ValueError(f"{example} is there already")
            example.write_text(lab.written(doc), encoding="utf-8")
            typer.echo(f"wrote {example}")
            return
        found = study.study(doc)
        drawn = sheets.files(doc) if drawings else {}
    except (LookupError, ValueError) as error:
        raise typer.BadParameter(str(error)) from None
    if drawings:
        drawings.mkdir(parents=True, exist_ok=True)
        for file, text in drawn.items():
            (drawings / file).write_text(text, encoding="utf-8", newline="")
        typer.echo("\n".join([f"wrote {len(drawn)} files into {drawings}", *(f"does not fit: {p}" for p in sheets.geometry(doc)["problems"])]), err=True)
    if parts:
        parts.write_text(build.as_csv(found["parts"]), encoding="utf-8")
    lines = study.report(found)
    if steps:
        for n, step in enumerate(found["steps"], 1):
            lines += [f"{n}. {step['title']}", *(f"   - {t}" for t in step["do"]), f"   Go on when: {step['test']}"]
    typer.echo(json.dumps(found, indent=1) if as_json else "\n".join(lines))


@mechatronics_app.command("gears")
def gears_(
    drive_: str = typer.Argument("", metavar="DRIVE", help="A file (.gears.json) or the name of one of the Lab's drives (none: lists them)."),
    find: str = typer.Option("", "--find", help="Look for teeth instead: gearbox, planetary, timing or belt."),
    rpm: float = typer.Option(120, "--rpm", help="With --find: the speed that goes in."),
    to: float = typer.Option(10, "--to", help="With --find: the speed that comes out."),
    want: Optional[list[str]] = typer.Option(None, "--want", help="With --find: one more wish, such as tolerance=1, room=distance, distance=40, module=1, profile=HTD5M. May be given again."),
    part: Optional[list[str]] = typer.Option(None, "--part", help="Only this part, by its number. May be given again."),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Write a file: .stl (.zip for several parts), .step, .dxf, .svg, or .gears.json with what --find found first."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """Gears, racks, planetary sets and belt pulleys: speeds, forces and files of a drive, or teeth for a speed (the Lab's Gears workspace)."""
    from .gears import drive, files, wizard
    from .gui import gears as lab
    try:
        if find:
            wishes = dict(w.split("=", 1) for w in want or [] if "=" in w)
            if len(wishes) != len(want or []):
                raise ValueError("a wish looks like name=value")
            plans = wizard.plans(find, {"rpm": rpm, "out": to, **wishes})
            if not as_json:
                typer.echo("\n".join(f"{n}. {p['title']}  {p.get('profile') or ''}{'module ' + format(p['module'], 'g') if 'module' in p else ''}  {p['out']:.3f} rpm ({p['error']:+.2f} %)" + (f"  shafts {p['distance']:.2f} mm" if "distance" in p else "") for n, p in enumerate(plans, 1)) or "nothing fits")
            if not plans:
                raise typer.Exit(1)
            doc = plans[0]["design"]
        elif not drive_:
            typer.echo("\n".join(lab.names()) or "no drives yet")
            return
        else:
            doc, plans = lab.read(Path(drive_) if Path(drive_).is_file() else lab.path_of(drive_)), None
        found = drive.solved(doc)
        unknown = set(part or []) - {o["id"] for o in found["rows"]}
        if unknown:
            raise LookupError("there is no part " + ", ".join(sorted(unknown)))
        if out and out.suffix.lower() == ".json":
            out.write_text(json.dumps(doc, indent=1), encoding="utf-8")
        elif out:
            data, called = files.write({**doc, "name": doc.get("name") or out.stem}, "stl" if out.suffix.lower() == ".zip" else out.suffix.lower().lstrip("."), part)
            if Path(called).suffix != out.suffix.lower():
                raise ValueError("several parts make several STL files: end the name in .zip, or choose one with --part")
            out.write_bytes(data)
    except (LookupError, ValueError) as error:
        raise typer.BadParameter(f"part {error.part}: {error}" if isinstance(error, drive.Wrong) else str(error)) from None
    if as_json:
        typer.echo(json.dumps({"plans": plans, "parts": [{"id": o["id"], "kind": o["kind"], "rpm": o["rpm"], "at": o["at"], "facts": drive.facts(o, found)} for o in found["rows"]], "notes": found["notes"], "out": str(out) if out else None}, indent=1, default=lambda v: v.tolist()))
    else:
        if not find:
            typer.echo("\n".join([*(f"{o['id']}  {o['name'] or o['kind']}  " + (f"{o['v']:.3f} mm/s" if o["kind"] == "rack" else f"{o['rpm']:.3f} rpm  {o['torque']:.3f} N·m") for o in found["rows"]), *(f"{n['level']}: part {n['part']}: {n['text']}" for n in found["notes"])]))
        if out:
            typer.echo(f"wrote {out}")


@mechatronics_app.command("watch")
def watch_(
    watch: str = typer.Argument("", metavar="WATCH", help="A file (.watch.json), the name of one of the Lab's watches, or of an example (none: lists them)."),
    find: float = typer.Option(0, "--find", help="Look for a train with this many beats an hour instead, such as 28800."),
    reserve: float = typer.Option(40, "--reserve", help="With --find: hours that it runs, at least."),
    leaves: int = typer.Option(7, "--leaves", help="With --find: leaves of the thinnest pinion, at least."),
    listen: Optional[Path] = typer.Option(None, "--listen", help="Measure a recording (.wav) of a real watch: rate, amplitude, beat error."),
    lift: float = typer.Option(52, "--lift", help="With --listen: the lift angle of that watch, degrees."),
    part: Optional[list[str]] = typer.Option(None, "--part", help="Only this part, by its name in the parts list. May be given again."),
    scale: float = typer.Option(1, "--scale", help="Files of this many times the size: 10 makes a model that can be printed."),
    strong: bool = typer.Option(False, "--strength", help="Also the stress in teeth, arbors, springs and the balance in a knock, by SolidCraft's solvers."),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Write a file: .zip or .stl, .step, .dxf, .svg, .csv (parts list), .wav (its ticking), or .watch.json."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """A mechanical watch: rate, amplitude and power reserve of a design, its files, a search for trains, or the timing of a recorded one (the Lab's Watch workspace)."""
    from .gui import mechanical
    from .gui import watch as lab
    from .watch import design, files, strength, timing, wizard
    try:
        if listen:
            if listen.stat().st_size > timing.MOST:
                raise ValueError("this recording is too large: half a minute is enough")
            r = lab.listen(listen.read_bytes(), {"lift": str(lift)})
            heard = f"{r['amplitude']:.0f}°" if r["amplitude"] else "not heard"
            typer.echo(json.dumps(r, indent=1) if as_json else f"{r['beats']} beats an hour  rate {r['rate']:+.1f} s/day  amplitude {heard}  beat error {r['error']:.1f} ms  ({r['count']} beats, {r['missed']} not clear)")
            return
        plans = None
        if watch:
            doc = lab.read(Path(watch)) if Path(watch).is_file() else design.example(watch) if watch in design.EXAMPLES else lab.read(lab.path_of(watch))
        elif find:
            doc = design.new()
        else:
            typer.echo("\n".join([*(f"{n}  (example)" for n in design.EXAMPLES), *lab.names()]))
            return
        if find:
            plans = wizard.plans({"beats": find, "reserve": reserve, "leaves": leaves}, doc.get("settings"))
            if not as_json:
                typer.echo("\n".join(f"{n}. {q['title']}  {q['hours']:.0f} h" for n, q in enumerate(plans, 1)))
            doc = {**doc, "settings": {**plans[0]["settings"], **design.arranged(design.Watch({"settings": plans[0]["settings"]}))}}
        made = design.Watch(doc)
        now, course = made.at(), made.reserve(40)
        if out and out.suffix.lower() == ".json":
            out.write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
        elif out:
            ending = "stl" if out.suffix.lower() == ".zip" else out.suffix.lower().lstrip(".")
            data, called = files.write({**doc, "name": doc.get("name") or out.stem}, ending, part, scale)
            if Path(called).suffix != out.suffix.lower():
                raise ValueError("several parts make several STL files: end the name in .zip, or choose one with --part")
            out.write_bytes(data)
        held = strength.study(made) if strong else []
    except strength.NoSolver as error:
        typer.echo(f"{error}: open the Strength page of the Lab's Watch workspace once, or build it in externals/solidcraft: {mechanical.BUILD_SOLVER}", err=True)
        raise typer.Exit(1) from None
    except (LookupError, ValueError, OSError) as error:
        raise typer.BadParameter(f"{design.BY[error.field]['title']}: {error}" if isinstance(error, design.Wrong) and error.field in design.BY else str(error)) from None
    facts, notes = design.facts(made, now, course), design.notes(made, now)
    if as_json:
        typer.echo(json.dumps(lab._plain({"plans": plans, "settings": doc["settings"], "facts": facts, "notes": notes, **({"strength": [{k: v for k, v in q.items() if k != "picture"} for q in held]} if strong else {}), "out": str(out) if out else None}), indent=1))
        return
    said = lambda v: " / ".join(map(said, v)) if isinstance(v, (list, tuple)) else "-" if v is None else f"{v:.4g}" if isinstance(v, (int, float)) and abs(v) < 1000 else f"{v:.0f}" if isinstance(v, (int, float)) else str(v)     # noqa: E731
    typer.echo("\n".join([*(line for g in facts for line in (g["title"], *(f"  {a}: {said(v)} {u}".rstrip() for a, v, u in g["rows"]))), *(f"{n['level']}: {n['text']}" for n in notes),
                          *(["Strength, the weakest first", *(f"  {q['title']}: " + (q.get("error") or f"safety {q['safety']:.2f}, {q['stress']:.4g} MPa ({q['load']})") for q in sorted(held, key=lambda q: q["safety"] or 0))] if held else [])]))
    if out:
        typer.echo(f"wrote {out}")


@mechatronics_app.command("laser")
def laser_cutter(
    drawing: str = typer.Argument("", help="A file (.laser.json, .svg, .dxf, .lbrn2, .pdf, .png, .jpg) or the name of one of the Lab's drawings (none: lists them)."),
    out: Optional[Path] = typer.Option(None, "--out", "-o", help="Write the G-code into this file, or another drawing if it ends in .svg, .dxf, .lbrn2 or .pdf."),
    speed: Optional[float] = typer.Option(None, "--speed", min=0.1, help="Speed in mm/s, for each layer."),
    power: Optional[float] = typer.Option(None, "--power", min=0, max=100, help="Power in percent, for each layer."),
    passes: Optional[int] = typer.Option(None, "--passes", min=1, max=200, help="How often, for each layer."),
    dialect: str = typer.Option("", "--dialect", help="What the machine understands: grbl (also grblHAL and FluidNC), marlin, smoothie."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """A drawing for a laser cutter: what is wrong with it, how long it takes, its G-code (the Lab's Laser workspace)."""
    from .gui import laser as lab
    from .laser import check, files, gcode, plan
    if not drawing:
        typer.echo("\n".join(lab.names()) or "no drawings yet")
        return
    try:
        path = Path(drawing) if Path(drawing).is_file() else lab.path_of(drawing)
        if not path.is_file():
            raise LookupError(f"there is no drawing {drawing!r}")
        doc = json.loads(path.read_text(encoding="utf-8")) if path.name.endswith(".json") else files.read(path.name, path.read_bytes())
        for layer in doc["layers"]:
            layer["output"] = layer.get("output", True)
            for step in layer.get("steps") or []:
                step.update({k: v for k, v in (("speed", speed), ("power", power), ("passes", passes)) if v is not None})
        if dialect:
            if dialect not in gcode.DIALECTS:
                raise ValueError("the dialect is one of " + ", ".join(gcode.DIALECTS))
            doc["machine"] = {**(doc.get("machine") or {}), "dialect": dialect}
        wrong, runs = check.checks(doc), plan.plan(doc)
        sums = plan.timed(runs, gcode.machine_of(doc))
        if out:
            out.write_bytes(files.write(doc, out.suffix.lower()) if out.suffix.lower() in files.WRITES else gcode.write(doc, runs, path.stem).encode())
    except (LookupError, ValueError) as error:
        raise typer.BadParameter(str(error)) from None
    if as_json:
        typer.echo(json.dumps({"time": sums, "checks": wrong, "notes": doc.get("notes") or [], "layers": doc["layers"], "out": str(out) if out else None}, indent=1, default=float))
    else:
        typer.echo("\n".join([f"takes about {sums['time']:.0f} s", *(f"{c['level']}: {c['text']}" for c in wrong), *(f"left out: {n}" for n in doc.get("notes") or []), *([f"wrote {out}"] if out else [])]))
    if any(c["level"] == "error" for c in wrong):
        raise typer.Exit(1)


@mechatronics_app.command("slice")
def slice_models(
    models: Optional[list[Path]] = typer.Argument(None, help="Models (STL, 3MF, OBJ, AMF, STEP), or one plate saved by the Lab."),
    printer: str = typer.Option("", "--printer", help="The printer's whole name, or a part of it. Alone: lists the printers it fits."),
    process: str = typer.Option("", "--process", help="The print profile (default: the printer's own)."),
    filament: str = typer.Option("", "--filament", help="The filament (default: the printer's own)."),
    setting: Optional[list[str]] = typer.Option(None, "--set", help="A setting of OrcaSlicer, such as sparse_infill_density=30%. May be given again."),
    out: Path = typer.Option(Path("plate.gcode"), "--out", "-o", help="The G-code file."),
    setup: bool = typer.Option(False, "--setup", help="Fetch OrcaSlicer first, if it is not here (about 200 MB)."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """Slice models for a 3-D printer with OrcaSlicer, without its window (the Lab's Slicer workspace)."""
    import tempfile
    import time

    from .slicing import engine, job, meshes, profiles, project
    if setup and not engine.status()["ready"]:
        typer.echo("fetching OrcaSlicer ...", err=True)
        engine.set_up([])
    if not engine.status()["ready"]:
        raise typer.BadParameter("OrcaSlicer is not here yet: add --setup, or open the Lab's Slicer workspace once")
    fits = [p for p in profiles.printers() if printer.lower() in p["name"].lower()]
    fits = [p for p in fits if p["name"].lower() == printer.lower()] or fits
    if not models:
        typer.echo("\n".join(p["name"] for p in fits) or "no printer is called so")
        return
    try:
        with tempfile.TemporaryDirectory(prefix="embeddyn-slice-") as held:
            store = meshes.Store(Path(held) / "models")
            missing = [str(m) for m in models if not m.is_file()]
            if missing:
                raise LookupError("there is no file " + ", ".join(missing))
            plate = project.opened(models[0].read_bytes(), store) if len(models) == 1 and models[0].suffix.lower() == ".3mf" else None
            if plate is None or printer:
                if not printer or len(fits) != 1:
                    raise ValueError(f"which printer? {len(fits)} are called so: " + ", ".join(p["name"] for p in fits[:8]) + (" ..." if len(fits) > 8 else "") if printer else "name the printer with --printer")
                first = profiles.choices(fits[0]["maker"], fits[0]["name"])["first"]
                objects = plate["objects"] if plate else []
                for path in [] if plate else models:
                    for name, body in meshes.read(path.name, path.read_bytes()):
                        body, _ = meshes.centred(body)
                        objects.append({"id": f"o{len(objects) + 1}", "name": name, "mesh": store.put(body), "at": [0, 0, 0]})
                plate = {"printer": {"maker": fits[0]["maker"], "name": fits[0]["name"]}, "process": {"name": first["process"]}, "filaments": [{"name": first["filament"], "color": "#f5762a"}], "objects": objects}
                places = {p["id"]: p for p in project.arranged(plate, store)}
                if any(p.get("no_room") for p in places.values()):
                    raise ValueError("the models do not fit on one plate")
                for thing in objects:
                    thing["at"] = places[thing["id"]]["at"]
            if process:
                plate["process"] = {"name": process}
            if filament:
                plate["filaments"][0]["name"] = filament
            for text in setting or []:
                key, _, value = text.partition("=")
                plate["process"].setdefault("changes", {})[key.strip()] = value.strip()
            wrong = [c["text"] for c in project.checks(plate, store) if c["level"] == "error"]
            if wrong:
                raise ValueError("; ".join(wrong))
            work = job.Job(Path(held) / "work", store)
            work.start(plate)
            while (now := work.status())["state"] == "running":
                time.sleep(0.1)
            if now["state"] != "done":
                raise ValueError(now.get("why") or "it could not be sliced")
            shutil.copyfile(Path(held) / "work" / "last" / "plate.gcode", out)
    except (LookupError, ValueError) as error:
        raise typer.BadParameter(str(error)) from None
    made = now["summary"]
    typer.echo(json.dumps({"out": str(out), "summary": made, "warnings": now.get("warnings") or []}, indent=1) if as_json else
               "\n".join([f"wrote {out}: {made['time'] / 60:.0f} min, {made['weight']:.1f} g, {made['layer_count']} layers", *(now.get("warnings") or [])]))


@mechatronics_app.command("drone")
def fpv_drone(
    track: str = typer.Argument("", help="A track to fly by the autopilot: its name, or a .json file (none: lists tracks and drones)."),
    drone: str = typer.Option("", "--drone", help="The drone, by its name (default: the track's own)."),
    laps: Optional[int] = typer.Option(None, "--laps", min=1, max=50, help="How many laps (default: the track's own)."),
    pace: float = typer.Option(0.5, "--pace", min=0.2, max=1.0, help="How hard the autopilot pushes."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """An FPV drone: its builds and tracks, and whether a track can be flown (the Lab's Drone workspace)."""
    from . import drones
    from .drones import parts, tracks, world
    from .drones.flight import Flight
    try:
        if not track:
            rows = {"tracks": [tracks.ready(k) for k in tracks.READY] + drones.own("tracks"), "drones": [parts.ready(k) for k in parts.READY] + drones.own("drones")}
            if as_json:
                typer.echo(json.dumps(rows, indent=1))
                return
            typer.echo("Tracks:\n" + "\n".join(f"  {t['id']:<10} {t['name']}: " + (t.get("problem") or f"{len(t['gates'])} gates") for t in rows["tracks"]))
            typer.echo("Drones:")
            for d in rows["drones"]:
                about = {} if "problem" in d else parts.summary(d)
                typer.echo(f"  {d['id']:<10} {d['name']}: " + (d.get("problem") or f"{about['mass']:.0f} g, thrust {about['ratio']:.1f} times its weight, {about['top_speed']:.0f} km/h"))
            return
        path = Path(track)
        doc = world.checked(json.loads(path.read_text(encoding="utf-8"))) if path.suffix == ".json" and path.is_file() else drones.find("tracks", track)
        flight = Flight(drones.find("drones", drone or doc["drone"]), doc, "race", laps=laps, auto=pace)
        while not flight.over and not flight.crash and not flight.pilot.done and flight.clock < 600:
            flight.advance(0.05, [0, 0, 0, 0])
    except (LookupError, ValueError, OSError) as error:
        raise typer.BadParameter(str(error)) from None
    if not flight.over:
        typer.echo(f"not flown to the end, on the way to gate {flight.next + 1} of lap {flight.lap + 1}: {flight.crash or 'it missed a gate'}", err=True)
        raise typer.Exit(1)
    typer.echo(json.dumps(flight.result, indent=1) if as_json else f"{doc['name']}, {flight.laps} laps: {flight.result['time']:.2f} s, best lap {flight.result['best']:.2f} s")


@mechatronics_app.command("disc")
def optical_disc(
    name: str = typer.Argument("", help="A disc (none: lists the discs and the kinds)."),
    new: str = typer.Option("", "--new", help="Take a new one of this kind, for example cd-r, dvd-r or bd-r."),
    erase: bool = typer.Option(False, "--erase", help="Delete everything on it first; damage stays."),
    reset: bool = typer.Option(False, "--reset", help="Make it empty and like new first: its damage goes too."),
    burn: Optional[list[Path]] = typer.Option(None, "--burn", help="Burn this file or folder; several times for more. One .iso alone is burnt as an image."),
    speed: float = typer.Option(0, "--speed", min=0, help="Burning speed, as printed on the disc (default: its fastest)."),
    close: bool = typer.Option(False, "--close", help="Close the disc after burning: nothing can be added."),
    check: bool = typer.Option(False, "--check", help="Measure how well it is written, from the inside to the rim."),
    files: bool = typer.Option(False, "--files", help="Its files."),
    run: str = typer.Option("", "--with", help='Start a program that finds the disc in a drive at /dev/sr9: "isoinfo -d -i /dev/sr9" (Linux).'),
    share: bool = typer.Option(False, "--drive", help="Offer the drive over iSCSI to this computer until Ctrl+C."),
    port: int = typer.Option(3260, "--port", min=0, max=65535, help="The port of --drive."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """CDs, DVDs and Blu-rays in an emulated writer: burn, measure, read, lend the drive to programs (the Lab's Disc workspace)."""
    import shlex
    import signal
    import subprocess
    import threading

    from .discs import connect, disc as discs, drive, iscsi, mmc, show
    from .discs.media import MEDIA
    told: dict[str, Any] = {}
    try:
        if not name:
            told = {"discs": {n: discs.find(n).medium.key for n in discs.names()}, "kinds": {k: m.name for k, m in MEDIA.items()}, "folder": str(discs.folder())}
            typer.echo(json.dumps(told, indent=1) if as_json else "\n".join(["Discs:", *(f"  {n}: {k}" for n, k in told["discs"].items()), "Kinds:", *(f"  {k:<10} {n}" for k, n in told["kinds"].items())]))
            return
        one = discs.create(name, new) if new else discs.find(name)
        m, say = one.medium, (lambda text: None) if as_json else typer.echo
        if erase or reset:
            show.hide(one)
            one.clear(reset)
            one.save()
        if burn:
            source = drive.FileImage(burn[0]) if len(burn) == 1 and burn[0].suffix.lower() == ".iso" else show.added(one, list(burn), one.name)
            done = drive.Burn(one, source, {"speed": speed or float(m.speeds[-1]), "close": close}).run()
            told["burn"] = done.log
            say("\n".join(f"{row['t']:7.1f} s  {row['text']}" for row in done.log))
        if check:
            rows = told["check"] = drive.scan(one, 12)
            for row in rows:
                say(", ".join(f"{k} {v:.4g}" if isinstance(v, float) else f"{k} {v}" for k, v in row.items()))
        if files:
            reader = drive.Reader(one)
            found = told["files"] = [f for t in one.tracks[-1:] for f in show.files(one, t, reader.read)[0] if not f.get("folder")]
            for f in found:
                say(f"{f['size']:>12}  {f['name']}")
        told.update(name=one.name, medium=m.key, used=one.next * 2048, free=one.free * 2048, closed=one.closed, ruined=one.ruined, tracks=one.tracks)
        if run or share:
            server = iscsi.Server(mmc.Unit(one, paced=share), "127.0.0.1", port if share else 0)
            try:
                if run:
                    raise typer.Exit(subprocess.run(shlex.split(run), env=connect.environment(server.port)).returncode)
                for way in connect.ways(server.about()):
                    typer.echo("\n".join([f"{way['name']}: {way['text']}", *(f"    {c}" for c in way["commands"])]))
                end = threading.Event()
                signal.signal(signal.SIGTERM, lambda *_: end.set())
                try:
                    end.wait()
                except KeyboardInterrupt:
                    pass
            finally:
                server.stop()
                server.unit.load(None)                                  # ends a track that is open, and saves
            return
    except (ValueError, OSError) as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(json.dumps(told, indent=1) if as_json else f"{one.name}, {m.name}: {told['used'] / 1e6:.1f} MB used, {told['free'] / 1e6:.1f} MB free" + (", closed" if one.closed else "") + (", spoilt" if one.ruined else ""))


@mechatronics_app.command("floppy")
def floppy_disk(
    name: str = typer.Argument("", help="A floppy (none: lists the floppies and the kinds)."),
    new: str = typer.Option("", "--new", help="Take a new, formatted one of this kind, for example 3.5-hd."),
    image: Optional[Path] = typer.Option(None, "--image", help="Make it from an image file (.img, .ima, .flp)."),
    erase: bool = typer.Option(False, "--erase", help="Delete everything on it first; damage stays."),
    reset: bool = typer.Option(False, "--reset", help="Make it empty and like new first: its damage goes too."),
    add: Optional[list[Path]] = typer.Option(None, "--add", help="Copy this file or folder to it; several times for more."),
    check: bool = typer.Option(False, "--check", help="Read every track, and tell what cannot be read."),
    files: bool = typer.Option(False, "--files", help="Its files."),
    save: Optional[Path] = typer.Option(None, "--save", help="Save it as an image."),
    run: str = typer.Option("", "--with", help='Start a program that finds the drive at /dev/fd0: "fsck.fat -v -n /dev/fd0" (Linux).'),
    share: bool = typer.Option(False, "--drive", help="Put it into the drive until Ctrl+C: on the desktop, for programs and for virtual machines."),
    as_json: bool = typer.Option(False, "--json", help="Everything."),
) -> None:
    """Floppies in an emulated drive: files, reading tests, images, the drive for programs (the Lab's Floppy workspace)."""
    import shlex
    import signal
    import subprocess
    import threading

    from .discs import connect
    from .floppy import serve
    from .gui import floppies as lab
    told: dict[str, Any] = {}
    say = (lambda text: None) if as_json else typer.echo
    try:
        if not name:
            found = lab.do({"do": "list"})
            told = {"floppies": {d["name"]: d.get("medium") for d in found["disks"]}, "kinds": {m["key"]: m["name"] for m in found["media"]}, "folder": found["folder"]}
            typer.echo(json.dumps(told, indent=1) if as_json else "\n".join(["Floppies:", *(f"  {n}: {k}" for n, k in told["floppies"].items()), "Kinds:", *(f"  {k:<10} {n}" for k, n in told["kinds"].items())]))
            return
        if image:
            lab.do({"do": "import", "name": name, "path": str(image)})
        elif new:
            lab.do({"do": "new", "name": name, "medium": new})
        if erase or reset:
            lab.do({"do": "reset" if reset else "erase", "name": name})
        if add:
            lab.do({"do": "add", "name": name, "paths": [str(p.expanduser().resolve()) for p in add]})
        one = lab.disks.find(name)
        if check:
            rows = told["check"] = [r for r in lab.drive.scan(one) if r["bad"] or r["weak"]]
            say("Every sector can be read." if not rows else "\n".join(f"track {r['c']}, side {r['h']}: " + (f"sectors {', '.join(map(str, r['bad']))} cannot be read" if r["bad"] else f"{r['weak']} sectors needed another turn") for r in rows))
        about = lab.do({"do": "open", "name": name})["disk"]
        if files:
            told["files"] = about["files"]
            for f in about["files"]:
                say(f"{'' if f['folder'] else f['size']:>12}  {f['when']}  {f['name']}{'  (damaged)' if f['bad'] else ''}")
        if save:
            lab.do({"do": "save", "name": name, "path": str(save.expanduser().resolve())})
        told.update(name=name, medium=about["medium"], free=about["free"], lost=about["lost"], problem=about["why"])
        if run:
            server = serve.Server(lab.drive.Drive(one), 0, 0)
            try:
                raise typer.Exit(subprocess.run(shlex.split(run), env=connect.environment(server.programs.port, serve.library())).returncode)
            finally:
                server.stop()
                one.save()
        if share:
            state = lab.do({"do": "insert", "name": name})["drive"]
            for way in state["ways"]:
                typer.echo("\n".join([f"{way['name']}: {way['text']}", *(f"    {c}" for c in way["commands"])]))
            end = threading.Event()
            signal.signal(signal.SIGTERM, lambda *_: end.set())
            try:
                end.wait()
            except KeyboardInterrupt:
                pass
            finally:
                lab.do({"do": "disconnect", "force": True})
            return
    except (ValueError, OSError) as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(json.dumps(told, indent=1) if as_json else f"{name}, {about['kind']}: " + (about["why"] if about["free"] is None else f"{about['free'] / 1024:,.0f} KB free") + (f", {len(about['lost'])} sectors cannot be read" if about["lost"] else ""))


@mechatronics_app.command("fan")
def quieter_fan(
    study: str = typer.Argument("", help="The name of a fan study (none: lists them)."),
    new: str = typer.Option("", "--new", help="Make it, from one of: laptop, legion."),
    look_for: int = typer.Option(0, "--search", help="Let the search try so many fans."),
    start: bool = typer.Option(False, "--start", help="Simulate what waits. It goes on in the background."),
    stop: bool = typer.Option(False, "--stop", help="End the simulation; the run that is on begins anew next time."),
    as_json: bool = typer.Option(False, "--json", help="Every fan with its numbers."),
) -> None:
    """Blades and chamber of a blower: which shape is quieter at equal cooling (the Lab's Fan workspace)."""
    from . import fans
    if not study:
        typer.echo("\n".join(fans.names()) or "no study yet: embeddyn mechatronics fan NAME --new legion")
        return
    try:
        if new and new not in fans.STARTS:
            raise ValueError(f"begin from one of: {', '.join(fans.STARTS)}")
        path = fans.create(study, fans.STARTS[new][1]) if new else fans.path_of(study)
        fans.load(path)
        if stop:
            fans.stop(path)
        if look_for:
            with fans.changing(path) as doc:
                doc["search"].update(on=True, runs=look_for)
        if start:
            fans.start(path)
        told = fans.compare(fans.load(path), fans.rows(path)) if as_json else None
    except (LookupError, ValueError) as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(json.dumps(told, indent=1) if as_json else "\n".join(fans.lines(path)))


@mechatronics_app.command("computer")
def this_computer(
    about: str = typer.Argument("", help="Only sensors with these words, for example: gpu temperature (default: temperatures, load, power, fans)."),
    as_json: bool = typer.Option(False, "--json", help="The sensors with their lowest and highest values."),
) -> None:
    """What this computer's sensors read now (System Monitor, the Lab's Computer workspace)."""
    from .gui import computer
    try:
        found = computer.readings()
    except ValueError as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(json.dumps(computer.digest(found, about, 1000), indent=1) if as_json else "\n".join(computer.lines(found, about)) or "no such sensor")


@mechatronics_app.command("power")
def power_of_a_run(
    run: str = typer.Argument("", help="The id of a run of the Lab's history (default: the latest)."),
    start: Optional[float] = typer.Option(None, "--from", help="Only from this time on, in seconds."),
    end: Optional[float] = typer.Option(None, "--to", help="Only until this time."),
    as_json: bool = typer.Option(False, "--json", help="Everything, with the curves over time."),
) -> None:
    """Where, when and for what a run needed power: the tree of the Lab's Power workspace."""
    from .gui import power
    from .gui.runs import RunHistory
    history = RunHistory()
    try:
        run = run or next((r["id"] for r in history.listing()["runs"]), "")
        if not run:
            raise LookupError("no run is kept yet")
        found = power.of_record(history.get(run), history.rows(run), None, start=start, end=end)
    except LookupError as error:
        raise typer.BadParameter(str(error)) from None
    typer.echo(json.dumps(found, indent=1) if as_json else "\n".join(power.lines(found)))


@mechatronics_app.command("gcode-optimize")
def gcode_optimize(
    project: Path = typer.Argument(..., help="The project with the milling machine (its .yaml)."),
    out: Path = typer.Option(..., "--out", "-o", help="Where the new program goes. A file that exists is not overwritten."),
    job: Optional[Path] = typer.Option(None, "--job", help="The G-code (default: what the controller of the project sends)."),
    material: Optional[str] = typer.Option(None, help="foam, pom, aluminium, brass, iron, steel, stainless or titanium (default: the project's)."),
    coolant: Optional[str] = typer.Option(None, help="none, air, mist, suction, emulsion or oil (default: the project's)."),
    power: Optional[float] = typer.Option(None, help="What the spindle can give, W."),
    quick: bool = typer.Option(False, "--quick", help="Do not try both programs with heat, coolant and chips."),
) -> None:
    """Fit feed, speed and coolant of a milling job to its material, and try the old and the new program."""
    import time
    from .gui import millingjobs
    from .gui.document import load_graph
    try:
        if out.exists():
            raise ValueError(f"{out} exists already")
        graph = load_graph(project)
        body = millingjobs.of_project(graph)
        body.update({k: v for k, v in (("job", str(job.resolve()) if job else None), ("material", material), ("coolant", coolant), ("power", power)) if v}, verify=not quick)
        name, last = millingjobs.do({**body, "do": "start"})["id"], ""
        while (now := millingjobs.do({"do": "status", "id": name}))["state"] == "working":
            if now["what"] != last:
                typer.echo(last := now["what"], err=True)
            time.sleep(0.3)
        if now["state"] != "done":
            raise ValueError(now.get("error") or now["state"])
        out.write_text(millingjobs.text_of(name), encoding="utf-8")
    except (ValueError, OSError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    made = now["result"]
    for title, side in (("before", made["before"]), ("after", made["after"])):
        most = side.get("most")
        typer.echo(f"{title:7}{side['seconds']:8.1f} s" + (f"   {most['load']:6.0f} W   bend {most['bend']:.3f} mm   edge {most['edge']:5.0f} C   part {most['hottest']:4.0f} C   left {side['left']:.1f}   wrong {side['gouge']:.1f} mm3" if most else ""))
        for c in side.get("clogs") or []:
            typer.echo(f"         {'CLOGS' if c['risk'] >= 1 else 'watch' if c['risk'] >= 0.6 else 'note '} {c['where']}: {c['says']} ({c['do']})")
    for w in made["wrong"]:
        typer.echo(f"too much even with the thinnest chip: {w['name']} (line {w['line']}): {w['what']} {w['value']:.3g}, at most {w['limit']:.3g}")
    typer.echo(f"wrote {out}")


@library_app.command("put")
def library_put(
    what: str = typer.Argument(..., help="A board (id or folder), a part of the component builder (id) or a Lab project (.yaml)."),
    library: Optional[str] = typer.Option(None, "--library", "-L", help="Which library (default: the one of `library use`, or the only one)."),
    overwrite: bool = typer.Option(False, "--overwrite", help="Replace what the library has of that name."),
) -> None:
    """Copy a board, part or design into a library; a design brings the boards, parts and files it uses."""
    from . import libraries

    def target() -> "libraries.Library":
        if library:
            return libraries.find(library)
        known = libraries.libraries(plugins=False)
        if libraries.default() or len(known) == 1:
            return libraries.default() or known[0]
        raise libraries.LibraryError("which library? (--library)" if known else "there is no library yet: make one with `library new`")
    typer.echo(str(_library(lambda: libraries.put(what, target(), overwrite))))


@library_app.command("check")
def library_check(
    library: str = typer.Argument(..., help="Its id or folder."),
    run: bool = typer.Option(False, "--run", help="Also load every board in Renode and start its firmware."),
    as_json: bool = typer.Option(False, "--json", help="Print the findings as JSON."),
) -> None:
    """Find what does not work, or would not on another computer. Ends with 1 on an error, for CI."""
    from . import libraries
    one = _library(lambda: libraries.find(library))
    found = _library(lambda: libraries.check(one, run))
    errors = sum(row["level"] == "error" for row in found)
    if as_json:
        typer.echo(json.dumps(found, indent=2))
    else:
        for row in found:
            typer.echo(f"  {row['level']:7} {row['item']}: {row['message']}")
        count = one.as_dict()
        typer.echo(f"{one.name}: {count['boards']} boards, {count['parts']} parts, {count['designs']} designs; "
                   + (f"{errors} errors, {len(found) - errors} warnings" if found else "all good"))
    raise typer.Exit(1 if errors else 0)


cluster_app = typer.Typer(name="cluster", help="Run one co-simulation across several machines and their GPUs (gRPC nodes).",
                          no_args_is_help=True)
mechatronics_app.add_typer(cluster_app)


@cluster_app.command("node")
def cluster_node(
    listen: str = typer.Option("127.0.0.1:50551", "--listen", help="host:port to serve on (0.0.0.0:50551 for the network)."),
    token_env: Optional[str] = typer.Option("EMBEDDYN_NODE_TOKEN", "--token-env", help="Environment variable holding the access token clients must send."),
    name: Optional[str] = typer.Option(None, "--name", help="Node name reported to clients (default: host name)."),
    label: Optional[list[str]] = typer.Option(None, "--label", help="Label for placement `requires: {labels: [...]}`. Repeatable."),
    cache_dir: Optional[Path] = typer.Option(None, "--cache-dir", help="Where uploaded files are kept (default: a temp folder)."),
    allow_module: Optional[list[str]] = typer.Option(None, "--allow-module", help="Module prefix adapters may come from (default: embeddyn.). Repeatable."),
    tls_cert: Optional[Path] = typer.Option(None, "--tls-cert", exists=True, dir_okay=False, help="PEM certificate chain for TLS."),
    tls_key: Optional[Path] = typer.Option(None, "--tls-key", exists=True, dir_okay=False, help="PEM private key for TLS."),
    insecure: bool = typer.Option(False, "--insecure", help="Allow a non-loopback listen address without a token."),
) -> None:
    """Serve simulator adapters to co-simulations running on other machines."""
    import os
    from .cluster.node import serve
    token = os.environ.get(token_env) if token_env else None

    def ready(port, service):
        typer.echo(json.dumps({"node": service.name, "listen": listen.rsplit(":", 1)[0] + f":{port}",
                               "auth": "token" if token else "none", "tls": bool(tls_cert),
                               "simulators": service.simulators,
                               "gpus": [f"{g.index}: {g.name}" for g in service._gpus]}), err=False)

    try:
        serve(listen, token=token, name=name, labels=label or (), cache_dir=cache_dir,
              allowed_modules=tuple(allow_module) if allow_module else ("embeddyn.",),
              tls_cert=str(tls_cert) if tls_cert else None, tls_key=str(tls_key) if tls_key else None,
              insecure=insecure, ready=ready)
    except ValueError as error:
        raise typer.BadParameter(str(error)) from error


@cluster_app.command("info")
def cluster_info(
    project_or_address: str = typer.Argument(..., help="A project file with a cluster: section, or a node host:port."),
    token_env: Optional[str] = typer.Option("EMBEDDYN_NODE_TOKEN", "--token-env", help="Token variable for a bare address."),
    place: bool = typer.Option(False, "--place", help="Also show where each simulator instance of the project would run."),
) -> None:
    """Show the nodes (CPUs, memory, GPUs, simulators, round-trip time) and optionally the placement."""
    import os
    from .cluster.client import NodeClient, info_dict
    from .cluster.placement import Placer, connect_nodes
    path = Path(project_or_address)
    if path.exists():
        project = MechatronicProject.load(path)
        clients = connect_nodes(project.cluster, project.root)
    else:
        project = None
        token = os.environ.get(token_env) if token_env else None
        clients = {project_or_address: NodeClient(project_or_address, token=token)}
    report: dict = {"nodes": {}}
    try:
        for name, client in clients.items():
            try:
                rtt = client.ping()
                report["nodes"][name] = {**info_dict(client.info()), "round_trip_ms": round(rtt * 1000, 3)}
            except Exception as error:  # noqa: BLE001
                report["nodes"][name] = {"error": str(getattr(error, "details", lambda: error)())}
        if place and project is not None:
            placer = Placer({n: c for n, c in clients.items() if "error" not in report["nodes"][n]})
            default_node = str(project.cluster.get("default_node", "local"))
            report["placement"] = {}
            for name, cfg in project.simulator_instances().items():
                if not cfg.enabled:
                    continue
                backend = str(cfg.options.get("backend", "auto")).lower()
                a = placer.place(name, cfg.placement, default_node, backend)
                report["placement"][name] = {"node": a.node, "gpu": a.gpu, "isolate": a.isolate}
    finally:
        for client in clients.values():
            client.close()
    typer.echo(json.dumps(report, indent=2))


sensor_app = typer.Typer(name="sensor", help="Add a sensor chip: a Renode model and a CHSM driver that the bench checks against each other.",
                         no_args_is_help=True)
mechatronics_app.add_typer(sensor_app)


@sensor_app.command("new")
def sensor_new(
    part: str = typer.Argument(..., help="The part number, e.g. SHT45."),
    channel: list[str] = typer.Option(..., "--channel", "-c", help="name:unit:low:high, once for each value, e.g. temperature:degC:-40:125."),
    folder: Path = typer.Option(..., "--folder", "-o", help="The work folder to write."),
    address: str = typer.Option("0x48", "--address", help="The usual I2C address (ignored for --bus spi)."),
    bus: str = typer.Option("i2c", "--bus", help="i2c or spi."),
    kind: str = typer.Option("register", "--kind", help="register (8-bit registers) or word (16-bit registers behind a pointer)."),
    maker: str = typer.Option("", "--maker", help="Who makes it, for the comments."),
    family: Optional[str] = typer.Option(None, "--family", help="File name for both files when they will hold relatives too (e.g. Sensirion)."),
) -> None:
    """Write a model, a driver and cases that pass the bench together; then replace every TODO(data sheet) with the part's facts."""
    from . import sensorkit
    try:
        written = sensorkit.new(part, [sensorkit.channel(text) for text in channel], folder, address=int(address, 0), bus=bus,
                                kind=kind, maker=maker, family=family)
    except (sensorkit.SensorKitError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    for path in written:
        typer.echo(str(path))
    typer.echo(f"next: embeddyn mechatronics sensor try {folder}")


@sensor_app.command("try")
def sensor_try(
    folder: Path = typer.Argument(..., exists=True, file_okay=False, help="The work folder (its *.cs, *.c and cases.py)."),
    chips: Optional[list[str]] = typer.Argument(None, help="Drivers to run (default: all drivers of the folder)."),
    renode_tree: Optional[Path] = typer.Option(None, "--renode", help="Renode's sources (default: EMBEDDYN_RENODE_TREE, RENODE_BIN's tree)."),
) -> None:
    """Run the bench on a work folder: the driver against the model, without building Renode. Exits with 1 when a chip is wrong."""
    from . import sensorkit
    try:
        results = sensorkit.trial(folder, chips, renode_tree)
    except (sensorkit.SensorKitError, RuntimeError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    for result in results:
        typer.echo(f"{result.driver}: " + ("ok" if not result.problems else "; ".join(result.problems)))
        for name, wanted, got, unit in result.rows:
            typer.echo(f"    {name:<22} set {wanted:>11.4f}   read {got:>11.4f} {unit}")
    left = sensorkit.marks(folder)
    if left:
        typer.echo(f"{len(left)} TODO(data sheet) marks left, the first: {left[0]}")
    raise typer.Exit(1 if any(result.problems for result in results) else 0)


@sensor_app.command("add")
def sensor_add(
    folder: Path = typer.Argument(..., exists=True, file_okay=False, help="The work folder, passing `sensor try`."),
    renode_tree: Optional[Path] = typer.Option(None, "--renode", help="Renode's sources to put the model in."),
    replace: bool = typer.Option(False, "--replace", help="Overwrite files of the same name."),
    unfinished: bool = typer.Option(False, "--unfinished", help="Add it although TODO(data sheet) marks are left."),
) -> None:
    """Put the model into Renode's tree, the driver into CHSM's sensor module and the cases into sensor_cases.py; update the lists."""
    from . import sensorkit
    try:
        done = sensorkit.add(folder, renode_tree, replace=replace, unfinished=unfinished)
    except sensorkit.SensorKitError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    for line in done:
        typer.echo(line)
    typer.echo("next: build Renode, `make -C examples/mechatronics/sensors`, then `python -m embeddyn.mechatronics.sensor_bench "
               + " ".join(sensorkit.driver_names(folder)) + "`")


target_app = typer.Typer(name="target", help="Add a microcontroller: find what exists, start a chip file from a relative, check it in Renode.",
                         no_args_is_help=True)
mechatronics_app.add_typer(target_app)


@target_app.command("find")
def target_find(
    part: str = typer.Argument(..., help="The part number, e.g. STM32L486RG or XC7A35T."),
    as_json: bool = typer.Option(False, "--json", help="Print it as JSON."),
) -> None:
    """What embeddyn has for a part: chip file (exact or a relative), UNFINISHED files, agent profile, FPGA table."""
    from . import targetkit
    found = targetkit.find(part)
    if as_json:
        typer.echo(json.dumps(found, indent=2))
        return
    chip = found.get("chip")
    typer.echo(f"chip file:  {chip} ({'its name starts the part number' if found.get('exact') else 'nearest relative'})" if chip else "chip file:  none")
    if found.get("relatives") and not found.get("exact"):
        typer.echo(f"relatives:  {', '.join(found['relatives'])}  (start with: target new {part} --like <one of them>)")
    for path in found.get("unfinished") or []:
        typer.echo(f"unfinished: {path}")
    typer.echo(f"profile:    {found['profile'] or 'none'}")
    if found["fpga"]:
        typer.echo(f"fpga:       {found['fpga']} (openFPGALoader's table; see the add-target skill, FPGA)")


@target_app.command("new")
def target_new(
    part: str = typer.Argument(..., help="The new part, e.g. STM32L486RG."),
    like: str = typer.Option(..., "--like", help="The relative it starts from: a platform (cpus/st/stm32l476) or a part number."),
    vendor: Optional[str] = typer.Option(None, "--vendor", help="Folder under platforms/cpus (default: the relative's)."),
    flash: Optional[str] = typer.Option(None, "--flash", help="Flash size, e.g. 0x80000 or 512K."),
    ram: Optional[str] = typer.Option(None, "--ram", help="Main RAM size, e.g. 0x18000 or 96K."),
    copy: bool = typer.Option(False, "--copy", help="Copy the relative's text instead of `using` it (for a chip that differs a lot)."),
    profile: bool = typer.Option(True, "--profile/--no-profile", help="Copy the relative's agent profile too."),
) -> None:
    """Write platforms/cpus/<vendor>/<part>.repl on top of a relative, marked UNFINISHED, and copy its profile."""
    from . import targetkit
    def size(text: Optional[str]) -> Optional[int]:
        if text is None:
            return None
        match = re.fullmatch(r"(\d+)\s*([KkMm])", text.strip())
        return int(match[1]) * (1024 if match[2] in "Kk" else 1024 * 1024) if match else int(text, 0)
    try:
        written = targetkit.new(part, like, vendor=vendor, flash=size(flash), ram=size(ram), copy=copy, profile=profile)
    except (targetkit.TargetError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    for path in written:
        typer.echo(str(path))
    typer.echo(f"next: edit it from the data sheet, then embeddyn mechatronics target check cpus/{written[0].parent.name}/{written[0].stem}")


@target_app.command("check")
def target_check(
    platform_name: str = typer.Argument(..., metavar="PLATFORM", help="The chip file, e.g. cpus/st/stm32l486rg."),
    finish: bool = typer.Option(False, "--finish", help="When it passes, take the UNFINISHED line away."),
    seconds: float = typer.Option(0.02, "--seconds", min=0.001, help="Virtual time the program runs."),
    as_json: bool = typer.Option(False, "--json", help="Print the result as JSON."),
) -> None:
    """Load the chip file in Renode and, on a Cortex-M chip with a UART it knows, run a program that writes OK through it."""
    from . import targetkit
    try:
        result = targetkit.check(platform_name, seconds=seconds)
    except targetkit.TargetError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None
    if result["ok"] and finish:
        if result["ran"] is None:
            result["finish_refused"] = "load-only: --finish needs the program to run (prove it with uart.py, then remove the line by hand)"
        else:
            result["finished"] = targetkit.finish(platform_name)
    if as_json:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"{result['platform']}: loads {'yes' if result['loads'] else 'NO'}")
        for line in result.get("errors") or []:
            typer.echo(f"  | {line}")
        typer.echo(f"  program: {result['ran']}" if result["ran"] else f"  program: not run ({result['note']})")
        if result.get("finished"):
            typer.echo("  UNFINISHED line taken away")
        if result.get("finish_refused"):
            typer.echo(f"  not finished: {result['finish_refused']}")
        typer.echo("ok" if result["ok"] else "FAILED")
    raise typer.Exit(0 if result["ok"] else 1)


stm32_app = typer.Typer(name="stm32", help="Debug STM32 chips on real hardware: OpenOCD over an ST-LINK, GDB and cortex-debug.",
                        no_args_is_help=True)
mechatronics_app.add_typer(stm32_app)


@stm32_app.command("table")
def stm32_table(as_json: bool = typer.Option(False, "--json", help="Print it as JSON.")) -> None:
    """Every STM32 family: OpenOCD target file, flash driver, core, DBGMCU_IDCODE address."""
    from . import stm32debug
    rows = stm32debug.table()
    if as_json:
        typer.echo(json.dumps(rows, indent=2))
        return
    for row in rows:
        mark = "" if row["present"] else "  (missing)"
        typer.echo(f"{row['family']:8} {row['core']:24} {row['target']:34} {row['flash']:9}{mark}"
                   f"{'  ' + row['note'] if row['note'] else ''}")


@stm32_app.command("probes")
def stm32_probes(
    identify: bool = typer.Option(False, "--identify", help="Also read each chip's ID (read-only: the core keeps running)."),
) -> None:
    """The ST-LINKs on the USB bus, by serial number, and (with --identify) the chip behind each."""
    from . import stm32debug
    found = stm32debug.probes()
    if not found:
        typer.echo("no ST-LINK found (the list is read from Linux sysfs; elsewhere OpenOCD finds the probe itself)")
    for probe in found:
        line = f"{probe['serial']}  {probe['model']}  usb {probe['usb']}"
        if identify:
            chip = stm32debug.identify(probe["serial"])
            line += f"  -> {chip['chip']} ({chip['idcode']})" if chip["ok"] else f"  -> {chip['error']}"
        typer.echo(line)


@stm32_app.command("config")
def stm32_config(
    part: str = typer.Argument(..., help="The part number, e.g. STM32L476RG."),
    serial: Optional[str] = typer.Option(None, "--serial", help="The ST-LINK's serial (default: STLINK_SERIAL, else the only one)."),
    speed: Optional[int] = typer.Option(None, "--speed", help="SWD clock in kHz."),
) -> None:
    """Print the OpenOCD configuration: ST-LINK, SWD, the part's target file and flash driver."""
    from . import stm32debug
    try:
        typer.echo(stm32debug.config_text(part, serial, speed), nl=False)
    except ValueError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None


@stm32_app.command("launch")
def stm32_launch(
    part: str = typer.Argument(..., help="The part number, e.g. STM32L476RG."),
    elf: str = typer.Argument(..., help="The firmware ELF, relative to the project (e.g. build/app.elf)."),
    serial: Optional[str] = typer.Option(None, "--serial", help="The ST-LINK's serial number."),
    svd: Optional[str] = typer.Option(None, "--svd", help="CMSIS-SVD file for cortex-debug's peripheral view."),
    write: Optional[Path] = typer.Option(None, "--write", help="Project folder: write openocd-stlink.cfg and .vscode/launch.json there."),
    build: Optional[str] = typer.Option(None, "--build", help="With --write: the build command the launch runs first "
                                        "(default: found from build.sh, CMake, Debug/makefile or a Makefile)."),
) -> None:
    """The cortex-debug launch entry that flashes the ELF over the ST-LINK and stops at main."""
    from . import stm32debug
    try:
        if write:
            for path in stm32debug.write(write, part, "${workspaceFolder}/" + elf, svd, serial, build=build):
                typer.echo(f"wrote {path}")
            return
        typer.echo(json.dumps(stm32debug.launch(part, "${workspaceFolder}/" + elf, "${workspaceFolder}/openocd-stlink.cfg",
                                                svd, serial), indent=2))
    except ValueError as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None


@stm32_app.command("check")
def stm32_check(
    part: str = typer.Argument(..., help="The part number, e.g. STM32L476RG."),
    serial: Optional[str] = typer.Option(None, "--serial", help="The ST-LINK's serial number."),
) -> None:
    """Read-only: connect with the part's own target file and probe its flash bank (no halt, nothing written)."""
    from . import stm32debug
    result = stm32debug.check(part, serial)
    typer.echo(json.dumps({k: v for k, v in result.items() if k != "output"}, indent=2))
    if not result["ok"]:
        typer.echo(result.get("output", ""), err=True)
    raise typer.Exit(0 if result["ok"] else 1)
