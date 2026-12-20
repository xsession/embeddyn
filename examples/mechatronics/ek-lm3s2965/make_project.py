"""Writes ../ek-lm3s2965.yaml: the EK-LM3S2965 Rev C and the kit's LM3S2110 CAN device board, joined by a CAN bus.

    python examples/mechatronics/ek-lm3s2965/make_project.py

The main board runs firmware/firmware.elf, read from a real board:
    python -m embeddyn.mechatronics.flashdump --help
Without that file the board runs the repository's demo firmware (`firmware_fallback`).
"""
from pathlib import Path

from embeddyn.mechatronics import devboards
from embeddyn.mechatronics.emusetup import lab_project
from embeddyn.mechatronics.gui.document import to_yaml

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
DESCRIPTION = (
    "The Luminary Micro / TI EK-LM3S2965 Rev C evaluation board with the firmware read from the real one through J-Link "
    "(the quickstart maze game), and the kit's small CAN device board at the other end of the cable. Select starts and "
    "shoots, the navigation buttons walk (arrow keys, Space and R work on the board card), the speaker plays the music, "
    "and the CAN board's two buttons set its volume. See ek-lm3s2965/README.md.")


def build() -> dict:
    dump, device = HERE / "firmware" / "firmware.elf", devboards.board("lm3s2110_can_device")
    main = devboards.board("ek_lm3s2965")
    raw, _ = lab_project(main, PROJECT, dump)
    options = raw["instances"]["lm3s2965"]["options"]
    options["firmware_fallback"] = Path(main.firmware).relative_to(PROJECT).as_posix()
    small, _ = lab_project(device, PROJECT, device.firmware)
    for key in ("instances", "signals"):
        raw[key].update(small[key])
    gui, other = raw["metadata"]["gui"], small["metadata"]["gui"]
    gui["nodes"] += other["nodes"]
    gui["layout"].update({name: [x, y + 900.0] for name, (x, y) in other["layout"].items()})
    gui["nodes"].sort(key=lambda node: ("board_panel", "speaker").index(node["part"])
                      if node["part"] in ("board_panel", "speaker") else 2)
    raw.update(name="ek-lm3s2965-kit", step_seconds=0.01, duration_seconds=3600.0)
    raw["scheduler"] = {**raw.get("scheduler", {}), "parallel": True}     # the two Renodes step side by side
    raw["metadata"]["description"] = DESCRIPTION
    return raw


if __name__ == "__main__":
    path = PROJECT / "ek-lm3s2965.yaml"
    with path.open("w", encoding="utf-8", newline="\n") as out:
        out.write(to_yaml(build()))
    print(path)
