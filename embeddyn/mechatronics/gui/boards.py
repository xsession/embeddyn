"""The Lab's board editor: import a board, draw it, try it in Renode and save it as a part ("+ Board", boardbuilder.js)."""
from __future__ import annotations

import base64
import binascii
import json
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from .. import devboards, libraries
from ..boardkit import check, chips, documents, importers, library, online, solid, spec, zephyr
from ..boardkit.kinds import KINDS
from ..boardkit.sensors import table

_work: tempfile.TemporaryDirectory | None = None


def _folder() -> Path:
    """Uploads and drafts of this run of the Lab."""
    global _work
    if _work is None or not Path(_work.name).is_dir():
        _work = tempfile.TemporaryDirectory(prefix="embeddyn-boards-")
    return Path(_work.name)


def status() -> dict[str, Any]:
    from ..boardkit import displays
    displays.register()
    return {"boards": library.listing(), "folder": str(library.boards_dir()), "libraries": library_list(), "kinds": [k.as_dict() for k in KINDS.values()],
            "sensors": {name: {"address": row["address"], "buses": row["buses"], "values": list(row["values"])} for name, row in table().items()},
            "platforms": chips.library(), "renode": chips.platforms_root() is not None}


def library_list() -> list[dict[str, Any]]:
    return [x.as_dict() for x in libraries.libraries(usable=False, plugins=False)]


def library_change(body: dict[str, Any]) -> dict[str, Any]:
    """{do: new | add | clone | use | forget | update | put | check, ...} on the private libraries (libraries.py)."""
    what, name, said = str(body.get("do") or ""), str(body.get("library") or ""), ""
    result: dict[str, Any] = {}
    if what in ("new", "add", "clone") and not str(body.get("path") or body.get("url") or "").strip():
        raise ValueError("enter the folder of the library")
    if what == "new":
        made = libraries.new(_path(body["path"]), str(body.get("name") or ""))
        said = f"{made.name} is in {made.path}"
    elif what == "add":
        made = libraries.add(_path(body["path"]))
        said = f"{made.name} added"
    elif what == "clone":
        made = libraries.clone(str(body["url"]).strip(), _path(body["path"]) if body.get("path") else None)
        said = f"{made.name} is in {made.path}"
    elif what == "use":
        libraries.use(name)
    elif what == "forget":
        said = f"{libraries.forget(name)} stays as it is; embeddyn no longer uses it"
    elif what == "update":
        said = libraries.update(libraries.find(name))
    elif what == "put":
        said = f"copied to {libraries.put(str(body.get('what') or ''), libraries.find(name), bool(body.get('replace')))}"
    elif what == "check":
        result["findings"] = libraries.check(libraries.find(name))
    else:
        raise ValueError(f"unknown: {what}")
    return {**result, "said": said, "libraries": library_list()}


def _upload(body: dict[str, Any]) -> Path | None:
    """A file sent from the browser, kept for the run."""
    if not body.get("data"):
        return None
    name = re.sub(r"[^\w.-]+", "_", Path(str(body.get("name") or "upload")).name)
    try:
        content = base64.b64decode(str(body["data"]), validate=True)
    except binascii.Error as error:
        raise ValueError(f"{name}: damaged upload") from error
    path = Path(tempfile.mkdtemp(dir=_folder())) / name
    path.write_bytes(content)
    return path


def _path(text: Any) -> Path:
    return Path(str(text)).expanduser()


def _draft_answer(draft: importers.Draft) -> dict[str, Any]:
    return {"board": spec.arrange(draft.raw), "findings": draft.findings, "files": {k: str(v) for k, v in draft.files.items()}}


def import_board(body: dict[str, Any]) -> dict[str, Any]:
    """{path} on this computer, {name, data} from the browser (.kicad_pcb, .ioc, .zip) or {platform} of a Renode board."""
    if body.get("devboard"):                               # a ready board of the Lab
        return _draft_answer(importers.from_devboard(str(body["devboard"])))
    if body.get("board"):                                  # "Renode board"
        return _draft_answer(importers.from_renode(str(body["board"])))
    source = _upload(body) or (_path(body["path"]) if body.get("path") else None)
    if source is None:
        raise ValueError("choose a file, a folder or a board")
    if not source.exists():
        raise ValueError(f"{source}: no such file or folder")
    work = Path(tempfile.mkdtemp(dir=_folder()))
    return _draft_answer(importers.from_path(source, work, str(body.get("mcu") or ""), str(body.get("chip") or "")))


_progress: list[str] = []


def search(text: str) -> dict[str, Any]:
    """The boards whose name fits, of those the internet describes; ``chip``: Renode has their microcontroller."""
    rows = []
    for entry in zephyr.search(text, 24):
        found = next((f for f in (chips.find(s) for s in entry.socs) if f), None) if chips.platforms_root() else None
        rows.append({**entry.as_dict(), "chip": "" if found is None else "exact" if found[1] else "similar"})
    return {"boards": rows, "count": len(zephyr.boards())}


