"""Where the program of a placed firmware part comes from: its source folder, its build script and its pin plans, and the editor for them.

Nothing about it is in the project file, unless the user chose a folder (``metadata: sources: {<part>: <folder>}``). Else it is found the way
people lay out firmware: a folder with the program's name beside it, a project (CMake, Make, PlatformIO, Arduino, CubeMX, Cargo) above the build
folder that the program lies in, or the folder that the compiler wrote into the ELF file.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Any

PROGRAMS = (".elf", ".axf", ".out", ".bin", ".hex", ".uf2", ".cof")
MARKS = ("CMakeLists.txt", "Makefile", "makefile", "platformio.ini", "Cargo.toml", "west.yml", "*.ino", "*.ioc", "*.uvprojx", "*.cproject", ".cproject")
SOURCES = ("*.ino", "src/main.c*", "main.c*", "Core/Src/main.c*", "main/*.c*", "*/[Ss]rc/main.c*", "src/*.c*", "*.c*", "*/src/sched.c", "src/main.rs")
SKIP = {".git", "build", "node_modules", "__pycache__", ".pio", "dist"}


# --- the programs -----------------------------------------------------------------------------------------------------

def _plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def programs(options: dict[str, Any], root: Path) -> list[Path]:
    """The program files a part runs: the one it names, else those that its Renode script loads (one for each board, the ELF first)."""
    from .. import attach
    from .nodeform import _file
    named = _file(root, options.get("firmware"))
    if named is not None and named.is_file():
        return [named]
    fallback = _file(root, options.get("firmware_fallback"))
    if fallback is not None and fallback.is_file():
        return [fallback]
    script = _file(root, options.get("script"))
    if script is None or not script.is_file():
        return [named] if named is not None else []
    text, known, found = attach.read_script(script), {}, {}
    ends = "|".join(p[1:] for p in PROGRAMS)
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        for word in re.findall(rf'[^\s"=;]+\.(?:{ends})\b', line):
            word = re.sub(r"\$(\w+)", lambda m: known.get(m[1], str(script.parent) if m[1] == "ORIGIN" else m[0]), word.lstrip("@"))
            path = Path(os.path.normpath(word))
            if path.is_absolute() and path.is_file():
                key = path.with_suffix("")
                if key not in found or path.suffix in (".elf", ".axf"):
                    found[key] = path
        for name, value in re.findall(r'\$(\w+)\??=@?"?([^\s";]+)', line):
            known.setdefault(name, re.sub(r"\$(\w+)", lambda m: known.get(m[1], str(script.parent) if m[1] == "ORIGIN" else m[0]), value))
    return list(found.values()) or ([named] if named is not None else [])


# --- their sources ----------------------------------------------------------------------------------------------------

def _is_project(folder: Path) -> bool:
    return any(next(folder.glob(mark), None) for mark in MARKS)


def _compiled_in(program: Path) -> Path | None:
    """The folder that the compiler wrote into an ELF file, when it is on this computer."""
    if program.suffix not in (".elf", ".axf", ".out") or program.stat().st_size > 60_000_000:
        return None
    try:
        from elftools.elf.elffile import ELFFile
        with program.open("rb") as file:
            elf = ELFFile(file)
            if not elf.has_dwarf_info():
                return None
            for number, unit in enumerate(elf.get_dwarf_info().iter_CUs()):
                place = unit.get_top_DIE().attributes.get("DW_AT_comp_dir")
                folder = Path(os.fsdecode(place.value)) if place else None
                if folder and folder.is_absolute() and folder.is_dir() and folder != Path(folder.anchor):
                    return folder
                if number > 20:
                    break
    except Exception:                                      # noqa: BLE001  not readable as an ELF file: it says nothing
        return None
    return None


def source_of(program: Path) -> Path | None:
    """The folder with the source of one program, or None."""
    name, beside = _plain(program.stem), []
    if program.parent.is_dir():
        for folder in program.parent.iterdir():
            own = _plain(folder.name)
            if folder.is_dir() and own and folder.name not in SKIP and (own == name or len(own) > 5 and name.endswith(own)):
                beside.append((own != name, folder))
    if beside:
        return min(beside)[1]
    for start in filter(None, (program.parent, _compiled_in(program) if program.is_file() else None)):
        for folder in (start, *list(start.parents)[:4]):
            if folder in (Path.home(), Path(folder.anchor)):
                break
            if _is_project(folder):
                return folder
    return None


def _main_file(folder: Path) -> Path | None:
    for pattern in SOURCES:
        hits = sorted(p for p in folder.glob(pattern) if p.suffix in (".c", ".cc", ".cpp", ".cxx", ".ino", ".rs"))
        if hits:
            return hits[0]
    return None


def _plans(folder: Path) -> list[Path]:
    """The pin configurator's projects in a source folder."""
    found = []
    for place, folders, files in os.walk(folder):
        folders[:] = sorted(f for f in folders if f not in SKIP) if len(Path(place).relative_to(folder).parts) < 3 else []
        found += [Path(place) / f for f in sorted(files) if f.endswith(".zpinproj")]
    return found


