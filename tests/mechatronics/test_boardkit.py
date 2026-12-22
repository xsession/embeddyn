"""Boards of one's own (embeddyn/mechatronics/boardkit): chips, parts, importers, the board library and the try in Renode."""
from __future__ import annotations

import sys
import time
import zipfile
from pathlib import Path

import pytest

from embeddyn.mechatronics import devboards
from embeddyn.mechatronics.boardkit import check, chips, importers, kinds, library, sensors, spec

EXAMPLE = Path(__file__).resolve().parents[2] / "examples/mechatronics/boards/motion_panel"

CHIP = """
gpioPortA: GPIOPort.STM32_GPIOPort @ sysbus <0x40020000, +0x400>
gpioPortB: GPIOPort.STM32_GPIOPort @ sysbus <0x40020400, +0x400>
gpioPortC: GPIOPort.STM32_GPIOPort @ sysbus <0x40020800, +0x400>
usart1: UART.STM32_UART @ sysbus 0x40011000
usart2: UART.STM32_UART @ sysbus 0x40004400
i2c1: I2C.STM32F4_I2C @ sysbus 0x40005400
spi1: SPI.STM32SPI @ sysbus 0x40013000
adc1: Analog.STM32_ADC @ sysbus 0x40012000
timer3: Timers.STM32_Timer @ sysbus 0x40000400
"""
ROUTES = "timer3:\n    2 -> gpioPortB#00@02 | gpioPortF#09@02\n"


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A small Renode platform tree, so none of this needs Renode."""
    root = tmp_path / "renode" / "platforms"
    for name, text in {"cpus/st/stm32f405": CHIP + ROUTES, "cpus/st/stm32l476": CHIP + ROUTES, "cpus/st/stm32l432": CHIP,
                       "cpus/st/stm32g431": CHIP,
                       "boards/st/tiny": 'using "platforms/cpus/st/stm32f405.repl"\nLD2: Miscellaneous.LED @ gpioPortA 5\n'
                                         "B1: Miscellaneous.Button @ gpioPortC 13\n    -> gpioPortC@13\ngpioPortA:\n    5 -> LD2@0\n"}.items():
        path = root / f"{name}.repl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    monkeypatch.setattr(chips, "platforms_root", lambda: root)
    monkeypatch.setenv("EMBEDDYN_BOARDS_DIR", str(tmp_path / "boards"))
    monkeypatch.setattr(library, "_projects", [])
    library._cache.clear()
    yield tmp_path
    library._cache.clear()


def board(*parts, **more):
    return {"id": "demo", "name": "Demo", "mcu": "STM32F405RGT6", "parts": list(parts), **more}


def build(tmp_path, *parts, **more):
    return spec.build(board(*parts, **more), tmp_path)


# --- chips ------------------------------------------------------------------------------------------------------------

def test_chip_is_found_by_part_number_and_knows_its_pins(tree):
    assert chips.find("STM32F405RGT6") == ("cpus/st/stm32f405", True)
    assert chips.find("PIC18F4550") is None
    chip = chips.load("cpus/st/stm32f405")
    assert chip.pin("PA5") == chip.pin("gpioPortA 5") == chip.pin("PA5/SPI1_SCK") == ("gpioPortA", 5)
    assert chip.names("uart") == ["usart1", "usart2"]
    assert chip.peripheral("spi", "SPI1") == "spi1"
    assert chips.analog_input(chip, "PC2") == ("adc1", 12)
    with pytest.raises(ValueError, match="no pin 'PZ9'"):
        chip.pin("PZ9")


def test_chips_that_cannot_run_programs_are_not_offered(tree):
    root = tree / "renode" / "platforms"
    for name, text in {"cpus/microchip/pic16f877a": "// UNFINISHED: no register banks\n" + CHIP, "cpus/silabs/efr32s2/efr32xg24": CHIP,
                       "boards/st/shield": "led: Miscellaneous.LED @ gpioPortA 5\n"}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / f"{name}.repl").write_text(text, encoding="utf-8")
    assert "pic16f877a" not in (names := {row["name"] for row in chips.library()}) and not {"efr32xg24", "shield"} & names
    assert "stm32f405" in names and chips.find("PIC16F877A-I/P") is None


def test_ports_that_come_in_pairs(tree):
    path = tree / "renode" / "platforms" / "cpus" / "ti" / "msp430f5529.repl"
    path.parent.mkdir(parents=True)
    path.write_text("port_1_2: GPIOPort.MSP430_PortPair @ sysbus 0x200\nport_3_4: GPIOPort.MSP430_PortPair @ sysbus 0x220\n"
                    "usci_a0: UART.MSP430_eUSCI @ sysbus 0x5C0\n", encoding="utf-8")
    chip = chips.load("cpus/ti/msp430f5529")
    assert chip.pin("P1.0") == ("port_1_2", 0) and chip.pin("P2.1") == ("port_1_2", 9) and chip.pin("P4.7") == ("port_3_4", 15)
    assert chip.names("uart") == ["usci_a0"]
    with pytest.raises(ValueError):
        chip.pin("P5.0")


def test_platforms_are_not_read_outside_the_tree(tree):
    with pytest.raises(ValueError):
        chips.load("../../../etc/passwd")


def test_timer_outputs_reach_the_pins(tree):
    assert chips.timer_wiring(chips.load("cpus/st/stm32f405")) == (True, "")
    wired, text = chips.timer_wiring(chips.load("cpus/st/stm32l432"))      # borrowed from the L476, without the port it lacks
    assert wired and text == "timer3:\n    2 -> gpioPortB#00@02"
    assert chips.timer_wiring(chips.load("cpus/st/stm32g431")) == (False, "")
    built = spec.build({"id": "g4", "mcu": "STM32G431KB", "parts": [{"id": "led", "kind": "led", "pin": "PB0"}]}, tree)
    assert any("hardware PWM" in f["message"] for f in built.findings)


# --- parts ------------------------------------------------------------------------------------------------------------

def test_parts_become_pins_models_and_a_picture(tree):
    built = build(tree, {"id": "ok", "kind": "led", "pin": "PA5", "active_low": True, "color": "green"},
                  {"id": "go", "kind": "button", "pin": "PC13"}, {"id": "gain", "kind": "potentiometer", "pin": "PA1"},
                  {"id": "screen", "kind": "oled", "pins": {"bus": "i2c1"}, "address": "0x3C"},
                  {"id": "valve", "kind": "servo", "pin": "PB0"}, {"id": "t", "kind": "sensor", "chip": "LM75B", "pins": {"bus": "i2c1"}})
    made = built.board
    assert built.errors == [] and made.platform == "cpus/st/stm32f405"
    assert [(x.name, x.gpio, x.pin, x.active_low) for x in made.leds] == [("ok", "gpioPortA", 5, True)]
    assert [(b.name, b.gpio, b.pin) for b in made.buttons] == [("go", "gpioPortC", 13)]
    assert [k.name for k in made.knobs] == ["gain", "t_temperature"] and [t.name for t in made.taps] == ["valve"]
    assert "screen: Parts.SSD1306 @ i2c1 0x3C" in made.models and "0 -> valve@0" in made.models
    assert made.knobs[1].target.startswith("set sysbus.i2c1.t.")
    assert {s["type"] for s in made.picture["shapes"]} == {"led", "button", "knob", "display", "servo", "sensor"}
    assert made.picture["width"] > made.picture["board"][0]              # the servo hangs beside the board


def test_a_part_that_cannot_work_is_still_drawn_and_leaves_the_others_alone(tree):
    built = build(tree, {"id": "bad", "kind": "led", "pin": "PZ9"}, {"id": "good", "kind": "led", "pin": "PA5"},
                  {"id": "good", "kind": "led", "pin": "PA6"}, {"id": "spi1", "kind": "servo", "pin": "PB0"}, {"id": "x", "kind": "warp_drive"},
                  {"id": "later", "kind": "led", "emulate": False})
    assert [led.name for led in built.board.leds] == ["good"]
    assert len(built.errors) == 4
    dead = [s["part"] for s in built.board.picture["shapes"] if s.get("dead")]
    assert dead == ["bad", "good", "spi1", "later"]


def test_parts_on_one_spi_bus_need_their_chip_selects(tree):
    first = {"id": "a", "kind": "tft_ili9341", "pins": {"bus": "spi1", "cs": "PA4", "dc": "PA3"}}
    built = build(tree, first, {"id": "b", "kind": "sensor", "chip": "BMP280", "pins": {"bus": "spi1", "cs": "PB1"}})
    assert built.errors == [] and "a: Video.ILI9341 @ spi1Select 0" in built.board.models
    assert "b: Parts.BME280 @ spi1Select 1" in built.board.models and "1 -> spi1Select@1" in built.board.models
    assert built.board.knobs[0].target.startswith("set sysbus.spi1.spi1Select.b.")
    built = build(tree, first, {"id": "b", "kind": "sensor", "chip": "BMP280", "pins": {"bus": "spi1"}})
    assert "needs its chip select" in built.errors[0]["message"]


def test_a_serial_flash_and_the_wide_oled(tree, tmp_path):
    flash = {"id": "store", "kind": "flash", "chip": "W25Q128", "pins": {"bus": "spi1", "cs": "PA4"}}
    built = build(tree, flash, {"id": "screen", "kind": "oled_ssd1305", "pins": {"bus": "spi1", "cs": "PB1", "dc": "PA3"}})
    assert built.errors == [] and "store: Parts.SerialNorFlash @" in built.board.models and 'part: "W25Q128"' in built.board.models
    assert "screen: Parts.SSD1305 @" in built.board.models and len(kinds.FLASHES) >= 65
    missing = build(tree, {**flash, "image": "nowhere.bin"})
    assert "no image file nowhere.bin" in missing.errors[0]["message"]


def test_every_kind_is_described_for_the_editor():
    for kind in kinds.KINDS.values():
        row = kind.as_dict()
        assert row["id"] == kind.id and row["title"] and row["group"] in ("Indicators", "Controls", "Displays", "Touch", "Actuators", "Sensors", "Sound", "Other")
    assert len(sensors.table()) > 80 and sensors.find("BMP280") == "BMP280"


def test_a_board_must_make_sense(tree):
    for raw, message in (({**board(), "id": "9 lives"}, "letters, digits"), ({**board(), "mcu": "Z80"}, "no chip called 'Z80'"),
                         ({"id": "x", "parts": []}, "which microcontroller")):
        with pytest.raises(spec.BoardError, match=message):
            spec.build(raw, tree)


# --- the library ------------------------------------------------------------------------------------------------------

def test_saved_boards_are_dev_boards_of_the_lab(tree):
    program = tree / "app.elf"
    program.write_bytes(b"\x7fELF")
    folder, built = library.save({**board({"id": "ok", "kind": "led", "pin": "PA5"}), "firmware": "app.elf"}, {"app.elf": program})
    assert sorted(p.name for p in folder.iterdir()) == ["app.elf", "board.yaml", "demo.cir", "demo.repl", "demo.resc"]
    assert "LoadPlatformDescription @platforms/cpus/st/stm32f405.repl" in (folder / "demo.resc").read_text()
    assert spec.read(folder)["parts"][0]["pin"] == "PA5"
    assert library.find("demo").image == folder / "app.elf" and devboards.board("demo").id == "demo"
    node = {}
    _, companions = devboards.instantiate(library.find("demo"), "unit", node)
    assert node["options"]["inline_bindings"][0]["signal"] == "unit.ok" and any(c["part"] == "board_panel" for c in companions)
    assert any(p["id"] == "devboard_demo" for p in devboards.parts())
    with pytest.raises(spec.BoardError, match="already has"):
        library.save({**board(), "id": "ek_lm3s2965"})
    with pytest.raises(KeyError):
        library.delete("../boards")
    library.delete("demo")
    assert not folder.exists() and library.find("demo") is None


def test_a_broken_board_does_not_hide_the_others(tree):
    library.save(board({"id": "ok", "kind": "led", "pin": "PA5"}))
    broken = library.boards_dir() / "broken"
    broken.mkdir()
    (broken / "board.yaml").write_text("id: broken\nmcu: Z80\n")
    rows = {row["id"]: row for row in library.listing()}
    assert rows["demo"]["error"] == "" and "Z80" in rows["broken"]["error"] and rows["demo"]["mine"]
    assert "demo" in [b.id for b in library.boards()]


# --- importers --------------------------------------------------------------------------------------------------------

def footprint(ref, value, lib, x, y, *pads):
    body = "".join(f'(pad "{n}" smd rect (at {k} 0) (size 1 1) (layers "F.Cu") (net {net[0]} "{net[1]}") (pinfunction "{function}"))'
                   for k, (n, net, function) in enumerate(pads))
    return (f'(footprint "{lib}" (layer "F.Cu") (at {x} {y}) (property "Reference" "{ref}") (property "Value" "{value}")'
            f'(fp_rect (start -2 -1) (end 2 1) (layer "F.Fab")) {body})')


LED, SWITCH, LAMP, GND, VCC = (1, "LED_A"), (2, "BTN"), (3, "Net-(D1-K)"), (4, "GND"), (5, "+3V3")
PCB = '(kicad_pcb (version 20221018) ' + "".join((
    footprint("U1", "STM32F405RGT6", "Package_QFP:LQFP-64_10x10mm_P0.5mm", 120, 110, ("21", LED, "PA5"), ("9", SWITCH, "PC1"), ("12", GND, "VSS"), ("13", VCC, "VDD")),
    footprint("R1", "330", "Resistor_SMD:R_0402", 130, 110, ("1", LED, ""), ("2", LAMP, "")),
    footprint("D1", "Green", "LED_SMD:LED_0603_1608Metric", 135, 112, ("1", LAMP, "K"), ("2", VCC, "A")),
    footprint("SW1", "SW_Push", "Button_Switch_SMD:SW_SPST_B3U-1000P", 110, 125, ("1", SWITCH, "1"), ("2", GND, "2")),
    footprint("J1", "Conn_01x04", "Connector_PinHeader_2.54mm:PinHeader_1x04", 105, 105, ("1", VCC, ""), ("2", GND, "")))) + \
    '(gr_rect (start 100 100) (end 150 135) (layer "Edge.Cuts")))'


def test_kicad_layout_gives_places_and_pins(tree):
    path = tree / "thing.kicad_pcb"
    path.write_text(PCB, encoding="utf-8")
    draft = importers.from_kicad(path)
    assert draft.raw["size"] == [50.0, 35.0] and draft.raw["platform"] == "cpus/st/stm32f405"
    parts = {p["ref"]: p for p in draft.raw["parts"] if p.get("ref")}
    assert parts["D1"]["kind"] == "led" and parts["D1"]["pin"] == "PA5"
    assert parts["D1"]["active_low"] is True and parts["D1"]["color"] == "green"       # its anode is on the supply
    assert parts["SW1"]["kind"] == "button" and parts["SW1"]["pin"] == "PC1" and parts["SW1"]["at"] == [10.0, 25.0]
    assert spec.build(draft.raw, tree).errors == []


def test_kicad_test_points_stay_and_nets_without_access_are_named(tree):
    path = tree / "thing.kicad_pcb"
    more = footprint("TP1", "TestPoint", "TestPoint:TestPoint_Pad_D1.5mm", 140, 120, ("1", (6, "SWDIO"), "")) + \
        footprint("U2", "BMP280", "Package_LGA:LGA-8", 125, 125, ("1", (6, "SWDIO"), ""), ("3", (7, "I2C1_SDA"), ""), ("4", (8, "I2C1_SCL"), ""))
    u1 = footprint("U3", "24LC256", "Package_SO:SOIC-8", 128, 128, ("5", (7, "I2C1_SDA"), ""), ("6", (8, "I2C1_SCL"), ""))
    path.write_text(PCB.replace("(gr_rect", more + u1 + "(gr_rect"), encoding="utf-8")
    draft = importers.from_kicad(path)
    assert [(p["id"], p["net"], p["at"], p["side"]) for p in draft.raw["test_points"]] == [("TP1", "SWDIO", [40.0, 20.0], "top")]
    access = {row["net"]: row["by"] for row in draft.raw["test_access"]}
    assert access["SWDIO"] == ["TP1"] and access["+3V3"] == ["J1.1"] and access["I2C1_SDA"] == [] and "LED_A" not in access
    assert spec.read(spec.save(tree / "kept", draft.raw) if hasattr(spec, "save") else _written(tree, draft.raw))["test_points"] == draft.raw["test_points"]


def _written(tree, raw):
    file = tree / "board.yaml"
    file.write_text(spec.dump(raw), encoding="utf-8")
    return file


def test_an_archive_may_not_write_outside_its_folder(tree):
    good, bad = tree / "good.zip", tree / "bad.zip"
    with zipfile.ZipFile(good, "w") as archive:
        archive.writestr("project/thing.kicad_pcb", PCB)
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("../evil.kicad_pcb", PCB)
    assert importers.from_path(good, tree / "work1").raw["size"] == [50.0, 35.0]
    with pytest.raises(spec.BoardError, match="outside"):
        importers.from_path(bad, tree / "work2")
    assert not (tree / "evil.kicad_pcb").exists()


def test_cubemx_project_gives_labelled_pins(tree):
    path = tree / "app.ioc"
    path.write_text("Mcu.UserName=STM32F405RGTx\nMcu.Name=STM32F405RGTx\nMcu.Pin0=PA5\nMcu.PinsNb=2\nMcu.Pin1=PC13\n"
                    "PA5.Signal=GPIO_Output\nPA5.GPIO_Label=LED_GREEN\nPA5.GPIOParameters=GPIO_Label\n"
                    "PC13.Signal=GPIO_Input\nPC13.GPIO_Label=USER_BUTTON\nPC13.GPIO_PuPd=GPIO_PULLUP\n", encoding="utf-8")
    draft = importers.from_ioc(path)
    found = {p["pin"]: p for p in draft.raw["parts"]}
    assert found["PA5"]["kind"] == "led" and found["PA5"]["color"] == "green"
    assert found["PC13"]["kind"] == "button" and found["PC13"]["active_low"] is True


def test_renode_board_gives_its_leds_and_buttons(tree):
    draft = importers.from_renode("boards/st/tiny")
    assert {(p["kind"], p["pin"]) for p in draft.raw["parts"]} == {("led", "gpioPortA 5"), ("button", "gpioPortC 13")} or \
        sorted(p["kind"] for p in draft.raw["parts"]) == ["button", "led"]


def test_photo_is_straightened(tmp_path):
    np, image = pytest.importorskip("numpy"), pytest.importorskip("PIL.Image")
    from PIL import ImageDraw
    flat = image.new("RGB", (1000, 600), (25, 110, 60))
    ImageDraw.Draw(flat).rectangle((100, 100, 300, 250), fill=(20, 20, 20))
    rows, right = [], []
    for (x, y), (u, v) in zip(((0, 0), (1000, 0), (1000, 600), (0, 600)), ((420, 330), (1600, 250), (1700, 1050), (330, 980))):
        rows += [[u, v, 1, 0, 0, 0, -x * u, -x * v], [0, 0, 0, u, v, 1, -y * u, -y * v]]
        right += [x, y]
    view = tuple(np.linalg.solve(np.array(rows, float), np.array(right, float)))
    noise = np.random.default_rng(1).integers(0, 14, (1500, 2000, 3))
    desk = image.fromarray((np.array([200, 175, 150]) + noise).astype(np.uint8))
    desk.paste(flat.transform(desk.size, image.PERSPECTIVE, view), (0, 0), image.new("L", flat.size, 255).transform(desk.size, image.PERSPECTIVE, view))
    desk.save(tmp_path / "photo.jpg")
    made = importers.straighten_photo(tmp_path / "photo.jpg", tmp_path / "out" / "photo.jpg", 100, 60)
    assert made["size"] == [100, 60]
    got = np.asarray(image.open(tmp_path / "out" / "photo.jpg").convert("L").resize(flat.size), int)
    assert abs(got - np.asarray(flat.convert("L"), int)).mean() < 3


def test_a_round_board_is_cut_at_its_edge(tmp_path):
    np, image = pytest.importorskip("numpy"), pytest.importorskip("PIL.Image")
    pytest.importorskip("scipy")
    from PIL import ImageDraw
    desk = image.new("RGB", (900, 700), (205, 200, 195))
    draw = ImageDraw.Draw(desk)
    draw.ellipse((200, 100, 700, 600), fill=(25, 110, 60))
    draw.rectangle((430, 130, 470, 170), fill=(240, 240, 240))           # a part at twelve o'clock stays there
    desk.save(tmp_path / "round.png")
    made = importers.straighten_photo(tmp_path / "round.png", tmp_path / "out.jpg", 50, 50)
    assert made["size"] == [50, 50] and any("no four corners" in n for n in made["notes"])
    got = np.asarray(image.open(tmp_path / "out.jpg").convert("L").resize((500, 500)), int)
    want = np.asarray(desk.crop((200, 100, 700, 600)).convert("L"), int)
    assert abs(got - want).mean() < 4


@pytest.mark.parametrize("missing", [True, False])
def test_a_photo_that_cannot_be_straightened_is_used_as_it_is(tmp_path, monkeypatch, missing):
    import base64, sys
    from embeddyn.mechatronics.gui import boards
    if missing:                                            # an installation without the photo packages
        for name in [n for n in sys.modules if n.startswith("embeddyn.mechatronics.importer.pcb_photo")]:
            monkeypatch.delitem(sys.modules, name)
        monkeypatch.delattr("embeddyn.mechatronics.importer.pcb_photo", raising=False)
        monkeypatch.setitem(sys.modules, "PIL", None)
        content = b"any picture"
    else:                                                  # nothing in it has the colour of a board
        image = pytest.importorskip("PIL.Image")
        pytest.importorskip("scipy")
        image.new("RGB", (60, 40), (128, 128, 128)).save(tmp_path / "grey.png")
        content = (tmp_path / "grey.png").read_bytes()
    made = boards.photo({"name": "top.PNG", "data": base64.b64encode(content).decode(), "width": 50, "height": 50})
    assert made["name"] == "photo.png" and Path(made["file"]).read_bytes() == content
    assert ("embeddyn[boards]" in made["notes"][0]) == missing
    with pytest.raises(ValueError, match="has to be"):
        boards.photo({"name": "top.txt", "data": base64.b64encode(b"x").decode(), "straight": True})


# --- the Lab's editor -------------------------------------------------------------------------------------------------

def test_editor_previews_saves_and_opens_a_board(tree):
    from embeddyn.mechatronics.gui import boards
    raw = board({"id": "ok", "kind": "led", "pin": "PA5"})
    shown = boards.preview({"board": raw})
    assert shown["findings"] == [] and shown["chip"]["uart"] == ["usart1", "usart2"] and shown["panel"]["shapes"]
    lost = boards.preview({"board": {**raw, "mcu": "Z80"}})              # no chip yet: the board is still shown
    assert lost["findings"][0]["level"] == "error" and lost["panel"]["shapes"]
    saved = boards.save({"board": raw})
    with pytest.raises(ValueError, match="already is a board"):
        boards.save({"board": raw})
    assert boards.save({"board": raw, "replace": True})["id"] == saved["id"] == "devboard_demo"
    assert boards.open_board("demo")["board"]["parts"][0]["id"] == "ok"
    with pytest.raises(KeyError):
        boards.photo_file("demo")
    with pytest.raises(ValueError, match="damaged"):
        boards.import_board({"name": "x.zip", "data": "***"})


# --- Renode -----------------------------------------------------------------------------------------------------------

def test_without_renode_the_check_says_so(tree, monkeypatch):
    monkeypatch.setattr(check, "renode_executable", lambda: None)
    built = build(tree, {"id": "ok", "kind": "led", "pin": "PA5"})
    assert "RENODE_BIN" in check.run(built.board)["error"]


@pytest.mark.skipif(sys.platform != "linux", reason="looks in /proc")
def test_a_check_that_takes_too_long_leaves_no_renode_behind(tree, tmp_path, monkeypatch):
    # RENODE_BIN is often a script that starts the emulator as its child
    pid_file, script = tmp_path / "pid", tmp_path / "renode.sh"
    script.write_text(f"#!/bin/sh\nsleep 60 &\necho $! > {pid_file}\nwait\n")
    script.chmod(0o755)
    monkeypatch.setenv("RENODE_BIN", str(script))
    monkeypatch.setattr(check, "renode_root", lambda exe: tmp_path)
    built = build(tree, {"id": "ok", "kind": "led", "pin": "PA5"})
    assert "no answer" in check.run(built.board, timeout=1.0)["error"]
    stat = Path(f"/proc/{pid_file.read_text().strip()}/stat")
    for _ in range(50):
        try:
            if stat.read_text().split()[2] == "Z":
                break
        except (FileNotFoundError, ProcessLookupError):     # gone, or just going
            break
        time.sleep(0.1)
    else:
        pytest.fail("the emulator is still running")


@pytest.mark.skipif(not devboards.renode_executable(), reason="Renode not installed (RENODE_BIN)")
def test_example_panel_runs_its_firmware():
    """Servo, motor, buzzer and RGB LED hang on hardware timers here: the parts must follow them and the clock must not stall."""
    built = library.load(EXAMPLE)
    assert built.findings == []
    result = check.run(built.board, seconds=1.0, timeout=120)
    assert result["ok"], result["error"] or result["messages"]
    assert set(result["parts"]) >= {"screen_screen", "counter_screen", "valve", "motor", "mood_green", "start", "angle"}
    assert "servo 90 deg, speed 50 %, temperature 220/10 C" in result["console"]


@pytest.mark.parametrize("cpu, image, command", [
    ("CPU.MCS51", None, "LoadHEX"), ("CPU.PIC16", "app.hex", "LoadHEX"), ("CPU.STM8", "app.elf", "LoadELF"),
    ("CPU.CortexM", None, "LoadELF"), ("CPU.CortexM", "app.hex", "LoadHEX")])
def test_the_program_is_loaded_as_its_compiler_makes_it(cpu, image, command):
    assert chips.Chip("cpus/x", {"cpu": cpu}).load_command(image) == f"sysbus {command} $bin"


def test_ports_of_the_small_chips(tree):
    chip = chips.Chip("cpus/microchip/at89s52", {"port1": "MCS51.MCS51_Port", "port3": "MCS51.MCS51_Port"})
    assert chip.pin("P3.2") == ("port3", 2) and chip.open_drain(("port1", 4)) == ("port1", 12)
    chip = chips.Chip("cpus/microchip/pic16f877a", {"portb": "PIC.PIC_Port", "portc": "PIC.PIC_Port"})
    assert chip.pin("RC6/TX") == ("portc", 6) and chip.open_drain(("portb", 0)) == ("portb", 8)


def test_pins_and_program_of_the_c2000(tree):
    chip = chips.Chip("cpus/ti/tms320f280049", {"cpu": "CPU.C2000", "gpio": "TIC2000.C2000_F28004x_GPIO", "adca": "TIC2000.C2000_ADC4",
                                                "analog": "TIC2000.C2000_F28004x_Analog"})
    assert chip.load_command("app.out") == "cpu LoadTIProgram $bin" and chip.pin("GPIO23") == ("gpio", 23)
    assert chips.analog_input(chip, "ADCINB2") == ("analog", 18) and chips.analog_input(chip, "C1") == ("analog", 33)
    assert chips.analog_input(chips.Chip("cpus/ti/tms320f28069", {"adc": "TIC2000.C2000_ADC"}), "ADCINB2") == ("adc", 10)


def test_board_edge_round_rounded_and_own_outline(tmp_path):
    from embeddyn.mechatronics.boardkit import solid, spec
    base = {"id": "head", "name": "Sensor head", "size": [40, 40], "parts": []}
    assert spec.outline(base) is None and "outline" not in spec.plain(base)
    ring = spec.plain({**base, "shape": "round"})["outline"]
    assert all(abs(((x - 20) ** 2 + (y - 20) ** 2) ** 0.5 - 20) < 0.01 for x, y in ring)
    soft = spec.outline({**base, "shape": "rounded", "corner": 5})
    assert min(x for x, _ in soft) == 0 and max(y for _, y in soft) == 40 and [0, 0] not in soft
    assert spec.outline({**base, "outline": [[0, 0], [40, 0], [20, 40]]}) == [[0, 0], [40, 0], [20, 40]]
    for wrong in ({"shape": "star"}, {"outline": [[0, 0], [1, 1]]}, {"outline": [[0, 0], "x", 3]}):
        with pytest.raises(spec.BoardError):
            spec.outline({**base, **wrong})
    # the 3-D board has the shape too: nothing in its corners
    slab = [p for p in solid.model(spec.plain({**base, "shape": "round"}))["shape"] if p.get("board")]
    assert min(p["s"][0] for p in slab) < 15 < 39 < max(p["s"][0] for p in slab)
    # kept by the board's file
    (tmp_path / spec.FILE).write_text(spec.dump({**base, "shape": "rounded", "corner": 5}), encoding="utf-8")
    again = spec.read(tmp_path)
    assert (again["shape"], again["corner"]) == ("rounded", 5)


SPICE_BOARD = {"id": "warm", "name": "Warm", "mcu": "STM32F411CE", "size": [60, 40], "shape": "round", "spice": {"mcu_ma": 30}, "parts": [
    {"id": "led1", "kind": "led", "pin": "PC13", "active_low": True, "spice": {"ohm": 220, "rth": 200}},
    {"id": "led2", "kind": "led", "pin": "PB0", "color": "blue"},
    {"id": "button1", "kind": "button", "pin": "PB1"},
    {"id": "relay1", "kind": "relay", "pin": "PB13"},
    {"id": "sensor1", "kind": "sensor", "chip": "BME280", "pins": {"bus": "i2c1"}, "spice": {"current_ma": 2, "rth": 100}},
    {"id": "heater1", "kind": "led", "pin": "PB5",
     "spice": {"model": "* maker's file\n.subckt HEAT in\n+ ret tj\nR1 in ret 100\n.ends", "nodes": {"in": "pin", "ret": "gnd"}, "rth": 50}}]}


def test_spice_circuit_of_a_board():
    from embeddyn.mechatronics.boardkit import spice
    made = spice.circuit(SPICE_BOARD)
    text = made["netlist"]
    assert made["notes"] == [] and "maker's" not in text and "Xheater1 heater1_1 heater1_2 t_heater1 heat" in text
    assert "Vlevel_pc13 level_pc13 0 0" in text and "Vlevel_pb0 level_pb0 0 1" in text      # each lit
    rows = {row["id"]: row for row in made["parts"]}
    assert rows["sensor1"]["estimated"] == [] and "rth" in rows["led2"]["estimated"] and rows["heater1"]["own"]
    # a part that cannot be simulated is named and leaves the others alone
    bad = {**SPICE_BOARD, "parts": [*SPICE_BOARD["parts"], {"id": "q", "kind": "relay", "pin": "PA1", "spice": {"model": ".subckt A x y\nR1 x y 1\n.ends"}}]}
    notes = spice.circuit(bad)["notes"]
    assert len(notes) == 1 and "port x" in notes[0]


@pytest.mark.parametrize("text", [
    ".control\nshell touch /tmp/x\n.endc", ".include /etc/passwd", ".lib 'x' tt", ".subckt a b\nA1 b m\n.ends",
    ".subckt a b c\n.model p d_process(process_file=\"/bin/sh\")\n.ends", "R1 a b 1", ".subckt a b\nR1 b 0 1", ".ends", "* nothing"])
def test_spice_model_of_a_shared_board_cannot_run_or_read_anything(text):
    from embeddyn.mechatronics.boardkit import spice
    with pytest.raises(spec.BoardError):
        spice.read_model(text)
    assert spice.read_model("*# shell ls\n.model D1 D(Is=1e-14)")[0] == [".model D1 D(Is=1e-14)"]


def test_spice_heat_of_a_board():
    from embeddyn.mechatronics.adapters.ngspice_shared import NgspiceError, find_library
    from embeddyn.mechatronics.boardkit import spice
    try:
        find_library()
    except NgspiceError:
        pytest.skip("no libngspice")
    done = spice.solve(SPICE_BOARD)
    assert done["error"] == ""
    rows = {row["id"]: row for row in done["parts"]}
    # all that is supplied becomes heat, and all of it leaves through the board
    total = sum(row["mw"] for row in rows.values())
    assert total == pytest.approx(3.3 * done["supply_ma"] + 5 * done["supply5_ma"], rel=1e-3)
    area = 3.14159 * 30 * 20 * 1e-6
    assert done["board_celsius"] == pytest.approx(25 + total / 1000 / (2 * spice.AIR * area), rel=0.01)
    assert rows["heater1"]["mw"] == pytest.approx((3.3 / 140) ** 2 * 100 * 1000, rel=0.01)
    assert rows["heater1"]["celsius"] == pytest.approx(done["board_celsius"] + rows["heater1"]["mw"] * 0.05, abs=0.05)
    assert rows["sensor1"]["mw"] == pytest.approx(6.6, rel=0.01)
    assert "error" in done and spice.solve({**SPICE_BOARD, "spice": {"ambient": 60}})["board_celsius"] > 60
