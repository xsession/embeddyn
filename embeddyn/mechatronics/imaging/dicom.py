"""Images as DICOM files, for any viewer: a CT and a PET as one file for each slice, a SPECT as one file with all of its slices.

Written from the standard (PS3.3, PS3.5, 2026), without a library, in Explicit VR Little Endian. All series of a study have one frame of reference: that of the CT. DICOM's axes are those of the
patient: x to the left hand, y to the back, z to the head. Here x goes to the head, y to the right hand and z up, and the patient lies on the back with the head first, so::

    X = -y,   Y = -z,   Z = x

Every file says that it is simulated: in its pixels, in the patient's name, and as an image for quality control. Nothing here knows a true place; the places come from the caller, who has them from
what the controllers report. :func:`read` is only for a look at such files and for tests. Whether they are right must be asked of somebody else's program.
"""
from __future__ import annotations

import hashlib
import struct
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

EXPLICIT = "1.2.840.10008.1.2.1"
IMPLICIT = "1.2.840.10008.1.2"
CLASSES = {"CT": "1.2.840.10008.5.1.4.1.1.2", "PT": "1.2.840.10008.5.1.4.1.1.128", "NM": "1.2.840.10008.5.1.4.1.1.20"}
MAKER, WORD = "embeddyn (simulated)", "SIMULATED"
LONG = ("OB", "OW", "SQ", "UN", "UT")                             # these have a length of 32 bits
NUMBERS = {"US": "<H", "SS": "<h", "UL": "<I", "SL": "<i", "FL": "<f", "FD": "<d"}
Tag = tuple[int, int]
Elements = dict[Tag, tuple[str, Any]]


def uid(*parts: Any) -> str:
    """A number that is always the same for the same parts: 2.25. and a UUID as a decimal number (PS3.5 B.2)."""
    return f"2.25.{uuid.UUID(bytes=hashlib.sha256('|'.join(map(str, parts)).encode()).digest()[:16], version=5).int}"


def _value(vr: str, value: Any) -> bytes:
    if vr == "SQ":
        out = b""
        for item in value:
            inner = encode(item)
            out += struct.pack("<HHI", 0xFFFE, 0xE000, len(inner)) + inner
        return out
    if isinstance(value, (bytes, bytearray)):
        return bytes(value) + b"\0" * (len(value) % 2)
    many = value if isinstance(value, (list, tuple, np.ndarray)) else [value]
    if vr == "AT":
        return b"".join(struct.pack("<HH", *tag) for tag in many)
    if vr in NUMBERS:
        return b"".join(struct.pack(NUMBERS[vr], v) for v in many)
    words = "\\".join(_decimal(v) if vr == "DS" and not isinstance(v, str) else str(v) for v in many)
    data = words.encode("utf-8")
    return data + (b"\0" if vr == "UI" else b" ") * (len(data) % 2)


def _decimal(value: float) -> str:
    """At most 16 characters."""
    for digits in range(12, 3, -1):
        text = f"{float(value):.{digits}g}"
        if len(text) <= 16:
            return text
    raise ValueError(value)


def encode(elements: Elements) -> bytes:
    out = []
    for (group, number), (vr, value) in sorted(elements.items()):
        data = _value(vr, value)
        head = struct.pack("<HH2s", group, number, vr.encode())
        if vr not in LONG and len(data) > 0xFFFF:
            raise ValueError(f"({group:04x},{number:04x}) is too long for {vr}")
        out.append(head + (struct.pack("<HI", 0, len(data)) if vr in LONG else struct.pack("<H", len(data))) + data)
    return b"".join(out)


def write(path: Path, elements: Elements) -> None:
    meta: Elements = {(2, 1): ("OB", b"\0\1"), (2, 2): ("UI", elements[8, 0x16][1]), (2, 3): ("UI", elements[8, 0x18][1]), (2, 0x10): ("UI", EXPLICIT),
                      (2, 0x12): ("UI", uid("embeddyn", "writer", 1)), (2, 0x13): ("SH", "EMBEDDYN_1")}
    head = encode(meta)
    Path(path).write_bytes(b"\0" * 128 + b"DICM" + encode({(2, 0): ("UL", len(head))}) + head + encode(elements))


