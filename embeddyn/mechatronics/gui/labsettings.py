"""The Lab's settings (Settings workspace): where things are saved, the defaults of new projects and runs, and the tools.

They are kept in ``lab-settings.yaml`` in the Lab's data folder. A setting with an ``env`` is the environment variable
embeddyn already reads: saving puts it into this process's environment, so whatever reads it next (a board, a run, a
tool started from the Lab) goes by it. A variable that was set before the Lab started wins over the file: the page
shows it as set by the environment.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Callable

import yaml

FILE = "lab-settings.yaml"
_ours: set[str] = set()          # the variables this module set (the rest came from the environment)


def _default(module: str, name: str) -> Callable[[], str]:
    def found() -> str:
        import importlib
        try:
            return str(getattr(importlib.import_module(f"embeddyn.mechatronics.{module}"), name)())
        except Exception:                                  # noqa: BLE001 - a default is a hint only
            return ""
    return found


def _which(*names: str) -> Callable[[], str]:
    def found() -> str:
        import shutil
        return next((p for p in map(shutil.which, names) if p), "")
    return found


# key, group, title, kind, default (a value or a function giving the one used now), env, hint
FIELDS: list[dict[str, Any]] = [
    {"key": "projects_dir", "group": "Saving locations", "title": "Projects", "kind": "folder", "default": "",
     "hint": "where New, Save as and Open start; empty: the default private library's designs, or the current folder"},
    {"key": "boards_dir", "group": "Saving locations", "title": "Own boards", "kind": "folder", "env": "EMBEDDYN_BOARDS_DIR",
     "default": _default("boardkit.library", "boards_dir")},
    {"key": "displays_dir", "group": "Saving locations", "title": "Display modules", "kind": "folder", "env": "EMBEDDYN_DISPLAYS_DIR",
     "default": _default("boardkit.displays", "displays_dir")},
    {"key": "actuators_dir", "group": "Saving locations", "title": "Actuators", "kind": "folder", "env": "EMBEDDYN_ACTUATORS_DIR",
     "default": _default("boardkit.actuators", "actuators_dir")},
    {"key": "emulations_dir", "group": "Saving locations", "title": "Renode emulations", "kind": "folder", "env": "EMBEDDYN_EMULATIONS_DIR",
     "default": _default("boardkit.emulations", "emulations_dir")},
    {"key": "controls_dir", "group": "Saving locations", "title": "Control designs", "kind": "folder", "env": "EMBEDDYN_CONTROLS_DIR",
     "default": _default("gui.control", "controls_dir")},
    {"key": "parts_dir", "group": "Saving locations", "title": "Parts from the Builder", "kind": "folder", "env": "EMBEDDYN_PARTS_DIR",
     "default": _default("gui.builder", "parts_dir")},
    {"key": "leds_dir", "group": "Saving locations", "title": "LED layouts", "kind": "folder", "env": "EMBEDDYN_LEDS_DIR",
     "default": _default("gui.leds", "folder")},
    {"key": "datasheets_dir", "group": "Saving locations", "title": "Datasheets", "kind": "folder", "env": "EMBEDDYN_DATASHEETS_DIR",
     "default": _default("boardkit.documents", "folder")},
    {"key": "cache_dir", "group": "Saving locations", "title": "Board downloads cache", "kind": "folder", "env": "EMBEDDYN_CACHE_DIR",
     "default": _default("boardkit.net", "cache_dir")},
    {"key": "fpga_cache", "group": "Saving locations", "title": "FPGA build cache", "kind": "folder", "env": "EMBEDDYN_FPGA_CACHE",
     "default": _default("fpga", "cache_dir")},
    {"key": "routecore_home", "group": "Saving locations", "title": "Harness (RouteCore) data", "kind": "folder", "env": "ROUTECORE_HOME",
     "default": _default("gui.harness", "data_dir"), "hint": "the connector catalogue, harnesses and BOMs; restart the Harness after a change"},

    {"key": "step_seconds", "group": "New projects", "title": "Time step (s)", "kind": "number", "default": 0.001, "min": 1e-9},
    {"key": "duration_seconds", "group": "New projects", "title": "Run length (s)", "kind": "number", "default": 2.0, "min": 1e-6},

    {"key": "realtime", "group": "Running", "title": "Real time", "kind": "bool", "default": False,
     "hint": "pace runs to the clock (the toolbar's real-time box starts this way)"},
    {"key": "speed", "group": "Running", "title": "Speed ×", "kind": "number", "default": 1.0, "min": 0.01},
    {"key": "mock", "group": "Running", "title": "Mock hardware", "kind": "bool", "default": False,
     "hint": "replace Renode, ngspice and the other backends with built-in mocks"},
    {"key": "autostart", "group": "Running", "title": "Start workspace services with the Lab", "kind": "bool", "default": True,
     "env": "EMBEDDYN_AUTOSTART_SERVICES", "hint": "takes effect at the next start of the Lab"},
    {"key": "toolbuilds", "group": "Saving locations", "title": "Builds of the workspace tools", "kind": "folder", "default": "",
     "env": "EMBEDDYN_TOOL_BUILDS", "hint": "where the Lab builds the tools it frames; empty: build/tools in the checkout"},
    {"key": "autosetup", "group": "Running", "title": "Set up workspace tools by itself", "kind": "bool", "default": True,
     "env": "EMBEDDYN_AUTO_SETUP",
     "hint": "fetch, install and build a tool that is not ready when it is started; off: the Lab only says what is missing"},

    {"key": "renode", "group": "Tools", "title": "Renode", "kind": "file", "env": "RENODE_BIN", "default": _which("renode")},
    {"key": "openocd", "group": "Tools", "title": "OpenOCD", "kind": "file", "env": "OPENOCD_BIN", "default": _which("openocd")},
    {"key": "gdb", "group": "Tools", "title": "GDB", "kind": "file", "env": "GDB_BIN",
     "default": _which("gdb-multiarch", "arm-none-eabi-gdb", "gdb")},
    {"key": "arm_gcc", "group": "Tools", "title": "Arm GCC (arm-none-eabi-gcc)", "kind": "file", "env": "ARM_GCC",
     "default": _which("arm-none-eabi-gcc")},
    {"key": "node", "group": "Tools", "title": "Node.js", "kind": "file", "env": "EMBEDDYN_NODE", "default": _which("node")},
    {"key": "system_monitor", "group": "Tools", "title": "System Monitor", "kind": "file", "env": "SYSTEM_MONITOR_BIN", "default": _default("gui.computer", "program"),
     "hint": "the Computer workspace; empty: the Lab builds it"},
    {"key": "ngspice_home", "group": "Tools", "title": "ngspice folder", "kind": "folder", "env": "NGSPICE_HOME", "default": ""},
    {"key": "webots_home", "group": "Tools", "title": "Webots folder", "kind": "folder", "env": "WEBOTS_HOME", "default": ""},
]
FIELDS.append({"key": "spelling", "group": "Writing", "title": "Languages you write in", "kind": "languages", "default": "",
               "hint": "the desktop app underlines a word that none of them knows"})
BY_KEY = {f["key"]: f for f in FIELDS}


class SettingsError(ValueError):
    pass


def path() -> Path:
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / FILE


def stored() -> dict[str, Any]:
    """What the file holds (known keys only)."""
    try:
        raw = yaml.safe_load(path().read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        return {}
    except (OSError, yaml.YAMLError) as error:
        raise SettingsError(f"{path()}: {error}") from error
    return {k: v for k, v in raw.items() if k in BY_KEY} if isinstance(raw, dict) else {}


def _env_text(field: dict[str, Any], value: Any) -> str:
    if field["kind"] == "bool":
        return "1" if value else "0"
    return str(value)


def _clean(field: dict[str, Any], value: Any) -> Any:
    """The value to keep; None for "the default"."""
    if value is None or value == "":
        return None
    kind = field["kind"]
    if kind == "bool":
        if isinstance(value, str):
            return value.strip().lower() not in {"0", "false", "no", "off", ""}
        return bool(value)
    if kind == "number":
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise SettingsError(f"{field['title']}: {value!r} is not a number") from None
        if number != number or number < field.get("min", float("-inf")):
            raise SettingsError(f"{field['title']}: at least {field.get('min')}")
        return number
    if kind == "languages":                                # "hu, en-US", or a list
        codes = value if isinstance(value, (list, tuple)) else str(value).split(",")
        codes = list(dict.fromkeys(str(c).strip() for c in codes if str(c).strip()))
        for code in codes:
            if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,12})*", code):
                raise SettingsError(f"{field['title']}: {code!r} is not a language code such as hu or en-US")
        return ", ".join(codes) or None
    text = str(value).strip()
    if kind in ("folder", "file"):
        text = str(Path(text).expanduser())
    return text


def from_environment(field: dict[str, Any]) -> bool:
    """Whether the variable came from outside: not from these settings, nor from an installed service."""
    env = field.get("env")
    from ... import services
    return bool(env and env in os.environ and env not in _ours and env not in services.provided())


def apply(values: dict[str, Any] | None = None) -> list[str]:
    """Put the stored settings into this process's environment; a variable the environment set first stays."""
    values = stored() if values is None else values
    changed = []
    for field in FIELDS:
        env = field.get("env")
        if not env or from_environment(field):
            continue
        value = values.get(field["key"])
        if value is None:
            if env in _ours:
                os.environ.pop(env, None)
                _ours.discard(env)
                changed.append(env)
            continue
        text = _env_text(field, value)
        if os.environ.get(env) != text:
            changed.append(env)
        os.environ[env] = text
        _ours.add(env)
    try:
        from ... import services                     # the tools installed with `embeddyn services`, for the rest
        services.apply_env()
    except OSError:
        pass
    return changed


