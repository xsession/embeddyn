/* Reset, clocks, pins, serial port and the start of the other processor. */
#include "device.h"

extern uint32_t data_start[], data_end[], data_load[], bss_start[], bss_end[], stack_top[];
volatile uint32_t milliseconds;
int main(void);
void tick_isr(void);
void ssi_isr(void);
void can_isr(void);

static void systick_isr(void) { milliseconds++; }
static void stop(void) { for(;;) { } }          /* the FPGA's watchdog takes the power stages off */

__attribute__((section(".vectors"), used)) static void (*const vectors[16 + 96])(void) = {
    [0 ... 16 + 95] = stop,
    [15] = systick_isr,
    [16 + IRQ_PORTB] = tick_isr,
    [16 + IRQ_SSI0] = ssi_isr,
    [16 + IRQ_CAN0] = can_isr,
};

__attribute__((used)) static void start(void)
{
    uint32_t *to, *from = data_load;
    for(to = data_start; to < data_end;) {
        *to++ = *from++;
    }
    for(to = bss_start; to < bss_end;) {
        *to++ = 0;
    }
    REG(0xE000ED08) = (uint32_t)vectors;
    main();
    stop();
}

__attribute__((section(".entry"), naked, used)) void entry(void)
{
    __asm volatile("ldr sp, =stack_top\n b start");
}

void device_init(void)
{
    REG(IPC + 0x280) = 0xA5A5A5A5;      /* MWRALLOW */
    REG(IPC + 0x104) = 15;              /* 20 MHz x 15 / 2 = 150 MHz for the C28x, */
    REG(IPC + 0x100) = 3;
    REG(IPC + 0x10C) = 0;
    REG(IPC + 0x110) = 1;               /* 75 MHz for the Cortex-M3 */
    REG(0x400FE104) |= 0x11;            /* SSI0, UART0 */
    REG(0x400FE108) |= 0x2003;          /* ports A and B, uDMA */
    REG(0x400FE100) |= 1u << 24;        /* CAN0 */

    REG(0x40004420) |= 0x3F;            /* port A: UART0 on 0-1, SSI0 on 2-5 */
    REG(0x4000452C) = 0x00111111;
    REG(0x4000451C) |= 0x3F;
    REG(PORTB + 0x400) = PB_WD0;        /* direction */
    REG(PORTB + 0x510) = PB_FAULT_N;
    REG(PORTB + 0x534) = PB_WD1;        /* the C28x has this one */
    REG(PORTB + 0x51C) = PB_TICK | PB_FAULT_N | PB_WD0 | PB_WD1;
    REG(0x40005420) |= 0x30;            /* CAN0 on PB4 and PB5 */
    REG(0x4000552C) |= 0x00550000;
    REG(0x4000551C) |= 0x30;

    REG(UART0 + 0x30) = 0;
    REG(UART0 + 0x24) = 40;             /* 115200 */
    REG(UART0 + 0x28) = 44;
    REG(UART0 + 0x2C) = 0x70;
    REG(UART0 + 0x30) = 0x301;

    REG(0xE000E014) = 75000 - 1;        /* SysTick: 1 ms */
    REG(0xE000E018) = 0;
    REG(0xE000ED20) = 0xE0000000;       /* lowest priority */
    REG(0xE000E010) = 7;
}

void start_c28(void)
{
    while((REG(IPC + 0x40) & 0xFFFF) != 2) {    /* its boot ROM is ready */
    }
    REG(IPC + 0x30) = 0x13;             /* start, */
    REG(IPC + 0x44) = 2;                /* from flash */
    REG(IPC + 0x08) = 0x80000001;
    while(REG(IPC + 0x10) & 1) {
    }
}

void print(const char *text)
{
    while(*text) {
        while(REG(UART0 + 0x18) & 0x20) {
        }
        REG(UART0) = (uint8_t)*text++;
    }
}

void print_hex(uint32_t value)
{
    char text[9];
    for(int i = 0; i < 8; i++) {
        text[i] = "0123456789ABCDEF"[value >> (28 - 4 * i) & 15];
    }
    text[8] = 0;
    print(text);
}
