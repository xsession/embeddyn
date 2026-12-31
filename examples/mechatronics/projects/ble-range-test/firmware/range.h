/* What the two boards of the range test agree on: the advertisement of the beacon.
 * Manufacturer's data, company 0xFFFF (for tests): 'R' 'T', number of the packet (32 bits), power in dBm. */
#pragma once
#include <stdint.h>

#define RANGE_COMPANY 0xFFFF
/* 0.625 ms each: 90 ms, to which Bluetooth adds 0..10 ms at random. A new number comes every 100 ms, so each one is sent at least once. */
#define RANGE_INTERVAL 0x90
#define RANGE_SIZE 9
