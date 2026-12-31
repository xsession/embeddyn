/*
 * The coordinator of a SPECT/CT on an STM32L476 (embeddyn example examples/mechatronics/projects/spect-ct).
 * What it decides is in hybrid.c; here are only its pins.
 *
 *   PC0  ADC1 IN1      load cell of the table
 *   PC4  in            the enable chain is closed: door, emergency stop, the table's safety node
 *   PC5  in            contacts of both SPECT heads in series: they are out of the table's way
 *   PC6, PC7  in       stop, reset
 *   PC8  in            copy of the X-ray enable line
 *   PC9  in            the CT's controller wants the table to stop
 *   PB0  out           to the table: stop where you are
 *   PB1  out           to the SPECT gantry: its stop chain is closed
 *   PB2  out           to the CT's controller: stop
 *   PA2/PA3            console, 115200 baud: "s" scans the patient, "c" the three capsules; "x" stops; "?" tells where it is
 *
 * The other controllers and the image computer are at fixed addresses (struct mail, struct says), as the messages of a CAN bus and of
 * an Ethernet link would leave them there.
 */
#include "../common/chip.h"
#include "hybrid.h"

__attribute__((section(".cal"), used)) volatile struct hybrid_settings set = {
    0x52425948u, 0x7Fu, {0, 0, 0}, 0u, 2560.0f, 0.5f, 0.0181818f, 30.0f, 15.0f, 330.0f, 1.0f, 2.0f, 8.0f, 150.0f};

struct says {                    /* 0x20000100 */
    uint32_t ct_order;           /* +0x00 */
    uint32_t spect_order;        /* +0x04 */
    uint32_t table_order;        /* +0x08 */
    float table[3];              /* +0x0C height, travel, speed */
    float radius[2];             /* +0x18 mm */
    float align[3];              /* +0x20 mm */
    uint32_t aligned;            /* +0x2C */
    float lift, misfit;          /* +0x30 mm */
    uint32_t state, fault, refused;                              /* +0x38 */
    float load;                  /* +0x44 kg */
};
__attribute__((section(".telemetry"), used)) volatile struct says tm;
struct mail {                    /* 0x20000200 */
    uint32_t order, capsules;    /* +0x00 a new number is a new scan */
    float travel_wanted, half[2];                                /* +0x08 */
    uint32_t ct_state, ct_fault, ct_refused, ct_table_order;     /* +0x14 */
    float ct_table[3];           /* +0x24 */
    uint32_t table_state, table_fault;                           /* +0x30 */
    float travel, height;        /* +0x38 */
    uint32_t spect_state, spect_scan;                            /* +0x40 */
    float angle, radius[2];      /* +0x48 rad, m */
    uint32_t ready, failed;      /* +0x54 image computer */
    float ct_point[CAPSULES][3]; /* +0x5C */
    float spect_point[CAPSULES][3];                              /* +0x80 */
};
__attribute__((section(".mail"), used)) volatile struct mail mail;

static struct hybrid_settings settings;
static struct hybrid_in in;
static struct hybrid_out now;
static uint32_t began, orders, sent;
static const char *const STATE[] = {"idle", "CT", "heads out", "table to the SPECT", "heads to the body", "SPECT", "heads out", "waits for the images", "FAULT"};
static const char *const WHY[] = {"the CT did not scan", "table not in its place", "SPECT gantry", "a head is too near", "stop or open chain", "it takes too long", "no image",
                                  "the capsules do not agree", "alignment far from the last one", "the load has changed", "no alignment table", "busy"};

static void where(void)
{
    text(STATE[now.state]);
    text(", table ");
    tenths(in.travel);
    text(" mm, heads ");
    tenths(in.radius[0]);
    put(' ');
    tenths(in.radius[1]);
    text(" mm, load ");
    tenths(in.load);
    text(" kg\r\n");
}
static void hear(char c)
{
    if (c == 's' || c == 'c') {
        in.capsules = c == 'c';
        in.order = ++orders;
    } else if (c == 'x') {
        in.stop = 1;
    } else if (c == '?') {
        where();
    }
}
static void hundredths(float v)
{
    const uint32_t h = (uint32_t)((v < 0 ? -v : v) * 100.0f + 0.5f);
    if (v < 0 && h) {
        put('-');
    }
    tenths((float)(h / 10u) * 0.1f + 0.001f);
    put((char)('0' + h % 10u));
}

