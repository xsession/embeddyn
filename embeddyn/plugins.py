"""Plugins: parts, workspaces, checks, commands and tools that others add to embeddyn, without changing embeddyn.

A plugin is a folder:

    energy/
      embeddyn-plugin.yaml       id, name, version, what it is; see `read`
      plugin.py                  setup(plugin): registers parts, checks, routes, AI tools, commands, run events
      web/                       its own pages: a workspace in the Lab
      skills/<name>/SKILL.md     recipes for the AI assistant
      boards/ parts/ emulations/ designs/ models/ platforms/ displays/ actuators/ controls/    as in a private library

A plugin is program code and runs with the rights of the user. So embeddyn finds and lists plugins, but runs nothing of one
until the user switched it on. ``plugins.json`` in the data folder keeps which folders are known, which are on, and their
settings. Three more places are looked at: ``$EMBEDDYN_PLUGINS`` (folders that are on: for servers and CI), installed Python
packages with an entry point in the group ``embeddyn.plugins``, and the examples that come with embeddyn.

The code of a plugin is the Python package ``embeddyn_plugin_<id>``: a project names a part of it as
``embeddyn_plugin_energy.parts:Meter``, which works on every computer that has the plugin.
"""
from __future__ import annotations

import functools
import importlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import yaml

log = logging.getLogger(__name__)
API = 1                                                    # the version of what `Plugin` offers; a plugin says which it was made for
MANIFEST = "embeddyn-plugin.yaml"
PACKAGE = "embeddyn_plugin_"
GROUP = "embeddyn.plugins"
FOLDERS = ("boards", "parts", "emulations", "designs", "models", "platforms", "displays", "actuators", "controls")
EVENTS = ("run_started", "run_finished")
KINDS = {"text": str, "number": float, "bool": bool, "file": str, "folder": str}
_ID = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_NAME = re.compile(r"^[a-z][a-z0-9_-]*$")
_MODULE = re.compile(r"^[A-Za-z_]\w*(\.\w+)*$")
# a name with extras and versions, as pip reads it from an index: no option, no address and no file
_WANTED = re.compile(r"^[A-Za-z0-9]([\w.-]*[A-Za-z0-9])?(\[[\w.,\s-]+\])?\s*((===|[<>=!~]=|<|>)\s*[\w.*+!-]+\s*(,\s*(?=[<>=!~])|$))*$")
_lock = threading.RLock()


class PluginError(ValueError):
    """The message says what is wrong with the plugin or its folder."""


