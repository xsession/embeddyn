"""A dev board from its name alone: its description, its documents, its photo, and where its parts sit.

    board: Zephyr's description          chip, LEDs, buttons, displays, sensors, console        (zephyr.py)
    documents: the makers' sites         manual, datasheets, schematic                           (documents.py)
    size and places: the manual          layout figure and dimension drawing                     (manual.py)
                     common formats      Nucleo-64, Arduino UNO, Pico, Feather...                (formfactors.py)
    picture: the maker's photo, cut to the board's edges                                         (picture.py)

What none of them says is a finding for a person, never a guess passed off as a fact."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any, Callable

from . import chips, documents, formfactors, manual, net, picture, zephyr
from .documents import Document
from .importers import Draft
from .kinds import KINDS
from .spec import BoardError, identifier

NECESSARY = ("board", "chip", "schematic", "part")
# what the makers have beside what Zephyr links to
_MORE = {
    "rpi_pico": [("board", "Raspberry Pi Pico datasheet", "https://datasheets.raspberrypi.com/pico/pico-datasheet.pdf")],
    "rpi_pico2": [("board", "Raspberry Pi Pico 2 datasheet", "https://datasheets.raspberrypi.com/pico/pico-2-datasheet.pdf")],
    "lp_mspm0g3507": [("board", "LP-MSPM0G3507 user guide", "https://www.ti.com/lit/pdf/slau873")],
    "arduino_uno_r4": [("board", "UNO R4 Minima datasheet", "https://docs.arduino.cc/resources/datasheets/ABX00080-datasheet.pdf"),
                       ("board", "UNO R4 WiFi datasheet", "https://docs.arduino.cc/resources/datasheets/ABX00087-datasheet.pdf")],
    "arduino_nano_33_ble": [("board", "Nano 33 BLE datasheet", "https://docs.arduino.cc/resources/datasheets/ABX00030-datasheet.pdf")],
    "arduino_nano_33_iot": [("board", "Nano 33 IoT datasheet", "https://docs.arduino.cc/resources/datasheets/ABX00027-datasheet.pdf")],
    "arduino_zero": [("board", "Arduino Zero datasheet", "https://docs.arduino.cc/resources/datasheets/ABX00003-datasheet.pdf")],
}
# the boards that come with embeddyn: (Zephyr's name or "", documents)
_OWN: dict[str, tuple[str, list[tuple[str, str, str]]]] = {
    "nucleo_l476rg": ("nucleo_l476rg", []), "nucleo_l476rg_iks01a2": ("nucleo_l476rg", []), "stm32l496g_disco": ("stm32l496g_disco", []),
    "stm32l0538_disco": ("", [("board", "32L0538DISCOVERY user manual", "https://www.st.com/resource/en/user_manual/um1775-discovery-kit-with-stm32l053c8-mcu-stmicroelectronics.pdf")]),
    "nrf52840_supermini": ("", []), "raspberry_pi_pico": ("rpi_pico", []), "lp_mspm0g3507": ("lp_mspm0g3507", []),
    "lp_mspm0c1104": ("", [("board", "LP-MSPM0C1104 user guide", "https://www.ti.com/lit/pdf/slau908")]),
    "ek_lm3s2965": ("", [("board", "EK-LM3S2965 user's manual", "https://www.ti.com/lit/pdf/spmu034")]),
    "lm3s2110_can_device": ("", [("board", "EK-LM3S2965 user's manual", "https://www.ti.com/lit/pdf/spmu034")]),
    "frdm_kl05z": ("", []), "launchxl_f28069m": ("", [("board", "LAUNCHXL-F28069M overview", "https://www.ti.com/lit/pdf/sprui11")]),
    "launchxl_f28069m_fpga": ("", [("board", "LAUNCHXL-F28069M overview", "https://www.ti.com/lit/pdf/sprui11")]),
    "launchxl_f28069m_artix7": ("", [("board", "LAUNCHXL-F28069M overview", "https://www.ti.com/lit/pdf/sprui11")]),
    "launchxl_f28069m_spartan7": ("", [("board", "LAUNCHXL-F28069M overview", "https://www.ti.com/lit/pdf/sprui11")]),
    "arduino_uno": ("", [("board", "Arduino UNO R3 datasheet", "https://docs.arduino.cc/resources/datasheets/A000066-datasheet.pdf")]),
    "arduino_nano": ("", [("board", "Arduino Nano datasheet", "https://docs.arduino.cc/resources/datasheets/A000005-datasheet.pdf")]),
    "arduino_mega_2560": ("", [("board", "Arduino Mega 2560 datasheet", "https://docs.arduino.cc/resources/datasheets/A000067-datasheet.pdf")]),
    "arduino_uno_q": ("", [("board", "Arduino UNO Q datasheet", "https://docs.arduino.cc/resources/datasheets/ABX00162-ABX00173-datasheet.pdf")]),
}

Progress = Callable[[str], None]


def _part_names(raw: dict[str, Any]) -> list[str]:
    """The part numbers on a board that may have a datasheet, other than its microcontroller."""
    out = [re.sub(r"_.*", "", str(p["chip"])) for p in raw.get("parts") or [] if p.get("kind") == "sensor" and p.get("chip")]
    screens = {"oled": "SSD1306", "oled_sh1106": "SH1106", "oled_ssd1351": "SSD1351", "tft_ili9341": "ILI9341", "tft_st7789": "ST7789V", "led_matrix": "MAX7219", "pixels": "WS2812B"}
    out += [screens[p["kind"]] for p in raw.get("parts") or [] if p.get("kind") in screens]
    return list(dict.fromkeys(out))


def _merge(found: list[Document]) -> list[Document]:
    """The same document from two places once; a chip's datasheet from the documentation first, then the usual address."""
    out: list[Document] = []
    for document in found:
        same = next((d for d in out if set(d.urls) & set(document.urls) or (d.kind == document.kind == "chip" and d.subject == document.subject)), None)
        if same:
            same.urls += [u for u in document.urls if u not in same.urls]
        else:
            out.append(document)
    return out


