"""The mechanical part of adding a sensor chip (the `sensor-chips` skill): a work folder to start from, the bench on it, and
putting the finished files where they belong.

``new`` writes a Renode model, a CHSM driver and a ``cases.py`` that already work together: the bench passes on them as they
are. Their register layout is the skeleton's own, marked ``TODO(data sheet)`` everywhere; replacing every mark with the part's
facts is the work that stays. ``add`` refuses files that still carry a mark.

``trial`` runs the bench on a work folder without building anything (Renode compiles the model, the firmware is built with only
this driver). ``add`` copies the model into Renode's tree, the driver into the CHSM sensor module and the cases into
``sensor_cases.py``, then brings the chip list and ``boardkit/sensors.json`` up to date.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / "externals" / "chsm" / "languages" / "c" / "modules" / "devices" / "sensor"
CASES = Path(__file__).with_name("sensor_cases.py")
MARK = "TODO(data sheet)"
_MODELS = Path("src") / "Infrastructure" / "src" / "Emulator" / "Peripherals" / "Peripherals"


class SensorKitError(RuntimeError):
    pass


@dataclass(frozen=True)
class Channel:
    name: str          # snake_case, as the driver prints it: "temperature", "acceleration_x"
    unit: str
    low: float
    high: float

    @property
    def member(self) -> str:
        """The model's property: acceleration_x -> AccelerationX."""
        return "".join(part[:1].upper() + part[1:] for part in self.name.split("_"))

    @property
    def scale(self) -> float:
        """Units per count of the skeleton's signed 16-bit value."""
        return max(abs(self.low), abs(self.high)) / 32767.0


def channel(text: str) -> Channel:
    """name:unit:low:high, e.g. temperature:degC:-40:125."""
    parts = text.split(":")
    if len(parts) != 4 or not re.fullmatch(r"[a-z][a-z0-9_]*", parts[0]):
        raise SensorKitError(f"{text}: a channel is name:unit:low:high with a snake_case name (temperature:degC:-40:125)")
    try:
        low, high = float(parts[2]), float(parts[3])
    except ValueError:
        raise SensorKitError(f"{text}: low and high are numbers") from None
    if not low < high:
        raise SensorKitError(f"{text}: low has to be below high")
    return Channel(parts[0], parts[1], low, high)


def identifier(part: str) -> str:
    """The class name of the model: BMP-390 -> BMP390."""
    name = re.sub(r"\W", "", part.upper())
    if not name or not name[0].isalpha():
        raise SensorKitError(f"{part}: a part number starts with a letter")
    return name


def _number(value: float) -> str:
    return repr(float(value)).replace("inf", "1e300")


def renode_tree() -> Path | None:
    """Renode's sources: EMBEDDYN_RENODE_TREE, the tree of RENODE_BIN, or the submodule."""
    candidates = [os.environ.get("EMBEDDYN_RENODE_TREE")]
    from .devboards import renode_executable, renode_root
    executable = renode_executable()
    if executable:
        candidates.append(str(renode_root(executable)))
    candidates.append(str(ROOT / "externals" / "renode"))
    for text in candidates:
        if text and (Path(text) / _MODELS / "Sensors").is_dir():
            return Path(text)
    return None


