/* The exchange with the FPGA, 20000 times a second: TICK starts a transfer of 16 words by DMA; when it is complete the
 * positions go to the C28x, and what it answers goes into the transfer after. hdl/servo_core.v has the words. */
#include "device.h"
#include "../shared.h"

enum { WORDS = 16, RX = 10, TX = 11 };          /* uDMA channels of SSI0 */
volatile LinkState link;
volatile uint32_t link_enable, link_clear, link_trace, link_trace_address, main_alive;
static uint16_t sent[WORDS], received[WORDS];
static uint32_t channels[256] __attribute__((aligned(1024)));
static uint16_t crc_table[256];
static volatile int busy;
static uint32_t request;

static uint16_t crc(const uint16_t *words, int count)
{
    uint32_t sum = 0xFFFF;
    while(count--) {
        uint32_t word = *words++;
        sum = (sum << 8 ^ crc_table[(sum >> 8 ^ word >> 8) & 0xFF]) & 0xFFFF;
        sum = (sum << 8 ^ crc_table[(sum >> 8 ^ word) & 0xFF]) & 0xFFFF;
    }
    return (uint16_t)sum;
}

void link_init(void)
{
    for(uint32_t i = 0; i < 256; i++) {
        uint32_t value = i << 8;
        for(int bit = 0; bit < 8; bit++) {
            value = value << 1 ^ (value & 0x8000 ? 0x1021 : 0);
        }
        crc_table[i] = (uint16_t)value;
    }
    REG(SSI0 + 0x04) = 0;
    REG(SSI0 + 0x10) = 10;              /* 75 MHz / 10 */
    REG(SSI0 + 0x00) = 0x8F;            /* 16 bits, mode 1: the select line stays low from word to word */
    REG(SSI0 + 0x24) = 3;               /* DMA both ways */
    REG(SSI0 + 0x04) = 2;
    REG(UDMA + 0x04) = 1;
    REG(UDMA + 0x08) = (uint32_t)channels;
    channels[4 * RX + 0] = SSI0 + 8;
    channels[4 * RX + 1] = (uint32_t)&received[WORDS - 1];
    channels[4 * TX + 0] = (uint32_t)&sent[WORDS - 1];
    channels[4 * TX + 1] = SSI0 + 8;

    REG(PORTB + 0x404) = 0;             /* TICK: rising edge */
    REG(PORTB + 0x40C) = PB_TICK;
    REG(PORTB + 0x41C) = PB_TICK;
    REG(PORTB + 0x410) = PB_TICK;
    NVIC_PRIORITY(IRQ_PORTB, 0);
    NVIC_PRIORITY(IRQ_SSI0, 0);
    NVIC_ENABLE(IRQ_PORTB);
    NVIC_ENABLE(IRQ_SSI0);
}

void tick_isr(void)
{
    static uint32_t divider, voltage[2];
    REG(PORTB + 0x41C) = PB_TICK;
    if(busy) {
        link.overruns++;
        return;
    }
    uint32_t answer = REPLY->end;
    if(answer == REPLY->begin && answer == request) {
        voltage[0] = (uint32_t)REPLY->voltage[0];
        voltage[1] = (uint32_t)REPLY->voltage[1];
    } else {
        link.late++;                    /* once more with the voltage of the last period */
    }
    sent[0] = 0xA55A;
    sent[1] = (uint16_t)request;
    sent[2] = (uint16_t)(0x5C00 | (link_enable & 3) | (link_clear ? 4 : 0) | (link_trace ? 8 : 0));
    sent[3] = link_enable & 1 ? (uint16_t)voltage[0] : 0;
    sent[4] = link_enable & 2 ? (uint16_t)voltage[1] : 0;
    sent[5] = 0x7FFF;
    sent[6] = (uint16_t)link_trace_address;
    sent[7] = (uint16_t)drive.operational;
    sent[15] = crc(sent, 15);
    link_clear = 0;

    busy = 1;
    channels[4 * RX + 2] = 1u << 30 | 1u << 28 | 3u << 26 | 1u << 24 | 2u << 14 | (WORDS - 1) << 4 | 1;
    channels[4 * TX + 2] = 3u << 30 | 1u << 28 | 1u << 26 | 1u << 24 | 2u << 14 | (WORDS - 1) << 4 | 1;
    REG(UDMA + 0x28) = 1u << RX | 1u << TX;

    if(++divider >= 8 && main_alive) {  /* the main loop and this interrupt both have to run */
        divider = 0;
        main_alive = 0;
        REG(PORTB + 4 * PB_WD0) ^= PB_WD0;
    }
}

void ssi_isr(void)
{
    REG(UDMA + 0x504) = 1u << RX | 1u << TX;
    if(!busy || REG(UDMA + 0x28) & 1u << RX) {
        return;                         /* sent, but not all received yet */
    }
    busy = 0;
    if(received[0] != 0x5AA5 || crc(received, 15) != received[15]) {
        link.wrong++;
        return;
    }
    link.transfers++;
    link.status = received[2];
    link.ticks = received[3];
    link.position[0] = (int32_t)((uint32_t)received[4] << 16 | received[5]);
    link.position[1] = (int32_t)((uint32_t)received[6] << 16 | received[7]);
    link.inputs = received[10];
    link.trace = (uint32_t)received[12] << 16 | received[13];
    link.version = received[14];

    REQUEST->begin = ++request;
    REQUEST->position[0] = link.position[0];
    REQUEST->position[1] = link.position[1];
    REQUEST->target[0] = drive.target;
    REQUEST->target[1] = drive.target / 1000 * drive.gear + drive.target % 1000 * drive.gear / 1000;
    REQUEST->speed = drive.speed;
    REQUEST->acceleration = drive.acceleration;
    REQUEST->enabled = received[2] >> 8 & 3;
    REQUEST->end = request;
    REG(IPC + 0x08) = 1;
}