@dataclass
class Plugin:
    """A plugin, and what its ``setup(plugin)`` registers with it."""
    id: str
    name: str
    path: Path
    version: str = ""
    description: str = ""
    author: str = ""
    code: str = ""                                         # its Python file, "" without one
    workspace: dict[str, str] = field(default_factory=dict)   # {name, about, page, icon}
    script: str = ""                                       # a JavaScript module of web/ that the Lab's page loads
    packages: dict[str, str] = field(default_factory=dict)  # Python modules it needs, and what pip calls each
    settings: list[dict[str, Any]] = field(default_factory=list)
    source: str = "folder"                                 # folder | environment | package | example
    on: bool = False
    problem: str = ""                                      # why it does not work now
    plants: list[dict[str, Any]] = field(default_factory=list)
    extra_parts: list[dict[str, Any]] = field(default_factory=list)
    starts: list[dict[str, Any]] = field(default_factory=list)
    routes: dict[tuple[str, str], Callable] = field(default_factory=dict)
    tools: dict[str, dict[str, Any]] = field(default_factory=dict)
    rules: dict[str, Any] = field(default_factory=dict)
    commands: dict[str, Callable] = field(default_factory=dict)
    listeners: list[tuple[str, Callable]] = field(default_factory=list)

    @property
    def package(self) -> str:
        return PACKAGE + self.id

    def missing(self) -> list[str]:
        """What pip has to install before the plugin can work."""
        from importlib.util import find_spec
        return [wanted for module, wanted in self.packages.items() if find_spec(module.partition(".")[0]) is None]

    def setting(self, key: str) -> Any:
        """The value of one of its settings (``settings`` in the manifest)."""
        known = next((s for s in self.settings if s["key"] == key), None)
        if known is None:
            raise KeyError(f"{self.id} has no setting {key!r}")
        return (_known()["settings"].get(self.id) or {}).get(key, known["default"])

    def run(self, run_id: str = "") -> Any:
        """A run of this Lab (gui/session.py: names, rows, units, metrics, status), the latest without an id; None when there is none."""
        runs = getattr(_host, "sessions", None) or {}
        return runs.get(run_id) if run_id else next(reversed(list(runs.values())), None)

    # what setup() calls ----------------------------------------------------------------------------------------------
    def part(self, model: str, name: str, *, id: str = "", category: str = "", domain: str = "electrical", icon: str = "box",
             description: str = "") -> None:
        """A part simulated by a Python class: ``model`` is ``file:Class`` of this plugin, as in ``parts:Meter``."""
        module, _, cls = model.partition(":")
        if not cls or not re.fullmatch(r"[A-Za-z_][\w.]*", module):
            raise PluginError(f"the part {name}: model {model!r} must be file:Class, as in parts:Meter")
        self.plants.append({"model": f"{self.package}.{module}:{cls}", "id": f"{self.id}_{_id(id or cls.lower(), 'the part')}", "name": name,
                            "category": category or self.name, "domain": domain, "icon": icon, "description": description})

    def backend(self, model: str, name: str, *, id: str = "", category: str = "", domain: str = "mechanical", icon: str = "box",
                description: str = "") -> None:
        """A simulator of its own: ``model`` is ``file:Class`` of a class made from ``embeddyn.mechatronics.adapters.engine.Engine``.
        It is in the library as a part; placing it is using it."""
        self.part(model, name, id=id, category=category, domain=domain, icon=icon, description=description)
        self.plants[-1]["engine"] = True

    def raw_part(self, part: dict[str, Any]) -> None:
        """A part as the library holds it (gui/parts.py), for what `part` cannot say."""
        self.extra_parts.append({"category": self.name, "ports": [], **part, "id": f"{self.id}_{_id(part.get('id'), 'the part')}"})

    def start(self, doc: dict[str, Any]) -> None:
        """Something to begin with in the mechanism or the system editor: the document that the editor saves."""
        if doc.get("kind") not in ("mechanism", "system"):
            raise PluginError(f"start {doc.get('name')!r}: its kind is mechanism or system")
        self.starts.append(doc)

    def rule(self, id: str, title: str, *, severity: str = "warning", text: str = "") -> Callable:
        """Decorator: a design rule. ``check(context)`` gives findings made with ``embeddyn.mechatronics.drc.found``."""
        from .mechatronics import drc
        drc.severity(severity, f"the rule {id}")
        key = f"plugin.{self.id}.{_id(id, 'the rule')}"

        def add(check: Callable) -> Callable:
            self.rules[key] = drc.Rule(key, title, self.name, severity, text or title, lambda context, use: check(context))
            return check
        return add

    def on_run(self, event: str) -> Callable:
        """Decorator: called with the run (gui/session.py) at ``run_started`` or ``run_finished``. What is put into ``run.metrics`` when it
        has finished is kept with the run."""
        if event not in EVENTS:
            raise PluginError(f"there is no event {event!r}: {', '.join(EVENTS)}")

        def add(call: Callable) -> Callable:
            self.listeners.append((event, call))
            return call
        return add

    def get(self, name: str) -> Callable:
        """Decorator: ``GET /api/plugin/<id>/<name>``. Called with the query as a dict; the answer is JSON, or (bytes, content type)."""
        return self._route("GET", name)

    def post(self, name: str) -> Callable:
        """Decorator: ``POST /api/plugin/<id>/<name>``. Called with the JSON body as a dict."""
        return self._route("POST", name)

    def _route(self, method: str, name: str) -> Callable:
        def add(call: Callable) -> Callable:
            self.routes[method, _id(name, "the route")] = call
            return call
        return add

    def tool(self, description: str, properties: dict[str, Any] | None = None, required: tuple[str, ...] = ()) -> Callable:
        """Decorator: a tool for the AI assistant and the MCP server. Called with the workbench (agents/workbench.py) and the arguments;
        gives a dict. ``properties`` is JSON schema."""
        def add(call: Callable) -> Callable:
            self.tools[f"{self.id}_{_id(call.__name__, 'the tool')}"] = {"description": description, "only": "", "call": call, "schema": {
                "type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}
            return call
        return add

    def command(self, name: str) -> Callable:
        """Decorator: ``embeddyn <id> <name>``, a typer command."""
        def add(call: Callable) -> Callable:
            self.commands[_id(name, "the command")] = call
            return call
        return add

    def as_dict(self) -> dict[str, Any]:
        """For the Lab's Settings and ``embeddyn plugin list``."""
        has = [text for text, count in (("parts", len([p for p in self.plants if not p.get("engine")]) + len(self.extra_parts)),
                                        ("simulators", len([p for p in self.plants if p.get("engine")])), ("checks", len(self.rules)), ("AI tools", len(self.tools)),
                                        ("commands", len(self.commands))) if count for text in [f"{count} {text if count > 1 else text[:-1]}"]]
        has += [f"workspace {self.workspace['name']}"] if self.workspace else []
        has += [name for name in FOLDERS if (self.path / name).is_dir()]
        return {"id": self.id, "name": self.name, "version": self.version, "description": self.description, "author": self.author, "path": str(self.path),
                "source": self.source, "on": self.on, "problem": self.problem, "missing": self.missing(), "has": has, "code": bool(self.code or self.script or self.workspace),
                "page": bool(self.script or self.workspace), "git": (self.path / ".git").exists(),
                "settings": [{**s, "value": self.setting(s["key"])} for s in self.settings]}


def _id(value: Any, what: str) -> str:
    if not _NAME.match(str(value or "")):
        raise PluginError(f"{what}: {value!r} must be lower case letters, digits, - and _, starting with a letter")
    return str(value)


# -- what is known -----------------------------------------------------------------------------------------------------
def data_dir() -> Path:
    from .local.config import LocalConfig
    return LocalConfig.from_env().data_dir


def _known() -> dict[str, Any]:
    try:
        raw = json.loads((data_dir() / "plugins.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    kept = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
    return {"paths": [str(p) for p in raw.get("paths") or []], "on": [str(p) for p in raw.get("on") or []], "settings": kept}


def _remember(known: dict[str, Any]) -> None:
    path = data_dir() / "plugins.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps(known, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def _inside(folder: Path, name: str, what: str) -> str:
    """A file of the plugin as the manifest names it; refused when it is not there or leads out of the folder."""
    file = (folder / name).resolve()
    if folder.resolve() not in file.parents or not file.is_file():
        raise PluginError(f"{MANIFEST}: {what} {name!r} is not in the plugin")
    return name


def read(path: Path, source: str = "folder") -> Plugin:
    """The plugin in a folder, from its manifest alone: none of its code runs."""
    path = Path(path).expanduser().resolve()
    manifest = path / MANIFEST
    try:
        raw = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PluginError(f"{path}: no {MANIFEST} there" + ("" if path.is_dir() else " (the folder does not exist)")) from None
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise PluginError(f"{manifest}: {error}") from None
    if not isinstance(raw, dict):
        raise PluginError(f"{manifest}: a mapping is expected")
    unknown = sorted(set(map(str, raw)) - {"id", "name", "version", "description", "author", "api", "code", "workspace", "script", "packages", "settings"})
    if unknown:
        raise PluginError(f"{manifest}: unknown: {', '.join(unknown)}")
    plugin_id = str(raw.get("id") or "")
    if not _ID.match(plugin_id):
        raise PluginError(f"{manifest}: its id {plugin_id!r} must be 2 to 40 lower case letters, digits and _, starting with a letter")
    if raw.get("api", API) != API:
        raise PluginError(f"{manifest}: made for version {raw['api']} of the plugin interface; this embeddyn has version {API}")
    made = Plugin(plugin_id, str(raw.get("name") or plugin_id), path, str(raw.get("version") or ""), " ".join(str(raw.get("description") or "").split()),
                  str(raw.get("author") or ""), source=source, packages=_wanted(manifest, raw.get("packages") or []))
    code = raw.get("code") or ("plugin.py" if (path / "plugin.py").is_file() else "")
    if code:
        made.code = _inside(path, str(code), "code")
        if not re.fullmatch(r"[A-Za-z_]\w*\.py", made.code):
            raise PluginError(f"{manifest}: code {code!r} must be a .py file directly in the plugin's folder")
    if raw.get("script"):
        _inside(path / "web", str(raw["script"]), "script")
        made.script = str(raw["script"])
    if raw.get("workspace"):
        given = raw["workspace"]
        if not isinstance(given, dict):
            raise PluginError(f"{manifest}: workspace is a mapping with name, about, page and icon")
        page = str(given.get("page") or "index.html")
        _inside(path / "web", page, "the workspace's page")
        icon = str(given.get("icon") or "")
        if icon:
            _inside(path / "web", icon, "the workspace's icon")
        made.workspace = {"name": str(given.get("name") or made.name), "about": str(given.get("about") or made.description), "page": page, "icon": icon}
    for row in raw.get("settings") or []:
        kind = str(row.get("kind") or "text") if isinstance(row, dict) else ""
        if kind not in KINDS or not _NAME.match(str(row.get("key") or "")):
            raise PluginError(f"{manifest}: a setting has a key and a kind ({', '.join(KINDS)}): {row!r}")
        default = row.get("default", {"number": 0.0, "bool": False}.get(kind, ""))
        made.settings.append({"key": row["key"], "title": str(row.get("title") or row["key"]), "kind": kind, "default": _value(kind, default, row["key"]),
                              "hint": str(row.get("hint") or "")})
    return made


def _wanted(manifest: Path, rows: Any) -> dict[str, str]:
    """packages: [scipy, {cv2: opencv-python>=4.8}]: the module, and what pip calls it where that is another name."""
    found: dict[str, str] = {}
    for row in rows if isinstance(rows, list) else [rows]:
        for module, wanted in (row.items() if isinstance(row, dict) else [(row, str(row).partition(".")[0])]):
            if not _MODULE.match(str(module)) or not _WANTED.match(str(wanted)):
                raise PluginError(f"{manifest}: packages has the name of a Python module, or module: name for pip, as in cv2: opencv-python>=4.8, not {row!r}")
            found[str(module)] = str(wanted)
    return found


def _value(kind: str, value: Any, key: str) -> Any:
    if kind == "bool":
        if not isinstance(value, bool):
            raise PluginError(f"{key} is true or false, not {value!r}")
        return value
    try:
        made = KINDS[kind](value)
    except (TypeError, ValueError):
        raise PluginError(f"{key}: {value!r} is not a {kind}") from None
    if kind == "number" and not abs(made) < float("inf"):
        raise PluginError(f"{key}: {value!r} is not a number")
    return made


def _packages() -> list[Path]:
    """Plugins that were installed with pip: the entry point names the Python package whose folder has the manifest."""
    from importlib.metadata import entry_points
    from importlib.util import find_spec
    out = []
    for entry in entry_points(group=GROUP):
        try:
            spec = find_spec(entry.value.partition(":")[0])           # finds it; a top-level package is not run by that
            if spec and spec.origin:
                out.append(Path(spec.origin).resolve().parent)
        except (ImportError, ValueError) as error:
            log.warning("the plugin %s cannot be found: %s", entry.name, error)
    return out


def _examples() -> list[Path]:
    from .mechatronics.devboards import EXAMPLES
    return [m.parent for m in sorted((EXAMPLES / "plugins").glob(f"*/{MANIFEST}"))]


def found() -> list[Plugin]:
    """Every plugin embeddyn knows, on or off, from the manifests alone. One that cannot be used says why in ``problem``."""
    known = _known()
    given = [p for p in os.environ.get("EMBEDDYN_PLUGINS", "").split(os.pathsep) if p]
    places = [*((Path(p), "environment") for p in given), *((Path(p), "folder") for p in known["paths"]),
              *((p, "package") for p in _packages()), *((p, "example") for p in _examples())]
    out: list[Plugin] = []
    seen: set[Path] = set()
    for path, source in places:
        path = path.expanduser().resolve()
        if path in seen:
            continue
        seen.add(path)
        try:
            one = read(path, source)
            other = next((x for x in out if x.id == one.id), None)
            if other:
                one.problem = f"{other.path} has the id {one.id} too"
        except PluginError as error:
            one = Plugin(path.name, path.name, path, source=source, problem=str(error))
        one.on = (source == "environment" or str(path) in known["on"]) and not one.problem
        out.append(one)
    return out


# -- the ones that are on ----------------------------------------------------------------------------------------------
_active: list[Plugin] | None = None
_host: Any = None                                          # the Lab's state (gui/server.py), inside a Lab


def hosted(state: Any) -> None:
    global _host
    _host = state


def active() -> list[Plugin]:
    """The plugins that are on, loaded. One whose code fails is there with its ``problem`` and nothing else."""
    global _active
    with _lock:
        if _active is None:
            _active = []                                   # what a plugin asks of embeddyn while it loads must not load it again
            if not os.environ.get("EMBEDDYN_NO_PLUGINS"):
                done = []
                for one in found():
                    if one.on:
                        done.append(_load(one))
                        _active = [p for p in done if not p.problem]
                _active = done
                _register()
        return list(_active)


def working() -> list[Plugin]:
    return [p for p in active() if not p.problem]


def reload() -> list[Plugin]:
    """Forget the loaded plugins and load the ones that are on again, with their code as it is now."""
    global _active
    with _lock:
        for name in [n for n in sys.modules if n.startswith(PACKAGE)]:
            del sys.modules[name]
        importlib.invalidate_caches()
        _active = None
        return active()


def _load(one: Plugin) -> Plugin:
    empty = {"plants": [], "extra_parts": [], "starts": [], "routes": {}, "tools": {}, "rules": {}, "commands": {}, "listeners": []}
    try:
        missing = one.missing()
        if missing:
            raise PluginError(f"needs the Python package{'s' if len(missing) > 1 else ''} {', '.join(missing)}")
        package = types.ModuleType(one.package)
        package.__path__ = [str(one.path)]                 # so its files import each other, and a project can name a class of it
        sys.modules[one.package] = package
        if one.code:
            module = importlib.import_module(f"{one.package}.{one.code[:-3]}")
            setup = getattr(module, "setup", None)
            if not callable(setup):
                raise PluginError(f"{one.code} has no function setup(plugin)")
            setup(one)
    except (Exception, SystemExit) as error:               # noqa: BLE001 - a broken plugin must not take embeddyn along
        log.warning("the plugin %s does not work: %s", one.id, error, exc_info=log.isEnabledFor(logging.DEBUG))
        one.problem = str(error) if isinstance(error, PluginError) else f"{type(error).__name__}: {error}"
        for name, value in empty.items():
            setattr(one, name, value)
    return one


def _register() -> None:
    """The design rules live in a table of drc."""
    from .mechatronics import drc
    kept = {k: v for k, v in drc.RULES.items() if not k.startswith("plugin.")}
    for one in _active or []:
        kept.update(one.rules)
    drc.RULES.clear()
    drc.RULES.update(kept)


def needed_for(module: str) -> None:
    """Before ``embeddyn_plugin_x.y`` is imported: load the plugins, and say which one is missing."""
    top = module.partition(".")[0]
    if not top.startswith(PACKAGE):
        return
    active()
    if top not in sys.modules or any(p.package == top and p.problem for p in active()):
        wanted = top.removeprefix(PACKAGE)
        one = next((p for p in active() if p.id == wanted), None) or next((p for p in found() if p.id == wanted), None)
        raise PluginError(f"this needs the plugin {wanted}, which " + ("does not work: " + one.problem if one and one.problem else
                          f"is switched off (Settings > Plugins, or embeddyn plugin on {wanted})" if one else "is not here: add it in Settings > Plugins"))


def libraries() -> list[Any]:
    """The plugins that bring boards, parts and so on, as read-only libraries (mechatronics/libraries.py)."""
    from .mechatronics.libraries import Library
    return [Library(f"plugin-{p.id}", p.name, p.path, plugin=True) for p in working() if any((p.path / name).is_dir() for name in FOLDERS)]


def parts() -> list[dict[str, Any]]:
    """The parts the plugins registered, as the part library holds them."""
    from .mechatronics.gui.parts import _plant_part
    out = []
    for one in working():
        for p in one.plants:
            try:
                made = _plant_part(p["model"], p["id"], p["name"], p["category"], p["domain"], p["icon"], p["description"])
                for port in made["ports"]:                 # a class may name its units: units = {"power": "W"}
                    port["unit"] = _units(p["model"]).get(port["name"], port["unit"])
                out.append({**made, "plugin": one.id})
            except Exception as error:                     # noqa: BLE001 - the library must load without it
                log.warning("the part %s of the plugin %s does not load: %s", p["name"], one.id, error)
        out += [{**json.loads(json.dumps(p)), "plugin": one.id} for p in one.extra_parts]
    return out


def _units(model: str) -> dict[str, str]:
    from .mechatronics.adapters.python_model import load_plant_class
    units = getattr(load_plant_class(model), "units", None)
    return units if isinstance(units, dict) else {}


def starts(kind: str) -> list[dict[str, Any]]:
    return [json.loads(json.dumps(doc)) for p in working() for doc in p.starts if doc["kind"] == kind]


def skills() -> dict[str, Path]:
    """{name: SKILL.md} of the plugins; one that embeddyn has too gets the plugin's id in front."""
    from .agents.workbench import SKILLS
    out: dict[str, Path] = {}
    for one in working():
        for file in sorted((one.path / "skills").glob("*/SKILL.md")):
            name = file.parent.name
            out[f"{one.id}-{name}" if name in out or (SKILLS / name).is_dir() else name] = file
    return out


def tools() -> dict[str, dict[str, Any]]:
    return {name: tool for p in working() for name, tool in p.tools.items()}


def tell(event: str, run: Any) -> None:
    """A run started or finished. What fails in a plugin goes into the run's log."""
    for one in working():
        for name, call in one.listeners:
            if name == event:
                try:
                    call(run)
                except Exception as error:                 # noqa: BLE001
                    run.log.append(f"plugin {one.name}: {type(error).__name__}: {error}")


def answer(method: str, path: str, given: dict[str, Any]) -> Any:
    """``/api/plugin/<id>/<name>``. LookupError when there is no such plugin or route."""
    plugin_id, _, name = path.partition("/")
    one = next((p for p in working() if p.id == plugin_id), None)
    if one is None:
        raise LookupError(f"no plugin {plugin_id!r} is on")
    call = one.routes.get((method, name))
    if call is None:
        raise LookupError(f"the plugin {plugin_id} has no {method} {name!r}")
    return call(given)


def web_file(path: str) -> Path:
    """``/plugin/<id>/<file>``: a file of the plugin's web folder, nothing else of it."""
    plugin_id, _, name = path.partition("/")
    one = next((p for p in working() if p.id == plugin_id), None)
    folder = (one.path / "web").resolve() if one else None
    file = (folder / name).resolve() if folder else None
    if file is None or folder not in file.parents or not file.is_file():
        raise LookupError(f"no file {path!r}")
    return file


def commands(app: Any, argv: list[str] | None = None) -> None:
    """Add ``embeddyn <id> <command>`` of the plugins to the program's typer app. Not for ``embeddyn plugin …``, which must
    work when a plugin does not."""
    import typer
    argv = sys.argv[1:] if argv is None else argv
    if "plugin" in argv[:3] or not any(p.on for p in found()):
        return
    taken = {g.name or (g.typer_instance.info.name if g.typer_instance else "") for g in app.registered_groups}
    taken |= {c.name or c.callback.__name__.replace("_", "-") for c in app.registered_commands}
    for one in working():
        if not one.commands:
            continue
        if one.id in taken:
            log.warning("the commands of the plugin %s are left out: embeddyn has its own `%s`", one.id, one.id)
            continue
        group = typer.Typer(name=one.id, help=one.description or one.name, no_args_is_help=True)
        group.callback()(lambda: None)                     # also with a single command its name is typed
        for name, call in one.commands.items():
            group.command(name)(call)
        app.add_typer(group)


# -- what the user does ------------------------------------------------------------------------------------------------
def find(name: str) -> Plugin:
    """By id, name or folder; also one that cannot be used now."""
    here = Path(name).expanduser().resolve()
    for one in found():
        if name in (one.id, one.name) or here == one.path:
            return next((p for p in active() if p.path == one.path), one)
    raise PluginError(f"no plugin called {name!r}")


def _change(change: Callable[[dict[str, Any]], None]) -> None:
    with _lock:
        known = _known()
        change(known)
        _remember(known)
        reload()


def add(path: Path) -> Plugin:
    """Remember the plugin in a folder. It stays off."""
    one = read(path)
    other = next((x for x in found() if x.id == one.id and x.path != one.path), None)
    if other:
        raise PluginError(f"{other.path} has the id {one.id} already")
    _change(lambda known: known["paths"].append(str(one.path)) if str(one.path) not in known["paths"] else None)
    return find(str(one.path))


def clone(url: str, path: Path | None = None) -> Plugin:
    """Get a plugin from its git repository, with the user's own git access. It stays off."""
    if not shutil.which("git"):
        raise PluginError("git is not installed")
    if url.startswith("-") or url.startswith("ext::"):
        raise PluginError(f"{url}: not a repository address")
    name = re.sub(r"\.git$", "", re.split(r"[/:\\]", url.rstrip("/\\"))[-1]) or "plugin"
    path = Path(path).expanduser().resolve() if path else data_dir() / "plugins" / name
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise PluginError(f"{path} exists and is not empty")
    path.parent.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(["git", "clone", "-q", "--", url, str(path)], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise PluginError(f"git could not clone {url}: {(done.stderr or '').strip()[-400:]}")
    return add(path)


def switch(name: str, on: bool) -> Plugin:
    """Switch a plugin on (from now on its code runs) or off."""
    one = find(name)
    if one.source == "environment" and not on:
        raise PluginError(f"{one.name} is on because $EMBEDDYN_PLUGINS names it: take it out there")
    if on and not one.on and one.problem:
        raise PluginError(f"{one.name} cannot be used: {one.problem}")

    def change(known: dict[str, Any]) -> None:
        known["on"] = [p for p in known["on"] if p != str(one.path)] + ([str(one.path)] if on else [])
    _change(change)
    return find(str(one.path))


def install(name: str, note: Callable[[str], None] | None = None) -> Plugin:
    """Let pip install what the plugin needs into the Python that runs embeddyn. Packages that are there keep their versions."""
    from .mechatronics.gui import provision
    one = find(name)
    wanted = one.missing()
    if not wanted:
        return one
    if getattr(sys, "frozen", False):
        raise PluginError(f"{one.name} needs {', '.join(wanted)}. This embeddyn is a finished program that takes no more packages: use embeddyn from pip or from its repository")
    lines: list[str] = []
    try:
        provision.run(f"plugin-{one.id}", one.name, provision.pip_install(sys.executable, wanted), lines, note)
    except provision.SetupFailed as error:
        raise PluginError(str(error)) from None
    importlib.invalidate_caches()
    if still := one.missing():
        raise PluginError(f"pip installed what {one.name} asks for, but {', '.join(still)} cannot be found: the names in its {MANIFEST} do not fit")
    if one.on:
        reload()
    return find(str(one.path))


def forget(name: str) -> Path:
    """Stop using a plugin. Its folder stays as it is."""
    one = find(name)
    if one.source != "folder":
        raise PluginError(f"{one.name} " + {"environment": "comes from $EMBEDDYN_PLUGINS: take it out there", "package": "was installed with pip: pip uninstall removes it",
                                            "example": "comes with embeddyn: switch it off instead"}[one.source])

    def change(known: dict[str, Any]) -> None:
        for key in ("paths", "on"):
            known[key] = [p for p in known[key] if Path(p).expanduser().resolve() != one.path]
    _change(change)
    return one.path


def update(name: str) -> str:
    """Get what its author pushed (git pull, fast-forward only) and load it."""
    one = find(name)
    if not (one.path / ".git").exists():
        raise PluginError(f"{one.name} is not a git repository: there is nothing to update from")
    done = subprocess.run(["git", "-C", str(one.path), "pull", "--ff-only", "-q"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise PluginError(f"git could not update {one.name}: {(done.stderr or done.stdout or '').strip()[-400:]}")
    reload()
    now = find(str(one.path))
    return f"{now.name} is at version {now.version}" if now.version != one.version else f"{now.name} is up to date"


def save_settings(name: str, values: dict[str, Any]) -> Plugin:
    one = find(name)
    known = {s["key"]: s for s in one.settings}
    unknown = sorted(set(values) - set(known))
    if unknown:
        raise PluginError(f"{one.name} has no setting {', '.join(unknown)}")
    clean = {k: _value(known[k]["kind"], v, known[k]["title"]) for k, v in values.items()}
    _change(lambda kept: kept["settings"].update({one.id: {**(kept["settings"].get(one.id) or {}), **clean}}))
    return find(str(one.path))


def listing() -> list[dict[str, Any]]:
    loaded = {p.path: p for p in active()}
    return [loaded.get(p.path, p).as_dict() for p in found()]


def check(path: Path) -> list[str]:
    """What is wrong with the plugin in a folder, for its author and for CI. Runs its code, in this process."""
    one = read(path)
    if any(p.package == one.package for p in active()) and find(one.id).path != one.path:
        return [f"another plugin with the id {one.id} is on: switch it off first"]
    before = {n: m for n, m in sys.modules.items() if n.partition(".")[0] == one.package}
    for name in before:
        del sys.modules[name]
    wrong: list[str] = []
    try:
        _load(one)
        if one.problem:
            return [one.problem]
        from .mechatronics.gui.parts import _plant_part
        for p in one.plants:
            try:
                needed = importlib.import_module(p["model"].partition(":")[0])
                cls = getattr(needed, p["model"].partition(":")[2])
                cls()
                if p.get("engine"):
                    from .mechatronics.adapters.engine import Engine
                    if not issubclass(cls, Engine) or cls.step is Engine.step:
                        raise PluginError("it must be made from embeddyn.mechatronics.adapters.engine.Engine and have a step")
                _plant_part(p["model"], p["id"], p["name"], p["category"], p["domain"], p["icon"], p["description"])
            except Exception as error:                     # noqa: BLE001
                wrong.append(f"the part {p['name']}: {type(error).__name__}: {error}")
        ids = [p["id"] for p in [*one.plants, *one.extra_parts]]
        wrong += [f"two parts have the id {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
        for file in sorted((one.path / "skills").glob("*/SKILL.md")):
            if not re.match(r"---\n(?=.*^description: \S).*?\n---\n", file.read_text(encoding="utf-8"), re.S | re.M):
                wrong.append(f"{file.relative_to(one.path)}: it must begin with --- name and description ---")
        if any((one.path / name).is_dir() for name in ("boards", "parts", "designs")):
            from .mechatronics import libraries as private
            wrong += [f"{row['item']}: {row['message']}" for row in private.check(private.Library(f"plugin-{one.id}", one.name, one.path, plugin=True)) if row["level"] == "error"]
    finally:
        for name in [n for n in sys.modules if n.partition(".")[0] == one.package]:
            del sys.modules[name]
        sys.modules.update(before)
    return wrong


# -- a new one ---------------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _template() -> dict[str, str]:
    folder = Path(__file__).resolve().parent / "templates" / "plugin"
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8") for p in sorted(folder.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


def new(path: Path, name: str = "") -> Plugin:
    """Write a small working plugin into an empty folder, and know it. It stays off."""
    path = Path(path).expanduser().resolve()
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise PluginError(f"{path} exists and is not empty")
    name = " ".join(name.split()) or path.name
    made = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    plugin_id = (made if re.match(r"[a-z]", made) else f"plugin_{made}".rstrip("_"))[:40]
    if len(plugin_id) < 2:
        plugin_id = f"plugin_{plugin_id}"
    other = next((x for x in found() if x.id == plugin_id), None)
    if other:
        raise PluginError(f"{other.path} has the id {plugin_id} already: choose another name")
    for file, text in _template().items():
        target = path / file.replace("ID", plugin_id).removesuffix(".tmpl")
        target.parent.mkdir(parents=True, exist_ok=True)
        plain = name.replace("\\", "").replace('"', "'").replace("<", "").replace(">", "")
        target.write_text(text.replace("@ID@", plugin_id).replace("@NAME@", plain), encoding="utf-8")
    return add(path)
