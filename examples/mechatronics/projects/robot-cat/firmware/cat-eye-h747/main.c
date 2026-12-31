/* The pilot of the servo cat, on an STM32H747 (Cortex-M7, 64 MHz HSI after reset): takes the pictures of an OV2640 over the
 * DCMI and DMA, finds the red ball in each, and says where to walk. Registers only, no vendor code.
 *
 *   I2C4 (SCCB)  the sensor's registers: 160 x 120, RGB565, the high byte first
 *   DCMI         snapshots, 8 bits parallel -> DMAMUX1 request 75 -> DMA2 stream 0 -> SRAM1
 *   LTDC layer   the picture as the program sees it: red pixels white, a cross on the middle of the ball
 *   USART3       a line of text twice a second
 *
 * In: yaw (deg, the heading, from the gyroscope). Out: go (0 .. 1), turn (-1 .. 1: the heading to take, 1 is 60 deg to the
 * left), and bearing (deg, to the right), distance (mm), seen, pictures, pixels, cycles for one picture.
 *
 * A real OV2640 wants the maker's table of some 200 registers before it gives a good picture; the emulated one needs only
 * the size and the format, and that is all that is sent here. */
#include <stdint.h>

#define REG(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define RCC 0x58024400u
#define DCMI 0x48020000u
#define DMA2 0x40020400u
#define DMAMUX1 0x40020800u
#define I2C4 0x58001C00u
#define USART3 0x40004800u
#define LTDC 0x50001000u

enum { W = 160, H = 120, BALL = 160 /* mm across */ };
static const float FOCUS = 156.3f;                      /* pixels: 60 / tan(42 deg / 2) */

static volatile uint8_t *const taken = (volatile uint8_t *)0x30000000;
static uint16_t shown[W * H];

volatile float yaw;
volatile float go, turn, bearing, distance;
volatile uint32_t seen, pictures, pixels, cycles;

/* -- the console ---------------------------------------------------------------------------------------------------- */
static void put(char c) { while (!(REG(USART3 + 0x1C) & (1u << 7))) { } REG(USART3 + 0x28) = (uint8_t)c; }
static void text(const char *s) { while (*s) put(*s++); }
static void number(int32_t v)
{
    char d[12];
    int n = 0;
    uint32_t u = v < 0 ? (uint32_t)-v : (uint32_t)v;
    if (v < 0) put('-');
    do d[n++] = (char)('0' + u % 10); while (u /= 10);
    while (n) put(d[--n]);
}

/* -- the sensor ------------------------------------------------------------------------------------------------------ */
static int sccb_write(uint8_t reg, uint8_t value)
{
    REG(I2C4 + 0x04) = (1u << 25) | (2u << 16) | (1u << 13) | (0x30u << 1);        /* AUTOEND, 2 bytes, START */
    const uint8_t out[2] = { reg, value };
    for (int k = 0; k < 2; k++) {
        while (!(REG(I2C4 + 0x18) & ((1u << 1) | (1u << 4)))) { }
        if (REG(I2C4 + 0x18) & (1u << 4)) return 0;                                /* nobody there */
        REG(I2C4 + 0x28) = out[k];
    }
    while (!(REG(I2C4 + 0x18) & (1u << 5))) { }
    REG(I2C4 + 0x1C) = 1u << 5;
    return 1;
}
static uint8_t sccb_read(uint8_t reg)
{
    REG(I2C4 + 0x04) = (1u << 25) | (1u << 16) | (1u << 13) | (0x30u << 1);
    while (!(REG(I2C4 + 0x18) & (1u << 1))) { }
    REG(I2C4 + 0x28) = reg;
    while (!(REG(I2C4 + 0x18) & (1u << 5))) { }
    REG(I2C4 + 0x1C) = 1u << 5;
    REG(I2C4 + 0x04) = (1u << 25) | (1u << 16) | (1u << 13) | (1u << 10) | (0x30u << 1);
    while (!(REG(I2C4 + 0x18) & (1u << 2))) { }
    const uint8_t v = (uint8_t)REG(I2C4 + 0x24);
    while (!(REG(I2C4 + 0x18) & (1u << 5))) { }
    REG(I2C4 + 0x1C) = 1u << 5;
    return v;
}
static int sensor(void)
{
    static const uint8_t table[][2] = {
        { 0xFF, 0x01 }, { 0x12, 0x80 },                 /* sensor bank: reset */
        { 0xFF, 0x00 }, { 0xDA, 0x08 },                 /* DSP bank: RGB565 */
        { 0x5A, W / 4 }, { 0x5B, H / 4 }, { 0x5C, 0 },  /* the size of the picture */
    };
    if (!sccb_write(0xFF, 0x01) || sccb_read(0x0A) != 0x26) return 0;
    for (uint32_t k = 0; k < sizeof table / sizeof table[0]; k++)
        sccb_write(table[k][0], table[k][1]);
    return 1;
}

/* -- a picture ------------------------------------------------------------------------------------------------------- */
static void on_dcmi(void) { REG(DCMI + 0x0C) = 0; }     /* it only wakes main(); the flag is read and cleared there */

static void take(void)
{
    REG(DMA2 + 0x10) = 0;                               /* stream 0 off, its flags cleared */
    while (REG(DMA2 + 0x10) & 1) { }
    REG(DMA2 + 0x08) = 0x3D;
    REG(DMA2 + 0x14) = W * H * 2 / 4;
    REG(DMA2 + 0x18) = DCMI + 0x28;
    REG(DMA2 + 0x1C) = (uint32_t)(uintptr_t)taken;
    REG(DMA2 + 0x10) = (2u << 13) | (2u << 11) | (1u << 10) | 1;                   /* words, memory counts up, on */
    REG(DCMI + 0x14) = 0x1F;
    REG(DCMI + 0x0C) = 1;                               /* interrupt at the end of the frame */
    REG(DCMI) |= 1;                                     /* CAPTURE */
}
static void wait(void) { while (!(REG(DCMI + 0x08) & 1)) __asm volatile ("wfi"); }

