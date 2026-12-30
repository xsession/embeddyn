"""The pin configurator's board builder against the Lab's boards (gui/boardlink.py): made, kept the same, screens."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from embeddyn.mechatronics.boardkit import chips, library, sensors
from embeddyn.mechatronics.gui import boardlink

pytestmark = pytest.mark.skipif(not boardlink._catalogue(), reason="the pin configurator's submodule is not there")
needs_chips = pytest.mark.skipif(chips.platforms_root() is None, reason="no Renode: its platform files describe the chips")


@pytest.fixture(autouse=True)
def own_boards(tmp_path, monkeypatch):
    home = tmp_path / "boards"
    home.mkdir()
    monkeypatch.setattr(library, "boards_dir", lambda: home)
    monkeypatch.setattr(library, "folders", lambda: sorted(p for p in home.iterdir() if (p / "board.yaml").is_file()))
    monkeypatch.setattr(library, "home", lambda library=None: home)
    return home


def device(kind, name="", bus="", **at):
    entry = next(p for p in boardlink._catalogue() if p["id"] == kind)
    return {**copy.deepcopy(entry), "id": name or kind, "bus": bus, "at": at}


def drawing(*devices, **more):
    return {"version": 3, "board_id": "lp_stm32f411", "soc": "STM32F411", "package": "LQFP64", "pin_states": {},
            "external_device_states": {d["id"]: {"selected": True, "bus": d["bus"]} for d in devices},
            "builder": {"name": "Weather station", "external_devices": list(devices),
                        "manual_connections": [{"board_pin": 1, "device_id": d["id"], "device_pin": "CS"} for d in devices]}, **more}


def screen(**more):
    return {**device("ili9341_spi", bus="spi2", SCK="PC7", MOSI="PB15", MISO="PB14", CS="PC6", DC="PC8", RST="PA9", BL="PA8"), **more}


def weather():
    return drawing(screen(), device("bme280_i2c", bus="i2c1", SDA="PB7", SCL="PB6"), device("led", SIG="PA5"),
                   device("ds18b20", DQ="PA1"))


def board_of(answer):
    return yaml.safe_load((Path(answer["folder"]) / "board.yaml").read_text())


def parts(answer):
    return {p["id"]: p for p in board_of(answer)["parts"]}


def plan_of(answer):
    return json.loads(Path(answer["plan"]).read_text())


def write(answer, plan=None, board=None):
    if plan is not None:
        Path(answer["plan"]).write_text(json.dumps(plan))
    if board is not None:
        library.save(board, folder=Path(answer["folder"]))


@needs_chips
def test_a_drawing_becomes_a_board_with_its_plan_beside_it(own_boards):
    made = boardlink.to_lab({"document": weather()})
    assert made["made"] and made["board"] == "weather_station" and Path(made["folder"]) == own_boards / "weather_station"
    assert board_of(made)["mcu"] == "STM32F411"
    got = parts(made)
    assert got["ili9341_spi"]["kind"] == "tft_ili9341" and got["ili9341_spi"]["pins"] == {"bus": "spi2", "cs": "PC6", "dc": "PC8"}
    assert got["bme280_i2c"]["chip"] == "BME280" and got["bme280_i2c"]["pins"]["bus"] == "i2c1"
    assert got["led"]["pin"] == "PA5" and "ds18b20" not in got
    assert any("DS18B20" in n and "no model" in n for n in made["notes"])
    assert plan_of(made)["builder"]["board"] == "weather_station"
    assert boardlink.saved_plan(made["plan"]) == {**boardlink.saved_plan(made["plan"]), "linked": True, "board_changed": False, "plan_changed": False}


@needs_chips
def test_what_one_side_changes_goes_to_the_other():
    made = boardlink.to_lab({"document": weather()})
    plan = plan_of(made)
    plan["builder"]["external_devices"][0]["at"]["CS"] = "PB12"                        # in the builder
    plan["builder"]["external_devices"].append(device("button", SIG="PC13"))
    write(made, plan=plan)
    done = boardlink.saved_plan(made["plan"])
    assert done["board_changed"] and not done["plan_changed"]
    assert parts(made)["ili9341_spi"]["pins"]["cs"] == "PB12" and parts(made)["button"]["pin"] == "PC13"
    board = board_of(made)                                                              # in the Lab
    by = {p["id"]: p for p in board["parts"]}
    by["led"].update(pin="PA10", color="red")
    by["bme280_i2c"]["pins"]["bus"] = "i2c3"
    board["parts"] = [p for p in board["parts"] if p["id"] != "button"] + [{"id": "knob", "kind": "potentiometer", "pin": "PA0"}]
    write(made, board=board)
    done = boardlink.saved_board(made["folder"])
    assert done["plan_changed"] and not done["board_changed"]
    plan = plan_of(made)
    devices = {d["id"]: d for d in plan["builder"]["external_devices"]}
    assert devices["led"]["at"] == {"SIG": "PA10"} and devices["bme280_i2c"]["bus"] == "i2c3" and "button" not in devices
    assert plan["external_device_states"]["bme280_i2c"]["bus"] == "i2c3" and "button" not in plan["external_device_states"]
    assert devices["knob"]["fresh"] and devices["knob"]["at"] == {"ANALOG": "PA0"} and plan["builder"]["from"] == "lab"
    assert parts(made)["led"]["color"] == "red"
    done = boardlink.saved_plan(made["plan"])
    assert not done["board_changed"] and not done["plan_changed"]


@needs_chips
@pytest.mark.parametrize("side,pin", [("plan", "PB1"), ("board", "PB2")])
def test_both_changed_the_side_saved_last_wins_and_it_is_told(side, pin):
    made = boardlink.to_lab({"document": weather()})
    plan, board = plan_of(made), board_of(made)
    plan["builder"]["external_devices"][2]["at"]["SIG"] = "PB1"
    next(p for p in board["parts"] if p["id"] == "led")["pin"] = "PB2"
    write(made, plan, board)
    done = boardlink.saved_plan(made["plan"]) if side == "plan" else boardlink.saved_board(made["folder"])
    assert parts(made)["led"]["pin"] == pin and plan_of(made)["builder"]["external_devices"][2]["at"]["SIG"] == pin
    assert any("led" in n and "PB1" in n and "PB2" in n for n in done["notes"])


@needs_chips
def test_removed_in_the_builder_is_removed_in_the_lab_but_its_own_parts_stay():
    made = boardlink.to_lab({"document": weather()})
    board = board_of(made)
    board["parts"].append({"id": "fan", "kind": "pwm_fan", "pins": {"pwm": "PB0"}})
    library.save(board, folder=Path(made["folder"]))
    plan = plan_of(made)
    plan["builder"]["external_devices"] = [d for d in plan["builder"]["external_devices"] if d["id"] != "led"]
    write(made, plan=plan)
    done = boardlink.saved_plan(made["plan"])
    assert "led" not in parts(made) and "fan" in parts(made)
    assert any("fan" in n and "no such part" in n for n in done["notes"])


@needs_chips
def test_a_second_drawing_never_takes_the_board_of_the_first(tmp_path):
    one = boardlink.to_lab({"document": weather()})
    two = boardlink.to_lab({"document": weather()})
    assert (one["board"], two["board"]) == ("weather_station", "weather_station_2")
    copied = weather()
    copied["builder"]["board"] = one["board"]                                           # a drawing copied from the first, not saved
    assert boardlink.to_lab({"document": copied})["board"] == "weather_station_3"
    file = tmp_path / "mine.zpinproj"
    file.write_text(json.dumps(weather()))
    own = boardlink.to_lab({"document": weather(), "path": str(file)})
    assert own["plan"] == str(file) and boardlink.to_lab({"document": weather(), "path": str(file)})["board"] == own["board"]


@needs_chips
def test_a_part_that_is_not_wired_waits_and_a_plan_without_a_board_is_left_alone(tmp_path):
    made = boardlink.to_lab({"document": drawing(screen(at={}, bus=""), device("led", SIG="PA5"))})
    assert list(parts(made)) == ["led"] and any("once it is wired" in n for n in made["notes"])
    file = tmp_path / "other.zpinproj"
    file.write_text(json.dumps(weather()))
    assert boardlink.saved_plan(str(file)) == {"linked": False}


@needs_chips
def test_a_board_of_the_lab_gets_a_plan():
    folder, _ = library.save({"id": "lamp", "name": "Lamp", "mcu": "STM32F411", "parts": [
        {"id": "led1", "kind": "led", "pin": "PA5"}, {"id": "temp", "kind": "sensor", "chip": "SHT31", "pins": {"bus": "i2c1"}}]})
    made = boardlink.open_plan("lamp", "lp_stm32f411")
    plan = json.loads(Path(made["plan"]).read_text())
    devices = {d["id"]: d for d in plan["builder"]["external_devices"]}
    assert plan["board_id"] == "lp_stm32f411" and devices["led1"]["at"] == {"SIG": "PA5"}
    assert devices["temp"]["display"] and devices["temp"]["compatible"] == "sensirion,sht3xd" and devices["temp"]["bus"] == "i2c1"
    assert boardlink.open_plan("lamp")["made"] is False
    with pytest.raises(ValueError, match="own boards"):
        boardlink.open_plan("nucleo_f411re")


class Designer:
    opened = None

    def running(self):
        return True

    def open(self, folder):
        self.opened = Path(folder)
        return {"url": "http://127.0.0.1:1/?workspace=x"}


@needs_chips
def test_the_screens_of_a_display_are_designed_at_its_pixels():
    designer = Designer()
    made = boardlink.to_lab({"document": weather(), "part": "ili9341_spi"}, designer)
    setup = made["screen"]["setup"]
    assert (setup["width"], setup["height"], setup["controller"]) == (240, 320, "tft_ili9341") and setup["cs"] == "PC6" and not setup["firmware"]
    assert designer.opened == Path(made["folder"]) / "screens" / "ili9341_spi" and "display=1" in made["screen"]["url"]
    profile = json.loads((designer.opened / "embeddyn-display.json").read_text())
    assert (profile["width"], profile["height"]) == (240, 320)


@needs_chips
def test_a_display_without_a_model_or_of_another_size_is_designed_too():
    unknown = device("st7735r_spi", bus="spi1", CS="PA4", DC="PA3")
    made = boardlink.to_lab({"document": drawing(unknown), "part": "st7735r_spi"}, Designer())
    setup = made["screen"]["setup"]
    assert (setup["width"], setup["height"]) == (128, 160) and setup["firmware"] == ["the Lab has no model of this display"]
    made = boardlink.to_lab({"document": drawing(screen(width=320, height=240)), "part": "ili9341_spi"}, Designer())
    assert made["screen"]["setup"]["width"] == 320 and "240 x 320" in made["screen"]["setup"]["firmware"][0]


@needs_chips
def test_other_pixels_change_the_glass_of_a_design_and_keep_its_widgets():
    made = boardlink.to_lab({"document": weather(), "part": "ili9341_spi"}, Designer())
    folder = Path(made["screen"]["folder"])
    design = {"root": {"type": "page", "children": [{"type": "freeform", "name": "screen", "style": {"base": {"width": "240px", "height": "320px"}},
                                                     "children": [{"type": "button", "name": "go"}]}]}}
    (folder / "screen.astro-ui.json").write_text(json.dumps(design))
    (folder / "ui.c").write_text("/* mine */")
    plan = plan_of(made)
    plan["builder"]["external_devices"][0].update(width=320, height=240)
    write(made, plan=plan)
    boardlink.design(Path(made["folder"]), plan, "ili9341_spi", Designer())
    glass = json.loads((folder / "screen.astro-ui.json").read_text())["root"]["children"][0]
    assert glass["style"]["base"]["width"] == "320px" and glass["children"][0]["name"] == "go" and (folder / "ui.c").read_text() == "/* mine */"


@needs_chips
def test_the_firmware_of_a_screen_becomes_the_board_s(tmp_path):
    made = boardlink.to_lab({"document": weather()})
    elf = tmp_path / "out.elf"
    elf.write_bytes(b"\x7fELF")
    boardlink.use_firmware(made["board"], "ili9341_spi", str(elf))
    assert board_of(made)["firmware"] == "ili9341_spi-screen.elf" and (Path(made["folder"]) / "ili9341_spi-screen.elf").is_file()


@needs_chips
def test_every_part_with_a_model_loads_in_the_lab():
    """Each part of the builder, wired to pins of its own, gives a board without errors."""
    raw = {"id": "b", "name": "b", "mcu": "STM32F411", "parts": []}
    known = [e for e in boardlink._catalogue() if e.get("lab")]
    for entry in known:
        free = iter([f"PA{n}" for n in range(8)] + ["PB0", "PB1", "PB2"])
        at = {s: next(free) for s in entry["lab"].get("roles") or {}}
        bus = {"i2c": "i2c1", "spi": "spi2", "uart": "usart6"}.get(entry["bus_family"], "")
        boardlink.merge(drawing(device(entry["id"], bus=bus, **at)), raw, {}, "plan")
    assert {p["id"] for p in raw["parts"]} == {e["id"] for e in known}
    built = library.spec.build(library.spec.arrange(raw), Path("/nonexistent"))
    assert not [e for e in built.errors if "two parts" not in e["message"]]


@needs_chips
def test_every_known_sensor_chip_can_be_put_on_a_board():
    """Some chips give their Renode model an argument that is called model."""
    parts_ = []
    for n, (chip, known) in enumerate(sensors.table().items()):
        bus = known["buses"][0]
        parts_.append({"id": f"s{n}", "kind": "sensor", "chip": chip, "pins": {"bus": f"{bus}1", **({"cs": "PA4"} if bus == "spi" else {})}})
    built = library.spec.build(library.spec.arrange({"id": "b", "name": "b", "mcu": "STM32F411", "parts": parts_}), Path("/nonexistent"))
    assert not [e["message"] for e in built.errors if "argument" in e["message"]]


@needs_chips
def test_a_board_is_made_without_the_lab(own_boards, monkeypatch, capsys):
    """`python -m embeddyn.mechatronics.gui.boardlink`: what the configurator's button runs in a window of its own."""
    import io

    from embeddyn.mechatronics.gui import labsettings
    monkeypatch.setattr(labsettings, "apply", lambda values=None: [])
    before = boardlink.boards_stamp()
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"document": weather(), "path": ""})))
    assert boardlink.main() == 0
    done = json.loads(capsys.readouterr().out)
    assert done["ok"] and done["made"] and done["name"] == "Weather station"
    assert (own_boards / done["board"] / "board.yaml").is_file() and Path(done["plan"]).is_file()
    assert boardlink.boards_stamp() != before                # a Lab that runs notices
    again = json.loads(Path(done["plan"]).read_text())
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"document": again, "path": done["plan"]})))
    assert boardlink.main() == 0
    second = json.loads(capsys.readouterr().out)
    assert second["board"] == done["board"] and not second["made"]      # brought up to date, not made twice


def test_what_cannot_be_read_is_said(monkeypatch, capsys):
    import io
    monkeypatch.setattr("sys.stdin", io.StringIO("nonsense"))
    assert boardlink.main() == 1
    assert json.loads(capsys.readouterr().out)["ok"] is False
