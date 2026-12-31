// The registers of an NXP MPR121 that a keypad needs (data sheet MPR121 Rev. 4, application note AN3944).
#pragma once
#include <Arduino.h>
#include <Wire.h>

class Mpr121 {
public:
  // False when nothing answers at the address or it does not look like an MPR121 after its reset.
  bool begin(uint8_t i2cAddress = 0x5A, uint8_t touch = 12, uint8_t release = 6)
  {
    address = i2cAddress;
    if (!write(0x80, 0x63))                       // soft reset
      return false;
    delay(1);
    if (read8(0x5C) != 0x10 || read8(0x5D) != 0x24)
      return false;
    for (uint8_t i = 0; i < 12; i++) {
      write(0x41 + 2 * i, touch);                 // touched: this many counts below the baseline
      write(0x42 + 2 * i, release);               // released: nearer than this. Smaller than touch
    }
    // how the baseline follows slow drift: rising, falling, touched (AN3944)
    static const uint8_t filter[][2] = {{0x2B, 0x01}, {0x2C, 0x01}, {0x2D, 0x0E}, {0x2E, 0x00}, {0x2F, 0x01}, {0x30, 0x05},
                                        {0x31, 0x01}, {0x32, 0x00}, {0x33, 0x00}, {0x34, 0x00}, {0x35, 0x00}};
    for (auto &f : filter)
      write(f[0], f[1]);
    write(0x5B, 0x11);                            // two samples have to agree before touch and release
    write(0x5D, 0x20);                            // 0.5 us charge time, a sample every ms, 4 samples a result
    write(0x7D, 200);                             // automatic charge currents for 3.3 V: upper limit,
    write(0x7F, 180);                             // target,
    write(0x7E, 130);                             // lower limit
    write(0x7B, 0x0B);
    return write(0x5E, 0x8C);              // run: 12 electrodes, baseline starts at the first reading
  }

  uint16_t touched() { return read16(0x00) & 0x0FFF; }          // reading it lets IRQ go high again
  uint16_t data(uint8_t electrode) { return read16(0x04 + 2 * electrode) & 0x3FF; }
  uint16_t baseline(uint8_t electrode) { return read8(0x1E + electrode) << 2; }
  bool ok() const { return good; }                              // did the last transfer work?

private:
  bool write(uint8_t reg, uint8_t value)
  {
    Wire.beginTransmission(address);
    Wire.write(reg);
    Wire.write(value);
    return good = Wire.endTransmission() == 0;
  }

  bool request(uint8_t reg, uint8_t count)
  {
    Wire.beginTransmission(address);
    Wire.write(reg);
    return good = Wire.endTransmission(false) == 0 && Wire.requestFrom((int)address, (int)count) == count;
  }

  uint8_t read8(uint8_t reg) { return request(reg, 1) ? Wire.read() : 0; }
  uint16_t read16(uint8_t reg)
  {
    if (!request(reg, 2))
      return 0;
    uint16_t low = Wire.read();
    return low | Wire.read() << 8;
  }

  uint8_t address = 0x5A;
  bool good = false;
};
