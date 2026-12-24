"""A placed firmware part as a form (gui/nodeform.py): shown in the chip's words, written back in Renode's."""
import copy
from pathlib import Path

import pytest

from embeddyn.mechatronics.boardkit import chips, emulations
from embeddyn.mechatronics.gui import nodeform
from embeddyn.mechatronics.gui.document import instance_ports
from embeddyn.mechatronics.gui.parts import instantiate_part, part_library

pytestmark = pytest.mark.skipif(chips.platforms_root() is None, reason="no Renode: its platform files describe the chips")
ROOT = Path(__file__).resolve().parents[2]


def placed(part="devboard_nucleo_l476rg", node="n1"):
    return {"spec": instantiate_part(part, node, ROOT, {})["node"]["spec"], "root": str(ROOT), "node": node}


def rows_of(body):
    return [{**r, "key": k} for k, r in enumerate(nodeform.look(body)["rows"])]


RENODE = [p["id"] for p in part_library() if p["kind"] == "instance" and (p["template"].get("options") or {}).get("backend") == "renode"]


@pytest.mark.parametrize("part", RENODE)
def test_a_form_that_is_not_changed_changes_nothing(part):
    body = placed(part)
    seen = nodeform.look(body)
    consoles = [{"key": k, "name": u["name"], "peripheral": u["peripheral"]} for k, u in enumerate(body["spec"]["options"].get("uarts") or [])]
    assert nodeform.apply({**body, "rows": rows_of(body), "consoles": consoles})["options"] == body["spec"]["options"]
    assert not [f for f in seen["findings"] if f["level"] == "error" and "script" not in f["message"].lower()]


def test_every_pin_shown_is_read_back_as_the_same_pin():
    for part in RENODE:
        body = placed(part)
        for row, was in zip(rows_of(body), body["spec"]["options"].get("inline_bindings") or []):
            if not row["what"]:
                continue
            changed = {**row, "label": "x", "place": row["place"] + " "}           # another text: the place is worked out again
            [entry] = [b for k, b in enumerate(nodeform.apply({**body, "rows": [changed if r is row else r for r in rows_of(body) if r["key"] != row["key"]] + [changed]})["options"]["inline_bindings"]) if b.get("label") == "x"]
            for key in ("object", "pin", "channel", "address", "width", "float32", "property", "direction"):
                assert entry.get(key) == was.get(key) or (key == "width" and was.get(key, 4) == entry.get(key)), (part, row, key)


def test_the_board_is_shown_in_the_words_on_it():
    seen = nodeform.look(placed())
    assert [(r["name"], r["what"], r["place"], r.get("invert", False)) for r in seen["rows"]] == [
        ("ld2", "digital_out", "PA5", False), ("b1", "digital_in", "PC13", True)]
    assert seen["firmware"]["exists"] and seen["firmware"]["own"] and seen["firmware"]["cpu"] == "Arm"
    assert "usart2" in seen["chip"]["uart"] and "gpioPortA" in seen["chip"]["gpio"]


def test_a_signal_is_moved_added_and_removed():
    body = placed()
    led, button = rows_of(body)
    new = {"key": None, "name": "pwm", "what": "pwm_duty", "place": "PB6"}
    options = nodeform.apply({**body, "rows": [{**led, "place": "PB3", "label": "My LED"}, new]})["options"]
    first, second = options["inline_bindings"]
    assert (first["signal"], first["object"], first["pin"], first["label"]) == ("n1.ld2", "sysbus.gpioPortB", 3, "My LED")
    assert (second["signal"], second["property"], second["direction"], second["object"], second["pin"]) == ("n1.pwm", "gpio_duty", "output", "sysbus.gpioPortB", 6)
    ports = instance_ports({**body["spec"], "options": options}, ROOT, {}, [])
    assert {p["name"] for p in ports} == {"n1.ld2", "n1.pwm", "uart:console"}


def test_volts_on_an_analog_input_reach_renode_as_microvolts():
    body = placed()
    new = {"key": None, "name": "pot", "what": "analog_in", "place": "adc1 5", "scale": 2}
    entry = nodeform.apply({**body, "rows": [*rows_of(body), new]})["options"]["inline_bindings"][-1]
    assert entry["scale"] == 2e6 and entry["channel"] == 5 and entry["unit"] == "V"
    body["spec"]["options"]["inline_bindings"].append(entry)
    assert rows_of(body)[-1]["scale"] == 2


@pytest.mark.parametrize("change, message", [
    ({"place": "PZ99"}, "no pin"), ({"place": ""}, "which pin"), ({"what": "digital_in"}, "keeps its direction"), ({"scale": "abc"}, "not a number")])
def test_what_cannot_be_is_refused_with_the_signal_named(change, message):
    body = placed()
    led, button = rows_of(body)
    with pytest.raises(ValueError, match=f"LD2.*{message}"):
        nodeform.apply({**body, "rows": [{**led, **change}, button]})


def test_a_name_is_given_once():
    body = placed()
    with pytest.raises(ValueError, match="already"):
        nodeform.apply({**body, "rows": [*rows_of(body), {"key": None, "name": "ld2", "what": "digital_out", "place": "PA6"}]})