def _node(body: dict[str, Any]) -> tuple[dict[str, Any], Path, str]:
    graph = body["graph"]
    node = next((n for n in graph.get("nodes") or [] if n.get("id") == body.get("node")), None)
    options = ((node or {}).get("spec") or {}).get("options") or {}
    if node is None or options.get("backend") != "renode":
        raise LookupError(f"{body.get('node')} is no firmware part of this project")
    chosen = (((graph.get("extra") or {}).get("metadata") or {}).get("sources") or {}).get(node["id"])
    return options, Path(graph.get("root") or ".").expanduser().resolve(), str(chosen or "")


def look(body: dict[str, Any]) -> dict[str, Any]:
    """The programs of a firmware part ({graph, node}), each with its source folder, main file and pin plans, and the folder to open."""
    options, root, chosen = _node(body)
    rows, plans = [], []
    given = (root / Path(chosen).expanduser()).resolve() if chosen else None
    for program in programs(options, root):
        folder = given or source_of(program)
        main = _main_file(folder) if folder and folder.is_dir() else None
        rows.append({"program": str(program), "name": program.stem, "folder": str(folder or ""), "main": str(main or "")})
        for plan in _plans(folder) if folder and folder.is_dir() else []:
            if str(plan) not in (p["path"] for p in plans):
                plans.append({"path": str(plan), "name": plan.stem, "program": program.stem})
    if given and not rows:
        rows.append({"program": "", "name": given.name, "folder": str(given), "main": str(_main_file(given) or "") if given.is_dir() else ""})
    folders = [Path(r["folder"]) for r in rows if r["folder"]]
    place = given or _together(folders, root)
    scripts = sorted(p.name for p in place.glob("build*.sh")) if place and place.is_dir() else []
    return {"programs": rows, "folder": str(place or ""), "chosen": bool(given), "missing": bool(place and not place.is_dir()), "scripts": scripts, "plans": plans, "editor": bool(editor())}


def _together(folders: list[Path], root: Path) -> Path | None:
    """What to open: the folder with the build script when that is one above the sources, else the sources; for several programs what holds all."""
    if not folders:
        return None
    parents = {f.parent for f in folders}
    if len(parents) == 1 and (above := parents.pop()) and next(above.glob("build*.sh"), None):
        return above
    if len(set(folders)) == 1:
        return folders[0]
    shared = Path(os.path.commonpath(folders))
    return shared if shared == root or root in shared.parents else folders[0]


# --- the editor -------------------------------------------------------------------------------------------------------

def editor() -> list[str]:
    """The command of the source editor: ``$EMBEDDYN_EDITOR``, else VS Code or one of its kind."""
    named = os.environ.get("EMBEDDYN_EDITOR", "").strip()
    if named:
        return [named] if Path(named).is_file() else shlex.split(named, posix=os.name != "nt")
    for name in ("code", "code-insiders", "codium", "vscodium"):
        if found := shutil.which(name):
            return [found]
    places = [Path(os.environ.get(key, "")) / "Microsoft VS Code/bin/code.cmd" for key in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(key)]
    if os.environ.get("LOCALAPPDATA"):
        places.insert(0, Path(os.environ["LOCALAPPDATA"]) / "Programs/Microsoft VS Code/bin/code.cmd")
    places += [Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code"), Path("/snap/bin/code"),
               Path("/var/lib/flatpak/exports/bin/com.visualstudio.code"), Path.home() / ".local/share/flatpak/exports/bin/com.visualstudio.code"]
    return next(([str(p)] for p in places if p.is_file()), [])


def _surroundings() -> dict[str, str]:
    """The environment for the editor: without what belongs to the desktop app that the Lab may run in."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ELECTRON_", "VSCODE_"))}
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env.pop("LD_LIBRARY_PATH_ORIG")
    return env


def edit(body: dict[str, Any]) -> dict[str, Any]:
    """Open the source of a firmware part ({graph, node}), or of one ``program`` of it, in the editor."""
    seen = look(body)
    row = next((r for r in seen["programs"] if r["name"] == body.get("program")), None)
    folder, main = seen["folder"], (row or next((r for r in seen["programs"] if r["main"]), {"main": ""}))["main"]
    if not folder:
        raise LookupError("no source was found for this program: choose its folder in the properties, under Source")
    if not Path(folder).is_dir():
        raise LookupError(f"the source folder is not there: {folder}")
    command = editor()
    if not command:
        raise LookupError(f"VS Code was not found on this computer. The source is in {folder}. For another editor, set EMBEDDYN_EDITOR to its command")
    goto = ["--goto", main] if main and Path(command[-1]).name.lower().startswith(("code", "codium", "vscodium", "com.visualstudio")) else [main] if main else []
    process = subprocess.Popen([*command, folder, *goto], cwd=folder, env=_surroundings(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        if process.wait(timeout=3):
            raise RuntimeError(f"{Path(command[0]).name} ended with code {process.returncode}")
    except subprocess.TimeoutExpired:
        pass                                               # an editor that stays in the foreground
    return {"folder": folder, "main": main, "editor": Path(command[0]).name}
