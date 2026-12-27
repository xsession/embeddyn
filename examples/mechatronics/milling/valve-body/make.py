"""Makes the jobs and the controllers of the three milling machines that make the valve body (embeddyn/mechatronics/millpaths.py):

    PYTHONPATH=<this repository> python make.py [check]

writes job-3axis.gcode, controller-3axis.resc and .repl and ../../emulations/mill_3axis_f446.emulation.yaml, and the same for 4 and 5 axes.
``check`` then runs each job without firmware and says what is left of the block and what was cut away wrongly; that takes a minute.
"""
import sys
from pathlib import Path

import yaml

from embeddyn.mechatronics import millpaths
from embeddyn.mechatronics.gui.millmachines import NAMES, emulation

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "olsk-small-cnc"
PINS = {"a": (8, 9), "c": (10, 11)}                              # STEP and DIR on port C: ../grblhal-axes/boards/my_machine_map.h
for axes in (3, 4, 5):
    names = "xyzac"[:axes]
    (HERE / f"job-{axes}axis.gcode").write_text(millpaths.program(axes), encoding="utf-8")
    binary = "grblhal-f446.elf" if axes == 3 else f"grblhal-f446-{axes}axis.elf"
    script = (BASE / "controller.resc").read_text(encoding="utf-8").split("\n", 1)[1]
    for old, new in (("controller.repl", f"controller-{axes}axis.repl"), ("job.gcode", f"job-{axes}axis.gcode"), ("grblhal-f446.elf", binary)):
        assert old in script
        script = script.replace(old, new)
    (HERE / f"controller-{axes}axis.resc").write_text(f"# The controller of the {NAMES[axes]}: a Nucleo-F446RE with grblHAL. Made by make.py.\n{script}", encoding="utf-8")
    plan = (BASE / "controller.repl").read_text(encoding="utf-8")
    rows = "".join(f"    {pin} -> steps@{2 * k + n}\n" for k, name in enumerate(names) if name in PINS for n, pin in enumerate(PINS[name]))
    (HERE / f"controller-{axes}axis.repl").write_text(plan.replace("\ndwt:", f"gpioPortC:\n{rows}\ndwt:") if rows else plan, encoding="utf-8")
    doc = yaml.safe_load((HERE.parents[1] / "emulations" / "small_cnc_f446.emulation.yaml").read_text(encoding="utf-8"))
    signals = [s for s in doc["signals"] if s["name"] not in names]
    signals += [{"name": name, "what": "variable_out", "address": 0x5F100000 + 4 * k, "format": "int32", "scale": -1 / millpaths.STEPS[name], "unit": "deg" if name in PINS else "mm"} for k, name in enumerate(names)]
    signals += [{"name": name, "what": "variable_out", "address": 0x5F200000 + at, "format": "uint32"} for name, at in (("tool", 0x14), ("clamping", 0x18))]
    signals.append({"name": "coolant", "what": "digital_out", "pin": "gpioPortB.0"})                  # M8 and M9
    doc.update(id=emulation(axes), name=f"{NAMES[axes]} controller, grblHAL (Nucleo-F446RE)", platform=f"../milling/valve-body/controller-{axes}axis.resc", firmware=f"../milling/{binary}", signals=signals,
               text=f"grblHAL for {axes} axes on an emulated STM32F446. Build it with make -C examples/mechatronics/milling/{'grblhal' if axes == 3 else 'grblhal-axes'}. Put send at 1 to mill the valve body; another job with the monitor line "
                    "\"sysbus.sender Load @/path/to/job.gcode\". A line M0 (tool 2) or M0 (clamping 2) in it waits until the machine stands, then the tool or the clamping is changed.")
    (HERE.parents[1] / "emulations" / f"{emulation(axes)}.emulation.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=160), encoding="utf-8")
    print(NAMES[axes], len(millpaths.clampings(axes)), "clampings")
    if "check" in sys.argv[1:]:
        made = millpaths.run_dry(axes, millpaths.program(axes))
        print("  {seconds:.0f} s, {removed:.0f} mm3 removed, {left:.1f} mm3 left, {gouge:.1f} mm3 cut away wrongly, {crash:.1f} mm of collisions".format(**made), made["crashes"] or "")
