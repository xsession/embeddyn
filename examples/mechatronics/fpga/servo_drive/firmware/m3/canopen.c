/* A small CANopen node: NMT, heartbeat, an SDO server (expedited and segmented reads), one RPDO, two TPDOs on SYNC, EMCY. */
#include "device.h"

typedef struct {
    uint16_t index;
    uint8_t size, writable;             /* size 0: text */
    volatile const void *value;
} Object;

static const uint32_t device_type = 0x00020192;         /* CiA 402 servo drive */
static const uint32_t vendor;                           /* 0: none */
static volatile uint16_t heartbeat_ms = 1000;
static uint8_t error_register;
static const Object objects[] = {
    {0x1000, 4, 0, &device_type}, {0x1001, 1, 0, &error_register}, {0x1008, 0, 0, "Two-axis servo drive example"},
    {0x100A, 0, 0, "1.0"}, {0x1017, 2, 1, &heartbeat_ms}, {0x1018, 4, 0, &vendor},
    {0x6040, 2, 1, &drive.control}, {0x6041, 2, 0, &drive.status}, {0x6064, 4, 0, &link.position[0]},
    {0x607A, 4, 1, &drive.target}, {0x6081, 4, 1, &drive.speed}, {0x6083, 4, 1, &drive.acceleration},
    {0x2100, 4, 1, &drive.gear}, {0x2101, 4, 0, &link.transfers}, {0x2102, 4, 0, &link.wrong}, {0x2103, 4, 0, &link.version},
    {0x2104, 4, 0, &link.overruns}, {0x2105, 4, 0, &link.late},
    {0x2110, 4, 1, &link_trace}, {0x2111, 4, 1, &link_trace_address}, {0x2112, 4, 0, &link.trace},
};
static uint32_t node, heartbeat_at, state = 0x7F;       /* 5 operational, 4 stopped, 7F pre-operational */
static const char *segment;
static uint8_t toggle;

static uint32_t get32(const uint8_t *p) { return p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
static void put32(uint8_t *p, uint32_t v) { for(int i = 0; i < 4; i++) { p[i] = (uint8_t)(v >> 8 * i); } }

static void set_state(uint32_t next)
{
    state = next;
    drive.operational = next == 5;
}

static void heartbeat(uint8_t value)
{
    can_send((uint16_t)(0x700 + node), &value, 1);
    heartbeat_at = milliseconds;
}

void canopen_init(uint32_t id)
{
    node = id;
    can_init(id);
    heartbeat(0);                       /* boot-up */
}

void canopen_emergency(uint16_t code, uint8_t manufacturer)
{
    uint8_t data[8] = {(uint8_t)code, (uint8_t)(code >> 8), 0, manufacturer};
    data[2] = error_register = code ? 0x81 : 0;
    can_send((uint16_t)(0x080 + node), data, 8);
}

static void sdo(const uint8_t *in)
{
    uint8_t out[8] = {0, in[1], in[2], in[3]};
    uint32_t index = in[1] | (uint32_t)in[2] << 8, command = in[0] >> 5, abort = 0x06020000;    /* no such object */
    if(command == 3) {                  /* next segment of a text */
        uint32_t count = 0;
        for(int i = 1; i < 8; i++) {
            out[i] = 0;
        }
        if(!segment || (in[0] >> 4 & 1) != toggle) {
            abort = 0x05030000;
        } else {
            while(count < 7 && *segment) {
                out[1 + count++] = (uint8_t)*segment++;
            }
            out[0] = (uint8_t)(toggle << 4 | (7 - count) << 1 | (*segment ? 0 : 1));
            toggle ^= 1;
            if(!*segment) {
                segment = 0;
            }
            abort = 0;
        }
    } else for(uint32_t i = 0; i < sizeof objects / sizeof *objects; i++) {
        const Object *object = &objects[i];
        if(object->index != index) {
            continue;
        }
        if(in[3] && !(index == 0x1018 && in[3] == 1)) {
            abort = 0x06090011;         /* no such subindex */
        } else if(command == 2 && object->size == 0) {
            uint32_t length = 0;
            segment = (const char *)object->value;
            toggle = 0;
            while(segment[length]) {
                length++;
            }
            out[0] = 0x41;
            put32(out + 4, length);
            abort = 0;
        } else if(command == 2) {
            uint32_t value = object->size == 4 ? *(volatile const uint32_t *)object->value :
                object->size == 2 ? *(volatile const uint16_t *)object->value : *(volatile const uint8_t *)object->value;
            out[0] = (uint8_t)(0x43 | (4 - object->size) << 2);
            put32(out + 4, value);
            abort = 0;
        } else if(command == 1 && (in[0] & 2)) {
            uint32_t size = in[0] & 1 ? 4 - (in[0] >> 2 & 3) : object->size;
            if(!object->writable) {
                abort = 0x06010002;
            } else if(size != object->size) {
                abort = 0x06070010;
            } else {
                if(size == 4) {
                    *(volatile uint32_t *)object->value = get32(in + 4);
                } else {
                    *(volatile uint16_t *)object->value = (uint16_t)get32(in + 4);
                }
                out[0] = 0x60;
                abort = 0;
            }
        }
        break;
    }
    if(abort) {
        out[0] = 0x80;
        put32(out + 4, abort);
    }
    can_send((uint16_t)(0x580 + node), out, 8);
}

void canopen_poll(void)
{
    Frame frame;
    while(can_receive(&frame)) {
        if(frame.id == 0 && frame.length >= 2 && (frame.data[1] == 0 || frame.data[1] == node)) {
            switch(frame.data[0]) {
            case 0x01: set_state(5); break;
            case 0x02: set_state(4); break;
            case 0x80: set_state(0x7F); break;
            case 0x81: case 0x82: set_state(0x7F); heartbeat(0); break;
            }
        } else if(frame.id == 0x600 + node && frame.length == 8 && state != 4) {
            sdo(frame.data);
        } else if(frame.id == 0x200 + node && frame.length >= 6 && state == 5) {
            drive.target = (int32_t)get32(frame.data);
            drive.control = (uint16_t)(frame.data[4] | frame.data[5] << 8);
        } else if(frame.id == 0x080 && state == 5) {
            uint8_t data[8] = {(uint8_t)drive.status, (uint8_t)(drive.status >> 8)};
            put32(data + 2, (uint32_t)link.position[0]);
            can_send((uint16_t)(0x180 + node), data, 6);
            put32(data, (uint32_t)link.position[1]);
            data[4] = (uint8_t)link.inputs;
            data[5] = (uint8_t)link.status;
            can_send((uint16_t)(0x280 + node), data, 6);
        }
    }
    if(heartbeat_ms && milliseconds - heartbeat_at >= heartbeat_ms) {
        heartbeat((uint8_t)state);
    }
}
