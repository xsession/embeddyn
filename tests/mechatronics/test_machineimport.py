"""A machine from its CAD (gui/machinecad.py, machinefirmware.py, machineimport.py). The machine here is made up: a printer whose bed goes
to and fro under a bridge, which neither of the Lab's own two machines does, drawn as CAD programs do it, with z upwards."""
import json
import re
import math
import os
import shutil
import struct
import time

import numpy as np
import pytest

from embeddyn.mechatronics.boardkit import chips, emulations
from embeddyn.mechatronics.devboards import EXAMPLES, renode_executable
from embeddyn.mechatronics.gui import machinecad, machinefirmware, machineimport, openmachines, partkinds, systemparts


def needs(*firmware):
    """What the machine's programs need: built, and Renode's platform files that describe their chips."""
    there = chips.platforms_root() is not None and all((EXAMPLES / name).is_file() for name in firmware)
    return pytest.mark.skipif(not there, reason=f"no Renode, or not built: {', '.join(firmware)}")


CONFIG = """
[printer]
kinematics: cartesian
max_velocity: 200
max_accel: 1500
max_z_accel: 100
[stepper_x]
rotation_distance: 40
microsteps: 16
position_endstop: 0
position_max: 180
homing_speed: 50
[stepper_y]
rotation_distance: 40
microsteps: 16
position_endstop: 0
position_max: 170
homing_speed: 50
[stepper_z]
rotation_distance: 8
microsteps: 16
position_endstop: 0
position_max: 150
[extruder]
rotation_distance: 33.5
nozzle_diameter: 0.6
filament_diameter: 1.75
[heater_bed]
max_temp: 110
"""


@pytest.fixture(autouse=True)
def own_folders(monkeypatch, tmp_path):
    for name, folder in (("MACHINES", "machines"), ("PARTS", "parts"), ("EMULATIONS", "emulations"), ("CACHE", "cache")):
        monkeypatch.setenv(f"EMBEDDYN_{name}_DIR", str(tmp_path / folder))
        (tmp_path / folder).mkdir()
    machineimport._OPEN.clear()


