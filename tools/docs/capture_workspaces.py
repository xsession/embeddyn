"""Screenshots of the Lab's workspaces (docs/images/lab-<workspace>.png).

Run it against a Lab whose paths show nothing of this computer: tools/tutorial_video/sandbox.sh with
tools/tutorial_video/lab.sh gives one with HOME at /home/demo, and it starts the workspace tools itself.

    python tools/docs/capture_workspaces.py http://127.0.0.1:8790 [--out DIR] [--only control,leds]
    python tools/docs/capture_workspaces.py http://127.0.0.1:8790 --project examples/lectures/01-cosimulation/fan-speed.yaml \
        --shot docs/lectures/01-cosimulation/lab.png [--view split] [--no-run]
    python tools/docs/capture_workspaces.py http://127.0.0.1:8790 --firmware examples/lectures/23-firmware-re/re-demo.elf \
        --tab symbols --shot docs/lectures/23-firmware-re/symbols.png [--arch cortex_m4]

--project opens a project of this checkout (by its path in the sandbox, /home/demo/embeddyn/...), runs it to its end
and writes one picture.

Same browser as capture_lab.py: a headless Firefox with geckodriver.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from capture_lab import ROOT, browser, wait


def workspace(driver, ws: str, settle: float = 1.5) -> None:
    driver.execute_script(f"document.querySelector('button[data-ws=\"{ws}\"]').click()")
    time.sleep(settle)


def choose(driver, value: str, where: str = "true") -> bool:
    """Set the first visible select that offers `value` (and matches the JS test `where` on e) and fire change."""
    return driver.execute_script(f"""
        const v = arguments[0];
        const s = [...document.querySelectorAll('select')].find((e) => e.offsetParent
            && [...e.options].some((o) => o.value === v) && ({where}));
        if (!s) return false;
        s.value = v; s.dispatchEvent(new Event('change', {{ bubbles: true }})); return true;""", value)


def option(driver, pattern: str) -> str:
    return driver.execute_script(
        "return [...document.querySelectorAll('select')].filter((s) => s.offsetParent)"
        ".flatMap((s) => [...s.options].map((o) => o.value)).find((v) => new RegExp(arguments[0], 'i').test(v)) || ''",
        pattern)


def control(driver):
    workspace(driver, "control")
    if not choose(driver, "motor"):
        raise RuntimeError('no plant select offering "motor"')
    time.sleep(0.8)
    motor = option(driver, "^bldc.*42") or option(driver, "^bldc")
    if motor:
        choose(driver, motor)
    wait(driver, "return document.body.innerText.includes('Identified') && / fit [0-9.]+ %/.test(document.body.innerText)", timeout=180, what="the analysis")
    time.sleep(1.5)


def actuator(driver):
    workspace(driver, "design")
    driver.execute_script("document.getElementById('btn-actuator').click()")
    time.sleep(1.2)
    driver.execute_script("""[...document.querySelectorAll('#actuator-editor button')]
        .find((b) => b.textContent.trim() === 'Induction motor (nameplate)').click()""")
    time.sleep(3)


def arduino_catalog(driver):
    workspace(driver, "catalog")
    driver.execute_script("""
        const q = document.getElementById('componentSearch'); q.value = 'uno r3';
        q.dispatchEvent(new Event('input', { bubbles: true }));
        const k = document.getElementById('componentKind'); k.value = 'devboard';
        k.dispatchEvent(new Event('change', { bubbles: true }));""")
    time.sleep(1.5)
    driver.execute_script("document.querySelector('.catalog-table tbody tr')?.click()")
    time.sleep(4)


def display_glass(driver):
    """giga-display-lab.yaml run for a few seconds: the firmware's frame on the shield's glass (needs Renode)."""
    driver.get(f"{driver.current_url.split('#')[0]}#open={SANDBOX_EXAMPLES}/giga-display-lab.yaml")
    wait(driver, "return document.getElementById('project-name').textContent.includes('giga')", what="the project")
    time.sleep(1.5)
    driver.execute_script("document.querySelector('#view-tabs button[data-view=\"scene\"]').click()")
    time.sleep(1)
    driver.execute_script("document.getElementById('btn-run').click()")
    wait(driver, "return /frame [1-9]/.test(document.body.innerText)", timeout=120, what="a frame on the display")
    wait(driver, "return parseFloat((/t = ([0-9.]+) s/.exec(document.body.innerText) || [])[1]) > 2.6", timeout=240, what="the drawing")
    time.sleep(3)


def firmware(driver, path: Path, architecture: str = "", tab: str = "summary") -> None:
    """Firmware RE: store a firmware file (uploaded from this computer: only its name and bytes reach the Lab),
    analyze it and show one report tab (summary, sections, symbols, strings, disassembly, hexdump)."""
    workspace(driver, "firmware")
    driver.find_element("id", "firmwareUpload").send_keys(str(Path(path).resolve()))
    driver.execute_script("document.getElementById('uploadFirmware').click()")
    wait(driver, "return document.getElementById('firmwareProgress').textContent.includes('Stored as')", what="the upload")
    driver.execute_script("const a = document.getElementById('firmwareArch'); a.value = arguments[0];"
                          "a.dispatchEvent(new Event('input', { bubbles: true }));"
                          "document.getElementById('analyzeFirmware').click()", architecture)
    wait(driver, "return document.getElementById('firmwareProgress').textContent.startsWith('Analysis')", what="the analysis")
    driver.execute_script(f"document.querySelector('[data-report=\"{tab}\"]').click()")
    time.sleep(1.2)


def rf_design(driver):
    """The RF / EMC workspace in its Design mode, with the low-pass example and its curves."""
    workspace(driver, "rf")
    driver.execute_script("document.querySelector('#rfd-mode button[data-mode=\"design\"]').click()")
    time.sleep(1.0)
    if not choose(driver, "lowpass_1ghz"):
        raise RuntimeError("no design select offering lowpass_1ghz")
    time.sleep(4.0)


def simple(ws: str, settle: float = 2.5):
    return lambda driver: workspace(driver, ws, settle)


SANDBOX_ROOT = "/home/demo/embeddyn"                                # where sandbox.sh puts this checkout
SANDBOX_EXAMPLES = f"{SANDBOX_ROOT}/examples/mechatronics"

SHOTS = {
    "control": control,
    "actuator-designer": actuator,
    "leds": simple("leds"),
    "settings": simple("settings"),
    "catalog": simple("catalog"),
    "monitor": simple("monitor"),
    "emulation": simple("emulation"),
    "builder": simple("builder"),
    "logs": simple("logs"),
    "rf-design": rf_design,
    "harness": simple("harness", 8),
    "ui": simple("uidesign", 8),
    "states": simple("states", 8),
    "probe": simple("probe", 8),
    "loader": simple("loader", 8),
    "hdl": simple("hdl", 8),
    "pins": simple("pins", 8),
    "arduino-catalog": arduino_catalog,
    "display-glass": display_glass,
    "firmware": lambda driver: firmware(driver, ROOT / "examples/lectures/23-firmware-re/re-demo.elf"),
}


def project_shot(driver, url: str, project: str, view: str, run: bool) -> None:
    driver.get(f"{url}/#open={SANDBOX_ROOT}/{project}")
    stem = Path(project).stem
    wait(driver, f"return document.getElementById('project-name').textContent.includes({stem!r})", what=f"{project}")
    time.sleep(1.5)
    driver.execute_script("document.getElementById('btn-fit')?.click()")
    if run:
        driver.execute_script("document.getElementById('btn-run').click()")
        wait(driver, "return ['done','stopped','error'].some(s => document.getElementById('sim-status').textContent.includes(s))",
             timeout=600, what="the run to finish")
        ended = driver.execute_script("return document.getElementById('sim-status').textContent")
        if "done" not in ended:                        # a Lab has one run at a time: another browser's run stops this one
            raise RuntimeError(f"{project}: the run ended as {ended!r}, no picture taken")
        time.sleep(1.5)
    if view != "schematic":
        driver.execute_script(f"document.querySelector('#view-tabs button[data-view=\"{view}\"]').click()")
        time.sleep(2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("url", nargs="?", default="http://127.0.0.1:8790")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "images")
    parser.add_argument("--only", default="")
    parser.add_argument("--project", help="a project of this checkout, relative to its root")
    parser.add_argument("--shot", type=Path, help="with --project: the picture to write")
    parser.add_argument("--view", default="schematic", choices=("schematic", "breadboard", "scene", "split"))
    parser.add_argument("--no-run", action="store_true")
    parser.add_argument("--firmware", type=Path, help="with --shot: a file to analyze in the Firmware RE workspace")
    parser.add_argument("--arch", default="", help="with --firmware: the architecture (for raw images)")
    parser.add_argument("--tab", default="summary", help="with --firmware: the report tab to show")
    a = parser.parse_args()
    if a.firmware:
        driver = browser()
        try:
            driver.get(a.url)
            wait(driver, "return !!document.querySelector('button[data-ws=\"firmware\"]')", what="the Lab")
            time.sleep(2)
            firmware(driver, a.firmware, a.arch, a.tab)
            a.shot.parent.mkdir(parents=True, exist_ok=True)
            driver.save_screenshot(str(a.shot))
            print("wrote", a.shot)
        finally:
            driver.quit()
        return 0
    if a.project:
        driver = browser()
        try:
            project_shot(driver, a.url.rstrip("/"), a.project, a.view, not a.no_run)
            out = a.shot or ROOT / "docs" / "images" / f"lab-{Path(a.project).stem}.png"
            out.parent.mkdir(parents=True, exist_ok=True)
            driver.save_screenshot(str(out))
            print("wrote", out)
        finally:
            driver.quit()
        return 0
    only = set(filter(None, a.only.split(",")))
    a.out.mkdir(parents=True, exist_ok=True)
    driver = browser()
    try:
        driver.get(a.url)
        wait(driver, "return !!document.querySelector('button[data-ws=\"control\"]')", what="the Lab")
        time.sleep(2)
        for name, take in SHOTS.items():
            if only and name not in only:
                continue
            try:
                take(driver)
                driver.save_screenshot(str(a.out / f"lab-{name}.png"))
                print("wrote", a.out / f"lab-{name}.png")
            except Exception as error:  # one workspace that fails leaves the others
                print("skipped", name, "-", str(error).splitlines()[0][:200])
            driver.execute_script("document.querySelector('.modal:not(.hidden) button[title=Close]')?.click();"
                                  "if (!document.getElementById('btn-stop')?.disabled) document.getElementById('btn-stop')?.click()")
            time.sleep(0.5)
            try:                                       # "Discard the changes?" when a designer closes
                driver.switch_to.alert.accept()
                time.sleep(0.5)
            except Exception:
                pass
    finally:
        driver.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
