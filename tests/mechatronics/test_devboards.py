"""Dev boards: the registry, the generated Renode scripts, the Lab parts and (with Renode) a board's demo."""
from __future__ import annotations

import os

import pytest

from embeddyn.mechatronics import devboards
from embeddyn.mechatronics.devboards import BOARDS, FEED_BASE, bindings, extras_text, script_text
from embeddyn.mechatronics.gui.parts import instantiate_part, part_library


def test_scripts_are_generated_from_the_registry():
    for b in BOARDS:
        assert b.script.read_text(encoding="utf-8") == script_text(b), \
            f"{b.script.name} is stale: run python -m embeddyn.mechatronics.devboards scripts"
        if b.extras:
            assert b.extras.read_text(encoding="utf-8") == extras_text(b), \
                f"{b.extras.name} is stale: run python -m embeddyn.mechatronics.devboards scripts"


def test_demo_firmware_is_built():
    for b in BOARDS:
        if b.demo:
            assert b.firmware is not None and b.firmware.is_file(), \
                f"missing {b.firmware}: make -C examples/mechatronics/firmware/devboards"


def test_board_files_and_pins_exist_in_the_renode_tree():
    exe = devboards.renode_executable()
    if exe is None:
        pytest.skip("Renode not installed (RENODE_BIN)")
    root = devboards.renode_root(exe)
    for b in BOARDS:
        repl = root / "platforms" / "boards" / f"{b.platform}.repl"
        if not repl.exists():
            pytest.skip(f"this Renode has no {repl.name}")
        platform, pending, seen = "", [repl], set()
        while pending:                                 # follow `using` chains (board -> cpu -> base cpu)
            path = pending.pop()
            if path in seen or not path.exists():
                continue
            seen.add(path)
            text = path.read_text(encoding="utf-8")
            platform += "\n" + text
            pending += [root / line.split('"')[1] for line in text.splitlines() if line.startswith("using") and '"' in line]
        for name in {b.console, *(led.gpio for led in b.leds), *(button.gpio for button in b.buttons)}:
            assert f"\n{name}:" in "\n" + platform, f"{b.id}: no peripheral {name!r} in {repl.name} or the files it uses"


def test_every_board_is_a_lab_part_with_its_companions(tmp_path):
    parts = {p["id"]: p for p in part_library()}
    assert {b.part_id for b in BOARDS} <= set(parts)
    for b in BOARDS:
        assert parts[b.part_id]["category"] == "Dev boards"
        result = instantiate_part(b.part_id, "brd", tmp_path, {})
        node, signals, companions = result["node"], result["signals"], result["companions"]
        ports = {p["signal"]: p for p in node["ports"]}
        for led in b.leds:
            assert ports[f"brd.{led.name}"]["direction"] == "out" and ports[f"brd.{led.name}"]["display"]
        for button in b.buttons:
            assert ports[f"brd.{button.name}"]["direction"] == "in"
        assert ports["brd.console"]["kind"] == "event"
        assert set(signals) == set(ports)
        kinds = [c["part"] for c in companions]
        design = devboards.fpga_design(b) if b.fpga else None       # an FPGA's pins come as LEDs and switches too
        assert kinds.count("led") == len(b.leds) + (len(design.outputs) if design else 0)
        assert kinds.count("switch") == len(b.buttons) + bool(b.reset) + bool(b.debug_out) + (len(design.inputs) if design else 0)
        assert kinds.count("board_panel") == bool(b.panel)
        assert kinds.count("slider") == len(b.feeds) and kinds.count("display") == len(b.displays)
        assert kinds.count("serial_monitor") == 1
        for c in companions:                              # every companion is wired to the board's signals
            assert all(port["signal"] in signals for port in c["ports"])
        options = node["spec"]["options"]
        assert options["backend"] == "renode" and options["script"].endswith(f"{b.id}.resc")
        assert bool(options["firmware"]) == b.demo


def test_active_low_parts_are_inverted():
    nucleo = devboards.board("nucleo_l476rg")
    by_signal = {item["signal"]: item for item in bindings(nucleo, "n")}
    assert by_signal["n.b1"]["invert"] is True and by_signal["n.b1"]["property"] == "gpio"
    assert by_signal["n.ld2"]["invert"] is False and by_signal["n.ld2"]["property"] == "gpio_state"


def test_sensor_feeds_are_float_inputs_on_the_property_feed():
    iks = devboards.board("nucleo_l476rg_iks01a2")
    feeds = [item for item in bindings(iks, "n") if item["property"] == "sysbus"]
    assert [f["address"] for f in feeds] == [FEED_BASE + 4 * k for k in range(len(iks.feeds))]
    assert all(f["float32"] and f["direction"] == "input" for f in feeds)
    assert "sysbus.i2c1.hts221.Temperature" in extras_text(iks)
    assert "x_nucleo_iks01a2.repl" in script_text(iks)


