#!/usr/bin/env python3
"""Write the component catalogue of what OpenOCD and openFPGALoader can program or debug.

The two tools carry their own device tables. This script reads them from the submodule
sources and writes ``embeddyn/local/assets/programmer-targets.json``, which the component
store loads next to ``components.csv``:

* ``fpga``: openFPGALoader's JTAG identification table (``src/utils/part.hpp``) and
  OpenOCD's ``tcl/fpga`` and ``tcl/cpld`` configurations.
* ``memory``: openFPGALoader's SPI flash table (``src/protocols/spiFlashdb.hpp``) and
  OpenOCD's SPI NOR / FRAM table (``src/flash/nor/spi.c``) and NAND table
  (``src/flash/nand/core.c``).
* ``mcu``: one entry per OpenOCD target configuration (``tcl/target``). A configuration
  usually covers a family, not one part number.

A chip both tools know becomes one entry that names both. Run it again after updating a
submodule:

    python3 tools/programmer_catalog.py            # writes the file
    python3 tools/programmer_catalog.py --check    # fails when the file is out of date
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOADER = ROOT / "externals" / "openFPGALoader"
OPENOCD = ROOT / "externals" / "openocd"
OUTPUT = ROOT / "embeddyn" / "local" / "assets" / "programmer-targets.json"
TIER = "programming_target"

VENDORS = {"anlogic": "Anlogic", "altera": "Intel (Altera)", "xilinx": "AMD (Xilinx)", "lattice": "Lattice",
           "gowin": "Gowin", "efinix": "Efinix", "colognechip": "Cologne Chip", "cologne chip": "Cologne Chip",
           "microsemi": "Microchip (Microsemi)", "ice40": "Lattice", "gatemate": "Cologne Chip"}
# Leading words of OpenOCD's SPI flash names.
FLASH_VENDORS = {"st": "STMicroelectronics", "sp": "Spansion", "cyp": "Cypress", "atmel": "Atmel", "ato": "ATO",
                 "mac": "Macronix", "mic": "Micron", "win": "Winbond", "gd": "GigaDevice", "issi": "ISSI",
                 "sst": "SST", "fu": "Fujitsu", "cyp/rohm": "Cypress / ROHM", "rohm": "ROHM", "adesto": "Adesto",
                 "eon": "EON", "esmt": "ESMT", "amic": "AMIC", "xtx": "XTX", "boya": "Boya", "zbit": "Zbit",
                 "puya": "Puya", "fm": "Fudan", "ite": "ITE", "micron": "Micron", "winbond": "Winbond",
                 "gigadevice": "GigaDevice", "macronix": "Macronix", "infineon": "Infineon", "everspin": "Everspin"}
# Leading part of a target configuration name. Longest match wins; anything else is "Various".
TARGET_VENDORS = [
    ("stm32", "STMicroelectronics"), ("stm8", "STMicroelectronics"), ("str", "STMicroelectronics"),
    ("spear", "STMicroelectronics"), ("st7", "STMicroelectronics"), ("stellaris", "Texas Instruments"),
    ("bluenrg", "STMicroelectronics"), ("at91", "Microchip (Atmel)"), ("at32ap", "Microchip (Atmel)"),
    ("atsam", "Microchip (Atmel)"), ("atmega", "Microchip (Atmel)"), ("avr", "Microchip (Atmel)"),
    ("sam", "Microchip (Atmel)"), ("pic", "Microchip"), ("mchp", "Microchip"), ("lan", "Microchip"),
    ("lpc", "NXP"), ("imx", "NXP"), ("kinetis", "NXP"), ("k1", "NXP"), ("k40", "NXP"), ("k60", "NXP"),
    ("ke", "NXP"), ("kl", "NXP"), ("kx", "NXP"), ("ls1", "NXP"), ("lsch", "NXP"), ("mc13", "NXP"),
    ("mdr", "Milandr"), ("qn908", "NXP"), ("nhs", "NXP"), ("s32", "NXP"), ("vybrid", "NXP"), ("qoriq", "NXP"),
    ("max32", "Analog Devices (Maxim)"), ("max7", "Analog Devices (Maxim)"), ("maxim", "Analog Devices (Maxim)"),
    ("adsp", "Analog Devices"), ("aduc", "Analog Devices"), ("bcm", "Broadcom"), ("esp", "Espressif"),
    ("renesas", "Renesas"), ("rz", "Renesas"), ("r7", "Renesas"), ("xtensa", "Cadence (Xtensa)"),
    ("samsung", "Samsung"), ("exynos", "Samsung"), ("s3c", "Samsung"), ("s5p", "Samsung"), ("bl", "Bouffalo Lab"),
    ("netl", "Netlogic"), ("fm", "Fujitsu / Cypress"), ("mb9", "Fujitsu / Cypress"), ("psoc", "Infineon (Cypress)"),
    ("cy", "Infineon (Cypress)"), ("xmc", "Infineon"), ("tle", "Infineon"), ("infineon", "Infineon"),
    ("c100", "Mindspeed"), ("atheros", "Qualcomm Atheros"), ("ar7", "Qualcomm Atheros"), ("qca", "Qualcomm Atheros"),
    ("qualcomm", "Qualcomm"), ("vd_", "Xilinx / test"), ("snps", "Synopsys"), ("rk", "Rockchip"),
    ("pxa", "Marvell"), ("armada", "Marvell"), ("feroceon", "Marvell"), ("dragonite", "Marvell"),
    ("88", "Marvell"), ("orion", "Marvell"), ("hilscher", "Hilscher"), ("dsp", "NXP / TI"),
    ("tmpa", "Toshiba"), ("tmpm", "Toshiba"), ("rp2", "Raspberry Pi"), ("quark", "Intel"), ("numicro", "Nuvoton"),
    ("nuc", "Nuvoton"), ("npcx", "Nuvoton"), ("m0", "Nuvoton"), ("hi3", "HiSilicon"), ("hi6", "HiSilicon"),
    ("em3", "Silicon Labs"), ("efm32", "Silicon Labs"), ("efr32", "Silicon Labs"), ("silabs", "Silicon Labs"),
    ("sim3", "Silicon Labs"), ("ampere", "Ampere"), ("altera", "Intel (Altera)"), ("allwinner", "Allwinner"),
    ("sun", "Allwinner"), ("zynq", "AMD (Xilinx)"), ("xilinx", "AMD (Xilinx)"), ("xmos", "XMOS"),
    ("tnetc", "Texas Instruments"), ("ti_", "Texas Instruments"), ("ti-", "Texas Instruments"),
    ("cc", "Texas Instruments"), ("msp", "Texas Instruments"), ("omap", "Texas Instruments"),
    ("am", "Texas Instruments"), ("davinci", "Texas Instruments"), ("dm", "Texas Instruments"),
    ("tms", "Texas Instruments"), ("lm3", "Texas Instruments"), ("lm4", "Texas Instruments"),
    ("icepick", "Texas Instruments"), ("c6", "Texas Instruments"), ("swm", "Synwit"),
    ("spacemit", "SpacemiT"), ("sharp", "Sharp"), ("rtl", "Realtek"), ("rsl", "onsemi"), ("nordic", "Nordic"),
    ("nrf", "Nordic"), ("gd32", "GigaDevice"), ("air", "Luat"), ("artery", "Artery"), ("at32", "Artery"),
    ("ch32", "WCH"), ("wch", "WCH"), ("gap", "GreenWaves"), ("fe310", "SiFive"), ("sifive", "SiFive"),
    ("k210", "Kendryte"), ("hpm", "HPMicro"), ("mm32", "MindMotion"), ("apm32", "Geehy"), ("geehy", "Geehy"),
    ("ath79", "Qualcomm Atheros"), ("mips", "MIPS"), ("or1k", "OpenRISC"), ("epc", "Cirrus Logic"),
    ("ep9", "Cirrus Logic"), ("cs35", "Cirrus Logic"), ("faux", "OpenOCD test"), ("ixp", "Intel"),
    ("u8500", "ST-Ericsson"), ("is5", "Intersil"), ("gp326", "Generalplus"), ("w600", "WinnerMicro"),
    ("smp8", "Sigma Designs"), ("ngultra", "NanoXplore"), ("eos", "QuickLogic"), ("ke0", "NXP"),
    ("stm", "STMicroelectronics"), ("lpc", "NXP"), ("thunder", "Marvell (Cavium)"), ("oct", "Marvell (Cavium)"),
    ("to", "Toshiba"), ("ht32", "Holtek"), ("w7", "Nuvoton"), ("nds", "Andes"), ("andes", "Andes"),
    ("arm_", "Arm"), ("cortex", "Arm"), ("uc", "Infineon"), ("aurix", "Infineon"), ("mt7", "MediaTek"),
    ("bm", "Broadcom"), ("cavium", "Marvell (Cavium)"), ("cn9", "Marvell"), ("lx2", "NXP"), ("mpfs", "Microchip"),
    ("ks869", "Microchip (Micrel)"), ("esi32", "EnSilica"), ("alphascale", "AlphaScale"),
    ("readme", ""), ("test", ""), ("swj", ""),
]
TARGET_FOLDERS = {"artery": "Artery", "geehy": "Geehy", "gigadevice": "GigaDevice", "hpmicro": "HPMicro",
                  "infineon": "Infineon", "marvell": "Marvell", "microchip": "Microchip", "nordic": "Nordic", "nxp": "NXP",
                  "qualcomm": "Qualcomm", "silabs": "Silicon Labs", "st": "STMicroelectronics", "ti": "Texas Instruments"}
SKIP_TARGETS = re.compile(r"(^|/)(swj-dp|readme|test_.*|.*_common|.*-common|jtag-dp|swd-dp|.*_dpm|icepick)$", re.I)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def size_text(size: int) -> str:
    for unit, scale in (("GiB", 1 << 30), ("MiB", 1 << 20), ("KiB", 1 << 10)):
        if size >= scale and size % scale == 0:
            return f"{size // scale} {unit}"
    return f"{size} B"


class Catalogue:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict] = {}

    def add(self, kind: str, model: str, vendor: str, bus: str, tool: str, **facts) -> None:
        key = (kind, slug(model))
        if not key[1]:
            return
        item = self.items.setdefault(key, {"id": key[1], "kind": kind, "model": model, "vendor": vendor, "tier": TIER,
                                           "bus": bus, "class": "", "metadata": {"tools": []}})
        if item["vendor"] in ("Various", "") and vendor:
            item["vendor"] = vendor
        meta = item["metadata"]
        if tool not in meta["tools"]:
            meta["tools"].append(tool)
        for name, value in facts.items():
            if value in (None, "", []):
                continue
            if isinstance(value, list):
                meta[name] = sorted(set(meta.get(name, [])) | set(value))
            else:
                meta.setdefault(name, value)

    def result(self) -> dict:
        items = sorted(self.items.values(), key=lambda item: (item["kind"], item["vendor"].lower(), item["model"].lower()))
        rank = {}
        for item in items:
            rank[item["kind"]] = item["rank"] = rank.get(item["kind"], 0) + 1
            item["metadata"]["tools"].sort()
            item["metadata"]["source"] = "programmer-targets"
        return {"generator": "tools/programmer_catalog.py", "components": items}


def loader_fpgas(catalogue: Catalogue) -> None:
    text = (LOADER / "src" / "utils" / "part.hpp").read_text(encoding="utf-8", errors="replace")
    table = text[text.index("fpga_list"):]
    table = table[:table.index("\n};")]
    for code, maker, family, model, length in re.findall(
            r'\{\s*(0x[0-9a-fA-F]+)\s*,\s*\{\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*(\d+)\s*\}\s*\}', table):
        # "A/B" names two parts with one code; a short tail ("XCZU9EG/EV") is a suffix, not a part.
        parts = [part.strip() for part in model.split("/") if part.strip()]
        for name in (parts if all(len(part) >= 5 for part in parts) else [model.strip()]):
            catalogue.add("fpga", name, VENDORS.get(maker.lower(), maker.title()), "jtag", "openFPGALoader",
                          family=family, idcodes=[f"0x{int(code, 16):08x}"], ir_length=int(length))


def loader_flash(catalogue: Catalogue) -> None:
    text = (LOADER / "src" / "protocols" / "spiFlashdb.hpp").read_text(encoding="utf-8", errors="replace")
    table = text[text.index("flash_list"):]
    for code, body in re.findall(r"\{\s*(0x[0-9a-fA-F]+)\s*,\s*\{(.*?)\}\s*\}\s*,", table, re.S):
        field = lambda name: re.search(rf'\.{name}\s*=\s*"?([^",\n]+)"?', body)
        maker, model, sectors = field("manufacturer"), field("model"), field("nr_sector")
        if not (maker and model):
            continue
        size = int(sectors[1], 0) * 65536 if sectors else 0
        vendor = maker[1].strip()
        vendor = FLASH_VENDORS.get(vendor.lower(), vendor if vendor != vendor.lower() else vendor.title())
        catalogue.add("memory", model[1].strip(), vendor, "spi", "openFPGALoader", type="SPI NOR flash",
                      jedec_ids=[f"0x{int(code, 16):06x}"], size_bytes=size or None, size=size_text(size) if size else None)


def openocd_spi(catalogue: Catalogue) -> None:
    text = (OPENOCD / "src" / "flash" / "nor" / "spi.c").read_text(encoding="utf-8", errors="replace")
    for macro, name, rest in re.findall(r'\b(FLASH_ID|FRAM_ID)\(\s*"([^"]+)"\s*,([^)]*)\)', text):
        numbers = [int(value, 0) for value in re.findall(r"0x[0-9a-fA-F]+|\b\d+\b", rest)]
        maker, _, model = name.partition(" ")
        if not model:
            maker, model = "", name
        code, size = (numbers[5], numbers[-1]) if macro == "FLASH_ID" and len(numbers) >= 9 else (numbers[3], numbers[-1])
        catalogue.add("memory", model.upper(), FLASH_VENDORS.get(maker.lower(), maker.upper() or "Various"), "spi", "OpenOCD",
                      type="SPI NOR flash" if macro == "FLASH_ID" else "SPI FRAM", device_ids=[f"0x{code:08x}"],
                      size_bytes=size, size=size_text(size))


def openocd_nand(catalogue: Catalogue) -> None:
    text = (OPENOCD / "src" / "flash" / "nand" / "core.c").read_text(encoding="utf-8", errors="replace")
    makers = {name: label for name, label in re.findall(r'\{\s*(NAND_MFR_\w+)\s*,\s*"([^"]+)"\s*\}', text)}
    table = text[text.index("nand_flash_ids"):text.index("nand_manuf_ids")]
    for maker, code, megabytes, name in re.findall(
            r'\{\s*(\w+)\s*,\s*(0x[0-9a-fA-F]+)\s*,\s*\d+\s*,\s*(\d+)\s*,[^"}]*"([^"]+)"\s*\}', table, re.S):
        size = int(megabytes) << 20
        # A generic entry is known by its identification byte only: say so in the name.
        model = name if maker in makers else f"{name} (ID 0x{int(code, 16):02x})"
        catalogue.add("memory", model, makers.get(maker, "Various"), "nand", "OpenOCD", type="NAND flash",
                      device_ids=[f"0x{int(code, 16):02x}"], size_bytes=size, size=size_text(size))


def openocd_logic(catalogue: Catalogue) -> None:
    for folder in ("fpga", "cpld"):
        for path in sorted((OPENOCD / "tcl" / folder).glob("*.cfg")):
            name = path.stem
            if name in ("altera_common_init", "jtagspi", "xilinx-dna", "xilinx-xadc"):
                continue
            maker, _, model = re.split(r"[-_]", name, maxsplit=1)[0], "", re.split(r"[-_]", name, maxsplit=1)[-1]
            text = path.read_text(encoding="utf-8", errors="replace")
            codes = sorted({f"0x{int(code, 16):08x}" for code in re.findall(r"-expected-id\s+(0x[0-9a-fA-F]+)", text)})
            catalogue.add("fpga", model.upper().replace("_", " "), VENDORS.get(maker.lower(), maker.title()), "jtag", "OpenOCD",
                          family="CPLD or configuration memory" if folder == "cpld" else "FPGA family",
                          openocd_config=f"{folder}/{path.name}", idcodes=codes[:64])


def openocd_targets(catalogue: Catalogue) -> None:
    base = OPENOCD / "tcl" / "target"
    for path in sorted(base.rglob("*.cfg")):
        relative = path.relative_to(base).with_suffix("").as_posix()
        if SKIP_TARGETS.search(relative) or "#U" in relative or not relative.isascii():
            continue
        name = path.stem
        vendor = TARGET_FOLDERS.get(relative.split("/")[0]) if "/" in relative else None
        vendor = vendor or next((label for prefix, label in sorted(TARGET_VENDORS, key=lambda pair: -len(pair[0]))
                                 if name.lower().startswith(prefix)), "Various")
        if vendor == "":
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        transports = []
        if re.search(r"\bswj_newdap\b|\bswd\b|hla_swd|dapdirect_swd", text):
            transports.append("swd")
        if re.search(r"\bjtag newtap\b|\bswj_newdap\b|\bjtag\b", text):
            transports.append("jtag")
        flash = sorted(set(re.findall(r"flash bank \S+ (\w+)", text)))
        cores = sorted(set(re.findall(r"target create \S+ (\w+)", text)))
        catalogue.add("mcu", name, vendor, "+".join(transports) or "jtag", "OpenOCD", openocd_config=f"target/{relative}.cfg",
                      flash_drivers=flash, target_types=cores)


def loader_misc(catalogue: Catalogue) -> None:
    text = (LOADER / "src" / "utils" / "part.hpp").read_text(encoding="utf-8", errors="replace")
    if "misc_dev_list" not in text:
        return
    table = text[text.index("misc_dev_list"):]
    table = table[:table.index("};")]
    for code, name, length in re.findall(r'\{\s*(0x[0-9a-fA-F]+)\s*,\s*\{\s*"([^"]+)"\s*,\s*(\d+)\s*\}\s*\}', table):
        if "dummy" in name.lower():
            continue
        catalogue.add("mcu", name.strip(), "Arm" if name.upper().startswith("ARM") else "GigaDevice", "jtag", "openFPGALoader",
                      idcodes=[f"0x{int(code, 16):08x}"], ir_length=int(length), note="recognised in a JTAG chain, not programmed")


def build() -> str:
    catalogue = Catalogue()
    for step in (loader_fpgas, openocd_logic, loader_flash, openocd_spi, openocd_nand, openocd_targets, loader_misc):
        step(catalogue)
    return json.dumps(catalogue.result(), indent=1, sort_keys=True) + "\n"


def main() -> int:
    text = build()
    if "--check" in sys.argv[1:]:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != text:
            print(f"{OUTPUT.relative_to(ROOT)} is out of date: run tools/programmer_catalog.py")
            return 1
        return 0
    OUTPUT.write_text(text, encoding="utf-8")
    counts: dict[str, int] = {}
    for item in json.loads(text)["components"]:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    print(f"{OUTPUT.relative_to(ROOT)}: " + ", ".join(f"{count} {kind}" for kind, count in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
