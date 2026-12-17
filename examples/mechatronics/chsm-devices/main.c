/*
 * Runs one device module of CHSM (modules/devices) as it is, on an STM32L476 with I2C1 on PB8/PB9, SPI1 on PA5-PA7
 * with chip select on PA4, and 115200 baud on
 * USART2 (PA2) at the MSI's 4 MHz, and prints its events. The test pairs it with the chip's model in Renode
 * (tests/mechatronics/test_chsm_device_modules.py).
 *
 * Which module runs is the number at CHOICE, written by the test before the start: 0 LTC2471, 1 LM73, 2 SHT30,
 * 3 TMP468, 4 FRAM, 5 DAC8565. On a board, set DEFAULT_MODULE.
 */
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "crf.h"
#include "i2c_master.h"
#include "spi_master.h"
#include "ltc2471.h"
#include "lm73.h"
#include "sht30.h"
#include "tmp468.h"
#include "fram.h"
#include "dac8565.h"

#ifndef DEFAULT_MODULE
#define DEFAULT_MODULE  1U
#endif

#define REG(A)          (*(volatile uint32_t *)(A))
#define REG8(A)         (*(volatile uint8_t *)(A))
#define CHOICE          (&REG(0x10000000))                      /* SRAM2: magic, index, period in ms */
#define CHOICE_MAGIC    0xC4D5DE71U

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

int memcmp(const void *a, const void *b, size_t n)
{
    const uint8_t *x = a, *y = b;
    for (; n; n--, x++, y++) {
        if (*x != *y) {
            return *x - *y;
        }
    }
    return 0;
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
        SPI_DR8 = tx ? tx[i] : 0;
        while (!(SPI_SR & 1U)) {
        }
        uint8_t in = SPI_DR8;
        if (rx) rx[i] = in;
    }
    BSRR(GPIOA) = 1U << 4;
    self->q_pst->put(self->q_pst, &ok);
}

/* --- the state machines ------------------------------------------------------------------------------------------ */

static i2c_driver_if_tst i2c_driver_st = {.start_tx = i2c_start_tx, .start_rx = i2c_start_rx, .stop = i2c_stop, .init = nothing,
                                          .deinit = nothing, .reset_slave_comm = nothing, .reset_periph = nothing};
static spi_driver_if_tst spi_driver_st = {.start = spi_start};

static const cevent_tst *i2c_events_ap[8 + 4], *spi_events_ap[8 + 4], *device_events_ap[16 + 4], *results_ap[8];
static i2c_master_tst   i2c_master_st;
static spi_master_tst   spi_master_st;
static union {chsm_tst super; ltc2471_tst ltc2471; lm73_tst lm73; sht30_tst sht30; tmp468_tst tmp468; fram_tst fram; dac8565_tst dac8565;} device_st;
static cqueue_tst       results_st;
static uint8_t          scan_au8[8];
static uint8_t          pool_au8[16 * 48];
static cpool_tst        pool_st;
static chsm_tst         *machines_ap[] = {(chsm_tst *)&i2c_master_st, (chsm_tst *)&spi_master_st, &device_st.super, NULL};
crf_tst                 crf;

static void put_milli(int32_t v)                                /* thousandths as a decimal number */
{
    put_float((float)v / 1000.0f);
}