def box(name, low, high):
    low, high = np.array(low, float), np.array(high, float)
    points = np.array([[(low, high)[i][0], (low, high)[j][1], (low, high)[k][2]] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    sides = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    return f"/slinger/{name}", points, np.array([t for a, b, c, d in sides for t in ((a, b, c), (a, c, d))]), (0.5, 0.5, 0.5, 1.0)


def slinger():
    return [
        *(box(f"Frame/Foot {n}", (x, y, -10), (x + 20, y + 20, 0)) for n, (x, y) in enumerate(((-180, -200), (160, -200), (-180, 180), (160, 180)))),
        *(box(f"Frame/Extrusion 2020 side {n}", (x, -200, 0), (x + 20, 200, 20)) for n, x in enumerate((-180, 160))),
        *(box(f"Frame/Extrusion 2020 cross {n}", (-160, y, 0), (160, y + 20, 20)) for n, y in enumerate((-180, 160))),
        *(box(f"Frame/Extrusion 2020 upright {n}", (x, 40, 20), (x + 20, 60, 400)) for n, x in enumerate((-180, 160))),
        box("Frame/Extrusion 2020 top", (-180, 40, 400), (180, 60, 420)),
        box("Frame/Electronics/SKR Mini mainboard", (-159, 80, 0), (-60, 150, 4)), box("Frame/Electronics/Board tray", (-160, 70, -4), (-50, 161, 0)),
        box("Frame/Y drive/NEMA17 stepper", (-20, 180, 20), (22, 222, 60)), box("Frame/Z drive/NEMA17 stepper", (180, 40, 0), (222, 82, 40)), box("Frame/X endstop", (-180, 30, 380), (-165, 40, 390)),
        *(box(f"Y axis/MGN12 rail {n}", (x, -180, 20), (x + 12, 180, 28)) for n, x in enumerate((-66, 54))),
        *(box(f"Y axis/MGN12H carriage {n}", (x, -20, 28), (x + 24, 25, 38)) for n, x in enumerate((-72, 48))),
        box("Y axis/Build plate MIC6", (-110, -110, 38), (110, 110, 44)), box("Y axis/Silicone bed heater", (-40, -100, 36), (40, -30, 38)),
        *(box(f"Z axis/MGN12 rail {n}", (x, 32, 60), (x + 12, 40, 380)) for n, x in enumerate((-176, 164))),
        *(box(f"Z axis/MGN12H carriage {n}", (x, 22, 190), (x + 24, 32, 235)) for n, x in enumerate((-182, 158))),
        box("X axis/Extrusion 2020 bridge", (-185, 2, 202), (185, 22, 222)), box("X axis/NEMA17 stepper", (-227, 0, 195), (-185, 40, 235)),
        box("X axis/MGN12 rail", (-150, -6, 206), (150, 2, 218)), box("X axis/MGN12H carriage", (-22, -16, 200), (22, -6, 224)),
        box("Head/Head plate", (-25, -20, 150), (25, -16, 230)), box("Head/E3D V6 hotend", (-10, -45, 120), (10, -20, 160)), box("Head/Nozzle 0.6", (-3, -35, 112), (3, -29, 120)), box("Head/Part cooling fan 4010", (12, -45, 150), (24, -20, 190)),
    ]


def with_boards():
    """The same machine with two more boards that take a program: a panel with an STM32, and a card with an FPGA."""
    return [*slinger(), box("Panel/Panel PCB/Substrate", (-60, -224, 0), (0, -200, 40)), box("Panel/Panel PCB/STM32F405RGT6", (-40, -226, 10), (-28, -224, 22)),
            box("Encoder card/Encoder PCB/Substrate", (40, -224, 0), (120, -200, 40)), box("Encoder card/Encoder PCB/XC7A100T-2FGG484", (60, -226, 10), (83, -224, 33)),
            box("Frame/Raspberry Pi 4", (20, 80, 0), (105, 136, 17))]


def glb(path, bodies):
    """The bodies as a CAD program writes them: a node for each, below those of its assemblies; metres."""
    blob, views, accessors, meshes, nodes, by = b"", [], [], [], [], {}

    def node(name):
        if name not in by:
            by[name] = len(nodes)
            nodes.append({"name": name.rsplit("/", 1)[1]})
            above = name.rsplit("/", 1)[0]
            if above:
                k = by[name]
                nodes[node(above)].setdefault("children", []).append(k)
        return by[name]
    for name, points, triangles, _color in bodies:
        for data, kind, what, more in ((points.astype("<f4") / 1000, 5126, "VEC3", {"min": (points / 1000).min(0).tolist(), "max": (points / 1000).max(0).tolist()}), (triangles.astype("<u4"), 5125, "SCALAR", {})):
            views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": data.nbytes})
            accessors.append({"bufferView": len(views) - 1, "componentType": kind, "count": len(data) if what == "VEC3" else data.size, "type": what, **more})
            blob += data.tobytes()
        meshes.append({"primitives": [{"attributes": {"POSITION": len(accessors) - 2}, "indices": len(accessors) - 1}]})
        nodes[node(name)]["mesh"] = len(meshes) - 1
    head = json.dumps({"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [by["/slinger"]]}], "nodes": nodes, "meshes": meshes, "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": accessors}).encode()
    head += b" " * (-len(head) % 4)
    path.write_bytes(b"glTF" + struct.pack("<II", 2, 28 + len(head) + len(blob)) + struct.pack("<I", len(head)) + b"JSON" + head + struct.pack("<I", len(blob)) + b"BIN\0" + blob)


def links(draft):
    return {q["name"]: q for q in draft["links"]}


def test_what_moves_is_found_from_rails_and_carriages():
    bodies = slinger()
    draft = machinecad.understood(bodies)
    found = links(draft)
    assert {n: (q["parent"], q["joint"], q["axis"]) for n, q in found.items() if q["joint"] != "fixed"} == {"bed": ("frame", "slide", "z"), "gantry": ("frame", "slide", "y"), "head": ("gantry", "slide", "x")}
    of = {b[0].split("/", 2)[2]: link for b, link in zip(bodies, draft["all"])}
    assert of["Y axis/Build plate MIC6"] == of["Y axis/MGN12H carriage 0"] == "bed" and of["Y axis/MGN12 rail 0"] == "frame"
    assert of["X axis/Extrusion 2020 bridge"] == of["X axis/NEMA17 stepper"] == of["X axis/MGN12 rail"] == "gantry"
    assert of["Head/Nozzle 0.6"] == of["Head/Part cooling fan 4010"] == of["X axis/MGN12H carriage"] == "head"
    assert np.allclose(np.array(draft["turn"]) @ [0, 0, 1], [0, 1, 0])          # up in the CAD is up here
    # the head stops where its carriage is at the end of the rail: 150 - 22 mm each way
    assert found["head"]["low"] == pytest.approx(-128, abs=3) and found["head"]["high"] == pytest.approx(128, abs=3)
    assert draft["tip"]["kind"] == "nozzle" and draft["tip"]["link"] == "head"
    assert {(q["kind"], q["link"]) for q in draft["devices"]} >= {("board", "frame"), ("motor", "gantry"), ("heater", "bed"), ("fan", "head"), ("switch", "frame")}


def test_what_a_person_says_counts():
    draft = machinecad.understood(slinger(), change={"links": {"/slinger/Head/Part cooling fan 4010": "", "/slinger/Y axis/Silicone bed heater": "frame"}, "joints": {"head": {"low": -50, "high": 60}}})
    of = dict(zip((b[0] for b in slinger()), draft["all"]))
    assert of["/slinger/Head/Part cooling fan 4010"] == "" and of["/slinger/Y axis/Silicone bed heater"] == "frame"
    assert (links(draft)["head"]["low"], links(draft)["head"]["high"]) == (-50, 60) and not any(q["kind"] == "fan" for q in draft["devices"])


def test_the_settings_of_a_firmware_are_read(tmp_path):
    (tmp_path / "steppers.cfg").write_text(CONFIG)
    (tmp_path / "printer.cfg").write_text("[include steppers.cfg]\n[stepper_x]\nposition_max: 175\n")
    got = machinefirmware.read(tmp_path / "printer.cfg")
    assert got["kind"] == "klipper" and got["axes"]["x"]["high"] == 175 and got["axes"]["y"]["high"] == 170 and got["extruder"]["nozzle"] == 0.6
    (tmp_path / "grbl.txt").write_text("$$\n$100=80.000 (x, step/mm)\n$101=80\n$110=6000\n$111=6000\n$120=500\n$121=500\n$130=300\n$131=180\n$32=1\nok\n")
    got = machinefirmware.read(tmp_path / "grbl.txt")
    assert got["kind"] == "grbl" and got["axes"]["x"]["high"] == 300 and got["laser"]
    (tmp_path / "notes.txt").write_text("nothing of the kind")
    with pytest.raises(ValueError):
        machinefirmware.read(tmp_path / "notes.txt")


def drafted(tmp_path, **given):
    (tmp_path / "printer.cfg").write_text(CONFIG)
    bodies = slinger()
    given = {"path": "slinger.glb", "name": "Slinger", "settings": str(tmp_path / "printer.cfg"), **given}
    return {"cad": "slinger.glb", "bodies": bodies, "given": given, "made": machineimport.drafted(bodies, given)}


def test_the_draft_is_a_machine_that_checks(tmp_path):
    pytest.importorskip("mujoco")
    made = drafted(tmp_path)["made"]
    checked = partkinds.check({**made["mechanism"], "id": "slinger_machine"})
    assert made["control"] == "klipper" and not checked["errors"]
    assert {a: (f["link"], f["high"], f["tool"]) for a, f in made["fitted"].items()} == {"x": ("head", 180, True), "y": ("bed", 170, False), "z": ("gantry", 150, True)}
    assert len(made["mechanism"]["leads"]) >= 6


@needs("firmware/klipper-f407.elf")
def test_the_tool_and_the_table_meet_at_zero(tmp_path):
    """A link stands on its parent: with every axis at 0 the tip is at the corner of the plate that is printed on, not somewhere above it."""
    made = drafted(tmp_path)["made"]
    by = {q["name"]: q for q in made["mechanism"]["links"]}
    stands = {f["link"]: f["zero"] for f in made["fitted"].values()}

    def place(name):
        q = by[name]
        at = np.array(q["at"], float) + (place(q["parent"]) if q.get("parent") else 0)
        if name in stands:
            at["xyz".index(q["axis"])] += stands[name]
        return at
    work = made["mechanism"]["works"][0]
    tip, corner = place(work["tool"]) + work["tip"], place(work["table"]) + work["at"]
    assert tip[1] == pytest.approx(corner[1], abs=0.05)
    assert corner[0] - 0.1 <= tip[0] <= corner[0] + work["wide"] + 0.1 and corner[2] - 0.1 <= tip[2] <= corner[2] + work["deep"] + 0.1
    top = place("bed")[1] + max(b["at"][1] + b["size"][1] / 2 for b in by["bed"]["parts"])
    assert tip[1] == pytest.approx(top, abs=1.5)                                 # and the zero of z is on the plate


def test_it_is_saved_as_a_system_of_the_library(tmp_path):
    pytest.importorskip("mujoco")
    work = drafted(tmp_path)
    done = machineimport.saved(work)
    home = openmachines.data_dir() / done["id"]
    assert {p.stem for p in home.glob("*.glb")} == {"frame", "bed", "gantry", "head"} and (home / "controller" / "printer.cfg").is_file()
    assert (emulations.emulations_dir() / f"{done['emulation']}.emulation.yaml").is_file()
    script = (home / "controller" / "controller.resc").read_text()
    assert "LoadPlatformDescription @/" in script                                # Renode takes a path of its own only behind an @
    placed = systemparts.place({"nodes": [], "wires": [], "signals": {}, "root": str(tmp_path)}, done["part"])
    assert {n["id"] for n in placed["graph"]["nodes"]} >= {"slinger_controller", "slinger_machine", "slinger_wiring"}
    # saved again, it replaces what it wrote, and leaves another's part that has such a name alone
    before = sorted(p.name for p in (tmp_path / "parts").iterdir())
    machineimport.saved(drafted(tmp_path))
    assert sorted(p.name for p in (tmp_path / "parts").iterdir()) == before


def test_the_work_goes_on_in_the_background_and_the_assistant_can_ask_for_it(tmp_path):
    pytest.importorskip("mujoco")
    from embeddyn.agents.workbench import Workbench
    (tmp_path / "machine").mkdir()
    glb(tmp_path / "machine" / "slinger.glb", slinger())
    (tmp_path / "machine" / "printer.cfg").write_text(CONFIG)
    bench = Workbench()
    got = bench.call("machine_import", {"path": str(tmp_path / "machine")})
    assert got["ok"] and "draft" in got["state"] and got["control"] == "klipper" and got["settings"].endswith("printer.cfg")
    assert [q["name"] for q in got["links"] if q.get("joint") == "slide"] and not list((tmp_path / "parts").iterdir())
    drawn = list(openmachines.data_dir().glob("draft_*"))
    assert len(drawn) == 1 and (drawn[0] / "head.glb").is_file()
    got = bench.call("machine_import", {"path": str(tmp_path / "machine"), "joints": {"head": {"low": -100, "high": 110}}, "save": True})
    assert got["ok"] and got["part"] == "made_machine" and next(q for q in got["links"] if q["name"] == "head")["low"] == -100
    assert not list(openmachines.data_dir().glob("draft_*"))                     # the draft's drawings are gone
    assert bench.call("project_new", {"path": str(tmp_path / "p.yaml")})["ok"]
    added = bench.call("part_add", {"part": got["part"], "name": "m"})
    assert added["ok"] and "machine_controller" in added["parts"]
    assert not bench.call("machine_import", {"path": str(tmp_path / "nowhere")})["ok"]


def folder_with_programs(tmp_path):
    """As a repository holds them: firmware/panel, gateware/encoder."""
    root = tmp_path / "robot"
    for part in ("firmware/panel", "gateware/encoder"):
        (root / part).mkdir(parents=True)
    shutil.copy(EXAMPLES / "firmware" / "serial-link-f405.elf", root / "firmware" / "panel" / "panel.elf")
    for file in (EXAMPLES / "fpga" / "soft_mcu" / "hdl").glob("*.v"):
        shutil.copy(file, root / "gateware" / "encoder")
    for file in (EXAMPLES / "fpga" / "soft_mcu").glob("**/*.hex"):
        shutil.copy(file, root / "gateware" / "encoder")
    glb(root / "slinger.glb", with_boards())
    return root


@needs("firmware/klipper-f407.elf", "firmware/serial-link-f405.elf")
def test_every_board_that_takes_a_program_is_found_with_its_program(tmp_path):
    root = folder_with_programs(tmp_path)
    bodies, seen = with_boards(), machineimport.look(root)
    assert sorted(p["kind"] for p in seen["programs"]) == ["fpga", "mcu"]
    (tmp_path / "printer.cfg").write_text(CONFIG)
    given = {"path": str(root), "name": "Slinger", "settings": str(tmp_path / "printer.cfg"), "found_programs": seen["programs"]}
    made = machineimport.drafted(bodies, given)
    boards = {q["id"]: q for q in made["boards"]}
    assert {k: (q["kind"], q["chip"], q["runs"]) for k, q in boards.items()} == {
        "skr_mini_mainboard": ("mcu", "STM32F103", "motion"), "panel_pcb": ("mcu", "STM32F405RGT6", "own"), "encoder_pcb": ("fpga", "XC7A100T", "own"), "raspberry_pi_4": ("computer", "", "nothing")}
    docs = {q["id"]: q["doc"] for q in made["programs"]}
    assert docs["panel_pcb"]["platform"] == "cpus/st/stm32f405" and docs["encoder_pcb"]["platform"] == ""
    assert [s["name"] for s in docs["encoder_pcb"]["signals"]] == ["led0", "led1", "led2", "led3"] and docs["encoder_pcb"]["uarts"]
    assert {q["name"] for q in made["system"]["members"]} >= {"controller", "panel_pcb", "encoder_pcb", "encoder_pcb_says"}
    # and what a person says goes before what was guessed
    said = {"programs": {"panel_pcb": {"runs": "nothing"}, "extra": {"chip": "STM32F405", "firmware": str(root / "firmware" / "panel" / "panel.elf"), "console": "usart2"}}, "wires": [["extra.usart1", "encoder_pcb.led0"]]}
    made = machineimport.drafted(bodies, {**given, **said})
    assert {q["id"] for q in made["programs"]} == {"extra", "encoder_pcb"} and {"a": "extra.usart1", "b": "encoder_pcb.led0"} in made["system"]["wires"]
    with pytest.raises(ValueError, match="only one board"):
        machineimport.drafted(bodies, {**given, "programs": {"panel_pcb": {"runs": "motion"}, "skr_mini_mainboard": {"runs": "motion"}}})


def test_missing_fpga_tools_are_told_before_the_run(tmp_path, monkeypatch):
    from embeddyn.mechatronics import fpga
    monkeypatch.setattr(fpga, "tools", lambda design: {"verilator": None, "g++": "/usr/bin/g++"})
    made = drafted(tmp_path, programs={"card": {"kind": "fpga", "design": str(EXAMPLES / "fpga" / "soft_mcu" / "artix7.json")}})["made"]
    assert [q["id"] for q in made["programs"]] == ["card"] and any("verilator is not installed" in n for n in made["notes"])


@needs("firmware/klipper-f407.elf", "firmware/serial-link-f405.elf")
def test_a_program_that_cannot_run_is_told_and_the_rest_goes_on(tmp_path):
    made = drafted(tmp_path, programs={"tool": {"chip": "ABC123", "firmware": str(EXAMPLES / "firmware" / "serial-link-f405.elf")}, "card": {"kind": "fpga", "design": str(tmp_path / "gone.v")}})["made"]
    assert made["control"] == "klipper" and not made["programs"]
    assert any("ABC123" in n for n in made["notes"]) and any("gone.v" in n for n in made["notes"])


@needs("firmware/klipper-f407.elf", "firmware/serial-link-f405.elf")
def test_an_fpga_beside_a_microcontroller_is_on_its_spi(tmp_path):
    programs = {"tool": {"chip": "STM32F405RG", "firmware": str(EXAMPLES / "firmware" / "serial-link-f405.elf"), "console": "usart2"},
                "card": {"kind": "fpga", "design": str(EXAMPLES / "fpga" / "spi_bridge" / "design.json"), "beside": "tool", "spi": "spi1", "wires": {"irq": "gpioPortB@0"}}}
    made = drafted(tmp_path, programs=programs)["made"]
    assert [q["id"] for q in made["programs"]] == ["tool"]
    doc = made["programs"][0]["doc"]
    assert doc["fpga"]["controller"] == "spi1" and {"card_led0", "card_btn0", "card_irq"} <= {s["name"] for s in doc["signals"]}
    text = emulations.script_text(emulations.normal(doc))
    assert "fpga: SPI.FpgaSpiBridge @ { spi1; sysbus 0xF0900000 } { mode: 0;" in text and "sysbus.spi1.fpga Load $fpga 12000000" in text and "-> gpioPortB@0" in text
    made = drafted(tmp_path, programs={**programs, "card": {**programs["card"], "spi": "spi9"}})["made"]
    assert any("on which SPI controller" in n for n in made["notes"])


@pytest.mark.skipif(renode_executable() is None or not (shutil.which("verilator") or os.environ.get("OSS_CAD_SUITE_ROOT")), reason="needs Renode and Verilator")
def test_three_controllers_run_one_machine(tmp_path):
    """Klipper moves the axes, the panel's STM32 runs its firmware and the card's FPGA its design, all in one run."""
    pytest.importorskip("mujoco")
    from embeddyn.agents.workbench import Workbench
    root = folder_with_programs(tmp_path)
    (root / "printer.cfg").write_text(CONFIG)
    bench = Workbench()
    got = bench.call("machine_import", {"path": str(root), "name": "Slinger", "save": True, "wait_seconds": 100})
    assert got["ok"], got
    panel = emulations.read(emulations.path_of("slinger_panel_pcb"))
    assert panel["uarts"][0]["peripheral"] == "usart2"          # it sends raw bytes on usart1 and text on usart2
    assert {q["id"]: q["runs"] for q in got["programmable"]} == {"skr_mini_mainboard": "motion", "panel_pcb": "own", "encoder_pcb": "own", "raspberry_pi_4": "nothing"}
    assert bench.call("project_new", {"path": str(tmp_path / "p.yaml"), "duration_seconds": 2, "step_seconds": 0.002})["ok"]
    added = bench.call("part_add", {"part": got["part"], "name": "m"})
    assert added["ok"], added
    seen = bench.call("run", {"signals": ["slinger_controller.ready", "slinger_encoder_pcb.led0"], "wait_seconds": 90})
    assert seen["ok"] and seen["status"] == "done", seen
    talks = {k: " ".join(v) for k, v in seen["text_output"].items()}
    assert any("panel_pcb" in k and v.strip() for k, v in talks.items()) and any("encoder_pcb" in k and v.strip() for k, v in talks.items()), talks
    assert "last 1" in str(seen["signals"]["slinger_controller.ready"])


TOOLHEAD = """
[mcu toolhead]
canbus_uuid: 0123456789ab
[extruder]
step_pin: toolhead:PD0
dir_pin: !toolhead:PD1
rotation_distance: 22.6789511
gear_ratio: 50:10
nozzle_diameter: 0.6
filament_diameter: 1.75
heater_pin: toolhead:PB13
sensor_pin: toolhead:PA3
max_temp: 280
[fan]
pin: toolhead: PA8
"""


def test_what_hangs_on_a_second_klipper_board_is_known(tmp_path):
    (tmp_path / "printer.cfg").write_text(CONFIG.split("[extruder]")[0] + TOOLHEAD)
    settings = machinefirmware.read(tmp_path / "printer.cfg")
    assert settings["places"] == {"feed": "toolhead", "hotend_heater": "toolhead", "hotend_level": "toolhead", "part_fan": "toolhead"}
    config = machinefirmware.klipper_config(settings, "x")
    assert "[mcu toolhead]\nserial: /tmp/klipper_host_mcu/toolhead" in config and "heater_pin: toolhead:PE8" in config and "heater_pin: PE9" in config
    files, doc = machineimport.controller_files("x", "x", settings, tmp_path)
    assert files["controller.resc"].index('line Open "toolhead"') < files["controller.resc"].index("klippy Start")
    assert {s["name"]: s.get("machine") for s in doc["signals"]}["feed"] == "board1" and emulations.normal(doc)["signals"][0].get("machine") is None


@pytest.mark.skipif(renode_executable() is None, reason="no Renode")
def test_klipper_drives_two_boards(tmp_path):
    """The heater and the extruder are on a tool head with a chip of its own."""
    pytest.importorskip("mujoco")
    from embeddyn.agents.workbench import Workbench
    (tmp_path / "robot").mkdir()
    glb(tmp_path / "robot" / "slinger.glb", slinger())
    (tmp_path / "robot" / "printer.cfg").write_text(CONFIG.split("[extruder]")[0] + TOOLHEAD)
    bench = Workbench()
    got = bench.call("machine_import", {"path": str(tmp_path / "robot"), "name": "Two", "save": True, "wait_seconds": 60})
    assert got["ok"], got
    assert bench.call("project_new", {"path": str(tmp_path / "p.yaml"), "duration_seconds": 26, "step_seconds": 0.002})["ok"]
    added = bench.call("part_add", {"part": got["part"], "name": "m"})
    assert added["ok"], added
    seen = bench.call("run", {"signals": ["two_controller.ready", "two_controller.hotend_heater", "two_controller.bed_heater", "two_controller.feed", "two_controller.a"], "wait_seconds": 400})
    assert seen["ok"] and seen["status"] == "done", seen
    said = {k.split()[0].split(".")[1]: v for k, v in seen["signals"].items()}
    assert "last 1," in said["ready"] and "stays" not in said["hotend_heater"] and "stays" not in said["a"], (said, seen["text_output"])


def router():
    """The same frame with a spindle in place of the hot end."""
    return [*(b for b in slinger() if not any(w in b[0] for w in ("Head/", "heater"))), box("Head/Head plate", (-25, -20, 150), (25, -16, 230)), box("Head/Spindle 500 W ER11", (-20, -60, 130), (20, -20, 230)), box("Head/Spindle collet", (-8, -48, 112), (8, -32, 130))]


def test_rails_that_move_are_told_from_carriages_that_move():
    """A z axis as many milling machines have it: its carriages stand on the plate of x, and its rails go up and down with the spindle."""
    bodies = [b for b in router() if not b[0].startswith("/slinger/Head")]
    bodies += [box("X axis/Z middle plate", (-24, -20, 196), (24, -16, 228)), *(box(f"Z slide/MGN9 cart {n}", (x, -26, 200), (x + 12, -20, 224)) for n, x in enumerate((-22, 10))),
               *(box(f"Z slide/MGN9 rail {n}", (x, -32, 130), (x + 6, -26, 270)) for n, x in enumerate((-19, 13))), box("Z slide/Z front plate", (-24, -36, 120), (24, -32, 275)),
               box("Z slide/Spindle 500 W ER11", (-20, -76, 130), (20, -36, 230)), box("Z slide/Spindle collet", (-8, -64, 112), (8, -48, 130))]
    draft = machinecad.understood(bodies)
    by = links(draft)
    lifted = next(q for q in by.values() if q.get("axis") == "y" and q["parent"] not in ("", "frame"))
    assert "which move" in lifted["why"] and by[lifted["parent"]]["axis"] == "x" and draft["tip"]["link"] == lifted["name"]
    assert lifted["guide_low"] == pytest.approx(-46, abs=1) and lifted["guide_high"] == pytest.approx(70, abs=1)       # the rail from 130 to 270, the cart from 200 to 224


GRBL = "$30=24000\n$32=0\n$100=80\n$101=80\n$102=400\n$110=6000\n$111=6000\n$112=2400\n$120=500\n$121=500\n$122=200\n$130=180\n$131=170\n$132=60\n"


@needs("milling/grblhal-f446.elf")
def test_a_mill_cuts_the_block_that_lies_on_its_table(tmp_path):
    (tmp_path / "grbl.txt").write_text(GRBL)
    made = machineimport.drafted(router(), {"path": "x.glb", "name": "Router", "settings": str(tmp_path / "grbl.txt")})
    assert made["control"] == "grbl" and machinefirmware.mills(made["settings"])
    work = made["mechanism"]["works"][0]
    assert work["kind"] == "mill" and work["thick"] == 12
    job = machinefirmware.milling_job(made["settings"])
    assert min(float(z) for z in re.findall(r"^G[01] Z(-?[\d.]+)", job, re.M)) == pytest.approx(-12.3) and "M3 S18000" in job
    ends = {(w["a"], w["b"]) for w in made["system"]["wires"]}
    assert ("wiring.z_free", "controller.z_free") in ends and ("wiring.spin", "machine.plate_spin") in ends


@pytest.mark.skipif(renode_executable() is None or not (EXAMPLES / "milling" / "grblhal-f446.elf").is_file(), reason="needs Renode and grblHAL")
def test_grblhal_mills_a_round_plate(tmp_path):
    pytest.importorskip("mujoco")
    from embeddyn.agents.workbench import Workbench
    (tmp_path / "robot").mkdir()
    glb(tmp_path / "robot" / "router.glb", router())
    (tmp_path / "robot" / "grbl.txt").write_text(GRBL.replace("$130=180", "$130=40").replace("$131=170", "$131=40").replace("$132=60", "$132=20"))      # a small block is milled sooner
    bench = Workbench()
    got = bench.call("machine_import", {"path": str(tmp_path / "robot"), "name": "Router", "save": True, "wait_seconds": 60})
    assert got["ok"], got
    assert bench.call("project_new", {"path": str(tmp_path / "p.yaml"), "duration_seconds": 28, "step_seconds": 0.002})["ok"]
    added = bench.call("part_add", {"part": got["part"], "name": "m"})
    assert added["ok"], added
    seen = bench.call("run", {"signals": ["router_machine.plate_removed", "router_machine.plate_crash", "router_machine.plate_load", "router_controller.errors", "router_controller.state", "router_controller.z"], "wait_seconds": 280})
    assert seen["ok"] and seen["status"] == "done", seen
    said = {k.split()[0].split(".")[1]: {w: float(v) for w, v in re.findall(r"(first|last|min|max|mean|at) (-?[\d.e+-]+)", str(v))} for k, v in seen["signals"].items()}
    assert said["errors"] == {"at": 0} and said["state"]["last"] == 2 and said["plate_crash"] == {"at": 0}, said
    # with a cutter of 3.2 mm: the pocket, 2 deep, four holes, and the ring that the cutter takes round the rim, 6 deep
    pocket, holes, ring = math.pi * (16 * 0.32 + 1.6) ** 2 * 2, 4 * math.pi * 1.6 ** 2 * 6, math.pi * (16 ** 2 - 12.8 ** 2) * 6
    assert said["plate_removed"]["last"] == pytest.approx(pocket + holes + ring, rel=0.03), said


@pytest.mark.skipif(renode_executable() is None, reason="no Renode")
def test_its_controller_homes_it(tmp_path):
    """The real firmware finds the end switches of a machine it has never seen, by the scales and the travel of its printer.cfg."""
    pytest.importorskip("mujoco")
    from embeddyn.agents.workbench import Workbench
    done = machineimport.saved(drafted(tmp_path))
    bench = Workbench()
    assert bench.call("project_new", {"path": str(tmp_path / "p.yaml"), "duration_seconds": 8, "step_seconds": 0.002})["ok"]
    bench.call("part_add", {"part": done["part"], "name": "m"})
    begun = time.monotonic()
    names = ["slinger_controller.ready", "slinger_wiring.place_x", "slinger_wiring.place_y"]
    got = bench.call("run", {"signals": names, "wait_seconds": 90})
    assert got["ok"] and got["status"] == "done", (got, time.monotonic() - begun)
    seen = bench.call("read_run", {"signals": names, "points": 200})["samples"]
    assert seen["slinger_controller.ready"][-1] == 1
    assert min(seen["slinger_wiring.place_x"]) < 1.5 and min(seen["slinger_wiring.place_y"]) < 1.5
