// The sentences of a GPS receiver, character by character. Plain C++: tests/mechatronics/test_lora_gps.py runs it on the computer.
#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

struct GpsFix {
  bool valid = false;
  int32_t latitude = 0, longitude = 0;      // 1e-7 degrees
  int16_t altitude = 0;                     // m
  uint16_t speed = 0;                       // 0.1 km/h
  uint8_t satellites = 0;
  uint8_t hour = 0, minute = 0, second = 0;
  uint32_t sentences = 0, broken = 0;
};

class Nmea {
 public:
  GpsFix fix;

  // True when a sentence with a position (or without one) has ended.
  bool feed(char c) {
    if (c == '$') {
      length_ = 0;
      return false;
    }
    if (c != '\n' && c != '\r') {
      if (length_ < sizeof text_ - 1) text_[length_++] = c;
      return false;
    }
    if (length_ == 0) return false;
    text_[length_] = 0;
    length_ = 0;
    return sentence();
  }

 private:
  bool sentence() {
    char* star = strrchr(text_, '*');
    uint8_t sum = 0;
    for (char* p = text_; star && p < star; p++) sum ^= (uint8_t)*p;
    if (!star || strlen(star) != 3 || strtoul(star + 1, nullptr, 16) != sum) {
      fix.broken++;
      return false;
    }
    *star = 0;
    char* field[20] = {};
    int count = 0;
    for (char* p = text_; p && count < 20; count++) {
      field[count] = p;
      p = strchr(p, ',');
      if (p) *p++ = 0;
    }
    fix.sentences++;
    if (strlen(field[0]) != 5) return false;
    if (!strcmp(field[0] + 2, "GGA") && count >= 10) {
      fix.satellites = (uint8_t)atoi(field[7]);
      fix.altitude = (int16_t)atof(field[9]);
      return false;
    }
    if (!strcmp(field[0] + 2, "RMC") && count >= 8) {
      if (strlen(field[1]) >= 6) {
        fix.hour = two(field[1]);
        fix.minute = two(field[1] + 2);
        fix.second = two(field[1] + 4);
      }
      fix.valid = field[2][0] == 'A';
      if (fix.valid) {
        fix.latitude = angle(field[3], field[4][0] == 'S');
        fix.longitude = angle(field[5], field[6][0] == 'W');
        fix.speed = (uint16_t)(atof(field[7]) * 18.52 + 0.5);
      }
      return true;
    }
    return false;
  }

  static uint8_t two(const char* p) { return (uint8_t)((p[0] - '0') * 10 + p[1] - '0'); }

  // ddmm.mmmmm or dddmm.mmmmm, in whole numbers: a float would be metres off
  static int32_t angle(const char* p, bool negative) {
    const char* point = strchr(p, '.');
    const int whole = point ? (int)(point - p) : (int)strlen(p);
    if (whole < 3) return 0;
    int32_t degrees = 0;
    for (int i = 0; i < whole - 2; i++) degrees = degrees * 10 + (p[i] - '0');
    int64_t minutes = ((p[whole - 2] - '0') * 10 + (p[whole - 1] - '0')) * 10000000LL;
    int64_t place = 1000000;
    for (const char* d = point ? point + 1 : ""; *d >= '0' && *d <= '9' && place; d++, place /= 10) minutes += (*d - '0') * place;
    const int32_t value = degrees * 10000000 + (int32_t)((minutes + 30) / 60);
    return negative ? -value : value;
  }

  char text_[90];
  size_t length_ = 0;
};
