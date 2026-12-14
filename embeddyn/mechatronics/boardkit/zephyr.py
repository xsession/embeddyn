"""Dev boards from the Zephyr project's board descriptions: about 1200 boards with their chip, LEDs, buttons, displays,
sensors, console and the links to their manuals.

``zephyr_boards.json`` is the index (names, chips and the files of each board at one commit); the files themselves are read
from GitHub when a board is brought in, or from your own Zephyr tree when ``ZEPHYR_BASE`` names one. Zephyr's files are
Apache-2.0. ``python -m embeddyn.mechatronics.boardkit.zephyr <zephyr tree>`` makes the index anew."""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any

from . import chips, net, sensors
from .devicetree import Node, Tree, number
from .kinds import COLORS
from .spec import BoardError, identifier

INDEX = Path(__file__).with_name("zephyr_boards.json")
SITE = "https://raw.githubusercontent.com/zephyrproject-rtos/zephyr"
PICTURES = (".jpg", ".jpeg", ".png", ".webp")
SCREENS = {"ssd1306": "oled", "ssd1309": "oled", "ssd1305": "oled_ssd1305", "sh1106": "oled_sh1106", "ssd1327": "oled_ssd1327", "ssd1351": "oled_ssd1351",
           "ili9341": "tft_ili9341", "st7789v": "tft_st7789", "pcd8544": "lcd_nokia"}
KEYS = {"UP": "ArrowUp", "DOWN": "ArrowDown", "LEFT": "ArrowLeft", "RIGHT": "ArrowRight", "ENTER": "Enter", "SPACE": " "}


@dataclass(frozen=True)
class Entry:
    """One board of the index."""
    name: str                            # nucleo_f411re
    title: str                           # Nucleo F411RE
    vendor: str
    socs: tuple[str, ...]
    folder: str                          # boards/st/nucleo_f411re
    files: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "title": self.title, "vendor": self.vendor, "socs": list(self.socs)}


@lru_cache(maxsize=1)
def _index() -> tuple[str, tuple[Entry, ...]]:
    raw = json.loads(INDEX.read_text(encoding="utf-8"))
    return raw["commit"], tuple(Entry(n, t, v, tuple(s), f, tuple(files)) for n, t, v, s, f, files in raw["boards"])


def boards() -> tuple[Entry, ...]:
    return _index()[1]


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def search(text: str, limit: int = 20) -> list[Entry]:
    """Boards whose name, title, vendor or chip has every word of the text; the closest name first."""
    words = [_plain(w) for w in re.split(r"[\s_/-]+", text) if _plain(w)]
    whole = _plain(text)
    out = []
    for entry in boards():
        name, title = _plain(entry.name), _plain(entry.title)
        everything = " ".join((name, title, _plain(entry.vendor), *map(_plain, entry.socs)))
        if whole in (name, title):
            rank = 0
        elif whole and (name.endswith(whole) or title.endswith(whole)):
            rank = 1
        elif whole and (whole in name or whole in title):
            rank = 2
        elif words and all(w in everything for w in words):
            rank = 3
        else:
            continue
        out.append((rank, len(name), entry.name, entry))
    return [row[3] for row in sorted(out, key=lambda r: r[:3])[:limit]]


def find(text: str) -> Entry | None:
    """The board a name stands for, when there is no doubt."""
    wanted = _plain(text)
    exact = [e for e in boards() if wanted in (_plain(e.name), _plain(e.title))]
    if exact:
        return exact[0]
    near = [e for e in boards() if wanted and (_plain(e.name).endswith(wanted) or _plain(e.title).endswith(wanted))]
    return near[0] if len(near) == 1 else None


# --- files ------------------------------------------------------------------------------------------------------------

def read_file(path: str) -> bytes | None:
    """A file of the Zephyr tree by its path in it; None when there is none."""
    path = os.path.normpath(path).replace(os.sep, "/")
    if path.startswith(("..", "/")):
        return None
    base = os.environ.get("ZEPHYR_BASE")
    if base and (Path(base) / "boards").is_dir():
        local = Path(base) / path
        return local.read_bytes() if local.is_file() else None
    return net.cached(f"{SITE}/{_index()[0]}/{path}", missing_ok=True)


@dataclass
class Source:
    """What Zephyr has about a board."""
    entry: Entry
    tree: Tree
    doc: str
    links: list[tuple[str, str]]         # (title, address) the documentation gives
    picture: str                         # path of its photo, "" without
    variant: str


