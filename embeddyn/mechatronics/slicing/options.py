"""OrcaSlicer's settings: what each is called, its unit, limits and choices, and on which page it stands.

They are read from the source of the release that is used (PrintConfig.cpp and Tab.cpp) when it is fetched, so the Lab shows what that
OrcaSlicer knows, all of it, and has no list of its own that could go out of date."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_TEXT = r'"((?:[^"\\]|\\.)*)"'
_KINDS = {"coFloat": "number", "coInt": "whole", "coBool": "yes", "coPercent": "percent", "coFloatOrPercent": "either", "coEnum": "choice", "coString": "text",
          "coPoint": "text", "coPoints": "text", "coPoint3": "text"}
TABS = {"process": "TabPrint::build", "filament": "TabFilament::build", "machine": "TabPrinter::build_fff"}

MACHINE = (("Nozzle", (("Nozzle", r"nozzle_diameter$|(min|max)_layer_height$|extruder_offset$|nozzle_volume$"),
                       ("Retraction", r"(retraction_|deretraction_|z_hop|retract_|wipe$|wipe_distance$|retract_before_wipe$|travel_slope)"))),
           ("Motion", (("Speed", r"machine_max_speed_"), ("Acceleration", r"machine_max_acceleration_"), ("Jerk", r"machine_max_j"), ("Other", r"(emit_machine_limits|machine_min_)"))))


def _plain(text: str) -> str:
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": " "}.get(m[1], m[1]), text)


def _said(body: str, field: str) -> str:
    """``def->field = L("…" "…")``: pieces of text that stand one after another are one."""
    at = re.search(rf"def->{field}\s*=\s*(?:L|_L|_u8L)?\(?\s*((?:{_TEXT}\s*)+)", body)
    return _plain("".join(m[1] for m in re.finditer(_TEXT, at[1]))) if at else ""


def _comments_out(text: str) -> str:
    return re.sub(r'"(?:[^"\\\n]|\\.)*"|//[^\n]*|/\*.*?\*/', lambda m: m[0] if m[0][0] == '"' else " ", text, flags=re.S)


def definitions(text: str) -> dict[str, dict[str, Any]]:
    text = _comments_out(text)
    places = list(re.finditer(r'\badd(?:_nullable)?\(\s*"(\w+)"\s*,\s*(co\w+)\s*\)', text))
    found: dict[str, dict[str, Any]] = {}
    called: dict[str, str] = {}                                    # the variable that holds a definition -> its setting
    for n, at in enumerate(places):
        name, kind = at[1], at[2]
        if held := re.search(r"(\w+)\s*=\s*def\s*=\s*this->$|(\w+)\s*=\s*this->$", text[max(0, at.start() - 80):at.start()]):
            called[held[1] or held[2]] = name
        body = text[at.end():places[n + 1].start() if n + 1 < len(places) else at.end() + 6000]
        many = kind not in _KINDS
        row: dict[str, Any] = {"kind": _KINDS.get(kind) or _KINDS.get(kind[:-1]) or ("either" if kind == "coFloatsOrPercents" else "text")}
        if many:
            row["many"] = True
        for field, key in (("label", "label"), ("full_label", "full"), ("tooltip", "hint"), ("sidetext", "unit"), ("category", "category")):
            if said := _said(body, field):
                row[key] = said
        for field in ("min", "max"):
            if limit := re.search(rf"def->{field}\s*=\s*(-?[\d.]+)f?\s*;", body):
                row[field] = float(limit[1])
        values, labels = (re.findall(rf"def->{field}\.(?:push_back|emplace_back)\((?:L|_L)?\(?\s*{_TEXT}", body) for field in ("enum_values", "enum_labels"))
        if not values and (listed := re.search(r"def->enum_values\s*=\s*\{(.*?)\}", body, re.S)):
            values = re.findall(_TEXT, listed[1])
        if not labels and (listed := re.search(r"def->enum_labels\s*=\s*\{(.*?)\}", body, re.S)):
            labels = re.findall(_TEXT, listed[1])
        if not values and (same := re.search(r"def->enum_values\s*=\s*(\w+)->enum_values", body)) and same[1] in called:
            values, labels = ([c[k] for c in found[called[same[1]]].get("choices", [])] for k in (0, 1))
        if values:
            row["choices"] = [[_plain(v), _plain(labels[k]) if k < len(labels) else _plain(v)] for k, v in enumerate(values)]
        if re.search(r"def->multiline\s*=\s*true", body):
            row["lines"] = True
        if mode := re.search(r"def->mode\s*=\s*com(\w+)", body):
            row["mode"] = {"Simple": 0, "Advanced": 1}.get(mode[1], 2)
        found.setdefault(name, row)                                # the printers with resin come after the others
    for what, label, unit in (("speed", "Fastest", "mm/s"), ("acceleration", "Largest acceleration", "mm/s²"), ("jerk", "Largest jerk", "mm/s")):
        for axis in "xyze":                                        # these are made in a loop there
            found.setdefault(f"machine_max_{what}_{axis}", {"kind": "number", "many": True, "label": f"{label} {axis.upper()}", "unit": unit, "min": 0.0})
    return found


def _function(text: str, name: str) -> str:
    at = text.find(f"void {name}()")
    if at < 0:
        return ""
    start = text.index("{", at)
    depth = 0
    for m in re.finditer(r"[{}]", text[start:]):
        depth += 1 if m[0] == "{" else -1
        if depth == 0:
            return text[start:start + m.end()]
    return text[start:]


def pages(text: str, known: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    text = _comments_out(text)
    found: dict[str, list[dict[str, Any]]] = {}
    for tab, name in TABS.items():
        made: list[dict[str, Any]] = []
        seen: set[str] = set()
        body = _function(text, name)
        if tab == "filament":                                      # the page of overrides is made by a function of its own
            body += "\n" + "\n".join(_function(text, n) for n in ("TabFilament::add_filament_overrides_page",))
        line = ""
        for m in re.finditer(rf'line\s*=\s*(?:Line)?\s*\{{\s*L\({_TEXT}\)|(append_line)|add_options_page\(\s*L\({_TEXT}\)|new_optgroup\(\s*(?:L\()?{_TEXT}|(?:append_single_option_line|get_option|append_option_line)\(\s*{_TEXT}', body):
            if m[1] is not None:                                   # several settings in one line, and the line has a name
                line = _plain(m[1])
            elif m[2]:
                line = ""
            elif m[3] is not None:
                made.append({"title": _plain(m[3]), "groups": []})
            elif m[4] is not None and made:
                made[-1]["groups"].append({"title": _plain(m[4]), "keys": []})
            elif m[5] in known and m[5] not in seen and made:
                if not made[-1]["groups"]:
                    made[-1]["groups"].append({"title": "", "keys": []})
                made[-1]["groups"][-1]["keys"].append(m[5])
                seen.add(m[5])
                if line:
                    known[m[5]]["line"] = line
        if tab == "machine":                                       # one page per nozzle and axis there, built while it runs
            made[1:1] = [{"title": title, "groups": [{"title": name, "keys": [k for k in known if re.match(rule, k) and k not in seen]} for name, rule in groups]}
                         for title, groups in MACHINE]
        for page in made:
            page["groups"] = [g for g in page["groups"] if g["keys"]]
        found[tab] = [p for p in made if p["groups"]]
    return found


def read(tree: Path) -> dict[str, Any]:
    known = definitions((tree / "src/libslic3r/PrintConfig.cpp").read_text(encoding="utf-8"))
    return {"options": known, "pages": pages((tree / "src/slic3r/GUI/Tab.cpp").read_text(encoding="utf-8"), known)}
