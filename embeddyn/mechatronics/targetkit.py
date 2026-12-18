"""The mechanical part of adding a microcontroller (the `add-target` skill): what embeddyn knows of a part already, a chip file
to start from, and the check that turns it from UNFINISHED into a chip boards can use.

``find`` says whether a part has a chip file (exact or a relative), whether that file is still UNFINISHED, whether a profile
exists, and whether the part is an FPGA openFPGALoader knows. ``new`` writes ``platforms/cpus/<vendor>/<part>.repl`` on top of a
relative (``using`` it, with the memory sizes changed) and marks it UNFINISHED; a profile for the agent kit is copied from the
relative's. ``check`` loads the file in Renode and, for Cortex-M chips with a UART Renode models, runs a program on it that writes
OK through that UART; ``--finish`` then takes the UNFINISHED line away.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

PROFILES = Path(__file__).resolve().parents[1] / "agents" / "mcu_emu" / "profiles"
UNFINISHED = "// UNFINISHED"
UNFINISHED_PROFILE = "UNFINISHED (copied by `target new` with the relative's name changed: check flags, files and addresses):"

# the UART models the check can write to: mode of HELLO below, and what turns the transmitter on
UARTS = {"PL011": (1, "W(U+0x2C)=0x70;W(U+0x30)=0x301"), "NS16550": (2, "W(U+0xC)=3"), "K6xF_UART": (3, "*(volatile unsigned char*)(U+3)=0x0C"),
         "LPC8xx_USART": (4, "W(U)=1|(1<<2)"), "NXP_LPUART": (6, "W(U+0x18)=0xC0000"), "STM32_UART": (10, "W(U+0xC)=0x200C"),
         "STM32F7_USART": (14, "W(U)=0xD"), "MSP430_eUSCI": (7, "*(volatile unsigned short*)U=0x80"),
         "NRF52840_UART": (8, "W(U+0x508)=0;W(U+0x50C)=1;W(U+0x500)=8"),
         "MSPM0_UART": (9, "W(U+0x804)=0xB1000001;W(U+0x800)=0x26000001;W(U+0x1008)=8;W(U+0x1110)=2;W(U+0x1114)=0;W(U+0x1104)=0x30;W(U+0x1100)=0x19"),
         "XMC4XXX_UART": (12, "W(U+0x40)=2"), "MAX32655_UART": (13, "W(U)=0x8C00"), "NRF54H20_UARTE": (15, "W(U+0x500)=8"),
         "SiLabs_USART_0": (16, "W(U+4)=1;W(U+0x14)=4"), "SiLabs_EUSART_2": (17, "W(U+4)=1;W(U+0x38)=4"),
         "RenesasRA6M5_SCI": (18, "*(volatile unsigned char*)(U+2)=0x30"),
         "XMC1_USIC": (19, "W(U+0xC)=3;W(U+0x34)=0x07070102;W(U+0x38)=0x400;W(U+0x40)=2"),
         "W600_UART": (21, "W(U)=0xC3"), "HC32F460_USART": (22, "W(U+0xC)=0x8"), "Ameba_UART": (23, "W(U+0xC)=0x3")}

HELLO = r"""typedef volatile unsigned int R;
#define W(a) (*(R*)(a))
static void put(char c){
#if MODE==1   /* PL011 */
  while(W(U+0x18)&0x20); W(U)=c;
#elif MODE==2 /* 16550, word spaced */
  while(!(W(U+0x14)&0x20)); W(U)=c;
#elif MODE==3 /* K6x UART */
  while(!(*(volatile unsigned char*)(U+4)&0x80)); *(volatile unsigned char*)(U+7)=c;
#elif MODE==4 /* LPC8xx */
  while(!(W(U+8)&4)); W(U+0x1C)=c;
#elif MODE==6 /* LPUART */
  while(!(W(U+0x14)&(1<<23))); W(U+0x1C)=c;
#elif MODE==10 /* STM32 F1/F2/F4 USART */
  while(!(W(U)&0x80)); W(U+4)=c;
#elif MODE==14 /* STM32 F0/F3/F7/G0/G4/H7/L4/U5 USART */
  while(!(W(U+0x1C)&0x80)); W(U+0x28)=c;
#elif MODE==7 /* eUSCI */
  while(!(*(volatile unsigned short*)(U+0x1C)&2)); *(volatile unsigned short*)(U+0x0E)=c;
#elif MODE==8 /* nRF UARTE */
  static char b; b=c; W(U+0x120)=0; W(U+0x544)=(unsigned)&b; W(U+0x548)=1; W(U+8)=1; while(!W(U+0x120));
#elif MODE==9 /* MSPM0 */
  while(W(U+0x1108)&0x80); W(U+0x1120)=c;
#elif MODE==12 /* XMC USIC */
  W(U+0x80)=c;
#elif MODE==13 /* MAX326xx */
  W(U+0x20)=c;
#elif MODE==15 /* nRF54 UARTE (EasyDMA DMA.TX) */
  static char b; b=c; W(U+0x168)=0; W(U+0x73C)=(unsigned)&b; W(U+0x740)=1; W(U+0x50)=1; while(!W(U+0x168));
#elif MODE==16 /* Silicon Labs Series 2 USART: TXDATA */
  W(U+0x3C)=c;
#elif MODE==17 /* Silicon Labs EUSART: TXDATA */
  W(U+0x44)=c;
#elif MODE==18 /* Renesas RA SCI: SSR.TDRE +4, TDR +3 */
  while(!(*(volatile unsigned char*)(U+4)&0x80)); *(volatile unsigned char*)(U+3)=c;
#elif MODE==19 /* XMC1 USIC channel: TCSR.TDV, TBUF[0] */
  while(W(U+0x38)&0x80); W(U+0x80)=c;
#elif MODE==21 /* WinnerMicro W600 UART: FIFO_STATUS TX count +0x1C, TX window +0x20 */
  while(W(U+0x1C)&0x3F); *(volatile unsigned char*)(U+0x20)=c;
#elif MODE==22 /* HC32F460 USART: CR1.TE; SR.TXE b7, DR +4 */
  while(!(W(U)&0x80)); W(U+4)=c;
#elif MODE==23 /* Realtek Ameba UART: LCR 8 bits; LSR +0x14 THRE b5, RB_THR +0x24 */
  while(!(W(U+0x14)&0x20)); W(U+0x24)=c;
#endif
}
void start(void){ INIT; const char*s="OK\n"; while(*s) put(*s++); for(;;); }
"""


class TargetError(RuntimeError):
    pass


@dataclass(frozen=True)
class Plan:
    """What the check needs of a chip file."""
    cpu: str            # the CPU's name in the platform, cpu or cpu0
    code: int           # where the program goes (flash)
    stack: int          # top of the stack (RAM)
    uart: str           # the peripheral's name
    base: int
    mode: int
    init: str


def root() -> Path:
    from .boardkit import chips
    found = chips.platforms_root()
    if found is None:
        raise TargetError("Renode not found (set RENODE_BIN)")
    return found


def stem(part: str) -> str:
    """The file name of a part: STM32L486RG -> stm32l486rg."""
    name = re.sub(r"[^a-z0-9_]", "", part.lower())
    if len(name) < 3:
        raise TargetError(f"{part}: not a part number")
    return name


def file_of(platform: str, base: Path | None = None) -> Path:
    path = (base or root()) / f"{platform.removeprefix('platforms/').removesuffix('.repl')}.repl"
    if not path.is_file():
        raise TargetError(f"{platform}: no such chip file ({path})")
    return path


def unfinished(path: Path) -> str | None:
    """The UNFINISHED line of a chip file, or None."""
    first = path.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0]
    return first if first.startswith(UNFINISHED) else None


def find(part: str) -> dict[str, object]:
    """Everything embeddyn has for a part number."""
    from . import jtag
    from .boardkit import chips
    out: dict[str, object] = {"part": part}
    base = chips.platforms_root()
    if base is not None:
        found = chips.find(part)
        out["chip"] = found[0] if found else None
        out["exact"] = bool(found and found[1])
        wanted = re.sub(r"[^a-z0-9]", "", part.lower())
        hidden = []
        for path in sorted((base / "cpus").rglob("*.repl")):
            name = re.sub(r"[^a-z0-9]", "", path.stem.lower())
            if len(name) >= 5 and (wanted.startswith(name) or name.startswith(wanted)) and unfinished(path):
                hidden.append(path.relative_to(base).with_suffix("").as_posix())
        out["unfinished"] = hidden
        out["relatives"] = relatives(part, base)
    profile = None
    if PROFILES.is_dir():
        wanted = re.sub(r"[^a-z0-9]", "", part.lower())
        names = sorted((p.stem for p in PROFILES.glob("*.json")), key=len, reverse=True)
        profile = next((n for n in names if wanted.startswith(re.sub(r"[^a-z0-9]", "", n.lower())) and len(n) >= 5), None)
    out["profile"] = profile
    out["fpga"] = jtag.known(part)
    return out


def relatives(part: str, base: Path, most: int = 5) -> list[str]:
    """The finished chip files with the longest name in common with the part, the nearest number first: STM32L486 -> l476, l496."""
    wanted = re.sub(r"[^a-z0-9]", "", part.lower())
    scored = []
    for path in sorted((base / "cpus").rglob("*.repl")):
        name = re.sub(r"[^a-z0-9]", "", path.stem.lower())
        common = 0
        while common < min(len(name), len(wanted)) and name[common] == wanted[common]:
            common += 1
        if common >= 5 and not unfinished(path):
            def number(text: str) -> int:
                digits = re.match(r"\d+", text[common:])
                return int(digits[0]) if digits else 0
            scored.append((-common, abs(number(name) - number(wanted)), path.relative_to(base).with_suffix("").as_posix()))
    scored.sort()
    return [platform for score, distance, platform in scored if score == scored[0][0]][:most] if scored else []


def _numbers(text: str) -> dict[str, dict[str, object]]:
    """name -> {model, at, size} of the peripherals of a platform text, the later entries updating the earlier."""
    out: dict[str, dict[str, object]] = {}
    current, inside = None, False
    for line in text.splitlines():
        line = re.sub(r"//.*", "", line).rstrip()
        if inside:                                              # the lines of @ { sysbus 0x10000000; ... }
            where = re.findall(r"\bsysbus\s+(?:<\s*)?(0x[0-9A-Fa-f]+|\d+)", line)
            if where and current is not None:
                current["at"] = max([int(v, 0) for v in where] + [int(current.get("at", 0))])
            inside = "}" not in line
            continue
        head = re.match(r"^([A-Za-z_]\w*)\s*:\s*([\w.]+)?\s*(?:@\s*(.*))?$", line)
        if head:
            current = out.setdefault(head[1], {})
            if head[2]:
                current["model"] = head[2]
            where = re.findall(r"\bsysbus\s+(?:<\s*)?(0x[0-9A-Fa-f]+|\d+)", head[3] or "")
            if where:
                current["at"] = max(int(value, 0) for value in where)     # of { sysbus 0x800000; sysbus 0x20000000 }: the data alias
            inside = "{" in (head[3] or "") and "}" not in (head[3] or "")
            continue
        attribute = re.match(r"^\s+(size|cpuType)\s*:\s*(\S+)", line)
        if attribute and current is not None:
            value = attribute[2].strip('"')
            current[attribute[1]] = int(value, 0) if attribute[1] == "size" else value
    return out


def plan(platform: str, base: Path | None = None) -> Plan:
    """Where the check's program goes and which UART it writes to; TargetError says why a chip cannot be checked so."""
    from .boardkit import chips
    base = base or root()
    path = file_of(platform, base)
    text = chips._text(path, base, set())
    found = _numbers(text)
    cpus = [(name, row) for name, row in found.items() if str(row.get("model", "")).startswith("CPU.")]
    if not cpus:
        raise TargetError("no CPU in the file")
    cpu, row = cpus[0]
    if row.get("model") != "CPU.CortexM":
        raise TargetError(f"the check runs Cortex-M chips; this one has {row.get('model')} (load-only)")
    memories = [(name, r) for name, r in found.items() if str(r.get("model", "")).startswith("Memory.") and "at" in r and "size" in r]
    not_code = r"system|otp|boot|info|factory|data|option|nonmain|flexnvm|header|qpic|fib|xspi|flexspi"
    flash = next((r for kind in (r"flash|program", r"mram|m4mem|code", r"itcm") for name, r in memories
                  if re.search(kind, name, re.I) and not re.search(not_code, name, re.I)), None)
    not_ram = r"flexram|seqram|frcram|pkram|usb|standby|itcm|external|dma|msg|c28"
    ram = next((r for name, r in memories if re.search(r"ram|dtcm|tcm", name, re.I) and not re.search(not_ram, name, re.I)
                and int(r["at"]) >= 0x10000000), None)
    if flash is None or ram is None:
        raise TargetError("no flash and RAM found by name (flash*, *ram*)")
    uarts = [(name, r) for name, r in found.items() if str(r.get("model", "")).split(".")[-1] in UARTS and "at" in r]
    if not uarts:
        kinds = sorted({str(r.get("model")) for r in found.values() if re.search(r"UART|USART|SCI", str(r.get("model", "")))})
        raise TargetError(f"no UART the check can drive ({', '.join(kinds) or 'none'}; it knows {', '.join(UARTS)})")
    def order(item: tuple[str, dict[str, object]]) -> tuple[bool, int, str]:
        number = re.search(r"(\d+)$", item[0])
        return (item[0].lower().startswith("lp"), int(number[1]) if number else 0, item[0])   # a full USART before a low-power one
    name, uart = min(uarts, key=order)
    mode, init = UARTS[str(uart["model"]).split(".")[-1]]
    return Plan(cpu, int(flash["at"]), int(ram["at"]) + min(int(ram["size"]), 0x8000), name, int(uart["at"]), mode, init)


