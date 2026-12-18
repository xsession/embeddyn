// Uno bench: a BME280 weather sensor, an SSD1306 OLED, a MAX7219 LED matrix and a fan on an L298N.
#include <Wire.h>
#include <Adafruit_BME280.h>
#include <Adafruit_SSD1306.h>
#include <LedControl.h>

Adafruit_BME280 bme;                       // I2C 0x76
Adafruit_SSD1306 oled(128, 64, &Wire);     // I2C 0x3C
LedControl matrix(12, 11, 10, 1);          // DIN D12, CLK D11, CS D10
const int FAN_EN = 5, FAN_IN1 = 7, FAN_IN2 = 8;

void setup() {
  Serial.begin(115200);
  pinMode(LED_BUILTIN, OUTPUT);
  pinMode(FAN_IN1, OUTPUT);
  pinMode(FAN_IN2, OUTPUT);
  digitalWrite(FAN_IN1, HIGH);             // forward
  digitalWrite(FAN_IN2, LOW);
  if (!bme.begin(0x76)) Serial.println(F("no BME280"));
  if (!oled.begin(SSD1306_SWITCHCAPVCC, 0x3C)) Serial.println(F("no OLED"));
  matrix.shutdown(0, false);
  matrix.setIntensity(0, 6);
  Serial.println(F("Uno bench ready"));
}

void loop() {
  float t = bme.readTemperature(), h = bme.readHumidity(), p = bme.readPressure() / 100.0;
  int fan = constrain(map((int)(t * 10), 200, 600, 0, 255), 0, 255);   // 20 C: off, 60 C: full
  analogWrite(FAN_EN, fan);
  int bars = constrain((int)((t - 20) / 5), 0, 8);                       // 5 C per column from 20 C
  for (int col = 0; col < 8; col++)
    matrix.setColumn(0, col, col < bars ? 0xFF : 0x00);
  oled.clearDisplay();
  oled.setTextColor(SSD1306_WHITE);
  oled.setTextSize(2);
  oled.setCursor(0, 0);
  oled.print(t, 1); oled.print(F(" C"));
  oled.setTextSize(1);
  oled.setCursor(0, 24); oled.print(F("Humidity ")); oled.print(h, 0); oled.print(F(" %"));
  oled.setCursor(0, 36); oled.print(F("Pressure ")); oled.print(p, 0); oled.print(F(" hPa"));
  oled.setCursor(0, 52); oled.print(F("Fan ")); oled.print(fan * 100 / 255); oled.print(F(" %"));
  oled.display();
  Serial.print(F("T=")); Serial.print(t, 1); Serial.print(F(" C  H=")); Serial.print(h, 0);
  Serial.print(F(" %  fan=")); Serial.print(fan * 100 / 255); Serial.println(F(" %"));
  digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));
  delay(250);
}
