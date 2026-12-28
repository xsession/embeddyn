"""Pictures of the tools for their own manuals: the frame of a Lab picture, cut out.

The manuals of the tools live in their repositories (externals/<tool>/docs). Their pictures are the ones that
capture_tour.py took in the Lab, without the Lab around them:

    python tools/docs/tool_pictures.py            # after capture_tour.py; then fetch_service_docs.py
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
IMAGES = ROOT / "docs" / "images"
TOP, BOTTOM = 62, 958
#: tool → (left edge of its frame in a 1600 × 980 picture, folder in its repository, {its name: the Lab's picture})
TOOLS = {
    "pin_configurator": (360, "docs/images", {
        "pins": "lab-pins.png", "assign": "lab/pins-assign.gif", "clock": "lab/pins-clock.png", "modules": "lab/pins-modules.png",
        "board": "lab/pins-board.png", "protocols": "lab/pins-protocols.png",
        "canopen": "lab/pins-canopen.png", "neopixel": "lab/pins-neopixel.png", "fpga-pins": "lab/pins-fpga-pins.png",
        "catalog": "lab/pins-catalog.png"}),
    "openhdl-designer": (270, "docs/images", {
        "design": "lab-hdl.png", "component": "lab/hdl-component.png", "memory": "lab/hdl-memory.png", "pins": "lab/hdl-pins.png",
        "hdl": "lab/hdl-hdl.png", "simulation": "lab/hdl-simulation.png", "simulate": "lab/hdl-simulate.gif",
        "build": "lab/hdl-build.png", "resources": "lab/hdl-resources.png"}),
    "openFPGALoader": (40, "docs/guide/images", {
        "program": "lab-loader.png", "hardware": "lab/loader-hardware.png", "flash": "lab/loader-flash.png",
        "diagnostics": "lab/loader-diagnostics.png", "xvc-mcu": "lab/loader-xvc-mcu.png", "catalogs": "lab/loader-catalogs.png"}),
    "openocd": (40, "docs/studio/images", {
        "overview": "lab-probe.png", "session-setup": "lab/probe-session-setup.png",
        "flash": "lab/probe-flash.png", "debug": "lab/probe-debug.png",
        "peripherals": "lab/probe-peripherals.png"}),
    "chsm": (40, "docs/images", {
        "editor": "lab/states-edit.png", "simulate": "lab/states-simulate.gif", "code": "lab/states-code.png", "live": "lab-states.png"}),
    "pyontrust": (310, "docs/images", {
        "hil-dashboard": "lab-bench.png", "run": "lab/bench-run.gif", "csv-plotter": "lab/bench-csv-plotter.png",
        "flowlab": "lab/bench-flowlab.png", "can-bus": "lab/bench-can-bus.png", "interfaces": "lab/bench-interfaces.png"}),
    "route_core": (40, "docs/images", {
        "layout": "lab/harness-demo.png", "product-fit": "lab/harness-fit.png",
        "cable-creator": "lab/harness-cable-creator.png", "assembly": "lab/harness-assembly-builder.png"}),
}


def main() -> None:
    for tool, (left, folder, pictures) in TOOLS.items():
        out = ROOT / "externals" / tool / folder
        out.mkdir(parents=True, exist_ok=True)
        for name, source in pictures.items():
            source = IMAGES / source
            target = out / f"{name}{source.suffix}"
            with Image.open(source) as image:
                k = image.width / 1600
                box = [round(v * k) for v in (left, TOP, 1600, BOTTOM)]
                if source.suffix == ".png":
                    image.crop(box).save(target, optimize=True)
                    continue
            subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-y", "-i", str(source), "-filter_complex",
                            f"crop={box[2] - box[0]}:{box[3] - box[1]}:{box[0]}:{box[1]},split[a][b];[a]palettegen[p];[b][p]paletteuse=dither=none",
                            str(target)], check=True)
        print(f"{tool}: {len(pictures)} pictures")


if __name__ == "__main__":
    main()
