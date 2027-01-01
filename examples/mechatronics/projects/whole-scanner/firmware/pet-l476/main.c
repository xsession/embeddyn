/*
 * The scan controller of a PET on an STM32L476 (embeddyn example examples/mechatronics/projects/pet-scan).
 * What it decides is in pet.c; here are only its pins.
 *
 *   PC0  ADC1 IN1      load cell of the table
 *   PC4  in            the enable chain is closed: door, emergency stop, the table's safety node
 *   PC5  in            the coincidence processor counts
 *   PC6, PC7  in       stop, reset
 *   PB0  out           to the table: stop where you are
 *   PB1  out           to the processor: count
 *   PB2  out           to the processor: the table is in its place
 *   PA2/PA3            console, 115200 baud: "s" scans, "x" stops, "?" tells where it is
 *
 * The table's controller, the processor's registers and the image computer are at fixed addresses (struct mail, struct says), as the
 * messages of a CAN bus, of an SPI link and of an Ethernet link would leave them there.
 */
#include "../common/chip.h"
#include "pet.h"

__attribute__((section(".cal"), used)) volatile struct pet_settings set = {
    0x20544550u, 0x7Fu, {0, 0, 0}, 1910.0f, 799.523f, 0.5f, 0.0181818f, 30.0f, 150.0f, 0.2f, 4.0f, 1u, 0.35f, 28.0f, 0.021f, 35.0f, 0.5f};

struct says {                    /* 0x20000100 */
    uint32_t table_order;        /* +0x00 */
    float table[3];              /* +0x04 height, travel, speed */
    uint32_t clear, use, show;   /* +0x10 the processor's registers */
    float bias;                  /* +0x1C */
    uint32_t bed;                /* +0x20 */
    float counted, lift, worst;  /* +0x24 */
    uint32_t images;             /* +0x30 */
    uint32_t state, fault, refused;                              /* +0x34 */
    float align[3];              /* +0x40 mm */
    float load;                  /* +0x4C kg */
};
__attribute__((section(".telemetry"), used)) volatile struct says tm;
struct mail {                    /* 0x20000200 */
    uint32_t order, beds;        /* +0x00 a new number is a new scan */
    float first, step, seconds, height;                          /* +0x08 */
    uint32_t table_state, table_fault;                           /* +0x18 */
    float travel, lift;          /* +0x20 */
    uint32_t serviced, detector; /* +0x28 */
    uint32_t shown, singles, led;                                /* +0x30 */
    float lead, warm;            /* +0x3C */
    uint32_t ready, failed;      /* +0x44 image computer */
};
__attribute__((section(".mail"), used)) volatile struct mail mail;

static struct pet_settings settings;
static struct pet_in in;
static struct pet_out now;
static uint32_t began, orders, sent;
static const char *const STATE[] = {"idle", "table moves", "counts", "waits for the image", "FAULT"};
static const char *const WHY[] = {"table not in its place", "detector modules are missing", "a module's clock is wrong", "detector too warm", "stop or open chain", "it takes too long",
                                  "no image", "no service tables for this detector", "busy"};

static void read_settings(void)  /* word by word: somebody may write them at any time */
{
    for (uint32_t n = 0; n < sizeof settings / 4u; n++) {
        ((uint32_t *)&settings)[n] = ((const volatile uint32_t *)&set)[n];
    }
}
static void number(uint32_t v)
{
    if (v >= 10u) {
        put((char)('0' + v / 10u % 10u));
    }
    put((char)('0' + v % 10u));
}
static void where(void)
{
    text(STATE[now.state]);
    text(", bed ");
    number(now.bed);
    text(", table ");
    tenths(in.travel);
    text(" mm, ");
    tenths(now.counted);
    text(" s counted, load ");
    tenths(in.load);
    text(" kg\r\n");
}
static void hear(char c)
{
    if (c == 's') {
        in.order = ++orders;
    } else if (c == 'x') {
        in.stop = 1;
    } else if (c == '?') {
        where();
    }
}
static void tell(uint32_t state, uint32_t bed, uint32_t fault, uint32_t refused, uint32_t use)       /* what it was before */
{
    if (now.fault & ~fault) {
        text("FAULT:");
        names(now.fault & ~fault, WHY);
    }
    if (now.refused && now.refused != refused) {
        text("refused:");
        names(now.refused, WHY);
    }
    for (uint32_t n = 0; n < MODULES; n++) {
        if (use & ~now.use & (1u << n)) {
            text("module ");
            number(n + 1u);
            text(" does not count as the others: left out\r\n");
        }
    }
    if ((now.state != state || now.bed != bed) && now.state != P_FAULT) {
        where();
    }
}

void TIM2_IRQHandler(void)
{
    REG(TIM2 + 0x10u) = 0;
    if (began++ < 20u) {                         /* the inputs are not there yet */
        sent = mail.order;
        read_settings();
        pet_init(&settings);
        return;
    }
    read_settings();
    in.chain = pin(GPIOC, 4);
    in.gate = pin(GPIOC, 5);
    in.stop = pin(GPIOC, 6);
    in.reset = pin(GPIOC, 7);
    in.load = (volts(1) - 0.3f) * (300.0f / 2.4f);
    in.beds = mail.beds;
    in.first = mail.first;
    in.step = mail.step;
    in.seconds = mail.seconds;
    in.height = mail.height;
    in.table_state = mail.table_state;
    in.table_fault = mail.table_fault;
    in.travel = mail.travel;
    in.lift = mail.lift;
    in.serviced = mail.serviced;
    in.detector = mail.detector;
    in.shown = mail.shown;
    in.singles = mail.singles;
    in.led = mail.led;
    in.lead = mail.lead;
    in.warm = mail.warm;
    in.ready = mail.ready;
    in.failed = mail.failed;
    if (USART(0x1C) & (1u << 5)) {
        hear((char)USART(0x24));
    }
    if (mail.order != sent) {
        sent = mail.order;
        in.order = ++orders;
    }
    const uint32_t state = now.state, bed = now.bed, fault = now.fault, refused = now.refused, use = now.use;
    pet_step(&in, &now);
    drive(GPIOB, 0, now.halt);
    drive(GPIOB, 1, now.arm);
    drive(GPIOB, 2, now.table_ok);
    for (int k = 0; k < 3; k++) {
        tm.table[k] = now.table[k];
        tm.align[k] = settings.align[k];
    }
    tm.table_order = now.table_order;
    tm.clear = now.clear;
    tm.use = now.use;
    tm.show = now.show;
    tm.bias = now.bias;
    tm.bed = now.bed;
    tm.counted = now.counted;
    tm.lift = now.lift;
    tm.worst = now.worst;
    tm.images = now.images;
    tm.state = now.state;
    tm.fault = now.fault;
    tm.refused = now.refused;
    tm.load = in.load;
    if (began > 22u) {
        tell(state, bed, fault, refused, use);
    }
    console_send();
}

int main(void)
{
    clock_80mhz();
    console_start();
    adc_start();
    for (uint32_t n = 0; n < 3u; n++) {
        drive(GPIOB, n, 0);
        pin_mode(GPIOB, n, 1, 0);
    }
    pin_mode(GPIOC, 0, 3, 0);
    for (uint32_t n = 4; n < 8u; n++) {
        pin_mode(GPIOC, n, 0, 0);
    }
    text("PET scan controller ready\r\n");
    run_1khz();
}
