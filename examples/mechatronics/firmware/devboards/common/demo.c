/* The dev-board demo: LED 0 blinks and the console counts the blinks; while the user button is held, LED 1 is
 * on (on boards with one LED: LED 0 stays on) and the console says so. Bare metal, no SDK: each board's file
 * gives the few registers it needs (boards/<family>.c). */
#include "board.h"

#ifndef DELAY
#define DELAY 400000u
#endif

static void put(const char *s)
{
    while (*s) {
        if (*s == '\n')
            uart_putc('\r');
        uart_putc(*s++);
    }
}

static void put_number(unsigned n)
{
    char text[11];
    int i = 10;
    text[i] = 0;
    do {
        text[--i] = (char)('0' + n % 10);
        n /= 10;
    } while (n);
    put(text + i);
}

void board_report(void) __attribute__((weak));     /* a board with sensors prints them at every blink */
void board_report(void) {}
void board_extra_init(void) __attribute__((weak));
void board_extra_init(void) {}
extern void board_idle(void) __attribute__((weak)); /* a board that scans a display; called while waiting */

int main(void)
{
    board_init();
    board_extra_init();
    put("\nembeddyn dev-board demo on ");
    put(board_name);
    put(board_has_button ? ": LED blinks, the button lights the other LED\n" : ": LED blinks\n");
    unsigned count = 0;
    int held = 0;
    for (;;) {
        int on = (int)(count & 1u);
        if (!(held && board_leds < 2))
            led_set(0, on);
        if (on) {
            put("blink ");
            put_number(count / 2u + 1u);
            put("\n");
            board_report();
        }
        for (volatile unsigned long i = 0; i < DELAY; i++) {   /* long: 16-bit int on C28x */
            if (board_idle)
                board_idle();
            if (!board_has_button)
                continue;
            int now = button_pressed();
            if (now != held) {
                held = now;
                led_set(board_leds > 1 ? 1 : 0, now);
                put(now ? "button pressed\n" : "button released\n");
            }
        }
        count++;
    }
}
