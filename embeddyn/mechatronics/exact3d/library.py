"""Part models from KiCad's 3-D library, and generated bodies for the rest.

Where the models are: the folders in ``EMBEDDYN_KICAD_3D`` (several separated by the path separator), then KiCad's own
variables (``KICAD9_3DMODEL_DIR`` ... ``KISYS3DMOD``), then the usual install places. A folder may hold the library as
KiCad installs it (``Resistor_SMD.3dshapes/R_0603_1608Metric.wrl``) or zipped per family (``Resistor_SMD.wrl.zip``),
or loose ``.wrl`` files. Only VRML (.wrl) is read; a model given as .step is looked up as .wrl beside it.

The models are licensed CC-BY-SA 4.0 with an exception for designs that use them: embeddyn never ships them. It reads
them where the user keeps them and keeps converted meshes in one cache file (``~/.cache/embeddyn/kicad3d.sqlite``,
or ``EMBEDDYN_3D_CACHE`` for its folder).

``candidates(footprint, package, ref, value)`` turns a footprint or package name as CAD tools and pick-and-place files
write it into KiCad library names (``0603`` + R1 -> ``Resistor_SMD/R_0603_1608Metric``).
"""
from __future__ import annotations

import io
import json
import os
import re
import sqlite3
import sys
import threading
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import vrml

ENV = "EMBEDDYN_KICAD_3D"
CACHE_ENV = "EMBEDDYN_3D_CACHE"
VERSION = 1
KICAD_VARS = ("KICAD10_3DMODEL_DIR", "KICAD9_3DMODEL_DIR", "KICAD8_3DMODEL_DIR", "KICAD7_3DMODEL_DIR",
              "KICAD6_3DMODEL_DIR", "KISYS3DMOD")
INSTALLED = ("/usr/share/kicad/3dmodels", "/usr/local/share/kicad/3dmodels",
             "/Applications/KiCad/KiCad.app/Contents/SharedSupport/3dmodels",
             "C:/Program Files/KiCad/10.0/share/kicad/3dmodels", "C:/Program Files/KiCad/9.0/share/kicad/3dmodels",
             "C:/Program Files/KiCad/8.0/share/kicad/3dmodels")

_lock = threading.Lock()
_listing: dict[str, tuple[Path, str, set[str]]] | None = None       # family -> (where, kind, names)
_listing_roots: tuple | None = None
_models: dict[str, vrml.Model | None] = {}


def roots() -> list[Path]:
    """The folders that hold a KiCad 3-D library, first the user's choice."""
    out: list[Path] = []
    for text in [*os.environ.get(ENV, "").split(os.pathsep), *(os.environ.get(v, "") for v in KICAD_VARS)]:
        if text.strip():
            path = Path(text.strip()).expanduser()
            if path.is_dir() and path not in out:
                out.append(path)
    if not os.environ.get(ENV):
        for text in INSTALLED:
            path = Path(text)
            if path.is_dir() and path not in out:
                out.append(path)
    return out


def forget() -> None:
    """Read the library's folders and models again (after the environment changed)."""
    global _listing, _listing_roots
    with _lock:
        _listing = _listing_roots = None
        _models.clear()


def available() -> bool:
    return bool(_families())


def _families() -> dict[str, tuple[Path, str, set[str]]]:
    """family -> (zip file or folder, 'zip' | 'dir', model names without .wrl)."""
    global _listing, _listing_roots
    places = tuple(roots())
    with _lock:
        if _listing is not None and _listing_roots == places:
            return _listing
        found: dict[str, tuple[Path, str, set[str]]] = {}
        for root in places:
            for entry in sorted(root.iterdir()):
                name = entry.name
                if entry.is_file() and name.endswith(".wrl.zip"):
                    family = name[:-len(".wrl.zip")].removesuffix(".3dshapes")
                    try:
                        with zipfile.ZipFile(entry) as z:
                            names = {Path(n).name[:-4] for n in z.namelist() if n.lower().endswith(".wrl")}
                    except (OSError, zipfile.BadZipFile):
                        continue
                    found.setdefault(family, (entry, "zip", names))
                elif entry.is_dir() and name.endswith(".3dshapes"):
                    names = {p.name[:-4] for p in entry.iterdir() if p.name.lower().endswith(".wrl")}
                    found.setdefault(name[:-len(".3dshapes")], (entry, "dir", names))
            loose = {p.name[:-4] for p in root.glob("*.wrl")}
            if loose:
                found.setdefault("", (root, "dir", loose))
        _listing, _listing_roots = found, places
        return found


