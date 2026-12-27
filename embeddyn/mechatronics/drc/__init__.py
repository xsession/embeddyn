"""The design rule check: is the project connected as it should be, and does everything fit where it sits?

``run(graph)`` checks a Lab project against the built-in rules (``logic.py``: connections, ``physical.py``: collisions
and clearances) and the user's own (``custom.py``). The settings come in layers, each over the one before:

    built-in  <  the user's defaults (drc.yaml in the Lab's data folder)  <  a shared rules file (``extends``)
              <  the project (``metadata.drc`` in its file)

    metadata:
      drc:
        extends: ../company-rules.yaml
        before_run: block                     # off | warn | block
        rules:
          board.clearance: {severity: error, clearance_mm: 0.5}
          logic.undriven: {severity: "off"}
        custom:
          - {id: no-mains, type: forbid, from: "mains.*", to: "mcu*.*", severity: error, title: Mains never on the MCU}
        waivers:
          "board.overlap|panel|cap|relay": the capacitor lies down under the relay

A finding has a key that stays the same while the same things are wrong, which is what a waiver names. A rule that
cannot run says so in a finding of its own: silence always means "checked and good", and ``notes`` lists what there was
nothing to check on.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

import yaml

SEVERITIES = ("error", "warning", "info", "off")
BEFORE_RUN = ("off", "warn", "block")
FILE = "drc.yaml"


@dataclass(frozen=True)
class Param:
    name: str
    default: Any
    title: str
    hint: str = ""


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    group: str                      # Connections | Boards | Collisions
    severity: str
    text: str                       # what it finds and why that matters
    check: Callable[["Context", dict[str, Any]], Iterable[dict[str, Any]]]
    params: tuple[Param, ...] = ()


RULES: dict[str, Rule] = {}


def rule(id: str, title: str, group: str, severity: str, text: str, *params: Param) -> Callable:
    def add(check: Callable) -> Callable:
        RULES[id] = Rule(id, title, group, severity, text, check, params)
        return check
    return add


def found(text: str, *objects: Any, node: str = "", wire: str = "", part: str = "", **more: Any) -> dict[str, Any]:
    """What a rule reports. ``objects`` name the things concerned (order does not matter) and make up the key."""
    return {"text": text, "objects": sorted(str(o) for o in objects), "node": node, "wire": wire, "part": part, **more}


@dataclass
class Context:
    """The project under check, with what several rules need worked out once."""
    graph: dict[str, Any]
    notes: list[str] = field(default_factory=list)
    _kept: dict[str, Any] = field(default_factory=dict)

    @property
    def root(self) -> Path:
        return Path(self.graph.get("root") or ".")

    @property
    def nodes(self) -> list[dict[str, Any]]:
        return self.graph.get("nodes") or []

    def once(self, name: str, make: Callable[[], Any]) -> Any:
        if name not in self._kept:
            self._kept[name] = make()
        return self._kept[name]

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)


# -- settings ---------------------------------------------------------------------------------------------------------

def defaults_file() -> Path:
    from ...local.config import LocalConfig
    return LocalConfig.from_env().data_dir / FILE


def _read(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: not a rules file")
    return raw.get("drc", raw) if isinstance(raw.get("drc", raw), dict) else {}


def clean(raw: Any, where: str = "drc", *, waivers: bool = True) -> dict[str, Any]:
    """The settings of one layer, checked. Raises ValueError naming what is wrong: a mistyped rule must not go unnoticed."""
    from . import custom
    raw = raw or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: settings are a mapping")
    unknown = set(raw) - {"extends", "before_run", "rules", "custom", "waivers"}
    if unknown:
        raise ValueError(f"{where}: unknown setting {', '.join(sorted(map(str, unknown)))}")
    out: dict[str, Any] = {}
    if raw.get("extends"):
        out["extends"] = str(raw["extends"])
    if raw.get("before_run") not in (None, ""):
        value = "off" if raw["before_run"] is False else str(raw["before_run"])       # YAML 1.1 reads off as false
        if value not in BEFORE_RUN:
            raise ValueError(f"{where}: before_run is one of {', '.join(BEFORE_RUN)}, not {value!r}")
        out["before_run"] = value
    rules: dict[str, Any] = {}
    for rule_id, change in (raw.get("rules") or {}).items():
        known = RULES.get(rule_id)
        if known is None and str(rule_id).startswith("plugin.") and isinstance(change, (dict, str, bool)):
            rules[rule_id] = change                       # of a plugin that is not on: kept as it is, for when it is
            continue
        if known is None:
            raise ValueError(f"{where}: there is no rule {rule_id!r}")
        if change is False or isinstance(change, str):    # short form: "logic.undriven: off"
            change = {"severity": change}
        if not isinstance(change, dict):
            raise ValueError(f"{where}, {rule_id}: a severity or a mapping")
        kept: dict[str, Any] = {}
        for name, value in change.items():
            if name == "severity":
                kept[name] = severity(value, f"{where}, {rule_id}")
                continue
            param = next((p for p in known.params if p.name == name), None)
            if param is None:
                raise ValueError(f"{where}, {rule_id}: it has no setting {name!r}")
            kept[name] = value_of(param, value, f"{where}, {rule_id}")
        if kept:
            rules[rule_id] = kept
    if rules:
        out["rules"] = rules
    own = [custom.clean(item, f"{where}, own rule {k + 1}") for k, item in enumerate(raw.get("custom") or [])]
    ids = [item["id"] for item in own]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{where}: two own rules are called {next(i for i in ids if ids.count(i) > 1)!r}")
    if own:
        out["custom"] = own
    if waivers and raw.get("waivers"):
        if not isinstance(raw["waivers"], dict):
            raise ValueError(f"{where}: waivers map a finding's key to the reason")
        for key, reason in raw["waivers"].items():
            if not str(reason or "").strip():
                raise ValueError(f"{where}: the waiver of {key} needs a reason")
        out["waivers"] = {str(k): str(v).strip() for k, v in raw["waivers"].items()}
    return out


def severity(value: Any, where: str) -> str:
    value = "off" if value is False else str(value)
    if value not in SEVERITIES:
        raise ValueError(f"{where}: severity is one of {', '.join(SEVERITIES)}, not {value!r}")
    return value


def value_of(param: Param, value: Any, where: str) -> Any:
    if isinstance(param.default, bool):
        if not isinstance(value, bool):
            raise ValueError(f"{where}: {param.name} is true or false")
        return value
    if isinstance(param.default, (int, float)):
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{where}: {param.name} is a number, not {value!r}") from None
        if not 0 <= number < 1e9:
            raise ValueError(f"{where}: {param.name} is 0 or more")
        return number
    return str(value if value is not None else "")


def layers(graph: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """[(where from, settings)], the strongest last."""
    out = []
    mine = defaults_file()
    if mine.is_file():
        out.append(("your defaults", clean(_read(mine), str(mine), waivers=False)))
    project = clean(((graph.get("extra") or {}).get("metadata") or {}).get("drc"), "the project")
    if project.get("extends"):
        path = (Path(graph.get("root") or ".") / project["extends"]).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"the rules file {project['extends']} is not there ({path})")
        out.append((path.name, clean(_read(path), str(path))))
    return [*out, ("the project", project)]


def settings(graph: dict[str, Any]) -> dict[str, Any]:
    """The layers put together: {before_run, rules: {id: {severity, params…, from}}, custom, waivers}."""
    _with_plugins()
    result: dict[str, Any] = {"before_run": "off", "custom": [], "waivers": {},
                              "rules": {r.id: {"severity": r.severity, **{p.name: p.default for p in r.params}, "from": "built-in"} for r in RULES.values()}}
    for where, layer in layers(graph):
        result["before_run"] = layer.get("before_run", result["before_run"])
        for rule_id, change in (layer.get("rules") or {}).items():
            if rule_id not in result["rules"]:
                continue
            result["rules"][rule_id].update(change, **{"from": where})
        for item in layer.get("custom") or []:
            result["custom"] = [c for c in result["custom"] if c["id"] != item["id"]] + [{**item, "origin": where}]        # "from" is a pattern of theirs
        result["waivers"].update(layer.get("waivers") or {})
    return result


def _with_plugins() -> None:
    """The rules of the plugins that are on come into RULES when those are loaded."""
    from ... import plugins
    plugins.active()


def settings_to_keep(graph: dict[str, Any]) -> dict[str, Any]:
    """All that differs from the built-in rules in this project, whichever layer it comes from: waivers stay behind."""
    now = settings(graph)
    rules = {}
    for r in RULES.values():
        plain = {"severity": r.severity, **{p.name: p.default for p in r.params}}
        change = {k: v for k, v in now["rules"][r.id].items() if k != "from" and v != plain[k]}
        if change:
            rules[r.id] = change
    return {"before_run": now["before_run"], "rules": rules, "custom": [{k: v for k, v in item.items() if k != "origin"} for item in now["custom"]]}


def save_defaults(raw: dict[str, Any]) -> Path:
    """Keep rules as the user's own defaults for every project."""
    kept = clean({k: v for k, v in raw.items() if k in ("before_run", "rules", "custom")}, "your defaults")
    path = defaults_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text("# embeddyn: your design rules, used by every project. A project's own settings go over these.\n"
                    + yaml.safe_dump(kept, sort_keys=False, allow_unicode=True), encoding="utf-8")
    part.replace(path)
    return path


