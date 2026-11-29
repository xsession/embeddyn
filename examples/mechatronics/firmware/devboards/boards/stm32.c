/* STM32 boards (L0, L4, U5): GPIO MODER/PUPDR/IDR/BSRR and the USART v2 (CR1, BRR, ISR, TDR). The board is
 * chosen with -DBOARD_<NAME>; each block gives the RCC enables, the LED and button pins and the console USART. */
#include "board.h"

struct pin {
    char port;
    uint8_t number;
    uint8_t active_low;
};

#if defined(BOARD_NUCLEO_L476RG)
const char board_name[] = "NUCLEO-L476RG";
#define GPIO_BASE 0x48000000u
static const struct pin led0 = {'A', 5, 0};
static const struct pin button = {'C', 13, 1};          /* B1, active low */
#define HAS_BUTTON 1
#define USART 0x40004400u                                /* USART2, the ST-LINK virtual COM port */
static void clocks(void) { REG32(0x4002104Cu) |= 0x1FFu; REG32(0x40021058u) |= 1u << 17; }
#elif defined(BOARD_STM32L496G_DISCO)
const char board_name[] = "32L496GDISCOVERY";
#define GPIO_BASE 0x48000000u
static const struct pin led0 = {'B', 13, 1};            /* LD2 green, active low */
static const struct pin button = {'C', 13, 0};          /* joystick SEL, active high */
#define HAS_BUTTON 1
#define USART 0x40004400u                                /* USART2, the ST-LINK virtual COM port */
static void clocks(void) { REG32(0x4002104Cu) |= 0x1FFu; REG32(0x40021058u) |= 1u << 17; }
#elif defined(BOARD_STM32L0538_DISCO)
const char board_name[] = "32L0538DISCOVERY";
#define GPIO_BASE 0x50000000u
static const struct pin led0 = {'A', 5, 0};             /* LD4 green */
static const struct pin led1 = {'B', 4, 0};             /* LD3 red */
#define HAS_LED1 1
static const struct pin button = {'A', 0, 0};           /* B1, active high */
#define HAS_BUTTON 1
#define USART 0x40013800u                                /* USART1 (PA9/PA10) */
static void clocks(void) { REG32(0x4002102Cu) |= 0x9Fu; REG32(0x40021034u) |= 1u << 14; }
#elif defined(BOARD_ARDUINO_UNO_Q)
const char board_name[] = "Arduino UNO Q (STM32U585)";
#define GPIO_BASE 0x42020000u
static const struct pin led0 = {'H', 10, 1};            /* LED3 red = LED_BUILTIN, active low */
static const struct pin led1 = {'H', 11, 1};            /* LED3 green, active low */
#define HAS_LED1 1
#define USART 0x40013800u                                /* USART1 on D0/D1 (Serial1) */
static void clocks(void) { REG32(0x46020C8Cu) |= 0x1FFu; REG32(0x46020CA4u) |= 1u << 14; }
#else
#error "choose a board: -DBOARD_NUCLEO_L476RG, -DBOARD_STM32L496G_DISCO, -DBOARD_STM32L0538_DISCO, -DBOARD_ARDUINO_UNO_Q"
#endif

#ifdef HAS_LED1
const int board_leds = 2;
#else
const int board_leds = 1;
#endif
#ifdef HAS_BUTTON
const int board_has_button = 1;
#else
const int board_has_button = 0;
#endif

static uint32_t port_base(char port) { return GPIO_BASE + 0x400u * (uint32_t)(port - 'A'); }

static void pin_write(const struct pin *p, int on)
{
    int high = on ? !p->active_low : p->active_low;
    REG32(port_base(p->port) + 0x18u) = high ? (1u << p->number) : (1u << (p->number + 16));    /* BSRR */
}

static void pin_output(const struct pin *p)
{
    uint32_t g = port_base(p->port);
    pin_write(p, 0);
    REG32(g) = (REG32(g) & ~(3u << (2 * p->number))) | (1u << (2 * p->number));              /* MODER: output */
}

void board_init(void)
{
    clocks();
    pin_output(&led0);
#ifdef HAS_LED1
    pin_output(&led1);
#endif
#ifdef HAS_BUTTON
    uint32_t g = port_base(button.port);
    REG32(g) &= ~(3u << (2 * button.number));                                                  /* MODER: input */
    REG32(g + 0x0Cu) = (REG32(g + 0x0Cu) & ~(3u << (2 * button.number)))                      /* PUPDR */
                       | ((button.active_low ? 1u : 2u) << (2 * button.number));
#endif
    REG32(USART + 0x00u) = 0;                       /* CR1 */
    REG32(USART + 0x0Cu) = 0x23u;                   /* BRR: 115200 from 4 MHz (the emulator ignores the rate) */
    REG32(USART + 0x00u) = (1u << 3) | 1u;          /* TE, UE */
}

void led_set(int index, int on)
{
#ifdef HAS_LED1
    if (index == 1) {
        pin_write(&led1, on);
        return;
    }
#endif
    (void)index;
    pin_write(&led0, on);
}

int button_pressed(void)
{
#ifdef HAS_BUTTON
    int level = (int)((REG32(port_base(button.port) + 0x10u) >> button.number) & 1u);           /* IDR */
    return button.active_low ? !level : level;
#else
    return 0;
#endif
}

void uart_putc(char c)
{
    while (!(REG32(USART + 0x1Cu) & (1u << 7))) {   /* ISR.TXE */
    }
    REG32(USART + 0x28u) = (uint8_t)c;              /* TDR */
}
