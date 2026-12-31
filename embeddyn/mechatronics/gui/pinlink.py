"""The schematic and the pin configurator, linked: which MCU pin carries which signal, in both.

A firmware instance on the schematic already says what its pins do: its Renode bindings name a GPIO block and a pin,
a timer channel, an ADC channel, a UART or a CAN controller. The pin configurator keeps the same facts in a pin plan
(``.zpinproj``) of one chip package. This module

* reads the wishes of every firmware instance out of a Lab graph (:func:`nodes`),
* finds the package pin and the pin function for each (:func:`resolve`),
* writes them into a plan, keeping everything the plan already holds (:func:`merge`),
* compares a plan with the schematic (:func:`compare`), and
* turns a signal moved in the plan into a changed binding (:func:`moved_binding`).

Nothing is guessed: a function that several pins can carry comes back as a choice, with those pins.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Iterable

import yaml

from .. import identity

__all__ = ["nodes", "resolve", "merge", "compare", "moved_binding", "plan_path", "load_plan", "save_plan"]

_PORT = re.compile(r"^(?:gpioport|gpio_?|port)([a-z])$")         # gpioPortA, gpioa, portb
_BANK = re.compile(r"^(?:gpio|port|io_bank|p)(\d+)$")            # gpio0, port6, io_bank0
_TIMER = re.compile(r"^(?:tim|timer)(\d+)$")
_ADC = re.compile(r"^adc(\d*)$")
_PIN_PROPERTIES = {"gpio", "gpio_state", "gpio_duty", "gpio_pulse_width", "gpio_frequency"}
_FLAT_32 = ("mspm0", "atsam")                                    # one block, 32 pins to a port: iomux 59 is PB27


# --- the schematic's side ---------------------------------------------------------------------------------------

def _entries(options: dict[str, Any], root: Path) -> list[tuple[dict[str, Any], dict[str, Any], str]]:
    """(entry, endpoint, file) of every binding; ``file`` is "" for one kept in the project itself."""
    found = [(item, "") for item in options.get("inline_bindings") or []]
    path = options.get("bindings")
    file = (root / str(path)).resolve() if path else None
    if file is not None and file.is_file():
        raw = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        found = [(item, str(path)) for item in raw.get("bindings") or []] + found
    return [(item, item.get("endpoint") or item.get("target") or item.get("source") or item, where)
            for item, where in found if isinstance(item, dict) and item.get("signal")]


_CHIP = re.compile(r"stm32[a-z]\d[0-9a-z]\d|nrf5\d{4}|rp2\d{3}|mspm0[a-z]\d{4}|atmega\d+\w?|samd\d+|esp32(?:s2|s3|c3|c6|h2)?(?![a-z0-9])|esp8266")


def _mcu(options: dict[str, Any], root: Path) -> tuple[str, str]:
    """(chip, dev board id) of a Renode instance: its board, what it says itself, or the chip file its script loads."""
    board_id = str(options.get("board") or "")
    if board_id:
        from .. import devboards
        try:
            return devboards.board(board_id).mcu.split("+")[0].strip(), board_id
        except (KeyError, ValueError, LookupError):
            pass
    if options.get("mcu"):
        return str(options["mcu"]), ""
    script = options.get("script")
    if script:
        stem = Path(str(script)).stem
        texts = [stem]
        path = root / str(script)
        if path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            boards = re.split(r'(?m)^\s*\$board\s*=\s*"([\w.-]+)"', text)      # a radio network makes its boards one after another
            own = dict(zip(boards[1::2], boards[2::2])).get(str(options.get("machine") or ""), text)
            texts += [{"esp32": "esp32", "ttgo-lora32": "esp32", "esp8266": "esp8266", "nrf52840": "nrf52840"}.get(kind, "")
                      for kind in re.findall(r"radio-([\w-]+)\.resc", own)]
            texts += re.findall(r"[\w.-]+\.repl", text)
        for text in texts:
            chip = _CHIP.search(text.lower())
            if chip:
                return chip.group(0), ""
        for text in (str(options.get("machine") or ""), stem):      # "f446" and "grblhal-f446" name an STM32 as well
            chip = re.search(r"(?<![a-z0-9])[fghlu]\d[0-9a-z]\d(?![a-z0-9])", text.lower())
            if chip:
                return f"stm32{chip.group(0)}", ""
    return "", ""


def _wish(endpoint: dict[str, Any], family: str) -> dict[str, Any] | None:
    """What a binding asks of the chip: a pin {port, num} or a function {peripheral, signal}; None for anything else
    (memory addresses, sensor models, an FPGA's window)."""
    name = str(endpoint.get("object") or "").removeprefix("sysbus.").lower()
    prop = str(endpoint.get("property") or "")
    adc = _ADC.match(name)
    if adc and prop == "adc":
        return {"function": {"adc": adc.group(1), "channel": int(endpoint.get("channel", endpoint.get("pin", 0)))}}
    if prop not in _PIN_PROPERTIES or "pin" not in endpoint:
        return None
    number = int(endpoint["pin"])
    timer = _TIMER.match(name)
    if timer:
        return {"function": {"peripheral": f"tim{timer.group(1)}", "signal": f"ch{number + 1}"}}
    port = _PORT.match(name)
    if port:
        return {"pin": {"port": port.group(1).upper(), "num": number}}
    if name in ("iomux", "port") and family in _FLAT_32:
        return {"pin": {"port": chr(ord("A") + number // 32), "num": number % 32}}
    bank = _BANK.match(name)
    if bank:
        return {"pin": {"port": "" if name.startswith("io_bank") else bank.group(1), "num": number}}
    return {"pin": {"port": "", "num": number}} if name == "gpio" else None


def nodes(graph: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    """The firmware instances of a Lab graph with what each asks of its chip's pins."""
    found = []
    for node in graph.get("nodes") or []:
        options = (node.get("spec") or {}).get("options") or {}
        if options.get("backend") != "renode":
            continue
        chip, board_id = _mcu(options, root)
        family = identity.parse(chip).family if chip else ""
        wishes = []
        for item, endpoint, where in _entries(options, root):
            wish = _wish(endpoint, family)
            if wish:
                signal = str(item["signal"])
                wishes.append({"signal": signal, "name": signal.split(".")[-1], "label": str(item.get("label") or ""),
                               "output": str(endpoint.get("direction", "input")) == "output",
                               "object": str(endpoint["object"]), "file": where, **wish})
        for uart in options.get("uarts") or []:
            block = str(uart.get("peripheral") or "").removeprefix("sysbus.").lower()
            for line in ("tx", "rx") if block else ():
                wishes.append({"signal": str(uart.get("signal") or block), "name": f"{uart.get('name') or block}_{line}",
                               "label": f"{block.upper()} {line.upper()}", "output": line == "tx", "object": block, "file": "",
                               "function": {"peripheral": block, "signal": line}})
        saved = (((graph.get("extra") or {}).get("metadata") or {}).get("pins") or {}).get(node["id"]) or {}
        found.append({"node": node["id"], "label": node.get("label") or node["id"], "mcu": chip, "board": board_id,
                      "fixed": bool(board_id), "package": str(saved.get("package") or ""),
                      "plan": str(saved.get("plan") or ""), "wishes": wishes})
    return found


# --- the chip package's side ------------------------------------------------------------------------------------

def _gpio(pin: dict[str, Any]) -> dict[str, Any] | None:
    return next((f for f in pin.get("alt_functions") or [] if re.match(r"^(gpio|port)", str(f.get("peripheral", "")).lower())
                 or re.match(r"^(GPIO|P\d)", str(f.get("name", "")))), None)


def _is_pin(pin: dict[str, Any], port: str, num: int) -> bool:
    if pin.get("kind", "io") != "io" or pin.get("gpio_num") != num:
        return False
    have = str(pin.get("port") or "").upper()
    if port:
        return have in (port, f"P{port}", f"GPIO{port}")
    return have in ("", "GPIO", "0", "P0", "IO")


def _carries(function: dict[str, Any], wanted: dict[str, Any]) -> bool:
    if "adc" in wanted:                                     # ADC1_IN5, ADC12_IN5: channel 5 of ADC 1
        found = re.match(r"^ADC(\d*)_(?:IN|AIN|CH)?P?(\d+)$", str(function.get("name", "")).upper())
        return bool(found) and int(found.group(2)) == wanted["channel"] and (
            not wanted["adc"] or not found.group(1) or wanted["adc"] in found.group(1))
    return (str(function.get("peripheral", "")).lower() == wanted["peripheral"]
            and str(function.get("signal", "")).lower() == wanted["signal"])


def resolve(wish: dict[str, Any], pins: Iterable[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any] | None]]:
    """The package pins that can meet a wish, each with the function to select. One: that is the pin."""
    if "pin" in wish:
        return [(pin, _gpio(pin)) for pin in pins if _is_pin(pin, wish["pin"]["port"], wish["pin"]["num"])]
    hits = []
    for pin in pins:
        function = next((f for f in pin.get("alt_functions") or [] if _carries(f, wish["function"])), None)
        if function:
            hits.append((pin, function))
    return hits


def _lists(pins: Iterable[dict[str, Any]], wanted: dict[str, Any]) -> bool:
    """Whether the package data names the peripheral of a wanted function at all."""
    if "adc" in wanted:
        return any(str(f.get("name", "")).upper().startswith("ADC") for pin in pins for f in pin.get("alt_functions") or [])
    return any(str(f.get("peripheral", "")).lower() == wanted["peripheral"] for pin in pins for f in pin.get("alt_functions") or [])


# --- the plan ---------------------------------------------------------------------------------------------------

def plan_path(graph: dict[str, Any], node: str, saved: str = "") -> Path:
    """Where a node's plan lives: ``pins/<project>-<node>.zpinproj`` beside the project, or in embeddyn's data folder
    for a project that has not been saved."""
    project = Path(str(graph["path"])).expanduser() if graph.get("path") else None
    if saved and (project or Path(saved).is_absolute()):
        return ((project.parent if project else Path()) / saved).resolve()
    name = re.sub(r"[^\w.-]+", "_", f"{project.stem if project else graph.get('name') or 'project'}-{node}") + ".zpinproj"
    if project:
        return project.parent.resolve() / "pins" / name
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "embeddyn" / "pins" / name


def load_plan(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    plan = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(plan, dict) or not isinstance(plan.get("pin_states", {}), dict):
        raise ValueError(f"{path} is no pin plan")
    return plan


def save_plan(path: Path, plan: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = path.with_name(path.name + ".new")
    fresh.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    fresh.replace(path)


def _state(function: dict[str, Any] | None, name: str) -> dict[str, Any]:
    state: dict[str, Any] = {"custom_name": name, "props": {}}
    if function:
        state["af"] = {key: function.get(key) for key in ("function_id", "name", "pincm", "peripheral", "signal")}
        state["af"]["direction"] = function.get("direction") or "io"
    return state


def _named(plan: dict[str, Any], name: str) -> list[str]:
    return [number for number, state in (plan.get("pin_states") or {}).items()
            if str(state.get("custom_name") or "").strip() == name]


def merge(entry: dict[str, Any], package: str, pins: list[dict[str, Any]], plan: dict[str, Any] | None,
          picks: dict[str, str] | None = None) -> tuple[dict[str, Any], list[str]]:
    """The plan with the schematic's signals added, and the names that were added. What the plan already says stays:
    a signal it has on another pin, and a pin it uses for something else, are for :func:`compare` to report.
    ``picks`` names the pin of a signal that several can carry: ``{"console_tx": "PA2"}``."""
    plan = dict(plan or {"version": 1})
    if plan.get("board_id") and plan["board_id"] != package:
        raise ValueError(f"the plan is for the package {plan['board_id']}, not {package}")
    plan["board_id"] = package
    states = plan["pin_states"] = dict(plan.get("pin_states") or {})
    added = []
    for wish in entry["wishes"]:
        hits = resolve(wish, pins)
        if (picks or {}).get(wish["name"]):
            hits = [hit for hit in hits if hit[0]["name"] == picks[wish["name"]]]
        if len(hits) != 1 or _named(plan, wish["name"]):
            continue
        pin, function = hits[0]
        now = states.get(str(pin["number"])) or {}
        if now.get("custom_name") or (now.get("af") and function and now["af"].get("name") != function.get("name")):
            continue
        states[str(pin["number"])] = {**_state(function, wish["name"]), **({"props": now["props"]} if now.get("props") else {})}
        added.append(wish["name"])
        block = (function or {}).get("peripheral")
        if block:
            plan["periph_states"] = {**(plan.get("periph_states") or {}), block: True}
    return plan, added


def compare(entry: dict[str, Any], pins: list[dict[str, Any]], plan: dict[str, Any] | None) -> list[dict[str, Any]]:
    """One row for each signal: where the schematic has it, where the plan has it, and what that means.

    ``ok``, ``open`` (not in the plan), ``choose`` (several pins can carry it and the plan names none), ``moved``
    (the plan has it on another pin), ``function`` (right pin, another function), ``taken`` (the plan uses the pin for
    something else), ``missing`` (the package has no such pin or function) or ``unlisted`` (the configurator's data of
    this package lists nothing of that peripheral, so it cannot say)."""
    by_number = {str(pin["number"]): pin for pin in pins}
    states = (plan or {}).get("pin_states") or {}
    rows = []
    sure = {hits[0][0]["name"] for hits in (resolve(w, pins) for w in entry["wishes"]) if len(hits) == 1}   # one pin only
    for wish in entry["wishes"]:
        hits = resolve(wish, pins)
        allowed = {str(pin["number"]): function for pin, function in hits}
        named = [n for n in _named(plan or {}, wish["name"]) if n in by_number]
        row = {key: wish[key] for key in ("signal", "name", "label", "output", "object", "file")}
        row["schematic"] = [pin["name"] for pin, _ in hits]
        row["plan"] = by_number[named[0]]["name"] if named else ""
        row["number"] = int(named[0]) if named else hits[0][0]["number"] if len(hits) == 1 else None
        if not hits:
            row["state"] = "missing" if "pin" in wish or _lists(pins, wish["function"]) else "unlisted"
        elif named and named[0] in allowed:
            has, wanted = (states[named[0]].get("af") or {}).get("name"), (allowed[named[0]] or {}).get("name")
            row["state"], row["function"] = ("ok" if has == wanted or not wanted else "function"), has or ""
            row["wanted"] = wanted or ""
        elif named:
            row["state"] = "moved"
        elif len(hits) > 1:
            # without a name in the plan, one pin with that very function selected says it as clearly
            using = [n for n, f in allowed.items() if f and (states.get(n, {}).get("af") or {}).get("name") == f.get("name")]
            row["state"] = "ok" if len(using) == 1 else "choose"
            free = [pin["name"] for pin, _ in hits if pin["name"] not in sure and not states.get(str(pin["number"]))]
            if row["state"] == "choose":
                row["choices"] = free
            if len(using) == 1:
                row["plan"], row["number"] = by_number[using[0]]["name"], int(using[0])
        else:
            now = states.get(str(hits[0][0]["number"])) or {}
            other = str(now.get("custom_name") or "") or (now.get("af") or {}).get("name", "")
            same = not now.get("custom_name") and hits[0][1] and other == hits[0][1].get("name")
            row["state"] = "ok" if same else "taken" if other else "open"
            row["other"] = "" if same else other
            row["plan"] = row["schematic"][0] if same else ""
        row["movable"] = row["state"] == "moved" and "pin" in wish and not entry["fixed"] and not wish["file"]
        rows.append(row)
    return rows


def moved_binding(entry: dict[str, Any], pins: list[dict[str, Any]], plan: dict[str, Any], signal: str) -> dict[str, Any]:
    """The GPIO block and pin of a signal as the plan has it: {signal, object, pin}, for the instance's own binding."""
    wish = next((w for w in entry["wishes"] if w["signal"] == signal and "pin" in w), None)
    if wish is None:
        raise ValueError(f"{signal} is not a GPIO signal of {entry['node']}")
    if entry["fixed"]:
        raise ValueError(f"{entry['label']} is a finished board: its wiring is not the plan's to change")
    if wish["file"]:
        raise ValueError(f"{signal} is bound in {wish['file']}: change it there")
    named = _named(plan, wish["name"])
    pin = next((p for p in pins if named and str(p["number"]) == named[0]), None)
    if pin is None or pin.get("gpio_num") is None:
        raise ValueError(f"the plan has no GPIO pin named {wish['name']}")
    block, port, number = wish["object"], str(pin.get("port") or "").upper(), int(pin["gpio_num"])
    name = block.removeprefix("sysbus.")
    if _PORT.match(name.lower()) and re.fullmatch(r"[A-Z]", port):
        block = block[:-1] + (port if name[-1].isupper() else port.lower())
    elif name.lower() in ("iomux", "port") and re.fullmatch(r"[A-Z]", port):
        number += 32 * (ord(port) - ord("A"))
    elif _BANK.match(name.lower()) and not name.lower().startswith("io_bank") and port.lstrip("P").isdigit():
        block = re.sub(r"\d+$", port.lstrip("P"), block)
    elif not (name.lower() == "gpio" or name.lower().startswith("io_bank")):
        raise ValueError(f"no rule to name port {port or '?'} beside {block}")
    return {"signal": signal, "object": block, "pin": number}
