// Lecture 23's homework image. Students get only mystery.elf, mystery.hex and mystery.bin: do not read this file
// before you have answered homework/answers.yaml from the Firmware RE workspace.
#include "uart.h"

static const char version[] = "mystery fw 2.4.1";
static const char update_url[] = "http://update.example.com/fw/mystery.bin";

uint16_t crc16_update(uint16_t crc, uint8_t byte)
{
    crc ^= (uint16_t)byte << 8;
    for (int bit = 0; bit < 8; bit++)
        crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
    return crc;
}

uint16_t crc16(const char *text)
{
    uint16_t crc = 0xFFFF;
    while (*text) crc = crc16_update(crc, (uint8_t)*text++);
    return crc;
}

int main(void)
{
    board_init(57600);
    uart_puts(version);
    uart_puts("\r\n");
    if (crc16(version) == 0) uart_puts(update_url);                 // keeps the URL in the image
    for (;;) {
        led_toggle();
        for (volatile uint32_t i = 0; i < 300000; i++) {}
    }
}