def documents_of(raw: dict[str, Any], source: zephyr.Source | None = None) -> list[Document]:
    """The documents of a board, with where to find them; nothing is fetched."""
    title, chip = str(raw.get("name") or ""), str(raw.get("mcu") or "")
    found: list[Document] = []
    for row in raw.get("documents") or []:
        if isinstance(row, dict) and row.get("url"):
            found.append(Document(str(row.get("kind") or "board"), str(row.get("title") or row["url"]), str(row.get("about") or title), [str(row["url"])]))
    if source:
        found += [Document(kind, name, title, [url]) for kind, name, url in _MORE.get(source.entry.name, [])]
        found += documents.from_links(source.links, title, chip)
    found += [d for d in (documents.of_part(chip, "chip") if chip else None, *(documents.of_part(p) for p in _part_names(raw))) if d]
    return _merge(found)


def documents_of_board(name: str) -> tuple[str, list[Document]]:
    """(title, documents) of a board the Lab has, by its id, or of one Zephyr knows."""
    from ..devboards import BY_ID
    from . import library, spec
    own = BY_ID.get(name)
    if own:
        known, extra = _OWN.get(name, ("", []))
        entry = zephyr.find(known) if known else None
        raw = {"name": own.name, "mcu": re.split(r"[ +(]", own.mcu)[0], "documents": [{"kind": k, "title": t, "url": u} for k, t, u in extra]}
        return own.name, documents_of(raw, zephyr.read(entry) if entry else None)
    for folder in library.folders():
        raw = spec.read(folder)
        if name in (raw.get("id"), folder.name):
            return str(raw.get("name") or name), documents_of(raw)
    entry = zephyr.find(name)
    if entry is None:
        raise BoardError(f"no board called {name!r}: search with `board find {name}`")
    source = zephyr.read(entry)
    raw = {"name": entry.title, "mcu": zephyr.mcu_name(source)}
    raw["parts"] = zephyr.parts(source, None).parts
    return entry.title, documents_of(raw, source)


