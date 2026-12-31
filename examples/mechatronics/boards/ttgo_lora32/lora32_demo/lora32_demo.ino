// The dev-board demo on the TTGO LoRa32 boards (ESP32): the LED blinks, the console (UART0, 115200 baud) and the OLED count the blinks,
// and the LoRa chip is asked who it is. The pins come from the Arduino variant of each revision. On V2.0 the LED hangs on the OLED's
// clock wire (GPIO22), so it is left alone. Build: ./build.sh (Arduino ESP32 core, U8g2).
#include <SPI.h>
#include <U8g2lib.h>
#include <Wire.h>

static const bool kLed = LED_BUILTIN != OLED_SCL;
static U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, OLED_SCL, OLED_SDA);
static char radio[32];

static void show(unsigned count) {
  char text[16];
  snprintf(text, sizeof text, "blink %u", count);
  oled.clearBuffer();
  oled.setFont(u8g2_font_ncenB10_tr);
  oled.drawStr(0, 14, "LoRa32 demo");
  oled.setFont(u8g2_font_logisoso18_tr);
  oled.drawStr(0, 42, text);
  oled.setFont(u8g2_font_6x12_tf);
  oled.drawStr(0, 62, radio);
  oled.sendBuffer();
}

void setup() {
  Serial.begin(115200);
  if (kLed) pinMode(LED_BUILTIN, OUTPUT);
#if OLED_RST == 16 && OLED_SCL == 15
  pinMode(OLED_RST, OUTPUT);                                 // V1: the display's reset is a pin of the ESP32
  digitalWrite(OLED_RST, LOW);
  delay(20);
  digitalWrite(OLED_RST, HIGH);
#endif
  pinMode(LORA_CS, OUTPUT);
  digitalWrite(LORA_CS, HIGH);
  pinMode(LORA_RST, OUTPUT);
  digitalWrite(LORA_RST, LOW);
  delay(1);
  digitalWrite(LORA_RST, HIGH);
  delay(10);
  SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI);
  SPI.beginTransaction(SPISettings(8000000, MSBFIRST, SPI_MODE0));
  digitalWrite(LORA_CS, LOW);
  SPI.transfer(0x42);
  const int version = SPI.transfer(0);
  digitalWrite(LORA_CS, HIGH);
  SPI.endTransaction();
  snprintf(radio, sizeof radio, version == 0x12 ? "SX127x, version 0x%02X" : "no LoRa chip (0x%02X)", version);
  oled.begin();
  show(0);
  Serial.printf("\nembeddyn dev-board demo on TTGO LoRa32 (ESP32): LED blinks\n%s\n", radio);
}

void loop() {
  static unsigned count;
  count++;
  if (kLed) digitalWrite(LED_BUILTIN, HIGH);
  Serial.printf("blink %u\n", count);
  show(count);
  delay(250);
  if (kLed) digitalWrite(LED_BUILTIN, LOW);
  delay(250);
}
