"""The Lab's Scan view, board-photo mode: reverse engineer a board from photos, correct markings by hand, and
decode SMD markings on their own.

``read`` runs ``pcb_photo.read_board`` into a scan folder (default ``<project>/.embeddyn/scans/<name>``) and keeps
the result in memory so that ``marking`` can update a part (decode, renumber pins, rewrite the netlist) without
reading the photos again.
"""
from __future__ import annotations

import base64
import re
from pathlib import Path
from typing import Any

from .scanview import MAX_UPLOAD, _resolve, _safe_name

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp", ".bmp"}
OVERLAY_SCALE = 0.5


def _photo(value: Any, root: Path, folder: Path, uploads: dict[str, dict]) -> Path | None:
    """A photo given as a path, or as the name of an uploaded file."""
    if not value:
        return None
    text = str(value).strip()
    if text in uploads:
        upload = uploads[text]
        name = _safe_name(text)
        if Path(name).suffix.lower() not in PHOTO_SUFFIXES:
            raise ValueError(f"{name}: not a photo ({', '.join(sorted(PHOTO_SUFFIXES))})")
        data = base64.b64decode(str(upload.get("data") or ""), validate=True)
        if len(data) > MAX_UPLOAD:
            raise ValueError(f"{name}: larger than {MAX_UPLOAD // (1024 * 1024)} MB")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        target.write_bytes(data)
        return target
    path = _resolve(text, root)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    if path.suffix.lower() not in PHOTO_SUFFIXES:
        raise ValueError(f"{path.name}: not a photo")
    return path


def read(body: dict[str, Any], store: dict[str, Any]) -> dict[str, Any]:
    from ..importer.pcb_photo import read_board, write_all
    root = Path(str(body.get("root") or ".")).expanduser().resolve()
    uploads = {str(u.get("name")): u for u in body.get("uploads") or []}
    first = str(body.get("top") or "board")
    out = _resolve(str(body["out"]), root) if body.get("out") else \
        root / ".embeddyn" / "scans" / ("board-" + _safe_name(Path(first).stem))
    folder = out / "input"
    top = _photo(body.get("top"), root, folder, uploads)
    if top is None:
        raise ValueError("a photo of the top side is needed")
    bottom = _photo(body.get("bottom"), root, folder, uploads)
    closeups = [p for p in (_photo(c, root, folder, uploads) for c in body.get("closeups") or []) if p]
    board_mm = None
    if body.get("board_mm"):
        numbers = [float(v) for v in re.split(r"[x×*, ]+", str(body["board_mm"]).strip()) if v]
        if len(numbers) != 2:
            raise ValueError("board size as WIDTHxHEIGHT in mm, e.g. 107x126")
        board_mm = (numbers[0], numbers[1])
    result = read_board(top, bottom, closeups, board_mm)
    write_all(result, out, top)
    store[str(out)] = result
    while len(store) > 3:                     # results hold images: keep the last few
        store.pop(next(iter(store)))
    return payload(result, out)


def marking(body: dict[str, Any], store: dict[str, Any]) -> dict[str, Any]:
    from ..importer.pcb_photo import set_marking, write_all
    out = str(Path(str(body.get("out") or "")).expanduser().resolve())
    result = store.get(out)
    if result is None:
        raise LookupError("read the board again: its result is no longer in memory")
    up = body.get("up")
    set_marking(result, str(body["ref"]), str(body.get("text") or ""), body.get("package") or None,
                body.get("pin1") or None, (float(up[0]), float(up[1])) if up else None)
    write_all(result, Path(out), result.top.image.source)
    return payload(result, Path(out))


def crops(body: dict[str, Any], store: dict[str, Any]) -> dict[str, Any]:
    """A picture of every part that may carry a marking, in the order to type them: controllers first."""
    from ..importer.pcb_photo.crops import expects_marking, marking_crops
    out = Path(str(body.get("out") or "")).expanduser().resolve()
    result = store.get(str(out))
    if result is None:
        raise LookupError("read the board again: its result is no longer in memory")
    return {"out": str(out), "crops": marking_crops(result, out / "markings"),
            "left_out": sum(not expects_marking(part) for part in result.parts)}


