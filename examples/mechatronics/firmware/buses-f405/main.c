/* STM32F405: both CAN controllers and a MAX6675 thermocouple converter on SPI1 (chip select PA4), told on USART2.
 * Nothing of it is on a board file: it is the program for chips and CAN buses added in the Lab (attach.py).
 * CAN1 sends 0x101 and CAN2 0x202 with a counter every round; what either receives comes out on the console. */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(a))
#define GPIOA 0x40020000u
#define SPI1 0x40013000u
#define USART2 0x40004400u
#define CAN1 0x40006400u
#define CAN2 0x40006800u

static void put(char c) { while (!(REG(USART2) & (1u << 7))) { } REG(USART2 + 4) = (uint32_t)c; }
static void text(const char *s) { while (*s) put(*s++); }
static void number(uint32_t v) { if (v > 9) number(v / 10); put((char)('0' + v % 10)); }
static void hex(uint32_t v, int digits) { while (digits--) put("0123456789ABCDEF"[(v >> (4 * digits)) & 15]); }

static void can_start(uint32_t can)
{
    REG(can) = 1;                                    /* INRQ, awake */
    while (!(REG(can + 4) & 1)) { }
    REG(can + 0x1C) = 0x001C0002;                    /* 14 quanta */
    REG(can) = 0;
    while (REG(can + 4) & 1) { }
}

static void can_filters(void)                        /* one that lets all through for each: 0 of CAN1, 14 of CAN2 */
{
    REG(CAN1 + 0x200) = 1u | (14u << 8);
    REG(CAN1 + 0x20C) |= 1u | (1u << 14);
    REG(CAN1 + 0x240) = 0;
    REG(CAN1 + 0x244) = 0;
    REG(CAN1 + 0x240 + 8 * 14) = 0;
    REG(CAN1 + 0x244 + 8 * 14) = 0;
    REG(CAN1 + 0x21C) |= 1u | (1u << 14);
    REG(CAN1 + 0x200) = 14u << 8;
}

static void can_send(uint32_t can, uint32_t id, uint32_t value)
{
    REG(can + 0x184) = 1;
    REG(can + 0x188) = value;
    REG(can + 0x180) = (id << 21) | 1u;
}

static void can_told(uint32_t can, const char *name)
{
    if (!(REG(can + 0x0C) & 3))
        return;
    text(name); text(" got "); hex(REG(can + 0x1B0) >> 21, 3); put(' '); hex(REG(can + 0x1B8) & 0xFF, 2); text("\r\n");
    REG(can + 0x0C) = 1u << 5;
}

static uint32_t spi_byte(void)
{
    REG(SPI1 + 0x0C) = 0;
    while (!(REG(SPI1 + 8) & 1)) { }
    return REG(SPI1 + 0x0C) & 0xFF;
}

int main(void)
{
    REG(0x40023830) |= 1;                            /* clocks: port A; SPI1; USART2, CAN1, CAN2 */
    REG(0x40023844) |= 1u << 12;
    REG(0x40023840) |= (1u << 17) | (1u << 25) | (1u << 26);
    REG(USART2 + 0x0C) = (1u << 13) | (1u << 3);
    REG(GPIOA + 0x18) = 1u << 4;
    REG(GPIOA) = (REG(GPIOA) & ~(3u << 8)) | (1u << 8);
    REG(SPI1) = (1u << 2) | (3u << 3) | (1u << 9) | (1u << 8) | (1u << 6);
    can_start(CAN1);
    can_start(CAN2);
    can_filters();
    text("buses\r\n");
    for (uint32_t round = 0;; round++) {
        if (round % 8 == 7) {                        /* it needs 0.17 s in peace for a conversion: a read stops the running one */
            REG(GPIOA + 0x18) = 1u << 20;            /* select, 16 bits, let go */
            uint32_t raw = spi_byte() << 8;
            raw |= spi_byte();
            REG(GPIOA + 0x18) = 1u << 4;
            text("probe "); number((raw >> 3) / 4); text(" C\r\n");
        }
        can_send(CAN1, 0x101, round & 0xFF);
        can_send(CAN2, 0x202, round & 0xFF);
        for (volatile uint32_t wait = 0; wait < 300000; wait++)
            if (!(wait & 1023)) { can_told(CAN1, "can1"); can_told(CAN2, "can2"); }
    }
}
