"""What a board's manual says about its shape: the size, and where the parts sit.

Manuals show the board from above with lines from each name ("LD2 (green LED)", "B1 USER button") to the part, and a
drawing with the dimensions. Both are read here: the lines as vectors, the numbers as text or, where the drawing is a
picture, with tesseract when it is installed. Needs pdfplumber; without it nothing is found and nothing fails."""
from __future__ import annotations

import io
import math
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

_TOP = re.compile(r"^\s*(?:figure|fig\.?)\s*\d+[.:]\s.*?(top\s+(layout|view|side|overlay)|(board|hardware|component|pcb)s?\s+(layout|placement|overview|location|view)|layout\s+of\s+the|"
                  r"(main|board|key)\s+(components|features)|board\s+top|block\s+location)", re.I | re.M)
_SIZE = re.compile(r"(\d{2,3}(?:\.\d+)?)\s*(?:mm)?\s*(?:x|×|X|by)\s*(\d{2,3}(?:\.\d+)?)\s*mm")
_DRAWING = re.compile(r"^\s*(?:figure|fig\.?)\s*\d+[.:]\s.*(mechanical|dimension|board outline)", re.I | re.M)
_REF = re.compile(r"\b(LD\d+|LED\d+|D\d{1,3}|B\d|SW\d+|S\d|BT\d|BTN\d|U\d{1,3}|CN\d+|J\d+|P\d+|JP\d+|X\d|Y\d|LCD\d?|MK\d|LS\d|BZ\d)\b")


@dataclass
class Callout:
    text: str
    refs: list[str]
    x: float                             # millimetres on the board, from its top left
    y: float
    way: tuple[float, float] = (0.0, 0.0)                  # which way the arrow points, length 1

    def into(self, depth: float) -> list[float]:
        """Inside the part: an arrow ends at its rim."""
        return [round(self.x + depth * self.way[0], 1), round(self.y + depth * self.way[1], 1)]


@dataclass
class Facts:
    size: tuple[float, float] | None = None
    source: str = ""                     # how the size is known
    callouts: list[Callout] = field(default_factory=list)
    page: int = 0                        # of the layout figure

    def find(self, *patterns: str) -> Callout | None:
        """The callout whose reference or words match one of the patterns, tried in order."""
        for pattern in patterns:
            for callout in self.callouts:
                if re.search(pattern, " ".join([*callout.refs, callout.text]), re.I):
                    return callout
        return None


def read(path: Path, size: tuple[float, float] | None = None, limit: int = 80) -> Facts:
    """``size``: the board's, when it is already known; it then decides which way round the figure is."""
    facts = Facts(size, "given" if size else "")
    try:
        import pdfplumber
    except ImportError:
        return facts
    try:
        with pdfplumber.open(str(path)) as pdf:
            texts = [(page, page.extract_text() or "") for page in pdf.pages[:limit]]
            layouts = [page for page, text in texts if _TOP.search(text) and not _contents(text)]
            figures = [f for f in (_figure(page) for page in layouts) if f]
            if facts.size is None:
                facts.size, facts.source = _stated(texts)
            sizes = [facts.size] if facts.size else []
            if not sizes:
                for page, text in texts:
                    if _DRAWING.search(text) and not _contents(text):
                        sizes = _drawn(page)
                        if not figures:                    # no layout: the drawing itself has to bear the size out
                            found = _board(_regions(page), sizes) if sizes else None
                            facts.size = found[2] if found else None
                        facts.source = f"the drawing on page {page.page_number}"
                        if sizes:
                            break
            best: tuple[float, Any] | None = None
            for figure in figures if sizes else ():
                found = _board(figure, sizes)
                if found is None:
                    continue
                score, region, size = found
                inside = _pointers(region, figure["arrows"])
                if len(inside) >= 3 and (best is None or len(inside) + score > best[0]):       # names stand beside the board
                    best = (len(inside) + score, (figure, region, inside, size))
            if best:
                figure, (x0, y0, x1, y1), inside, facts.size = best[1]
                facts.page = figure["page"].page_number
                w, h = facts.size if (x1 - x0 > y1 - y0) == (facts.size[0] > facts.size[1]) else facts.size[::-1]
                facts.size = (w, h)                        # as the figure shows the board
                for arrow in inside:
                    x, y = arrow["end"]
                    from_x, from_y = arrow["bend"]
                    far = math.dist((x, y), (from_x, from_y)) or 1.0
                    facts.callouts.append(Callout(arrow["text"], _REF.findall(arrow["text"]), round(min(w, max(0, (x - x0) / (x1 - x0) * w)), 1),
                                                  round(min(h, max(0, (y - y0) / (y1 - y0) * h)), 1), ((x - from_x) / far, (y - from_y) / far)))
            if facts.size is None:
                facts.source = ""
    except Exception as error:                             # a damaged or protected file is no reason to give up on the board
        facts.source = facts.source or f"unreadable: {error}"
    return facts


