"""`embeddyn plugin`: the plugins embeddyn knows, on and off (embeddyn/plugins.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Optional

import typer

from . import plugins

plugin_app = typer.Typer(name="plugin", no_args_is_help=True, help="Plugins: parts, workspaces, checks and commands that others add to embeddyn.")


def _do(action: Callable[[], Any]) -> Any:
    try:
        return action()
    except (ValueError, OSError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None


def _say(one: plugins.Plugin) -> None:
    row = one.as_dict()
    typer.echo(f"{row['id']:20} {'on ' if row['on'] else 'off'}  {row['name']} {row['version']}".rstrip())
    typer.echo(f"{'':20}      {row['path']}")
    if row["problem"]:
        typer.echo(f"{'':20}      ! {row['problem']}")
    if row["missing"]:
        typer.echo(f"{'':20}      needs {', '.join(row['missing'])}: embeddyn plugin install {row['id']}")
    if row["has"] and not row["problem"]:
        typer.echo(f"{'':20}      {', '.join(row['has'])}")


@plugin_app.command("list")
def list_command(as_json: bool = typer.Option(False, "--json", help="as JSON")) -> None:
    """The plugins, which are on, and what they bring."""
    if as_json:
        typer.echo(json.dumps(plugins.listing(), indent=2))
        return
    loaded = {p.path: p for p in plugins.active()}
    for one in plugins.found():
        _say(loaded.get(one.path, one))


@plugin_app.command("new")
def new_command(folder: Path = typer.Argument(..., help="An empty or new folder."), name: str = typer.Option("", "--name", help="What it is called (default: the folder's name).")) -> None:
    """Start a plugin of your own: a small one that works, to change."""
    made = _do(lambda: plugins.new(folder, name))
    typer.echo(f"{made.name} ({made.id}): {made.path}\nnext: embeddyn plugin on {made.id}")


@plugin_app.command("add")
def add_command(source: str = typer.Argument(..., help="The folder of a plugin, or the address of its git repository."),
                on: bool = typer.Option(False, "--on", help="Switch it on as well: its code runs from now on, with your rights.")) -> None:
    """Use a plugin that exists. It stays off until you switch it on."""
    made = _do(lambda: plugins.add(Path(source)) if Path(source).expanduser().is_dir() else plugins.clone(source))
    if on:
        made = _do(lambda: plugins.switch(made.id, True))
    _say(made)
    if not made.on:
        typer.echo(f"look at its code, then: embeddyn plugin on {made.id}")


@plugin_app.command("on")
def on_command(plugin: str = typer.Argument(..., help="Its id.")) -> None:
    """Switch a plugin on. Its code runs from now on, with your rights."""
    made = _do(lambda: plugins.switch(plugin, True))
    _say(made)
    raise typer.Exit(1 if made.problem else 0)


@plugin_app.command("install")
def install_command(plugin: str = typer.Argument(..., help="Its id."), yes: bool = typer.Option(False, "--yes", "-y", help="Do not ask.")) -> None:
    """Install the Python packages it needs with pip, into the Python of embeddyn."""
    one = _do(lambda: plugins.find(plugin))
    wanted = one.missing()
    if not wanted:
        typer.echo(f"{one.name} has all it needs")
        return
    if not yes and not typer.confirm(f"Install {', '.join(wanted)} with pip, and what they need?"):
        raise typer.Exit(1)
    _say(_do(lambda: plugins.install(plugin, note=typer.echo)))


@plugin_app.command("off")
def off_command(plugin: str = typer.Argument(..., help="Its id.")) -> None:
    """Switch a plugin off."""
    _say(_do(lambda: plugins.switch(plugin, False)))


@plugin_app.command("remove")
def remove_command(plugin: str = typer.Argument(..., help="Its id or folder.")) -> None:
    """Stop using a plugin. Nothing is deleted."""
    typer.echo(f"no longer used; its files stay in {_do(lambda: plugins.forget(plugin))}")


@plugin_app.command("update")
def update_command(plugin: str = typer.Argument(..., help="Its id.")) -> None:
    """Get the newest version from its git repository."""
    typer.echo(_do(lambda: plugins.update(plugin)))


@plugin_app.command("set")
def set_command(plugin: str = typer.Argument(..., help="Its id."), values: Optional[list[str]] = typer.Argument(None, help="key=value; leave out to see the settings.")) -> None:
    """Show or change the settings of a plugin."""
    one = _do(lambda: plugins.find(plugin))
    kinds = {s["key"]: s["kind"] for s in one.settings}
    given: dict[str, Any] = {}
    for text in values or []:
        key, eq, value = text.partition("=")
        if not eq:
            raise typer.BadParameter(f"{text}: write key=value")
        given[key] = {"true": True, "false": False}.get(value.lower(), value) if kinds.get(key) == "bool" else value
    if given:
        one = _do(lambda: plugins.save_settings(plugin, given))
    for row in one.as_dict()["settings"]:
        typer.echo(f"{row['key']} = {row['value']}    {row['title']}")


@plugin_app.command("check")
def check_command(folder: Path = typer.Argument(..., exists=True, file_okay=False, help="The folder of the plugin.")) -> None:
    """Load a plugin and say what is wrong with it. Runs its code. Ends with 1 on an error, for CI."""
    wrong = _do(lambda: plugins.check(folder))
    for text in wrong:
        typer.echo(f"  {text}")
    typer.echo(f"{len(wrong)} errors" if wrong else "all good")
    raise typer.Exit(1 if wrong else 0)