/** Small angles are enough here: atan(x) in degrees, within 0.1 deg up to 45 deg. */
static float degrees(float x) { const float a = x < 0 ? -x : x; return x * (45.0f + 15.64f * (1.0f - a)); }

static void look(void)
{
    uint32_t n = 0, sx = 0, sy = 0, left = W, right = 0;
    for (uint32_t y = 0, k = 0; y < H; y++)
        for (uint32_t x = 0; x < W; x++, k++) {
            const uint32_t v = (uint32_t)taken[2 * k] << 8 | taken[2 * k + 1];
            const uint32_t r = v >> 11 << 1, g = v >> 5 & 63, b = (v & 31) << 1;
            const int red = r > 14 && 2 * r > 5 * g && 2 * r > 5 * b;
            shown[k] = red ? 0xFFFF : (uint16_t)v;
            if (red) {
                n++; sx += x; sy += y;
                if (x < left) left = x;
                if (x > right) right = x;
            }
        }
    pixels = n;
    seen = n >= 12;
    static float side = 1;
    float by, ahead;
    if (seen) {
        const uint32_t cx = sx / n, cy = sy / n;
        bearing = degrees(((float)sx / (float)n - (W - 1) / 2.0f) / FOCUS);
        distance = BALL * FOCUS / (float)(right - left + 1);
        for (uint32_t k = 0; k < 9; k++) {
            if (cx + k >= 4 && cx + k - 4 < W) shown[cy * W + cx + k - 4] = 0x07E0;
            if (cy + k >= 4 && cy + k - 4 < H) shown[(cy + k - 4) * W + cx] = 0x07E0;
        }
        side = bearing < 0 ? -1.0f : 1.0f;
        by = bearing;
        ahead = (distance - 520.0f) / 250.0f;           /* it stops half a metre before the ball */
    } else {
        by = 30.0f * side;                              /* look for it on the side where it was last */
        ahead = 0.6f;
    }
    turn = (yaw - by) / 60.0f;                          /* the heading counts to the left, 1 is 60 degrees; the gait takes the short way */
    go = ahead > 1 ? 1 : ahead < 0 ? 0 : ahead;
}

static void screen(void)                                /* layer 1 of the LTDC shows `shown`; the panel's timing is not set up */
{
    REG(LTDC + 0x0C) = 0;
    REG(LTDC + 0x10) = (uint32_t)W << 16 | H;
    REG(LTDC + 0x84 + 0x10) = 2;                        /* RGB565 */
    REG(LTDC + 0x84 + 0x28) = (uint32_t)(uintptr_t)shown;
    REG(LTDC + 0x84 + 0x2C) = (uint32_t)(W * 2) << 16 | (W * 2 + 3);
    REG(LTDC + 0x84 + 0x30) = H;
    REG(LTDC + 0x84) = 1;
    REG(LTDC + 0x24) = 1;
    REG(LTDC + 0x18) = 1;
}

static void (*vectors[16 + 96])(void) __attribute__((aligned(512)));

int main(void)
{
    REG(RCC + 0xD8) |= (1u << 1) | (1u << 0);           /* AHB1: DMA2, DMA1 (DMAMUX1) */
    REG(RCC + 0xDC) |= (1u << 29) | (1u << 0);          /* AHB2: SRAM1, DCMI */
    REG(RCC + 0xE8) |= 1u << 18;                        /* APB1: USART3 */
    REG(RCC + 0xE4) |= 1u << 3;                         /* APB3: LTDC */
    REG(RCC + 0xF4) |= 1u << 7;                         /* APB4: I2C4 */
    REG(USART3 + 0x0C) = 64000000u / 115200u;
    REG(USART3) = (1u << 3) | 1;                        /* transmitter, on */
    REG(I2C4 + 0x10) = 0x10C0ECFF;                      /* about 100 kHz from 64 MHz */
    REG(I2C4) = 1;
    REG(0xE000EDFC) |= 1u << 24;                        /* count cycles */
    REG(0xE0001000) |= 1;

    for (int k = 0; k < 16; k++) vectors[k] = ((void (**)(void))0x08000000)[k];
    vectors[16 + 78] = on_dcmi;
    REG(0xE000ED08) = (uint32_t)(uintptr_t)vectors;
    REG(0xE000E100 + 4 * (78 / 32)) = 1u << (78 % 32);

    if (!sensor()) {
        text("no OV2640 on I2C4\r\n");
        for (;;) __asm volatile ("wfi");
    }
    text("OV2640, 160 x 120\r\n");
    REG(DMAMUX1 + 4 * 8) = 75;                          /* DMA2 stream 0 is channel 8 */
    REG(DCMI) = (1u << 14) | (1u << 5) | (1u << 1);     /* on, pixel clock rising, snapshots */
    screen();
    for (;;) {
        take();
        wait();
        const uint32_t before = REG(0xE0001004);
        look();
        cycles = REG(0xE0001004) - before;
        if (++pictures % 5 == 1) {
            if (seen) { text("ball "); number((int32_t)bearing); text(" deg, "); number((int32_t)distance); text(" mm\r\n"); }
            else text("no ball\r\n");
        }
    }
}