def decode_marking(body: dict[str, Any]) -> dict[str, Any]:
    from ..smd import classify, decode
    answer: dict[str, Any] = {}
    if str(body.get("text") or "").strip():
        answer["decoded"] = decode(str(body["text"]), body.get("package") or None, body.get("kind") or None).as_dict()
    if body.get("size"):
        numbers = [float(v) for v in re.split(r"[x×*, ]+", str(body["size"]).strip()) if v]
        if len(numbers) >= 2:
            matches = classify(numbers[0], numbers[1], int(numbers[2]) if len(numbers) > 2 else None)
            answer["packages"] = [m.as_dict() for m in matches]
    return answer


def payload(result, out: Path) -> dict[str, Any]:
    """The board read in the Scan view's shape: pages (top, bottom, schematic), parts, nets, positions."""
    k = OVERLAY_SCALE
    pages = []
    height, width = result.top.balanced.shape[:2]
    pages.append({"index": 1, "name": "top", "width": width * k, "height": height * k,
                  "overlay": str(out / "overlay-top.jpg"), "source": str(result.top.image.source), "raster": True,
                  "parts": len(result.top.parts), "unnamed": 0})
    if result.bottom is not None:
        pages.append({"index": 2, "name": "bottom", "width": width * k, "height": height * k,
                      "overlay": str(out / "overlay-bottom.jpg"), "source": str(result.bottom.image.source),
                      "raster": True, "parts": len(result.bottom.parts), "unnamed": 0})
    svg = out / "schematic.svg"
    if svg.exists():
        text = svg.read_text(encoding="utf-8")[:400]
        m = re.search(r'width="(\d+)" height="(\d+)"', text)
        sw, sh = (int(m.group(1)), int(m.group(2))) if m else (1600, 1200)
        pages.append({"index": 3, "name": "schematic", "width": sw, "height": sh, "overlay": str(svg),
                      "source": "draft schematic", "raster": False, "parts": len(result.parts), "unnamed": 0})
    positions, boxes, parts, guessed = {}, {}, [], []
    px = result.px_per_mm
    for part in result.parts:
        side = result.top if part.side == "top" else result.bottom
        page = 1 if part.side == "top" else 2
        xs = [x for x, _ in part.corners()]
        ys = [y for _, y in part.corners()]
        boxes[part.ref] = [page, min(xs) * k, min(ys) * k, max(xs) * k, max(ys) * k]
        for pid in part.pads:
            pad = side.pads[pid]
            key = f"{part.ref}.{pad.pin}"
            positions.setdefault(key, [page, round(pad.x * k, 1), round(pad.y * k, 1)])
            if pad.guessed:
                guessed.append(key)
        parts.append({"ref": part.ref, "value": part.value or part.part_number or "", "page": page,
                      "pins": len(part.pads), "package": part.package, "candidates": part.candidates,
                      "kind": part.kind, "marking": part.marking, "readings": part.decoded,
                      "size_mm": [round(part.length / px, 2), round(part.width / px, 2)], "notes": part.notes})
    guessed_set = set(guessed)
    nets = [{"name": name, "nodes": [{"ref": r, "pin": p, "name": "", "guessed": f"{r}.{p}" in guessed_set}
                                     for r, p in nodes]} for name, nodes in result.nets.items()]
    from ..importer.pcb_photo.output import _num
    parts.sort(key=lambda p: ("".join(c for c in p["ref"] if c.isalpha()), _num(p["ref"])))
    return {"mode": "board", "out": str(out), "netlist": str(out / "board.net"), "report": str(out / "board.json"),
            "pages": pages, "parts": parts, "nets": nets, "positions": positions, "boxes": boxes,
            "guessed": sorted(guessed_set), "notes": result.notes + result.connectivity.notes,
            "closeups": result.closeups, "px_per_mm": round(px, 2),
            "board_mm": [round(v, 1) for v in result.top.image.size_mm]}


# --- board files mode: Gerber / Excellon / pick-and-place / IPC-D-356 / assembly PDF ---------------------------------

FILE_SUFFIX = re.compile(r"\.(g[a-z0-9]{1,3}|gbr|ger|pho|art|cmp|sol|plc|pls|stc|sts|crc|crs|smt|smb|spt|spb|sst|"
                         r"ssb|oln|dim|out|bor|top|bot|drl|drd|xln|exc|txt|nc|tap|drill|pos|csv|xy|mnt|cpl|pnp|ipc|"
                         r"d356|356|ipc356|pdf|zip|\d{1,2})$", re.I)
