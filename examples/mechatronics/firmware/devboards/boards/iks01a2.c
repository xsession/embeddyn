/* X-NUCLEO-IKS01A2 on a NUCLEO-L476RG: the five sensors on I2C1 (PB8 SCL / PB9 SDA), read at every blink and
 * printed on the console. Bare metal: the STM32L4 I2C (CR1, CR2, ISR, TXDR, RXDR) and the sensors' registers as in
 * their datasheets (LSM6DSL, LSM303AGR, HTS221 with its calibration, LPS22HB). */
#include "board.h"

#define I2C1 0x40005400u
#define CR1 0x00u
#define CR2 0x04u
#define TIMINGR 0x10u
#define ISR 0x18u
#define ICR 0x1Cu
#define RXDR 0x24u
#define TXDR 0x28u

void board_report(void);
void uart_putc(char c);

static int wait_flag(uint32_t bit)
{
    for (int i = 0; i < 200000; i++) {
        uint32_t isr = REG32(I2C1 + ISR);
        if (isr & (1u << 4)) {                     /* NACKF */
            REG32(I2C1 + ICR) = (1u << 4) | (1u << 5);
            return -1;
        }
        if (isr & bit)
            return 0;
    }
    return -1;
}

static int i2c_write(uint8_t address, uint8_t reg, uint8_t value)
{
    REG32(I2C1 + CR2) = ((uint32_t)address << 1) | (2u << 16) | (1u << 25) | (1u << 13);   /* AUTOEND, START */
    if (wait_flag(1u << 1))                        /* TXIS */
        return -1;
    REG32(I2C1 + TXDR) = reg;
    if (wait_flag(1u << 1))
        return -1;
    REG32(I2C1 + TXDR) = value;
    wait_flag(1u << 5);                            /* STOPF */
    REG32(I2C1 + ICR) = 1u << 5;
    return 0;
}

static int i2c_read(uint8_t address, uint8_t reg, uint8_t *data, int count)
{
    REG32(I2C1 + CR2) = ((uint32_t)address << 1) | (1u << 16) | (1u << 13);                /* 1 byte, START */
    if (wait_flag(1u << 1))
        return -1;
    REG32(I2C1 + TXDR) = reg;
    if (wait_flag(1u << 6))                        /* TC */
        return -1;
    REG32(I2C1 + CR2) = ((uint32_t)address << 1) | ((uint32_t)count << 16) | (1u << 10) | (1u << 25) | (1u << 13);
    for (int i = 0; i < count; i++) {
        if (wait_flag(1u << 2))                    /* RXNE */
            return -1;
        data[i] = (uint8_t)REG32(I2C1 + RXDR);
    }
    wait_flag(1u << 5);
    REG32(I2C1 + ICR) = 1u << 5;
    return 0;
}

static int16_t s16(const uint8_t *p) { return (int16_t)(p[0] | (p[1] << 8)); }

static void put(const char *s)
{
    while (*s)
        uart_putc(*s++);
}

/* a fixed-point number with `decimals` digits after the point */
static void put_fixed(long value, int decimals)
{
    char text[16];
    int i = 15;
    text[i] = 0;
    int negative = value < 0;
    unsigned long v = (unsigned long)(negative ? -value : value);
    for (int d = 0; d < decimals || v || d <= decimals; d++) {
        if (d == decimals && decimals)
            text[--i] = '.';
        text[--i] = (char)('0' + v % 10);
        v /= 10;
        if (d >= decimals && !v)
            break;
    }
    if (negative)
        text[--i] = '-';
    put(text + i);
}

static struct {
    int16_t h0_rh_x2, h1_rh_x2, t0_degc_x8, t1_degc_x8, h0_out, h1_out, t0_out, t1_out;
} hts;