static void device_send(chsm_tst *self, const cevent_tst *e_pst)
{
    (void)self;
    switch (e_pst->sig) {
    case SIG_I2C_W_TRANSACTION:
    case SIG_I2C_R_TRANSACTION:
    case SIG_I2C_WR_TRANSACTION:
    case SIG_I2C_RESET_SLAVE_COMM:
        CRF_POST(e_pst, &i2c_master_st);
        return;
    case SIG_SPI_MASTER_TRANSACTION:
        CRF_POST(e_pst, &spi_master_st);
        return;
    case SIG_DAC8565_SUCCESS:
        put("dac8565 written\n");
        break;
    case SIG_DAC8565_FAIL:
        put("dac8565 failed\n");
        break;
    case SIG_LTC2471_SAMPLE:
        put("ltc2471 sample ");
        put_number(((const ltc2471_sample_tst *)e_pst)->sample_u16);
        put("\n");
        break;
    case SIG_LTC2471_ERROR:
        put("ltc2471 error\n");
        break;
    case SIG_LM73_ONLINE:
        put("lm73 online\n");
        break;
    case SIG_LM73_OFFLINE:
        put("lm73 offline\n");
        break;
    case SIG_LM73_TEMP:
        put("lm73 temperature ");
        put_milli(((const lm73_temp_tst *)e_pst)->temp_C_i32);
        put("\n");
        break;
    case SIG_SHT30_ONLINE:
        put("sht30 online\n");
        break;
    case SIG_SHT30_OFFLINE:
        put("sht30 offline\n");
        break;
    case SIG_SHT30_READ_SAMPLE:
        put("sht30 temperature ");
        put_milli(((const sht30_sample_tst *)e_pst)->temp_C_i32);
        put(" humidity ");
        put_milli(((const sht30_sample_tst *)e_pst)->humidity_i32);
        put("\n");
        break;
    case SIG_TMP468_ONLINE:
        put("tmp468 online\n");
        break;
    case SIG_TMP468_OFFLINE:
        put("tmp468 offline\n");
        break;
    case SIG_TMP468_READ_TEMP:
        put("tmp468 remote");
        for (int i = 0; i < TMP468_READ_REG_NUM; i++) {
            put(" ");
            put_float((float)((const tmp468_temp_tst *)e_pst)->temp_C_i32[i] / 100.0f);
        }
        put("\n");
        break;
    default:
        break;
    }
    CRF_GC(e_pst);
}

/* FRAM: one write across the 64 KiB boundary (both I2C addresses of a 1 Mbit part), then reading it back */
static uint8_t  fram_out_au8[300], fram_in_au8[300];
static mem_op_tst fram_write_st = {.super.sig = SIG_MEM_WRITE, .address_u32 = 0xFF80, .buff_pu8 = fram_out_au8, .len_u32 = 300, .q_pst = &results_st};
static mem_op_tst fram_read_st = {.super.sig = SIG_MEM_READ, .address_u32 = 0xFF80, .buff_pu8 = fram_in_au8, .len_u32 = 300, .q_pst = &results_st};

static void fram_results(void)
{
    const cevent_tst *e_pst;

    while ((e_pst = cqueue_get(&results_st)) != NULL) {
        switch (e_pst->sig) {
        case SIG_MEM_WRITE_SUCCESS:
            put("fram written\n");
            CRF_POST(&fram_read_st, &device_st.fram);
            break;
        case SIG_MEM_READ_SUCCESS:
            put(memcmp(fram_out_au8, fram_in_au8, sizeof fram_in_au8) ? "fram read back wrong\n" : "fram read back the same\n");
            break;
        default:
            put("fram failed\n");
            break;
        }
        CRF_GC(e_pst);
    }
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
    SPI_CR1 = (1U << 9) | (1U << 8) | (1U << 2) | (1U << 3) | 1U; /* 1 MHz, software chip select, master, mode 1 */
}

