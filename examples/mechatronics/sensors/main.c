/*
 * Reads one sensor with the CHSM sensor machine and prints its values: STM32L476, I2C1 on PB8/PB9, SPI1 on
 * PA5/PA6/PA7 with the chip select on PA4, 115200 baud on USART2 (PA2). The clock stays the MSI's 4 MHz.
 *
 * All chips of sensor_chips.h are in the program. Which one is read is the number at CHOICE, which a test writes
 * before the start; on a board, where the RAM holds anything, set DEFAULT_CHIP.
 */
#include <stddef.h>
#include <stdint.h>

#include "sensor.h"
#include "sensor_chips.h"

#ifndef DEFAULT_CHIP
#define DEFAULT_CHIP    0U
#endif

#define REG(A)          (*(volatile uint32_t *)(A))
#define REG8(A)         (*(volatile uint8_t *)(A))
#define CHOICE          (&REG(0x10000000))                      /* SRAM2: magic, index, period in ms */
#define CHOICE_MAGIC    0x5E5051EDU

#define RCC_AHB2ENR     REG(0x4002104C)
#define RCC_APB1ENR1    REG(0x40021058)
#define RCC_APB2ENR     REG(0x40021060)
#define GPIOA           0x48000000U
#define GPIOB           0x48000400U
#define MODER(P)        REG((P) + 0x00)
#define OTYPER(P)       REG((P) + 0x04)
#define PUPDR(P)        REG((P) + 0x0C)
#define BSRR(P)         REG((P) + 0x18)
#define AFR(P, N)       REG((P) + 0x20 + 4 * ((N) / 8))
#define USART2_BRR      REG(0x4000440C)
#define USART2_CR1      REG(0x40004400)
#define USART2_ISR      REG(0x4000441C)
#define USART2_TDR      REG(0x40004428)
#define I2C_CR1         REG(0x40005400)
#define I2C_CR2         REG(0x40005404)
#define I2C_TIMINGR     REG(0x40005410)
#define I2C_ISR         REG(0x40005418)
#define I2C_ICR         REG(0x4000541C)
#define I2C_RXDR        REG(0x40005424)
#define I2C_TXDR        REG(0x40005428)
#define SPI_CR1         REG(0x40013000)
#define SPI_CR2         REG(0x40013004)
#define SPI_SR          REG(0x40013008)
#define SPI_DR8         REG8(0x4001300C)
#define SYST_CSR        REG(0xE000E010)
#define SYST_RVR        REG(0xE000E014)

static volatile uint32_t ms_u32;

void SysTick_Handler(void)
{
    ms_u32++;
}

/* --- the C library's part of it ---------------------------------------------------------------------------------- */

void *memcpy(void *to, const void *from, size_t n)
{
    uint8_t *t = to;
    const uint8_t *f = from;
    while (n--) *t++ = *f++;
    return to;
}

void *memset(void *to, int value, size_t n)
{
    uint8_t *t = to;
    while (n--) *t++ = (uint8_t)value;
    return to;
}

/* CRF's queues: an interrupt must not come in between. */
bool atomic_compare_exchange_u16(atomic_uint16_t *obj, uint16_t *expected, uint16_t desired)
{
    __asm__ volatile("cpsid i");
    bool same = *obj == *expected;
    if (same) {
        *obj = desired;
    } else {
        *expected = *obj;
    }
    __asm__ volatile("cpsie i");
    return same;
}

uint16_t atomic_fetch_add_u16(atomic_uint16_t *obj, uint16_t value)
{
    __asm__ volatile("cpsid i");
    uint16_t old = *obj;
    *obj = (uint16_t)(old + value);
    __asm__ volatile("cpsie i");
    return old;
}

/* --- text -------------------------------------------------------------------------------------------------------- */

static void put(const char *text)
{
    while (*text) {
        while (!(USART2_ISR & (1U << 7))) {
        }
        USART2_TDR = (uint8_t)*text++;
    }
}

static void put_number(uint32_t n)
{
    char digits[11];
    uint8_t i = sizeof(digits) - 1;
    digits[i] = 0;
    do {
        digits[--i] = (char)('0' + n % 10U);
        n /= 10U;
    } while (n);
    put(&digits[i]);
}

/* Four digits after the point; enough of them in front for every value here. */
static void put_float(float v)
{
    if (v != v) {
        put("nan");
        return;
    }
    if (v < 0) {
        put("-");
        v = -v;
    }
    if (v > 4.0e9f) {
        put("big");
        return;
    }
    uint32_t whole = (uint32_t)v;
    uint32_t part = (uint32_t)((v - (float)whole) * 10000.0f + 0.5f);
    if (part >= 10000U) {
        whole++;
        part -= 10000U;
    }
    put_number(whole);
    put(".");
    for (uint32_t d = 1000U; d; d /= 10U) {
        char c[2] = {(char)('0' + part / d % 10U), 0};
        put(c);
    }
}

