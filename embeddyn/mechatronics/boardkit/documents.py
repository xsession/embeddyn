"""The documents of a board: the board's manual, the datasheet of its chip and those of its sensors.

Where they come from: the links in Zephyr's documentation of the board, and the makers' usual addresses for a part number.
They are kept in ``datasheets/`` of the Studio's data folder (``$EMBEDDYN_DATASHEETS_DIR``), one folder per maker, with
where each came from. They belong to their makers: a board.yaml lists the addresses, not the files."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from . import net

LIST = "documents.json"
_lock = threading.RLock()
_hosts: dict[str, threading.Lock] = {}


@dataclass
class Document:
    """One document: ``kind`` is board (manual or user guide), schematic, chip (datasheet), reference, part or page."""
    kind: str
    title: str
    subject: str = ""                    # what it is about: the board's name or a part number
    urls: list[str] = field(default_factory=list)      # tried in turn
    file: str = ""                       # where it is, once it is here
    url: str = ""                        # where that came from
    pages: int = 0
    size: int = 0
    problem: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v or k in ("kind", "title")}


def folder() -> Path:
    configured = os.environ.get("EMBEDDYN_DATASHEETS_DIR")
    return Path(configured).expanduser() if configured else net.data_dir() / "datasheets"


# --- the makers' addresses --------------------------------------------------------------------------------------------

def _st(part: str) -> list[str]:
    part = part.lower()
    out = [part, part[:11], part[:11] + "g"] if part.startswith("stm32") else [part, part + "tr", re.sub(r"(tr|h)$", "", part)]
    return [f"https://www.st.com/resource/en/datasheet/{p}.pdf" for p in dict.fromkeys(out) if len(p) > 5]


def _ti(part: str) -> list[str]:
    return [f"https://www.ti.com/lit/gpn/{p}" for p in dict.fromkeys([part.lower(), re.sub(r"(?<=\d)[a-z]{1,4}$", "", part.lower())])]


_FIXED = {
    "RP2040": "https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf", "RP2350": "https://datasheets.raspberrypi.com/rp2350/rp2350-datasheet.pdf",
    "ESP32": "https://www.espressif.com/sites/default/files/documentation/esp32_datasheet_en.pdf",
    "ESP8266": "https://www.espressif.com/sites/default/files/documentation/0a-esp8266ex_datasheet_en.pdf",
    "ATMEGA328P": "https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-7810-Automotive-Microcontrollers-ATmega328P_Datasheet.pdf",
    "ATMEGA2560": "https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-2549-8-bit-AVR-Microcontroller-ATmega640-1280-1281-2560-2561_datasheet.pdf",
    "SSD1306": "https://cdn-shop.adafruit.com/datasheets/SSD1306.pdf", "ILI9341": "https://cdn-shop.adafruit.com/datasheets/ILI9341.pdf",
    "SSD1351": "https://cdn-shop.adafruit.com/datasheets/SSD1351-Revision+1.3.pdf", "SH1106": "https://cdn.velleman.eu/downloads/29/infosheets/sh1106_datasheet.pdf",
    "ST7789V": "https://www.rhydolabz.com/documents/33/ST7789.pdf", "MPU6050": "https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Datasheet1.pdf",
    "WS2812B": "https://cdn-shop.adafruit.com/datasheets/WS2812B.pdf", "HD44780": "https://www.sparkfun.com/datasheets/LCD/HD44780.pdf",
    "CH32V003F4P6": "https://www.wch-ic.com/downloads/file/359.html", "APDS9960": "https://cdn.sparkfun.com/assets/learn_tutorials/3/2/1/Avago-APDS-9960-datasheet.pdf",
    "MAX7219": "https://www.analog.com/media/en/technical-documentation/data-sheets/max7219-max7221.pdf",
}
_BOSCH = re.compile(r"^BM[AEGIMPX]\d|^BMI|^BME|^BNO", re.I)
_TI_PARTS = re.compile(r"^(LM3S|TM4C|MSP|CC\d{4}|TMS320|AM\d{3}|TMP\d|INA\d|OPT\d|HDC\d|ADS\d|DRV\d|LM75|BQ\d|TCA\d|DAC\d|F28|LMP|TAS\d|FDC)", re.I)
_ST_PARTS = re.compile(r"^(STM32|STM8|LSM|LIS|LPS|HTS|IIS|ISM|VL5|VL6|STTS|IMP|MP34|M24|ST25|STSAFE|SPC|H3LIS|L3GD|VD6)", re.I)
_ADI_PARTS = re.compile(r"^(ADXL|ADT7|MAX\d|LTC\d|AD\d{3}|DS\d{2})", re.I)


def addresses(part: str) -> list[str]:
    """Where the maker keeps the datasheet of a part, the likeliest first; [] when there is no pattern for it."""
    name = re.sub(r"[^A-Za-z0-9-]", "", part).upper()
    if not name:
        return []
    fixed = next((url for key, url in sorted(_FIXED.items(), key=lambda kv: -len(kv[0])) if name == key or (len(key) > 6 and name.startswith(key))), None)
    if fixed:
        return [fixed]
    esp = re.match(r"^ESP32-?([SCHP]\d)", name)
    if esp:
        return [f"https://www.espressif.com/sites/default/files/documentation/esp32-{esp[1].lower()}_datasheet_en.pdf"]
    if name.startswith("TMS320") or name.startswith("F28"):
        return _ti(name if name.startswith("TMS") else f"TMS320{name}")
    if _ST_PARTS.match(name):
        return _st(name)
    if _TI_PARTS.match(name):
        return _ti(name)
    if _BOSCH.match(name):
        low = name.lower()
        return [f"https://www.bosch-sensortec.com/media/boschsensortec/downloads/datasheets/bst-{low}-ds{n}.pdf" for n in ("002", "001", "000", "003")]
    if _ADI_PARTS.match(name):
        return [f"https://www.analog.com/media/en/technical-documentation/data-sheets/{name.lower()}.pdf"]
    nrf = re.match(r"^NRF(\d{4,5})", name)
    if nrf:
        return [f"https://docs-be.nordicsemi.com/bundle/ps_nrf{nrf[1]}/attach/nRF{nrf[1]}_PS_v{v}.pdf" for v in ("1.11", "1.10", "1.9", "1.8", "1.7", "1.1", "1.0", "3.2")]
    return []


_MANUAL = re.compile(r"user.?s?.?(manual|guide)|hardware.?(manual|guide|reference)|board.?manual|getting.?started|\bUM\d{3,}|user_manual|\bUG\b|lit/ug|datasheet|data.?sheet|technical.?reference.?manual", re.I)
_SCHEMATIC = re.compile(r"schematic|schem\b|circuit", re.I)
_REFERENCE = re.compile(r"reference.?manual|technical.?reference|reference_manual|\bRM\d{4}", re.I)
_TOOL = re.compile(r"openocd|lauterbach|trace32|jlink|j-link|segger|stm32cube(prog|ide)|pyocd|github\.com/(?!.*\.pdf)|zephyrproject|wikipedia|youtube|programmer|ide\b|forum|/tools?/|sdk", re.I)


def from_links(links: Iterable[tuple[str, str]], board: str, chip: str) -> list[Document]:
    """Documents among the links of a board's documentation."""
    out: list[Document] = []
    family = re.sub(r"[^a-z0-9]", "", chip.lower())[:9]
    for title, url in links:
        text = f"{title} {url}"
        pdf = re.search(r"\.pdf($|[?#])|/lit/(ug|ds|pdf|gpn|ml|sp)", url, re.I)
        if re.search(r"lauterbach|trace32|firmware|front-?end|debug output", text, re.I) or _TOOL.search(text) and not pdf:
            continue
        about_chip = family and family[:8] in re.sub(r"[^a-z0-9]", "", text.lower()) and not re.search(r"board|nucleo|discovery|kit|\bdk\b", title, re.I)
        if _SCHEMATIC.search(text):
            kind = "schematic"
        elif _REFERENCE.search(text) and (about_chip or not re.search(r"board|nucleo|discovery|kit\b|\bdk\b|launchpad", title, re.I)):
            kind = "reference"
        elif about_chip and (pdf or re.search(r"data.?sheet|product spec", text, re.I)):
            kind = "chip"
        elif pdf or _MANUAL.search(text):
            kind = "board"
        else:
            kind = "page"
        out.append(Document(kind, title, chip if kind in ("chip", "reference") else board, [url]))
    return out


