"""LVGL screens of displays on boards (lvglkit, gui/lvglscreens.py): what a display part needs, the screen folder, the
LVGL settings and firmware header made from it, and (where LVGL and a compiler are at hand) the screen drawn by LVGL.

Drawing needs the LVGL sources (EMBEDDYN_LVGL) and cc; building and running the firmware in Renode is opt-in
(EMBEDDYN_LVGL_RENODE=1, with RENODE_BIN and arm-none-eabi-gcc)."""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from embeddyn.mechatronics import lvglkit
from embeddyn.mechatronics.boardkit import displays
from embeddyn.mechatronics.gui import lvglscreens

EXAMPLES = Path(__file__).resolve().parents[2] / "examples/mechatronics/displays"

TFT_BOARD = {"id": "screen_board", "mcu": "STM32F411CE", "parts": [
    {"id": "display1", "kind": "display:tft28_ctp", "at": [5, 5],
     "pins": {"bus": "spi1", "cs": "PA4", "dc": "PA3", "light_pin": "PB0", "touch_bus": "i2c1", "touch_int": "PB1"}}]}
OLED_BOARD = {"id": "oled_board", "mcu": "STM32F401RE", "parts": [
    {"id": "oled1", "kind": "oled", "pins": {"bus": "i2c2"}, "address": "0x3D"},
    {"id": "button1", "kind": "button", "pin": "PC13"}]}


@pytest.fixture(scope="session")
def shared(tmp_path_factory):
    """One data folder for the session: LVGL's compiled library is cached there, and compiling it takes a while."""
    return tmp_path_factory.mktemp("lvgl-data")


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch, shared):
    """The Lab's data folder and the display modules of the examples."""
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(shared))
    monkeypatch.setenv("EMBEDDYN_DISPLAYS_DIR", str(tmp_path / "displays"))
    (tmp_path / "displays").mkdir()
    for name in ("tft28_ctp", "oled096_i2c"):
        shutil.copy(EXAMPLES / f"{name}.display.yaml", tmp_path / "displays")
    displays._registered = ()
    displays.register()
    yield tmp_path
    displays._registered = ()
    displays.register()


def test_setup_of_a_display_module():
    setup = lvglkit.setup_of(TFT_BOARD, "display1")
    assert (setup["width"], setup["height"], setup["mono"]) == (240, 320, False)
    assert setup["controller"] == "tft_ili9341" and setup["bus"] == "spi1"
    assert (setup["cs"], setup["dc"]) == ("PA4", "PA3")
    assert setup["light"] == {"pin": "PB0", "active_low": False}
    assert setup["touch"]["kind"] == "touch_ft6206" and setup["touch"]["bus"] == "i2c1" and setup["touch"]["int"] == "PB1"
    assert setup["touch"]["address"] == 0x38
    assert setup["firmware"] == []


def test_setup_of_a_plain_controller_part():
    setup = lvglkit.setup_of(OLED_BOARD, "oled1")
    assert (setup["width"], setup["height"], setup["mono"]) == (128, 64, True)
    assert setup["address"] == 0x3D and setup["touch"] is None
    assert setup["firmware"] == []


def test_what_cannot_be_built_is_said():
    with pytest.raises(lvglkit.LvglError, match="no part"):
        lvglkit.setup_of(OLED_BOARD, "nothing")
    with pytest.raises(lvglkit.LvglError, match="cannot draw"):
        lvglkit.setup_of(OLED_BOARD, "button1")
    other = {**OLED_BOARD, "mcu": "ATSAMD21G18"}
    assert any("STM32F4" in p for p in lvglkit.setup_of(other, "oled1")["firmware"])
    spi = {**OLED_BOARD, "parts": [{**OLED_BOARD["parts"][0], "pins": {"bus": "spi1"}}]}
    assert any("talks I2C" in p for p in lvglkit.setup_of(spi, "oled1")["firmware"])


def test_the_screen_folder(tmp_path):
    folder = tmp_path / "screen"
    setup = lvglkit.setup_of(TFT_BOARD, "display1")
    lvglkit.create(folder, setup)
    assert json.loads((folder / lvglkit.PROFILE).read_text())["width"] == 240
    ui = (folder / "ui.c").read_text()
    assert "void build_ui(lv_obj_t * parent)" in ui and "lv_slider_create" in ui
    assert ui.isascii()
    assert "build_ui" in (folder / "ui.h").read_text()
    assert "build/" in (folder / ".gitignore").read_text()
    (folder / "ui.c").write_text("/* mine */\n")
    lvglkit.create(folder, setup)                   # a screen made in the designer stays
    assert (folder / "ui.c").read_text() == "/* mine */\n"
    small = lvglkit.starter(128, 64, True, "OLED 128 × 64")
    assert "lv_bar_create" in small and "lv_slider_create" not in small and small.isascii()


