from __future__ import annotations

import json
from dataclasses import asdict
import os
import sys
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from threading import Timer
from typing import Optional

import typer

from .config import LocalConfig
from .firmware import FirmwareAnalyzer
from .store import LocalStore


def _studio_running(url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{url}/api/health", timeout=0.8) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError):
        return False
    return payload.get("status") == "ok" and "catalog" in payload


studio_app = typer.Typer(
    name="studio",
    help="Local-first component design, bare-metal emulation and observability studio.",
    no_args_is_help=True,
)


@studio_app.command("run")
def run_studio(
    data_dir: Optional[Path] = typer.Option(None, help="Local database and content-addressed asset directory."),
    workspace: Optional[Path] = typer.Option(None, help="Embeddyn/firmware workspace exposed to the studio."),
    host: str = typer.Option("127.0.0.1", help="Bind address. Remote binds require a bearer token."),
    port: int = typer.Option(9010, min=1, max=65535),
    open_browser: bool = typer.Option(True, "--open-browser/--no-open-browser"),
    allow_remote: bool = typer.Option(False, help="Allow non-loopback binding and generate a local token."),
) -> None:
    """Run the local Studio web UI and API."""
    try:
        import uvicorn
        from .api import create_app
    except ImportError as error:
        raise typer.BadParameter(
            "Studio dependencies are missing. Install with `pip install -e '.[studio]'` "
            "or use packaging/requirements-studio.txt."
        ) from error

    config = LocalConfig.from_env(
        data_dir=data_dir,
        workspace=workspace,
        host=host,
        port=port,
        allow_remote=allow_remote,
    )
    if config.allow_remote and config.api_token:
        typer.echo(f"Remote API token: {config.api_token}")
    url = f"http://{host if host not in {'0.0.0.0', '::'} else '127.0.0.1'}:{port}"
    if _studio_running(url):
        typer.echo(f"Embeddyn Studio is already running at {url}")
        if open_browser:
            webbrowser.open(url)
        return
    if open_browser:
        Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(config), host=config.host, port=config.port, log_level="info")


@studio_app.command("doctor")
def doctor(
    data_dir: Optional[Path] = typer.Option(None),
    workspace: Optional[Path] = typer.Option(None),
) -> None:
    """Check the local database, catalog and reverse-engineering toolchain."""
    from .emulation import ToolchainStatus
    from importlib.resources import files

    config = LocalConfig.from_env(data_dir=data_dir, workspace=workspace)
    store = LocalStore(config.data_dir)
    imported = store.import_bundled_catalogs()
    payload = {
        "data_dir": str(config.data_dir),
        "workspace": str(config.workspace),
        "database": str(store.db_path),
        "catalog_imported": imported,
        "catalog_stats": store.component_stats(),
        "toolchain": ToolchainStatus.discover().as_dict(),
    }
    typer.echo(json.dumps(payload, indent=2))


@studio_app.command("analyze")
def analyze(
    firmware: Path = typer.Argument(..., exists=True, dir_okay=False),
    architecture: Optional[str] = typer.Option(None),
    output: Optional[Path] = typer.Option(None),
) -> None:
    """Analyze ELF/HEX/UF2/raw firmware locally without uploading it."""
    report = FirmwareAnalyzer().analyze(firmware, architecture)
    encoded = json.dumps(report, indent=2)
    if output:
        output.write_text(encoded + "\n", encoding="utf-8")
        typer.echo(str(output))
    else:
        typer.echo(encoded)


@studio_app.command("peripherals")
def peripherals_command(
    firmware: Path = typer.Argument(..., exists=True, dir_okay=False),
    base: Optional[str] = typer.Option(None, "--base", help="Load address of a raw file (0x08000000)."),
    svd: Optional[Path] = typer.Option(None, exists=True, dir_okay=False, help="SVD file of the chip: names every register."),
    chip: Optional[str] = typer.Option(None, help="A chip of the list: names the peripherals, not the registers."),
    marking: str = typer.Option("", help="What is printed on the chip."),
    as_json: bool = typer.Option(False, "--json", help="The whole report as JSON."),
) -> None:
    """Which peripherals a Cortex-M firmware uses, and which chips it may be for."""
    from .firmware_chip import inspect

    try:
        report = inspect(firmware, None, int(base, 0) if base else None, svd, chip, marking)
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from error
    if as_json:
        typer.echo(json.dumps(report, indent=2))
        return
    for place, group in enumerate(report["chips"], 1):
        typer.echo(f"{place}. {', '.join(chip['name'] for chip in group['chips'][:6])}: {'; '.join(group['evidence'])}")
    for row in report["peripherals"]:
        typer.echo(f"{row['name'] or '?':20} 0x{row['base']:08X}  {row['read']} reads, {row['write']} writes")
        for register in row["registers"]:
            typer.echo(f"    {register['name']:32} 0x{register['address']:08X}  {register['read']} reads, {register['write']} writes")


@studio_app.command("compare")
def compare_command(
    first: Path = typer.Argument(..., exists=True, dir_okay=False, help="For example the released ELF, HEX or BIN."),
    second: Path = typer.Argument(..., exists=True, dir_okay=False, help="For example the image read from the chip."),
    base_first: Optional[str] = typer.Option(None, "--base-a", help="Load address of the first file when it is raw (0x08000000)."),
    base_second: Optional[str] = typer.Option(None, "--base-b", help="Load address of the second file when it is raw."),
    as_json: bool = typer.Option(False, "--json", help="The whole report as JSON."),
) -> None:
    """Compare two firmware files by address. Exit code 0: the same contents; 1: they differ; 2: not comparable."""
    from .firmware_compare import compare

    try:
        report = compare(first, second, *(int(base, 0) if base else None for base in (base_first, base_second)))
    except ValueError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from error
    if as_json:
        typer.echo(json.dumps(report, indent=2))
    else:
        for line in [report["text"], *report["notes"]]:
            typer.echo(line)
        for row in report["ranges"][:50]:
            typer.echo(f"  0x{row['address']:08X} {row['size']:>7} bytes  {row['kind'].replace('_', ' '):8} {row['where']}")
        if report["range_count"] > 50:
            typer.echo(f"  … {report['range_count'] - 50} more (--json lists them)")
    if report["verdict"] != "same":
        raise typer.Exit(1)


@studio_app.command("catalog")
def catalog(
    query: str = typer.Argument(""),
    kind: Optional[str] = typer.Option(None),
    bus: Optional[str] = typer.Option(None),
    limit: int = typer.Option(50, min=1, max=1000),
    data_dir: Optional[Path] = typer.Option(None),
) -> None:
    """Search the bundled 500-device component catalog."""
    from importlib.resources import files

    config = LocalConfig.from_env(data_dir=data_dir)
    store = LocalStore(config.data_dir)
    store.import_bundled_catalogs()
    records = store.search_components(query, kind=kind, bus=bus, limit=limit)
    typer.echo(json.dumps([asdict(record) for record in records], indent=2))


def main() -> None:
    studio_app()


if __name__ == "__main__":
    main()
