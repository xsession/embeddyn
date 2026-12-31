// The air between the two boards (radio_espnow.cpp).
#pragma once
#include <stddef.h>
#include <stdint.h>

using RadioReceive = void (*)(const uint8_t* packet, size_t size);     // called from another task

bool radioBegin(RadioReceive receive);
void radioSend(const uint8_t* packet, size_t size);
const char* radioName();