def test_lv_conf_follows_the_panel_and_the_fonts_used():
    setup = lvglkit.setup_of(OLED_BOARD, "oled1")
    conf = lvglkit.lv_conf(setup, "lv_obj_set_style_text_font(x, &lv_font_montserrat_20, 0);")
    assert "#define LV_FONT_MONTSERRAT_20 1" in conf and "#define LV_FONT_MONTSERRAT_10 1" in conf
    assert "#define LV_USE_THEME_MONO 1" in conf and "@" not in conf
    big = lvglkit.lv_conf(lvglkit.setup_of(TFT_BOARD, "display1"), "")
    assert "#define LV_FONT_MONTSERRAT_14 1" in big and "#define LV_USE_THEME_MONO 0" in big


def test_memory_of_a_chip_file_takes_the_last_size():
    text = ("sram: Memory.MappedMemory @ sysbus 0x20000000\n    size: 0x40000\n"
            "flash: Memory.MappedMemory @ sysbus 0x08000000\n    size: 0x100000\n"
            "sram:\n    size: 0x20000\n")
    memory = lvglkit._memory(text)
    assert memory["sram"] == (0x20000000, 0x20000)
    assert memory["flash"] == (0x08000000, 0x100000)


def test_pins_and_the_board_header():
    assert lvglkit._pin("PA4") == "0x04" and lvglkit._pin("PC13") == "0x2D"
    assert lvglkit._pin("") == "NO_PIN"
    with pytest.raises(lvglkit.LvglError, match="STM32 pins"):
        lvglkit._pin("nonsense")
    setup = lvglkit.setup_of(TFT_BOARD, "display1")
    layout = {"platform": "stm32f411", "flash": (0x08000000, 0x80000), "ram": (0x20000000, 0x20000), "cpu": "cortex-m4",
              "bases": {"spi1": 0x40013000, "i2c1": 0x40005400}}
    header = lvglkit.board_header(setup, layout)
    for line in ("#define PANEL_ILI9341 1", "#define PANEL_WIDTH 240", "#define PANEL_SPI 0x40013000u", "#define PANEL_CS 0x04",
                 "#define PANEL_DC 0x03", "#define PANEL_MADCTL 0x48", "#define LIGHT_PIN 0x10", "#define TOUCH_I2C 0x40005400u",
                 "#define TOUCH_ADDRESS 0x38", "#define CPU_HZ 16000000u"):
        assert line in header, line


def test_screen_folders_live_with_the_board(tmp_path):
    saved = tmp_path / "boards" / "screen_board"
    saved.mkdir(parents=True)
    assert lvglscreens.folder_of(TFT_BOARD, "display1", str(saved)) == saved / "screens" / "display1"
    draft = lvglscreens.folder_of(TFT_BOARD, "display1", None)
    assert draft == lvglkit.data_dir() / "screens" / "screen_board" / "display1"


def test_the_designer_writes_what_the_kit_builds():
    """The UI designer writes ui.c / ui.h at the folder's root; the kit builds exactly those."""
    assert lvglkit.UI == Path("ui.c") and lvglkit.HEADER == Path("ui.h")
    designer = Path(__file__).resolve().parents[2] / "externals/astro_ui_designer/standalone/js/display-target.js"
    if designer.is_file():
        text = designer.read_text(encoding="utf-8")
        assert f"'{lvglkit.PROFILE}'" in text and f"'{lvglkit.DESIGN}'" in text


lvgl_ready = pytest.mark.skipif(lvglkit.home() is None or not lvglkit.compilers()["host"],
                                reason="needs the LVGL sources (EMBEDDYN_LVGL) and cc")


@lvgl_ready
@pytest.mark.parametrize("board,part,size", [(TFT_BOARD, "display1", (240, 320)), (OLED_BOARD, "oled1", (128, 64))])
def test_lvgl_draws_the_screen(tmp_path, board, part, size):
    folder = tmp_path / "screen"
    lvglkit.create(folder, lvglkit.setup_of(board, part))
    result = lvglkit.render(folder)
    assert (result["width"], result["height"]) == size
    assert result["png"].startswith(b"\x89PNG") and Path(result["path"]).is_file()
    (folder / "ui.c").write_text('#include "ui.h"\nvoid build_ui(lv_obj_t * parent) { nonsense(parent); }\n')
    with pytest.raises(lvglkit.LvglError, match="did not compile"):
        lvglkit.render(folder)


@pytest.mark.skipif(os.environ.get("EMBEDDYN_LVGL_RENODE") != "1", reason="opt-in: EMBEDDYN_LVGL_RENODE=1 (Renode, arm-none-eabi-gcc)")
@lvgl_ready
@pytest.mark.parametrize("board,part", [(TFT_BOARD, "display1"), (OLED_BOARD, "oled1")])
def test_the_emulated_board_shows_the_screen(tmp_path, board, part):
    """The firmware for the board's chip runs in Renode, and its display shows, pixel for pixel, what LVGL drew on this
    computer."""
    folder = tmp_path / "screen"
    lvglkit.create(folder, lvglkit.setup_of(board, part))
    (folder / lvglscreens.BOARD).parent.mkdir(parents=True, exist_ok=True)
    (folder / lvglscreens.BOARD).write_text(json.dumps({"board": board, "part": part, "files": {}, "folder": ""}))
    drawn = lvglkit.render(folder)["png"]
    result = lvglscreens.run({"folder": str(folder), "seconds": 2})
    assert result["ok"], result["problem"]
    assert (folder / "build" / "board.png").read_bytes() == drawn