static void tell(uint32_t state, uint32_t fault, uint32_t refused, const float *align)       /* what it was before */
{
    if (now.fault & ~fault) {
        text("FAULT:");
        names(now.fault & ~fault, WHY);
    }
    if (now.refused && now.refused != refused) {
        text("refused:");
        names(now.refused, WHY);
    }
    if (now.state != state && now.state != H_FAULT) {
        where();
        if (now.state == H_BACK) {
            text("the body lies ");
            hundredths(now.lift);
            text(" mm higher than in the CT\r\n");
        }
    }
    if (align[0] != now.align[0] || align[1] != now.align[1] || align[2] != now.align[2]) {
        text("alignment");
        for (int k = 0; k < 3; k++) {
            put(' ');
            hundredths(now.align[k]);
        }
        text(" mm, capsules agree within ");
        hundredths(now.misfit);
        text(" mm\r\n");
    }
}

void TIM2_IRQHandler(void)
{
    REG(TIM2 + 0x10u) = 0;
    if (began++ < 20u) {                          /* the inputs are not there yet */
        sent = mail.order;
        settings = *(const struct hybrid_settings *)&set;
        hybrid_init(&settings);
        now.radius[0] = now.radius[1] = settings.out;
        return;
    }
    settings = *(const struct hybrid_settings *)&set;
    in.chain = pin(GPIOC, 4);
    in.clear = pin(GPIOC, 5);
    in.stop = pin(GPIOC, 6);
    in.reset = pin(GPIOC, 7);
    in.xray = pin(GPIOC, 8);
    in.load = (volts(1) - 0.3f) * (300.0f / 2.4f);
    in.travel_wanted = mail.travel_wanted;
    in.ct_state = mail.ct_state;
    in.ct_fault = mail.ct_fault;
    in.ct_refused = mail.ct_refused;
    in.ct_table_order = mail.ct_table_order;
    in.table_state = mail.table_state;
    in.table_fault = mail.table_fault;
    in.travel = mail.travel;
    in.height = mail.height;
    in.spect_state = mail.spect_state;
    in.spect_scan = mail.spect_scan;
    in.angle = mail.angle;
    in.ready = mail.ready;
    in.failed = mail.failed;
    for (int k = 0; k < 2; k++) {
        in.half[k] = mail.half[k];
        in.radius[k] = mail.radius[k] * 1000.0f;
    }
    for (int k = 0; k < 3; k++) {
        in.ct_table[k] = mail.ct_table[k];
        for (int n = 0; n < CAPSULES; n++) {
            in.ct_point[n][k] = mail.ct_point[n][k];
            in.spect_point[n][k] = mail.spect_point[n][k];
        }
    }
    if (USART(0x1C) & (1u << 5)) {
        hear((char)USART(0x24));
    }
    if (mail.order != sent) {
        sent = mail.order;
        in.capsules = mail.capsules;
        in.order = ++orders;
    }
    const uint32_t state = now.state, fault = now.fault, refused = now.refused;
    const float align[3] = {now.align[0], now.align[1], now.align[2]};
    hybrid_step(&in, &now);
    drive(GPIOB, 0, now.halt || pin(GPIOC, 9));
    drive(GPIOB, 1, now.spect_go);
    drive(GPIOB, 2, now.ct_stop);
    tm.ct_order = now.ct_order;
    tm.spect_order = now.spect_order;
    for (int k = 0; k < 3; k++) {
        tm.table[k] = now.table[k];
        tm.align[k] = now.align[k];
    }
    tm.table_order = now.table_order;
    tm.radius[0] = now.radius[0];
    tm.radius[1] = now.radius[1];
    tm.aligned = now.aligned;
    tm.lift = now.lift;
    tm.misfit = now.misfit;
    tm.state = now.state;
    tm.fault = now.fault;
    tm.refused = now.refused;
    tm.load = in.load;
    if (began > 22u) {
        tell(state, fault, refused, align);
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
    for (uint32_t n = 4; n < 10u; n++) {
        pin_mode(GPIOC, n, 0, 0);
    }
    text("SPECT/CT coordinator ready\r\n");
    run_1khz();
}
