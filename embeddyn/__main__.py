#!/usr/bin/env python

# Copyright (c) 2023-2024 Antmicro <www.antmicro.com>
# SPDX-License-Identifier: Apache-2.0

"""Embeddyn command-line entry point.

Heavy simulation/UI integrations are registered only when their optional
runtime dependencies are importable. Local Studio and mechatronic tooling stay
usable in lightweight environments and CI jobs.
"""

import logging
import os
from typing import Optional

import typer

from embeddyn.init import init, embeddyn_update_workspace, embeddyn_workspace_info
from embeddyn.library.cli import library_app
from embeddyn.local.cli import studio_app
from embeddyn.mechatronics.cli import gui_command, mechatronics_app
from embeddyn.mechatronics.stations.cli import station_app
from embeddyn.modules_cli import modules_app
from embeddyn.plugins_cli import plugin_app
from embeddyn.rf.cli import rf_app
from embeddyn.services import apply_env as _services_env
from embeddyn.services_cli import services_app

app = typer.Typer(no_args_is_help=True, add_completion=False)
app.command()(init)
app.command("info")(embeddyn_workspace_info)
app.command("update")(embeddyn_update_workspace)
app.command("lab")(gui_command)          # = `embeddyn mechatronics gui`: what the launchers and installers start
app.add_typer(library_app)
app.add_typer(studio_app)
app.add_typer(mechatronics_app)
app.add_typer(station_app)
app.add_typer(rf_app)
app.add_typer(services_app)
app.add_typer(modules_app)
app.add_typer(plugin_app)

# The original Embeddyn commands depend on Git-pinned Pipeline Manager, dts2repl and
# pyrenode packages. Keep them available in a full workspace without making
# independent tooling fail at CLI import time.
try:
    from embeddyn.build import prepare_zephyr_app
    app.command()(prepare_zephyr_app)
except ImportError as error:
    logging.getLogger(__name__).debug("prepare-zephyr-app unavailable: %s", error)

try:
    from embeddyn.backend import start_embeddyn_app
    app.command("run")(start_embeddyn_app)
except ImportError as error:
    logging.getLogger(__name__).debug("interactive Embeddyn backend unavailable: %s", error)

try:
    from embeddyn.simulate import simulate
    app.command()(simulate)
except ImportError as error:
    logging.getLogger(__name__).debug("Renode simulation command unavailable: %s", error)


@app.callback()
def set_logging(log_level: Optional[str] = None):
    if not log_level:
        log_level = os.environ.get("LOGLEVEL", "INFO").upper()
    logging.basicConfig(level=log_level, format="%(levelname)s:EMBEDDYN: %(message)s")
    try:
        _services_env()                       # tools installed with `embeddyn services install`, where nothing else chose
    except OSError as error:
        logging.getLogger(__name__).debug("services not used: %s", error)


def main():
    logging.addLevelName(logging.INFO, "\033[1;34m%s\033[1;0m" % logging.getLevelName(logging.INFO))
    logging.addLevelName(logging.WARNING, "\033[1;33m%s\033[1;0m" % logging.getLevelName(logging.WARNING))
    logging.addLevelName(logging.ERROR, "\033[1;31m%s\033[1;0m" % logging.getLevelName(logging.ERROR))
    from embeddyn import plugins
    try:
        plugins.commands(app)                # `embeddyn <plugin> <command>`
    except Exception as error:               # noqa: BLE001 - embeddyn works without them
        logging.getLogger(__name__).warning("the commands of the plugins are left out: %s", error)
    app()


if __name__ == "__main__":
    main()