def of_part(part: str, kind: str = "part") -> Document | None:
    urls = addresses(part)
    return Document(kind, f"{part} datasheet", part, urls) if urls else None


# --- fetching ---------------------------------------------------------------------------------------------------------

def _listing() -> dict[str, dict[str, Any]]:
    try:
        return json.loads((folder() / LIST).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _remember(url: str, row: dict[str, Any]) -> None:
    with _lock:
        rows = _listing()
        rows[url] = row
        net.write(folder() / LIST, json.dumps(rows, indent=1, ensure_ascii=False).encode())


def _name(document: Document, url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    stem = re.sub(r"[^\w.+-]+", "_", urllib.parse.unquote(parts.path.rsplit("/", 1)[-1])).strip("_") or "document"
    if not re.search(r"[a-z]{2,}", stem, re.I) or re.match(r"^dm\d+", stem, re.I) or len(stem) < 6:
        stem = f"{re.sub(r'[^A-Za-z0-9]+', '_', document.title).strip('_')[:60]}_{stem}"
    return re.sub(r"(\.pdf)?$", ".pdf", stem, count=1, flags=re.I)


def _known(url: str) -> dict[str, Any] | None:
    row = _listing().get(url)
    path = folder() / row["file"] if row else None
    return {**row, "file": str(path)} if path and path.is_file() else None


def _get(document: Document, url: str) -> dict[str, Any]:
    """Fetch one address (or a PDF its page links to) into the library."""
    known = _known(url)
    if known:
        return known
    host = (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.")
    with _lock:
        one_at_a_time = _hosts.setdefault(host, threading.Lock())
    with one_at_a_time:                                    # be gentle with a maker's site
        known = _known(url)
        if known:
            return known
        content, kind, final = net.fetch(url)
        if not content.startswith(b"%PDF-") and b"<html" in content[:4000].lower():
            better = pdf_in_page(content.decode("utf-8", "replace"), final, document)
            if not better:
                raise net.FetchError(f"{url}: a web page without a PDF of it")
            content, kind, final = net.fetch(better)
        if not content[:1024].lstrip().startswith(b"%PDF-") or b"%%EOF" not in content[-4096:]:
            raise net.FetchError(f"{url}: not a complete PDF")
        path = folder() / re.sub(r"[^\w.-]", "_", host) / _name(document, final)
        digest = hashlib.sha256(content).hexdigest()
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            path = path.with_stem(f"{path.stem}_{digest[:8]}")
        net.write(path, content)
        row = {"file": path.relative_to(folder()).as_posix(), "url": final, "title": document.title, "kind": document.kind, "subject": document.subject,
               "sha256": digest, "size": len(content), "pages": pages(content), "fetched": time.strftime("%Y-%m-%d")}
        _remember(url, row)
        return {**row, "file": str(path)}


def pages(content: bytes) -> int:
    counts = [int(n) for n in re.findall(rb"/Type\s*/Pages\b[^>]{0,400}?/Count\s+(\d+)", content)] + [int(n) for n in re.findall(rb"/Count\s+(\d+)[^>]{0,400}?/Type\s*/Pages\b", content)]
    known = max(counts, default=0)
    if not known:                                          # a compressed catalogue: ask a reader, when there is one
        try:
            import pypdfium2
            known = len(pypdfium2.PdfDocument(content))
        except Exception:                                  # not installed, or a file it cannot read: the count is a courtesy
            pass
    return known or max((int(n) for n in re.findall(rb"/Linearized[^>]*?/N\s+(\d+)", content[:2048])), default=0)


def pdf_in_page(html: str, base: str, document: Document) -> str:
    """The address of the PDF on a product page that is about the document's subject; "" when none clearly is."""
    subject = re.sub(r"[^a-z0-9]", "", document.subject.lower())
    best = (0, "")
    for url, title in re.findall(r'<a[^>]+href="([^"]+?\.pdf(?:\?[^"]*)?)"[^>]*>(.*?)</a>', html, re.I | re.S):
        text = re.sub(r"[^a-z0-9]", "", f"{url} {re.sub('<[^>]+>', ' ', title)}".lower())
        about = len(os.path.commonprefix([subject, text[text.find(subject[:6]):]])) if len(subject) > 5 and subject[:6] in text else 0
        wanted = {"schematic": "schematic", "reference": "reference", "chip": "datasheet", "part": "datasheet", "board": "manual|userguide|datasheet"}.get(document.kind, "datasheet")
        score = about + (6 if re.search(wanted, text) else 0) - (4 if re.search(r"errata|pcn|notice|brief|brochure|flyer|certificat", text) else 0)
        if score > best[0]:
            best = (score, urllib.parse.urljoin(base, url.replace("&amp;", "&")))
    return best[1] if best[0] >= 6 else ""


def get(document: Document) -> Document:
    """Bring a document here: from the library, or from the first address that has it."""
    problems = []
    for url in document.urls:
        try:
            row = _get(document, url)
        except net.FetchError as error:
            problems.append(error)
            if error.status in (401, 403, 429):            # the site does not want this: leave it to a person
                break
            continue
        document.file, document.url, document.pages, document.size, document.problem = row["file"], row["url"], row["pages"], row["size"], ""
        return document
    refused = next((e for e in problems if e.status in (401, 403, 429)), None)
    document.problem = f"the site only gives it to a browser ({refused.status}): open {document.urls[0]}" if refused else str(problems[0] if problems else "no address is known")
    return document


def get_all(documents: list[Document], progress: Callable[[Document], None] | None = None) -> list[Document]:
    def one(document: Document) -> Document:
        get(document)
        if progress:
            progress(document)
        return document
    with ThreadPoolExecutor(max_workers=6) as pool:
        return list(pool.map(one, documents))


def library() -> list[dict[str, Any]]:
    """Every document here."""
    return [{**row, "file": str(folder() / row["file"])} for row in _listing().values() if (folder() / row["file"]).is_file()]


def inside(path: str) -> Path:
    """A document of the library by its path; KeyError for anything else."""
    found = Path(path).resolve()
    if folder().resolve() not in found.parents or not found.is_file() or found.suffix.lower() != ".pdf":
        raise KeyError(path)
    return found
