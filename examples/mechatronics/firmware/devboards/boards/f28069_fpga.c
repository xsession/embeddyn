/* LAUNCHXL-F28069M with a Spartan-6 on SPI-A: the firmware side of examples/mechatronics/fpga/spi_bridge.
 *
 *   GPIO16 SPISIMOA -> spi_mosi      GPIO18 SPICLKA  -> spi_sclk      GPIO25 (input) <- irq
 *   GPIO17 SPISOMIA <- spi_miso      GPIO19 SPISTEA  -> spi_cs_n
 *
 * SPI-A is master, 16 bits a frame, about 500 kHz, clock idle low with data sampled on the rising edge (CLKPOLARITY
 * 0, CLK_PHASE 1: "mode 0"). A frame is {write, address[6:0], data[7:0]}; the answer is {0xA6, register[7:0]}.
 * The program checks the FPGA's identity, then walks one lit LED over the FPGA's eight LEDs and reports on the
 * console (SCI-A). LD2 blinks; LD3 is lit while the FPGA's irq line is high (a button changed). */
#include "board.h"

#define R16(a) (*(volatile unsigned int *)(a))
#define R32(a) (*(volatile unsigned long *)(a))
#define EALLOW __asm(" EALLOW")
#define EDIS __asm(" EDIS")

#define PCLKCR0 0x701C
#define GPAMUX2 0x6F88
#define GPADAT 0x6FC0
#define SPIA 0x7040                                /* SPICCR +0, SPICTL +1, SPISTS +2, SPIBRR +4, RXBUF +7, TXBUF +8 */

enum { FPGA_ID, FPGA_VERSION, FPGA_LED, FPGA_BTN, FPGA_SCRATCH, FPGA_FRAMES, FPGA_TICKS };

#ifndef DELAY
#define DELAY 30000u
#endif

static void put(const char *s)
{
    while (*s) {
        if (*s == '\n')
            uart_putc('\r');
        uart_putc(*s++);
    }
}

static void put_number(unsigned long n)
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

static void put_hex(unsigned int byte)
{
    static const char digits[] = "0123456789ABCDEF";
    put("0x");
    uart_putc(digits[(byte >> 4) & 15]);
    uart_putc(digits[byte & 15]);
}

static void spi_init(void)
{
    EALLOW;
    R16(PCLKCR0) |= 1u << 8;                       /* SPIAENCLK */
    R32(GPAMUX2) = (R32(GPAMUX2) & ~0xFFUL) | 0x55UL;    /* GPIO16-19: SPISIMOA, SPISOMIA, SPICLKA, SPISTEA */
    EDIS;
    R16(SPIA + 0) = 0x000F;                        /* in reset, 16 bits, clock idle low */
    R16(SPIA + 1) = 0x000E;                        /* CLK_PHASE 1, master, transmit enabled */
    R16(SPIA + 4) = 44;                            /* 22.5 MHz / 45 = 500 kHz */
    R16(SPIA + 0) = 0x008F;                        /* out of reset */
}

static unsigned int spi_frame(unsigned int out)
{
    R16(SPIA + 8) = out;
    while (!(R16(SPIA + 2) & 0x40))                /* INT_FLAG: the frame is complete */
        ;
    return R16(SPIA + 7);
}

static unsigned int fpga_read(unsigned int address) { return spi_frame((address & 0x7F) << 8) & 0xFF; }
static void fpga_write(unsigned int address, unsigned int value)
{
    spi_frame(0x8000u | ((address & 0x7F) << 8) | (value & 0xFF));
}
static int fpga_irq(void) { return (int)((R32(GPADAT) >> 25) & 1); }

int main(void)
{
    board_init();
    spi_init();
    put("\nembeddyn FPGA demo on LAUNCHXL-F28069M: Spartan-6 on SPI-A\n");
    unsigned int id = spi_frame(FPGA_ID << 8);     /* the whole answer: 0xA6 and the ID register */
    if (id == 0xA6A6) {
        unsigned int version = fpga_read(FPGA_VERSION);
        put("fpga id 0xA6 version ");
        put_number(version >> 4);
        uart_putc('.');
        put_number(version & 15);
        put("\n");
    } else {
        put("fpga not answering: ");
        put_hex(id >> 8);
        put(" ");
        put_hex(id);
        put("\n");
    }
    fpga_write(FPGA_SCRATCH, 0x5A);
    put(fpga_read(FPGA_SCRATCH) == 0x5A ? "scratch register ok\n" : "scratch register FAILED\n");

    unsigned long count = 0;
    for (;;) {
        unsigned int pattern = 1u << (count & 7);
        led_set(0, (int)(count & 1));
        fpga_write(FPGA_LED, pattern);
        unsigned int leds = fpga_read(FPGA_LED);
        put("blink ");
        put_number(count + 1);
        put(" leds ");
        put_hex(leds);
        if (leds != pattern)
            put(" MISMATCH");
        put(" buttons ");
        put_hex(fpga_read(FPGA_BTN));
        put(" frames ");
        put_number(fpga_read(FPGA_FRAMES));
        put("\n");
        for (volatile unsigned long i = 0; i < DELAY; i++) {
            int irq = fpga_irq();
            led_set(1, irq);
            if (irq) {
                put("irq: buttons ");
                put_hex(fpga_read(FPGA_BTN));      /* reading BTN clears irq */
                put("\n");
            }
        }
        count++;
    }
}