def bring(name: str, work: Path, variant: str = "", size: tuple[float, float] | None = None, fetch: bool = True, everything: bool = False,
          progress: Progress | None = None) -> tuple[Draft, list[Document]]:
    """The draft of a board and its documents. ``fetch``: get the documents too; ``everything``: also the reference manuals."""
    say = progress or (lambda text: None)
    entry = zephyr.find(name)
    if entry is None:
        near = zephyr.search(name, 6)
        raise BoardError(f"no board called {name!r}" + (f"; did you mean {', '.join(e.name for e in near)}?" if near else ""))
    say(f"reading the description of {entry.title}")
    source = zephyr.read(entry, variant)
    mcu = zephyr.mcu_name(source)
    from ..devboards import BY_ID
    own_id = identifier(entry.name)
    draft = Draft({"id": f"{own_id}_board" if own_id in BY_ID else own_id, "name": entry.title, "parts": []})
    raw = draft.raw
    raw["mcu"] = mcu
    found = chips.find(mcu) or next((f for f in (chips.find(s) for s in entry.socs) if f), None)
    chip = None
    if found:
        raw["platform"] = found[0]
        chip = chips.load(found[0])
        if not found[1]:
            draft.note("warning", f"Renode has no {mcu}; {found[0].split('/')[-1]} from the same family stands in for it")
    else:
        draft.note("error", f"Renode has no chip like {mcu} yet: the board can be looked at, but its firmware does not run. A platform file for it, or the closest chip as platform, changes that")
    parts = zephyr.parts(source, chip)
    raw["parts"] = parts.parts
    if parts.console:
        raw["console"] = parts.console
    if parts.can:
        raw["can"] = parts.can
    for level, message in parts.notes:
        draft.note(level, message)
    if parts.others:
        draft.note("info", f"also on the board, without a model in Renode: {', '.join(dict.fromkeys(parts.others))}")

    found_documents = documents_of(raw, source)
    wanted = [d for d in found_documents if d.kind in NECESSARY or everything and d.kind == "reference"]
    if fetch:
        say(f"fetching {len(wanted)} documents")
        documents.get_all(wanted, lambda d: say(f"{'got' if d.file else 'no'} {d.title}" + ("" if d.file else f": {d.problem}")))
        missing = [d for d in wanted if not d.file]
        if missing:
            draft.note("info", "could not be fetched: " + "; ".join(f"{d.title} ({d.problem})" for d in missing))
    raw["documents"] = [{"kind": d.kind, "title": d.title, **({"about": d.subject} if d.subject != raw["name"] else {}), "url": d.urls[0] if not d.url or d.kind != "chip" else d.url}
                        for d in found_documents if d.kind != "page"]

    form = formfactors.find(entry.name, entry.title, tuple(parts.connectors))
    size = size or (form.size if form else None)
    facts = manual.Facts(size, "given" if size else "")
    for document in [d for d in wanted if d.file and d.kind == "board"]:
        say(f"looking for the layout in {document.title}")
        read = manual.read(Path(document.file), size)
        if read.size and (not facts.size or len(read.callouts) > len(facts.callouts)):
            facts = read
            facts.source = f"{document.title}, {read.source}" if read.source != "given" else "given"
    _picture(draft, source, facts, work, say)
    _shape(draft, source, form, facts, [d for d in wanted if d.file and d.kind == "chip"])
    return draft, found_documents


def _picture(draft: Draft, source: zephyr.Source, facts: manual.Facts, work: Path, say: Progress) -> None:
    """The maker's photo as the background, when it is a straight view of the whole board."""
    if not source.picture:
        return
    say("cutting the board out of its photo")
    try:
        content = zephyr.read_file(source.picture)
    except net.FetchError as error:
        draft.note("info", f"its photo could not be fetched: {error}")
        return
    if not content:
        return
    work.mkdir(parents=True, exist_ok=True)
    original, cut = work / f"original{Path(source.picture).suffix.lower()}", work / "photo.jpg"
    original.write_bytes(content)
    try:
        made = picture.cut_out(original, cut, facts.size)
        if made is None and facts.source not in ("given", ""):           # a size read from a drawing can be wrong; a photo's proportions are not
            made = picture.cut_out(original, cut, None)
            if made:
                facts.size, facts.callouts = None, []
    except ImportError:
        draft.note("info", "its photo is not used: that needs numpy and Pillow (pip install 'embeddyn[boards]')")
        return
    except (OSError, ValueError) as error:
        draft.note("info", f"its photo could not be read: {error}")
        return
    if made is None:
        draft.note("info", "the maker's photo is not a straight view from above, so the board is drawn instead; a photo of your own can be added")
        return
    if facts.size is None:
        width = 80.0 if made["ratio"] >= 1 else 80.0 * made["ratio"]
        facts.size, facts.source = (round(width, 1), round(width / made["ratio"], 1)), "guess"
    elif facts.callouts and abs(facts.size[0] - made["size"][0]) > 0.5:      # the manual shows it upright, the photo lying down
        from PIL import Image
        with Image.open(cut) as image:
            image.rotate(90, expand=True).save(cut, quality=92)
        draft.note("info", "the photo was turned a quarter to match the manual: check that it is not upside down")
    else:
        facts.size = made["size"]
    draft.raw["photo"] = "photo.jpg"
    draft.files["photo.jpg"] = cut