def progress() -> dict[str, Any]:
    return {"text": _progress[-1] if _progress else ""}


def fetch(body: dict[str, Any]) -> dict[str, Any]:
    """A dev board by its name: description, documents, photo and places, from the internet (boardkit/online.py)."""
    _progress.clear()
    size = body.get("size")
    draft, found = online.bring(str(body.get("name") or ""), Path(tempfile.mkdtemp(dir=_folder())), str(body.get("variant") or ""),
                                (float(size[0]), float(size[1])) if size else None, body.get("documents") is not False, bool(body.get("everything")), _progress.append)
    return {**_draft_answer(draft), "documents": _documents(found)}


def _documents(found: list[documents.Document]) -> list[dict[str, Any]]:
    return [{**d.as_dict(), "href": d.url or (d.urls[0] if d.urls else "")} for d in found]


def datasheets(body: dict[str, Any]) -> dict[str, Any]:
    """Fetch the documents of a board the Lab has, or of the one being edited."""
    _progress.clear()
    raw = body.get("board")
    title, found = (str(raw.get("name") or ""), online.documents_of(raw)) if isinstance(raw, dict) else online.documents_of_board(str(raw))
    documents.get_all([d for d in found if d.kind in online.NECESSARY or d.kind == "reference" and body.get("everything")],
                      lambda d: _progress.append(f"{'got' if d.file else 'no'} {d.title}"))
    return {"title": title, "documents": _documents(found), "folder": str(documents.folder())}


def photo(body: dict[str, Any]) -> dict[str, Any]:
    """A photo of the board, straightened when that is possible, else as it is: {name, file, size, notes}."""
    source = _upload(body) or _path(body.get("path") or "")
    if not source.is_file():
        raise ValueError("choose a photo of the board")
    output = Path(tempfile.mkdtemp(dir=_folder())) / "photo.jpg"
    if body.get("straight"):                               # it already is a straight top view
        return _photo_as_is(source, output, [])
    try:
        made = importers.straighten_photo(source, output, float(body.get("width") or 0), float(body.get("height") or 0))
    except ValueError as error:                            # its packages are missing, or no board stands out in it
        return _photo_as_is(source, output, [f"the photo is used as it is, so it should be a straight view from above, cut at the board's edge ({error})"])
    return {"name": output.name, "file": str(output), **made}


def _photo_as_is(source: Path, output: Path, notes: list[str]) -> dict[str, Any]:
    if source.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"):
        raise ValueError(f"{source.name}: the photo has to be a .jpg, .png or .webp")
    output = output.with_suffix(source.suffix.lower())
    shutil.copyfile(source, output)
    return {"name": output.name, "file": str(output), "notes": notes}


def _described(body: dict[str, Any]) -> dict[str, Any]:
    raw = body.get("board")
    if not isinstance(raw, dict):
        raise ValueError("no board")
    return {k: v for k, v in raw.items() if v is not None}


def _home(raw: dict[str, Any], body: dict[str, Any]) -> Path:
    """Where the board's files are while it is not saved: its own folder, or a draft folder with the uploads."""
    own = body.get("folder")
    draft = _folder() / f"draft-{spec.identifier(str(raw.get('id') or 'board'))}"
    draft.mkdir(exist_ok=True)
    for name, source in {**_own_files(raw, own), **(body.get("files") or {})}.items():
        if Path(str(source)).expanduser().is_file():
            target = draft / Path(name).name
            if not target.exists() or target.stat().st_mtime < Path(str(source)).expanduser().stat().st_mtime \
                    or target.stat().st_size != Path(str(source)).expanduser().stat().st_size:
                shutil.copyfile(Path(str(source)).expanduser(), target)
    return draft


def _own_files(raw: dict[str, Any], folder: Any) -> dict[str, str]:
    if not folder:
        return {}
    return {str(raw[key]): str(Path(str(folder)) / str(raw[key])) for key in ("photo", "firmware", "pcb") if raw.get(key)}


def preview(body: dict[str, Any]) -> dict[str, Any]:
    """The board as it is now: its picture, what is wrong with it, and what its chip offers."""
    raw = spec.arrange(_described(body))
    answer: dict[str, Any] = {"board": raw, "findings": [], "panel": None, "chip": None, "suggested": None, "yaml": spec.dump(raw)}
    platform = str(raw.get("platform") or "")
    if not platform and raw.get("mcu"):
        found = chips.find(str(raw["mcu"]))
        platform = found[0] if found else ""
    if platform:
        try:
            answer["chip"] = chips.load(platform).as_dict()
        except (ValueError, OSError):
            pass
    home = _home(raw, body)
    try:
        built = spec.build(raw, home)
        answer["panel"], answer["findings"] = built.board.panel, built.findings
        answer["signals"] = len(built.board.leds) + len(built.board.buttons) + len(built.board.knobs) + len(built.board.taps)
    except spec.BoardError as error:                       # still worth looking at
        answer["findings"] = [{"level": "error", "part": "", "message": str(error)}]
        answer["panel"] = spec.plain(raw)
    if answer["panel"] and raw.get("photo") and (home / str(raw["photo"])).is_file():
        answer["photo"] = str((home / str(raw["photo"])).resolve())
    if answer["panel"]:
        answer["solid"] = _exact(raw, home, answer["panel"]) or solid.model(answer["panel"])
    return answer


