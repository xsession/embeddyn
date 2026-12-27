"""Private libraries: a company's own boards, parts and designs, kept outside embeddyn.

A library is a folder, as a rule a private git repository of its own:

    acme-boards/
      embeddyn-library.yaml      name and id
      boards/<id>/board.yaml     boards, with their photo and firmware (boardkit)
      parts/<id>.json, .py       parts of the component builder
      designs/**/*.yaml          Lab projects
      models/*.cs                Renode models of your own, compiled for the boards that use them
      platforms/*.repl           Renode platforms of your own chips

embeddyn only remembers where the folder is (``libraries.json`` in the Studio's data folder, and ``$EMBEDDYN_LIBRARIES``).
Nothing of a library is copied into embeddyn, and a library inside an embeddyn checkout is refused."""
from __future__ import annotations

import copy
import json
import logging
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

log = logging.getLogger(__name__)
MANIFEST = "embeddyn-library.yaml"
FOLDERS = ("boards", "parts", "designs", "models", "platforms")
_ID = re.compile(r"^[a-z][a-z0-9_-]*$")
_lock = threading.RLock()

_README = """# {name}

Boards, parts and designs for [embeddyn](https://github.com/xsession/embeddyn)'s Lab. Keep this repository private: it holds
company designs.

| Folder | What is in it |
| --- | --- |
| `boards/` | a folder for each board: `board.yaml`, photo, firmware |
| `parts/` | parts made in the Lab's component builder |
| `designs/` | Lab projects |
| `models/` | Renode models (`.cs`) the boards use |
| `platforms/` | Renode platforms (`.repl`) of chips Renode does not have |

On another computer:

    git clone <this repository> && embeddyn mechatronics library add <the folder>

Check everything, for example in CI:

    embeddyn mechatronics library check <the folder> --run
"""
_IGNORE = """# made by embeddyn from board.yaml, for the computer it runs on
/boards/*/*.resc
/boards/*/*.repl
/boards/*/board.glb
__pycache__/
"""
_ATTRIBUTES = "* text=auto\n*.elf binary\n*.hex -text\n*.bin binary\n"


class LibraryError(ValueError):
    """The message says what is wrong with the library or its folder."""


@dataclass(frozen=True)
class Library:
    id: str
    name: str
    path: Path
    default: bool = False                                  # new boards and parts go here
    problem: str = ""                                      # why it cannot be used now (a drive that is not there)
    plugin: bool = False                                   # the folders of a plugin (embeddyn/plugins.py): used, never written to

    def folder(self, what: str) -> Path:
        return self.path / what

    def designs(self) -> list[Path]:
        """Its Lab projects: the yaml files under designs/ that declare signals or instances."""
        found = []
        for path in sorted(p for suffix in ("*.yaml", "*.yml") for p in self.folder("designs").rglob(suffix)):
            try:
                raw = yaml.safe_load(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, yaml.YAMLError):
                continue
            if isinstance(raw, dict) and any(key in raw for key in ("instances", "simulators", "signals")):
                found.append(path)
        return found

    def as_dict(self) -> dict[str, Any]:
        boards = len(list(self.folder("boards").glob("*/board.yaml"))) if not self.problem else 0
        return {"id": self.id, "name": self.name, "path": str(self.path), "default": self.default, "problem": self.problem,
                "boards": boards, "parts": len(list(self.folder("parts").glob("*.json"))) if not self.problem else 0,
                "designs": len(self.designs()) if not self.problem else 0}


# -- where they are ----------------------------------------------------------------------------------------------------
def _registry() -> Path:
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "libraries.json"


