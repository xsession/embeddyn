// What the tracker sends: 18 bytes, the lowest byte first. Plain C++, like nmea.h.
#pragma once
#include <math.h>
#include <stdint.h>

struct Report {
  static const uint8_t SIZE = 18, MAGIC = 0x47;
  uint8_t id = 0, satellites = 0;
  bool valid = false;
  uint16_t number = 0, speed = 0;           // speed: 0.1 km/h
  int32_t latitude = 0, longitude = 0;      // 1e-7 degrees
  int16_t altitude = 0;

  void write(uint8_t* b) const {
    b[0] = MAGIC;
    b[1] = id;
    put(b + 2, number, 2);
    put(b + 4, (uint32_t)latitude, 4);
    put(b + 8, (uint32_t)longitude, 4);
    put(b + 12, (uint16_t)altitude, 2);
    put(b + 14, speed, 2);
    b[16] = satellites;
    b[17] = valid;
  }
  bool read(const uint8_t* b, int length) {
    if (length != SIZE || b[0] != MAGIC) return false;
    id = b[1];
    number = (uint16_t)get(b + 2, 2);
    latitude = (int32_t)get(b + 4, 4);
    longitude = (int32_t)get(b + 8, 4);
    altitude = (int16_t)get(b + 12, 2);
    speed = (uint16_t)get(b + 14, 2);
    satellites = b[16];
    valid = b[17] & 1;
    return true;
  }

 private:
  static void put(uint8_t* b, uint32_t v, int n) { for (int i = 0; i < n; i++) b[i] = (uint8_t)(v >> 8 * i); }
  static uint32_t get(const uint8_t* b, int n) { uint32_t v = 0; for (int i = 0; i < n; i++) v |= (uint32_t)b[i] << 8 * i; return v; }
};

// Metres and compass degrees from one place to another, good for the reach of a LoRa radio.
inline void wayTo(int32_t lat0, int32_t lon0, int32_t lat1, int32_t lon1, float* metres, float* bearing) {
  const float north = (lat1 - lat0) * 0.011132f, east = (lon1 - lon0) * 0.011132f * cosf(lat0 * 1.7453293e-9f);
  *metres = sqrtf(north * north + east * east);
  const float d = atan2f(east, north) * 57.29578f;
  *bearing = d < 0 ? d + 360 : d;
}
