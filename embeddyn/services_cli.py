"""`embeddyn services`: the command of embeddyn/services.py (install, list, remove the outside tools)."""
from __future__ import annotations

import json
import os

import typer

from .services import (BY_NAME, CATALOG, ServiceError, environment, install, installed, platform_tag, remove,
                       services_dir)

services_app = typer.Typer(name="services", no_args_is_help=True,
                           help="Install the outside tools embeddyn runs (Renode, OpenOCD, GDB, Node.js and the web tools).")


@services_app.command("list")
def list_command(as_json: bool = typer.Option(False, "--json", help="as JSON")) -> None:
    """The tools, which are installed, and where."""
    have = installed()
    if as_json:
        typer.echo(json.dumps({"folder": str(services_dir()), "platform": platform_tag(), "services": [
            {"name": s.name, "title": s.title, "purpose": s.purpose, "recommended": s.recommended, "needs": list(s.needs),
             "installed": have.get(s.name)} for s in CATALOG]}, indent=1))
        return
    typer.echo(f"{services_dir()}  ({platform_tag()})")
    for s in CATALOG:
        mark = f"{have[s.name]['version']:>8}" if s.name in have else ("       -" if s.recommended else "  (opt.)")
        typer.echo(f"{mark}  {s.name:<17} {s.title}: {s.purpose}")


@services_app.command("install")
def install_command(
    names: list[str] = typer.Argument(None, help="services, or 'recommended' (the default) or 'all'"),
    source: str = typer.Option(None, "--from", help="a folder with the archives and SHA256SUMS, or a base URL"),
    release: str = typer.Option(None, "--version", help="the release to take them from (default: this embeddyn's)"),
    force: bool = typer.Option(False, "--force", help="install again even if this version is there"),
) -> None:
    """Download, check and unpack tools into the services folder."""
    try:
        install(names or ["recommended"], source, release, force=force)
    except (ServiceError, OSError) as error:
        typer.echo(f"embeddyn services: {error}", err=True)
        raise typer.Exit(1)


@services_app.command("remove")
def remove_command(names: list[str] = typer.Argument(..., help="services, or 'all'")) -> None:
    """Delete installed tools."""
    try:
        gone = remove(list(BY_NAME) if names == ["all"] else names)
    except ServiceError as error:
        typer.echo(f"embeddyn services: {error}", err=True)
        raise typer.Exit(1)
    typer.echo(f"removed: {', '.join(gone) or 'nothing'}")


@services_app.command("env")
def env_command(shell: str = typer.Option("sh", help="sh, powershell or cmd")) -> None:
    """The variables the installed tools give, to use them from a shell of your own."""
    values, folders = environment()
    for variable, value in values.items():
        typer.echo({"powershell": f"$env:{variable} = '{value}'", "cmd": f"set {variable}={value}"}.get(
            shell, f"export {variable}='{value}'"))
    if folders:
        joined = os.pathsep.join(folders)
        typer.echo({"powershell": f"$env:PATH += ';{joined}'", "cmd": f"set PATH=%PATH%;{joined}"}.get(
            shell, f"export PATH=\"$PATH:{joined}\""))
