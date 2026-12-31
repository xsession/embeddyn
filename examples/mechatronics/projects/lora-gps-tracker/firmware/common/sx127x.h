// A LoRa radio SX1276/77/78/79 on SPI, as far as the two programs need it: send, listen, strength.
#pragma once
#include <Arduino.h>
#include <SPI.h>

class Sx127x {
 public:
  // The pins of the board (LORA_CS and so on) come from its Arduino variant.
  bool begin(uint32_t hertz, uint8_t spreading, uint8_t dbm) {
    pinMode(LORA_CS, OUTPUT);
    digitalWrite(LORA_CS, HIGH);
    pinMode(LORA_IRQ, INPUT);
    pinMode(LORA_RST, OUTPUT);
    digitalWrite(LORA_RST, LOW);
    delay(1);
    digitalWrite(LORA_RST, HIGH);
    delay(10);
    SPI.begin(LORA_SCK, LORA_MISO, LORA_MOSI);
    version = read(0x42);
    if (version != 0x12) return false;
    write(0x01, 0x80);                                       // sleep: only then LoRa can be chosen
    delay(5);
    write(0x01, 0x88);                                       // LoRa, below 779 MHz
    const uint64_t steps = ((uint64_t)hertz << 19) / 32000000;
    write(0x06, steps >> 16);
    write(0x07, steps >> 8);
    write(0x08, steps);
    write(0x09, 0x80 | (dbm - 2));                           // PA_BOOST, 2 to 17 dBm
    write(0x0C, 0x23);                                       // best receiver gain
    write(0x0E, 0);
    write(0x0F, 0);
    write(0x1D, 0x72);                                       // 125 kHz, coding 4/5, with header
    write(0x1E, spreading << 4 | 0x04);                      // with check sum
    write(0x26, spreading >= 11 ? 0x0C : 0x04);
    write(0x39, 0x12);                                       // private network
    write(0x01, 0x89);
    return true;
  }

  // Returns when the packet has left.
  void send(const uint8_t* data, uint8_t length) {
    write(0x01, 0x89);
    write(0x0D, 0);
    select(0x80);
    for (uint8_t i = 0; i < length; i++) SPI.transfer(data[i]);
    release();
    write(0x22, length);
    write(0x40, 0x40);                                       // DIO0: sent
    write(0x01, 0x8B);
    while (!digitalRead(LORA_IRQ)) delay(1);
    write(0x12, 0xFF);
  }

  void listen() {
    write(0x40, 0);                                          // DIO0: received
    write(0x01, 0x8D);
  }

  // The length of a packet that came, 0 if none; -1 for one with a wrong check sum.
  int receive(uint8_t* data, uint8_t room) {
    if (!digitalRead(LORA_IRQ)) return 0;
    const uint8_t flags = read(0x12);
    write(0x12, 0xFF);
    if (flags & 0x20) return -1;
    const uint8_t length = min(read(0x13), room);
    snr = (int8_t)read(0x19) / 4.0f;
    rssi = -164 + read(0x1A) + (snr < 0 ? (int)snr : 0);
    write(0x0D, read(0x10));
    select(0);
    for (uint8_t i = 0; i < length; i++) data[i] = SPI.transfer(0);
    release();
    return length;
  }

  uint8_t version = 0;
  int rssi = 0;
  float snr = 0;

 private:
  void select(uint8_t first) {
    SPI.beginTransaction(SPISettings(8000000, MSBFIRST, SPI_MODE0));
    digitalWrite(LORA_CS, LOW);
    SPI.transfer(first);
  }
  void release() {
    digitalWrite(LORA_CS, HIGH);
    SPI.endTransaction();
  }
  uint8_t read(uint8_t at) {
    select(at);
    const uint8_t value = SPI.transfer(0);
    release();
    return value;
  }
  void write(uint8_t at, uint8_t value) {
    select(at | 0x80);
    SPI.transfer(value);
    release();
  }
};
