/* STM32F405 (any STM32F4 with these ports): a board that talks to another one over USART1. The same program goes on both.
 * It sends 5 bytes every round, 00 FF 0A and a counter with its complement: not text, so nothing on the way may change them.
 * USART2 tells what came in from the other board. */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define USART1 0x40011000u
#define USART2 0x40004400u

static void put(uint32_t uart, uint32_t c) { while (!(REG(uart) & (1u << 7))) { } REG(uart + 4) = c; }
static void text(const char *s) { while (*s) put(USART2, (uint32_t)*s++); }
static void hex(uint32_t v) { put(USART2, "0123456789ABCDEF"[(v >> 4) & 15]); put(USART2, "0123456789ABCDEF"[v & 15]); }

int main(void)
{
    uint8_t in[5];
    uint32_t have = 0;
    REG(0x40023844) |= 1u << 4;                      /* clocks: USART1, USART2 */
    REG(0x40023840) |= 1u << 17;
    REG(USART1 + 8) = REG(USART2 + 8) = 139;         /* 115200 bit/s from 16 MHz */
    REG(USART1 + 0x0C) = REG(USART2 + 0x0C) = (1u << 13) | (1u << 3) | (1u << 2);
    text("link\r\n");
    for (uint32_t round = 0;; round++) {
        const uint8_t out[5] = { 0x00, 0xFF, 0x0A, (uint8_t)round, (uint8_t)~round };
        for (uint32_t k = 0; k < 5; k++)
            put(USART1, out[k]);
        for (volatile uint32_t wait = 0; wait < 200000; wait++)
            if (REG(USART1) & (1u << 5)) {
                in[have++] = (uint8_t)REG(USART1 + 4);
                if (have == 5) {
                    text("got");
                    for (have = 0; have < 5; have++) { put(USART2, ' '); hex(in[have]); }
                    text("\r\n");
                    have = 0;
                }
            }
    }
}