def _known() -> dict[str, Any]:
    try:
        raw = json.loads(_registry().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    return {"paths": [str(p) for p in raw.get("paths") or []], "default": str(raw.get("default") or "")}


def _remember(known: dict[str, Any]) -> None:
    path = _registry()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".new")
    temporary.write_text(json.dumps(known, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def read(path: Path, default: bool = False) -> Library:
    """The library in a folder; LibraryError when it is none."""
    path = Path(path).expanduser().resolve()
    manifest = path / MANIFEST
    try:
        raw = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise LibraryError(f"{path}: no {MANIFEST} there" + ("" if path.is_dir() else " (the folder does not exist)")) from None
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise LibraryError(f"{manifest}: {error}") from None
    library_id = str((raw or {}).get("id") or "") if isinstance(raw, dict) else ""
    if not _ID.match(library_id):
        raise LibraryError(f"{manifest}: its id {library_id!r} must be lower case letters, digits, - and _, starting with a letter")
    return Library(library_id, str(raw.get("name") or library_id), path, default)


def libraries(usable: bool = True, plugins: bool = True) -> list[Library]:
    """The libraries embeddyn knows. ``usable=False``: also the ones that cannot be read now, with their ``problem``. Last the
    folders of the plugins that are on; ``plugins=False`` where a library is chosen, changed or saved to."""
    known = _known()
    paths = [p for p in os.environ.get("EMBEDDYN_LIBRARIES", "").split(os.pathsep) if p] + known["paths"]
    out: dict[str, Library] = {}
    seen: set[Path] = set()
    for text in paths:
        path = Path(text).expanduser().resolve()
        if path in seen:
            continue
        seen.add(path)
        try:
            library = read(path, str(path) == known["default"])
            if library.id in out:
                raise LibraryError(f"{out[library.id].path} has the id {library.id} too")
        except LibraryError as error:
            if not usable:
                out[str(path)] = Library(path.name, path.name, path, str(path) == known["default"], str(error))
            continue
        out[library.id] = library
    if plugins:
        from .. import plugins as added
        for library in added.libraries():
            out.setdefault(library.id, library)
    return list(out.values())


def find(name: str) -> Library:
    """By id, name or folder."""
    for library in libraries(plugins=False):
        if name in (library.id, library.name) or Path(name).expanduser().resolve() == library.path:
            return library
    if (Path(name).expanduser() / MANIFEST).is_file():
        return read(Path(name))
    known = libraries(plugins=False)
    if name in (x.id for x in libraries()):
        raise LibraryError(f"{name.removeprefix('plugin-')} is a plugin: what it brings is not changed here")
    raise LibraryError(f"no library called {name!r}" + (f" (known: {', '.join(x.id for x in known)})" if known else ": make one with `library new`"))


def default() -> Library | None:
    return next((library for library in libraries(plugins=False) if library.default), None)


def around(path: Path) -> Library | None:
    """The library a file or folder is in, known or not."""
    path = Path(path).resolve()
    for folder in (path, *path.parents):
        if (folder / MANIFEST).is_file():
            try:
                return read(folder)
            except LibraryError:
                return None
    return None


def _checkout(path: Path) -> Path | None:
    """The embeddyn source tree a folder is in."""
    return next((folder for folder in (path, *path.parents) if (folder / "embeddyn" / "mechatronics" / "libraries.py").is_file()), None)


def _outside(path: Path) -> None:
    inside = _checkout(path)
    package = Path(__file__).resolve().parents[1]
    if inside or package in (path, *path.parents):
        raise LibraryError(f"{path} is inside embeddyn itself ({inside or package}): private designs would end up in its repository. "
                           "Choose a folder outside it")


# -- making and forgetting ---------------------------------------------------------------------------------------------
def slug(name: str) -> str:
    made = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return made if re.match(r"[a-z]", made) else f"library-{made}".rstrip("-")


def new(path: Path, name: str = "", library_id: str = "", git: bool = True, make_default: bool = False) -> Library:
    """Start a library in a folder (made when it is not there; files that are in it stay) and remember it."""
    path = Path(path).expanduser().resolve()
    _outside(path)
    if (path / MANIFEST).exists():
        raise LibraryError(f"{path} already is a library: add it instead")
    if path.is_file():
        raise LibraryError(f"{path} is a file")
    name = name.strip() or path.name
    library_id = library_id or slug(name)
    if not _ID.match(library_id):
        raise LibraryError(f"the id {library_id!r}: use lower case letters, digits, - and _, starting with a letter")
    taken = next((x for x in libraries(plugins=False) if x.id == library_id), None)
    if taken:
        raise LibraryError(f"{taken.path} has the id {library_id} already: choose another name or id")
    for folder in FOLDERS:
        (path / folder).mkdir(parents=True, exist_ok=True)
        if not any((path / folder).iterdir()):
            (path / folder / ".gitkeep").write_text("", encoding="utf-8")
    texts = {MANIFEST: "# A library of embeddyn: boards, parts and designs kept outside of it.\n"
                       + yaml.safe_dump({"id": library_id, "name": name}, sort_keys=False, allow_unicode=True),
             "README.md": _README.format(name=name), ".gitignore": _IGNORE, ".gitattributes": _ATTRIBUTES}
    for file, text in texts.items():
        if not (path / file).exists():
            (path / file).write_text(text, encoding="utf-8")
    if git and shutil.which("git") and not _git(path, "rev-parse", "--is-inside-work-tree"):
        subprocess.run(["git", "-C", str(path), "init", "-q"], check=False, capture_output=True)
    return add(path, make_default)


def add(path: Path, make_default: bool = False) -> Library:
    """Remember a library that exists."""
    library = read(path)
    _outside(library.path)
    with _lock:
        known = _known()
        clash = next((x for x in libraries(plugins=False) if x.id == library.id and x.path != library.path), None)
        if clash:
            raise LibraryError(f"{clash.path} has the id {library.id} too: change one in its {MANIFEST}")
        if str(library.path) not in known["paths"]:
            known["paths"].append(str(library.path))
        if make_default:
            known["default"] = str(library.path)
        _remember(known)
    return read(library.path, make_default or known["default"] == str(library.path))


def clone(url: str, path: Path | None = None, make_default: bool = False) -> Library:
    """Get a library from its git repository, with the user's own git access."""
    if not shutil.which("git"):
        raise LibraryError("git is not installed")
    if url.startswith("-") or url.startswith("ext::"):
        raise LibraryError(f"{url}: not a repository address")
    name = re.sub(r"\.git$", "", re.split(r"[/:\\]", url.rstrip("/\\"))[-1]) or "library"
    path = Path(path).expanduser().resolve() if path else _registry().parent / "libraries" / name
    _outside(path)
    if path.exists() and any(path.iterdir()):
        raise LibraryError(f"{path} exists and is not empty")
    path.parent.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(["git", "clone", "-q", "--", url, str(path)], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise LibraryError(f"git could not clone {url}: {(done.stderr or '').strip()[-400:]}")
    if not (path / MANIFEST).is_file():
        raise LibraryError(f"{path}: cloned, but it has no {MANIFEST}. To make it a library: `library new {path}`")
    return add(path, make_default)


def forget(name: str) -> Path:
    """Stop using a library. Its folder stays as it is."""
    with _lock:
        known = _known()
        path = next((x.path for x in libraries(usable=False, plugins=False) if name in (x.id, x.name) or Path(name).expanduser().resolve() == x.path), None)
        if path is None:
            raise LibraryError(f"no library called {name!r}")
        stay = [p for p in known["paths"] if Path(p).expanduser().resolve() != path]
        if len(stay) == len(known["paths"]):
            raise LibraryError(f"{path} comes from $EMBEDDYN_LIBRARIES: take it out there")
        _remember({"paths": stay, "default": "" if known["default"] == str(path) else known["default"]})
    return path


def use(name: str) -> Library | None:
    """Where new boards and parts are saved: a library, or "" for the personal folders."""
    with _lock:
        library = find(name) if name else None
        if library is not None:
            return add(library.path, make_default=True)
        _remember({**_known(), "default": ""})
        return None


# -- git ---------------------------------------------------------------------------------------------------------------
def _git(path: Path, *arguments: str) -> str:
    """What a git command says, "" when it fails."""
    try:
        done = subprocess.run(["git", "-C", str(path), *arguments], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def state(library: Library) -> dict[str, Any]:
    """Its repository: {git, branch, remote, changed, ahead}."""
    if not _git(library.path, "rev-parse", "--is-inside-work-tree"):
        return {"git": False}
    ahead = _git(library.path, "rev-list", "--count", "@{u}..HEAD")
    changed = _git(library.path, "status", "--porcelain", "--", ".")
    remote = _git(library.path, "config", "--get", "remote.origin.url")
    return {"git": True, "branch": _git(library.path, "branch", "--show-current"), "remote": re.sub(r"(?<=//)[^/@]+@", "", remote),
            "changed": len(changed.splitlines()), "ahead": int(ahead) if ahead.isdigit() else None}


def update(library: Library) -> str:
    """Get what others pushed (fast-forward only: nothing of yours is merged or lost)."""
    if not _git(library.path, "rev-parse", "--is-inside-work-tree"):
        raise LibraryError(f"{library.path} is not a git repository")
    done = subprocess.run(["git", "-C", str(library.path), "pull", "--ff-only"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise LibraryError(f"git could not update {library.name}: {(done.stderr or done.stdout).strip()[-400:]}")
    return done.stdout.strip().splitlines()[-1] if done.stdout.strip() else "up to date"


# -- Renode models and platforms of one's own --------------------------------------------------------------------------
def models_for(text: str, folder: Path) -> list[Path]:
    """The .cs files with the model classes a platform text uses: of the board's folder, its library, then the others."""
    used = set(re.findall(r"^\s*\w+\s*:\s*(?:\w+\.)*(\w+)\s*(?:@|$)", text, re.M))
    if not used:
        return []
    own = around(folder)
    places = [Path(folder), *([own.folder("models")] if own else []), *(x.folder("models") for x in libraries() if not own or x.path != own.path)]
    found: dict[str, Path] = {}
    for k, place in enumerate(places):
        for path in sorted(place.glob("*.cs") if k == 0 else place.rglob("*.cs")):
            source = path.read_text(encoding="utf-8-sig", errors="replace")
            for name in re.findall(r"^\s*public\s+(?:(?:sealed|partial|abstract)\s+)*class\s+(\w+)", source, re.M):
                if name in used:
                    found.setdefault(name, path.resolve())
    return list(dict.fromkeys(found[name] for name in sorted(found)))


def platform_files() -> dict[str, Path]:
    """The libraries' own chips: ``library/<library>/<name>`` -> file."""
    return {f"library/{library.id}/{path.relative_to(library.folder('platforms')).with_suffix('').as_posix()}": path
            for library in libraries() for path in sorted(library.folder("platforms").rglob("*.repl"))}


# -- putting things in -------------------------------------------------------------------------------------------------
def _copy_board(source: Path, library: Library, overwrite: bool) -> Path:
    from .boardkit import spec
    target = library.folder("boards") / source.name
    if target.resolve() == source.resolve():
        return target
    if (target / spec.FILE).exists() and not overwrite:
        raise LibraryError(f"{library.name} already has a board in {target}")
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.resc", "*.repl", "__pycache__", ".git", "*.new"))
    raw = spec.read(target)
    for key in ("photo", "firmware"):                      # the files it names outside its folder come along
        named = (source / str(raw[key])).resolve() if raw.get(key) else None
        if named and named.is_file() and source.resolve() not in named.parents:
            shutil.copyfile(named, target / named.name)
            raw[key] = named.name
            (target / spec.FILE).write_text(spec.dump(raw), encoding="utf-8")
    return target


def _copy_part(source: Path, library: Library, overwrite: bool) -> Path:
    target = library.folder("parts") / source.name
    target.parent.mkdir(parents=True, exist_ok=True)
    for suffix in (".json", ".py"):
        one, other = source.with_suffix(suffix), target.with_suffix(suffix)
        if one.is_file() and one.resolve() != other.resolve():
            if other.exists() and not overwrite and other.read_bytes() != one.read_bytes():
                raise LibraryError(f"{library.name} already has a part {other.name}")
            shutil.copyfile(one, other)
    return target


_FILES = ("firmware", "firmware_fallback", "script", "bindings", "netlist", "circuit", "world", "plant", "model_path", "map", "elf")


def _copy_design(source: Path, library: Library, overwrite: bool) -> Path:
    """A project with the boards, parts and files it uses, so that the library is complete in itself."""
    raw = yaml.safe_load(source.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not any(key in raw for key in ("instances", "simulators", "signals")):
        raise LibraryError(f"{source}: not a Lab project")
    target = library.folder("designs") / source.name
    if target.exists() and not overwrite and target.resolve() != source.resolve():
        raise LibraryError(f"{library.name} already has a design {target.name}")
    target.parent.mkdir(parents=True, exist_ok=True)
    files = target.with_suffix("")                         # designs/<name>/: the files it needs

    def bring(value: Any) -> Any:
        if not isinstance(value, str) or not value or "\n" in value:
            return value
        location, colon, tail = value, "", ""
        if ".py:" in value:
            location, colon, tail = value.rpartition(":")
        path = (source.parent / Path(location).expanduser()).resolve()
        if not path.is_file():
            return value
        if library.path in path.parents:
            kept = path
        elif (path.parent / "board.yaml").is_file():       # its script and firmware: the whole board
            kept = _copy_board(path.parent, library, True) / path.name
        elif path.suffix == ".py" and path.with_suffix(".json").is_file():
            kept = _copy_part(path, library, True)
        elif _checkout(path):                              # embeddyn's own: found again by name (resolve_boards), or stays
            return value if Path(value).is_absolute() else _relative(path, target.parent) + colon + tail
        else:
            files.mkdir(parents=True, exist_ok=True)
            kept = files / path.name
            if kept.exists() and kept.read_bytes() != path.read_bytes() and not overwrite:
                raise LibraryError(f"{kept} exists and is another file")
            shutil.copyfile(path, kept)
        return _relative(kept, target.parent) + colon + tail

    for section in ("instances", "simulators"):
        for item in (raw.get(section) or {}).values():
            if not isinstance(item, dict):
                continue
            if item.get("model"):
                item["model"] = bring(item["model"])
            options = item.get("options") or {}
            for key in list(options):
                if key in _FILES:
                    options[key] = bring(options[key])
    target.write_text(f"# {raw.get('name') or target.stem}\n" + yaml.safe_dump(raw, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return target


def _relative(path: Path, folder: Path) -> str:
    try:
        return os.path.relpath(path, folder).replace(os.sep, "/")
    except ValueError:                                     # another drive on Windows
        return str(path)


def put(what: str, library: Library, overwrite: bool = False) -> Path:
    """Copy a board (its id or folder), a part of the builder (its id) or a project (.yaml) into a library."""
    from .boardkit import library as boards
    from .boardkit import spec
    from .gui.builder import parts_dir
    _outside(library.path)
    path = Path(what).expanduser()
    if path.name == spec.FILE:
        path = path.parent
    if (path / spec.FILE).is_file():
        return _copy_board(path.resolve(), library, overwrite)
    if path.is_file() and path.suffix in (".yaml", ".yml"):
        return _copy_design(path.resolve(), library, overwrite)
    for folder in boards.folders():
        if what in (folder.name, _board_id(folder)):
            return _copy_board(folder, library, overwrite)
    if re.match(r"^\w+$", what) and (parts_dir() / f"{what}.json").is_file():
        return _copy_part(parts_dir() / f"{what}.json", library, overwrite)
    raise LibraryError(f"{what}: no board folder, project file, board or part of that name")


def _board_id(folder: Path) -> str:
    from .boardkit import spec
    try:
        return str(spec.read(folder).get("id") or "")
    except (OSError, ValueError):
        return ""


# -- is it complete and portable ---------------------------------------------------------------------------------------
_HOME = re.compile(r"(?<![\w$])(?:/home/|/Users/|/media/|/mnt/|[A-Za-z]:[\\/])[^\s'\"]+")


def check(library: Library, run: bool = False, seconds: float = 0.5) -> list[dict[str, str]]:
    """What would not work, or not on another computer: [{level, item, message}]. ``run``: also load the boards in Renode."""
    from .boardkit import check as trial
    from .boardkit import library as boards
    from .boardkit import spec
    from .devboards import BY_ID
    out: list[dict[str, str]] = []

    def say(level: str, item: Path, message: str) -> None:
        out.append({"level": level, "item": item.relative_to(library.path).as_posix() or ".", "message": message})

    ids: dict[str, Path] = {}
    for folder in sorted(p.parent for p in library.folder("boards").glob(f"*/{spec.FILE}")):
        try:
            raw = spec.read(folder)
            built = boards.load(folder)
        except (OSError, ValueError) as error:
            say("error", folder, str(error))
            continue
        board_id = built.board.id
        if board_id in ids:
            say("error", folder, f"{ids[board_id].name} has the id {board_id} too")
        ids[board_id] = folder
        if board_id in BY_ID:
            say("error", folder, f"embeddyn has a board called {board_id}: choose another id")
        for found in built.findings:
            if found["level"] != "info":
                say(found["level"], folder, (f"{found['part']}: " if found["part"] else "") + found["message"])
        for key in ("photo", "firmware"):
            if raw.get(key) and folder not in (folder / str(raw[key])).resolve().parents:
                say("error", folder, f"its {key} {raw[key]} is outside the board's folder")
        _portable(folder / spec.FILE, say, folder)
        if run and not built.errors:
            result = trial.run(built.board, seconds=seconds)
            if not result["ok"]:
                say("error", folder, f"Renode: {result['error']}")
    for spec_file in sorted(library.folder("parts").glob("*.json")):
        try:
            from .gui.builder import load, normalize
            load(normalize(json.loads(spec_file.read_text(encoding="utf-8"))))
        except (OSError, ValueError) as error:
            say("error", spec_file, str(error))
        if not spec_file.with_suffix(".py").is_file():
            say("error", spec_file, "its .py is missing: save the part again in the builder")
    for design in library.designs():
        _design(design, library, say)
        _portable(design, say, design)
    for folder in boards.folders():                        # the first of an id wins, so a clash hides one
        other = _board_id(folder)
        if other in ids and library.path not in folder.parents:
            say("warning", ids[other], f"{folder} has a board called {other} too")
    return out


def _portable(path: Path, say: Any, item: Path) -> None:
    for text in dict.fromkeys(_HOME.findall(path.read_text(encoding="utf-8"))):
        say("warning", item, f"{text} is a place on this computer only")


def _design(path: Path, library: Library, say: Any) -> None:
    from .devboards import BY_ID
    from .model import MechatronicProject
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    try:
        MechatronicProject.from_mapping(raw, path.parent, path.stem)
    except Exception as error:                             # noqa: BLE001 - whatever is wrong with it is the answer
        say("error", path, f"{type(error).__name__}: {error}")
        return
    for section in ("instances", "simulators"):
        for name, item in (raw.get(section) or {}).items():
            options = (item or {}).get("options") or {}
            if options.get("board") in BY_ID:              # one of embeddyn's boards: every embeddyn has it
                continue
            for key in _FILES:
                value = options.get(key)
                if not isinstance(value, str) or not re.search(r"\.\w+$", value):
                    continue
                file = (path.parent / value).resolve()
                if library.path not in file.parents:
                    say("error", path, f"{name}: its {key} {value} is outside the library (`library put` copies it in)")
                elif not file.is_file() and not (file.parent / "board.yaml").is_file():
                    say("error", path, f"{name}: its {key} {value} is missing")


# -- projects and their boards -----------------------------------------------------------------------------------------
def resolve_boards(raw: dict[str, Any], root: Path) -> dict[str, Any]:
    """The project to run. Before a project runs: write the Renode scripts of the boards it uses (they are made, not kept in a repository), and find
    embeddyn's own boards by name when the project came from a computer that has embeddyn elsewhere (in a copy of ``raw``)."""
    given = raw
    for section in ("instances", "simulators"):
        for name, item in (given.get(section) or {}).items() if isinstance(given.get(section), dict) else ():
            options = (item or {}).get("options") if isinstance(item, dict) else None
            script = options.get("script") if isinstance(options, dict) else None
            if not isinstance(script, str) or not script:
                continue
            path = Path(root) / Path(script).expanduser()
            if (path.parent / "board.yaml").is_file():
                from .boardkit import library as boards
                from .boardkit import spec
                try:
                    boards.load(path.parent)
                except spec.BoardError as error:
                    log.warning("board %s: %s", path.parent, error)
            elif not path.is_file() and options.get("board"):
                from .devboards import BY_ID
                board = BY_ID.get(str(options["board"]))
                if board is None:
                    continue
                if raw is given:
                    raw = copy.deepcopy(given)
                options = raw[section][name]["options"]
                options["script"] = str(board.script)
                firmware = options.get("firmware")
                if board.firmware and isinstance(firmware, str) and Path(firmware).name == board.firmware.name and not (Path(root) / firmware).is_file():
                    options["firmware"] = str(board.firmware)
    return raw