def _shape(draft: Draft, source: zephyr.Source, form: formfactors.Format | None, facts: manual.Facts, datasheets: list[Document]) -> None:
    """Size, connectors, the chip, and a place for every part."""
    raw = draft.raw
    if facts.size is None:
        facts.size, facts.source = (80.0, 50.0), "guess"
    width, height = facts.size
    raw["size"] = [round(width, 2), round(height, 2)]
    if facts.source == "guess":
        draft.note("warning", "no document says how large the board is: 80 mm is a guess, enter the real size")
    elif facts.source not in ("", "given"):
        draft.note("info", f"size {width:g} × {height:g} mm, from {facts.source}")
    raw["color"] = form.color if form and form.color else _COLORS.get(source.entry.vendor, "#12513c")
    drawing: list[dict[str, Any]] = []
    centre = None
    if form:
        drawing = formfactors.drawing(form)
        centre = form.chip
        if (form.size[0] > form.size[1]) != (width > height) and abs(width - height) > 1:
            drawing = [formfactors.quarter(s, form.size[1]) for s in drawing]
            centre = (form.size[1] - centre[1], centre[0]) if centre else None
    chip_name = str(raw["mcu"])
    package = manual.package(source.doc, _first_pages(datasheets)) or ("QFN", 48, 7.0)
    at = facts.find(r"^U\d+.*(micro|mcu|stm32|processor|soc)", r"(micro-?controller|\bmcu\b|" + re.escape(chip_name[:7]) + ")")
    places = formfactors.PLACES.get(source.entry.name, {})
    if "mcu" in places:
        centre = places["mcu"]
    elif at and not (form and centre and re.match(r"nucleo|stm32", form.id)):      # those are all alike, and measured
        centre = (at.x, at.y)
    if centre is None:
        centre = (width / 2, height / 2)
    family, pins, body = package
    body = min(body, 0.8 * min(width, height))
    side = pins // 4 if family != "BGA" else 0
    if not (form and form.chip is None):                   # there it hides under the display
        drawing.append({"type": "chip", "x": round(centre[0], 1), "y": round(centre[1], 1), "w": body, "h": body, "pitch": round(body * 0.86 / max(1, side - 1), 3) if side else 0.5,
                        "pins": [side, side], "lines": [chip_name], "size": round(min(1.6, body / max(6, len(chip_name)) * 1.5), 2), "in_photo": True})
    taken: set[tuple[int, int]] = set()
    for part in raw["parts"]:
        around = _joystick(part, facts) if part["kind"] == "button" and re.search("joy", f"{part['id']} {part.get('label', '')}", re.I) else None
        spot = None if around else _spot(part, facts, taken)
        if around:
            part.update(at=around, size=[3.8, 3.8])
        elif spot:
            part["at"] = spot.into(_DEPTH.get(part["kind"], 0.4))
            part.setdefault("label", spot.refs[0] if spot.refs else part["id"])
        elif part["id"] in places:
            part["at"] = list(places[part["id"]])
        if part.get("at") and KINDS[part["kind"]].group == "Displays" and (part.get("size") or KINDS[part["kind"]].size)[0] > 0.6 * width:
            part["at"][0] = round(width / 2, 1)            # an arrow points at its corner; a screen this wide is in the middle
    seen: set[str] = {r for p in raw["parts"] for r in re.findall(r"\b[BS]\d\b", str(p.get("label") or ""))}
    given = {callout for callout, _ in taken}
    for callout in facts.callouts:                         # what else the manual points at
        if id(callout) in given or callout is at:
            continue
        ref = callout.refs[0] if callout.refs else ""
        if ref and ref in seen or re.search(r"\bSB\d", callout.text):           # shown before, or a solder bridge named after it
            continue
        seen.add(ref)
        if re.search(r"button", callout.text, re.I) or ref.startswith("B") and len(ref) == 2:
            x, y = callout.into(_DEPTH["button"])
            drawing.append({"type": "key", "x": x, "y": y, "w": 6.2, "h": 6.2, "label": callout.text[:40], "in_photo": True})
        elif re.search(r"\bled\b", callout.text, re.I) and len(callout.refs) < 2:
            drawing.append({"type": "lamp", "x": callout.x, "y": callout.y, "w": 2.0, "h": 1.25, "label": callout.text[:40], "in_photo": True})
    if not raw.get("photo"):
        bright = sum(int(raw["color"][k:k + 2], 16) for k in (1, 3, 5)) > 420
        size = round(min(3.0, 1.4 * width / max(8, len(raw["name"]))), 1)
        drawing.append({"type": "text", "x": round(width / 2, 1), "y": round(height - 2.2, 1), "size": size, "text": raw["name"], "fill": "#1c2530" if bright else "#e9efe9"})
    raw["drawing"] = drawing
    _beside(draft)


