"""The screen of a display on a board, designed in the UI workspace and run with LVGL (lvglkit).

A board in the board editor and one of its display parts give a screen folder (lvglkit.create). The UI designer edits
it; the Lab draws it with LVGL on this computer, builds the firmware for the board's chip and runs it in Renode,
showing what the emulated display shows."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from .. import lvglkit
from ..boardkit import check, spec

BOARD = Path("build") / "board.json"      # the board the screen was made for: what "run on the board" builds


def folder_of(raw: dict[str, Any], part_id: str, board_folder: str | None) -> Path:
    """Where a part's screen lives: next to a saved board (screens/<part>), else in the Lab's data folder."""
    if board_folder and Path(board_folder).is_dir():
        return Path(board_folder) / "screens" / spec.identifier(part_id)
    return lvglkit.data_dir() / "screens" / spec.identifier(str(raw.get("id") or "board")) / spec.identifier(part_id)


def _png(data: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def _folder(body: dict[str, Any]) -> Path:
    folder = Path(str(body.get("folder") or "")).expanduser()
    if not (folder / lvglkit.PROFILE).is_file():
        raise ValueError(f"{folder} is not the screen of a display (no {lvglkit.PROFILE})")
    return folder


def design(body: dict[str, Any], designer: Any) -> dict[str, Any]:
    """Make (or keep) the screen folder of a display part and open it in the UI designer."""
    from . import boards
    raw = boards._described(body)
    part = str(body.get("part") or "")
    return open_screen(raw, part, body.get("folder"), body.get("files") or {}, lvglkit.setup_of(raw, part), designer)


def _resized(folder: Path, setup: dict[str, Any]) -> bool:
    """The display has other pixels than the last time: the glass of an existing design gets them, its widgets stay
    where they are. Whether the folder still has only the starter, which is then written anew."""
    size = (setup["width"], setup["height"])
    try:
        before = lvglkit.profile(folder)
    except (OSError, ValueError, lvglkit.LvglError):
        return False
    if (before.get("width"), before.get("height")) == size:
        return False
    file = folder / lvglkit.DESIGN
    if not file.is_file():
        return True

    def glass(node: Any) -> None:
        if isinstance(node, dict):
            base = (node.get("style") or {}).get("base") if node.get("type") == "freeform" and node.get("name") == "screen" else None
            if isinstance(base, dict):
                base.update(width=f"{size[0]}px", height=f"{size[1]}px", minHeight=f"{size[1]}px")
            for child in node.values():
                glass(child)
        elif isinstance(node, list):
            for child in node:
                glass(child)
    design_ = json.loads(file.read_text(encoding="utf-8"))
    glass(design_)
    file.write_text(json.dumps(design_, indent=2) + "\n", encoding="utf-8")
    return False


def open_screen(raw: dict[str, Any], part: str, board_folder: str | None, files: dict[str, Any], setup: dict[str, Any], designer: Any) -> dict[str, Any]:
    folder = folder_of(raw, part, board_folder)
    made = lvglkit.create(folder, setup, keep=not _resized(folder, setup))
    (folder / BOARD).parent.mkdir(parents=True, exist_ok=True)
    (folder / BOARD).write_text(json.dumps({"board": raw, "files": files, "folder": board_folder or "",
                                            "part": part}, indent=1), encoding="utf-8")
    if not designer.running():
        designer.start(str(folder))
    opened = designer.open(folder)
    return {"folder": str(folder), "setup": setup, "made": made, "designer": opened,
            "url": f"{opened['url']}&display=1" if opened.get("url") else None}


def screen(body: dict[str, Any]) -> dict[str, Any]:
    """What the Lab shows next to the designer: the display, and the board it belongs to."""
    folder = _folder(body)
    setup = lvglkit.profile(folder)
    saved = json.loads((folder / BOARD).read_text(encoding="utf-8")) if (folder / BOARD).is_file() else {}
    picture = folder / "build" / "screen.png"
    board = folder / "build" / "board.png"
    return {"folder": str(folder), "setup": setup, "board": (saved.get("board") or {}).get("id") or setup.get("board") or "",
            "part": saved.get("part") or setup.get("part") or "", "lvgl": lvglkit.status(),
            "picture": _png(picture.read_bytes()) if picture.is_file() else None,
            "on_board": _png(board.read_bytes()) if board.is_file() else None,
            "firmware": str(folder / "build" / "firmware.elf") if (folder / "build" / "firmware.elf").is_file() else ""}


def render(body: dict[str, Any]) -> dict[str, Any]:
    """The screen drawn by LVGL on this computer."""
    try:
        result = lvglkit.render(_folder(body))
    except lvglkit.LvglError as error:
        raise ValueError(str(error)) from error
    return {"picture": _png(result["png"]), "width": result["width"], "height": result["height"]}


def run(body: dict[str, Any]) -> dict[str, Any]:
    """Build the firmware of the screen for the board's chip, run the board in Renode and take the display's picture."""
    from . import boards
    from ..boardkit import displays
    folder = _folder(body)
    if not (folder / BOARD).is_file():
        raise ValueError("this screen was not made from a board: open it from the board editor (Design the screen)")
    saved = json.loads((folder / BOARD).read_text(encoding="utf-8"))
    raw, part = dict(saved["board"]), str(saved["part"])
    setup = lvglkit.profile(folder)
    try:
        built_firmware = lvglkit.firmware(folder)
    except lvglkit.LvglError as error:
        raise ValueError(str(error)) from error
    displays.register()
    built = spec.build(raw, boards._home(raw, {"folder": saved.get("folder"), "files": saved.get("files") or {}}))
    if built.errors:
        raise ValueError("; ".join(str(e) for e in built.errors))
    index = next((k for k, d in enumerate(built.board.displays) if d.name == f"{part}_screen"), None)
    if index is None:
        raise ValueError(f"the board has no display {part}: was the part removed or renamed?")
    seconds = float(body.get("seconds") or 2.0)
    touches = [(float(t), float(v)) for t, v in body.get("touches") or []]
    shot = check.frame(built.board, built_firmware["elf"], index, (int(setup["width"]), int(setup["height"])),
                       bool(setup.get("mono")), seconds, touches)
    answer = {"firmware": built_firmware["elf"], "size": built_firmware.get("size"), "notes": built_firmware.get("notes") or [],
              "ok": shot["ok"], "problem": shot.get("error") or "", "messages": shot.get("messages") or []}
    if shot["ok"]:
        png = lvglkit.to_png(shot["rgb"], shot["width"], shot["height"])
        (folder / "build" / "board.png").write_bytes(png)
        answer["on_board"] = _png(png)
    return answer
