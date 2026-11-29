/* Arduino UNO Q: the 13x8 charlieplexed LED matrix on PF0-PF10 shows the blink count. Charlieplexing lights one LED
 * at a time: board_idle (called while the demo waits) drives the next lit LED's anode high and its cathode low and
 * leaves the other lines as inputs, so the whole picture shows by persistence. The LED table is the Arduino core's
 * (anode line, cathode line for each LED, row by row). */
#include "board.h"
#include "font5x7.h"

#define GPIOF 0x42021400u
#define ROWS 8
#define COLUMNS 13

static const uint8_t led_lines[ROWS * COLUMNS][2] = {
    {0, 1}, {1, 0}, {0, 2}, {2, 0}, {1, 2}, {2, 1}, {0, 3}, {3, 0},
    {1, 3}, {3, 1}, {2, 3}, {3, 2}, {0, 4}, {4, 0}, {1, 4}, {4, 1},
    {2, 4}, {4, 2}, {3, 4}, {4, 3}, {0, 5}, {5, 0}, {1, 5}, {5, 1},
    {2, 5}, {5, 2}, {3, 5}, {5, 3}, {4, 5}, {5, 4}, {0, 6}, {6, 0},
    {1, 6}, {6, 1}, {2, 6}, {6, 2}, {3, 6}, {6, 3}, {4, 6}, {6, 4},
    {5, 6}, {6, 5}, {0, 7}, {7, 0}, {1, 7}, {7, 1}, {2, 7}, {7, 2},
    {3, 7}, {7, 3}, {4, 7}, {7, 4}, {5, 7}, {7, 5}, {6, 7}, {7, 6},
    {0, 8}, {8, 0}, {1, 8}, {8, 1}, {2, 8}, {8, 2}, {3, 8}, {8, 3},
    {4, 8}, {8, 4}, {5, 8}, {8, 5}, {6, 8}, {8, 6}, {7, 8}, {8, 7},
    {0, 9}, {9, 0}, {1, 9}, {9, 1}, {2, 9}, {9, 2}, {3, 9}, {9, 3},
    {4, 9}, {9, 4}, {5, 9}, {9, 5}, {6, 9}, {9, 6}, {7, 9}, {9, 7},
    {8, 9}, {9, 8}, {0, 10}, {10, 0}, {1, 10}, {10, 1}, {2, 10}, {10, 2},
    {3, 10}, {10, 3}, {4, 10}, {10, 4}, {5, 10}, {10, 5}, {6, 10}, {10, 6}
};

static uint8_t lit[ROWS * COLUMNS];
static int next;

static void show(unsigned n)
{
    for (int i = 0; i < ROWS * COLUMNS; i++)
        lit[i] = 0;
    const uint8_t *tens = font_digits[n / 10], *ones = font_digits[n % 10];
    for (int c = 0; c < 5; c++)
        for (int r = 0; r < 7; r++) {
            lit[r * COLUMNS + 1 + c] = (uint8_t)((tens[c] >> r) & 1);
            lit[r * COLUMNS + 7 + c] = (uint8_t)((ones[c] >> r) & 1);
        }
}

void board_extra_init(void) { show(0); }

void board_report(void)
{
    static unsigned count;
    show(++count % 100);
}

void board_idle(void)
{
    static unsigned calls;
    if (++calls % 32u)                             /* the next LED every 32nd call: plenty for the eye */
        return;
    for (int tries = 0; tries < ROWS * COLUMNS; tries++) {
        next = (next + 1) % (ROWS * COLUMNS);
        if (lit[next])
            break;
    }
    uint32_t moder = REG32(GPIOF) & ~0x3FFFFFu;    /* PF0-PF10 inputs */
    REG32(GPIOF) = moder;
    if (!lit[next])
        return;
    unsigned anode = led_lines[next][0], cathode = led_lines[next][1];
    REG32(GPIOF + 0x18) = (1u << anode) | (1u << (cathode + 16));
    REG32(GPIOF) = moder | (1u << (2 * anode)) | (1u << (2 * cathode));
}
