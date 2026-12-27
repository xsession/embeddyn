"""Firmware of an STM32F405 that talks to two FPGAs, each on an SPI controller of its own with a pin as its chip select: real programs on both sides."""
import shutil
import subprocess

import pytest

from embeddyn.mechatronics.boardkit import chips, emulations
from embeddyn.mechatronics.devboards import EXAMPLES, renode_executable

SOURCE = r"""
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
#define GPIOA 0x40020000u
#define GPIOB 0x40020400u
#define SPI1 0x40013000u
#define SPI2 0x40003800u
#define USART2 0x40004400u
static void put(char c) { while (!(REG(USART2) & 128)) { } REG(USART2 + 4) = (uint32_t)c; }
static void text(const char *s) { while (*s) put(*s++); }
static void hex(uint32_t v) { put("0123456789ABCDEF"[v >> 4 & 15]); put("0123456789ABCDEF"[v & 15]); }
static uint32_t byte(uint32_t spi, uint32_t v) { REG(spi + 12) = v; while (!(REG(spi + 8) & 1)) { } return REG(spi + 12) & 255; }
static uint32_t frame(uint32_t spi, uint32_t port, uint32_t pin, uint32_t first, uint32_t second)
{
    REG(port + 0x18) = 1u << (pin + 16);
    byte(spi, first);
    uint32_t got = byte(spi, second);
    REG(port + 0x18) = 1u << pin;
    return got;
}
static void one(const char *name, uint32_t spi, uint32_t port, uint32_t pin, uint32_t led)
{
    text(name); text(" id "); hex(frame(spi, port, pin, 0x00, 0));
    frame(spi, port, pin, 0x82, led);
    text(" led "); hex(frame(spi, port, pin, 0x02, 0));
    text(" frames "); hex(frame(spi, port, pin, 0x05, 0)); text("\r\n");
}
int main(void)
{
    REG(0x40023830) |= 3; REG(0x40023844) |= 1u << 12; REG(0x40023840) |= (1u << 17) | (1u << 14);
    REG(USART2 + 12) = (1u << 13) | (1u << 3);
    REG(GPIOA + 0x18) = 1u << 4; REG(GPIOB + 0x18) = 1u << 12;
    REG(GPIOA) = (REG(GPIOA) & ~(3u << 8)) | (1u << 8);
    REG(GPIOB) = (REG(GPIOB) & ~(3u << 24)) | (1u << 24);
    REG(SPI1) = REG(SPI2) = (1u << 2) | (3u << 3) | (1u << 9) | (1u << 8) | (1u << 6);
    one("first", SPI1, GPIOA, 4, 0x5A);
    one("second", SPI2, GPIOB, 12, 0x81);
    for (;;) { }
}
"""
GCC = shutil.which("arm-none-eabi-gcc")


@pytest.mark.skipif(renode_executable() is None or GCC is None, reason="needs Renode and arm-none-eabi-gcc")
def test_an_stm32_exchanges_frames_with_two_fpgas(tmp_path):
    from embeddyn.mechatronics import fpga
    design = EXAMPLES / "fpga" / "spi_bridge" / "design.json"
    missing = [tool for tool, place in fpga.tools(fpga.load(design)).items() if not place]
    if missing:
        pytest.skip(f"needs {missing}")
    common = EXAMPLES / "firmware" / "devboards" / "common"
    (tmp_path / "main.c").write_text(SOURCE)
    (tmp_path / "link.ld").write_text((EXAMPLES / "firmware" / "buses-f405" / "link.ld").read_text())
    (tmp_path / "bin").mkdir()                                       # as in the Makefiles of the examples: the assembler and the linker of this compiler
    for tool in ("as", "ld"):
        (tmp_path / "bin" / tool).symlink_to(shutil.which(f"arm-none-eabi-{tool}"))
    done = subprocess.run([GCC, "-Bbin/", "-mcpu=cortex-m4", "-mthumb", "-Os", "-ffreestanding", "-nostdlib", "-nostartfiles", f"-L{common}", "-T", "link.ld", "-o", "two.elf", str(common / "startup.c"), "main.c", "-lgcc"], cwd=tmp_path, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    first, second = (emulations.fpga_signals(fpga.load(design), name, k) for k, name in enumerate(("one_", "two_")))
    doc = {"id": "two_fpgas", "name": "Two FPGAs", "platform": chips.find("STM32F405")[0], "firmware": str(tmp_path / "two.elf"), "uarts": [{"name": "console", "peripheral": "usart2"}], "signals": first + second,
           "fpga": {"design": str(design), "controller": "spi1", "select": "PA4"}, "fpga_more": [{"design": str(design), "controller": "spi2", "select": "PB12"}]}
    seen = emulations.trial(doc, 0.2)
    assert seen["ok"], seen
    text = " ".join(seen["console"])
    assert "first id A6 led 5A frames 03" in text and "second id A6 led 81 frames 03" in text, seen
    leds = {n: [int(str(seen["values"][f"{n}_led{k}"]), 0) for k in range(8)] for n in ("one", "two")}
    assert leds == {"one": [0, 1, 0, 1, 1, 0, 1, 0], "two": [1, 0, 0, 0, 0, 0, 0, 1]}
