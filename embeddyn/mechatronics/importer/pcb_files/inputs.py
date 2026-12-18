"""Which manufacturing file is which: unpack a .zip safely, sort files into Gerber layers, drill files, placement,
IPC-D-356 and PDF, and name each Gerber layer's function.

Layer functions come from the X2 ``%TF.FileFunction%`` first, else from the file name: KiCad (``-F_Cu``,
``-B_Cu``, ``-In1_Cu``, ``-F_Mask``, ``-F_Paste``, ``-F_Silkscreen``/``-F_SilkS``, ``-Edge_Cuts``), Protel/Altium
(``.GTL .GBL .G1.. .GP1.. .GTO .GBO .GTS .GBS .GTP .GBP .GKO .GM1``), Eagle (``.cmp .sol .plc .pls .stc .sts .crc
.crs``) and plain words (top/bottom + copper/mask/paste/silk, outline, profile).
"""
from __future__ import annotations

import re
import shutil
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .excellon import is_excellon
from .gerber import is_gerber
from .placement import looks_like_ipc356, looks_like_placement

MAX_FILES = 400
MAX_FILE = 64 * 1024 * 1024            # bytes, one unpacked file
MAX_TOTAL = 256 * 1024 * 1024          # bytes, all unpacked files

DRILL_SUFFIXES = {".drl", ".xln", ".exc", ".drd", ".tap", ".nc", ".drill", ".txt"}
PLACEMENT_SUFFIXES = {".pos", ".csv", ".txt", ".xy", ".mnt", ".cpl", ".pnp"}
IPC_SUFFIXES = {".ipc", ".d356", ".356", ".ipc356", ".net", ".txt"}
SKIP_SUFFIXES = {".gbrjob", ".kicad_pcb", ".kicad_pro", ".kicad_sch", ".png", ".jpg", ".jpeg", ".html", ".htm",
                 ".md", ".json", ".xlsx", ".xls", ".ods", ".step", ".stp", ".wrl", ".zip", ".rar", ".7z"}


@dataclass
class LayerInfo:
    kind: str                     # copper | mask | paste | silk | outline | component | other
    side: str = ""                # top | bottom | inner | ""
    order: int = 0                # copper: 1 = top ... n = bottom (inner layers by their number)
    source: str = ""              # x2 | name

    def label(self) -> str:
        if self.kind == "copper" and self.side == "inner":
            return f"copper In{self.order - 1}"
        return f"{self.kind} {self.side}".strip()