def new(part: str, like: str, *, vendor: str | None = None, flash: int | None = None, ram: int | None = None, copy: bool = False,
        profile: bool = True, base: Path | None = None, profiles: Path = PROFILES) -> list[Path]:
    """A chip file for ``part`` on top of the chip file ``like`` (a platform or a part number), UNFINISHED; returns the files."""
    from .boardkit import chips
    base = base or root()
    if "/" not in like:
        found = chips.find(like)
        if found is None:
            raise TargetError(f"{like}: no chip file (see `target find`)")
        like = found[0]
    like = like.removeprefix("platforms/").removesuffix(".repl")
    source = file_of(like, base)
    if unfinished(source):
        raise TargetError(f"{like} is UNFINISHED itself")
    folder = base / "cpus" / (vendor or source.parent.name)
    target = folder / f"{stem(part)}.repl"
    if target.exists():
        raise TargetError(f"{target} exists")
    sizes = _numbers(source.read_text(encoding="utf-8", errors="replace") if copy else chips._text(source, base, set()))
    changed = []
    for wanted, pattern in ((flash, r"^flash$|^flash0$|^flash_?bank0?$"), (ram, r"^s?ram1?$|^sram_?0$")):
        if wanted is None:
            continue
        name = next((n for n, r in sizes.items() if re.search(pattern, n, re.I) and "size" in r), None)
        if name is None:
            raise TargetError(f"{like} has no memory called like {pattern.strip('^$')} to resize")
        changed.append(f"{name}:\n    size: 0x{wanted:X}\n")
    header = (f"{UNFINISHED}: written by `embeddyn mechatronics target new` from {like}. Check the memory map, the peripherals, their "
              f"interrupts and the pins against the data sheet of {part.upper()}, then `embeddyn mechatronics target check "
              f"cpus/{folder.name}/{target.stem} --finish`.\n")
    if copy:
        body = source.read_text(encoding="utf-8", errors="replace")
        body = re.sub(r'^using\s+"\./', f'using "{source.parent.relative_to(base.parent).as_posix()}/', body, flags=re.M) if folder != source.parent else body
        text = header + body.rstrip() + "\n" + ("\n" + "\n".join(changed) if changed else "")
    else:
        text = header + f'using "{source.relative_to(base.parent).as_posix()}"\n' + ("\n" + "\n".join(changed) if changed else "")
    folder.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    written = [target]
    if profile:
        old = profiles / f"{source.stem}.json"
        mine = profiles / f"{target.stem}.json"
        if old.is_file() and not mine.exists():
            data = json.loads(rename(old.read_text(encoding="utf-8"), source.stem, target.stem))
            data["name"] = target.stem
            data["description"] = f"{UNFINISHED_PROFILE} {data.get('description', '')}"
            mine.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            written.append(mine)
    return written


