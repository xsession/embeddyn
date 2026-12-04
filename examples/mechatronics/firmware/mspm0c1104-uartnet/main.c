/*
 * main.c - mspm0c1104-uartnet: one firmware for every node of a multi-drop UART network (MSPM0C1104).
 *
 * All nodes share one line (UART0, PA17 TX / PA18 RX, 115200 8N1): what one node sends, every other node
 * receives, like RS-485. The same binary runs on every node; its address comes from the node configuration
 * word at the end of flash (NODE_ID_ADDR: id in bits 0-7, the network's node count in bits 16-31), which
 * production programming (or embeddyn's network script) writes per node. Node 1 is the master, every other
 * node a slave.
 *
 * Frame:  0x7E | dst | src | len | payload[len] | crc8      (CRC-8 poly 0x07 over dst..payload; dst 0xFF: all)
 *   POLL    0x01 [seq]                         master -> slave
 *   STATUS  0x81 [seq, version, uptime_s lo/hi, frames lo/hi, crc_errors]   slave -> master
 *   SUMMARY 0x02 [cycle lo/hi, answered, missing, version, retries, crc_errors]   master -> all, each round
 *
 * The master polls node 2..count in turn, waits REPLY_MS for each answer (one retry), then sends a SUMMARY.
 * Slaves answer only a POLL addressed to them, so the line never has two talkers. Between frames every node sleeps (WFI):
 * the UART receive interrupt and, on the master, a 1 ms SysTick wake it. LED1 toggles on every frame a node
 * sends.
 */
#include "pin_config.h"
#include "ti_msp_dl_config.h"

#define FW_VERSION    1u                              /* bump it, build, `uartnet deploy`: every node runs it */
#define NODE_ID_ADDR  0x00003FF8u                     /* last flash words: node configuration */
#define NODES         124u                            /* network size when the configuration word has none */
#define REPLY_MS      4u                              /* slave answer timeout */
#define MASTER        1u
#define BROADCAST     0xFFu
#define SOF           0x7Eu
#define MAX_PAYLOAD   12u

enum { CMD_POLL = 0x01, CMD_SUMMARY = 0x02, CMD_STATUS = 0x81 };

static uint8_t node_id;
static uint8_t nodes = NODES;
static volatile uint32_t ms;                          /* master: SysTick milliseconds */
static volatile uint32_t frames_ok, crc_errors;

/* one received frame for this node, handed from the interrupt to the main loop */
static volatile uint8_t rx_ready;
static uint8_t rx_cmd, rx_src, rx_len, rx_payload[MAX_PAYLOAD];

static uint8_t crc8(uint8_t crc, uint8_t byte)
{
    crc ^= byte;
    for (int i = 0; i < 8; i++) {
        crc = (crc & 0x80u) ? (uint8_t) ((crc << 1) ^ 0x07u) : (uint8_t) (crc << 1);
    }
    return crc;
}

static void send_frame(uint8_t dst, uint8_t cmd, const uint8_t *payload, uint8_t len)
{
    uint8_t head[4] = {dst, node_id, (uint8_t) (len + 1u), cmd};
    uint8_t crc = 0;
    DL_UART_Main_transmitDataBlocking(UART_0_INST, SOF);
    for (int i = 0; i < 4; i++) {
        crc = crc8(crc, head[i]);
        DL_UART_Main_transmitDataBlocking(UART_0_INST, head[i]);
    }
    for (uint8_t i = 0; i < len; i++) {
        crc = crc8(crc, payload[i]);
        DL_UART_Main_transmitDataBlocking(UART_0_INST, payload[i]);
    }
    DL_UART_Main_transmitDataBlocking(UART_0_INST, crc);
    DL_GPIO_togglePins(GPIO_A_PORT, GPIO_A_LED1_PIN);
}