def _exact(raw: dict[str, Any], folder: Path | None, panel: dict[str, Any]) -> dict[str, Any] | None:
    """The exact 3-D board (exact3d) of a board made from a .kicad_pcb kept in its folder, linked to the shapes of
    its picture so that it lights and presses with the emulation; None without one."""
    name = raw.get("pcb")
    path = (Path(folder) / Path(str(name)).name) if name and folder else None
    if path is None or not path.is_file():
        return None
    from ..exact3d import scene
    key = (str(path), path.stat().st_mtime_ns, json.dumps(panel, sort_keys=True, default=str))
    if _EXACT.get("key") != key:
        board = scene.from_kicad(path)
        scene.link(board, panel, raw)
        _EXACT.update(key=key, value=scene.payload(board))
    return _EXACT["value"]


_EXACT: dict[str, Any] = {}


def try_board(body: dict[str, Any]) -> dict[str, Any]:
    raw = _described(body)
    firmware = str(body.get("firmware") or "").strip()
    built = spec.build(raw, _home(raw, body))
    result = check.run(built.board, _path(firmware) if firmware else None, float(body.get("seconds") or 1.0))
    return {**{k: v for k, v in result.items() if k != "error"}, "problem": result["error"], "findings": built.findings}


def spice_of(body: dict[str, Any]) -> dict[str, Any]:
    """The board as a SPICE circuit, what each part takes and how warm it gets (boardkit/spice.py)."""
    from ..boardkit import spice
    return spice.solve(_described(body))


def open_board(board_id: str) -> dict[str, Any]:
    for folder in library.folders():
        raw = spec.read(folder)
        if raw.get("id") == board_id or folder.name == board_id:
            return {"board": raw, "findings": [], "files": _own_files(raw, folder), "folder": str(folder),
                    "mine": library.owner_of(folder) is not None, "library": library.owner_of(folder) or ""}
    raise KeyError(board_id)


def save(body: dict[str, Any]) -> dict[str, Any]:
    raw = _described(body)
    if "yaml" in body:
        raw = yaml.safe_load(str(body["yaml"]))
    home = _home(raw, body)
    files = {name: home / Path(name).name for name in (raw.get("photo"), raw.get("firmware"), raw.get("pcb")) if name and (home / Path(name).name).is_file()}
    for key in ("photo", "firmware", "pcb"):
        if raw.get(key):
            raw[key] = Path(str(raw[key])).name            # beside board.yaml
    place = None if body.get("library") is None else str(body["library"])
    if not body.get("replace"):
        for row in library.listing():
            if row["id"] == raw.get("id"):
                raise ValueError(f"there already is a board called {raw['id']}: choose another id, or save over it")
    folder, built = library.save(raw, files, library=place)
    return {"id": built.board.part_id, "folder": str(folder), "findings": built.findings}


def solid_of(board_id: str) -> dict[str, Any]:
    """The 3-D model of a board the Lab has (boardkit/solid.py)."""
    board = devboards.BY_ID.get(board_id) or library.find(board_id)
    if board is None or not board.panel:
        raise KeyError(f"{board_id} has no picture")
    folder = getattr(board, "folder", None)
    exact = _exact(spec.read(folder), folder, board.panel) if folder is not None else None
    return exact or solid.model(board.panel)


def with_models() -> list[dict[str, str]]:
    """The boards a 3-D model can be made of (for the harness's 3-D bench)."""
    rows = {b.id: b.name for b in devboards.BOARDS if b.panel}
    rows.update({row["id"]: row["name"] for row in library.listing() if not row["error"]})
    return [{"id": key, "name": name} for key, name in sorted(rows.items(), key=lambda row: row[1].lower())]


def glb_of(board_id: str) -> tuple[str, bytes]:
    """(name, binary glTF in metres) of a board the Lab has, with its photo on it."""
    board = devboards.BY_ID.get(board_id) or library.find(board_id)
    if board is None or not board.panel:
        raise KeyError(f"{board_id} has no picture")
    try:
        photo = photo_file(board_id)
    except KeyError:
        photo = None
    if photo is not None and photo.suffix.lower() == ".webp":        # glTF knows PNG and JPEG
        photo = None
    return board.name, solid.glb(solid.model(board.panel), photo)


def photo_file(board_id: str) -> Path:
    board = library.find(board_id)
    if board is None or board.folder is None:
        raise KeyError(board_id)
    name = spec.read(board.folder).get("photo")
    path = (board.folder / str(name)).resolve() if name else None
    if path is None or not path.is_file() or path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
        raise KeyError(f"{board_id} has no photo")
    return path