# --- names ------------------------------------------------------------------------------------------------------

METRIC = {"01005": "0402", "0201": "0603", "0402": "1005", "0603": "1608", "0805": "2012", "1206": "3216",
          "1210": "3225", "1806": "4516", "1812": "4532", "2010": "5025", "2512": "6332", "2220": "5750"}
CHIP_FAMILY = {"R": ("Resistor_SMD", "R"), "C": ("Capacitor_SMD", "C"), "L": ("Inductor_SMD", "L"),
               "FB": ("Inductor_SMD", "L"), "D": ("Diode_SMD", "D"), "LED": ("LED_SMD", "LED"),
               "F": ("Fuse", "Fuse")}
SOIC = {8: "SOIC-8_3.9x4.9mm_P1.27mm", 14: "SOIC-14_3.9x8.7mm_P1.27mm", 16: "SOIC-16_3.9x9.9mm_P1.27mm"}
SOIC_W = {16: "SOIC-16W_7.5x10.3mm_P1.27mm", 18: "SOIC-18W_7.5x11.6mm_P1.27mm", 20: "SOIC-20W_7.5x12.8mm_P1.27mm",
          24: "SOIC-24W_7.5x15.4mm_P1.27mm", 28: "SOIC-28W_7.5x17.9mm_P1.27mm"}
TSSOP = {8: "TSSOP-8_4.4x3mm_P0.65mm", 14: "TSSOP-14_4.4x5mm_P0.65mm", 16: "TSSOP-16_4.4x5mm_P0.65mm",
         20: "TSSOP-20_4.4x6.5mm_P0.65mm", 24: "TSSOP-24_4.4x7.8mm_P0.65mm", 28: "TSSOP-28_4.4x9.7mm_P0.65mm"}
QFP = {32: "7x7mm_P0.8mm", 44: "10x10mm_P0.8mm", 48: "7x7mm_P0.5mm", 64: "10x10mm_P0.5mm", 80: "12x12mm_P0.5mm",
       100: "14x14mm_P0.5mm", 144: "20x20mm_P0.5mm", 176: "24x24mm_P0.5mm"}
SOT = {"SOT-23": "SOT-23", "SOT-23-3": "SOT-23", "TO-236": "SOT-23", "SOT-23-5": "SOT-23-5", "SOT-25": "SOT-23-5",
       "SOT-753": "SOT-23-5", "SOT-23-6": "SOT-23-6", "SOT-26": "SOT-23-6", "SOT-23-8": "SOT-23-8",
       "SOT-323": "SOT-323_SC-70", "SC-70": "SOT-323_SC-70", "SOT-353": "SOT-353_SC-70-5",
       "SC-70-5": "SOT-353_SC-70-5", "SOT-363": "SOT-363_SC-70-6", "SC-70-6": "SOT-363_SC-70-6",
       "SOT-89": "SOT-89-3", "SOT-89-3": "SOT-89-3", "SOT-223": "SOT-223-3_TabPin2", "SOT-223-3": "SOT-223-3_TabPin2",
       "SOT-143": "SOT-143", "SOT-523": "SOT-523", "SOT-416": "SOT-416", "DPAK": "TO-252-2",
       "TO-252": "TO-252-2", "D2PAK": "TO-263-2", "TO-263": "TO-263-2"}
DIODE = {"SOD-123": "D_SOD-123", "SOD-123F": "D_SOD-123F", "SOD-323": "D_SOD-323", "SOD-523": "D_SOD-523",
         "SOD-923": "D_SOD-923", "SMA": "D_SMA", "SMB": "D_SMB", "SMC": "D_SMC", "DO-214AC": "D_SMA",
         "DO-214AA": "D_SMB", "DO-214AB": "D_SMC", "MINIMELF": "D_MiniMELF", "MELF": "D_MELF", "SOD-80": "D_MiniMELF"}


