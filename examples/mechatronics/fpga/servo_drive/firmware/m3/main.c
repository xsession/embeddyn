/* Two-axis servo drive, Cortex-M3 side: the CANopen node and the drive's state machine. The exchange with the FPGA runs in
 * interrupts (link.c), the control loops on the C28x (../c28/main.c). */
#include "device.h"
#include "../shared.h"

enum { NODE = 2 };
enum { DISABLED = 0x40, READY = 0x21, SWITCHED_ON = 0x23, ENABLED = 0x27, FAULT = 0x08 };       /* CiA 402 */
volatile Drive drive = {.status = DISABLED, .speed = 100000, .acceleration = 2000000, .gear = 500};

/* One step of the state machine. Control bits: 0 switch on, 1 voltage, 2 no quick stop, 3 enable, 7 fault reset. A master
 * that only ever sends 000F gets through all the states, one step a call. */
static uint32_t next_state(uint32_t state, uint32_t control, uint32_t faults, int reset)
{
    if(faults && state != FAULT) {
        return FAULT;
    }
    switch(state) {
    case FAULT: return reset && !faults ? DISABLED : FAULT;
    case DISABLED: return (control & 6) == 6 && drive.operational ? READY : DISABLED;
    default:
        if(!drive.operational || (control & 6) != 6) {
            return DISABLED;
        }
        if(!(control & 1)) {
            return READY;
        }
        return state == READY ? SWITCHED_ON : control & 8 ? ENABLED : SWITCHED_ON;
    }
}

static uint16_t emergency_code(uint32_t faults)
{
    return faults & 8 ? 0x9000 : faults & 4 ? 0x8100 : faults & 3 ? 0x6010 : 0x8611;    /* input, link, watchdog, following error */
}

int main(void)
{
    uint32_t state = DISABLED, started = 0, inputs = 0, control = 0;
    device_init();
    print("\r\nservo drive 1.0: Cortex-M3 up\r\n");
    start_c28();
    print("C28x started\r\n");
    link_init();
    canopen_init(NODE);
    for(;;) {
        main_alive = 1;
        canopen_poll();
        if(!started) {                  /* the FPGA was alone until now: its watchdogs have tripped */
            if(link.transfers > 8 && (link.status & 0xF7) == 0) {
                started = 1;
                print("FPGA version ");
                print_hex(link.version);
                print(", exchange runs\r\n");
            } else {
                static uint32_t cleared;
                if(link.transfers - cleared > 4) {
                    cleared = link.transfers;
                    link_clear = 1;
                }
                continue;
            }
        }
        uint32_t faults = (link.status & 0xFF) | (REPLY->status >> 8 & 3) << 4;
        uint32_t now = link.inputs, asked = drive.control;
        int reset = (now & ~inputs & 1) || (asked & ~control & 0x80);   /* DIN0 or the control word, on the edge */
        inputs = now;
        control = asked;
        if(state == FAULT && reset) {   /* clear first; the state follows when the FPGA agrees */
            uint32_t mark = link.transfers;
            link_clear = 1;
            while(link.transfers - mark < 4) {
                main_alive = 1;
            }
            faults = (link.status & 0xFF) | (REPLY->status >> 8 & 3) << 4;
        }
        uint32_t next = next_state(state, asked, faults, reset);
        if(next != state) {
            print("state ");
            print_hex(next);
            print("\r\n");
            if(next == FAULT) {
                canopen_emergency(emergency_code(faults), (uint8_t)faults);
            } else if(state == FAULT) {
                canopen_emergency(0, 0);
            }
            state = next;
        }
        link_enable = state == ENABLED ? 3 : 0;
        drive.status = (uint16_t)(0x0200 | state | ((state & 0x0F) && state != FAULT ? 0x10 : 0)
            | (state == ENABLED && (REPLY->status & 3) == 3 ? 0x0400 : 0));
    }
}