@dataclass
class Sorted:
    gerbers: list[Path] = field(default_factory=list)
    drills: list[Path] = field(default_factory=list)
    placements: list[Path] = field(default_factory=list)
    ipc: list[Path] = field(default_factory=list)
    pdfs: list[Path] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def unzip(archive: Path, folder: Path) -> list[Path]:
    """Unpack ``archive`` into ``folder``: no absolute paths, no ``..``, no links, size limits."""
    folder.mkdir(parents=True, exist_ok=True)
    root = folder.resolve()
    out: list[Path] = []
    total = 0
    with zipfile.ZipFile(archive) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES:
            raise ValueError(f"{archive.name}: more than {MAX_FILES} files")
        for info in infos:
            name = PurePosixPath(info.filename.replace("\\", "/"))
            if name.is_absolute() or ".." in name.parts or not name.parts or ":" in name.parts[0]:
                raise ValueError(f"{archive.name}: unsafe path {info.filename!r}")
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise ValueError(f"{archive.name}: link {info.filename!r} refused")
            if info.file_size > MAX_FILE:
                raise ValueError(f"{archive.name}: {info.filename} is larger than {MAX_FILE // 2**20} MB")
            total += info.file_size
            if total > MAX_TOTAL:
                raise ValueError(f"{archive.name}: more than {MAX_TOTAL // 2**20} MB unpacked")
            if name.name.startswith(".") or "__MACOSX" in name.parts:
                continue
            target = (root / Path(*name.parts)).resolve()
            if root not in target.parents:
                raise ValueError(f"{archive.name}: unsafe path {info.filename!r}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as dst:
                copied = 0
                while True:
                    chunk = src.read(1 << 20)
                    if not chunk:
                        break
                    copied += len(chunk)
                    if copied > MAX_FILE:            # the header lied about the size
                        raise ValueError(f"{archive.name}: {info.filename} is larger than {MAX_FILE // 2**20} MB")
                    dst.write(chunk)
            out.append(target)
    return out


def expand(inputs: list[Path], unpack: Path) -> list[Path]:
    """Folders (recursively, at most MAX_FILES files) and .zip archives (unpacked under ``unpack``) to files."""
    files: list[Path] = []
    for item in inputs:
        item = Path(item)
        if item.is_dir():
            found = sorted(p for p in item.rglob("*") if p.is_file() and not p.name.startswith("."))
            if len(found) > MAX_FILES:
                raise ValueError(f"{item}: more than {MAX_FILES} files")
            for p in found:
                if p.suffix.lower() == ".zip":
                    files += unzip(p, unpack / _clean(p.stem))
                else:
                    files.append(p)
        elif item.suffix.lower() == ".zip":
            if unpack.exists() and (unpack / _clean(item.stem)).exists():
                shutil.rmtree(unpack / _clean(item.stem))
            files += unzip(item, unpack / _clean(item.stem))
        elif item.is_file():
            files.append(item)
        else:
            raise FileNotFoundError(str(item))
    return files


def _clean(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._")[:60] or "files"


def _head(path: Path, n: int = 200_000) -> str:
    with open(path, "rb") as f:
        data = f.read(n)
    if b"\x00" in data[:4096]:
        return ""
    return data.decode("latin-1", errors="replace")


def sort_files(files: list[Path]) -> Sorted:
    out = Sorted()
    for path in files:
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            out.pdfs.append(path)
            continue
        if suffix in SKIP_SUFFIXES:
            out.skipped.append(path.name)
            continue
        if path.stat().st_size > MAX_FILE:
            out.skipped.append(f"{path.name} (too large)")
            continue
        text = _head(path)
        if not text:
            out.skipped.append(path.name)
            continue
        if is_excellon(text):
            out.drills.append(path)
        elif is_gerber(text):
            out.gerbers.append(path)
        elif looks_like_ipc356(text):
            out.ipc.append(path)
        elif looks_like_placement(text):
            out.placements.append(path)
        else:
            out.skipped.append(path.name)
    return out


_PROTEL = {".gtl": ("copper", "top"), ".gbl": ("copper", "bottom"), ".gto": ("silk", "top"),
           ".gbo": ("silk", "bottom"), ".gts": ("mask", "top"), ".gbs": ("mask", "bottom"),
           ".gtp": ("paste", "top"), ".gbp": ("paste", "bottom"), ".gko": ("outline", ""), ".gm1": ("outline", ""),
           ".gml": ("outline", ""), ".gm": ("outline", ""), ".oln": ("outline", ""), ".dim": ("outline", ""),
           ".cmp": ("copper", "top"), ".top": ("copper", "top"), ".sol": ("copper", "bottom"),
           ".bot": ("copper", "bottom"), ".plc": ("silk", "top"), ".pls": ("silk", "bottom"),
           ".stc": ("mask", "top"), ".sts": ("mask", "bottom"), ".crc": ("paste", "top"), ".crs": ("paste", "bottom"),
           ".smt": ("mask", "top"), ".smb": ("mask", "bottom"), ".spt": ("paste", "top"), ".spb": ("paste", "bottom"),
           ".sst": ("silk", "top"), ".ssb": ("silk", "bottom"), ".slk": ("silk", "top"), ".bsk": ("silk", "bottom"),
           ".bor": ("outline", ""), ".out": ("outline", "")}


def identify(path: Path, file_function: list[str]) -> LayerInfo:
    """The layer a Gerber file images: X2 file function, else its name."""
    if file_function:
        f = file_function
        head = f[0].lower()
        side = _x2_side(f[-1] if len(f) > 1 else "")
        if head == "copper":
            m = re.match(r"L(\d+)", f[1] if len(f) > 1 else "")
            order = int(m.group(1)) if m else (1 if side == "top" else 99)
            return LayerInfo("copper", side or "inner", order, "x2")
        if head == "soldermask":
            return LayerInfo("mask", side, 0, "x2")
        if head == "paste":
            return LayerInfo("paste", side, 0, "x2")
        if head == "legend":
            return LayerInfo("silk", side, 0, "x2")
        if head == "profile":
            return LayerInfo("outline", "", 0, "x2")
        if head == "component":
            return LayerInfo("component", side, 0, "x2")
        if head in ("plated", "nonplated"):
            return LayerInfo("other", "", 0, "x2")
        return LayerInfo("other", side, 0, "x2")
    name = path.name.lower()
    stem = path.stem.lower()
    m = re.search(r"in(\d+)[._]cu", name)
    if m:
        return LayerInfo("copper", "inner", int(m.group(1)) + 1, "name")
    for key, kind in (("cu", "copper"), ("mask", "mask"), ("paste", "paste"), ("silkscreen", "silk"),
                      ("silks", "silk")):
        m = re.search(rf"(?:^|[-_.])([fb])[._]{key}(?:$|[-_.])", name)
        if m:
            return LayerInfo(kind, "top" if m.group(1) == "f" else "bottom", 1 if m.group(1) == "f" else 99, "name")
    if re.search(r"edge[._]cuts|outline|profile|board[-_ ]?shape|keep[-_ ]?out", name):
        return LayerInfo("outline", "", 0, "name")
    suffix = path.suffix.lower()
    if suffix in _PROTEL:
        kind, side = _PROTEL[suffix]
        return LayerInfo(kind, side, (1 if side == "top" else 99) if kind == "copper" else 0, "name")
    m = re.fullmatch(r"\.g(?:p)?(\d{1,2})", suffix) or re.fullmatch(r"\.ly(\d{1,2})", suffix)
    if m:
        return LayerInfo("copper", "inner", int(m.group(1)) + 1, "name")
    words = re.split(r"[^a-z0-9]+", stem)
    side = "top" if any(w in ("top", "front", "f", "comp", "component") for w in words) else \
        "bottom" if any(w in ("bottom", "bot", "back", "b", "solder") for w in words) else ""
    for kind, keys in (("mask", ("mask", "soldermask", "stop", "sm")), ("paste", ("paste", "cream", "stencil", "sp")),
                       ("silk", ("silk", "silkscreen", "legend", "overlay", "ss")),
                       ("copper", ("copper", "cu", "layer", "signal", "trace", "traces"))):
        if any(w in keys for w in words):
            return LayerInfo(kind, side, (1 if side == "top" else 99) if kind == "copper" else 0, "name")
    if side:
        return LayerInfo("copper", side, 1 if side == "top" else 99, "name")
    return LayerInfo("other", "", 0, "name")


def _x2_side(text: str) -> str:
    t = text.lower()
    return {"top": "top", "bot": "bottom", "inr": "inner"}.get(t, "")
