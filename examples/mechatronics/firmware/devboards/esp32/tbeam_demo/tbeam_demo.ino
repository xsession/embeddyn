// The dev-board demo on the LilyGO T-Beam V1.1 (ESP32), as an Arduino sketch: the LED (GPIO4, active low) blinks
// and the console (UART0, 115200 baud) counts the blinks; while the IO38 button is held the LED stays on and the
// console says so. The SSD1306 OLED (I2C SDA 21, SCL 22) shows the count. Build: ./build.sh (Arduino ESP32 core,
// FQBN esp32:esp32:t-beam, U8g2).
#include <U8g2lib.h>
#include <Wire.h>

static const int LED = 4, BUTTON = 38;
static U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, 22, 21);

static void led(bool on) { digitalWrite(LED, on ? LOW : HIGH); }

static void show(unsigned count)
{
  oled.clearBuffer();
  oled.setFont(u8g2_font_ncenB10_tr);
  oled.drawStr(0, 16, "embeddyn demo");
  oled.setFont(u8g2_font_logisoso24_tr);
  char text[16];
  snprintf(text, sizeof text, "blink %u", count);
  oled.drawStr(0, 54, text);
  oled.sendBuffer();
}

void setup()
{
  Serial.begin(115200);
  pinMode(LED, OUTPUT);
  led(false);
  pinMode(BUTTON, INPUT);              // external pull-up on the board
  oled.begin();
  show(0);
  Serial.print("\nembeddyn dev-board demo on LilyGO T-Beam V1.1 (ESP32): LED blinks\n");
}

void loop()
{
  static unsigned count;
  static bool held;
  bool on = count & 1;
  if (!held)
    led(on);
  if (on) {
    unsigned n = count / 2 + 1;
    Serial.printf("blink %u\n", n);
    show(n);
  }
  for (unsigned long until = millis() + 250; millis() < until;) {
    bool now = digitalRead(BUTTON) == LOW;
    if (now != held) {
      held = now;
      led(now);
      Serial.print(now ? "button pressed\n" : "button released\n");
    }
    delay(5);
  }
  count++;
}
