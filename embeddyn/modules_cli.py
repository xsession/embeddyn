"""`embeddyn modules`: the command of embeddyn/modules.py (choose what of embeddyn this computer has)."""
from __future__ import annotations

import json
from typing import Optional

import typer

from . import modules

modules_app = typer.Typer(name="modules", no_args_is_help=True, help="Choose what of embeddyn this computer has: workspaces, their tools and packages.")


def _names(names: list[str]) -> list[str]:
    return [part for name in names for part in name.split(",") if part]


@modules_app.command("list")
def list_modules(as_json: bool = typer.Option(False, "--json", help="machine-readable")) -> None:
    """The modules, which are chosen, and what is still missing."""
    now = modules.status()
    if as_json:
        typer.echo(json.dumps(now, indent=1))
        return
    group = ""
    for row in now["modules"]:
        if row["group"] != group:
            group = row["group"]
            typer.echo(f"\n{group}")
        state = row["problem"] or ("ready" if row["ready"] else f"missing: {', '.join(row['missing'])}" if row["missing"] else row["note"])
        typer.echo(f"  [{'x' if row['chosen'] else ' '}] {row['id']:<12} {row['title']:<30} {state}")
    typer.echo("\nSets: " + ", ".join(p["id"] for p in now["presets"]))
    if not now["asked"]:
        typer.echo("Nothing was chosen yet, so all of them are in use.")


@modules_app.command("install")
def install(
    names: list[str] = typer.Argument(..., help="modules or sets, separated by spaces or commas"),
    only: bool = typer.Option(False, "--only", help="exactly these: take the others out of the Lab and remove their downloaded tools"),
    keep_tools: bool = typer.Option(False, "--keep-tools", help="with --only: leave the tools of the others on the disk"),
    dry_run: bool = typer.Option(False, "--dry-run", help="say what would be fetched, and change nothing"),
    source: Optional[str] = typer.Option(None, "--from", help="folder with the release's archives, for a computer without internet"),
) -> None:
    """Choose modules and get what they need."""
    try:
        before = modules.chosen()
        wanted = modules.resolve(_names(names) + ([] if only or before is None else before))
        if dry_run:
            typer.echo("modules: " + ", ".join(wanted))
            for what, items in modules.plan(wanted) or [("nothing", ["everything is here"])]:
                typer.echo(f"{what}: {', '.join(items)}")
            return
        wrong = modules.apply(wanted, typer.echo, remove=only and not keep_tools, source=source)
    except modules.ModuleError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from error
    if wrong:
        typer.echo("\nNot everything could be installed:\n  " + "\n  ".join(wrong), err=True)
        raise typer.Exit(1)
    typer.echo("The modules are ready.")


@modules_app.command("choose")
def choose() -> None:
    """Tick modules in a list, then get what they need."""
    from . import modules_menu
    if not modules_menu.possible():
        typer.echo("This needs a terminal. Name them instead: embeddyn modules install recommended", err=True)
        raise typer.Exit(2)
    if (wanted := modules_menu.ask(modules.status())) is None:
        typer.echo("Nothing was changed.")
        return
    install([*wanted], only=True, keep_tools=False, dry_run=False, source=None)


@modules_app.command("remove")
def remove(names: list[str] = typer.Argument(..., help="modules to take out")) -> None:
    """Take modules out of the Lab and remove their downloaded tools. Python packages and your projects stay."""
    try:
        gone = set(_names(names))
        if unknown := gone - set(modules.BY_ID):
            raise modules.ModuleError(f"no module {', '.join(sorted(unknown))}")
        if fixed := [n for n in gone if modules.BY_ID[n].fixed]:
            raise modules.ModuleError(f"{', '.join(fixed)} is always there")
        before = modules.chosen()
        left = [m for m in (before if before is not None else modules.BY_ID) if m not in gone]
        kept = modules.choose(left)
        tools = modules.leftover(kept)
        modules.services.remove(tools)
    except modules.ModuleError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from error
    typer.echo("modules: " + ", ".join(kept) + (f"\nremoved: {', '.join(tools)}" if tools else ""))


@modules_app.command("reset")
def reset() -> None:
    """Forget the choice: every module is in use again."""
    modules.choose(None)
    typer.echo("Every module is in use.")
