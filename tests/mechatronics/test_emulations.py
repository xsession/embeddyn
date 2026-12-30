"""Renode emulations assigned by hand (boardkit/emulations.py, gui/emulationmods.py): the file, its checks, the ELF
variables, the bindings and script Renode gets, and the schematic part. The platform tree is test_boardkit's small one,
the firmware a made-up ELF: none of this needs Renode."""
from __future__ import annotations

import struct
from pathlib import Path

import pytest

from embeddyn.mechatronics import devboards
from embeddyn.mechatronics.boardkit import emulations

from test_boardkit import tree  # noqa: F401  (the small Renode platform tree)


def elf(path: Path, symbols: list[tuple[str, int, int, int]]) -> Path:
    """A minimal 32-bit little-endian ELF with a symbol table: (name, address, size, type) each, type 1 a variable."""
    strtab = b"\0" + b"".join(name.encode() + b"\0" for name, *_ in symbols)
    entries = [bytes(16)]
    at = 1
    for name, address, size, kind in symbols:
        entries.append(struct.pack("<IIIBBH", at, address, size, (1 << 4) | kind, 0, 1))   # global, in section 1
        at += len(name) + 1
    symtab = b"".join(entries)
    shoff = 52 + len(symtab) + len(strtab)
    header = b"\x7fELF" + bytes([1, 1, 1]) + bytes(9) + struct.pack("<HHIIIIIHHHHHH", 2, 40, 1, 0, 0, shoff, 0, 52, 0, 0, 40, 3, 0)
    sections = bytes(40)
    sections += struct.pack("<IIIIIIIIII", 0, 2, 0, 0, 52, len(symtab), 2, 1, 4, 16)                # .symtab, its names in 2
    sections += struct.pack("<IIIIIIIIII", 0, 3, 0, 0, 52 + len(symtab), len(strtab), 0, 0, 1, 0)   # .strtab
    path.write_bytes(header + symtab + strtab + sections)
    return path