def model_source(part: str, channels: list[Channel], address: int, bus: str, kind: str, maker: str) -> str:
    name, n = identifier(part), len(channels)
    base = "RegisterChip" if kind == "register" else "WordChip"
    where = f"I2C at 0x{address:02X}" if bus == "i2c" else "SPI (mode 0; bit 7 of the first byte marks a read)"
    chip = f'[Chip("{name}", 0x{address:02X})]' if bus == "i2c" else f'[Chip("{name}", 0)]'
    props = "\n".join(f'        [Measures("{c.unit}", {_number(c.low)}, {_number(c.high)})] public double {c.member} {{ get; set; }} = '
                      f"{_number(round((c.low + c.high) / 2 + (c.high - c.low) / 7, 3))};" for c in channels)
    if kind == "register":
        put = "\n".join(f"            Big(DataRegister + {2 * i}, Signed({c.member} / {_number(c.scale)}, 16));" for i, c in enumerate(channels))
    else:
        put = "\n".join(f"            Registers[DataRegister + {i}] = Signed({c.member} / {_number(c.scale)}, 16);" for i, c in enumerate(channels))
    id_type = "byte" if kind == "register" else "int"
    return f"""//
// Copyright (c) 2026 embeddyn contributors
//
// This file is licensed under the MIT License.
//
using Antmicro.Renode.Core;

namespace Antmicro.Renode.Peripherals.Sensors
{{
    /// <summary>
    /// {maker} {name}, {where}. Written by `embeddyn mechatronics sensor new`: the register layout below is the skeleton's
    /// own ({n} signed 16-bit value{'s' if n > 1 else ''}, high byte first, from DataRegister on; identity at IdRegister).
    /// {MARK}: identity, reset values, register map, conversion time and the conversion formula of the part.
    /// </summary>
    {chip}
    public class {name} : {base}
    {{
        public {name}(IMachine machine) : base(machine)
        {{
            Reset();
        }}

{props}

        protected override void PowerOn()
        {{
            Registers[IdRegister] = IdValue;                  // {MARK}: the identity and every reset value
            Continuous(ConversionTime);                         // {MARK}: free running, or one conversion on command (Single)
        }}

        protected override void Sample()
        {{
            // {MARK}: the part's own format and formula
{put}
        }}

        private const int IdRegister = 0x0F;                    // {MARK}
        private const {id_type} IdValue = 0xA5;                       // {MARK}
        private const int DataRegister = 0x00;                  // {MARK}
        private const double ConversionTime = 0.01;             // {MARK}: seconds
    }}
}}
"""


def driver_source(part: str, channels: list[Channel], address: int, bus: str, kind: str, maker: str) -> str:
    name, low = identifier(part), identifier(part).lower()
    n = len(channels)
    read = (lambda register: f"0x{register | 0x80:02X}") if bus == "spi" else (lambda register: f"0x{register:02X}")
    decode = "\n".join(f"    v[{i}] = (float)be16s(d + {2 * i}) * {_number(c.scale)}f;" for i, c in enumerate(channels))
    if kind == "register":
        measure = f"SENSOR_READ({2 * n}, {read(0x00)})"
        identify = f"SENSOR_ID(0xA5, {read(0x0F)})"
    else:
        measure = ", ".join(f"SENSOR_READ(2, {read(i)})" for i in range(n))
        identify = f"{{SENSOR_TX({read(0x0F)}), .rx_len_u16 = 2, .at_u8 = 1, .mask_u8 = 0xFF, .value_u8 = 0xA5}}"
    names = ", ".join(f'{{"{c.name}", "{c.unit}"}}' for c in channels)
    return f"""/* {maker} {name}. Written by `embeddyn mechatronics sensor new`: the steps and the decoding are the skeleton's own and fit
   its model; {MARK}: replace them with the part's register map, start-up and formula. */
#include "sensor_chips.h"
#include "sensor_math.h"

static bool {low}_decode(const uint8_t *cal, const uint8_t *d, float *v)
{{
    (void)cal;
{decode}                                                   /* {MARK} */
    return true;
}}

const sensor_chip_tst sensor_{low}_st = {{
    .name_pc = "{name}", .address_u8 = 0x{address if bus == 'i2c' else 0:02X}, .power_up_ms_u16 = 10,      /* {MARK}: power-up time */
    .job_ast = {{
        [SENSOR_IDENTIFY]  = SENSOR_STEPS({identify}),                /* {MARK} */
        [SENSOR_CONFIGURE] = SENSOR_STEPS(SENSOR_PAUSE(20)),                            /* {MARK}: mode, range, rate */
        [SENSOR_MEASURE]   = SENSOR_STEPS({measure}),                  /* {MARK} */
    }},
    .data_size_u16 = {2 * n}, SENSOR_CHANNELS({names}), .decode = {low}_decode,
}};
"""


def cases_source(part: str) -> str:
    return f'''"""How the bench tries {identifier(part)} where its defaults do not fit (see embeddyn.mechatronics.sensor_bench.Case)."""

CASES = {{
    # "{identifier(part).lower()}": Case(tolerance={{"temperature": 0.0625}}),     # the part's resolution, with the reason
}}
'''


