"""The LEDs workspace of the Lab (static/leds.js): its saved presets and playlists, and the firmware a show becomes.

The effects themselves run in the browser (static/ledfx.js), where the preview is. The server keeps what outlives a
page: presets (a named show: power, brightness, current limit, segments with effect, palette, speed, intensity and
colours) and playlists (presets one after another, each for some seconds), in ``leds/leds.json`` of the Lab's data
folder (``EMBEDDYN_LOCAL_DATA_DIR``). And it writes the frames the browser rendered as firmware: an Arduino sketch
(Adafruit NeoPixel for WS2812 chains, FastLED for APA102 / SK9822 ones, which have a clock line) or a plain C header,
so the emulated board, or a real one, plays the show the preview showed.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from pathlib import Path
from typing import Any

MAX_FRAMES = 1200                 # one minute at 20 fps
MAX_BYTES = 256 * 1024            # of frame data in one export
NAME = re.compile(r"[^A-Za-z0-9_]+")
LIBRARIES = ("neopixel", "fastled", "header")
CLOCKED = ("APA102", "SK9822")    # chains with a clock line (arduino_parts.CHAIN_FRAMES)


def folder() -> Path:
    """Where presets live: $EMBEDDYN_LEDS_DIR, else leds/ in the Lab's data folder."""
    configured = os.environ.get("EMBEDDYN_LEDS_DIR")
    if configured:
        return Path(configured).expanduser()
    from embeddyn.local.config import LocalConfig
    return LocalConfig.from_env().data_dir / "leds"


def _file() -> Path:
    return folder() / "leds.json"


def load() -> dict[str, Any]:
    """The saved presets and playlists ({presets: [], playlists: [], folder})."""
    path = _file()
    doc: dict[str, Any] = {}
    if path.is_file():
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            doc = {}
    return {"presets": list(doc.get("presets") or []), "playlists": list(doc.get("playlists") or []), "folder": str(folder())}


def _name(value: Any, what: str) -> str:
    name = str(value or "").strip()
    if not name or len(name) > 80:
        raise ValueError(f"a {what} needs a name of 1 to 80 characters")
    return name


def check(doc: dict[str, Any]) -> dict[str, Any]:
    """Presets and playlists as they are saved: named, unique names, playlists naming presets that exist."""
    presets, playlists = doc.get("presets") or [], doc.get("playlists") or []
    if not isinstance(presets, list) or not isinstance(playlists, list):
        raise ValueError("presets and playlists are lists")
    clean_presets, seen = [], set()
    for preset in presets:
        name = _name(preset.get("name"), "preset")
        if name in seen:
            raise ValueError(f"two presets are called {name!r}")
        seen.add(name)
        show = preset.get("show")
        if not isinstance(show, dict) or not isinstance(show.get("segments"), list) or not show["segments"]:
            raise ValueError(f"preset {name!r} has no segments")
        clean_presets.append({"name": name, "show": show})
    clean_lists, lists_seen = [], set()
    for playlist in playlists:
        name = _name(playlist.get("name"), "playlist")
        if name in lists_seen:
            raise ValueError(f"two playlists are called {name!r}")
        lists_seen.add(name)
        items = []
        for item in playlist.get("items") or []:
            if item.get("preset") not in seen:
                raise ValueError(f"playlist {name!r} plays {item.get('preset')!r}, which is not a preset")
            seconds = float(item.get("seconds", 0))
            if not 0 < seconds <= 3600:
                raise ValueError(f"playlist {name!r}: {item['preset']!r} plays for 0 to 3600 seconds")
            items.append({"preset": item["preset"], "seconds": seconds})
        clean_lists.append({"name": name, "items": items, "repeat": bool(playlist.get("repeat", True))})
    return {"presets": clean_presets, "playlists": clean_lists}


_SAVING = threading.Lock()


def save(doc: dict[str, Any]) -> dict[str, Any]:
    """Saves all presets and playlists at once (what the workspace holds replaces the file)."""
    clean = check(doc)
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    # One temporary file per save, and one save at a time: the workspace sends a save per click, so two can
    # overlap, and a shared "leds.tmp" was renamed away by the first before the second could rename it.
    with _SAVING:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".leds-",
                                         suffix=".tmp", delete=False) as temp:
            temp.write(json.dumps(clean, indent=1) + "\n")
        os.replace(temp.name, path)
    return {**clean, "folder": str(folder())}


# -- export -------------------------------------------------------------------------------------------------------------
def _frames(body: dict[str, Any]) -> tuple[list[bytes], int]:
    leds = int(body.get("leds", 0))
    if not 1 <= leds <= 4096:
        raise ValueError("a chain has 1 to 4096 LEDs")
    frames = [bytes.fromhex(str(f)) for f in body.get("frames") or []]
    if not frames:
        raise ValueError("no frames to export")
    if len(frames) > MAX_FRAMES or len(frames) * leds * 3 > MAX_BYTES:
        raise ValueError(f"too long to export: {len(frames)} frames of {leds} LEDs is more than "
                         f"{MAX_FRAMES} frames or {MAX_BYTES // 1024} KiB; shorten it or lower the frame rate")
    for n, frame in enumerate(frames):
        if len(frame) != leds * 3:
            raise ValueError(f"frame {n} has {len(frame)} bytes, not {leds * 3} (3 per LED)")
    return frames, leds