# -- the check --------------------------------------------------------------------------------------------------------

def run(graph: dict[str, Any], only: Iterable[str] | None = None) -> dict[str, Any]:
    """{ok, counts, findings: [{key, rule, title, group, severity, text, node, wire, part, waived?}], notes, unused}."""
    from . import custom
    chosen = settings(graph)
    context = Context(copy.deepcopy(graph))
    wanted = set(only) if only is not None else None
    findings: list[dict[str, Any]] = []

    def collect(rule_id: str, title: str, group: str, level: str, make: Callable[[], Iterable[dict[str, Any]]]) -> None:
        if level == "off" or (wanted is not None and rule_id not in wanted):
            return
        try:
            results = list(make())
        except Exception as error:                         # noqa: BLE001 - a broken check is itself a finding
            results = [found(f"this rule could not run: {type(error).__name__}: {error}", "could-not-run", failed=True)]
        for item in results:
            key = "|".join([rule_id, *item.pop("objects")])
            findings.append({"key": key, "rule": rule_id, "title": title, "group": group,
                             **item, "severity": item.get("severity") or level})
    for r in [r for r in RULES.values() if r.id in chosen["rules"]]:
        use = chosen["rules"][r.id]
        collect(r.id, r.title, r.group, use["severity"], lambda r=r, use=use: r.check(context, use))
    for item in chosen["custom"]:
        collect(item["id"], item["title"], "Own rules", item["severity"], lambda item=item: custom.check(context, item))

    seen: dict[str, dict[str, Any]] = {}
    for item in findings:                                  # the same key twice is one finding
        seen.setdefault(item["key"], item)
    findings = list(seen.values())
    for item in findings:
        if item["key"] in chosen["waivers"] and not item.get("failed"):
            item["waived"] = chosen["waivers"][item["key"]]
    rank = {level: k for k, level in enumerate(SEVERITIES)}
    findings.sort(key=lambda f: ("waived" in f, rank[f["severity"]], f["group"], f["rule"], f["text"]))
    counts = {level: sum(1 for f in findings if f["severity"] == level and "waived" not in f) for level in SEVERITIES[:3]}
    counts["waived"] = sum(1 for f in findings if "waived" in f)
    return {"ok": not counts["error"], "counts": counts, "findings": findings, "notes": context.notes,
            "before_run": chosen["before_run"],
            "unused": sorted(set(chosen["waivers"]) - set(seen)) if wanted is None else []}


def describe() -> dict[str, Any]:
    """The rules and own-rule types, for the rule editor."""
    from . import custom
    _with_plugins()
    return {"rules": [{"id": r.id, "title": r.title, "group": r.group, "severity": r.severity, "text": r.text,
                       "params": [{"name": p.name, "default": p.default, "title": p.title, "hint": p.hint} for p in r.params]}
                      for r in RULES.values()],
            "types": custom.describe(), "severities": list(SEVERITIES), "before_run": list(BEFORE_RUN), "defaults_file": str(defaults_file())}


from . import logic, physical  # noqa: E402,F401  - they register their rules