def read(path: Path) -> dict[Tag, Any]:
    """The elements of a file of this module: numbers, texts, sequences as lists of the same, pixels as bytes."""
    data = Path(path).read_bytes()
    if data[128:132] != b"DICM":
        raise ValueError(f"{path} is not a DICOM file")
    return _read(data, 132, len(data))


def _read(data: bytes, at: int, end: int) -> dict[Tag, Any]:
    out: dict[Tag, Any] = {}
    while at < end:
        group, number, code = struct.unpack_from("<HH2s", data, at)
        vr = code.decode("ascii")
        size, at = (struct.unpack_from("<I", data, at + 8)[0], at + 12) if vr in LONG else (struct.unpack_from("<H", data, at + 6)[0], at + 8)
        part, at = data[at:at + size], at + size
        if len(part) != size:
            raise ValueError(f"the file ends within ({group:04x},{number:04x})")
        if vr == "SQ":
            items, k = [], 0
            while k < size:
                long = struct.unpack_from("<I", part, k + 4)[0]
                items.append(_read(part, k + 8, k + 8 + long))
                k += 8 + long
            out[group, number] = items
        elif vr in NUMBERS:
            many: Any = [v[0] for v in struct.iter_unpack(NUMBERS[vr], part)]
            out[group, number] = many[0] if len(many) == 1 else many
        elif vr == "AT":
            out[group, number] = list(struct.iter_unpack("<HH", part))
        elif vr in LONG:
            out[group, number] = part
        else:
            texts = part.decode("utf-8").rstrip(" \0").split("\\")
            made: list[Any] = [float(t) for t in texts] if vr == "DS" and texts != [""] else [int(t) for t in texts] if vr == "IS" and texts != [""] else texts
            out[group, number] = made[0] if len(made) == 1 else made
    return out


def plain(data: bytes) -> dict[Tag, bytes]:
    """The elements of a file in the older way of writing, which does not say what kind each is (implicit VR, little endian): the bytes as
    they are, without what is within sequences. `data` may end early: then the elements up to there."""
    if data[128:132] != b"DICM" or len(data) < 144:
        raise ValueError("this is not a DICOM file")
    at = 144 + int(struct.unpack_from("<I", data, 140)[0])
    if IMPLICIT.encode() + b"\0" not in data[:at]:
        raise ValueError("this DICOM file is written in another way than expected (not implicit VR, little endian)")
    out: dict[Tag, bytes] = {}
    depth = 0
    while at + 8 <= len(data):
        group, number, size = struct.unpack_from("<HHI", data, at)
        at += 8
        if (group, number) in ((0xFFFE, 0xE00D), (0xFFFE, 0xE0DD)):                              # an item or a sequence without a length ends
            depth -= 1
        elif size == 0xFFFFFFFF:
            depth += 1
        else:
            if depth == 0 and at + size <= len(data):
                out[group, number] = data[at:at + size]
            at += size
    return out


# -- a study ------------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Series:
    """``values``: HU or Bq/ml, [x, y, z] in the axes of this package; ``places``: mm of its cells on each axis, in the CT's frame. ``start``: s of the study's clock; ``seconds``: how long it took."""
    kind: str                                                    # CT, PT, NM
    values: np.ndarray
    places: Sequence[np.ndarray]
    about: str
    start: float = 0.0
    seconds: float = 1.0
    thick: float = 0.0                                           # mm, 0: the way from slice to slice
    more: Mapping[str, Any] = field(default_factory=dict)        # kv, mas, height (of the table), beds, scatter


@dataclass
class Study:
    key: str                                                     # what its numbers are made from: the hash of the machine log
    subject: str
    about: str
    day: str                                                     # YYYYMMDD
    time: float                                                  # s of that day at which the study's clock was 0


def _clock(seconds: float) -> str:
    whole = round(seconds * 1000) % 86_400_000
    return f"{whole // 3_600_000:02d}{whole // 60_000 % 60:02d}{whole // 1000 % 60:02d}.{whole % 1000:03d}"


def _code(value: str, scheme: str, meaning: str) -> list[Elements]:
    return [{(8, 0x100): ("SH", value), (8, 0x102): ("SH", scheme), (8, 0x104): ("LO", meaning)}]