_COLORS = {"st": "#f2f4f5", "arduino": "#00737c", "ti": "#b3131b", "adafruit": "#1c1c1e", "espressif": "#18181a", "nordic": "#0d4f86", "raspberrypi": "#1f7a43", "nxp": "#1d5c2f",
           "sparkfun": "#b3202a", "seeed": "#1c1c1e", "weact": "#18181a", "lilygo": "#18181a", "waveshare": "#174a8c", "renesas": "#14573a", "infineon": "#16325c"}


_DEPTH = {"button": 2.4, "sensor": 1.2}                    # mm from a part's rim, where an arrow ends, to its middle


# what manuals call a sensor that they do not name by its part number
_FUNCTION = ((r"^(LPS|BMP|BME|DPS|MPL|SPL|ILPS)", r"barom|pressure"), (r"^(LIS[23]MDL|IIS2MDC|HMC|QMC|AK|BMM|MMC)", r"magnet|compass"),
             (r"^(LSM6|LSM9|ISM|BMI|ICM|MPU)", r"gyro|inertial|\bIMU\b|6.axis|9.axis"), (r"^(LIS|ADXL|MMA|FXLS|FXOS|LSM303|KX|BMA|IIS)", r"accelero|motion sensor"),
             (r"^(HTS|SHT|HDC|SI70|AHT)", r"humidity"), (r"^VL5", r"\btof\b|time.of.flight|ranging|proximity"), (r"^(STTS|TMP|LM75|ADT|MCP98|P3T)", r"temperature"))
_JOYSTICK = {"up": (0.0, -1.0), "down": (0.0, 1.0), "left": (-1.0, 0.0), "right": (1.0, 0.0), "sel": (0.0, 0.0), "select": (0.0, 0.0), "center": (0.0, 0.0), "centre": (0.0, 0.0)}


def _joystick(part: dict[str, Any], facts: manual.Facts) -> list[float] | None:
    """One switch of a joystick: the manual names the whole, and the directions are around its middle."""
    way = next((_JOYSTICK[w] for w in re.findall(r"[a-z]+", f"{part['id']} {part.get('label', '')}".lower()) if w in _JOYSTICK), None)
    whole = facts.find(r"joystick|5.way|navigation")
    if way is None or whole is None:
        return None
    x, y = whole.into(_DEPTH["button"])
    return [round(x + 4.2 * way[0], 1), round(y + 4.2 * way[1], 1)]


