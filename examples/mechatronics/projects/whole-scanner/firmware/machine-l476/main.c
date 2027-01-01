/*
 * The coordinator of a CT, a PET and a SPECT with one table, on an STM32L476 (embeddyn example examples/mechatronics/projects/whole-scanner).
 * What it decides is in machine.c; here are only its pins.
 *
 *   PC0  ADC1 IN1      load cell of the table
 *   PC4  in            the enable chain is closed: door, emergency stop, the table's safety node
 *   PC5  in            contacts of both SPECT heads in series: they are out of the table's way
 *   PC6, PC7  in       stop, reset
 *   PC8  in            copy of the X-ray enable line
 *   PC9, PC10  in      the CT's, the PET's controller wants the table to stop
 *   PB0  out           to the table: stop where you are
 *   PB1  out           to the SPECT gantry: its stop chain is closed
 *   PB2, PB3  out      to the CT's, to the PET's controller: stop
 *   PA2/PA3            console, 115200 baud: "s" scans the patient, "c" the three capsules; "x" stops; "?" tells where it is
 *
 * The other controllers and the image computer are at fixed addresses (struct mail, struct says), as the messages of a CAN bus and of
 * an Ethernet link would leave them there.
 */
#include "../common/chip.h"
#include "machine.h"

__attribute__((section(".cal"), used)) volatile struct machine_settings set = {
    0x4843414Du, 0x7Fu, {{0, 0, 0}, {0, 0, 0}}, 0u, 0.5f, 0.0181818f, 30.0f, 15.0f, 330.0f, 1.0f, 2.0f, 8.0f, 150.0f};

struct says {                    /* 0x20000100 */
    uint32_t ct_order;           /* +0x00 */
    uint32_t pet_order;          /* +0x04 */
    uint32_t spect_order;        /* +0x08 */
    uint32_t table_order;        /* +0x0C */
    float table[3];              /* +0x10 height, travel, speed */
    float radius[2];             /* +0x1C mm */
    float align[PLANES][3];      /* +0x24 mm */
    uint32_t aligned;            /* +0x3C */
    float place_ct, lift, misfit;                                /* +0x40 mm */
    uint32_t images;             /* +0x4C */
    uint32_t state, fault, refused;                              /* +0x50 */
    float load;                  /* +0x5C kg */
};
__attribute__((section(".telemetry"), used)) volatile struct says tm;
struct mail {                    /* 0x20000200 */
    uint32_t order, capsules, planes;                            /* +0x00 a new number is a new scan */
    float travel_wanted, half[2];                                /* +0x0C */
    uint32_t ct_state, ct_fault, ct_refused, ct_table_order;     /* +0x18 */
    float ct_table[3];           /* +0x28 */
    uint32_t pet_state, pet_refused, pet_table_order;            /* +0x34 */
    float pet_table[3];          /* +0x40 */
    uint32_t table_state, table_fault;                           /* +0x4C */
    float travel, height;        /* +0x54 */
    uint32_t spect_state, spect_scan;                            /* +0x5C */
    float angle, radius[2];      /* +0x64 rad, m */
    uint32_t ready, failed;      /* +0x70 image computer */
    float ct_point[CAPSULES][3]; /* +0x78 */
    float point[PLANES][CAPSULES][3];                            /* +0x9C */
};
__attribute__((section(".mail"), used)) volatile struct mail mail;

static struct machine_settings settings;
static struct machine_in in;
static struct machine_out now;
static uint32_t began, orders, sent;
static const char *const STATE[] = {"idle", "CT", "heads out", "PET", "table to the SPECT", "heads to the body", "SPECT", "heads out", "waits for the images", "FAULT"};
static const char *const WHY[] = {"the CT did not scan", "table not in its place", "PET", "SPECT gantry", "a head is too near", "stop or open chain", "it takes too long", "no image",
                                  "the capsules do not agree", "alignment far from the last one", "the load has changed", "no alignment table", "busy"};

static void read_settings(void)  /* word by word: somebody may write them at any time */
{
    for (uint32_t n = 0; n < sizeof settings / 4u; n++) {
        ((uint32_t *)&settings)[n] = ((const volatile uint32_t *)&set)[n];
    }
}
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