def test_debug_session_waits_for_the_debugger():
    b = devboards.board("lp_mspm0c1104")
    monitor = devboards.debug_monitor(b, 3333)
    assert "machine StartGdbServer 3333" in monitor
    assert "include @" in monitor and str(b.script) in monitor
    assert "start" not in monitor.replace("StartGdbServer", "")      # emulation starts when gdb connects
    command = devboards.debug_command(b, 3333)
    assert command[1:4] == ["--disable-gui", "--console", "--plain"] and monitor in command


def test_debug_session_can_reset_and_reload_the_program():
    monitor = devboards.debug_monitor(devboards.board("raspberry_pi_pico"), 3333)
    assert ('macro reset "sysbus LoadELF @tools/rp2040/bootrom/rp2040_bootrom.elf; sysbus LoadELF $bin"; '
            in monitor)                                                         # the boot ROM comes back too
    # the INFO line VS Code's task waits for is not filtered by the board script's logLevel 3
    assert "logLevel 1; machine StartGdbServer 3333; logLevel 3" in monitor


def test_boards_without_an_elf_attach():
    b = devboards.board("ttgo_t_beam")                                          # a flash image
    assert devboards.debug_request(b) == {"request": "attach"} and "macro reset" not in devboards.debug_monitor(b)


def test_cortex_debug_configuration_launches_on_an_external_server(tmp_path):
    import json
    b = devboards.board("lp_mspm0c1104")
    config = devboards.cortex_debug_configuration(b, 3333, gdb="arm-none-eabi-gdb", svd="mcu.svd", root=tmp_path)
    assert config["type"] == "cortex-debug" and config["request"] == "launch"    # attach ignores runToEntryPoint
    assert config["runToEntryPoint"] == "main"
    assert config["overrideLaunchCommands"] == config["overrideResetCommands"] == list(devboards.GDB_RESET)
    assert config["servertype"] == "external" and config["gdbTarget"] == "localhost:3333"
    assert config["gdbPath"] == "arm-none-eabi-gdb" and config["svdFile"] == "mcu.svd"
    assert config["executable"].endswith("lp_mspm0c1104.elf")
    launch = tmp_path / ".vscode" / "launch.json"
    assert devboards.write_vscode_launch(launch, config) == "added"
    assert devboards.write_vscode_launch(launch, config) == "updated"      # replaces by name, never duplicates
    data = json.loads(launch.read_text(encoding="utf-8"))
    assert data["version"] == "0.2.0" and len(data["configurations"]) == 1
    data["configurations"].append({"name": "unrelated", "type": "cppdbg", "request": "launch"})
    launch.write_text(json.dumps(data), encoding="utf-8")
    devboards.write_vscode_launch(launch, config)
    names = [c["name"] for c in json.loads(launch.read_text(encoding="utf-8"))["configurations"]]
    assert names == [config["name"], "unrelated"]


@pytest.mark.skipif(not devboards.renode_executable(), reason="Renode not installed (RENODE_BIN)")
def test_a_demo_boots_in_renode():
    if os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("EMBEDDYN_SKIP_RENODE")
    result = devboards.check(devboards.board("frdm_kl05z"), seconds=1.0)
    assert result["ok"], result
    assert any("blink" in line for line in result["console"])


def test_board_panels_show_every_control_inside_the_board():
    for b in BOARDS:
        if not b.panel:
            continue
        panel, shapes = b.panel, b.panel["shapes"]
        pressed = {s["signal"] for s in shapes if s["type"] == "button"}
        assert pressed == {button.name for button in b.buttons} | ({"reset"} if b.reset else set())
        assert {s["signal"] for s in shapes if s["type"] == "display"} == {d.name for d in b.displays}
        assert {s["signal"] for s in shapes if s["type"] == "led" and "signal" in s} \
            == {led.name for led in b.leds} | ({"debug_out"} if b.debug_out else set())
        for s in shapes:
            if "x" in s:
                assert 0 <= s["x"] <= panel["width"] and 0 <= s["y"] <= panel["height"], s