MAX_UPLOADS = 64 * 1024 * 1024          # all uploaded files of one read together (decoded)


def _entries(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        items = re.split(r"[,;\n]", str(value or ""))
    return [i.strip() for i in items if i.strip()]


def _board_file(text: str, root: Path, folder: Path, uploads: dict[str, dict], budget: list[int]) -> Path:
    """A path on this computer (file or folder), or the name of an uploaded file (written into ``folder``)."""
    if text in uploads:
        name = _safe_name(text)
        if not FILE_SUFFIX.search(name):
            raise ValueError(f"{name}: not a Gerber, drill, placement, IPC-D-356, PDF or .zip file")
        data = base64.b64decode(str(uploads[text].get("data") or ""), validate=True)
        if len(data) > MAX_UPLOAD:
            raise ValueError(f"{name}: larger than {MAX_UPLOAD // (1024 * 1024)} MB")
        budget[0] += len(data)
        if budget[0] > MAX_UPLOADS:
            raise ValueError(f"uploads larger than {MAX_UPLOADS // (1024 * 1024)} MB together: give paths instead")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / name
        target.write_bytes(data)
        return target
    path = _resolve(text, root)
    if not path.exists():
        raise FileNotFoundError(str(path))
    return path


def read_files(body: dict[str, Any], store: dict[str, Any]) -> dict[str, Any]:
    """Read a board from its manufacturing files into a scan folder (default ``.embeddyn/scans/files-NAME``)."""
    from ..importer.pcb_files import read_files as read, write_all
    root = Path(str(body.get("root") or ".")).expanduser().resolve()
    uploads = {str(u.get("name")): u for u in body.get("uploads") or []}
    fields = {k: _entries(body.get(k)) for k in ("gerbers", "drill", "pos", "ipc", "pdf")}
    if not any(fields.values()):
        fields["gerbers"] = list(uploads)
    if not any(fields.values()):
        raise ValueError("give the Gerber files (a folder, a .zip or the files), a pick-and-place file, an "
                         "IPC-D-356 netlist or an assembly PDF")
    first = next(v for k in ("gerbers", "pdf", "pos", "ipc", "drill") for v in fields[k])
    out = _resolve(str(body["out"]), root) if body.get("out") else \
        root / ".embeddyn" / "scans" / ("files-" + _safe_name(Path(first).stem))
    folder = out / "input"
    import shutil
    for own in ("uploads", "unpacked", "pdf"):              # what an earlier read of this folder wrote
        if (folder / own).is_dir():
            shutil.rmtree(folder / own)
    budget = [0]
    paths = {k: [_board_file(v, root, folder / "uploads", uploads, budget) for v in values]
             for k, values in fields.items()}
    px = float(body["px_per_mm"]) if body.get("px_per_mm") else None
    result = read(paths["gerbers"], paths["drill"], paths["pos"], paths["ipc"], paths["pdf"], work=folder,
                  px_per_mm=px)
    write_all(result, out, Path(first))
    store[str(out)] = result
    while len(store) > 3:
        store.pop(next(iter(store)))
    answer = files_payload(result, out)
    answer["exact3d"] = exact_board(result, out, [folder, *paths["gerbers"]], Path(first).stem, body)
    return answer


def exact_board(result, out: Path, search: list[Path], name: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """The exact 3-D board (exact3d) of a board read from its files, as ``out/board3d.json`` for the project that
    "Import & open" makes. Its notes, or why there is none."""
    if not result.gerbers:
        return {"ok": False, "notes": ["no Gerber layers: no exact 3-D board"]}
    try:
        from ..exact3d import scene
        job = scene.read_job([Path(p) for p in search if p])
        body = body or {}
        look = scene.Look.of(str(body.get("mask") or job.get("mask") or ""), str(body.get("finish") or job.get("finish") or ""),
                             str(job.get("silk") or ""))
        board = scene.from_files(result, job, look, name)
        (out / "board3d.json").write_text(scene.to_json(board), encoding="utf-8")
        return {"ok": True, "file": str(out / "board3d.json"), "parts": len(board.parts), "notes": board.notes}
    except Exception as error:                                # the 3-D board is an extra: the scan stands without it
        return {"ok": False, "notes": [f"exact 3-D board: {type(error).__name__}: {error}"]}


def files_payload(result, out: Path) -> dict[str, Any]:
    """The board read from files in the Scan view's shape (as ``payload``): pages top, bottom, schematic and the
    assembly PDF's pages; positions and boxes in overlay pixels."""
    from PIL import Image

    from ..importer.pcb_files.board import _natural
    from ..importer.pcb_files.output import overlay_grid, part_box, sides
    pages = []
    grid = overlay_grid(result)
    page_of = {}
    for k, side in enumerate(sides(result), 1):
        path = out / f"overlay-{side}.png"
        if not path.exists():
            continue
        with Image.open(path) as image:
            w, h = image.size
        pages.append({"index": k, "name": side, "width": w, "height": h, "overlay": str(path),
                      "source": "Gerber" if result.copper else "placement", "raster": False,
                      "parts": sum(1 for p in result.parts if p.side == side), "unnamed": 0})
        page_of[side] = k
    svg = out / "schematic.svg"
    if svg.exists():
        m = re.search(r'width="(\d+)" height="(\d+)"', svg.read_text(encoding="utf-8")[:400])
        sw, sh = (int(m.group(1)), int(m.group(2))) if m else (1600, 1200)
        pages.append({"index": 3, "name": "schematic", "width": sw, "height": sh, "overlay": str(svg),
                      "source": "draft schematic", "raster": False, "parts": len(result.parts), "unnamed": 0})
    if result.assembly is not None:
        for page in result.assembly.pages:
            if page.image is None:
                continue
            with Image.open(page.image) as image:
                w, h = image.size
            pages.append({"index": 3 + page.index, "name": f"assembly p{page.index}", "width": w, "height": h,
                          "overlay": str(page.image), "source": str(result.assembly.path), "raster": page.raster,
                          "parts": len(page.refs), "unnamed": 0})
    positions, boxes, parts, guessed = {}, {}, [], []
    for part in result.parts:
        page = page_of.get(part.side) or page_of.get("top")
        box = part_box(part, grid) if grid is not None and page else None
        if box is not None:
            boxes[part.ref] = [page, *(round(v, 1) for v in box)]
        for p in part.pins:
            key = f"{part.ref}.{p.pin}"
            if grid is not None and page:
                pin_page = page if p.side in (part.side, "both") else page_of.get(p.side, page)
                x, y = grid.to_px(p.x, p.y)
                positions.setdefault(key, [pin_page, round(x, 1), round(y, 1)])
            if p.guessed:
                guessed.append(key)
        ext = part.extent()
        parts.append({"ref": part.ref, "value": part.value or part.part_number or "", "page": boxes.get(part.ref,
                                                                                                         [None])[0],
                      "pins": len(part.pins), "package": part.package, "candidates": [], "kind": part.kind,
                      "marking": "", "readings": [], "part_number": part.part_number, "footprint": part.footprint,
                      "side": part.side, "source": part.source, "rotation": part.rotation,
                      "size_mm": [round(ext[2] - ext[0], 2), round(ext[3] - ext[1], 2)] if ext else [0, 0],
                      "notes": part.notes})
    guessed_set = set(guessed)
    names = {(part.ref, p.pin): p.name for part in result.parts for p in part.pins}
    nets = [{"name": name, "nodes": [{"ref": r, "pin": p, "name": names.get((r, p), ""),
                                      "guessed": f"{r}.{p}" in guessed_set} for r, p in nodes]}
            for name, nodes in result.nets.items()]
    parts.sort(key=lambda p: _natural(p["ref"]))
    board = result.board
    return {"mode": "board-files", "out": str(out), "netlist": str(out / "board.net"),
            "report": str(out / "board.json"), "pages": pages, "parts": parts, "nets": nets, "positions": positions,
            "boxes": boxes, "guessed": sorted(guessed_set), "notes": list(result.notes), "closeups": [],
            "net_source": result.net_source, "layers": result.layers,
            "px_per_mm": round(grid.px, 2) if grid else None,
            "board_mm": [round(board[2] - board[0] - 2, 1), round(board[3] - board[1] - 2, 1)] if board else [0, 0]}