@pytest.fixture
def mine(tmp_path, monkeypatch, tree):  # noqa: F811
    monkeypatch.setenv("EMBEDDYN_EMULATIONS_DIR", str(tmp_path / "emulations"))
    monkeypatch.setenv("EMBEDDYN_LOCAL_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


def doc(tmp_path: Path, **more) -> dict:
    firmware = elf(tmp_path / "ctrl.elf", [("speed", 0x20000010, 4, 1), ("tm", 0x20000020, 32, 1), ("main", 0x08000101, 40, 2)])
    out = {"id": "ctrl", "name": "Controller", "platform": "cpus/st/stm32f405", "firmware": str(firmware),
           "signals": [{"name": "led", "what": "digital_out", "pin": "PA5"},
                       {"name": "button", "what": "digital_in", "pin": "PC13", "invert": True},
                       {"name": "setpoint", "what": "analog_in", "pin": "adc1 3"},
                       {"name": "speed", "what": "variable_out", "symbol": "speed", "format": "float32", "unit": "rpm"},
                       {"name": "gain", "what": "variable_in", "symbol": "tm+6", "format": "int16", "scale": 100}],
           "uarts": [{"name": "console", "peripheral": "usart2"}]}
    out.update(more)
    return out


def test_the_variables_of_an_elf(tmp_path):
    found = emulations.symbols(elf(tmp_path / "x.elf", [("speed", 0x20000010, 4, 1), ("main", 0x08000101, 40, 2), ("tm", 0x20000020, 32, 1)]))
    assert found == [{"name": "speed", "address": 0x20000010, "size": 4}, {"name": "tm", "address": 0x20000020, "size": 32}]   # no functions


def test_signals_become_renode_bindings_and_a_script(mine):
    d = emulations.normal(doc(mine))
    assert [f for f in emulations.check(d) if f["level"] == "error"] == []
    by = {b["signal"]: b for b in emulations.bindings(d, "m")}
    assert by["m.led"] | {} == {**by["m.led"], "object": "sysbus.gpioPortA", "pin": 5, "property": "gpio_state", "direction": "output"}
    assert by["m.button"]["object"] == "sysbus.gpioPortC" and by["m.button"]["pin"] == 13 and by["m.button"]["invert"] is True
    assert by["m.setpoint"]["object"] == "sysbus.adc1" and by["m.setpoint"]["channel"] == 3 and by["m.setpoint"]["scale"] == 1e6   # V in, uV to Renode
    assert by["m.speed"]["address"] == 0x20000010 and by["m.speed"]["float32"] is True and by["m.speed"]["unit"] == "rpm"
    assert by["m.gain"]["address"] == 0x20000026 and by["m.gain"]["width"] == 2 and by["m.gain"]["signed"] is True and by["m.gain"]["scale"] == 100
    script = emulations.script_text(d)
    assert 'mach create "mcu"' in script and "machine LoadPlatformDescription @platforms/cpus/st/stm32f405.repl" in script
    assert "sysbus LoadELF $bin" in script and '$quantum?="1e-05"\nemulation SetGlobalQuantum $quantum' in script
    options = emulations.options(d, "m")
    assert options["uarts"] == [{"name": "console", "peripheral": "sysbus.usart2", "signal": "m.console"}]
    assert Path(options["script"]).read_text(encoding="utf-8") == script and options["variables"] == {"quantum": "1e-05"}


def test_check_finds_what_is_wrong(mine):
    d = emulations.normal(doc(mine, id="Bad", machine="my mcu", signals=[
        {"name": "led", "what": "digital_out", "pin": "PZ9"},
        {"name": "led", "what": "variable_out", "symbol": "nothing"},
        {"name": "wide", "what": "variable_out", "symbol": "speed+2", "format": "uint32"},
        {"name": "far", "what": "variable_out", "symbol": "tm+40"},
        {"name": "x", "what": "spin"}], uarts=[{"name": "console", "peripheral": "usart9"}]))
    said = " | ".join(f["message"] for f in emulations.check(d))
    assert "the id 'Bad'" in said and "machine name 'my mcu'" in said and "no pin 'PZ9'" in said and "two of that name" in said
    assert "no variable 'nothing'" in said and "speed+2 has 2 bytes left" in said and "+40 is past its end" in said
    assert "'spin' is not one of" in said and "no 'usart9' on the platform (it has usart1, usart2)" in said
    binary = emulations.normal(doc(mine, firmware=str(mine / "fw.bin"), signals=[]))
    (mine / "fw.bin").write_bytes(b"\0" * 16)
    assert any("needs its load address" in f["message"] for f in emulations.check(binary))
    binary["load_address"] = 0x08000000
    assert "sysbus LoadBinary $bin 0x08000000" in emulations.script_text(binary)


def test_a_platform_of_ones_own_and_a_script(mine):
    own = mine / "own.repl"
    own.write_text('using "platforms/cpus/st/stm32f405.repl"\nled2: Miscellaneous.LED @ gpioPortB 7\n', encoding="utf-8")
    d = emulations.normal(doc(mine, platform=str(own), signals=[{"name": "led", "what": "digital_out", "pin": "PB7"}], uarts=[]))
    assert [f for f in emulations.check(d) if f["level"] == "error"] == []
    assert {p["name"] for p in emulations.peripherals(d)} >= {"gpioPortA", "usart2", "led2"}
    assert f"machine LoadPlatformDescription @{own.resolve()}" in emulations.script_text(d)
    resc = mine / "own.resc"
    resc.write_text('mach create "board"\n', encoding="utf-8")
    scripted = emulations.normal(doc(mine, platform=str(resc), machine="board", signals=[{"name": "led", "what": "digital_out", "pin": "gpioPortB 7"}], uarts=[]))
    assert emulations.peripherals(scripted) == [] and emulations.bindings(scripted, "n")[0]["object"] == "sysbus.gpioPortB"
    assert f"include @{resc.resolve()}" in emulations.script_text(scripted) and "LoadELF" not in emulations.script_text(scripted)


def test_saved_it_is_a_schematic_part_that_keeps_its_name(mine):
    from embeddyn.mechatronics.gui import emulationmods
    from embeddyn.mechatronics.gui.document import graph_from_raw, raw_from_graph
    from embeddyn.mechatronics.gui.parts import emulation_parts, instantiate_part
    made = emulationmods.save({"doc": doc(mine)})
    assert Path(made["saved"]) == mine / "emulations" / "ctrl.emulation.yaml" and made["emulations"][0]["signals"] == 6
    part = next(p for p in emulation_parts() if p["id"] == "emulation_ctrl")
    assert part["category"] == "Controllers" and part["emulation"] == "ctrl"
    result = instantiate_part("emulation_ctrl", "ctl", mine)
    node = result["node"]
    sides = {p["name"]: p["direction"] for p in node["ports"]}
    assert sides["ctl.led"] == "out" and sides["ctl.button"] == "in" and sides["ctl.setpoint"] == "in" and sides["uart:console"] == "out"
    assert result["signals"]["ctl.speed"] == {"domain": "firmware", "unit": "rpm", "initial": 0.0}
    graph = {"name": "p", "root": str(mine), "step_seconds": 0.001, "duration_seconds": 1.0, "signals": result["signals"], "nodes": [node], "wires": []}
    again = graph_from_raw(raw_from_graph(graph), mine)
    assert next(n for n in again["nodes"] if n["id"] == "ctl")["part"] == "emulation_ctrl"      # read back: still the assigner's
    edited = doc(mine)
    edited["signals"] = edited["signals"][:1]
    emulationmods.save({"doc": edited})
    fresh = emulationmods.node({"id": "ctrl", "node": "ctl", "root": str(mine)})
    assert [p["name"] for p in fresh["ports"]] == ["ctl.led", "uart:console"]
    emulationmods.delete({"id": "ctrl"})
    assert emulations.path_of("ctrl") is None


def test_encoder_and_hall_pins(mine):
    d = emulations.normal(doc(mine, signals=[
        {"name": "enc", "what": "encoder_in", "pin": "PA0, PA1, PA2", "index_every": 2000},
        {"name": "hall", "what": "hall_in", "pin": "PB6, PB7, PB8"}]))
    assert [f for f in emulations.check(d) if f["level"] == "error"] == []
    by = {b["signal"]: b for b in emulations.bindings(d, "m")}
    assert by["m.enc"]["property"] == "quadrature" and by["m.enc"]["mode"] == "quadrature" and by["m.enc"]["index_every"] == 2000
    assert by["m.enc"]["pins"] == [["sysbus.gpioPortA", 0], ["sysbus.gpioPortA", 1], ["sysbus.gpioPortA", 2]]
    assert by["m.hall"]["mode"] == "hall" and [p[1] for p in by["m.hall"]["pins"]] == [6, 7, 8]
    bad = emulations.normal(doc(mine, signals=[{"name": "e1", "what": "encoder_in", "pin": "PA0"},
                                               {"name": "e2", "what": "encoder_in", "pin": "PA0, PA1, PA2"},
                                               {"name": "h", "what": "hall_in", "pin": "PB6, PB7"},
                                               {"name": "e3", "what": "encoder_in", "pin": "PA0, PZ9"}]))
    said = " | ".join(f["message"] for f in emulations.check(bad) if f["level"] == "error")
    assert "2 or 3 (A, B and an index Z)" in said and "index every" in said and "3 (U, V, W)" in said and "PZ9" in said


def test_a_copy_saved_elsewhere_still_finds_its_platform_and_firmware(mine):
    """The shipped emulation names its files relative to itself: a copy in one's own folder must keep reaching them."""
    from embeddyn.mechatronics.gui.parts import instantiate_part

    there = mine / "project"
    (there / "emulations").mkdir(parents=True)
    (there / "chip.repl").write_text('gpioPortA: GPIOPort.STM32_GPIOPort @ sysbus <0x48000000, +0x400>\n')
    elf(there / "fw.elf", [("speed", 0x20000010, 4, 1)])
    made = {"id": "copy", "name": "Copy", "platform": "../chip.repl", "firmware": "../fw.elf",
            "signals": [{"name": "led", "what": "digital_out", "pin": "PA5"}], "_folder": str(there / "emulations")}
    path = emulations.save(made)
    again = emulations.read(path)
    assert again["platform"] == str((there / "chip.repl").resolve())
    assert again["firmware"] == str((there / "fw.elf").resolve())
    assert not next(r for r in emulations.listing() if r["id"] == "copy")["error"]
    assert instantiate_part("emulation_copy", "ctl", mine)["node"]["spec"]["options"]["backend"] == "renode"

    (there / "chip.repl").unlink()                         # placing it now says what is wrong, by name
    with pytest.raises(LookupError, match="Copy cannot be used yet: .*chip.repl"):
        instantiate_part("emulation_copy", "ctl", mine)
    with pytest.raises(LookupError, match="no part 'nothing'"):
        instantiate_part("nothing", "x", mine)


@pytest.mark.skipif(not (devboards.EXAMPLES / "firmware/rc-servo-l476.elf").is_file(), reason="build it: make -C examples/mechatronics/firmware/rc-servo-l476")
def test_a_copy_of_the_shipped_emulation_can_be_placed(mine):
    shipped = emulations.path_of("rc_servo_l476")
    copy = {**emulations.read(shipped), "id": "servo_copy", "_folder": str(shipped.parent)}
    assert Path(emulations.read(emulations.save(copy))["platform"]).is_file()
    # one saved before that was fixed: the path as it was beside the original
    old = emulations.emulations_dir() / "old_copy.emulation.yaml"
    old.write_text(shipped.read_text(encoding="utf-8").replace("id: rc_servo_l476", "id: old_copy"), encoding="utf-8")
    doc = emulations.read(old)
    assert emulations.file_of(doc, doc["platform"]).is_file()


def test_an_input_says_what_it_has_until_it_is_wired(mine):
    doc = emulations.normal({"id": "x", "name": "x", "platform": "p.resc", "signals": [{"name": "gain", "what": "variable_in", "address": 0x20000000, "initial": "1.5"}]})
    assert doc["signals"][0]["initial"] == 1.5 and "initial: 1.5" in emulations.dump(doc)


def test_two_emulations_of_one_name_do_not_share_their_start_script(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    docs = [emulations.normal({"id": "same", "name": "Same", "platform": "cpus/stm32f4", "monitor": [f"cpu PerformanceInMips {k}"]}) for k in (10, 20)]
    first, second = (emulations.script_path(d) for d in docs)
    assert first != second and "PerformanceInMips 10" in first.read_text() and "PerformanceInMips 20" in second.read_text()
    assert emulations.script_path(docs[0]) == first
