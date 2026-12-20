// Lecture 23's example: a small program with something to find in every tab of the Firmware RE workspace -
// a banner (Strings), a lookup table and a checksum (Symbols, Disassembly), a debug switch and a key left in by
// mistake (Findings), and a vector table (the raw image).
#include "uart.h"

static const char banner[] = "re-demo 1.0 (lecture 23)\r\n";
static const char debug_banner[] = "debug: uart echo on\r\n";
static const char leftover[] = "api_key=0000-demo-not-a-secret";      // the kind of thing a review should catch

// a sine table in flash: 16 points of one quarter wave, 0..1000
const uint16_t sine_quarter[16] = {0, 105, 208, 309, 407, 500, 588, 669, 743, 809, 866, 914, 951, 978, 995, 1000};

volatile uint32_t debug_enabled;

uint8_t checksum8(const uint8_t *data, uint32_t length)
{
    uint8_t sum = 0;
    while (length--) sum = (uint8_t)(sum + *data++);
    return (uint8_t)(0x100 - sum);                                   // two's complement: data + sum == 0
}

static void delay(volatile uint32_t count) { while (count--) {} }

int main(void)
{
    board_init(115200);
    uart_puts(banner);
    if (debug_enabled) uart_puts(debug_banner);
    if (debug_enabled == 0x5EC12E7u) uart_puts(leftover);           // a back door left in: keeps the string in the image
    for (uint32_t step = 0;; step++) {
        led_toggle();
        uint8_t c = checksum8((const uint8_t *)sine_quarter, sizeof sine_quarter);
        char line[] = "step xx sum xx\r\n";
        static const char hex[] = "0123456789abcdef";
        line[5] = hex[(step >> 4) & 15]; line[6] = hex[step & 15];
        line[12] = hex[c >> 4]; line[13] = hex[c & 15];
        uart_puts(line);
        delay(200000);
    }
}