def _clean(text: str) -> str:
    return text.strip().replace(" ", "_")


def candidates(footprint: str = "", package: str = "", ref: str = "", value: str = "") -> list[str]:
    """KiCad 3-D library names ("Family/Name", or "/Name" for any family) for a part, best first."""
    out: list[str] = []

    def add(name: str) -> None:
        if name and name not in out:
            out.append(name)
    prefix = (re.match(r"[A-Za-z]+", ref or "") or [""])[0].upper()
    texts = [t for t in (footprint, package) if t]
    for text in texts:
        if ":" in text:                                        # Library:Footprint, as KiCad writes it
            lib, name = text.split(":", 1)
            add(f"{_clean(lib)}/{_clean(name)}")
            add(f"/{_clean(name)}")
    for text in texts:
        name = _clean(text.split(":")[-1])
        upper = name.upper()
        m = re.search(r"(?:^|[_\-])(?:(R|C|L|D|LED|F|FB|CP)_?)?(01005|0201|0402|0603|0805|1206|1210|1806|1812|2010|2512|2220)"
                      r"(?:_(\d{4})Metric)?(?:$|[_\-])", upper)
        if m or re.fullmatch(r"(?:(R|C|L|D|LED|F|FB)_?)?(\d{4,5})", upper):
            m = m or re.fullmatch(r"(?:(R|C|L|D|LED|F|FB)_?)?(\d{4,5})", upper)
            size = m.group(2)
            kind = (m.group(1) or "").upper()
            if not kind:
                kind = "LED" if prefix == "LED" or (prefix == "D" and "LED" in (value + text).upper()) else prefix
            if kind == "CP":
                kind = "C"
            if size in METRIC:
                family, short = CHIP_FAMILY.get(kind, ("Resistor_SMD", "R"))
                add(f"{family}/{short}_{size}_{METRIC[size]}Metric")
        m = re.search(r"SOIC-?(\d+)(W)?", upper) or re.search(r"(?:^|_)SO-?(\d+)(W)?(?:$|_)", upper)
        if m:
            n = int(m.group(1))
            wide = m.group(2) or "7.5X" in upper or n > 16
            add(f"Package_SO/{(SOIC_W if wide else SOIC).get(n, '')}" if (SOIC_W if wide else SOIC).get(n) else "")
        m = re.search(r"TSSOP-?(\d+)", upper)
        if m and int(m.group(1)) in TSSOP:
            add(f"Package_SO/{TSSOP[int(m.group(1))]}")
        m = re.search(r"(?:MSOP|VSSOP)-?(\d+)", upper)
        if m:
            add(f"Package_SO/MSOP-{m.group(1)}_3x3mm_P{'0.65' if int(m.group(1)) <= 8 else '0.5'}mm")
        m = re.search(r"([LT])QFP-?(\d+)", upper)
        if m and int(m.group(2)) in QFP:
            add(f"Package_QFP/{m.group(1)}QFP-{m.group(2)}_{QFP[int(m.group(2))]}")
        m = re.search(r"(V|W|U)?QFN-?(\d+)(?:[-_](\d+(?:\.\d+)?)X(\d+(?:\.\d+)?))?", upper.replace(" ", "_"))
        if m:
            size = f"_{m.group(3)}x{m.group(4)}mm" if m.group(3) else ""
            add(f"Package_DFN_QFN/~QFN-{m.group(2)}-1EP{size}")
            add(f"Package_DFN_QFN/~QFN-{m.group(2)}{size}")
        m = re.search(r"(?:^|[_\-])(?:P)?DIP-?(\d+)", upper)
        if m:
            n = int(m.group(1))
            add(f"Package_DIP/DIP-{n}_W{'15.24' if n >= 24 and 'W7.62' not in upper else '7.62'}mm")
        for key, model in SOT.items():
            if re.search(rf"(?:^|[_\-\s]){re.escape(key)}(?:$|[_\s])", upper):
                add(f"Package_TO_SOT_SMD/{model}")
                break
        for key, model in DIODE.items():
            if re.search(rf"(?:^|[_\-\s]){re.escape(key)}(?:$|[_\s])", upper):
                add(f"Diode_SMD/{model}")
                break
        m = re.search(r"(?:PIN_?HEADER|HDR|HEADER|PINHD|CONN_PIN|^PH)[_\-\s]?(\d+)X0?(\d+)", upper) or \
            re.fullmatch(r"(\d)X0?(\d+)", upper)
        if m:
            rows, cols = int(m.group(1)), int(m.group(2))
            if rows > cols:
                rows, cols = cols, rows
            pitch = "1.27" if "1.27" in upper else "2.54"
            add(f"Connector_PinHeader_{pitch}mm/PinHeader_{rows}x{cols:02d}_P{pitch}mm_Vertical")
        m = re.search(r"(?:PIN_?SOCKET|SOCKET|FEMALE)[_\-\s]?(\d+)X0?(\d+)", upper)
        if m:
            rows, cols = sorted((int(m.group(1)), int(m.group(2))))
            add(f"Connector_PinSocket_2.54mm/PinSocket_{rows}x{cols:02d}_P2.54mm_Vertical")
        m = re.search(r"LED[_\-\s]?(?:D)?(3|5)(?:\.0)?MM|(3|5)MM[_\-\s]?LED", upper)
        if m:
            add(f"LED_THT/LED_D{m.group(1) or m.group(2)}.0mm")
        if re.search(r"HC-?49", upper):
            add("Crystal/Crystal_HC49-U_Vertical" if "SMD" not in upper else "Crystal/Crystal_SMD_HC49-SD")
        m = re.search(r"(?:CRYSTAL|XTAL)?[_\-\s]?(?:SMD)?[_\-\s]?(3225|2520|2016|5032|7050)", upper)
        if m and (prefix in ("Y", "X") or "CRYSTAL" in upper or "XTAL" in upper):
            sizes = {"3225": "3225-4Pin_3.2x2.5mm", "2520": "2520-4Pin_2.5x2.0mm", "2016": "2016-4Pin_2.0x1.6mm",
                     "5032": "5032-2Pin_5.0x3.2mm", "7050": "7050-2Pin_7.0x5.0mm"}
            add(f"Crystal/Crystal_SMD_{sizes[m.group(1)]}")
        add(f"/{name}")
    m = re.search(r"CONN_(\d+)X0?(\d+)", (value or "").upper())
    if m and prefix in ("J", "P", "CN", "CON", "X") and not any("Pin" in c for c in out):
        rows, cols = sorted((int(m.group(1)), int(m.group(2))))      # the symbol's name: a 2.54 mm header
        add(f"Connector_PinHeader_2.54mm/PinHeader_{rows}x{cols:02d}_P2.54mm_Vertical")
    return [c for c in out if c]