def _variants(entry: Entry) -> list[str]:
    """The board's devicetree files, the plain board first."""
    mains = [f for f in entry.files if f.endswith(".dts")]
    odd = re.compile(r"(_ns|_cpunet|_cpuflpr|_cpuppr|_cpurad|_cpulpr|_sbl|_mcuboot|_uf2|_hpcore.*|_lpcore|_procpu_.*|_appcpu_.*|_m4|_m0|_cm4|_cm0p|_ext_flash.*)\.dts$")
    second = re.compile(r"appcpu|cpu0|cpuapp|m7|m33|cm33|hpcore|procpu")
    return sorted(mains, key=lambda f: (f != f"{entry.name}.dts", not Path(f).stem.startswith(entry.name), bool(odd.search(f)), not second.search(f),
                                        len(f), f))


def read(entry: Entry, variant: str = "") -> Source:
    tree = Tree()
    mains = _variants(entry)
    chosen = next((f for f in mains if variant and _plain(variant) in _plain(f)), mains[0] if mains else "")
    if not chosen:
        raise BoardError(f"{entry.title}: Zephyr has no devicetree for it")

    def include_from(folder: str) -> Any:
        def include(name: str, quoted: bool) -> str | None:
            for place in ([folder, entry.folder] if quoted else []) + ["boards", "boards/common", f"boards/{entry.vendor}/common", entry.folder, "dts"]:
                if place == "dts":                         # the chip's own files: not needed
                    return None
                path = os.path.normpath(f"{place}/{name}").replace(os.sep, "/")
                if path.startswith(entry.folder + "/") and path.removeprefix(entry.folder + "/") not in entry.files:
                    continue                               # the index knows this folder: no need to ask
                if not quoted and "/" not in name and place != entry.folder:
                    continue
                if not quoted and place == "boards" and not (name.startswith(("common/", f"{entry.vendor}/"))):
                    continue
                data = read_file(path)
                if data is not None:
                    return data.decode("utf-8", "replace")
            return None
        return include
    for name in (chosen, *(f for f in entry.files if variant and f.endswith(".overlay") and "/" not in f and _plain(variant) in _plain(f))):
        data = read_file(f"{entry.folder}/{name}")
        if data is None:
            raise BoardError(f"{entry.folder}/{name}: not found")
        tree.read(data.decode("utf-8", "replace"), include_from(str(PurePosixPath(f"{entry.folder}/{name}").parent)))
    doc = "\n".join((read_file(f"{entry.folder}/{f}") or b"").decode("utf-8", "replace") for f in entry.files if f.endswith(".rst"))
    return Source(entry, tree, doc, links(doc), _picture(entry, doc), Path(chosen).stem)


def links(doc: str) -> list[tuple[str, str]]:
    """(title, address) of the links in a documentation page."""
    out: dict[str, str] = {}
    for title, url in [*re.findall(r"^\s*\.\. _`?([^`:\n]+)`?:\s*\n?\s*(https?://\S+)", doc, re.M), *re.findall(r"`([^`<]+?)\s*<(https?://[^>\s]+)>`_", doc)]:
        out.setdefault(url.strip().rstrip("."), re.sub(r"\s+", " ", title).strip())
    return [(title, url) for url, title in out.items()]


def _picture(entry: Entry, doc: str) -> str:
    pictures = [f for f in entry.files if f.lower().endswith(PICTURES)]
    if not pictures:
        return ""
    wanted = _plain(entry.name)
    odd = re.compile(r"pin|header|conn|arduino_|morpho|block|schem|jumper|swd|debug|diagram|layout", re.I)

    def rank(name: str) -> tuple:
        stem = _plain(Path(name).stem)
        return (stem != wanted, stem not in wanted and wanted not in stem, bool(odd.search(Path(name).stem.replace(entry.name, ""))), doc.find(Path(name).name), name)
    return f"{entry.folder}/{min(pictures, key=rank)}"


# --- what is on the board ---------------------------------------------------------------------------------------------

@dataclass
class Found:
    """The parts of a board, as board.yaml has them, and what could not be taken over."""
    parts: list[dict[str, Any]] = field(default_factory=list)
    notes: list[tuple[str, str]] = field(default_factory=list)         # (level, message)
    console: str = ""
    can: str = ""
    connectors: dict[str, dict[str, str]] = field(default_factory=dict)  # connector -> {its pin: the chip's pin}
    others: list[str] = field(default_factory=list)                    # chips named in it that Renode has no model for