def _contents(text: str) -> bool:
    return len(re.findall(r"(?:\. ?){6,}", text)) > 4


def _stated(texts: list[tuple[Any, str]]) -> tuple[tuple[float, float] | None, str]:
    """A size in words, where the text speaks of the board."""
    for page, text in texts:
        for m in _SIZE.finditer(text):
            around = text[max(0, m.start() - 160):m.end() + 60].lower()
            w, h = float(m[1]), float(m[2])
            if 10 <= min(w, h) and max(w, h) <= 400 and re.search(r"board|pcb|kit\b", around) \
                    and not re.search(r"package|lqfp|qfn|bga|display|screen|lcd|antenna|prototyp|nfc|coil|chip size|module|foot ?print|distance", around[:170 + len(m[0])]):
                return (w, h), f"page {page.page_number}"
    return None, ""


def _inside(region: tuple[float, float, float, float], point: tuple[float, float], margin: float = 2.0) -> bool:
    return region[0] - margin <= point[0] <= region[2] + margin and region[1] - margin <= point[1] <= region[3] + margin


def _follow(a: tuple, b: tuple, start: tuple, strokes: list[tuple[tuple, tuple, str]]) -> tuple[tuple[float, float], tuple[float, float]]:
    """(far end, its last corner) of a line that may have corners."""
    bend = start
    at, used = (b if start == a else a), {(a, b)}
    for _ in range(4):
        following = next(((p, q) for p, q, _ in strokes if (p, q) not in used and min(math.dist(at, p), math.dist(at, q)) < 1.2 and math.dist(p, q) > 8), None)
        if following is None:
            break
        used.add(following)
        bend = at
        at = following[1] if math.dist(at, following[0]) < 1.2 else following[0]
    return at, bend


