"""Manifests of the tools the Lab runs as child processes and shows in a frame (docs/SYSTEM_WORKBENCH.md, step P0).

Each framed tool (the pin configurator, OpenHDL Designer, RouteCore, the UI designer, OpenOCD Studio, the
openFPGALoader Control Center, the test bench, System Monitor) was known to the Lab only through its own Python class. A manifest says the same
things in one shape, so a client (the Lab page, the CLI, an agent) can list the tools, see which facet of a system
each one edits, and start, check or stop any of them the same way:

``GET /api/v1/tools`` → ``{"tools": [manifest + {"status": …}]}``; ``GET /api/v1/tools/<id>`` → one.

``start_timeout`` is the default of the class's ``start()`` (a test keeps them equal); ``health`` is the path the
Lab polls on the tool while it starts.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Callable

__all__ = ["Manifest", "MANIFESTS", "BY_ID", "listing"]


@dataclass(frozen=True)
class Manifest:
    id: str                      # the Lab API name: /api/<id>, /api/<id>/start, /api/<id>/stop
    title: str
    workspace: str               # the Lab workspace (data-ws) that frames it
    facets: tuple[str, ...]      # which side of a system it edits (SYSTEM_WORKBENCH.md: facets)
    module: str                  # the Python class that runs it: module:Class
    launch: str                  # what the class starts
    health: str                  # path polled on the tool while it starts
    start_timeout: float         # seconds the Lab waits for the health path
    source: str                  # where it comes from (submodule or environment variable)
    api: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["facets"] = list(self.facets)
        data["api"] = self.api or {"status": f"GET /api/{self.id}", "start": f"POST /api/{self.id}/start",
                                   "stop": f"POST /api/{self.id}/stop"}
        return data


MANIFESTS: tuple[Manifest, ...] = (
    Manifest("pins", "Pin configurator", "pins", ("pinout", "clocks", "devicetree", "packages"),
             "embeddyn.mechatronics.gui.pins:PinConfigurator", "python run.py --host --port", "/api/boards", 120.0,
             "externals/pin_configurator ($PIN_CONFIGURATOR_HOME)"),
    Manifest("hdl", "OpenHDL Designer", "hdl", ("fpga", "registers", "hdl-simulation"),
             "embeddyn.mechatronics.gui.hdl:HdlDesigner", "node server (OPENHDL_HOST/PORT)", "/api/health", 45.0,
             "externals/openhdl-designer ($OPENHDL_DESIGNER_HOME)"),
    Manifest("harness", "RouteCore harness editor", "harness", ("wiring", "harness"),
             "embeddyn.mechatronics.gui.harness:HarnessStudio", "node main --host --port", "/api/health", 30.0,
             "externals/route_core ($ROUTECORE_STUDIO_HOME)"),
    Manifest("uidesign", "Universal UI Designer", "uidesign", ("operator-ui", "display"),
             "embeddyn.mechatronics.gui.uidesign:UiDesigner", "the designer's server (ASTRO_UI_DESIGNER_PORT)",
             "/api/workspace/info", 30.0, "externals/astro_ui_designer ($ASTRO_UI_DESIGNER_HOME)"),
    Manifest("probe", "OpenOCD Studio", "probe", ("debug", "flash"),
             "embeddyn.mechatronics.gui.programmers:OpenOcdStudio", "OpenOCD Studio web server", "/api/health", 30.0,
             "externals/openocd/gui ($OPENOCD_GUI_HOME)"),
    Manifest("loader", "openFPGALoader Control Center", "loader", ("fpga-programming", "flash"),
             "embeddyn.mechatronics.gui.programmers:FpgaLoaderCenter", "openFPGALoader GUI web server", "/api/health",
             30.0, "externals/openFPGALoader/gui ($OPENFPGALOADER_GUI_HOME)"),
    Manifest("bench", "Test bench", "bench", ("measurement", "hil", "production-test"),
             "embeddyn.mechatronics.gui.testbench:TestBench", "python -m pyontrust.gateway.app --host --port", "/api/health", 60.0,
             "externals/pyontrust ($PYONTRUST_HOME)"),
    Manifest("computer", "System Monitor", "computer", ("host-sensors", "stability-tests", "benchmarks"),
             "embeddyn.mechatronics.gui.computer:Computer", "system-monitor serve --no-open --port", "/api/snapshot", 20.0,
             "externals/system_monitor ($SYSTEM_MONITOR_HOME, $SYSTEM_MONITOR_BIN)"),
)
BY_ID = {m.id: m for m in MANIFESTS}


def listing(status: Callable[[str], Any] | None = None, only: str = "") -> list[dict[str, Any]]:
    """Every manifest; with ``status`` (id -> the tool's status(), or an exception), also how each one is now."""
    items = []
    for manifest in (m for m in MANIFESTS if not only or m.id == only):
        item = manifest.as_dict()
        if status is not None:
            try:
                item["status"] = status(manifest.id)
            except Exception as error:               # noqa: BLE001 - one broken tool must not hide the others
                item["status"] = {"running": False, "error": f"{type(error).__name__}: {error}"}
        items.append(item)
    return items