/* --- the bus drivers behind CHSM's driver interfaces: they wait, which is enough here ---------------------------- */

static void i2c_wait(uint32_t flags)
{
    while (!(I2C_ISR & (flags | (1U << 4)))) {
    }
}

static bool i2c_part(uint8_t address, bool read, uint8_t *data, uint16_t len)
{
    bool begun = false;

    I2C_ICR = 0x38;
    do {
        uint16_t n = len > 255U ? 255U : len;
        uint32_t cr2 = ((uint32_t)address << 1) | ((uint32_t)n << 16) | (read ? 1U << 10 : 0U) | (len > n ? 1U << 24 : 0U);
        I2C_CR2 = cr2 | (begun ? 0U : 1U << 13);
        begun = true;
        for (uint16_t i = 0; i < n; i++) {
            i2c_wait(read ? 1U << 2 : 1U << 1);
            if (I2C_ISR & (1U << 4)) {
                return false;
            }
            if (read) {
                *data++ = (uint8_t)I2C_RXDR;
            } else {
                I2C_TXDR = *data++;
            }
        }
        i2c_wait((1U << 6) | (1U << 7));
        if (I2C_ISR & (1U << 4)) {
            return false;
        }
        len -= n;
    } while (len);
    return true;
}

static void i2c_transfer(i2c_driver_if_tst *self, uint8_t address, bool read, uint8_t *data, uint16_t len)
{
    static const cevent_tst write_ok = {.sig = SIG_I2C_WRITE_SUCCESS}, write_bad = {.sig = SIG_I2C_WRITE_FAIL};
    static const cevent_tst read_ok = {.sig = SIG_I2C_READ_SUCCESS}, read_bad = {.sig = SIG_I2C_READ_FAIL};
    bool ok = i2c_part(address, read, data, len);

    self->status_un.all_u16 = 0;
    self->status_un.bit_st.addr_nack_u16 = !ok;
    self->q_pst->put(self->q_pst, read ? (ok ? &read_ok : &read_bad) : (ok ? &write_ok : &write_bad));
}

static void i2c_start_tx(i2c_driver_if_tst *self, uint8_t address, uint8_t *data, uint16_t len)
{
    i2c_transfer(self, address, false, data, len);
}

static void i2c_start_rx(i2c_driver_if_tst *self, uint8_t address, uint8_t *data, uint16_t len)
{
    i2c_transfer(self, address, true, data, len);
}

static void i2c_stop(i2c_driver_if_tst *self)
{
    if (!self->status_un.bit_st.addr_nack_u16) {                /* after a NACK the hardware has sent it */
        I2C_CR2 |= 1U << 14;
        while (!(I2C_ISR & (1U << 5))) {
        }
    }
    I2C_ICR = 0x38;
}

static void nothing(i2c_driver_if_tst *self)
{
    (void)self;
}

static void spi_start(spi_driver_if_tst *self, uint8_t slave, uint8_t *tx, uint8_t *rx, uint16_t len)
{
    static const cevent_tst ok = {.sig = SIG_SPI_DRIVER_TRANSFER_SUCCESS};

    (void)slave;
    BSRR(GPIOA) = 1U << (4 + 16);
    for (uint16_t i = 0; i < len; i++) {
        SPI_DR8 = tx[i];
        while (!(SPI_SR & 1U)) {
        }
        rx[i] = SPI_DR8;
    }
    BSRR(GPIOA) = 1U << 4;
    self->q_pst->put(self->q_pst, &ok);
}

/* --- the state machines ------------------------------------------------------------------------------------------ */

static i2c_driver_if_tst i2c_driver_st = {.start_tx = i2c_start_tx, .start_rx = i2c_start_rx, .stop = i2c_stop, .init = nothing,
                                          .deinit = nothing, .reset_slave_comm = nothing, .reset_periph = nothing};
static spi_driver_if_tst spi_driver_st = {.start = spi_start};

static const cevent_tst *i2c_events_ap[8 + 4], *spi_events_ap[8 + 4], *sensor_events_ap[16 + 4];
static i2c_master_tst   i2c_master_st;
static spi_master_tst   spi_master_st;
static sensor_tst       sensor_st;
static uint8_t          scan_au8[8];
static uint8_t          buffer_au8[4096];
static uint8_t          pool_au8[256];
static cpool_tst        pool_st;
static chsm_tst         *machines_ap[] = {(chsm_tst *)&i2c_master_st, (chsm_tst *)&spi_master_st, (chsm_tst *)&sensor_st, NULL};
crf_tst                 crf;

