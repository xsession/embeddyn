"""The schematic against the pin configurator's plans (gui/pinlink.py): finding pins, writing plans, comparing."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from embeddyn.mechatronics import identity
from embeddyn.mechatronics.gui import pinlink


def io(number, name, port, num, *functions):
    return {"number": number, "name": name, "port": port, "gpio_num": num, "kind": "io", "alt_functions": [
        {"function_id": k, "name": f, "peripheral": p, "signal": s, "pincm": -1, "direction": "io"}
        for k, (f, p, s) in enumerate([(f"GPIO{port}{num}", f"gpio{port.lower()}", str(num)), *functions])]}


PINS = [io(1, "PA0", "A", 0, ("TIM2_CH1", "tim2", "ch1")), io(2, "PA2", "A", 2, ("USART2_TX", "usart2", "tx")),
        io(3, "PA3", "A", 3, ("USART2_RX", "usart2", "rx")), io(4, "PA5", "A", 5, ("TIM2_CH1", "tim2", "ch1")),
        io(5, "PB0", "B", 0), io(6, "PB1", "B", 1), {"number": 7, "name": "VDD", "kind": "power", "alt_functions": []}]


def graph(*bindings, uarts=(), **options):
    return {"name": "bench", "nodes": [{"id": "mcu", "label": "mcu", "spec": {"options": {
        "backend": "renode", "mcu": "STM32L476RG", "inline_bindings": list(bindings), "uarts": list(uarts), **options}}}]}


def gpio(name, block, pin, direction="output"):
    return {"signal": f"mcu.{name}", "object": f"sysbus.{block}", "property": "gpio_state" if direction == "output" else "gpio",
            "pin": pin, "direction": direction}


def entry(*args, **kwargs):
    return pinlink.nodes(graph(*args, **kwargs), Path("."))[0]


def states(rows):
    return {row["name"]: row["state"] for row in rows}


def test_a_plan_from_the_schematic_leaves_choices_to_the_user():
    mcu = entry(gpio("led", "gpioPortA", 5), gpio("relay", "gpioPortB", 0),
                {"signal": "mcu.servo", "object": "sysbus.timer2", "property": "gpio_pulse_width", "pin": 0, "direction": "output"},
                {"signal": "mcu.speed", "object": "sysbus", "property": "sysbus", "address": 0x20000000},       # no pin
                uarts=[{"name": "console", "peripheral": "sysbus.usart2", "signal": "mcu.console"}])
    plan, added = pinlink.merge(mcu, "chip", PINS, None)
    assert added == ["led", "relay", "console_tx", "console_rx"]
    assert plan["pin_states"]["4"]["af"]["name"] == "GPIOA5" and plan["pin_states"]["4"]["custom_name"] == "led"
    rows = pinlink.compare(mcu, PINS, plan)
    assert states(rows) == {"led": "ok", "relay": "ok", "servo": "choose", "console_tx": "ok", "console_rx": "ok"}
    assert rows[2]["choices"] == ["PA0"]                       # PA5 could too, but the LED is on it
    plan, added = pinlink.merge(mcu, "chip", PINS, plan, {"servo": "PA0"})
    assert added == ["servo"] and set(states(pinlink.compare(mcu, PINS, plan)).values()) == {"ok"}


def test_the_plan_is_never_overwritten_and_differences_are_named():
    mcu = entry(gpio("led", "gpioPortA", 5), gpio("relay", "gpioPortB", 0), gpio("far", "gpioPortE", 4))
    gpio_of = {str(p["number"]): p["alt_functions"][0] for p in PINS if p["alt_functions"]}
    plan = {"board_id": "chip", "pin_states": {"6": {"custom_name": "relay", "af": gpio_of["6"]}, "4": {"custom_name": "buzzer"}}}
    before = json.dumps(plan)
    merged, added = pinlink.merge(mcu, "chip", PINS, plan)
    assert added == [] and merged["pin_states"] == plan["pin_states"] and json.dumps(plan) == before
    rows = pinlink.compare(mcu, PINS, merged)
    assert states(rows) == {"led": "taken", "relay": "moved", "far": "missing"}
    assert rows[0]["other"] == "buzzer" and rows[1]["movable"]
    assert pinlink.moved_binding(mcu, PINS, merged, "mcu.relay") == {"signal": "mcu.relay", "object": "sysbus.gpioPortB", "pin": 1}
    with pytest.raises(ValueError, match="for the package chip"):
        pinlink.merge(mcu, "other", PINS, plan)


def test_a_finished_board_keeps_its_wiring():
    mcu = entry(gpio("ld2", "gpioPortA", 5), board="nucleo_l476rg")
    assert mcu["mcu"] == "STM32L476RG" and mcu["fixed"]
    plan = {"board_id": "chip", "pin_states": {"5": {"custom_name": "ld2"}}}
    assert [(r["state"], r["movable"]) for r in pinlink.compare(mcu, PINS, plan)] == [("moved", False)]
    with pytest.raises(ValueError, match="finished board"):
        pinlink.moved_binding(mcu, PINS, plan, "mcu.ld2")


def test_missing_data_is_not_called_a_wrong_pin():
    adc = {"signal": "mcu.volts", "object": "sysbus.adc1", "property": "adc", "channel": 5, "direction": "input"}
    assert states(pinlink.compare(entry(adc), PINS, None)) == {"volts": "unlisted"}
    with_adc = [*PINS, io(8, "PC0", "C", 0, ("ADC12_IN5", "adc12", "in5"), )]
    assert states(pinlink.compare(entry(adc), with_adc, None)) == {"volts": "open"}
    assert states(pinlink.compare(entry({**adc, "channel": 6}), with_adc, None)) == {"volts": "missing"}


def test_one_block_with_32_pins_to_a_port():
    mcu = entry(gpio("green", "iomux", 59), mcu="MSPM0G3507")
    assert mcu["wishes"][0]["pin"] == {"port": "B", "num": 27}
    pins = [io(1, "PB27", "B", 27), io(2, "PA1", "A", 1)]
    plan = {"board_id": "x", "pin_states": {"2": {"custom_name": "green"}}}
    assert pinlink.moved_binding(mcu, pins, plan, "mcu.green")["pin"] == 1


def test_the_plan_lies_beside_the_project(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    assert pinlink.plan_path({"name": "my bench"}, "mcu") == tmp_path / "data/embeddyn/pins/my_bench-mcu.zpinproj"
    saved = pinlink.plan_path({"path": str(tmp_path / "lab.yaml")}, "mcu")
    assert saved == (tmp_path / "pins/lab-mcu.zpinproj").resolve() and pinlink.load_plan(saved) is None
    pinlink.save_plan(saved, {"pin_states": {}})
    assert pinlink.load_plan(saved) == {"pin_states": {}} and [p.name for p in saved.parent.iterdir()] == [saved.name]


def test_a_part_number_is_not_cut_inside_its_digits():
    items = ["atmega32", "atmega328", "atmega328p", "atmega328p_qfn28", "lp_mspm0c1104", "mspm0g3507"]
    assert identity.rank("ATmega328P", items) == ["atmega328p", "atmega328p_qfn28", "atmega328"]
    assert identity.rank("ATmega32", items)[0] == "atmega32"
    assert identity.rank("MSPM0C1104", items) == ["lp_mspm0c1104"]
