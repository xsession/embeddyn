/* The CAN device board of the EK-LM3S2965 and EK-LM3S8962 kits (LM3S2110): its own program, not the shared demo.
 * Plays the part TI's quickstart game expects at the other end of the CAN cable (250 kbit/s, 11-bit identifiers):
 *   sends    0x10  {0x10 pressed | 0x11 released, 0 up | 1 down}    the volume buttons, PF0 and PF1 (active low)
 *   receives 0x12  {level; bit 7: flash once}                       the status LED, PF2
 *   receives 0x20  {1}  and answers  0x21  {version, 4 bytes}
 */
#include "board.h"

#define GPIOD 0x40007000u
#define GPIOF 0x40025000u
#define CAN0 0x40040000u
#define SYSTICK 0xE000E010u

enum { OBJ_BUTTON = 1, OBJ_LED, OBJ_ANSWER, OBJ_COMMAND };

/* the IF1 registers */
#define CRQ REG32(CAN0 + 0x20u)
#define CMSK REG32(CAN0 + 0x24u)
#define ARB1 REG32(CAN0 + 0x30u)
#define ARB2 REG32(CAN0 + 0x34u)
#define MCTL REG32(CAN0 + 0x38u)
#define DATA(k) REG32(CAN0 + 0x3Cu + 4u * (k))

static void transfer(unsigned object)
{
    CRQ = object;
    while (CRQ & 0x8000u) {
    }
}

static void listen(unsigned object, unsigned id)
{
    CMSK = 0xB0u;                                   /* write arbitration and control */
    ARB1 = 0;
    ARB2 = 0x8000u | (id << 2);                     /* MSGVAL, receive */
    MCTL = 0x0088u;                                 /* EOB, 8 bytes */
    transfer(object);
}

static void send(unsigned object, unsigned id, const uint8_t *data, unsigned length)
{
    CMSK = 0xB7u;                                   /* arbitration, control, TXRQST, data */
    ARB1 = 0;
    ARB2 = 0xA000u | (id << 2);                     /* MSGVAL, transmit */
    for (unsigned k = 0; k < (length + 1) / 2; k++) {
        DATA(k) = data[2 * k] | (2 * k + 1 < length ? (uint32_t)data[2 * k + 1] << 8 : 0);
    }
    MCTL = 0x0180u | length;                        /* TXRQST, EOB */
    transfer(object);
}

/* The first byte of a message that arrived, or -1. */
static int received(unsigned object)
{
    if (!(REG32(CAN0 + 0x120u) & (1u << (object - 1)))) {
        return -1;
    }
    CMSK = 0x1Fu;                                   /* read control and data, clear NEWDAT and INTPND */
    transfer(object);
    return (int)(DATA(0) & 0xFFu);
}

int main(void)
{
    static const uint8_t version[4] = {1, 0, 0, 0};
    unsigned stable = 3, last = 3, same = 0;
    int flash = -1;

    REG32(0x400FE060u) &= ~1u;                      /* RCC: start the main oscillator... */
    for (volatile int i = 0; i < 20000; i++) {
    }
    REG32(0x400FE060u) = 0x00002B82u;               /* ...and run from its 8 MHz crystal, no PLL */
    REG32(0x400FE100u) |= 1u << 24;                 /* RCGC0: CAN0 */
    REG32(0x400FE108u) |= (1u << 3) | (1u << 5);    /* RCGC2: GPIOD, GPIOF */
    for (volatile int i = 0; i < 10; i++) {
    }
    REG32(GPIOD + 0x420u) |= 3u;                    /* PD0, PD1: CAN0RX, CAN0TX */
    REG32(GPIOD + 0x51Cu) |= 3u;
    REG32(GPIOF + 0x400u) |= 1u << 2;               /* PF2 out */
    REG32(GPIOF + 0x510u) |= 3u;                    /* PF0, PF1 pull-ups */
    REG32(GPIOF + 0x51Cu) |= 7u;

    REG32(CAN0 + 0x00u) = 0x41u;                    /* INIT, CCE */
    REG32(CAN0 + 0x0Cu) = 0x1443u;                  /* 8 MHz / 4 / (1 + 5 + 2) = 250 kbit/s */
    CMSK = 0xA0u;                                   /* the objects start out invalid */
    ARB1 = ARB2 = 0;
    for (unsigned k = 1; k <= 32; k++) {
        transfer(k);
    }
    listen(OBJ_LED, 0x12);
    listen(OBJ_COMMAND, 0x20);
    REG32(CAN0 + 0x00u) = 0;

    REG32(SYSTICK + 4u) = 80000u - 1u;              /* 10 ms */
    REG32(SYSTICK + 8u) = 0;
    REG32(SYSTICK + 0u) = 7u;
    __asm volatile("cpsid i");                      /* the tick only wakes the loop */

    for (;;) {
        while (!(REG32(SYSTICK) & (1u << 16))) {    /* COUNTFLAG */
            __asm volatile("wfi");
        }
        REG32(0xE000ED04u) = 1u << 25;              /* ICSR: clear the pending tick */

        unsigned now = REG32(GPIOF + (3u << 2));
        same = now == last ? same + 1 : 0;
        last = now;
        if (same == 4) {                            /* 40 ms unchanged */
            for (unsigned button = 0; button < 2; button++) {
                if ((now ^ stable) & (1u << button)) {
                    uint8_t event[2] = {(now >> button) & 1u ? 0x11 : 0x10, (uint8_t)button};
                    while (REG32(CAN0 + 0x100u) & (1u << (OBJ_BUTTON - 1))) {    /* the last one is still going out */
                    }
                    send(OBJ_BUTTON, 0x10, event, 2);
                }
            }
            stable = now;
        }

        if (flash == 0) {
            REG32(GPIOF + (4u << 2)) = 0;
        }
        if (flash >= 0) {
            flash--;
        }
        int level = received(OBJ_LED);
        if (level >= 0) {
            REG32(GPIOF + (4u << 2)) = (level & 0x7F) ? 4u : 0;
            flash = (level & 0x80) ? 10 : -1;
        }
        if (received(OBJ_COMMAND) == 1) {
            send(OBJ_ANSWER, 0x21, version, sizeof version);
        }
    }
}