def test_ek_lm3s2965_buttons_are_the_revision_c_pins_and_places():
    b = devboards.board("ek_lm3s2965")
    assert {x.name: (x.gpio, x.pin) for x in b.buttons} == {
        "up": ("gpioPortF", 4), "down": ("gpioPortF", 5), "left": ("gpioPortF", 6), "right": ("gpioPortF", 7),
        "select": ("gpioPortG", 4)}
    at = {s["signal"]: (s["x"], s["y"]) for s in b.panel["shapes"] if s["type"] in {"button", "display"}}
    assert at["up"][1] < at["left"][1] < at["down"][1] and at["left"][0] < at["right"][0] < at["oled"][0]
    assert at["select"][0] > at["oled"][0] + 28.5 and at["reset"][1] < at["select"][1]


def test_flash_dump_becomes_a_loadable_elf(tmp_path):
    import struct
    from embeddyn.mechatronics import flashdump
    code = struct.pack("<II", 0x20000424, 0x11) + b"\x01\x02\x03\x04" * 4 + b"\xfe\xe7"
    elf = flashdump.wrap(code.ljust(0x40000, b"\xff"))
    assert elf[:6] == b"\x7fELF\x01\x01" and struct.unpack_from("<I", elf, 24)[0] == 0x11
    kind, offset, vaddr, paddr, filesz, memsz, _, _ = struct.unpack_from("<8I", elf, 52)
    assert (kind, vaddr, paddr, filesz) == (1, 0, 0, memsz) and filesz % 4 == 0 and filesz < 64
    assert elf[offset:offset + len(code)] == code
    with pytest.raises(ValueError):
        flashdump.wrap(b"\xff" * 1024)
    with pytest.raises(ValueError):
        flashdump.wrap(b"\0" * 1024)


def test_ek_lm3s2965_brings_its_speaker_can_bus_and_debug_out():
    node, signals, companions = "kit", {}, []
    b = devboards.board("ek_lm3s2965")
    spec = {"options": {}}
    signals, companions = devboards.instantiate(b, node, spec)
    options = spec["options"]
    assert options["speakers"][0]["source"] == "sysbus.pwm 1" and options["can"]["subscribe"] == "can"
    assert "kit.speaker" in signals and [c for c in companions if c["part"] == "speaker"]
    assert not next(c for c in companions if c["id"] == "kit_debug_out")["settings"]["momentary"]
    assert b.displays[0].tint == 0xFFFFFF                      # the RiT panel is white on black


@pytest.mark.skipif(not devboards.renode_executable(), reason="Renode not installed (RENODE_BIN)")
def test_the_kit_s_two_boards_talk_over_can_and_a_held_reset_stops_the_main_board():
    if os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("EMBEDDYN_SKIP_RENODE")
    from embeddyn.mechatronics.factory import build_adapters
    from embeddyn.mechatronics.model import MechatronicProject
    from embeddyn.mechatronics.orchestrator import CoSimulationOrchestrator
    project = MechatronicProject.load(devboards.EXAMPLES / "ek-lm3s2965.yaml")
    project.duration_seconds = 1.0
    project.instances["lm3s2965"].options["firmware"] = str(devboards.board("ek_lm3s2965").firmware)
    orchestrator = CoSimulationOrchestrator(project, build_adapters(project))
    frames, lines = [], []
    for row in orchestrator.iterate():
        now = orchestrator.current_time
        orchestrator.forced["lm3s2110.up"] = float(0.2 <= now < 0.4)
        orchestrator.forced["lm3s2965.debug_out"] = float(0.5 <= now < 0.8)
        if abs(now - 0.3) < 1e-6:                              # what the game sends for a shot
            orchestrator.inject("can", {"id": 0x12, "data": "01", "src": "test"})
        frames += [e["payload"]["data"] for e in row.get("__events__", []) if e["topic"] == "can" and e["payload"]["src"] == "lm3s2110"]
        lines += [now for e in row.get("__events__", []) if e["topic"] == "lm3s2965.console"]
        lit = row["lm3s2110.status"]
    assert frames == ["1000", "1100"] and lit == 1.0
    assert not [t for t in lines if 0.55 < t < 0.8] and [t for t in lines if t >= 0.8]


@pytest.mark.skipif(not devboards.renode_executable(), reason="Renode not installed (RENODE_BIN)")
def test_ek_lm3s2965_demo_boots_with_the_wait_loop_bit_band():
    if os.environ.get("EMBEDDYN_SKIP_RENODE"):
        pytest.skip("EMBEDDYN_SKIP_RENODE")
    b = devboards.board("ek_lm3s2965")
    root = devboards.renode_root(devboards.renode_executable())
    if not (root / "platforms" / "boards" / f"{b.platform}.repl").exists():
        pytest.skip("this Renode has no EK-LM3S2965")
    result = devboards.check(b, seconds=2.0)
    assert result["ok"], result