class _Reader:
    def __init__(self, source: Source, chip: chips.Chip | None) -> None:
        self.tree, self.chip, self.out = source.tree, chip, Found()
        self.soc = " ".join(source.entry.socs).lower()
        self.ids: set[str] = set()

    # -- pins ---------------------------------------------------------------------------------------------------------
    def pin(self, cells: list[str]) -> tuple[str, str]:
        """(pin name, flags) of <&port number flags>, through connectors; ("", why not) when there is none."""
        for _ in range(4):
            if not cells or not cells[0].startswith("&"):
                return "", "no pin"
            node = self.tree.labels.get(cells[0][1:])
            rows = [row for row in (node.props.get("gpio-map", []) if node else []) if isinstance(row, list)]
            if not rows:
                break
            flat = [c for row in rows for c in row]
            wanted = self._value(cells[1]) if len(cells) > 1 else ""
            mapped = next((flat[k + 2:k + 5] for k in range(0, len(flat) - 3) if self._value(flat[k]) == wanted and flat[k + 2].startswith("&")
                           and (k == 0 or not flat[k - 1].startswith("&"))), None)
            if mapped is None:
                return "", f"{cells[0]} {wanted} is not wired"
            cells = [*mapped[:2], *cells[2:]]
        port, index = cells[0][1:], number(self._value(cells[1]) if len(cells) > 1 else "", -1)
        flags = " ".join(cells[2:])
        if index < 0:
            return "", f"{port} {cells[1:2]}"
        name = self.name(port, index)
        return (name, flags) if name else ("", f"{port} {index}")

    def _value(self, cell: str) -> str:
        cell = self.tree.defines.get(cell, cell)
        return str(number(cell)) if re.match(r"^\(?\s*(0x)?[0-9a-fA-F]+\s*\)?$", cell) else cell

    def name(self, port: str, index: int) -> str:
        """A pin as the schematic says it, checked against the chip Renode has."""
        digit = re.search(r"(\d+)(_lo|_hi)?$", port)
        letter = re.search(r"(?:gpio|port|pio|^p)_?([a-z])$", port)
        options: list[str] = []
        if letter:
            options = [f"P{letter[1].upper()}{index}", f"PT{letter[1].upper()}{index}", f"{port}.{index}"]
        elif digit:
            block = int(digit[1])
            if re.search(r"esp32|rp2", self.soc):
                options = [f"GPIO{index + (32 * (block if digit[2] is None else digit[2] == '_hi') if 'rp2' not in self.soc or digit[2] else 0)}"]
            elif "nrf" in self.soc:
                options = [f"P{block}.{index:02d}"]
            elif "ioport" in port:
                options = [f"P{block:X}{index:02d}"]
            else:
                options = [f"{port}.{index}", f"P{block}_{index}", f"P{block}.{index}"]
        elif re.fullmatch(r"gpio|pio|gpio_prt.*", port):
            options = [f"GPIO{index}", str(index)]
        else:
            return ""
        for option in options:
            try:
                if self.chip and self.chip.pin(option):
                    return option
            except ValueError:
                continue
        return options[0]

    def id(self, text: str) -> str:
        base = identifier(text, "part")
        out, n = base, 2
        while out in self.ids:
            out, n = f"{base}_{n}", n + 1
        self.ids.add(out)
        return out

    def add(self, part_id: str, kind: str, **fields: Any) -> None:
        self.out.parts.append({"id": self.id(part_id), "kind": kind, **{k: v for k, v in fields.items() if v not in (None, "", {}, [])}})

    def note(self, level: str, message: str) -> None:
        self.out.notes.append((level, message))

    # -- parts --------------------------------------------------------------------------------------------------------
    def read(self) -> Found:
        root = self.tree.root
        seen: set[str] = set()
        for group in self.tree.find("gpio-leds"):
            if not group.disabled:
                self.lights(list(group.children.values()), seen)
        for group in self.tree.find("pwm-leds"):
            for node in group.children.values() if not group.disabled else []:
                pin = self.pwm_pin(node.cells("pwms"))
                title = node.text("label") or (node.label or node.name).replace("_", " ")
                if pin and pin in seen:
                    continue                               # the same LED, dimmed
                if pin:
                    seen.add(pin)
                    if re.search(r"buzz|beep|speaker", title, re.I):
                        self.add("buzzer", "speaker", pin=pin, label=title)
                    else:
                        self.add(node.label or node.name, "led", pin=pin, label=title, color=_color(f"{title} {node.name} {node.label}") or "green",
                                 active_low="INVERTED" in " ".join(node.cells("pwms")) or None)
        for group in self.tree.find("gpio-keys"):
            for node in group.children.values() if not group.disabled else []:
                pin, flags = self.pin(node.cells("gpios"))
                title = node.text("label") or (node.label or node.name).replace("_", " ")
                if not pin:
                    self.note("info", f"button {title}: on {flags}, which is not a pin of the chip")
                    continue
                key = next((KEYS[w] for w in re.findall(r"[A-Z]+", " ".join(node.cells("zephyr,code"))) if w in KEYS), "")
                part = {"pin": pin, "label": title, "key": key, "active_low": None if "ACTIVE_LOW" in flags else False}
                self.add(node.label or node.name, "switch" if re.search(r"\b(dip|slide|switch [ab0-9]$)", title, re.I) and not re.search(r"push|button", title, re.I) else "button",
                         **{k: v for k, v in part.items() if not (k == "key" and not v)})
        for node in root.walk():
            if node.disabled:
                continue
            names = node.strings("compatible")
            if "gpio-qdec" in names:
                pins = node.props.get("gpios", [])
                both = [self.pin(g[k:k + 3])[0] for g in pins if isinstance(g, list) for k in range(0, len(g), 3)]
                if len(both) == 2 and all(both):
                    self.add(node.label or "encoder", "encoder", pins={"a": both[0], "b": both[1]})
            elif any("ws2812" in n for n in names):
                self.pixels(node)
            elif names and node.parent is not None and node.parent is not root:
                self.device(node, names)
        console = self.tree.chosen("zephyr,console") or self.tree.chosen("zephyr,shell-uart")
        if console is not None and self.chip:
            for label in console.labels:
                try:
                    self.out.console = self.chip.peripheral("uart", label)
                    break
                except ValueError:
                    continue
        can = self.tree.chosen("zephyr,canbus")
        if can is not None and self.chip:
            self.out.can = next((n for label in can.labels for n in self.chip.names("can") if n.lower() == label.lower()), "")
        for node in root.walk():
            if "gpio-map" in node.props:
                flat = node.cells("gpio-map")
                pins = {}
                for k in range(len(flat) - 2):
                    if flat[k + 2].startswith("&") and not flat[k].startswith("&") and (k == 0 or not flat[k - 1].startswith("&")):
                        pins[re.sub(r"^ARDUINO_HEADER_R3_", "", flat[k])] = self.pin(flat[k + 2:k + 5])[0]
                if pins:
                    self.out.connectors[node.label or node.name] = pins
        return self.out

    def lights(self, nodes: list[Node], seen: set[str]) -> None:
        """LEDs; three that are called red, green and blue of one thing are one RGB LED."""
        rows = []
        for node in nodes:
            pin, flags = self.pin(node.cells("gpios"))
            title = node.text("label") or (node.label or node.name).replace("_", " ")
            if not pin:
                self.note("info", f"LED {title}: on {flags}, which is not a pin of the chip")
                continue
            if pin in seen:
                continue
            seen.add(pin)
            rows.append((node, title, pin, "ACTIVE_LOW" in flags, _color(f"{title} {node.name} {node.label}")))
        groups: dict[str, list] = {}
        for row in rows:
            if row[4] in ("red", "green", "blue"):
                stem = re.sub(r"[^a-z0-9]", "", re.sub(r"red|green|blue|[rgb](?=led\b)|[_ ][rgb]$", "", row[1].lower()))
                groups.setdefault(re.sub(r"\d+$", "", stem) if not re.search(r"\d", stem) or len(rows) == 3 else stem, []).append(row)
        merged = set()
        for stem, group in groups.items():
            colors = {row[4]: row for row in group}
            if len(group) == 3 and len(colors) == 3 and len({row[3] for row in group}) == 1:
                merged |= {row[2] for row in group}
                self.add("rgb", "rgb_led", pins={c: colors[c][2] for c in ("red", "green", "blue")}, active_low=group[0][3] or None, label="RGB LED")
        for node, title, pin, low, color in rows:
            if pin not in merged:
                self.add(node.label or node.name, "led", pin=pin, label=title, color=color or "green", active_low=low or None)

    def pixels(self, node: Node) -> None:
        pin = self.pin(node.cells("gpios"))[0] if node.cells("gpios") else ""
        if not pin:                                        # on a PIO, SPI, I2S or RMT: its data pin is in the pin control
            for owner in (node, node.parent):
                pin = pin or next((self._macro_pin(c) for c in self._pinctrl(owner) if re.search(r"MOSI|WS2812|PIO\d_P|SDOUT|RMT|_O_", c, re.I) and self._macro_pin(c)), "")
        count = node.number("chain-length", 1)
        if pin:
            self.add(node.label or "pixels", "pixels", pin=pin, count=count, size=[max(5.0, min(5.5 * count, 60.0)), 5.0], label=node.text("label") or "RGB LED" if count == 1 else "RGB LEDs")
        else:
            self.note("info", f"{count} addressable LED(s): their data pin is not clear from the description")

    def _pinctrl(self, node: Node | None) -> list[str]:
        """Every pin function a peripheral uses: names of STM32 pin nodes and macros of the others."""
        out = []
        for ref in (c for c in (node.cells("pinctrl-0") if node else []) if c.startswith("&")):
            out.append(ref[1:])
            target = self.tree.labels.get(ref[1:])
            for inner in target.walk() if target else []:
                for prop in ("psels", "pinmux", "pins"):
                    out += inner.cells(prop)
        return out

    def _macro_pin(self, macro: str) -> str:
        m = re.search(r"NRF_PSEL\(\s*\w+,\s*(\d+),\s*(\d+)", macro)
        if m:
            return f"P{m[1]}.{int(m[2]):02d}"
        m = re.search(r"_GPIO(\d+)|(?:PWM_\d+[AB]|PIO\d|SPI\d_\w+)_P(\d+)", macro)
        if m:
            return f"GPIO{m[1] or m[2]}"
        m = re.search(r"_p([a-k])(\d{1,2})$", macro)
        return f"P{m[1].upper()}{m[2]}" if m else ""

    def pwm_pin(self, cells: list[str]) -> str:
        """The pin a <&pwm channel ...> comes out at, from the pin control of the PWM."""
        if len(cells) < 2 or not cells[0].startswith("&"):
            return ""
        node, channel = self.tree.labels.get(cells[0][1:]), number(cells[1], -1)
        for function in self._pinctrl(node):
            named = re.search(r"tim\d+_ch(\d)n?_p[a-k]\d+$", function) or re.search(r"PWM_OUT(\d)", function) or re.search(r"LEDC_CH(\d)_", function)
            slice_ = re.search(r"PWM_(\d+)([AB])_P", function)
            at = int(named[1]) if named else 2 * int(slice_[1]) + (slice_[2] == "B") if slice_ else None
            if at == channel:
                return self._macro_pin(function)
        return ""

    def device(self, node: Node, names: list[str]) -> None:
        """A chip on an I2C or SPI bus."""
        device = names[0].split(",")[-1]
        bus_node, dc = node.parent, ""
        if bus_node and "zephyr,mipi-dbi-spi" in bus_node.strings("compatible"):
            dc = self.pin(bus_node.cells("dc-gpios"))[0]
            spi = next((c for c in bus_node.cells("spi-dev") if c.startswith("&")), "")
            bus_node = self.tree.node(spi) if spi else bus_node
        dc = dc or self.pin(node.cells("data-cmd-gpios") or node.cells("cmd-data-gpios") or node.cells("dc-gpios"))[0]
        kind, bus = "", ""
        for label in (bus_node.labels if bus_node else []):
            kind = "i2c" if "i2c" in label or "twi" in label else "spi" if re.search(r"spi|ssi", label) else kind
        if kind and self.chip:
            for label in bus_node.labels:
                try:
                    bus = self.chip.peripheral(kind, label)
                    break
                except ValueError:
                    continue
        if not kind:
            return
        title = node.text("label") or device.upper()
        pins: dict[str, Any] = {"bus": bus or bus_node.label or kind}
        if kind == "spi":
            selects = bus_node.cells("cs-gpios")
            at = node.number("reg", 0) * 3
            cs = self.pin(selects[at:at + 3])[0] if len(selects) >= at + 2 else ""
            pins.update({k: v for k, v in {"cs": cs, "dc": dc}.items() if v})
        address = {"address": f"0x{node.number('reg'):02X}"} if kind == "i2c" and node.cells("reg") else {}
        screen = next((s for name, s in SCREENS.items() if device.startswith(name)), "")
        if screen:
            size = {k: node.number(k) for k in ("width", "height") if node.cells(k)} if screen.startswith("oled") else {}
            if screen == "oled" and size.get("height") not in (None, 32, 64):
                size.pop("height")
            self.add(node.label or device, screen, pins=pins, label=title, **address, **size)
            return
        chip = sensors.find(device)
        if chip and kind in sensors.table()[chip]["buses"]:
            self.add(device, "sensor", chip=chip, pins={k: v for k, v in pins.items() if k != "dc"}, label=chip.split("_")[0], **address)
        elif re.search(r"nor|flash|at24|at25|eeprom|fram|sdhc|spidev|temp-vref", device) is None or "jedec" in names[0]:
            self.out.others.append("SPI FLASH" if "jedec" in names[0] else device.upper())