def rename(text: str, old: str, new: str) -> str:
    """The relative's name where it is the chip's (STM32L476xx, stm32l476.repl), not a part of a longer one (NUCLEO-L476RG)."""
    def swap(match: re.Match[str]) -> str:
        return new.upper() if match[0].isupper() else new
    return re.sub(rf"(?i)(?:(?<![a-z0-9])|(?<=-D)){re.escape(old)}(?=x|[^a-z0-9]|$)", swap, text)     # x: ST's placeholder


def _gcc() -> str | None:
    return os.environ.get("ARM_GCC") or shutil.which("arm-none-eabi-gcc")


def check(platform: str, *, seconds: float = 0.02, base: Path | None = None, renode: str | None = None, timeout: float = 180) -> dict[str, object]:
    """Load the chip file in Renode; on a Cortex-M chip with a UART the check knows, run a program that writes OK through it."""
    from .devboards import renode_executable
    base = base or root()
    path = file_of(platform, base)
    platform = path.relative_to(base).with_suffix("").as_posix()
    renode = renode or renode_executable()
    if renode is None:
        raise TargetError("no Renode (set RENODE_BIN)")
    result: dict[str, object] = {"platform": platform, "loads": False, "ran": None, "ok": False, "note": ""}
    try:
        how = plan(platform, base)
    except TargetError as error:
        how, result["note"] = None, str(error)
    gcc = _gcc()
    if how is not None and gcc is None:
        how, result["note"] = None, "no arm-none-eabi-gcc (set ARM_GCC): load-only"
    with tempfile.TemporaryDirectory(prefix="target-check") as temporary:
        folder = Path(temporary)
        commands = ["mach create", f"machine LoadPlatformDescription @{path}"]
        if how is not None:
            (folder / "hello.c").write_text(HELLO, encoding="utf-8")
            (folder / "start.s").write_text(f'.syntax unified\n.section .text.start,"ax"\n.word 0x{how.stack:X}\n.word _entry+1\n.fill 62,4,0\n'
                                            ".globl _entry\n.thumb_func\n_entry: ldr r0,=start\nbx r0\n.ltorg\n", encoding="utf-8")
            (folder / "link.ld").write_text("ENTRY(_entry)\nSECTIONS{ . = 0x%x; .text : { *(.text.start) *(.text*) *(.rodata*) } . = 0x%x; "
                                            ".bss : { *(.data*) *(.bss*) *(COMMON) } }" % (how.code, how.stack - 0x800), encoding="utf-8")
            built = subprocess.run([gcc, "-mcpu=cortex-m0plus", "-mthumb", "-nostdlib", "-nostartfiles", "-Os", "-ffreestanding",
                                    f"-DU=0x{how.base:X}u", f"-DMODE={how.mode}", f"-DINIT={how.init}", "-T", "link.ld", "start.s", "hello.c",
                                    "-o", "hello.elf", "-Wl,--no-warn-rwx-segments"], cwd=folder, capture_output=True, text=True)
            if built.returncode:
                raise TargetError("the check program does not build: " + built.stderr[-400:])
            out = folder / "uart.txt"
            commands += [f"sysbus LoadELF @{folder / 'hello.elf'}", f"{how.cpu} VectorTableOffset 0x{how.code:X}",
                         f"{how.uart} CreateFileBackend @{out} true", f'emulation RunFor "{seconds}"']
        commands.append("quit")
        done = subprocess.run([renode, "--disable-xwt", "--console", "--hide-log", "-e", "; ".join(commands)], cwd=base.parent,
                              capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        errors = [line for line in (done.stdout + done.stderr).splitlines() if re.search(r"There was an error|Error E\d|Could not|\[ERROR\]", line)]
        result["loads"] = not errors
        result["errors"] = errors[:6]
        if how is not None and not errors:
            got = (folder / "uart.txt").read_bytes() if (folder / "uart.txt").is_file() else b""
            result["ran"] = f"{how.uart} @ 0x{how.base:X}: {got!r}"
            result["ok"] = got == b"OK\n"
        else:
            result["ok"] = how is None and not errors            # load-only: loading is all that is checked
    result["plan"] = how.__dict__ if how is not None else None
    return result


def finish(platform: str, base: Path | None = None, profiles: Path = PROFILES) -> bool:
    """Take the UNFINISHED line away, and the mark from the profile of the same name; False when there was no line."""
    path = file_of(platform, base)
    text = path.read_text(encoding="utf-8")
    if not text.startswith(UNFINISHED):
        return False
    path.write_text(text.split("\n", 1)[1] if "\n" in text else "", encoding="utf-8")
    mine = profiles / f"{path.stem}.json"
    if mine.is_file():
        data = json.loads(mine.read_text(encoding="utf-8"))
        if str(data.get("description", "")).startswith(UNFINISHED_PROFILE):
            data["description"] = data["description"][len(UNFINISHED_PROFILE):].strip()
            mine.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return True
