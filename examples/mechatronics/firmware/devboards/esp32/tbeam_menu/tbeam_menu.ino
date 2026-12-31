// A menu on the T-Beam's SSD1306, walked through with an MPR121 touch keypad (12 electrodes, 3 x 4).
//
//   I2C      SDA 21, SCL 22: SSD1306 0x3C, MPR121 0x5A (the board's power chip is at 0x34)
//   IRQ      MPR121 IRQ -> GPIO25 (optional: see USE_IRQ)
//   console  115200 baud. Keys work there too: u d b e, and i = I2C scan, t = touch readings, ? = help
//
// Libraries: U8g2. Board: esp32:esp32:t-beam.
#include <U8g2lib.h>
#include <Wire.h>
#include "menu.h"
#include "mpr121.h"

static const int SDA_PIN = 21, SCL_PIN = 22, LED_PIN = 4, IRQ_PIN = 25;
static const bool USE_IRQ = false;      // true once IRQ is wired: then I2C is read only when something changed

static U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, SCL_PIN, SDA_PIN);
static Mpr121 touch;
static bool touchFound;

// -- keys ------------------------------------------------------------------------------------------------------------
// Which electrode is which key. Touch each pad, read its number on the console, and write it here.
//    0  1  2        .    UP    .
//    3  4  5       BACK  ENTER .
//    6  7  8        .    DOWN  .
//    9 10 11        .     .    .
static const Key KEYMAP[12] = {
  Key::None, Key::Up,    Key::None,
  Key::Back, Key::Enter, Key::None,
  Key::None, Key::Down,  Key::None,
  Key::None, Key::None,  Key::None,
};
static const unsigned long REPEAT_AFTER = 500, REPEAT_EVERY = 120;      // ms, for a held UP or DOWN

// -- what the menu changes -------------------------------------------------------------------------------------------
static int contrast = 128, blinkMs = 500, ledOn = 1;
static const char *notice = nullptr;    // a message over the menu until the next key
static char noticeText[64];

static void setContrast(int value) { oled.setContrast(value); }
static void say(const char *text) { snprintf(noticeText, sizeof noticeText, "%s", text); notice = noticeText; }
static void showUptime() { snprintf(noticeText, sizeof noticeText, "Up %lu s", millis() / 1000); notice = noticeText; }
static void showHeap() { snprintf(noticeText, sizeof noticeText, "Free %u B", (unsigned)ESP.getFreeHeap()); notice = noticeText; }
static void showTouch() { say(touchFound ? "MPR121 found" : "No MPR121"); }
static void restart() { ESP.restart(); }

// -- the menu: add a line here and it is on the screen --------------------------------------------------------------
static const Item displayItems[] = {number("Contrast", &contrast, 0, 255, 15, setContrast)};
static const Menu displayMenu = {"Display", displayItems, 1};

static const Item ledItems[] = {number("LED on", &ledOn, 0, 1, 1), number("Blink ms", &blinkMs, 100, 2000, 100)};
static const Menu ledMenu = {"LED", ledItems, 2};

static const Item infoItems[] = {command("Uptime", showUptime), command("Memory", showHeap), command("Touch chip", showTouch)};
static const Menu infoMenu = {"Info", infoItems, 3};

static const Item mainItems[] = {submenu("Display", &displayMenu), submenu("LED", &ledMenu), submenu("Info", &infoMenu),
                                 command("Restart", restart)};
static const Menu mainMenu = {"T-Beam", mainItems, 4};

static MenuWalker walker(&mainMenu);

// -- screen ----------------------------------------------------------------------------------------------------------
static void draw()
{
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x12_tf);
  oled.setDrawColor(1);
  oled.drawStr(2, 10, walker.menu().title);
  oled.drawHLine(0, 13, 128);
  if (notice) {
    oled.drawStr(2, 38, notice);
  } else {
    for (uint8_t row = 0; row < MenuWalker::ROWS && walker.top() + row < walker.menu().count; row++) {
      uint8_t index = walker.top() + row;
      const Item &item = walker.menu().items[index];
      int y = 15 + row * 12;
      bool chosen = index == walker.cursor();
      if (chosen)
        oled.drawBox(0, y, 128, 12);
      oled.setDrawColor(chosen ? 0 : 1);
      oled.drawStr(4, y + 10, item.label);
      if (item.sub)
        oled.drawStr(118, y + 10, ">");
      if (item.value) {
        char text[16];
        snprintf(text, sizeof text, chosen && walker.editing() ? "<%d>" : "%d", *item.value);
        oled.drawStr(124 - oled.getStrWidth(text), y + 10, text);
      }
      oled.setDrawColor(1);
    }
  }
  oled.sendBuffer();
}

static void press(Key key)
{
  if (key == Key::None)
    return;
  if (notice)
    notice = nullptr;                   // the first key only closes the message
  else
    walker.press(key);
  draw();
  Serial.printf("menu %s > %s%s\n", walker.menu().title, walker.item().label, walker.editing() ? " (editing)" : "");
}

// -- input -----------------------------------------------------------------------------------------------------------
static Key touchKey()
{
  static uint16_t last;
  static Key held = Key::None;
  static unsigned long next;
  if (!touchFound)
    return Key::None;
  if (!USE_IRQ || digitalRead(IRQ_PIN) == LOW) {
    uint16_t now = touch.touched();
    if (!touch.ok())
      return Key::None;                 // a failed read is no release
    uint16_t down = now & ~last;
    if (now != last)
      Serial.printf("touch 0x%03X\n", now);
    last = now;
    for (int i = 0; i < 12; i++)
      if (down >> i & 1) {
        Serial.printf("electrode %d\n", i);
        held = KEYMAP[i];
        next = millis() + REPEAT_AFTER;
        return held;
      }
    if (!now)
      held = Key::None;
  }
  if ((held == Key::Up || held == Key::Down) && (long)(millis() - next) >= 0) {
    next = millis() + REPEAT_EVERY;
    return held;
  }
  return Key::None;
}

static void scan()
{
  for (uint8_t a = 8; a < 0x78; a++) {
    Wire.beginTransmission(a);
    if (Wire.endTransmission() == 0)
      Serial.printf("i2c 0x%02X\n", a);
  }
  Serial.println("i2c scan done");
}

static void readings()
{
  for (uint8_t i = 0; i < 12; i++) {
    int base = touch.baseline(i), data = touch.data(i);
    Serial.printf("electrode %2d baseline %4d data %4d delta %4d\n", i, base, data, base - data);
  }
}

static Key consoleKey()
{
  switch (Serial.read()) {
  case 'u': return Key::Up;
  case 'd': return Key::Down;
  case 'b': return Key::Back;
  case 'e': return Key::Enter;
  case 'i': scan(); break;
  case 't': readings(); break;
  case '?': Serial.println("u d b e: keys, i: I2C scan, t: touch readings"); break;
  }
  return Key::None;
}

void setup()
{
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  pinMode(IRQ_PIN, INPUT_PULLUP);       // IRQ is open drain, low when a touch changed
  Wire.begin(SDA_PIN, SCL_PIN);
  oled.setBusClock(400000);
  oled.begin();
  oled.setContrast(contrast);
  touchFound = touch.begin();
  Serial.printf("\nT-Beam menu. MPR121 %s\n", touchFound ? "found" : "NOT found at 0x5A: type i to scan the bus");
  draw();
}

void loop()
{
  press(touchKey());
  press(consoleKey());
  digitalWrite(LED_PIN, ledOn && millis() / blinkMs % 2 ? LOW : HIGH);      // low = lit
  delay(5);
}