def _color(text: str) -> str:
    text = text.lower().replace("_", " ")
    return next((c for c in COLORS if re.search(rf"(?<![a-z]){c}(?![a-z])", text)), "")


def parts(source: Source, chip: chips.Chip | None) -> Found:
    return _Reader(source, chip).read()


def mcu_name(source: Source) -> str:
    """The chip's full part number: the documentation usually has it, the index only the family."""
    soc = source.entry.socs[0] if source.entry.socs else ""
    stem = re.sub(r"x+[a-z]?$", "", re.sub(r"(?<=[0-9])xx.*$", "", soc.lower()))
    included = re.findall(r"#include <[^>]*?/([a-z0-9]+)(?:X.)?\.dtsi>", source.doc)
    found = re.findall(rf"(?<![A-Za-z0-9]){re.escape(stem)}[A-Za-z0-9]*", f"{source.doc} {' '.join(included)}", re.I) if len(stem) > 4 else []
    if soc.startswith("stm32"):
        pattern = re.compile(re.escape(soc.lower()).replace("x", "[a-z0-9]"))
        full = [f for f in found if pattern.match(f.lower()) and not re.search(r"x", f[len(stem):], re.I) and len(f) >= len(soc)]
        if full:
            best = max(set(full), key=lambda f: (full.count(f), -len(f)))
            return best.upper()
    return max(found, key=lambda f: (found.count(f), len(f))).upper() if found and not soc.startswith(("stm32", "nrf", "esp")) else \
        soc.replace("nrf", "nRF") if soc.startswith("nrf") else soc.upper()


