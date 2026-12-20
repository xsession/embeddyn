"""LVGL screens for the displays on a board: what the UI designer edits, what LVGL draws, what the board runs.

A screen lives in a folder of its own (the Lab makes it in the project's ``ui/<board>_<part>``)::

    embeddyn-display.json   the display: size, controller, touch, the board and part it sits on, and their wiring
    screen.astro-ui.json    the screen's design: the UI designer opens it (made at the first opening)
    ui.c, ui.h              build_ui(parent) in LVGL 9 calls, with a ui_<name> handle for each widget: the designer
                            writes them from the design at every save
    *.c                     your own code (events, data): built with ui.c; ui_ready() in it runs once the screen exists
    build/                  made here: lv_conf.h, the host renderer, the firmware and its pictures (the designer skips it)

``render`` draws ui.c with LVGL itself on this computer, at the panel's own size: the very pixels the display gets.
``firmware`` builds ui.c with LVGL and a small driver (c/firmware.c) for the board's microcontroller, panel and touch
controller; the Lab runs it in Renode on the board's display. LVGL is not part of embeddyn: ``$EMBEDDYN_LVGL`` (or
``$LVGL_HOME``), else ``<data dir>/lvgl``, names a checkout of it (9.x; the 9.0 pre-releases with the 8.x names work
through c/lv_compat.h). Compiled LVGL is kept, per settings, under ``<data dir>/cache/lvgl``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent / "c"
PROFILE = "embeddyn-display.json"
UI = Path("ui.c")
HEADER = Path("ui.h")
DESIGN = "screen.astro-ui.json"
JOBS = 5

# the displays LVGL can draw on, with their size when the part has no width/height option; mono: one bit a pixel
SIZES: dict[str, tuple[int, int, bool]] = {
    "tft_ili9341": (240, 320, False), "tft_st7789": (240, 240, False), "tft_ili9225": (176, 220, False),
    "oled_ssd1351": (128, 128, False), "oled_ssd1331": (96, 64, False), "tft_ra8875": (800, 480, False),
    "oled": (128, 64, True), "oled_ssd1305": (128, 32, True), "oled_sh1106": (128, 64, True), "oled_sh1107": (128, 128, True),
    "oled_ssd1327": (128, 128, True), "oled_ssd1322": (256, 64, True), "oled_ssd1325": (128, 64, True),
    "oled_ssd1362": (256, 64, True), "oled_sh1122": (256, 64, True), "lcd_nokia": (84, 48, True),
    "lcd_st7565": (128, 64, True), "lcd_st7567": (128, 64, True), "lcd_uc1609": (192, 64, True),
    "lcd_st75256": (256, 128, True), "lcd_st7305": (168, 384, True), "lcd_st7302": (250, 122, True),
    "lcd_ks0108": (128, 64, True), "lcd_sharp_memory": (128, 128, True),
}
# what firmware.c drives: controller -> (panel define, bus)
PANELS = {"tft_ili9341": ("PANEL_ILI9341", "spi"), "tft_st7789": ("PANEL_ST7789", "spi"),
          "oled": ("PANEL_SSD1306", "i2c"), "oled_sh1106": ("PANEL_SH1106", "i2c")}
TOUCH_READ = {"touch_ft6206", "touch_cst816s", "touch_cst816d"}          # finger count and point at 0x02-0x06
TOUCH_ADDRESS = {"touch_ft6206": 0x38, "touch_cst816s": 0x15, "touch_cst816d": 0x15}
FAMILIES = (re.compile(r"^STM32F4", re.I),)


class LvglError(RuntimeError):
    """Something the screen cannot be made without: said so that the Lab can show it."""


# --- where things are --------------------------------------------------------------------------------------------------

def data_dir() -> Path:
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir


def home() -> Path | None:
    """The LVGL checkout: lvgl.h and src/ in it."""
    for name in ("EMBEDDYN_LVGL", "LVGL_HOME"):
        if os.environ.get(name):
            path = Path(os.environ[name]).expanduser()
            return path if (path / "lvgl.h").is_file() and (path / "src").is_dir() else None
    path = data_dir() / "lvgl"
    return path if (path / "lvgl.h").is_file() else None


def version(path: Path | None = None) -> str:
    path = path or home()
    if path is None:
        return ""
    numbers = {}
    for header in (path / "lv_version.h", path / "src" / "lv_version.h", path / "lvgl.h"):
        if header.is_file():
            for name, value in re.findall(r"#define\s+LVGL_VERSION_(MAJOR|MINOR|PATCH)\s+(\d+)", header.read_text(errors="replace")):
                numbers.setdefault(name, value)
    return ".".join(numbers.get(k, "0") for k in ("MAJOR", "MINOR", "PATCH")) if numbers else ""


def compilers() -> dict[str, str]:
    """The C compilers found: host (cc/gcc) and arm (arm-none-eabi-gcc)."""
    return {"host": os.environ.get("CC") or shutil.which("cc") or shutil.which("gcc") or "",
            "arm": os.environ.get("ARM_GCC") or shutil.which("arm-none-eabi-gcc") or ""}


def status() -> dict[str, Any]:
    path, cc = home(), compilers()
    missing = [] if path else ["LVGL (set EMBEDDYN_LVGL to a checkout of it)"]
    missing += [] if cc["host"] else ["a C compiler (cc)"]
    return {"lvgl": str(path) if path else "", "version": version(path), "compilers": cc, "missing": missing,
            "firmware": bool(cc["arm"]), "panels": sorted(PANELS), "touch": sorted(TOUCH_READ)}


# --- the screen's folder ----------------------------------------------------------------------------------------------

def profile(folder: Path) -> dict[str, Any]:
    path = Path(folder) / PROFILE
    if not path.is_file():
        raise LvglError(f"{folder}: no {PROFILE}; make the screen from a display on a board")
    return json.loads(path.read_text(encoding="utf-8"))


def starter(width: int, height: int, mono: bool, title: str) -> str:
    """A first screen to start from: a title, a button with a counter and a slider, placed for the panel's size."""
    small = height <= 64 or width <= 96
    margin = 4 if small else 10
    button_h = max(16, min(48, height // 6))
    button_w = max(40, min(200, width - 2 * margin))
    lines = [
        '#include "ui.h"',
        "",
        f"/* The screen of {_ascii(title).replace('*/', '')}: {width} x {height} pixels{', one colour' if mono else ''}. Made by embeddyn; edit it in the",
        " * UI designer (the Lab's UI workspace) or here. build_ui() gets the screen to fill. */",
        "void build_ui(lv_obj_t * parent) {",
        "    lv_obj_t * title = lv_label_create(parent);",
        f'    lv_label_set_text(title, "{_ascii(title)[:24]}");',
        f"    lv_obj_set_pos(title, {margin}, {margin});",
    ]
    if not small:
        top = margin + 30
        lines += [
            "    lv_obj_t * start = lv_button_create(parent);",
            f"    lv_obj_set_pos(start, {(width - button_w) // 2}, {top});",
            f"    lv_obj_set_size(start, {button_w}, {button_h});",
            "    lv_obj_t * start_label = lv_label_create(start);",
            '    lv_label_set_text(start_label, "Start");',
            "    lv_obj_center(start_label);",
            "    lv_obj_t * level = lv_slider_create(parent);",
            f"    lv_obj_set_pos(level, {(width - button_w) // 2 + 10}, {top + button_h + 30});",
            f"    lv_obj_set_size(level, {button_w - 20}, 12);",
            "    lv_slider_set_value(level, 40, LV_ANIM_OFF);",
        ]
    else:
        lines += [
            "    lv_obj_t * level = lv_bar_create(parent);",
            f"    lv_obj_set_pos(level, {margin}, {height // 2});",
            f"    lv_obj_set_size(level, {width - 2 * margin}, 10);",
            "    lv_bar_set_value(level, 40, LV_ANIM_OFF);",
        ]
    return "\n".join(lines + ["}", ""])


def _ascii(text: str) -> str:
    """Text the built-in fonts can draw (they hold ASCII): "240 × 320" -> "240 x 320"."""
    text = text.replace("×", "x").replace("–", "-").replace("—", "-").replace("°", " deg")
    return re.sub(r'[^ -~]|["\\\\]', "", text).strip()


HEADER_TEXT = """#pragma once
#include "lvgl.h"

/* The screen: embeddyn's renderer and firmware call it once, with the active screen. */
void build_ui(lv_obj_t * parent);
"""


def create(folder: Path, setup: dict[str, Any], keep: bool = True) -> dict[str, Any]:
    """Make (or refresh) a screen's folder for a display. An existing ui.c stays as it is."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / PROFILE).write_text(json.dumps(setup, indent=2) + "\n", encoding="utf-8")
    if not (keep and (folder / UI).is_file()):
        (folder / UI).write_text(starter(setup["width"], setup["height"], setup.get("mono", False),
                                         setup.get("title") or "Screen"), encoding="utf-8")
    if not (folder / HEADER).is_file():
        (folder / HEADER).write_text(HEADER_TEXT, encoding="utf-8")
    gitignore = folder / ".gitignore"
    if not gitignore.is_file():
        gitignore.write_text("build/\n", encoding="utf-8")
    return setup


# --- from a board's wiring -------------------------------------------------------------------------------------------

def _int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value), 0)
    except (TypeError, ValueError):
        return default


def _size(kind: str, options: dict[str, Any]) -> tuple[int, int, bool]:
    from embeddyn.mechatronics.boardkit.kinds import KINDS
    width, height, mono = SIZES.get(kind, (0, 0, False))
    known = KINDS.get(kind)
    defaults = {o.name: o.default for o in known.options} if known else {}
    width = _int(options.get("width", defaults.get("width", width)), width)
    height = _int(options.get("height", defaults.get("height", height)), height)
    return width, height, mono


def displays_on(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """The parts of a board description LVGL can draw on: [{part, label, kind, width, height}]."""
    out = []
    for part in raw.get("parts") or []:
        try:
            setup = setup_of(raw, str(part.get("id") or ""))
        except LvglError:
            continue
        out.append({"part": setup["part"], "label": setup["title"], "kind": setup["controller"],
                    "width": setup["width"], "height": setup["height"], "firmware": setup["firmware"]})
    return out


_PLACE_KEYS = {"id", "kind", "pin", "pins", "at", "size", "turn", "label", "emulate", "placed", "options"}


def _options(part: dict[str, Any]) -> dict[str, Any]:
    """A board part's options: plain keys of the part, as the board editor writes them (kinds.Part.opt reads them so)."""
    return {**dict(part.get("options") or {}), **{str(k): v for k, v in part.items() if k not in _PLACE_KEYS}}


def setup_of(raw: dict[str, Any], part_id: str) -> dict[str, Any]:
    """What the screen of a display part needs: its size and controller, and the wiring that drives it."""
    from embeddyn.mechatronics.boardkit import displays
    part = next((p for p in raw.get("parts") or [] if str(p.get("id")) == part_id), None)
    if part is None:
        raise LvglError(f"the board has no part {part_id!r}")
    kind = str(part.get("kind") or "")
    pins = {str(k): str(v) for k, v in (part.get("pins") or {}).items() if v not in (None, "")}
    options = _options(part)
    touch: dict[str, Any] | None = None
    light: dict[str, Any] | None = None
    title = str(part.get("label") or part_id)
    if kind.startswith(displays.PREFIX):
        path = displays.path_of(kind[len(displays.PREFIX):])
        if path is None:
            raise LvglError(f"{part_id}: no display module {kind[len(displays.PREFIX):]!r}")
        doc = displays.read(path)
        controller, screen_options = doc["controller"]["kind"], dict(doc["controller"].get("options") or {})
        roles: dict[str, dict[str, str]] = {}
        for signal in displays.signals(doc):
            for sub, role in signal.targets:
                if signal.name in pins:
                    roles.setdefault(sub, {})[role] = pins[signal.name]
        screen_pins = roles.get(displays.SCREEN, {})
        for sub in doc["peripherals"]:
            sub_pins, sub_options = roles.get(sub["id"], {}), dict(sub.get("options") or {})
            if sub["kind"].startswith("touch_") and touch is None:
                touch = {"kind": sub["kind"], "pins": sub_pins, "options": sub_options}
            elif sub["kind"] == "led" and light is None and sub_pins.get("pin"):
                light = {"pin": sub_pins["pin"], "active_low": bool(sub_options.get("active_low"))}
        title = doc.get("name") or title
    else:
        controller, screen_options, screen_pins = kind, options, pins
        for other in raw.get("parts") or []:
            if str(other.get("kind") or "").startswith("touch_"):
                screen = str(_options(other).get("screen") or "")
                if screen in ("", part_id):
                    touch = {"kind": other["kind"], "pins": {str(k): str(v) for k, v in (other.get("pins") or {}).items()},
                             "options": _options(other)}
                    break
    if controller not in SIZES:
        raise LvglError(f"{part_id}: LVGL cannot draw on a {controller}")
    width, height, mono = _size(controller, screen_options)
    if not width or not height:
        raise LvglError(f"{part_id}: how many pixels has the {controller}?")
    if touch:
        t_options = touch["options"]
        touch = {"kind": touch["kind"], "bus": touch["pins"].get("bus", ""), "int": touch["pins"].get("int", ""),
                 "rst": touch["pins"].get("rst", ""),
                 "address": _int(t_options.get("address"), TOUCH_ADDRESS.get(touch["kind"], 0)),
                 "columns": _int(t_options.get("width"), width), "rows": _int(t_options.get("height"), height),
                 "swap_xy": bool(t_options.get("swap_xy")), "invert_x": bool(t_options.get("invert_x")),
                 "invert_y": bool(t_options.get("invert_y"))}
    setup = {"title": title, "board": str(raw.get("id") or ""), "part": part_id, "mcu": str(raw.get("mcu") or ""),
             "platform": str(raw.get("platform") or ""), "controller": controller, "width": width, "height": height,
             "mono": mono, "bus": screen_pins.get("bus", ""), "address": _int(screen_options.get("address") or "0x3C", 0x3C),
             "cs": screen_pins.get("cs", ""), "dc": screen_pins.get("dc", ""), "rst": screen_pins.get("rst", ""),
             "light": light, "touch": touch}
    setup["firmware"] = firmware_problems(setup)
    return setup


def firmware_problems(setup: dict[str, Any]) -> list[str]:
    """Why the firmware cannot be built for this display yet (empty: it can)."""
    problems = []
    if not any(f.match(setup.get("mcu") or "") for f in FAMILIES):
        problems.append(f"the firmware drivers cover the STM32F4 for now, not {setup.get('mcu') or 'this chip'}")
    panel = PANELS.get(setup["controller"])
    if panel is None:
        problems.append(f"no firmware driver for the {setup['controller']} yet (there are: {', '.join(sorted(PANELS))})")
    elif not setup.get("bus", "").lower().startswith(panel[1]):
        problems.append(f"the {setup['controller']} driver talks {panel[1].upper()}; this one is on {setup.get('bus') or 'no bus'}")
    elif panel[1] == "spi" and not setup.get("dc"):
        problems.append("the panel's D/C pin is not wired")
    touch = setup.get("touch")
    if touch and touch["kind"] not in TOUCH_READ:
        problems.append(f"no firmware driver for the {touch['kind']} touch panel yet; the screen runs without touch")
    return problems


# --- building -------------------------------------------------------------------------------------------------------

def _fonts(source: str) -> tuple[list[int], int]:
    used = sorted({int(n) for n in re.findall(r"lv_font_montserrat_(\d+)", source) if 8 <= int(n) <= 48 and int(n) % 2 == 0})
    return used, 0


def lv_conf(setup: dict[str, Any], source: str) -> str:
    used, _ = _fonts(source)
    small = setup["height"] <= 64 or setup["width"] <= 96
    default = 10 if small else 14
    sizes = sorted(set(used) | {default})
    fonts = "\n".join(f"#define LV_FONT_MONTSERRAT_{n} {1 if n in sizes else 0}" for n in range(8, 50, 2))
    memory = 24 if setup["width"] * setup["height"] <= 128 * 128 else 48
    text = (HERE / "lv_conf.h.in").read_text(encoding="utf-8")
    for key, value in {"MEM_KB": memory, "DPI": 100 if small else 130, "DARK": 1 if setup.get("mono") else 0, "MONO": 1 if setup.get("mono") else 0,
                       "FONTS": fonts, "DEFAULT_FONT": default}.items():
        text = text.replace(f"@{key}@", str(value))
    return text


def _sources(lvgl: Path) -> list[Path]:
    return sorted(p for p in (lvgl / "src").rglob("*.c") if "/test" not in p.as_posix())


# mistakes of some LVGL versions, put right in a copy of the file before it is compiled: path suffix -> (old, new)
FIXES = {
    # 9.0 pre-releases: the mono theme takes memory for its styles only, then clears the whole theme (heap overrun)
    "themes/mono/lv_theme_mono.c": ("lv_malloc(sizeof(my_theme_styles_t))", "lv_malloc(sizeof(my_theme_t))"),
}


def _compile(cc: str, flags: list[str], source: Path, out: Path) -> str:
    out.parent.mkdir(parents=True, exist_ok=True)
    for suffix, (old, new) in FIXES.items():
        if source.as_posix().endswith(suffix):
            text = source.read_text(encoding="utf-8", errors="replace")
            if old in text:
                fixed = out.with_suffix(".c")
                fixed.write_text(f'#line 1 "{source.as_posix()}"\n' + text.replace(old, new), encoding="utf-8")
                flags = [*flags, f"-I{source.parent}"]
                source = fixed
    done = subprocess.run([cc, *flags, "-c", str(source), "-o", str(out)], capture_output=True, text=True)
    return "" if done.returncode == 0 else f"{source.name}: {done.stderr.strip()[-1500:]}"


def library(target: str, conf_dir: Path, conf_text: str, flags: list[str], cc: str) -> Path:
    """LVGL compiled with these settings: an archive, kept for the next time the same settings come."""
    lvgl = home()
    if lvgl is None:
        raise LvglError("LVGL was not found: set EMBEDDYN_LVGL to a checkout of LVGL 9")
    key = hashlib.sha256("\0".join([str(lvgl.resolve()), version(lvgl), conf_text, cc, repr(sorted(FIXES.items())),
                                     *flags]).encode()).hexdigest()[:16]
    where = data_dir() / "cache" / "lvgl" / f"{target}-{key}"
    archive = where / "liblvgl.a"
    if archive.is_file():
        return archive
    objects = where / "obj"
    sources = _sources(lvgl)
    all_flags = [*flags, f"-I{conf_dir}", f"-I{lvgl}", f"-I{lvgl.parent}", "-DLV_CONF_INCLUDE_SIMPLE"]
    outs = [objects / f"{k:04d}_{s.stem}.o" for k, s in enumerate(sources)]
    with ThreadPoolExecutor(JOBS) as pool:
        errors = [e for e in pool.map(lambda pair: _compile(cc, all_flags, *pair), zip(sources, outs)) if e]
    if errors:
        raise LvglError("LVGL did not compile: " + errors[0])
    tool = re.sub(r"gcc$", "ar", cc) if cc.endswith("gcc") and shutil.which(re.sub(r"gcc$", "ar", cc)) else "ar"
    temporary = where / "liblvgl.a.part"
    subprocess.run([tool, "rcs", str(temporary), *map(str, outs)], check=True, capture_output=True)
    os.replace(temporary, archive)
    shutil.rmtree(objects, ignore_errors=True)        # the archive holds them: fewer files on the disk
    return archive


def _prepare(folder: Path) -> tuple[dict[str, Any], str, Path, str]:
    setup = profile(folder)
    source_path = folder / UI
    if not source_path.is_file():
        raise LvglError(f"{folder}: no {UI}")
    source = source_path.read_text(encoding="utf-8")
    build = folder / "build"
    build.mkdir(parents=True, exist_ok=True)
    conf = lv_conf(setup, source)
    (build / "lv_conf.h").write_text(conf, encoding="utf-8")
    shutil.copyfile(HERE / "lv_compat.h", build / "lv_compat.h")
    return setup, source, build, conf


def _own_sources(folder: Path) -> list[Path]:
    """The folder's own C files besides ui.c: the firmware's code around the screen."""
    return sorted(p for p in folder.glob("*.c") if p.name != "ui.c")


def _errors(text: str, folder: Path) -> str:
    """Compiler messages, with the folder's paths made short."""
    return text.replace(str(folder) + "/", "").strip()[-3000:]


def render(folder: Path, ms: int = 600, touches: list[tuple[int, int, int, int]] | None = None) -> dict[str, Any]:
    """Draw ui.c with LVGL at the panel's size: {png (bytes), width, height, path}."""
    folder = Path(folder)
    setup, _source, build, conf = _prepare(folder)
    cc = compilers()["host"]
    if not cc:
        raise LvglError("no C compiler (cc) to draw the screen with")
    flags = ["-O1", "-g0", "-w", "-fPIC"]
    archive = library("host", build, conf, flags, cc)
    lvgl = home()
    assert lvgl is not None
    program = build / "sim"
    command = [cc, "-O1", "-Wall", f"-I{build}", f"-I{folder}", f"-I{lvgl}", f"-I{lvgl.parent}", "-DLV_CONF_INCLUDE_SIMPLE",
               "-include", "lv_compat.h", "-o", str(program), str(HERE / "sim.c"), str(folder / UI), *map(str, _own_sources(folder)), str(archive), "-lm"]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise LvglError("ui.c did not compile:\n" + _errors(done.stderr, folder))
    raw = build / "screen.rgb"
    events = [f"{x},{y}@{a}-{b}" for x, y, a, b in touches or []]
    ran = subprocess.run([str(program), str(raw), str(setup["width"]), str(setup["height"]), str(ms),
                          "1" if setup.get("mono") else "0", *events], capture_output=True, text=True, timeout=60)
    if ran.returncode != 0:
        raise LvglError(f"the screen stopped: {(ran.stderr or ran.stdout).strip()[-800:] or ran.returncode}")
    png = to_png(raw.read_bytes(), setup["width"], setup["height"])
    (build / "screen.png").write_bytes(png)
    raw.unlink()
    return {"png": png, "width": setup["width"], "height": setup["height"], "path": str(build / "screen.png")}


def to_png(rgb: bytes, width: int, height: int) -> bytes:
    rows = b"".join(b"\0" + rgb[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


# --- firmware ---------------------------------------------------------------------------------------------------------

def _layout(setup: dict[str, Any]) -> dict[str, Any]:
    """From the board's Renode platform: bus addresses and memory."""
    from embeddyn.mechatronics.boardkit import chips
    root = chips.platforms_root()
    if root is None:
        raise LvglError("Renode not found (set RENODE_BIN): its platform files give the chip's addresses")
    platform = setup.get("platform") or ""
    if not platform:
        found = chips.find(setup.get("mcu") or "")
        if not found:
            raise LvglError(f"Renode has no chip called {setup.get('mcu')!r}")
        platform = found[0]
    path = chips._path(platform.removesuffix(".repl").removeprefix("platforms/"), root)
    entries = chips.entries(path, root)
    text = chips._text(path, root, set())
    memory = _memory(text)
    flash = next((v for k, v in memory.items() if k.startswith("flash")), None)
    ram = next((v for k, v in memory.items() if k in ("sram", "sram1", "ram")), None)
    if not flash or not ram:
        raise LvglError(f"{platform}: no flash or RAM in its platform file")
    cpu = next(iter(re.findall(r'cpuType:\s*"([^"]+)"', text)), "cortex-m4")
    bases = {name: int(where.split()[1], 16) for name, (_, where) in entries.items()
             if re.match(r"^(spi|i2c)\d+$", name) and where.startswith("sysbus 0x")}
    return {"platform": platform, "flash": flash, "ram": ram, "cpu": cpu.removesuffix("f"), "bases": bases}


def _memory(text: str) -> dict[str, tuple[int, int]]:
    """name -> (start, size) of the memories in a platform text; a later block of the same name (``sram:`` then
    ``size: 0x20000``, as a chip's file shrinks its family's memory) changes what an earlier one said."""
    starts: dict[str, int] = {}
    sizes: dict[str, int] = {}
    current = ""
    for line in text.splitlines():
        head = re.match(r"^(\w+):\s*(.*)$", line)
        if head:
            current = head[1]
            where = re.match(r"Memory\.\w+\s*@\s*sysbus\s+(0x[0-9a-fA-F]+)", head[2])
            if where:
                starts[current] = int(where[1], 16)
            elif head[2].strip() and not head[2].strip().startswith("//"):
                current = "" if current not in starts else current
            continue
        size = re.match(r"^\s+size:\s*(0x[0-9a-fA-F]+|\d+)", line)
        if size and current:
            sizes[current] = int(size[1], 0)
    return {name: (start, sizes[name]) for name, start in starts.items() if name in sizes}


def _pin(text: str) -> str:
    """PA4 -> 0x04 (port << 4 | pin); empty -> NO_PIN."""
    m = re.match(r"^P([A-K])(\d{1,2})$", (text or "").strip().upper())
    if not text:
        return "NO_PIN"
    if not m or int(m[2]) > 15:
        raise LvglError(f"pin {text!r}: the firmware takes STM32 pins such as PA4")
    return f"0x{(ord(m[1]) - ord('A')) << 4 | int(m[2]):02X}"


def board_header(setup: dict[str, Any], layout: dict[str, Any]) -> str:
    panel, bus_kind = PANELS[setup["controller"]]
    bus = setup["bus"].lower()
    base = layout["bases"].get(bus)
    if base is None:
        raise LvglError(f"the chip has no {bus}")
    lines = [
        "/* The display's wiring, made by embeddyn from the board description: rebuilt at every build. */",
        "#pragma once",
        "#define NO_PIN (-1)",
        f"#define {panel} 1",
        f"#define PANEL_WIDTH {setup['width']}",
        f"#define PANEL_HEIGHT {setup['height']}",
        f"#define PANEL_{bus_kind.upper()} 0x{base:08X}u   /* {bus} */",
        f"#define PANEL_CS {_pin(setup.get('cs', ''))}",
        f"#define PANEL_DC {_pin(setup.get('dc', ''))}",
        f"#define PANEL_RST {_pin(setup.get('rst', ''))}",
        f"#define PANEL_ADDRESS 0x{setup.get('address', 0x3C):02X}",
        f"#define PANEL_MADCTL 0x{0x48 if setup['controller'] == 'tft_ili9341' else 0x00:02X}",
        "#define PANEL_ROW_OFFSET 0",
        f"#define PANEL_COLUMN_OFFSET {2 if setup['controller'] == 'oled_sh1106' else 0}",
        f"#define DRAW_LINES {setup['height'] if setup.get('mono') else max(4, min(40, 19200 // (2 * setup['width'])))}",
        "#define CPU_HZ 16000000u   /* the STM32F4 from reset (HSI): the SysTick's clock, in Renode as on the chip */",
    ]
    light = setup.get("light")
    if light:
        lines += [f"#define LIGHT_PIN {_pin(light['pin'])}", f"#define LIGHT_ACTIVE_LOW {1 if light.get('active_low') else 0}"]
    touch = setup.get("touch")
    if touch and touch["kind"] in TOUCH_READ and touch.get("bus"):
        tbase = layout["bases"].get(touch["bus"].lower())
        if tbase is None:
            raise LvglError(f"the chip has no {touch['bus']}")
        lines += [f"#define TOUCH_I2C 0x{tbase:08X}u   /* {touch['bus']}, {touch['kind']} */",
                  f"#define TOUCH_ADDRESS 0x{touch['address']:02X}",
                  f"#define TOUCH_RST {_pin(touch.get('rst', ''))}",
                  f"#define TOUCH_COLUMNS {touch['columns']}", f"#define TOUCH_ROWS {touch['rows']}",
                  f"#define TOUCH_SWAP_XY {int(touch['swap_xy'])}", f"#define TOUCH_INVERT_X {int(touch['invert_x'])}",
                  f"#define TOUCH_INVERT_Y {int(touch['invert_y'])}"]
    return "\n".join(lines) + "\n"


def _has_libc(cc: str, flags: list[str]) -> bool:
    probe = subprocess.run([cc, *flags, "-E", "-x", "c", "-"], input="#include <string.h>\n", capture_output=True, text=True)
    return probe.returncode == 0


def firmware(folder: Path) -> dict[str, Any]:
    """Build the board's firmware for this screen: {elf, size, notes}."""
    folder = Path(folder)
    setup, _source, build, conf = _prepare(folder)
    problems = [p for p in firmware_problems(setup) if "without touch" not in p]
    if problems:
        raise LvglError("; ".join(problems))
    cc = compilers()["arm"]
    if not cc:
        raise LvglError("no arm-none-eabi-gcc to build the firmware with")
    layout = _layout(setup)
    (build / "board.h").write_text(board_header(setup, layout), encoding="utf-8")
    flags = [f"-mcpu={layout['cpu']}", "-mthumb", "-mfloat-abi=soft", "-Os", "-g", "-ffreestanding", "-ffunction-sections",
             "-fdata-sections", "-w"]
    # some distribution packages of arm-none-eabi-gcc lack as/ld where gcc looks: give them with -B
    toolbin = build / "toolbin"
    toolbin.mkdir(exist_ok=True)
    for tool in ("as", "ld"):
        found = shutil.which(re.sub(r"gcc$", tool, cc)) if cc.endswith("gcc") else None
        if found and not (toolbin / tool).exists():
            os.symlink(found, toolbin / tool)
    flags = [f"-B{toolbin}/", *flags]
    if not _has_libc(cc, flags):                    # a compiler without a C library: the few declarations LVGL needs
        flags.append(f"-isystem{HERE / 'libc'}")
    archive = library(f"arm-{layout['cpu']}", build, conf, flags, cc)
    lvgl = home()
    assert lvgl is not None
    (flash_at, flash_size), (ram_at, ram_size) = layout["flash"], layout["ram"]
    (build / "firmware.ld").write_text(
        f"MEMORY\n{{\n    FLASH (rx) : ORIGIN = 0x{flash_at:08X}, LENGTH = {flash_size}\n"
        f"    RAM (rwx) : ORIGIN = 0x{ram_at:08X}, LENGTH = {ram_size}\n}}\n"
        + (HERE / "sections.ld").read_text(encoding="utf-8"), encoding="utf-8")
    elf = build / "firmware.elf"
    command = [cc, *(f for f in flags if f != "-w"), "-Wall", f"-I{build}", f"-I{folder}", f"-I{lvgl}", f"-I{lvgl.parent}",
               "-DLV_CONF_INCLUDE_SIMPLE", "-include", "lv_compat.h", "-nostdlib", "-nostartfiles", "-Wl,--gc-sections", "-Wl,--entry=Reset_Handler",
               "-T", str(build / "firmware.ld"), "-o", str(elf), str(HERE / "firmware.c"), str(folder / UI),
               *map(str, _own_sources(folder)), str(archive), "-lgcc"]
    done = subprocess.run(command, capture_output=True, text=True)
    if done.returncode != 0:
        raise LvglError("the firmware did not build:\n" + _errors(done.stderr, folder))
    counted = subprocess.run([re.sub(r"gcc$", "size", cc), str(elf)], capture_output=True, text=True).stdout.split()
    size = dict(zip(("text", "data", "bss"), map(int, counted[6:9]))) if len(counted) >= 9 and counted[6].isdigit() else {}
    notes = [p for p in firmware_problems(setup) if "without touch" in p]
    return {"elf": str(elf), "size": size, "notes": notes, "platform": layout["platform"]}
