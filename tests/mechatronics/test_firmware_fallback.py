"""`firmware_fallback`: the image a Renode board runs while its own firmware is not there."""
from pathlib import Path

from embeddyn.mechatronics.factory import renode_kwargs
from embeddyn.mechatronics.model import MechatronicProject

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "mechatronics" / "ek-lm3s2965.yaml"


def test_fallback_only_when_the_firmware_is_missing(tmp_path: Path) -> None:
    project = MechatronicProject.load(EXAMPLE)
    cfg = project.instances["lm3s2965"]
    own, demo = tmp_path / "own.elf", tmp_path / "demo.elf"
    demo.write_bytes(b"\x7fELF")
    cfg.options.update(firmware=str(own), firmware_fallback=str(demo))
    assert renode_kwargs(project, cfg)["firmware"] == str(demo)
    own.write_bytes(b"\x7fELF")
    assert renode_kwargs(project, cfg)["firmware"] == str(own)


def test_example_names_the_board_image_first() -> None:
    options = MechatronicProject.load(EXAMPLE).instances["lm3s2965"].options
    assert options["firmware"] == "ek-lm3s2965/firmware/firmware.elf"
    assert options["firmware_fallback"] == "firmware/devboards/bin/ek_lm3s2965.elf"