def test_a_variable_follows_by_name_into_another_program(monkeypatch, tmp_path):
    body = placed()
    old, new = Path(nodeform.look(body)["firmware"]["path"]), tmp_path / "new.elf"
    new.write_bytes(old.read_bytes())
    tables = {str(old): [{"name": "speed", "address": 0x20000010, "size": 8}, {"name": "gone", "address": 0x20000020, "size": 4}],
              str(new): [{"name": "speed", "address": 0x20000100, "size": 8}]}
    monkeypatch.setattr(emulations, "symbols", lambda path: tables.get(str(path), []))
    more = [{"key": None, "name": n, "what": "variable_out", "place": p, "format": "float32"}
            for n, p in (("v", "speed+4"), ("g", "gone"), ("reg", "0x40000000"))]
    body["spec"]["options"] = nodeform.apply({**body, "rows": [*rows_of(body), *more]})["options"]
    assert [r["place"] for r in rows_of(body)[2:]] == ["speed+4", "gone", "0x40000000"]
    result = nodeform.firmware({**body, "firmware": str(new)})
    assert (result["moved"], result["lost"]) == (["v"], ["g"])
    assert [b["address"] for b in result["options"]["inline_bindings"][2:]] == [0x20000104, 0x20000020, 0x40000000]


def test_a_program_for_another_processor_and_one_that_is_not_there(tmp_path):
    body = placed()
    data = bytearray(Path(nodeform.look(body)["firmware"]["path"]).read_bytes())
    data[18:20] = (243).to_bytes(2, "little")
    (tmp_path / "riscv.elf").write_bytes(data)
    body["spec"]["options"]["firmware"] = str(tmp_path / "riscv.elf")
    assert any("RISC-V" in f["message"] for f in nodeform.look(body)["findings"])
    body["spec"]["options"]["firmware"] = "nowhere.elf"
    assert any("No such file" in f["message"] for f in nodeform.look(body)["findings"])


def test_signals_from_a_file_are_taken_into_the_part():
    body = placed("stm32l476_servo_fw")
    before = instance_ports(body["spec"], ROOT, {}, [])
    assert nodeform.look(body)["file"]["rows"]
    kept = copy.deepcopy(body["spec"])
    options = nodeform.detach(body)["options"]
    assert body["spec"] == kept and "bindings" not in options and options["machine"]
    after = instance_ports({**body["spec"], "options": options}, ROOT, {}, [])
    assert [(p["name"], p["direction"], p["signal"]) for p in after] == [(p["name"], p["direction"], p["signal"]) for p in before]
    from embeddyn.mechatronics.adapters.renode import load_renode_bindings
    plain = {k: v for k, v in body["spec"]["options"].items()}
    assert load_renode_bindings(None, options["machine"], options["inline_bindings"]) == load_renode_bindings(nodeform._file(ROOT, plain["bindings"]), plain.get("machine"))


def test_the_demo_put_back_is_written_as_it_was():
    body = placed()
    demo, was = nodeform.look(body)["firmware"]["path"], body["spec"]["options"]["firmware"]
    body["spec"]["options"]["firmware"] = "else.elf"
    assert nodeform.firmware({**body, "firmware": demo})["options"]["firmware"] == was


def test_a_board_without_a_program_says_so_and_names_no_file(tmp_path):
    body = placed()
    script = tmp_path / "own.resc"
    script.write_text('mach create "own"\nmachine LoadPlatformDescription @platforms/boards/st/nucleo_l476rg.repl\n$bin?=""\n')
    body["spec"]["options"].update(script=str(script), firmware="")
    seen = nodeform.look(body)
    assert seen["firmware"]["path"] == "" and not seen["findings"] and seen["chip"]["uart"]


def test_the_pin_map_has_every_pin_a_signal_is_on():
    for part in RENODE:
        seen = nodeform.look(placed(part))
        if not seen["chip"]:
            continue
        cells = {(p["block"], p["first"] + k): name for p in seen["chip"]["ports"] for k, name in enumerate(p["pins"])}
        for row in seen["rows"] + (seen["file"] or {}).get("rows", []):
            for block, pin in row.get("pins") or []:
                if block in seen["chip"]["gpio"]:
                    assert cells[block, pin] in row["place"], (part, row["place"])
    ports = nodeform.look(placed())["chip"]["ports"]
    assert [(p["title"], len(p["pins"])) for p in ports][:2] == [("PA", 16), ("PB", 16)] and ports[0]["pins"][5] == "PA5"


def test_a_hundred_signals_are_read_and_written_quickly():
    import time
    body = placed()
    new = [{"key": None, "name": f"s{port}{k}", "what": "digital_in" if k % 3 == 0 else "digital_out", "place": f"P{port}{k}"} for port in "BDEFG" for k in range(16)]
    new += [{"key": None, "name": f"v{k}", "what": "variable_out", "place": f"0x{0x20000000 + 4 * k:X}"} for k in range(40)]
    start = time.monotonic()
    body["spec"]["options"] = nodeform.apply({**body, "rows": [*rows_of(body), *new]})["options"]
    assert len(rows_of(body)) == 122 and time.monotonic() - start < 3
    assert nodeform.apply({**body, "rows": rows_of(body)})["options"] == body["spec"]["options"]