def value(key: str) -> Any:
    """A setting's value now: the stored one, else its default."""
    field = BY_KEY[key]
    try:
        held = stored().get(key)
    except SettingsError:
        held = None
    if held is not None:
        return held
    default = field["default"]
    return default() if callable(default) else default


def status() -> dict[str, Any]:
    held = stored()
    rows = []
    for field in FIELDS:
        default = field["default"]
        environment = from_environment(field)
        rows.append({
            "key": field["key"], "group": field["group"], "title": field["title"], "kind": field["kind"],
            "env": field.get("env", ""), "hint": field.get("hint", ""), "min": field.get("min"),
            "value": held.get(field["key"]),
            "default": default() if callable(default) else default,
            "environment": os.environ.get(field["env"], "") if environment else None,
        })
    return {"file": str(path()), "fields": rows, "values": {k: value(k) for k in ("projects_dir", "step_seconds",
                                                                                     "duration_seconds", "realtime", "speed", "mock", "spelling")}}


def save(values: dict[str, Any]) -> dict[str, Any]:
    """Keep the given values (unknown keys are refused, empty ones go back to the default) and apply them."""
    unknown = sorted(set(values) - set(BY_KEY))
    if unknown:
        raise SettingsError(f"no setting {', '.join(unknown)}")
    held = stored()
    for key, raw in values.items():
        cleaned = _clean(BY_KEY[key], raw)
        if cleaned is None:
            held.pop(key, None)
        else:
            held[key] = cleaned
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    ordered = {f["key"]: held[f["key"]] for f in FIELDS if f["key"] in held}
    text = "# The embeddyn Lab's settings (Settings workspace). Empty or missing: the default.\n"
    text += yaml.safe_dump(ordered, sort_keys=False, allow_unicode=True) if ordered else ""
    temporary = target.with_suffix(".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, target)
    changed = apply(held)
    result = status()
    result["changed"] = changed
    return result