def _letters(rows: int, columns: int) -> np.ndarray:
    """The word as dots, for the upper left corner of slices of this size (1 pixel from the edges)."""
    from PIL import Image as Picture, ImageDraw
    pen = Picture.new("1", (200, 20))
    ImageDraw.Draw(pen).text((2, 2), WORD, fill=1)
    letters = np.asarray(pen)
    letters = letters[np.flatnonzero(letters.any(1))[0]:np.flatnonzero(letters.any(1))[-1] + 1, np.flatnonzero(letters.any(0))[0]:np.flatnonzero(letters.any(0))[-1] + 1]
    times = max(1, min((columns // 3) // letters.shape[1], 2))
    return np.kron(letters, np.ones((times, times), bool))[:rows - 1, :columns - 1]


def _marked(slices: np.ndarray, value: float, zero: float) -> np.ndarray:
    """The word in the upper left corner of each slice [slice, row, column], beside the patient."""
    letters = _letters(*slices.shape[1:])
    out = slices.copy()
    out[:, 1:1 + letters.shape[0], 1:1 + letters.shape[1]] = np.where(letters, value, zero)
    return out


def _common(study: Study, series: Series, number: int) -> Elements:
    frame, when = uid(study.key, "frame"), _clock(study.time + series.start)
    return {
        (8, 5): ("CS", "ISO_IR 192"), (8, 0x16): ("UI", CLASSES[series.kind]), (8, 0x20): ("DA", study.day), (8, 0x21): ("DA", study.day), (8, 0x22): ("DA", study.day), (8, 0x23): ("DA", study.day),
        (8, 0x30): ("TM", _clock(study.time)), (8, 0x31): ("TM", when), (8, 0x32): ("TM", when), (8, 0x33): ("TM", when), (8, 0x50): ("SH", ""), (8, 0x60): ("CS", series.kind), (8, 0x70): ("LO", MAKER),
        (8, 0x90): ("PN", ""), (8, 0x1030): ("LO", study.about[:64]), (8, 0x103E): ("LO", series.about[:64]), (8, 0x1090): ("LO", "digital twin"),
        (0x10, 0x10): ("PN", f"{WORD}^{study.subject.upper()}"), (0x10, 0x20): ("LO", f"SIM-{study.subject.upper()}"[:64]), (0x10, 0x30): ("DA", ""), (0x10, 0x40): ("CS", ""), (0x10, 0x200): ("CS", "YES"),
        (0x10, 0x4000): ("LT", "Simulated, not for diagnosis. There is no patient."), (0x18, 0x1020): ("LO", "1"), (0x18, 0x5100): ("CS", "HFS"),
        (0x20, 0xD): ("UI", uid(study.key, "study")), (0x20, 0xE): ("UI", uid(study.key, series.kind)), (0x20, 0x10): ("SH", "1"), (0x20, 0x11): ("IS", number), (0x20, 0x12): ("IS", 1),
        (0x20, 0x52): ("UI", frame), (0x20, 0x1040): ("LO", ""), (0x20, 0x4000): ("LT", "SIMULATED - NOT FOR DIAGNOSIS"),
        (0x28, 2): ("US", 1), (0x28, 4): ("CS", "MONOCHROME2"), (0x28, 0x100): ("US", 16), (0x28, 0x103): ("US", 0), (0x28, 0x300): ("CS", "YES"), (0x28, 0x301): ("CS", "YES")}


def _tracer(element: str, code: str, half_life: float, more: Elements | None = None) -> Elements:
    return {(0x18, 0x31): ("LO", element), (0x18, 0x1075): ("DS", half_life), (0x54, 0x300): ("SQ", _code(code, "SCT", element)), **(more or {})}


def _lying() -> Elements:
    back = _code("102538003", "SCT", "recumbent")
    back[0][0x54, 0x412] = ("SQ", _code("40199007", "SCT", "supine"))
    return {(0x54, 0x410): ("SQ", back), (0x54, 0x414): ("SQ", _code("102540008", "SCT", "headfirst"))}


def files(study: Study, series: Series, number: int) -> Iterable[tuple[str, Elements]]:
    """(name, elements) of every file of a series."""
    x, y, z = (np.asarray(p, float) for p in series.places)
    if series.values.shape != (len(x), len(y), len(z)) or min(len(x), len(y), len(z)) < 2:
        raise ValueError(f"{series.kind}: values {series.values.shape} on {len(x)} x {len(y)} x {len(z)} places")
    step, wide, high = x[1] - x[0], y[1] - y[0], z[1] - z[0]
    slices = series.values.transpose(0, 2, 1)[:, ::-1, ::-1]    # rows go to the back, columns to the left hand
    corner = (-y[-1], -z[-1])
    common = _common(study, series, number)
    common |= {(0x18, 0x50): ("DS", series.thick or step), (0x28, 0x10): ("US", slices.shape[1]), (0x28, 0x11): ("US", slices.shape[2]), (0x28, 0x30): ("DS", [high, wide])}
    flat = [1, 0, 0, 0, 1, 0]
    if series.kind == "CT":
        stored = _marked(np.clip(np.rint(slices) + 1024, 0, 4095), 1324, 24).astype("<u2")
        common |= {(8, 8): ("CS", ["ORIGINAL", "PRIMARY", "AXIAL"]), (0x18, 0x60): ("DS", series.more.get("kv", "")), (0x28, 0x101): ("US", 12), (0x28, 0x102): ("US", 11), (0x28, 0x1050): ("DS", 40), (0x28, 0x1051): ("DS", 400),
                   (0x28, 0x1052): ("DS", -1024), (0x28, 0x1053): ("DS", 1), (0x28, 0x1054): ("LO", "HU")}
        if "height" in series.more:
            common[0x18, 0x1130] = ("DS", round(series.more["height"], 3))
    else:
        top = float(series.values.max()) or 1.0
        slope = float(_decimal(top / 32767 * 1.0001))
        stored = _marked(np.clip(np.rint(np.maximum(slices, 0) / slope), 0, 32767), 16000, 0).astype("<u2")
        common |= {(0x28, 0x101): ("US", 16), (0x28, 0x102): ("US", 15), (0x28, 0x1050): ("DS", 16384), (0x28, 0x1051): ("DS", 32767), **_lying()}
    if series.kind == "PT":
        half = series.more.get("half_life", 6586.2)
        decay = np.log(2) / half * series.seconds
        common |= {(8, 8): ("CS", ["ORIGINAL", "PRIMARY"]), (0x18, 0x1181): ("CS", "NONE"), (0x18, 0x1242): ("IS", round(series.seconds * 1000)), (0x28, 0x51): ("CS", ["DECY", "ATTN", "SCAT", "DTIM", "RAN", "NORM"]),
                   (0x28, 0x1052): ("DS", 0), (0x28, 0x1053): ("DS", slope), (0x54, 0x16): ("SQ", [_tracer("^18^Fluorine", "77004003", half)]), (0x54, 0x81): ("US", len(x)),
                   (0x54, 0x1000): ("CS", ["WHOLE BODY" if series.more.get("beds", 1) > 1 else "STATIC", "IMAGE"]), (0x54, 0x1001): ("CS", "BQML"), (0x54, 0x1002): ("CS", "EMISSION"), (0x54, 0x1102): ("CS", "START"),
                   (0x54, 0x1300): ("DS", 0), (0x54, 0x1321): ("DS", float(decay / -np.expm1(-decay))), (0x54, 0x1323): ("DS", round(float(series.more.get("scatter", 0)), 4))}
    if series.kind == "NM":
        window = {(0x54, 0x13): ("SQ", [{(0x54, 0x14): ("DS", 126.45), (0x54, 0x15): ("DS", 154.55)}]), (0x54, 0x18): ("SH", "Tc-99m")}
        detector = {(0x18, 0x1181): ("CS", "PARA"), (0x18, 0x1182): ("IS", 0), (0x20, 0x32): ("DS", [*corner, x[0]]), (0x20, 0x37): ("DS", flat)}
        scale = {(0x28, 0x3003): ("LO", "activity"), (0x40, 0x8EA): ("SQ", _code("Bq/ml", "UCUM", "Becquerels/milliliter")), (0x40, 0x9210): ("SH", "Bq/ml"), (0x40, 0x9211): ("US", 32767), (0x40, 0x9216): ("US", 0),
                 (0x40, 0x9224): ("FD", 0.0), (0x40, 0x9225): ("FD", slope)}
        # The sign of (0018,0088): positive stacks the slices "behind the first". The standard does not say along which side of the normal that is. With rows to the right and columns down the normal points away
        # from who looks at the slice, so behind is along it, here to the head.
        name = uid(study.key, "NM", 1)
        yield "NM.dcm", {**common, (8, 8): ("CS", ["ORIGINAL", "PRIMARY", "RECON TOMO", "EMISSION"]), (8, 0x18): ("UI", name), (0x18, 0x70): ("IS", ""), (0x18, 0x88): ("DS", step), (0x20, 0x13): ("IS", 1),
                         (0x28, 8): ("IS", len(x)), (0x28, 9): ("AT", [(0x54, 0x80)]), (0x28, 0x51): ("CS", ["UNIF", "COR", "DECY", "ATTN", "SCAT", "DTIM"]), (0x40, 0x9096): ("SQ", [scale]), (0x54, 0x11): ("US", 1),
                         (0x54, 0x12): ("SQ", [window]), (0x54, 0x16): ("SQ", [_tracer("^99m^Technetium", "72454006", 21624.12)]), (0x54, 0x21): ("US", 1), (0x54, 0x22): ("SQ", [detector]), (0x54, 0x51): ("US", 1),
                         (0x54, 0x80): ("US", list(range(1, len(x) + 1))), (0x54, 0x81): ("US", len(x)), (0x7FE0, 0x10): ("OW", stored.tobytes())}
        return
    for n, place in enumerate(x):
        more: Elements = {(0x54, 0x1330): ("US", n + 1)} if series.kind == "PT" else {}
        yield f"{series.kind}-{n + 1:04d}.dcm", {**common, **more, (8, 0x18): ("UI", uid(study.key, series.kind, n + 1)), (0x20, 0x13): ("IS", n + 1), (0x20, 0x32): ("DS", [*corner, place]), (0x20, 0x37): ("DS", flat),
                                                 (0x20, 0x1041): ("DS", place), (0x7FE0, 0x10): ("OW", stored[n].tobytes())}


def save(folder: Path, study: Study, series: Sequence[Series]) -> list[Path]:
    """A folder for each series. Files of an earlier time are replaced."""
    made = []
    for number, one in enumerate(series, 1):
        home = Path(folder) / one.kind
        home.mkdir(parents=True, exist_ok=True)
        for old in home.glob("*.dcm"):
            old.unlink()
        for name, elements in files(study, one, number):
            write(home / name, elements)
            made.append(home / name)
    return made


def volume(folder: Path, word: bool = True) -> tuple[np.ndarray, list[np.ndarray]]:
    """A series again as [x, y, z] in the axes of this package, and its places, from nothing but the files. ``word`` False: air where the word stands,
    for a viewer that writes it over its cuts itself; in a cut along the body the letters would be a bar."""
    found = [read(p) for p in sorted(Path(folder).glob("*.dcm"))]
    if not found:
        raise ValueError(f"no DICOM files in {folder}")
    first = found[0]
    rows, columns = first[0x28, 0x10], first[0x28, 0x11]
    if first[8, 0x60] == "NM":
        detector, scale = first[0x54, 0x22][0], first[0x40, 0x9096][0]
        corner, count = detector[0x20, 0x32], first[0x28, 8]
        along = corner[2] + first[0x18, 0x88] * np.arange(count)
        values = np.frombuffer(first[0x7FE0, 0x10], "<u2").reshape(count, rows, columns) * scale[0x40, 0x9225] + scale[0x40, 0x9224]
    else:
        found.sort(key=lambda e: e[0x20, 0x32][2])
        corner, along = found[0][0x20, 0x32], np.array([e[0x20, 0x32][2] for e in found])
        values = np.stack([np.frombuffer(e[0x7FE0, 0x10], "<u2").reshape(rows, columns) * e[0x28, 0x1053] + e[0x28, 0x1052] for e in found])
    high, wide = first[0x28, 0x30]
    if not word:
        box = _letters(rows, columns).shape
        values = values.copy()
        values[:, 1:1 + box[0], 1:1 + box[1]] = -1000.0 if first[8, 0x60] == "CT" else 0.0
    return values[:, ::-1, ::-1].transpose(0, 2, 1), [along, -(corner[0] + wide * np.arange(columns))[::-1], -(corner[1] + high * np.arange(rows))[::-1]]