int main(void)
{
    static const cevent_tst tick_1ms_st = {.sig = SIG_SYS_TICK_1ms}, tick_10ms_st = {.sig = SIG_SYS_TICK_10ms};
    uint32_t module = DEFAULT_MODULE, seen = 0;

    if (CHOICE[0] == CHOICE_MAGIC) {
        module = CHOICE[1];
    }
    hardware();
    cpool_init(&pool_st, pool_au8, 48, 16);
    crf_init(&crf, machines_ap, &pool_st, 1);
    cqueue_init(&results_st, results_ap, 8);

    chsm_ctor(&i2c_master_st.super, i2c_master_top, i2c_events_ap, 8, 4);
    i2c_master_st.config_st = (i2c_master_cfg_tst){.driver_pst = &i2c_driver_st, .scan_result_au8 = scan_au8};
    chsm_init(&i2c_master_st.super);
    chsm_ctor(&spi_master_st.super, spi_master_top, spi_events_ap, 8, 4);
    spi_master_st.config_st.driver_pst = &spi_driver_st;
    chsm_init(&spi_master_st.super);

    memset(&device_st, 0, sizeof device_st);
    switch (module) {
    case 0:
        put("module ltc2471\n");
        chsm_ctor(&device_st.super, ltc2471_top, device_events_ap, 16, 4);
        device_st.ltc2471.config_st = (ltc2471_cfg_tst){.address_u8 = 0x14, .read_timeout_ms_u16 = 100};
        break;
    case 2:
        put("module sht30\n");
        chsm_ctor(&device_st.super, sht30_top, device_events_ap, 16, 4);
        device_st.sht30.config_st = (sht30_cfg_tst){.id_u16 = 1, .period_ms_u16 = 200, .max_error_cnt_u16 = 5, .address_u8 = 0x44,
                                                    .reading_timeout = 100};
        break;
    case 3:
        put("module tmp468\n");
        chsm_ctor(&device_st.super, tmp468_top, device_events_ap, 16, 4);
        device_st.tmp468.config_st = (tmp468_cfg_tst){.id_u16 = 1, .temp_period_ms_u16 = 200, .max_error_cnt_u16 = 5, .address_u8 = 0x48};
        break;
    case 4:
        put("module fram\n");
        chsm_ctor(&device_st.super, fram_top, device_events_ap, 16, 4);
        device_st.fram.config_st = (fram_cfg_tst){.address_u8 = 0x50, .chunk_size_u8 = 16, .size_u32 = 128 * 1024};
        for (uint32_t i = 0; i < sizeof fram_out_au8; i++) fram_out_au8[i] = (uint8_t)(i * 7 + 3);
        break;
    case 5:
        put("module dac8565\n");
        chsm_ctor(&device_st.super, dac8565_top, device_events_ap, 16, 4);
        device_st.dac8565.config_st = (dac8565_cfg_tst){.slave_idx_u8 = 0};
        break;
    default:
        put("module lm73\n");
        module = 1;
        chsm_ctor(&device_st.super, lm73_top, device_events_ap, 16, 4);
        device_st.lm73.config_st = (lm73_cfg_tst){.id_u16 = 1, .period_ms_u16 = 200, .max_error_cnt_u16 = 5, .address_u8 = 0x48};
        break;
    }
    device_st.super.send = device_send;
    chsm_init(&device_st.super);
    if (4 == module) CRF_POST(&fram_write_st, &device_st.fram);
    if (5 == module) {                                          /* two sets: the second waits for the first */
        static const uint16_t sets_au16[2][4] = {{0x4000, 0x8000, 0xC000, 0xFFFF}, {0x1000, 0x2000, 0x3000, 0x6000}};
        for (uint32_t n = 0; n < 2; n++) {
            dac8565_outputs_tst *o_pst = CRF_NEW(SIG_DAC8565_OUTPUTS);
            memcpy(o_pst->outputs, sets_au16[n], sizeof o_pst->outputs);
            CRF_POST(o_pst, &device_st.dac8565);
        }
    }

    SYST_RVR = 4000U - 1U;
    SYST_CSR = 7U;

    for (;;) {
        if (seen != ms_u32) {
            seen++;
            CRF_POST(&tick_1ms_st, &device_st.super);
            if (0 == seen % 10U) CRF_POST(&tick_10ms_st, &device_st.super);
        }
        while (CRF_STEP()) {
        }
        fram_results();
        if (seen == ms_u32) {
            __asm__ volatile("wfi");
        }
    }
}