def _spot(part: dict[str, Any], facts: manual.Facts, taken: set[tuple[int, int]]) -> manual.Callout | None:
    """Where the manual shows a part: by its reference, else by what it is and its colour. ``taken``: (callout, which of
    its references) already given away; "User LEDs (LD1, LD2, LD3)" is one arrow for three."""
    text = f"{part.get('label', '')} {part['id']}".replace("_", " ")
    kind = part["kind"]
    refs = [f"{m[1].upper()}{m[2]}" for m in re.finditer(r"\b(LD|LED|B|SW|S|D)[ _]?(\d{1,3})\b", text, re.I)]
    refs += [f"LD{r[3:]}" for r in refs if r.startswith("LED")]

    def take(pattern: str, unless: str = "", ref: str = "") -> manual.Callout | None:
        for callout in facts.callouts:
            if not re.search(pattern, callout.text, re.I) or unless and re.search(unless, callout.text, re.I) or ref and ref not in callout.refs:
                continue
            places = range(max(1, len(callout.refs))) if not ref else [callout.refs.index(ref)]
            k = next((k for k in places if (id(callout), k) not in taken), None)
            if k is None:
                continue
            taken.add((id(callout), k))
            many = len(callout.refs)
            return callout if many < 2 else manual.Callout(callout.text, [callout.refs[k]], round(callout.x + 3.2 * (k - (many - 1) / 2), 1), callout.y, callout.way)
        return None
    if kind in ("led", "rgb_led", "button", "switch"):
        for ref in refs:
            spot = take("", ref=ref)
            if spot:
                return spot
        series = {re.sub(r"\d", "", r) for c in facts.callouts for r in c.refs}
        if any(re.sub(r"\d", "", ref) in series for ref in refs):
            return None                                    # it has a number, and the manual shows only others of them
    if kind == "rgb_led":
        return take(r"\brgb\b") or take(r"user.*\bleds?\b")
    if kind == "led":
        color = str(part.get("color") or "none")
        return take(rf"user.*\b{color}\b.*led|\b{color}\b.*user.*led") or take(rf"\b{color}\b", r"\b(COM|PWR|power|over.?current|link)\b|usb") \
            or take(r"user.*\bleds?\b")
    if kind == "button":
        word = next((w for w in ("user", "wake", "tamper", "boot", "reset") if w in text.lower()), "user")
        return take(rf"{word}.*(button|key|switch)")
    if KINDS[kind].group == "Displays":
        return take(r"lcd|oled|display|tft|screen")
    if kind == "sensor":
        chip = str(part.get("chip", "?"))
        words = next((words for name, words in _FUNCTION if re.match(name, chip, re.I)), "")
        return take(re.escape(chip[:6])) or (take(words) if words else None)
    return None


def _beside(draft: Draft) -> None:
    """Parts no document places: in a column beside the board, where they can be seen and dragged from."""
    raw = draft.raw
    lost = [p for p in raw["parts"] if not p.get("at")]
    if not lost:
        return
    width, height = raw["size"]
    x, y, widest = width + 9.0, 6.0, 0.0
    for part in lost:
        w, h = part.get("size") or KINDS[part["kind"]].size
        if y > 6.0 and y + h > max(height, 40.0):
            x, y, widest = x + max(widest, 14.0) + 4.0, 6.0, 0.0
        part["at"] = [round(x + w / 2, 1), round(y + h / 2, 1)]
        y, widest = y + h + 5.5, max(widest, w)
    draft.note("info", f"{len(lost)} part(s) stand beside the board, because no document says where they are: drag them to their place")


def _first_pages(found: list[Document], pages: int = 3) -> str:
    """The start of the chip's datasheet, where its packages are."""
    try:
        import pdfplumber
        for document in found:
            with pdfplumber.open(document.file) as pdf:
                return "\n".join(page.extract_text() or "" for page in pdf.pages[:pages])
    except Exception:                                      # no pdfplumber, or a file it cannot read: the package is then a usual one
        pass
    return ""


def store(draft: Draft, folder: Path | None = None) -> tuple[Path, Any, str]:
    """Write the board's folder: (folder, what it builds to, or None and why). One whose chip Renode does not have is kept
    too: its picture, documents and 3-D model are worth having, and a platform can be named later."""
    from . import library, spec
    folder = Path(folder) if folder else library.boards_dir() / str(draft.raw["id"])
    try:
        folder, built = library.save(draft.raw, draft.files, folder)
        return folder, built, ""
    except BoardError as error:
        if draft.raw.get("platform"):
            raise
        folder.mkdir(parents=True, exist_ok=True)
        for name, file in draft.files.items():
            shutil.copyfile(file, folder / name)
        (folder / spec.FILE).write_text(spec.dump(spec.arrange(draft.raw)), encoding="utf-8")
        return folder, None, str(error)


def solid_of(folder: Path) -> tuple[dict[str, Any], Path | None]:
    """(3-D model, photo) of a board folder, also of one Renode cannot run."""
    from . import library, solid, spec
    raw = spec.read(folder)
    try:
        panel = library.load(folder).board.panel
    except BoardError:
        panel = spec.plain(spec.arrange(raw))
    photo = folder / str(raw["photo"]) if raw.get("photo") else None
    return solid.model(panel), photo if photo and photo.is_file() else None
