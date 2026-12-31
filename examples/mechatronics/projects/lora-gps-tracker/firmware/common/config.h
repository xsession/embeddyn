// What both programs must agree on.
#pragma once
#include <stdint.h>

static const uint32_t kFrequency = 433175000;   // Hz. The board labelled 433/470 MHz does both: 470300000, for example, in China.
static const uint8_t kSpreading = 9;            // 7 fast and near, 12 slow and far
static const uint8_t kPower = 10;               // dBm, the limit for 433 MHz in most of Europe
static const uint32_t kEvery = 3000;            // ms between two reports: 185 ms on the air, 6 % of the time (10 % are allowed there)
