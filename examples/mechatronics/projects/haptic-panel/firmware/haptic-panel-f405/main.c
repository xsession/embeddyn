/* STM32F405 that shapes a panel of 8 x 8 electroosmotic cells (mechatronics/haptics.py).
 * rows[] is what the high-voltage drivers get: four bits a cell, -7 ... 7, the first cell lowest. On a real board these words go out over SPI
 * to driver chips; here the emulation reads them from memory, which stands for that bus and those chips.
 *   shape 0  flat: every cell is emptied, then let go
 *   shape 1  a wave that runs along x
 *   shape 2  a key of 2 x 2 cells: it gives way when it is pressed hard enough and comes back when the finger leaves
 *   shape 3  the letters C and M, two seconds each */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define USART2 0x40004400u
#define PRESS_MN 1500u                               /* force at which the key gives way, and that at which it comes back */
#define LEAVE_MN 100u

volatile uint32_t rows[8], shape = 1, force_mn, presses;

static const uint8_t letters[2][8] = {{0x3C, 0x42, 0x02, 0x02, 0x02, 0x02, 0x42, 0x3C}, {0x42, 0x66, 0x5A, 0x5A, 0x42, 0x42, 0x42, 0x42}};
static const int8_t bump[16] = {7, 7, 6, 4, 2, 0, -2, -4, -5, -5, -4, -2, 0, 2, 4, 6};

static void put(char c) { while (!(REG(USART2) & (1u << 7))) { } REG(USART2 + 4) = (uint32_t)c; }
static void text(const char *s) { while (*s) put(*s++); }
static void number(uint32_t v) { if (v > 9) number(v / 10); put((char)('0' + v % 10)); }

int main(void)
{
    static const char *const names[] = {"flat", "wave", "key", "letters"};
    uint32_t was = 99, since = 0, down = 0;
    REG(0x40023840) |= 1u << 17;                     /* USART2 */
    REG(USART2 + 0x0C) = (1u << 13) | (1u << 3);
    REG(0xE000E014) = 168000u - 1;                   /* SysTick: 1 ms at 168 MHz */
    REG(0xE000E018) = 0;
    REG(0xE000E010) = 5;
    for (uint32_t ms = 0;;) {
        if (!(REG(0xE000E010) & (1u << 16)))
            continue;
        if (++ms % 20)                               /* a new frame every 20 ms */
            continue;
        uint32_t now = shape > 3 ? 0 : shape;
        if (now != was) {
            text("shape: "); text(names[now]); text("\r\n");
            was = now; since = ms; down = 0;
        }
        if (now == 2) {
            uint32_t f = force_mn;
            if (!down && f > PRESS_MN) { down = 1; presses++; text("press "); number(presses); text(" at "); number(f); text(" mN\r\n"); }
            else if (down && f < LEAVE_MN) down = 0;
        }
        for (uint32_t r = 0; r < 8; r++) {
            uint32_t word = 0;
            for (uint32_t c = 0; c < 8; c++) {
                int32_t v = 0;
                if (now == 0) v = ms - since < 1000 ? -3 : 0;
                else if (now == 1) v = bump[(2 * c + 16 - (ms / 125) % 16) % 16];
                else if (now == 2) v = (r == 3 || r == 4) && (c == 3 || c == 4) ? (down ? -4 : 7) : 0;
                else v = letters[((ms - since) / 2000) % 2][r] >> c & 1 ? 7 : -2;
                word |= ((uint32_t)v & 15u) << (4 * c);
            }
            rows[r] = word;
        }
    }
}