static void tell(uint32_t state, uint32_t fault, uint32_t refused, float (*align)[3])       /* what it was before */
{
    if (now.fault & ~fault) {
        text("FAULT:");
        names(now.fault & ~fault, WHY);
    }
    if (now.refused && now.refused != refused) {
        text("refused:");
        names(now.refused, WHY);
    }
    if (now.state != state && now.state != M_FAULT) {
        where();
        if (now.state == M_BACK) {
            text("the body lies ");
            hundredths(now.lift);
            text(" mm higher than in the CT\r\n");
        }
    }
    for (int p = 0; p < PLANES; p++) {
        if (align[p][0] != now.align[p][0] || align[p][1] != now.align[p][1] || align[p][2] != now.align[p][2]) {
            text(p == PET ? "alignment PET" : "alignment SPECT");
            for (int k = 0; k < 3; k++) {
                put(' ');
                hundredths(now.align[p][k]);
            }
            text(" mm, capsules agree within ");
            hundredths(now.misfit);
            text(" mm\r\n");
        }
    }
}

void TIM2_IRQHandler(void)
{
    REG(TIM2 + 0x10u) = 0;
    if (began++ < 20u) {                          /* the inputs are not there yet */
        sent = mail.order;
        read_settings();
        machine_init(&settings);
        now.radius[0] = now.radius[1] = settings.out;
        return;
    }
    read_settings();
    in.chain = pin(GPIOC, 4);
    in.clear = pin(GPIOC, 5);
    in.stop = pin(GPIOC, 6);
    in.reset = pin(GPIOC, 7);
    in.xray = pin(GPIOC, 8);
    in.load = (volts(1) - 0.3f) * (300.0f / 2.4f);
    in.planes = mail.planes;
    in.travel_wanted = mail.travel_wanted;
    in.ct_state = mail.ct_state;
    in.ct_fault = mail.ct_fault;
    in.ct_refused = mail.ct_refused;
    in.ct_table_order = mail.ct_table_order;
    in.pet_state = mail.pet_state;
    in.pet_refused = mail.pet_refused;
    in.pet_table_order = mail.pet_table_order;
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
        in.pet_table[k] = mail.pet_table[k];
        for (int n = 0; n < CAPSULES; n++) {
            in.ct_point[n][k] = mail.ct_point[n][k];
            for (int p = 0; p < PLANES; p++) {
                in.point[p][n][k] = mail.point[p][n][k];
            }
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
    float align[PLANES][3];
    for (int p = 0; p < PLANES; p++) {
        for (int k = 0; k < 3; k++) {
            align[p][k] = now.align[p][k];
        }
    }
    machine_step(&in, &now);
    drive(GPIOB, 0, now.halt || pin(GPIOC, 9) || pin(GPIOC, 10));
    drive(GPIOB, 1, now.spect_go);
    drive(GPIOB, 2, now.ct_stop);
    drive(GPIOB, 3, now.pet_stop);
    tm.ct_order = now.ct_order;
    tm.pet_order = now.pet_order;
    tm.spect_order = now.spect_order;
    for (int k = 0; k < 3; k++) {
        tm.table[k] = now.table[k];
        for (int p = 0; p < PLANES; p++) {
            tm.align[p][k] = now.align[p][k];
        }
    }
    tm.table_order = now.table_order;
    tm.radius[0] = now.radius[0];
    tm.radius[1] = now.radius[1];
    tm.aligned = now.aligned;
    tm.place_ct = now.place_ct;
    tm.lift = now.lift;
    tm.misfit = now.misfit;
    tm.images = now.images;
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
    for (uint32_t n = 0; n < 4u; n++) {
        drive(GPIOB, n, 0);
        pin_mode(GPIOB, n, 1, 0);
    }
    pin_mode(GPIOC, 0, 3, 0);
    for (uint32_t n = 4; n < 11u; n++) {
        pin_mode(GPIOC, n, 0, 0);
    }
    text("coordinator of CT, PET and SPECT ready\r\n");
    run_1khz();
}
