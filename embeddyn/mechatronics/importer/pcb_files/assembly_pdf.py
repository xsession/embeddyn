"""An assembly drawing (PDF): reference designators where they are drawn, the board outline, and BOM tables.

Text comes from the PDF's own text (pdfplumber words with positions). On every page:

* **BOM tables**: a row whose cells name a designator column (Designator, Reference, Ref, RefDes, Part ...) and at
  least one of Value/Comment, Footprint/Package, Manufacturer Part Number/MPN, Qty starts a table. Tables drawn with
  ruling lines are read cell by cell (``extract_tables``); others column by column from the header words' x
  positions. Designator cells may list several parts (``R1, R3-R5``).
* **Drawn designators**: words like ``R12``, ``U3``, ``LED2`` outside the tables; when the PDF also has a BOM, only
  designators it lists count.
* **Board outline**: the largest rectangle that holds most of the drawn designators (else their spread).

A page without text that has pictures is a scanned page: it is rendered (pypdfium2) and reported as unreadable.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from .placement import expand_designators

REF = re.compile(r"^(?:R|C|L|D|U|Q|J|P|Y|X|F|K|SW|S|LED|TP|FB|T|IC|CN|BT|RN|RV|VR|M|H|JP|TR|Z|ZD|FID|MH|BZ|LS|"
                 r"MK|RLY|CR|VD|VT|XT|OSC|PS|E|A|B|G|W|SB|NTC|PTC|IR|CON|USB)\d{1,4}[A-Z]?$")

_BOM = {
    "ref": ("designator", "designators", "reference", "references", "ref", "refs", "refdes", "referencedesignator",
            "partreference", "refdesignators", "ref."),
    "value": ("value", "comment", "val", "partvalue", "values"),
    "package": ("footprint", "package", "pattern", "case", "packagecase", "footprintname"),
    "part_number": ("manufacturerpartnumber", "mfrpartnumber", "mpn", "partnumber", "mfrpn", "mfgpartnumber",
                    "manufacturerpn", "mfgpn", "orderno", "lcscpart", "lcsc"),
    "manufacturer": ("manufacturer", "mfr", "mfg", "manufacturername", "vendor"),
    "qty": ("qty", "quantity", "qnty", "count", "amount"),
    "description": ("description", "desc", "descr"),
}


def _key(text: str) -> str:
    return re.sub(r"[\s_\-.#:/()]+", "", text.lower())


def _field(text: str) -> str | None:
    key = _key(text)
    for name, synonyms in _BOM.items():
        if key in {_key(s) for s in synonyms}:
            return name
    return None


@dataclass
class BomRow:
    refs: list[str]
    value: str = ""
    package: str = ""
    part_number: str = ""
    manufacturer: str = ""
    description: str = ""
    qty: str = ""


@dataclass
class DrawnRef:
    ref: str
    page: int
    x: float                       # PDF points, from the left
    top: float                     # PDF points, from the top
    size: float = 0.0


@dataclass
class Page:
    index: int
    width: float
    height: float
    raster: bool = False
    side: str = "top"
    outline: tuple[float, float, float, float] | None = None       # x0, top, x1, bottom (points)
    outline_found: bool = False
    refs: list[DrawnRef] = field(default_factory=list)
    image: Path | None = None
    image_scale: float = 1.0       # image pixels per PDF point


@dataclass
class Assembly:
    path: Path
    pages: list[Page] = field(default_factory=list)
    bom: dict[str, BomRow] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


def _lines(words: list[dict], tol: float = 2.5) -> list[list[dict]]:
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"], 1), w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= tol:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w["x0"]) for r in rows]


def _phrases(line: list[dict]) -> list[tuple[float, float, str]]:
    out: list[list] = []
    for w in line:
        size = max(1.0, w["bottom"] - w["top"])
        if out and w["x0"] - out[-1][1] < 0.6 * size:
            out[-1][1] = w["x1"]
            out[-1][2] += " " + w["text"]
        else:
            out.append([w["x0"], w["x1"], w["text"]])
    return [tuple(p) for p in out]


def _header(phrases: list[tuple[float, float, str]]) -> dict[str, float] | None:
    columns: dict[str, float] = {}
    for x0, _, text in phrases:
        name = _field(text)
        if name and name not in columns:
            columns[name] = x0
    if "ref" in columns and len(columns) >= 2:
        return columns
    return None


def _add_row(bom: dict[str, BomRow], cells: dict[str, str]) -> int:
    refs = expand_designators(cells.get("ref", ""))
    if not refs:
        return 0
    for ref in refs:
        bom[ref] = BomRow(refs, cells.get("value", "").strip(), cells.get("package", "").strip(),
                          cells.get("part_number", "").strip(), cells.get("manufacturer", "").strip(),
                          cells.get("description", "").strip(), cells.get("qty", "").strip())
    return len(refs)


def _tables_ruled(page, bom: dict[str, BomRow]) -> list[tuple[float, float, float, float]]:
    areas = []
    try:
        tables = page.find_tables()
    except Exception:                                       # noqa: BLE001 - a malformed page: no ruled tables
        return areas
    for table in tables:
        rows = table.extract()
        if not rows:
            continue
        head = None
        for k, row in enumerate(rows[:3]):
            names = [_field(c or "") for c in row]
            if "ref" in names and sum(1 for n in names if n) >= 2:
                head = (k, names)
                break
        if head is None:
            continue
        k, names = head
        for row in rows[k + 1:]:
            cells = {n: (c or "").replace("\n", " ") for n, c in zip(names, row) if n}
            _add_row(bom, cells)
        areas.append(tuple(table.bbox))
    return areas


def _tables_words(lines: list[list[dict]], bom: dict[str, BomRow],
                  skip: list[tuple[float, float, float, float]]) -> list[tuple[float, float, float, float]]:
    areas = []
    k = 0
    while k < len(lines):
        line = lines[k]
        if any(_inside(w, a) for w in line for a in skip):
            k += 1
            continue
        columns = _header(_phrases(line))
        if not columns:
            k += 1
            continue
        order = sorted(columns.items(), key=lambda kv: kv[1])
        top = line[0]["top"]
        height = max(4.0, max(w["bottom"] - w["top"] for w in line))
        last_bottom = max(w["bottom"] for w in line)
        current: dict[str, str] | None = None
        rows: list[dict[str, str]] = []
        x0 = min(w["x0"] for w in line)
        x1 = max(w["x1"] for w in line)
        k += 1
        while k < len(lines):
            row = lines[k]
            if row[0]["top"] - last_bottom > 2.5 * height or _header(_phrases(row)):
                break
            cells: dict[str, str] = {}
            for w in row:
                name = None
                for col, cx in order:
                    if cx <= w["x0"] + 3.0:
                        name = col
                if name is None:
                    name = order[0][0]
                cells[name] = (cells.get(name, "") + " " + w["text"]).strip()
            if "ref" not in cells and current is not None:      # a wrapped cell: goes on the row above
                for name, text in cells.items():
                    current[name] = (current.get(name, "") + " " + text).strip()
            else:
                if "ref" in cells and current is not None and not any(n != "ref" for n in cells) and \
                        re.search(r"[,;]\s*$", current.get("ref", "")):
                    current["ref"] += " " + cells["ref"]
                else:
                    current = cells
                    rows.append(current)
            last_bottom = max(w["bottom"] for w in row)
            x0, x1 = min(x0, min(w["x0"] for w in row)), max(x1, max(w["x1"] for w in row))
            k += 1
        added = sum(_add_row(bom, r) for r in rows)
        if added:
            areas.append((x0, top, x1, last_bottom))
    return areas


def _inside(w: dict, area: tuple[float, float, float, float], margin: float = 1.0) -> bool:
    return area[0] - margin <= w["x0"] and w["x1"] <= area[2] + margin and \
        area[1] - margin <= w["top"] and w["bottom"] <= area[3] + margin


def _slanted_words(page) -> list[dict]:
    """Words written at an angle (a turned part's designator): the page's own word finder gives their letters one by
    one. Letters that follow each other with the same turn and size, closer than a wide letter, are one word."""
    words: list[dict] = []
    last = None
    for c in page.chars:
        a, b, _, d = (float(v) for v in c["matrix"][:4])
        size = math.hypot(a, b) * (float(c.get("size") or 1) if math.hypot(a, b) <= 1.5 else 1.0)
        if abs(b) < 0.02 * math.hypot(a, b) or not c["text"].strip():
            last = None
            continue
        x, y = (c["x0"] + c["x1"]) / 2, (c["top"] + c["bottom"]) / 2
        turn = math.atan2(b, a)
        if last and abs(turn - last[0]) < 0.02 and math.hypot(x - last[1], y - last[2]) < 1.3 * max(size, 1.0):
            w = words[-1]
            w["text"] += c["text"]
            w["x0"], w["x1"] = min(w["x0"], c["x0"]), max(w["x1"], c["x1"])
            w["top"], w["bottom"] = min(w["top"], c["top"]), max(w["bottom"], c["bottom"])
        else:
            words.append({"text": c["text"], "x0": c["x0"], "x1": c["x1"], "top": c["top"], "bottom": c["bottom"]})
        last = (turn, x, y)
    return words


def read_assembly(path: Path, render_dir: Path | None = None, dpi: int = 100, known: set[str] | None = None,
                  pages: list[int] | None = None) -> Assembly:
    """``known``: designators known from elsewhere (the schematic), which count whatever their letters are.
    ``pages``: the pages to read (1-based), all by default."""
    import pdfplumber
    known = known or set()
    path = Path(path)
    out = Assembly(path)
    raw_pages: list[tuple[Page, list[dict], list]] = []
    with pdfplumber.open(str(path)) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            if pages and number not in pages:
                continue
            info = Page(number, float(page.width), float(page.height))
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5)
            if not words and page.images:
                info.raster = True
            text = " ".join(w["text"] for w in words).lower()
            if re.search(r"\b(bottom|bot side|back side|solder side)\b", text) and \
                    not re.search(r"\b(top side|component side)\b", text):
                info.side = "bottom"
            areas = _tables_ruled(page, out.bom)
            areas += _tables_words(_lines(words), out.bom, areas)
            drawn = [w for w in words if (REF.match(w["text"]) or w["text"] in known) and
                     not any(_inside(w, a) for a in areas)]
            have = {w["text"] for w in drawn}
            drawn += [w for w in _slanted_words(page) if (REF.match(w["text"]) or w["text"] in known) and
                      w["text"] not in have and not any(_inside(w, a) for a in areas)]
            rects = [(float(r["x0"]), float(r["top"]), float(r["x1"]), float(r["bottom"])) for r in page.rects]
            for curve in list(page.curves) + list(page.lines):
                pts = curve.get("pts") or []
                if len(pts) >= 4:
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]
                    rects.append((min(xs), min(ys), max(xs), max(ys)))
            raw_pages.append((info, drawn, rects))
            out.pages.append(info)
    if out.bom:
        listed = set(out.bom)
        for info, drawn, rects in raw_pages:
            drawn[:] = [w for w in drawn if w["text"] in listed or w["text"] in known]
    for info, drawn, rects in raw_pages:
        info.refs = [DrawnRef(w["text"], info.index, (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2,
                              w["bottom"] - w["top"]) for w in drawn]
        info.outline, info.outline_found = _outline(info, rects)
    raster = [p for p in out.pages if p.raster]
    if raster:
        out.notes.append(f"{path.name}: page(s) {', '.join(str(p.index) for p in raster)} are pictures only "
                         "(a scan): their text could not be read; give the PDF exported by the EDA tool, or the "
                         "pick-and-place file")
    if render_dir is not None:
        _render(path, out, render_dir, dpi)
    if not out.bom and not any(p.refs for p in out.pages):
        out.notes.append(f"{path.name}: no designators and no BOM table found")
    return out


def _outline(info: Page, rects: list) -> tuple[tuple[float, float, float, float] | None, bool]:
    page_area = info.width * info.height
    refs = info.refs
    best = None
    for r in rects:
        w, h = r[2] - r[0], r[3] - r[1]
        if w < 20 or h < 20 or w * h > 0.92 * page_area or \
                w > 0.98 * info.width or h > 0.98 * info.height:         # the page's own frame
            continue
        inside = sum(1 for d in refs if r[0] <= d.x <= r[2] and r[1] <= d.top <= r[3])
        if refs and inside < max(1, 0.5 * len(refs)):
            continue
        score = (inside, w * h)
        if best is None or score > best[0]:
            best = (score, r)
    if best is not None:
        return best[1], True
    if refs:
        xs = [d.x for d in refs]
        ys = [d.top for d in refs]
        pad = 10.0
        return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad), False
    return None, False


def _render(path: Path, out: Assembly, folder: Path, dpi: int) -> None:
    try:
        import pypdfium2 as pdfium
    except ImportError:                                     # pragma: no cover - the venv has it
        out.notes.append("pypdfium2 is missing: the PDF pages are not shown")
        return
    folder.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(path))
    try:
        for info in out.pages:
            page = doc[info.index - 1]
            scale = dpi / 72.0
            # big pages: keep the picture below ~2400 px
            scale = min(scale, 2400.0 / max(info.width, info.height))
            image = page.render(scale=scale).to_pil().convert("RGB")
            target = folder / f"assembly-p{info.index}.png"
            image.save(target)
            info.image, info.image_scale = target, scale
    finally:
        doc.close()