static void sensor_send(chsm_tst *self, const cevent_tst *e_pst)
{
    const sensor_tst        *sensor_pst = (const sensor_tst *)self;
    const sensor_chip_tst   *chip_pst = sensor_pst->config_st.chip_pst;

    switch (e_pst->sig) {
    case SIG_I2C_W_TRANSACTION:
    case SIG_I2C_R_TRANSACTION:
    case SIG_I2C_WR_TRANSACTION:
        CRF_POST(e_pst, &i2c_master_st);
        return;
    case SIG_SPI_MASTER_TRANSACTION:
        CRF_POST(e_pst, &spi_master_st);
        return;
    case SIG_SENSOR_ONLINE:
        put(chip_pst->name_pc);
        put(" online\n");
        break;
    case SIG_SENSOR_OFFLINE:
        put(chip_pst->name_pc);
        put(" offline\n");
        break;
    case SIG_SENSOR_VALUES:
        put(chip_pst->name_pc);
        for (uint8_t i = 0; i < chip_pst->channel_cnt_u8; i++) {
            put(i ? ", " : ": ");
            put(chip_pst->channel_ast[i].name_pc);
            put(" ");
            put_float(sensor_pst->value_af32[i]);
            put(" ");
            put(chip_pst->channel_ast[i].unit_pc);
        }
        put("\n");
        break;
    default:
        break;
    }
    CRF_GC(e_pst);
}

static void hardware(void)
{
    RCC_AHB2ENR |= 3U;
    RCC_APB1ENR1 |= (1U << 17) | (1U << 21);
    RCC_APB2ENR |= 1U << 12;
    (void)RCC_APB2ENR;

    MODER(GPIOA) = (MODER(GPIOA) & ~0x0000FF30U) | 0x0000A920U; /* PA2, PA5-7 alternate function, PA4 output */
    BSRR(GPIOA) = 1U << 4;
    AFR(GPIOA, 0) = (AFR(GPIOA, 0) & ~0xFFF00F00U) | 0x55500700U;
    OTYPER(GPIOB) |= 3U << 8;
    PUPDR(GPIOB) = (PUPDR(GPIOB) & ~(0xFU << 16)) | (0x5U << 16);
    AFR(GPIOB, 8) = (AFR(GPIOB, 8) & ~0xFFU) | 0x44U;
    MODER(GPIOB) = (MODER(GPIOB) & ~(0xFU << 16)) | (0xAU << 16);

    USART2_BRR = 35;                                            /* 4 MHz / 115200 */
    USART2_CR1 = (1U << 3) | 1U;

    I2C_TIMINGR = 0x00000E14;                                   /* 4 MHz: about 100 kHz */
    I2C_CR1 = 1U;

    SPI_CR2 = (7U << 8) | (1U << 12);                           /* 8 bits, RXNE with every byte */
    SPI_CR1 = (1U << 9) | (1U << 8) | (1U << 2) | (1U << 3);    /* 1 MHz, software chip select, master */
}

int main(void)
{
    static const cevent_tst tick_st = {.sig = SIG_SYS_TICK_1ms};
    uint32_t chip = DEFAULT_CHIP, period = 500, seen = 0;

    if (CHOICE[0] == CHOICE_MAGIC) {
        chip = CHOICE[1];
        period = CHOICE[2];
    }
    if (chip >= sensor_chip_cnt_u16) {
        chip = DEFAULT_CHIP;
    }

    hardware();
    if (sensor_chips_apst[chip]->spi_mode_u8 & 1U) SPI_CR1 |= 1U;
    if (sensor_chips_apst[chip]->spi_mode_u8 & 2U) SPI_CR1 |= 2U;
    SPI_CR1 |= 1U << 6;

    cpool_init(&pool_st, pool_au8, 16, 16);
    crf_init(&crf, machines_ap, &pool_st, 1);

    chsm_ctor(&i2c_master_st.super, i2c_master_top, i2c_events_ap, 8, 4);
    i2c_master_st.config_st = (i2c_master_cfg_tst){.driver_pst = &i2c_driver_st, .scan_result_au8 = scan_au8};
    chsm_init(&i2c_master_st.super);

    chsm_ctor(&spi_master_st.super, spi_master_top, spi_events_ap, 8, 4);
    spi_master_st.config_st = (spi_master_cfg_tst){.driver_pst = &spi_driver_st};
    chsm_init(&spi_master_st.super);

    chsm_ctor(&sensor_st.super, sensor_top, sensor_events_ap, 16, 4);
    sensor_st.super.send = sensor_send;
    sensor_st.config_st = (sensor_cfg_tst){.chip_pst = sensor_chips_apst[chip], .period_ms_u32 = period,
                                           .buffer_pu8 = buffer_au8, .buffer_size_u16 = sizeof(buffer_au8)};
    chsm_init(&sensor_st.super);

    SYST_RVR = 4000U - 1U;
    SYST_CSR = 7U;

    for (;;) {
        if (seen != ms_u32) {
            seen++;
            CRF_POST(&tick_st, &sensor_st);
        }
        while (CRF_STEP()) {
        }
        if (seen == ms_u32) {
            __asm__ volatile("wfi");
        }
    }
}
