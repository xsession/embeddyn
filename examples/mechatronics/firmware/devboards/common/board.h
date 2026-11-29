/* What a dev board offers the demo: its LEDs, its user button and a console UART. */
#ifndef DEVBOARD_BOARD_H
#define DEVBOARD_BOARD_H

#include <stdint.h>

#define REG32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define REG16(a) (*(volatile uint16_t *)(uintptr_t)(a))
#define REG8(a)  (*(volatile uint8_t *)(uintptr_t)(a))

extern const char board_name[];
extern const int board_leds;        /* how many LEDs led_set() drives (1 or 2) */
extern const int board_has_button;

void board_init(void);
void led_set(int index, int on);    /* index 0: the blinking LED, 1: the button LED */
int button_pressed(void);           /* 1 while the user button is held */
void uart_putc(char c);

#endif