/* Receive state machine: SOF, dst, src, len, len bytes (cmd + payload), crc. */
static void rx_byte(uint8_t b)
{
    static uint8_t state, dst, src, len, n, crc, buf[MAX_PAYLOAD + 1];
    switch (state) {
    case 0: if (b == SOF) { state = 1; crc = 0; } break;
    case 1: dst = b; crc = crc8(crc, b); state = 2; break;
    case 2: src = b; crc = crc8(crc, b); state = 3; break;
    case 3:
        len = b; crc = crc8(crc, b); n = 0;
        state = (len >= 1u && len <= MAX_PAYLOAD + 1u) ? 4 : 0;
        break;
    case 4:
        buf[n++] = b; crc = crc8(crc, b);
        if (n == len) state = 5;
        break;
    default:
        state = 0;
        if (b != crc) { crc_errors++; break; }
        frames_ok++;
        if ((dst == node_id || dst == BROADCAST) && !rx_ready) {
            rx_cmd = buf[0]; rx_src = src; rx_len = (uint8_t) (len - 1u);
            for (uint8_t i = 0; i < rx_len; i++) rx_payload[i] = buf[i + 1];
            rx_ready = 1;
        }
    }
}

void UART_0_INST_IRQHandler(void)
{
    while (!DL_UART_Main_isRXFIFOEmpty(UART_0_INST)) {
        rx_byte(DL_UART_Main_receiveData(UART_0_INST));
    }
    DL_UART_Main_clearInterruptStatus(UART_0_INST, DL_UART_MAIN_INTERRUPT_RX | DL_UART_MAIN_INTERRUPT_RX_TIMEOUT_ERROR);
}

void SysTick_Handler(void)
{
    ms++;
}

static void slave(void)
{
    uint32_t polls = 0;
    for (;;) {
        __WFI();
        if (!rx_ready) continue;
        if (rx_cmd == CMD_POLL && rx_src == MASTER && rx_len >= 1u) {
            polls++;
            uint32_t uptime = polls;                  /* no clock on a slave: count the polls */
            uint8_t status[7] = {rx_payload[0], FW_VERSION, (uint8_t) uptime, (uint8_t) (uptime >> 8),
                                 (uint8_t) frames_ok, (uint8_t) (frames_ok >> 8), (uint8_t) crc_errors};
            rx_ready = 0;
            send_frame(MASTER, CMD_STATUS, status, sizeof status);
        } else {
            rx_ready = 0;                             /* a SUMMARY or another node's traffic */
        }
    }
}

static void master(void)
{
    SysTick_Config(CPUCLK_FREQ / 1000u);              /* 1 ms */
    uint8_t seq = 0;
    uint16_t cycle = 0;
    for (;;) {
        uint8_t answered = 0, missing = 0, retries = 0;
        for (uint8_t node = 2; node <= nodes; node++) {
            for (int attempt = 0; attempt < 2; attempt++) {
                uint8_t poll[1] = {++seq};
                rx_ready = 0;
                send_frame(node, CMD_POLL, poll, 1);
                uint32_t deadline = ms + REPLY_MS;
                while (!(rx_ready && rx_src == node && rx_cmd == CMD_STATUS) && (int32_t) (deadline - ms) > 0) {
                    __WFI();
                }
                if (rx_ready && rx_src == node) {
                    answered++;
                    break;
                }
                if (attempt) missing++; else retries++;
            }
            rx_ready = 0;
        }
        cycle++;
        uint8_t summary[7] = {(uint8_t) cycle, (uint8_t) (cycle >> 8), answered, missing, FW_VERSION, retries,
                              (uint8_t) crc_errors};
        send_frame(BROADCAST, CMD_SUMMARY, summary, sizeof summary);
    }
}

int main(void)
{
    pin_config_apply();                               /* SYSCFG_DL_init(): clocks, pins, UART0 */
    uint32_t configured = *(volatile const uint32_t *) NODE_ID_ADDR;
    uint32_t id = configured & 0xFFu, count = (configured >> 16) & 0xFFu;
    node_id = (configured == 0xFFFFFFFFu || id == 0u || id == BROADCAST) ? MASTER : (uint8_t) id;
    if (configured != 0xFFFFFFFFu && count >= 2u && count < BROADCAST) {
        nodes = (uint8_t) count;
    }

    DL_UART_Main_enableFIFOs(UART_0_INST);           /* 4-entry FIFOs: bytes arrive back to back */
    DL_UART_Main_setRXFIFOThreshold(UART_0_INST, DL_UART_RX_FIFO_LEVEL_ONE_ENTRY);
    DL_UART_Main_enableInterrupt(UART_0_INST, DL_UART_MAIN_INTERRUPT_RX | DL_UART_MAIN_INTERRUPT_RX_TIMEOUT_ERROR);
    NVIC_EnableIRQ(UART_0_INST_INT_IRQN);

    if (node_id == MASTER) master(); else slave();
}