void board_extra_init(void)
{
    REG32(0x4002104Cu) |= 1u << 1;                 /* RCC AHB2ENR: GPIOB */
    REG32(0x40021058u) |= 1u << 21;                /* RCC APB1ENR1: I2C1 */
    REG32(I2C1 + CR1) = 0;
    REG32(I2C1 + TIMINGR) = 0x00303D5Bu;           /* 100 kHz from 4 MHz */
    REG32(I2C1 + CR1) = 1;                         /* PE */
    i2c_write(0x6B, 0x12, 0x44);                   /* LSM6DSL CTRL3_C: BDU, IF_INC */
    i2c_write(0x6B, 0x10, 0x40);                   /* CTRL1_XL: 104 Hz, ±2 g */
    i2c_write(0x6B, 0x11, 0x40);                   /* CTRL2_G: 104 Hz, 245 dps */
    i2c_write(0x19, 0x20, 0x57);                   /* LSM303AGR CTRL_REG1_A: 100 Hz, X/Y/Z */
    i2c_write(0x19, 0x23, 0x88);                   /* CTRL_REG4_A: BDU, high resolution, ±2 g */
    i2c_write(0x1E, 0x60, 0x00);                   /* CFG_REG_A_M: continuous, 10 Hz */
    i2c_write(0x5F, 0x20, 0x85);                   /* HTS221 CTRL_REG1: PD, BDU, 1 Hz */
    i2c_write(0x5D, 0x10, 0x12);                   /* LPS22HB CTRL_REG1: 1 Hz, BDU */
    uint8_t c[16];
    if (i2c_read(0x5F, 0x30 | 0x80, c, 16) == 0) {
        hts.h0_rh_x2 = c[0];
        hts.h1_rh_x2 = c[1];
        hts.t0_degc_x8 = (int16_t)(c[2] | ((c[5] & 3) << 8));
        hts.t1_degc_x8 = (int16_t)(c[3] | ((c[5] & 0xC) << 6));
        hts.h0_out = s16(&c[6]);
        hts.h1_out = s16(&c[10]);
        hts.t0_out = s16(&c[12]);
        hts.t1_out = s16(&c[14]);
    }
}

void board_report(void)
{
    uint8_t b[12], who = 0;
    i2c_read(0x6B, 0x0F, &who, 1);
    if (who != 0x6A) {
        put("IKS01A2: no LSM6DSL on I2C1\r\n");
        return;
    }
    /* HTS221: humidity and temperature through the factory calibration (tenths) */
    if (i2c_read(0x5F, 0x28 | 0x80, b, 4) == 0) {
        long h = s16(&b[0]), t = s16(&b[2]);
        long rh10 = (hts.h1_out != hts.h0_out) ? (hts.h0_rh_x2 * 5L + (h - hts.h0_out) * (hts.h1_rh_x2 - hts.h0_rh_x2) * 5L
                                                 / (hts.h1_out - hts.h0_out)) : 0;
        long t10 = (hts.t1_out != hts.t0_out) ? (hts.t0_degc_x8 * 10L / 8 + (t - hts.t0_out) * (hts.t1_degc_x8 - hts.t0_degc_x8) * 10L
                                                / 8 / (hts.t1_out - hts.t0_out)) : 0;
        put("T ");
        put_fixed(t10, 1);
        put(" C  RH ");
        put_fixed(rh10, 1);
        put(" %");
    }
    /* LPS22HB: pressure (4096 LSB/hPa) */
    if (i2c_read(0x5D, 0x28, b, 5) == 0) {
        long p = (long)(b[0] | (b[1] << 8) | ((uint32_t)b[2] << 16));
        put("  P ");
        put_fixed(p * 10 / 4096, 1);
        put(" hPa");
    }
    /* LSM6DSL: gyro (8.75 mdps/LSB) and accelerometer (0.061 mg/LSB) */
    if (i2c_read(0x6B, 0x22, b, 12) == 0) {
        put("  acc ");
        for (int i = 0; i < 3; i++) {
            put_fixed(s16(&b[6 + 2 * i]) * 61L / 1000, 0);
            put(i < 2 ? "," : " mg  gyro ");
        }
        for (int i = 0; i < 3; i++) {
            put_fixed(s16(&b[2 * i]) * 875L / 100000, 0);
            put(i < 2 ? "," : " dps");
        }
    }
    /* LSM303AGR: accelerometer (high resolution, 1 mg/digit) and magnetometer (1.5 mgauss/LSB) */
    if (i2c_read(0x1E, 0x68, b, 6) == 0) {
        put("  mag ");
        for (int i = 0; i < 3; i++) {
            put_fixed(s16(&b[2 * i]) * 15L / 10, 0);
            put(i < 2 ? "," : " mG");
        }
    }
    if (i2c_read(0x19, 0x28 | 0x80, b, 6) == 0) {
        put("  acc2 ");
        for (int i = 0; i < 3; i++) {
            put_fixed(s16(&b[2 * i]) / 16, 0);
            put(i < 2 ? "," : " mg");
        }
    }
    put("\r\n");
}