def find(candidate: str) -> tuple[Path, str, str] | None:
    """Where a library name is: (zip or folder, kind, file name). ``~`` before a name: the first model that starts
    with it; an empty family: any family."""
    families = _families()
    family, _, name = candidate.partition("/")
    prefix = name.startswith("~")
    name = name.lstrip("~")
    pools = [families[family]] if family in families else ([] if family else list(families.values()))
    for where, kind, names in pools:
        if prefix:
            hits = sorted(n for n in names if n.startswith(name))
            if hits:
                return where, kind, hits[0] + ".wrl"
        elif name in names:
            return where, kind, name + ".wrl"
    return None


def model_path(text: str) -> str:
    """A ``(model ...)`` path of a .kicad_pcb as a library name: Family/Name."""
    text = re.sub(r"\$\{[^}]*\}|\$\([^)]*\)", "", text).replace("\\", "/")
    parts = [p for p in text.split("/") if p]
    if not parts:
        return ""
    name = re.sub(r"\.(wrl|step|stp|wings|x3d|igs|iges)$", "", parts[-1], flags=re.I)
    family = parts[-2].removesuffix(".3dshapes") if len(parts) > 1 else ""
    return f"{family}/{name}"


# --- the cache --------------------------------------------------------------------------------------------------

def cache_file() -> Path:
    folder = os.environ.get(CACHE_ENV)
    base = Path(folder).expanduser() if folder else Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "embeddyn"
    return base / "kicad3d.sqlite"


