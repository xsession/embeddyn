/* What both programs share: the clock tick, USART2 for text and bxCAN1 for frames, on an STM32L476 at 4 MHz (MSI). */
#ifndef BOARD_H
#define BOARD_H

#include <stdbool.h>
#include <stdint.h>
#include "canopen.h"

extern volatile uint32_t board_ms_u32;

void board_init(void);
void board_put(const char *text);
void board_number(int32_t n);
void board_hex(uint32_t n, uint8_t digits);

/* Runs the node for ever: frames in and out, one tick a millisecond, and the function of the program after each tick. */
void board_run(co_node_tst *node, void (*every_ms)(void));

/* The send function of the node: frames go to the bus, everything else to this function of the program. */
void board_attach(co_node_tst *node, void (*tell)(const cevent_tst *e_pst));

#endif