def new(part: str, channels: list[Channel], folder: Path, *, address: int = 0, bus: str = "i2c", kind: str = "register",
        maker: str = "", family: str | None = None) -> list[Path]:
    """A work folder with a model, a driver and cases that pass the bench together; returns the files."""
    if bus not in ("i2c", "spi"):
        raise SensorKitError("the bus is i2c or spi")
    if kind not in ("register", "word"):
        raise SensorKitError("the kind is register (8-bit registers) or word (16-bit registers behind a pointer, TI style)")
    if not channels:
        raise SensorKitError("at least one --channel")
    if len(channels) > 8:
        raise SensorKitError("the skeleton has at most 8 channels")
    if bus == "i2c" and not 0x03 <= address <= 0x77:
        raise SensorKitError("an I2C address between 0x03 and 0x77")
    name = identifier(part)
    stem = family or name
    files = {folder / f"{stem}.cs": model_source(part, channels, address, bus, kind, maker or "maker"),
             folder / f"{stem.lower()}.c": driver_source(part, channels, address, bus, kind, maker or "maker"),
             folder / "cases.py": cases_source(part)}
    for path in files:
        if path.exists():
            raise SensorKitError(f"{path} exists")
    folder.mkdir(parents=True, exist_ok=True)
    for path, text in files.items():
        path.write_text(text, encoding="utf-8")
    return list(files)


def work_files(folder: Path) -> list[Path]:
    """The models (base classes first: files that others derive from), drivers and cases of a work folder."""
    models = sorted(folder.glob("*.cs"))
    classes = {path: set(re.findall(r"\bclass\s+(\w+)", path.read_text(encoding="utf-8", errors="replace"))) for path in models}
    texts = {path: path.read_text(encoding="utf-8", errors="replace") for path in models}
    bases = {path: {other for other in models if other != path and any(re.search(rf":\s*{c}\b", texts[path]) for c in classes[other])}
             for path in models}
    def depth(path: Path, seen: frozenset[Path] = frozenset()) -> int:
        return 1 + max((depth(other, seen | {path}) for other in bases[path] if other not in seen), default=-1)
    models.sort(key=lambda path: (depth(path), path.name))      # a file that derives from another one comes after it
    cases = [folder / "cases.py"] if (folder / "cases.py").is_file() else []
    return [*models, *sorted(folder.glob("*.c")), *cases]


def driver_names(folder: Path) -> list[str]:
    return [name for path in sorted(folder.glob("*.c"))
            for name in re.findall(r"^const sensor_chip_tst sensor_(\w+)_st ", path.read_text(encoding="utf-8", errors="replace"), re.M)]


def trial(folder: Path, chips: list[str] | None = None, renode: Path | None = None):
    """The bench on a work folder; returns its results."""
    from . import sensor_bench
    files = work_files(folder)
    if not any(path.suffix == ".c" for path in files):
        raise SensorKitError(f"{folder}: no driver (.c)")
    tree = renode or renode_tree()
    return sensor_bench.run([c.lower() for c in chips] if chips else driver_names(folder), extra=files, tree=tree)


def marks(folder: Path) -> list[str]:
    """Lines that still say TODO(data sheet)."""
    out = []
    for path in work_files(folder):
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if MARK in line:
                out.append(f"{path.name}:{number}: {line.strip()[:100]}")
    return out


def _cases_section(folder: Path, label: str) -> str:
    text = (folder / "cases.py").read_text(encoding="utf-8") if (folder / "cases.py").is_file() else "CASES = {}\n"
    text = re.sub(r'^\s*""".*?"""\n', "", text, flags=re.S)
    text = re.sub(r"^(from|import) .*\n", "", text, flags=re.M)
    return re.sub(r"\bCASES\b", label, text).strip()


def merge_cases(folder: Path, cases_file: Path = CASES) -> str:
    """Adds the folder's cases to sensor_cases.py as a section of its own; returns the section's name."""
    label = "_" + re.sub(r"\W", "_", folder.resolve().name).upper()
    text = cases_file.read_text(encoding="utf-8")
    if re.search(rf"^{label}\s*=", text, re.M):
        raise SensorKitError(f"{cases_file.name} has a section {label} already")
    last = re.search(r"^CASES: dict\[str, Case\] = \{(.*)\}\s*$", text, re.M)
    if last is None:
        raise SensorKitError(f"{cases_file.name}: no line `CASES: dict[str, Case] = {{...}}` at its end")
    inside = last[1].strip()
    joined = f"{inside}, **{label}" if inside else f"**{label}"
    section = f"# --- {folder.resolve().name} " + "-" * max(4, 112 - len(folder.resolve().name)) + "\n" + _cases_section(folder, label) + "\n\n"
    text = text[:last.start()] + section + f"CASES: dict[str, Case] = {{{joined}}}\n"
    cases_file.write_text(text, encoding="utf-8")
    return label