def _pack(model: vrml.Model) -> bytes:
    head = []
    blobs = []
    for m in model.meshes:
        head.append({"material": m.material, "color": [float(c) for c in m.color], "alpha": float(m.alpha), "metal": bool(m.metal),
                     "shine": float(m.shine), "points": int(len(m.positions)), "triangles": int(len(m.triangles))})
        blobs += [m.positions.astype("<f4").tobytes(), m.normals.astype("<f4").tobytes(),
                  m.triangles.astype("<u4").tobytes()]
    text = json.dumps(head).encode()
    return zlib.compress(len(text).to_bytes(4, "little") + text + b"".join(blobs), 6)


def _unpack(data: bytes) -> vrml.Model:
    raw = zlib.decompress(data)
    n = int.from_bytes(raw[:4], "little")
    head = json.loads(raw[4:4 + n])
    at = 4 + n
    meshes = []
    for h in head:
        p, t = h["points"], h["triangles"]
        pos = np.frombuffer(raw, "<f4", p * 3, at).reshape(-1, 3)
        at += p * 12
        nor = np.frombuffer(raw, "<f4", p * 3, at).reshape(-1, 3)
        at += p * 12
        tri = np.frombuffer(raw, "<u4", t * 3, at).reshape(-1, 3)
        at += t * 12
        meshes.append(vrml.Mesh(h["material"], tuple(h["color"]), h["alpha"], h["metal"], h["shine"], pos, nor, tri))
    return vrml.Model(meshes)


def _db() -> sqlite3.Connection | None:
    path = cache_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(path), timeout=10)
        db.execute("CREATE TABLE IF NOT EXISTS models (key TEXT PRIMARY KEY, data BLOB)")
        return db
    except (OSError, sqlite3.Error):
        return None


def load(candidate: str) -> tuple[vrml.Model, str] | None:
    """The model of a library name, converted once and then taken from the cache: (model, Family/Name)."""
    found = find(candidate)
    if found is None:
        return None
    where, kind, member = found
    family = where.name.removesuffix(".wrl.zip").removesuffix(".3dshapes")
    source = where / member if kind == "dir" else where
    try:
        stat = source.stat()
    except OSError:
        return None
    key = f"v{VERSION}|{source}|{member}|{stat.st_mtime_ns}|{stat.st_size}"
    if key in _models:
        model = _models[key]
        return (model, f"{family}/{member[:-4]}") if model is not None else None
    model = None
    db = _db()
    if db is not None:
        try:
            row = db.execute("SELECT data FROM models WHERE key = ?", (key,)).fetchone()
            if row:
                model = _unpack(row[0])
        except (sqlite3.Error, zlib.error, ValueError):
            model = None
    if model is None:
        try:
            if kind == "zip":
                with zipfile.ZipFile(where) as z:
                    text = z.read(next(n for n in z.namelist() if Path(n).name == member)).decode("latin-1")
            else:
                text = (where / member).read_text(encoding="latin-1")
            model = vrml.read(text)
        except (OSError, StopIteration, KeyError, vrml.VrmlError, ValueError) as error:
            print(f"exact3d: {member}: {error}", file=sys.stderr)
            model = None
        if model is not None and db is not None:
            try:
                with db:
                    db.execute("INSERT OR REPLACE INTO models VALUES (?, ?)", (key, _pack(model)))
            except sqlite3.Error:
                pass
    if db is not None:
        db.close()
    _models[key] = model
    if len(_models) > 400:
        _models.pop(next(iter(_models)))
    return (model, f"{family}/{member[:-4]}") if model is not None else None


@dataclass
class Found:
    model: vrml.Model
    name: str


def best(names: list[str]) -> Found | None:
    for name in names:
        got = load(name)
        if got is not None:
            return Found(*got)
    return None


def read_bytes(data: bytes) -> vrml.Model:
    """A model from the bytes of a .wrl (or a gzipped one)."""
    if data[:2] == b"\x1f\x8b":
        import gzip
        data = gzip.decompress(data)
    return vrml.read(io.BytesIO(data).read().decode("latin-1"))
