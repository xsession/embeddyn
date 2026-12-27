"""Makes the ready machine "Small CNC with grblHAL" from the CAD and the settings of the OLSK Small CNC V3, with the Lab's own import:

    PYTHONPATH=<this repository> python make.py      # writes system.json, controller.resc, controller.repl, job.gcode and ../../emulations/small_cnc_f446.emulation.yaml

It needs the CAD (python -m embeddyn.mechatronics.gui.openmachines olsk_small_cnc). Only the start is other than after an import: the
machine stands near its zero, and the block is smaller, so that a run is short.
"""
import json
from pathlib import Path

import yaml

from embeddyn.mechatronics.gui import machineimport, openmachines

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WHICH = "olsk_small_cnc"
START = {"x": 25.0, "y": 25.0, "z": 130.0}                       # mm, in the machine's own axes

machine = openmachines.MACHINES[WHICH]
bodies = [b for b in openmachines.parts(openmachines._here(machine, machine["made"])) if len(b[1]) and len(b[2])]
made = machineimport.drafted(bodies, {"name": machine["name"].removesuffix(" V3"), "settings": str(HERE / "settings.txt"), **machine["given"]}, print)
settings, notes = {**made["settings"], "block": {"side": 60.0, "thick": 6.0, "tool": 4.0}}, []
mechanism = machineimport.mechanics("Small CNC", WHICH, made["draft"], made["axes"], made["fitted"], settings, notes)
for axis, f in made["fitted"].items():
    next(q for q in mechanism["links"] if q["name"] == f["link"])["start"] = round(f["zero"] + f["way"] * START[axis], 2)
mechanism["description"] = "OLSK Small CNC V3, made from its CAD: a gantry on two rails, a slide, a head whose rails move with the spindle, ball screws and servo motors."
system = machineimport.system(WHICH, "Small CNC with grblHAL", mechanism, made["fitted"], settings)
system["description"] = ("The OLSK Small CNC, an open-source router of 400 x 600 mm, run by grblHAL with the machine's own settings on an emulated STM32F446. It lifts its spindle, looks for its zero with its "
                         "end switches and mills a small round plate with a pocket and four holes. The camera shows what is cut away. Put your own G-code in with the emulation's monitor line, or type it into the serial monitor.")
for member in system["members"]:
    if member["name"] == "controller":
        member["part"] = "emulation_small_cnc_f446"
(HERE / "system.json").write_text(json.dumps(system, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

files, emulation = machineimport.controller_files(WHICH, "Small CNC", settings, HERE)
for name, text in files.items():
    text = text.replace(f"@{ROOT.as_posix()}/", "$ORIGIN/../../../../").replace("$ORIGIN/../../../../" + HERE.relative_to(ROOT).as_posix(), "$ORIGIN")
    if name.endswith(".resc"):
        text = text.replace("examples/mechatronics/firmware/grblhal-f446.elf", "examples/mechatronics/milling/grblhal-f446.elf")
        text = "# The controller of the OLSK Small CNC: a Nucleo-F446RE with grblHAL, built for milling (milling/grblhal). Made by make.py.\n" + "\n".join(q for q in text.splitlines()[2:]) + "\n"
    (HERE / {"test.gcode": "job.gcode"}.get(name, name)).write_text(text.replace("/test.gcode", "/job.gcode"), encoding="utf-8")
emulation.update(id="small_cnc_f446", name="CNC router controller, grblHAL (Nucleo-F446RE)", platform="../milling/olsk-small-cnc/controller.resc", firmware="../milling/grblhal-f446.elf",
                 text="grblHAL for milling on an emulated STM32F446, with the settings that the makers of the OLSK Small CNC V3 publish: 2048 steps for a mm. Build it with "
                      "make -C examples/mechatronics/milling/grblhal. Put send at 1 to run job.gcode; another job with the monitor line \"sysbus.sender Load @/path/to/job.gcode\".")
(HERE.parents[1] / "emulations" / "small_cnc_f446.emulation.yaml").write_text(yaml.safe_dump(emulation, sort_keys=False, allow_unicode=True, width=160), encoding="utf-8")
print(*made["notes"], *notes, sep="\n")