def clashes(folder: Path, tree: Path, module: Path = MODULE) -> list[str]:
    """Class names, file names and drivers that exist already."""
    out = []
    peripherals = tree / _MODELS
    known: dict[str, Path] = {}
    for path in peripherals.rglob("*.cs"):
        namespace = re.search(r"namespace\s+([\w.]+)", path.read_text(encoding="utf-8", errors="replace"))
        for name in re.findall(r"^\s*public\s+(?:sealed\s+|partial\s+|abstract\s+)*class\s+(\w+)", path.read_text(encoding="utf-8", errors="replace"), re.M):
            known[f"{namespace[1] if namespace else ''}.{name}"] = path
    for path in folder.glob("*.cs"):
        text = path.read_text(encoding="utf-8", errors="replace")
        namespace = re.search(r"namespace\s+([\w.]+)", text)
        target = peripherals / _folder_of(text) / path.name
        for name in re.findall(r"^\s*public\s+(?:sealed\s+|partial\s+|abstract\s+)*class\s+(\w+)", text, re.M):
            other = known.get(f"{namespace[1] if namespace else ''}.{name}")
            if other is not None and other.resolve() != target.resolve():
                out.append(f"class {name} is in {other.relative_to(tree)} already")
        if target.exists():
            out.append(f"{target.relative_to(tree)} exists (it would be replaced)")
    drivers = {name for path in (module / "src" / "chips").glob("*.c")
               for name in re.findall(r"^const sensor_chip_tst sensor_(\w+)_st ", path.read_text(encoding="utf-8", errors="replace"), re.M)}
    for path in folder.glob("*.c"):
        if (module / "src" / "chips" / path.name).exists():
            out.append(f"chips/{path.name} exists (it would be replaced)")
        for name in re.findall(r"^const sensor_chip_tst sensor_(\w+)_st ", path.read_text(encoding="utf-8", errors="replace"), re.M):
            if name in drivers and not (module / "src" / "chips" / path.name).exists():
                out.append(f"driver {name} is in the sensor module already")
    return out


def _folder_of(text: str) -> str:
    return "Parts" if re.search(r"namespace\s+Antmicro\.Renode\.Peripherals\.Parts\b", text) else "Sensors"


def add(folder: Path, tree: Path | None = None, module: Path = MODULE, cases_file: Path = CASES, *, replace: bool = False,
        unfinished: bool = False) -> list[str]:
    """Puts a work folder's files into Renode's tree, the CHSM module and sensor_cases.py; returns what was done."""
    tree = tree or renode_tree()
    if tree is None:
        raise SensorKitError("no Renode source tree (set EMBEDDYN_RENODE_TREE)")
    left = marks(folder)
    if left and not unfinished:
        raise SensorKitError(f"{len(left)} {MARK} marks are left, the first: {left[0]}")
    found = clashes(folder, tree, module)
    if found and not replace:
        raise SensorKitError("; ".join(found) + " (--replace to overwrite the files)")
    done = []
    for path in folder.glob("*.cs"):
        target = tree / _MODELS / _folder_of(path.read_text(encoding="utf-8", errors="replace")) / path.name
        shutil.copy(path, target)
        done.append(f"model  {target}")
    for path in folder.glob("*.c"):
        target = module / "src" / "chips" / path.name
        shutil.copy(path, target)
        done.append(f"driver {target}")
    if (folder / "cases.py").is_file() and re.search(r"Case\(", re.sub(r"#.*", "", (folder / "cases.py").read_text(encoding="utf-8"))):
        done.append(f"cases  {cases_file.name}: {merge_cases(folder, cases_file)}")
    listed = subprocess.run([sys.executable, str(module / "list_chips.py")], capture_output=True, text=True)
    done.append(listed.stdout.strip() or listed.stderr.strip())
    from .boardkit import sensors
    rows = sensors.generate(tree)
    sensors.write(rows)
    done.append(f"{sensors.TABLE.name}: {len(rows)} sensors")
    return done