# --- the index --------------------------------------------------------------------------------------------------------

def make_index(tree: Path) -> dict[str, Any]:
    """The index of a Zephyr checkout (pictures are listed even when they are not checked out)."""
    import subprocess

    import yaml
    commit = subprocess.run(["git", "-C", str(tree), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    names = subprocess.run(["git", "-C", str(tree), "ls-tree", "-r", "--name-only", "HEAD", "boards/"], capture_output=True, text=True, check=True).stdout.splitlines()
    by_folder: dict[str, list[str]] = {}
    roots = sorted(n.rsplit("/", 1)[0] for n in names if n.endswith("/board.yml"))
    owners = set(roots)
    for name in names:
        if not name.lower().endswith((".dts", ".dtsi", ".overlay", ".rst", *PICTURES)):
            continue
        folder = PurePosixPath(name).parent
        owner = next((str(p) for p in (folder, *folder.parents) if str(p) in owners), None)
        if owner:
            by_folder.setdefault(owner, []).append(name.removeprefix(owner + "/"))
    rows = []
    for folder in roots:
        raw = yaml.safe_load((tree / folder / "board.yml").read_text(encoding="utf-8")) or {}
        for board in raw.get("boards") or ([raw["board"]] if raw.get("board") else []):
            if "extend" in board or board.get("vendor") in ("qemu", "zephyr", "renode", "arm") or folder.split("/")[1] in ("qemu", "native", "shields"):
                continue
            files = sorted(by_folder.get(folder, []))
            rows.append([board["name"], str(board.get("full_name") or board["name"]), str(board.get("vendor") or folder.split("/")[1]),
                         [s["name"] for s in board.get("socs") or []], folder, files])
    return {"commit": commit, "boards": rows}


if __name__ == "__main__":
    index = make_index(Path(sys.argv[1]))
    INDEX.write_text('{"commit": "%s", "boards": [\n%s\n]}\n' % (index["commit"], ",\n".join(json.dumps(r, separators=(",", ":"), ensure_ascii=False) for r in index["boards"])), encoding="utf-8")
    print(f"{INDEX}: {len(index['boards'])} boards")