def _table(frames: list[bytes], qualifier: str) -> str:
    rows = []
    for n, frame in enumerate(frames):
        values = ", ".join(f"0x{b:02x}" for b in frame)
        rows.append(f"  {{ {values} }},  // {n}")
    return f"static const uint8_t FRAMES[FRAME_COUNT][LED_COUNT * 3]{qualifier} = {{\n" + "\n".join(rows) + "\n};\n"


def export(body: dict[str, Any]) -> dict[str, str]:
    """Frames (hex, R G B per LED in chain order, brightness and current limit applied) as firmware.

    body: frames, leds, fps, name, library (neopixel | fastled | header), chip (WS2812, APA102, SK9822), pin,
    clock_pin, note. Returns {file, text}."""
    frames, leds = _frames(body)
    fps = max(1.0, min(120.0, float(body.get("fps", 30))))
    library = str(body.get("library") or "neopixel")
    if library not in LIBRARIES:
        raise ValueError(f"library is one of {', '.join(LIBRARIES)}")
    chip = str(body.get("chip") or "WS2812").upper()
    stem = NAME.sub("_", str(body.get("name") or "led_show")).strip("_").lower() or "led_show"
    pin, clock = int(body.get("pin", 6)), int(body.get("clock_pin", 7))
    note = str(body.get("note") or "").replace("*/", "* /").replace("\n", " ")
    head = (f"// {stem}: {len(frames)} frames of {leds} LEDs at {fps:g} frames per second, made in the embeddyn Lab "
            f"(LEDs workspace).\n" + (f"// {note}\n" if note else "")
            + "// Colours are R, G, B per LED in chain order, brightness and current limit already applied.\n")
    defines = (f"#define LED_COUNT {leds}\n#define FRAME_COUNT {len(frames)}\n"
               f"#define FRAME_MS {max(1, round(1000 / fps))}\n")
    if library == "header":
        guard = stem.upper() + "_H"
        text = (head + f"#ifndef {guard}\n#define {guard}\n#include <stdint.h>\n\n" + defines + "\n"
                + _table(frames, "") + f"\n#endif  // {guard}\n")
        return {"file": f"{stem}.h", "text": text}
    loop = ("void loop() {\n  static uint16_t frame = 0;\n  const uint8_t *c = FRAMES[frame];\n"
            "  for (uint16_t i = 0; i < LED_COUNT; i++, c += 3) {\n{put}  }\n{show}"
            "  frame = (frame + 1) % FRAME_COUNT;\n  delay(FRAME_MS);\n}\n")
    if library == "neopixel":
        if chip in CLOCKED:
            setup = (f"#include <Adafruit_DotStar.h>\n\n#define DATA_PIN {pin}\n#define CLOCK_PIN {clock}\n" + defines + "\n"
                     + _table(frames, " PROGMEM")
                     + "\nAdafruit_DotStar chain(LED_COUNT, DATA_PIN, CLOCK_PIN, DOTSTAR_BGR);\n\n"
                       "void setup() {\n  chain.begin();\n  chain.show();\n}\n\n")
        else:
            setup = (f"#include <Adafruit_NeoPixel.h>\n\n#define LED_PIN {pin}\n" + defines + "\n"
                     + _table(frames, " PROGMEM")
                     + "\nAdafruit_NeoPixel chain(LED_COUNT, LED_PIN, NEO_GRB + NEO_KHZ800);\n\n"
                       "void setup() {\n  chain.begin();\n  chain.show();\n}\n\n")
        put = "    chain.setPixelColor(i, pgm_read_byte(c), pgm_read_byte(c + 1), pgm_read_byte(c + 2));\n"
        show = "  chain.show();\n"
    else:
        add = (f"FastLED.addLeds<{chip}, DATA_PIN, CLOCK_PIN, BGR>(leds, LED_COUNT);" if chip in CLOCKED
               else "FastLED.addLeds<WS2812B, DATA_PIN, GRB>(leds, LED_COUNT);")
        pins = f"#define DATA_PIN {pin}\n" + (f"#define CLOCK_PIN {clock}\n" if chip in CLOCKED else "")
        setup = ("#include <FastLED.h>\n\n" + pins + defines + "\n" + _table(frames, " PROGMEM")
                 + "\nCRGB leds[LED_COUNT];\n\nvoid setup() {\n  " + add + "\n  FastLED.setBrightness(255);\n}\n\n")
        put = "    leds[i] = CRGB(pgm_read_byte(c), pgm_read_byte(c + 1), pgm_read_byte(c + 2));\n"
        show = "  FastLED.show();\n"
    text = head + "#include <Arduino.h>\n" + setup + loop.replace("{put}", put).replace("{show}", show)
    return {"file": f"{stem}.ino", "text": text}
