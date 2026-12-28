"""``embeddyn station``: share what is plugged into this computer, and use what is plugged into another one."""
from __future__ import annotations

import json
import signal
import threading
import time
from pathlib import Path
from typing import Any, Optional

import typer

station_app = typer.Typer(name="station", help="Boards and tools that are plugged into another computer of your VPN.", no_args_is_help=True)


def _try(work: Any) -> Any:
    from .client import StationError
    try:
        return work()
    except (StationError, OSError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error


def _until_ended() -> None:
    ends = threading.Event()
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, lambda *_: ends.set())
    while not ends.wait(0.5):
        pass


@station_app.command("serve")
def serve_command(
    listen: Optional[list[str]] = typer.Option(None, "--listen", help="Address to listen on. Without it: this computer's addresses in the VPN. Repeatable."),
    port: int = typer.Option(48620, "--port"),
    share: Optional[list[str]] = typer.Option(None, "--share", help="An instrument in the network of this computer: name=address:port. Repeatable."),
    new_key: bool = typer.Option(False, "--new-key", help="Make a new key: everybody has to pair again."),
) -> None:
    """Let paired computers use what is plugged into this one, until Ctrl+C."""
    from . import client
    station, lines = _try(lambda: client.serve(listen, port, client.parse_shared(share or []), new_key, lambda text: typer.echo(f"{time.strftime('%H:%M:%S')} {text}")))
    typer.echo("On the other computer: Lab > Hardware > Another computer, and paste this line. Who has it can flash and debug what is plugged in here:\n")
    for line in lines:
        typer.echo(f"  {line}")
    if rule := client.agent.firewall([line.split(":")[1] for line in lines], port):
        typer.echo(f"\nWindows' firewall refuses it until you allow it once, in PowerShell as administrator:\n\n  {rule}")
    typer.echo("")
    _until_ended()
    station.close()


@station_app.command("add")
def add_command(name: str = typer.Argument(..., help="What you want to call it, as in lab-pi"),
                where: Optional[str] = typer.Argument(None, help="user@computer for SSH. Leave it out to paste the pairing line, which is then not kept in the shell's history."),
                python: str = typer.Option("", "--python", help="With SSH: the Python there, if not python3. One that has embeddyn also gives the test bench.")) -> None:
    """Remember another computer."""
    from . import client
    where = where or typer.prompt("Pairing line, or user@computer", hide_input=True)
    _try(lambda: client.add(name, where, python))
    typer.echo(json.dumps(_try(lambda: client.ask(name, "info"))))


@station_app.command("list")
def list_command() -> None:
    """The computers this one knows."""
    from . import client
    typer.echo(json.dumps(_try(client.known), indent=2))


@station_app.command("remove")
def remove_command(name: str) -> None:
    """Forget one."""
    from . import client
    _try(lambda: client.remove(name))


@station_app.command("devices")
def devices_command(name: str) -> None:
    """What is plugged in there. The addresses work wherever embeddyn takes one."""
    from . import client
    typer.echo(json.dumps(_try(lambda: client.devices(name)), indent=2))


@station_app.command("listen")
def listen_command(address: str = typer.Argument(..., help="station://name/device"), baud: int = 115200, seconds: float = 1.5) -> None:
    """What a serial device there says by itself."""
    from ..hil.found import listen
    from ..hil.wires import WireError
    try:
        typer.echo(json.dumps(listen(address, baud, seconds), indent=2))
    except WireError as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error


@station_app.command("forward")
def forward_command(address: str = typer.Argument(..., help="station://name/device: a serial port, a debug probe (with --chip) or net:instrument"),
                    chip: str = typer.Option("", "--chip", help="For a debug probe: STM32L476RG, or target/rp2040.cfg")) -> None:
    """A port here for other programs (esptool, GDB, a vendor's tool), until Ctrl+C."""
    from . import client
    made = _try(lambda: client.forward(*client.split(address), chip=chip))
    for f in made:
        typer.echo(f"{f.what}: {f.as_dict()['address']}")
    _until_ended()
    for f in made:
        f.close()


@station_app.command("flash")
def flash_command(address: str = typer.Argument(..., help="station://name/probe, or station://name/any for an FPGA board"), file: Path = typer.Argument(..., exists=True, dir_okay=False),
                  chip: str = typer.Option("", "--chip", help="STM32L476RG, or a target file of OpenOCD such as target/rp2040.cfg"),
                  board: str = typer.Option("", "--board", help="An FPGA board as openFPGALoader calls it, such as icebreaker"),
                  offset: str = typer.Option("", "--offset", help="Where a .bin goes. 0x08000000 without it"),
                  keep: bool = typer.Option(False, "--keep", help="FPGA: into the flash memory, so it stays without power")) -> None:
    """Put a firmware into a chip or FPGA there. The board restarts."""
    from . import client
    name, probe = _try(lambda: client.split(address))
    done = _try(lambda: client.flash(name, file, chip=chip, probe=probe, board=board, offset=offset, keep=keep))
    typer.echo(done["log"])
    if not done["flashed"]:
        raise typer.Exit(1)