def _pointers(region: tuple[float, float, float, float], arrows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lines from a name beside the board to a place on it: one name a line, and the longest line of a name's pieces."""
    lines: dict[tuple, dict[str, Any]] = {}
    for arrow in arrows:
        if _inside(region, arrow["end"], 5.0) and not _inside(region, arrow["label"], 0.0) and not _on_edge(region, arrow):
            key = tuple(round(v) for v in arrow["end"])
            if key not in lines or arrow["far"] < lines[key]["far"]:
                lines[key] = arrow
    best: dict[tuple, dict[str, Any]] = {}
    for arrow in lines.values():
        key = (arrow["text"], round(arrow["end"][0] / 8), round(arrow["end"][1] / 8))
        if key not in best or best[key]["length"] < arrow["length"]:
            best[key] = arrow
    return list(best.values())


def _on_edge(region: tuple[float, float, float, float], arrow: dict[str, Any]) -> bool:
    """The line is the board's outline, not a pointer."""
    a, b = arrow["start"], arrow["end"]
    return any(abs(a[k % 2] - region[k]) < 2 and abs(b[k % 2] - region[k]) < 2 for k in range(4))


def _board(figure: dict[str, Any], sizes: list[tuple[float, float]]) -> tuple[float, tuple[float, float, float, float], tuple[float, float]] | None:
    """Where in a figure the board is: (score, region in points, the size that fits)."""
    import numpy as np
    page, scale = figure["page"], 150 / 72
    picture = np.asarray(page.to_image(resolution=150).original.convert("RGB"), dtype=np.int16)
    best = None
    for x0, y0, x1, y1 in figure["regions"]:
        left, top = max(0, int((x0 - 6) * scale)), max(0, int((y0 - 6) * scale))
        rivals: list[tuple[float, tuple[int, int, int, int], tuple[float, float]]] = []
        fit(picture[top:int((y1 + 6) * scale), left:int((x1 + 6) * scale)], sizes, rivals=rivals)
        rivals = sorted(rivals, reverse=True)[:60]
        for size in sizes[:1] if len(sizes) == 1 else ():  # a picture of the board alone
            if abs(math.log((x1 - x0) / (y1 - y0) * size[1] / size[0])) < 0.07:
                w, h = x1 - x0, y1 - y0                    # what is too much of it is the space around the board
                dx, dy = max(0.0, w - h * size[0] / size[1]) / 2, max(0.0, h - w * size[1] / size[0]) / 2
                rivals.append((2.2, (int((x0 + dx) * scale) - left, int((y0 + dy) * scale) - top, int((x1 - dx) * scale) - left, int((y1 - dy) * scale) - top), size))
        for score, (a, t, b, u), size in rivals:
            region = ((left + a) / scale, (top + t) / scale, (left + b) / scale, (top + u) / scale)
            arrows = figure.get("arrows") or []
            if arrows:                                     # the names stand beside the board, and their lines end on it
                score += 1.5 * len({p["text"] for p in _pointers(region, arrows) if _inside(region, p["end"], 0.0)}) / len({p["text"] for p in arrows})
            if best is None or score > best[0]:
                best = (score, region, size)
    return best if best and best[0] > 0.8 else None


def fit(area: Any, sizes: list[tuple[float, float]], least: float = 0.3, rivals: list | None = None) -> tuple[float, tuple[int, int, int, int], tuple[float, float]] | None:
    """The rectangle in a picture whose straight edges are the strongest and that has the proportions of one of the sizes:
    (score, (left, top, right, bottom) in pixels, the size). It covers at least ``least`` of the picture each way.
    ``rivals`` gets all that were considered."""
    import numpy as np
    if min(area.shape[:2]) < 60:
        return None
    area = area.astype(np.int16)
    wanted = [(math.log(w / h), (w, h)) for w, h in sizes]
    turned = [(-ratio, (w, h)) for ratio, (w, h) in wanted if len(sizes) == 1]
    biggest = max(w * h for w, h in sizes)
    across = (np.abs(np.diff(area, axis=1)).max(axis=2) > 14).astype(np.float32)          # edges that run down
    down = (np.abs(np.diff(area, axis=0)).max(axis=2) > 14).astype(np.float32)
    across = np.maximum(across, np.maximum(np.roll(across, 1, 1), np.roll(across, -1, 1)))
    down = np.maximum(down, np.maximum(np.roll(down, 1, 0), np.roll(down, -1, 0)))
    columns, rows = _peaks(across.mean(axis=0)), _peaks(down.mean(axis=1))
    sums_x = np.vstack([np.zeros((1, across.shape[1])), across.cumsum(axis=0)]).tolist()
    sums_y = np.hstack([np.zeros((down.shape[0], 1)), down.cumsum(axis=1)]).tolist()
    best: tuple[float, tuple[int, int, int, int], tuple[float, float]] | None = None
    edge = max(8, 0.02 * max(area.shape[:2])) + 8
    for a, b in ((a, b) for a in columns for b in columns if b - a > least * area.shape[1]):
        for t, u in ((t, u) for t in rows for u in rows if u - t > least * area.shape[0]):
            ratio = math.log((b - a) / (u - t))
            error, size = min((abs(ratio - r), size) for r, size in wanted + turned)
            if error > 0.025:
                continue
            rim = (a < edge) + (b > area.shape[1] - edge) + (t < edge) + (u > area.shape[0] - edge)
            sides = [(sums_x[u][a] - sums_x[t][a]) / (u - t), (sums_x[u][b] - sums_x[t][b]) / (u - t),
                     (sums_y[t][b] - sums_y[t][a]) / (b - a), (sums_y[u][b] - sums_y[u][a]) / (b - a)]
            score = sum(sides) / 4 + min(sides) - 6 * error + 0.5 * (b - a) * (u - t) / (area.shape[0] * area.shape[1]) + 0.6 * size[0] * size[1] / biggest
            score -= 0.15 * rim * (rim < 4)                # the frame of the picture is not the edge of the board
            if turned and abs(ratio - turned[0][0]) < abs(ratio - wanted[0][0]):
                score -= 0.3
            if rivals is not None:
                rivals.append((score, (a, t, b + 1, u + 1), size))
            if best is None or score > best[0]:
                best = (score, (a, t, b + 1, u + 1), size)
    return best


def _peaks(profile: Any, count: int = 26) -> list[int]:
    order = sorted(range(len(profile)), key=lambda k: -profile[k])
    out: list[int] = []
    for k in order:
        if all(abs(k - other) > 3 for other in out):
            out.append(k)
        if len(out) == count:
            break
    return sorted(out)


def _blocks(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Words in lines, and lines in labels: those of one label follow closely, one under the other."""
    lines: list[dict[str, Any]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        for line in lines:
            if abs(line["top"] - w["top"]) < 3 and -2 < w["x0"] - line["x1"] < 6:
                line["x1"], line["bottom"], line["text"] = w["x1"], max(line["bottom"], w["bottom"]), f"{line['text']} {w['text']}"
                break
        else:
            lines.append({k: w[k] for k in ("x0", "x1", "top", "bottom", "text")})
    out: list[dict[str, Any]] = []
    for line in sorted(lines, key=lambda l: l["top"]):
        for block in out:
            if _REF.match(line["text"]) and _REF.search(block["text"]):
                continue                                   # the next part's name
            if -2 < line["top"] - block["bottom"] < 4.5 and line["x0"] < block["x1"] + 2 and line["x1"] > block["x0"] - 2:
                block.update(x0=min(block["x0"], line["x0"]), x1=max(block["x1"], line["x1"]), bottom=line["bottom"], text=f"{block['text']} {line['text']}")
                break
        else:
            out.append(dict(line))
    return out


def _distance(block: dict[str, Any], point: tuple[float, float]) -> float:
    dx = max(block["x0"] - point[0], 0, point[0] - block["x1"])
    dy = max(block["top"] - point[1], 0, point[1] - block["bottom"])
    return math.hypot(dx, dy)


def _regions(page: Any) -> dict[str, Any]:
    """{regions, page}: the pictures, outlines and frames of a page that may show a board."""
    images = [r for r in _joined([(i["x0"], i["top"], i["x1"], i["bottom"]) for i in page.images if i["width"] > 20 and i["height"] > 20]) if r[2] - r[0] > 90 and r[3] - r[1] > 60]
    strokes = [(tuple(l["pts"][0]), tuple(l["pts"][-1]), str(l.get("stroking_color"))) for l in page.lines]
    regions = list(images)
    colors: dict[str, list] = {}
    for a, b, color in strokes:                            # an outline: long straight lines of one colour
        if (abs(a[0] - b[0]) < 0.5 or abs(a[1] - b[1]) < 0.5) and math.dist(a, b) > 60:
            colors.setdefault(color, []).append((a, b))
    for lines in colors.values():
        xs, ys = [p[0] for line in lines for p in line], [p[1] for line in lines for p in line]
        regions.append((min(xs), min(ys), max(xs), max(ys)))
    regions += [(r["x0"], r["top"], r["x1"], r["bottom"]) for r in page.rects if r["width"] > 90 and r["height"] > 60 and r["width"] < page.width * 0.75 and not r.get("fill")]
    regions = [r for r in regions if r[2] - r[0] > 80 and r[3] - r[1] > 50 and r[3] < page.height * 0.92 + 5]
    return {"regions": regions or [(page.width * 0.1, page.height * 0.1, page.width * 0.9, page.height * 0.9)], "page": page}


def _joined(tiles: list[tuple[float, float, float, float]]) -> list[tuple[float, float, float, float]]:
    """One picture is often stored in tiles that touch."""
    out: list[tuple[float, float, float, float]] = []
    for tile in tiles:
        touching = [r for r in out if tile[0] <= r[2] + 1 and tile[2] >= r[0] - 1
                    and tile[1] <= r[3] + 1 and tile[3] >= r[1] - 1]
        for r in touching:
            out.remove(r)
        all_of = [tile, *touching]
        out.append((min(r[0] for r in all_of), min(r[1] for r in all_of), max(r[2] for r in all_of), max(r[3] for r in all_of)))
    return out


def _figure(page: Any) -> dict[str, Any] | None:
    """{arrows: [{text, end}], regions: [where the board is somewhere in], page}."""
    body = (page.height * 0.08, page.height * 0.92)
    strokes = [(tuple(l["pts"][0]), tuple(l["pts"][-1]), str(l.get("stroking_color"))) for l in page.lines]
    regions = _regions(page)["regions"]
    if not regions:
        return None
    blocks = _blocks([w for w in page.extract_words(x_tolerance=1.5) if body[0] < w["top"] < body[1]])
    blocks = [b for b in blocks if len(b["text"]) < 90]
    arrows = []
    for a, b, _ in strokes:
        if math.dist(a, b) < 14:
            continue
        for start, end in ((a, b), (b, a)):                # which end is the name's shows once the board's place is known
            end, bend = _follow(a, b, start, strokes)
            near = sorted(((_distance(block, start), k) for k, block in enumerate(blocks)), key=lambda r: r[0])[:3]
            for distance, k in near:
                if distance <= 14 and any(_inside(r, end) for r in regions):
                    arrows.append({"text": blocks[k]["text"], "start": start, "end": end, "bend": bend, "length": math.dist(a, b), "far": distance,
                                   "label": ((blocks[k]["x0"] + blocks[k]["x1"]) / 2, (blocks[k]["top"] + blocks[k]["bottom"]) / 2)})
    return {"arrows": arrows, "regions": regions, "page": page} if len(arrows) >= 3 else None


def _drawn(page: Any) -> list[tuple[float, float]]:
    """The sizes a dimension drawing may mean: pairs of its largest numbers, width and height."""
    body = page.crop((0, page.height * 0.09, page.width, page.height * 0.9))        # without the page number
    sideways = " ".join(w["text"][::-1] for w in body.filter(lambda o: o.get("object_type") != "char" or not o.get("upright")).extract_words())
    values = _dimensions(f"{body.extract_text() or ''} {sideways}")
    if len(values) < 2:
        values |= _dimensions(_ocr(body))
    largest = sorted(values, reverse=True)[:7]
    if len(largest) < 3:                                   # a note with a length in it, not a drawing
        return []
    return [(w, h) for w in largest for h in largest if w != h and max(w, h) >= 20]


def _dimensions(text: str) -> set[float]:
    """The numbers with decimals or a unit, so that no pin or part number is taken for a length."""
    found = re.findall(r"(?<![\d.,])(\d{2,3}[.,]\d{1,2}|\d{2,3}(?=\s?mm))(?!\d)", text)
    return {v for v in (float(x.replace(",", ".")) for x in found) if 10 <= v <= 400}


def _ocr(page: Any) -> str:
    """The text of a picture, read upright and turned to both sides."""
    out = ""
    if not shutil.which("tesseract"):
        return out
    try:
        picture = page.to_image(resolution=280).original.convert("L")
        for turned in (picture, picture.rotate(90, expand=True), picture.rotate(-90, expand=True)):
            buffer = io.BytesIO()
            turned.save(buffer, "PNG")
            answer = subprocess.run(["tesseract", "-", "-", "--psm", "11"], input=buffer.getvalue(), capture_output=True, timeout=60)
            out += answer.stdout.decode("utf-8", "replace") + "\n"
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return out


# --- the chip ---------------------------------------------------------------------------------------------------------

# body (mm) and pins of the usual packages
BODIES = {"LQFP": {32: 7.0, 44: 10.0, 48: 7.0, 64: 10.0, 80: 12.0, 100: 14.0, 128: 14.0, 144: 20.0, 176: 24.0, 208: 28.0},
          "QFN": {16: 3.0, 20: 4.0, 24: 4.0, 28: 4.0, 32: 5.0, 36: 6.0, 40: 6.0, 48: 7.0, 56: 7.0, 64: 9.0, 68: 8.0, 73: 7.0, 80: 10.0},
          "BGA": {64: 5.0, 73: 7.0, 81: 8.0, 94: 5.0, 100: 8.0, 132: 7.0, 144: 10.0, 169: 7.0, 176: 10.0, 196: 12.0, 216: 13.0, 240: 14.0, 265: 14.0, 289: 14.0}}


def package(*texts: str) -> tuple[str, int, float] | None:
    """(family, pins, body in mm) of the first package a text names."""
    for text in texts:
        for m in re.finditer(r"\b[A-Z]{0,4}?(QFP|QFN|BGA|QFN|DFN)[A-Z]?[- ]?(\d{2,3})\b|\b(\d{2,3})[- ]?(?:pin|lead|ball)?[- ]?[A-Z]{0,3}(QFP|QFN|BGA)\b", text):
            family, pins = (m[1] or m[4]), int(m[2] or m[3])
            table = BODIES["LQFP" if family == "QFP" else "BGA" if family == "BGA" else "QFN"]
            if pins in table:
                return ("LQFP" if family == "QFP" else "BGA" if family == "BGA" else "QFN"), pins, table[pins]
    return None
