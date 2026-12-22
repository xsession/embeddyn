/* CAN0 at 500 kbit/s: four message objects receive into a queue, four send. */
#include "device.h"

enum { QUEUE = 16 };
static Frame queue[QUEUE];
static volatile uint32_t head, tail;

static void wait(uint32_t interface) { while(REG(interface) & 0x8000) { } }

static void receive_object(uint32_t number, uint32_t id)
{
    REG(CAN0 + 0x10C) = 1u << 7 | 1u << 10 | 8;         /* one object, interrupt */
    REG(CAN0 + 0x108) = 1u << 31 | id << 18;
    REG(CAN0 + 0x100) = 0xF30000 | number;              /* write arbitration, control and data */
    wait(CAN0 + 0x100);
}

void can_init(uint32_t node)
{
    REG(CAN0) = 0x41;                                   /* stop, open the bit timing */
    REG(CAN0 + 0x0C) = 2u << 12 | 10u << 8 | 1u << 6 | 9;   /* 75 MHz / 10 / (1 + 11 + 3) */
    receive_object(1, 0x000);
    receive_object(2, 0x080);
    receive_object(3, 0x600 + node);
    receive_object(4, 0x200 + node);
    REG(CAN0) = 0x02;                                   /* run, interrupt line 0 */
    NVIC_PRIORITY(IRQ_CAN0, 2);
    NVIC_ENABLE(IRQ_CAN0);
}

void can_isr(void)
{
    uint32_t number;
    while((number = REG(CAN0 + 0x10) & 0xFFFF) != 0) {
        if(number > 32) {
            (void)REG(CAN0 + 0x04);                     /* reading the status takes it back */
            continue;
        }
        REG(CAN0 + 0x120) = 0x7F0000 | number;          /* read, new data and interrupt off */
        wait(CAN0 + 0x120);
        if(head - tail < QUEUE) {
            Frame *frame = &queue[head % QUEUE];
            uint32_t a = REG(CAN0 + 0x130), b = REG(CAN0 + 0x134), length = REG(CAN0 + 0x12C) & 15;
            frame->id = REG(CAN0 + 0x128) >> 18 & 0x7FF;
            frame->length = (uint8_t)(length > 8 ? 8 : length);
            for(int i = 0; i < 4; i++) {
                frame->data[i] = (uint8_t)(a >> 8 * i);
                frame->data[4 + i] = (uint8_t)(b >> 8 * i);
            }
            head++;
        }
    }
}

int can_receive(Frame *frame)
{
    if(head == tail) {
        return 0;
    }
    *frame = queue[tail % QUEUE];
    tail++;
    return 1;
}

void can_send(uint16_t id, const void *data, uint32_t length)
{
    static uint32_t next;
    const uint8_t *bytes = data;
    uint32_t number = 5 + next++ % 4, words[2] = {0, 0}, since = milliseconds;
    while(REG(CAN0 + 0x88) & 1u << (number - 1)) {      /* the object's last frame is still waiting */
        if(milliseconds - since > 2) {
            return;                                     /* nobody on the bus */
        }
    }
    for(uint32_t i = 0; i < length; i++) {
        words[i / 4] |= (uint32_t)bytes[i] << 8 * (i % 4);
    }
    REG(CAN0 + 0x110) = words[0];
    REG(CAN0 + 0x114) = words[1];
    REG(CAN0 + 0x10C) = 1u << 7 | 1u << 8 | length;
    REG(CAN0 + 0x108) = 1u << 31 | 1u << 29 | (uint32_t)id << 18;
    REG(CAN0 + 0x100) = 0xF70000 | number;
    wait(CAN0 + 0x100);
}
