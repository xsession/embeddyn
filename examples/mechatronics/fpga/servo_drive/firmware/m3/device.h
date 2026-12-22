/* The registers used here (SPRUH22), and the pins. */
#ifndef DEVICE_H
#define DEVICE_H
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))

/* PORTB (GPIO8-15): 0 TICK in, 1 FAULT_N in, 2 WD0 out, 3 WD1, which belongs to the C28x */
#define PORTB 0x40005000u
#define PB_TICK 1u
#define PB_FAULT_N 2u
#define PB_WD0 4u
#define PB_WD1 8u
#define SSI0 0x40008000u        /* PA2 clock, PA3 select, PA4 receive, PA5 transmit */
#define UART0 0x4000C000u
#define CAN0 0x40070000u
#define UDMA 0x400FF000u
#define IPC 0x400FB700u
#define NVIC_ENABLE(n) (REG(0xE000E100u + 4 * ((n) / 32)) = 1u << ((n) % 32))
#define NVIC_PRIORITY(n, p) (*(volatile uint8_t *)(0xE000E400u + (n)) = (uint8_t)((p) << 5))
enum { IRQ_PORTB = 1, IRQ_SSI0 = 7, IRQ_CAN0 = 64 };
static inline uint32_t irq_save(void) { uint32_t m; __asm volatile("mrs %0, primask\n cpsid i" : "=r"(m)); return m; }
static inline void irq_restore(uint32_t m) { __asm volatile("msr primask, %0" : : "r"(m)); }

void device_init(void);         /* clocks, pins, UART; device.c */
void start_c28(void);
void print(const char *text);
void print_hex(uint32_t value);
extern volatile uint32_t milliseconds;

void link_init(void);           /* the FPGA; link.c */
typedef struct {
    int32_t position[2];
    uint32_t inputs, status, ticks, version;
    uint32_t transfers, wrong, overruns, late;  /* good, with a wrong checksum, TICK during a transfer, no answer of the C28x */
    uint32_t trace;
} LinkState;
extern volatile LinkState link;
extern volatile uint32_t link_enable, link_clear, link_trace, link_trace_address, main_alive;

void can_init(uint32_t node);   /* can.c */
typedef struct { uint16_t id; uint8_t length; uint8_t data[8]; } Frame;
int can_receive(Frame *frame);
void can_send(uint16_t id, const void *data, uint32_t length);

typedef struct {                /* the drive; main.c, and canopen.c for the bus */
    uint16_t control, status;
    int32_t target;
    uint32_t speed, acceleration;
    int32_t gear;               /* axis 2 follows axis 1, thousandths */
    int operational;
} Drive;
extern volatile Drive drive;
void canopen_init(uint32_t node);
void canopen_poll(void);
void canopen_emergency(uint16_t code, uint8_t manufacturer);
#endif
