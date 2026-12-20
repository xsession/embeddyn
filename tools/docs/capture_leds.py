"""Pictures of the LEDs workspace for docs/guides/leds.md (docs/images/leds-*.png).

Run it against a Lab in the sandbox (tools/tutorial_video/sandbox.sh, see capture_workspaces.py), so no folder of this
computer shows. The last picture runs examples/mechatronics/neopixel-ring-uno.yaml, which needs Renode in the sandbox.

    python tools/docs/capture_leds.py http://127.0.0.1:8790 [--out docs/images] [--only ring,matrix]
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from capture_lab import ROOT, browser, wait
from capture_workspaces import SANDBOX_EXAMPLES, workspace

SET = """const e = document.getElementById(arguments[0]);
if (e.type === 'checkbox') e.checked = arguments[1]; else e.value = arguments[1];
e.dispatchEvent(new Event(e.tagName === 'SELECT' || e.type === 'checkbox' ? 'change' : 'change', { bubbles: true }));"""


def put(driver, element: str, value, settle: float = 0.4) -> None:
    driver.execute_script(SET, element, value)
    time.sleep(settle)


def click(driver, element: str, settle: float = 0.5) -> None:
    driver.execute_script("document.getElementById(arguments[0]).click()", element)
    time.sleep(settle)


def effect(driver, name: str) -> None:
    driver.execute_script("""[...document.querySelectorAll('#led-effects button')]
        .find((b) => b.textContent.replace(' ◫', '') === arguments[0]).click()""", name)
    time.sleep(0.4)


def pick_segment(driver, index: int) -> None:
    driver.execute_script("document.querySelectorAll('#led-segs .led-seg')[arguments[0]].querySelector('.led-seg-name').click()", index)
    time.sleep(0.3)


def open_ring(driver, url: str) -> None:
    driver.get(f"{url}/#open={SANDBOX_EXAMPLES}/neopixel-ring-uno.yaml")
    wait(driver, "return document.getElementById('project-name').textContent.includes('neopixel')", what="the project")
    time.sleep(1.5)
    workspace(driver, "leds", 2)


def ring(driver, url: str) -> None:
    # start from no presets or playlists (the sandbox's own data folder), so the pictures are the same every time
    driver.execute_async_script("""const done = arguments[0];
        fetch('/api/leds/save', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ presets: [], playlists: [] }) }).then(() => done(), () => done());""")
    open_ring(driver, url)
    driver.refresh()
    wait(driver, "return document.getElementById('project-name').textContent.includes('neopixel')", what="the project")
    time.sleep(1.5)
    workspace(driver, "leds", 2)
    effect(driver, "Comet")
    put(driver, "led-pal", "spectrum")
    time.sleep(1.5)


def segments(driver, url: str) -> None:
    click(driver, "led-seg-add")
    effect(driver, "Twinkle")
    pick_segment(driver, 0)
    effect(driver, "Comet")
    pick_segment(driver, 1)
    time.sleep(1.5)


def presets(driver, url: str) -> None:
    put(driver, "led-preset-name", "Comet and twinkle")
    click(driver, "led-preset-save", 1)
    pick_segment(driver, 0)
    click(driver, "led-seg-del")
    effect(driver, "Flames")
    put(driver, "led-preset-name", "Flames")
    click(driver, "led-preset-save", 1)
    put(driver, "led-list-name", "Evening")
    click(driver, "led-list-new", 1)
    driver.execute_script("""for (const b of [...document.querySelectorAll('#led-presets button')].filter((b) => b.textContent === '+▶')) b.click();""")
    time.sleep(1)
    driver.execute_script("document.getElementById('led-lists').scrollIntoView({ block: 'end' })")
    time.sleep(1)


def export(driver, url: str) -> None:
    click(driver, "led-export", 1.5)


def matrix(driver, url: str) -> None:
    driver.execute_script("document.getElementById('modal-close').click()")
    time.sleep(0.5)
    put(driver, "led-chain", "custom")
    put(driver, "led-kind", "matrix", 0.8)
    put(driver, "led-mx-cols", 8)
    put(driver, "led-mx-rows", 8)
    put(driver, "led-mx-px", 2)
    put(driver, "led-mx-py", 2)
    put(driver, "led-mx-pzig", True)
    put(driver, "led-mx-panel", "1,0")
    put(driver, "led-mx-in", "bottom-right")
    effect(driver, "Plasma")
    put(driver, "led-look", "leds")
    time.sleep(1.5)


def build(driver, url: str) -> None:
    put(driver, "led-mx-panel", "")
    put(driver, "led-mc-caps", "0603")
    put(driver, "led-mc-grid", True)
    put(driver, "led-mc-joints", "tabs")
    put(driver, "led-look", "build")
    time.sleep(1.5)


def diffuser(driver, url: str) -> None:
    put(driver, "led-mc-diff", True)
    put(driver, "led-look", "diffused")
    time.sleep(2)


def frames(driver, url: str) -> None:
    open_ring(driver, url)
    driver.execute_script("document.getElementById('btn-run').click()")
    wait(driver, "return ['done','stopped','error'].some(s => document.getElementById('sim-status').textContent.includes(s))",
         timeout=600, what="the run")                       # 20 s of virtual time, about a minute
    driver.execute_script("""const s = document.getElementById('led-chain');
        s.value = [...s.options].find((o) => o.value.startsWith('node:')).value;
        s.dispatchEvent(new Event('change', { bubbles: true }));""")
    time.sleep(1)
    put(driver, "led-mode", "run", 2)


SHOTS = {"ring": ring, "segments": segments, "presets": presets, "export": export,
         "matrix": matrix, "build": build, "diffuser": diffuser, "frames": frames}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("url", nargs="?", default="http://127.0.0.1:8790")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "images")
    parser.add_argument("--only", default="")
    a = parser.parse_args()
    only = set(filter(None, a.only.split(",")))
    driver = browser()
    try:
        driver.get(a.url)
        wait(driver, "return !!document.querySelector('button[data-ws=\"leds\"]')", what="the Lab")
        for name, take in SHOTS.items():          # in order: each picture builds on the one before
            take(driver, a.url.rstrip("/"))
            if only and name not in only:
                continue
            path = a.out / f"leds-{name}.png"
            driver.save_screenshot(str(path))
            print("wrote", path)
    finally:
        driver.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
