// What to set before you build. Both boards get the same firmware; the ROLE jumper says which end a board is.
#pragma once
#include <stdint.h>

// CHANGE THIS KEY. Boards only listen to boards with the same key; without your own, anybody with this example can talk to your bus.
constexpr uint8_t kNetworkKey[16] = {'c', 'h', 'a', 'n', 'g', 'e', '-', 't', 'h', 'i', 's', '-', 'k', 'e', 'y', '!'};
constexpr uint8_t kNetwork = 1;               // another number for a second pair of bridges near this one
constexpr uint8_t kWifiChannel = 6;           // 1 ... 13, the same on both boards

// The pins of an ESP32-WROOM (on a WROVER, 16 and 17 belong to its PSRAM: take others)
constexpr int kPinRole = 13;                  // open: the computer's end (RS-232). Jumper to GND: the field end (RS-485)
constexpr int kPinRx = 16;                    // from the receiver's output (MAX3232 R1OUT, MAX3485 RO)
constexpr int kPinTx = 17;                    // to the driver's input (MAX3232 T1IN, MAX3485 DI)
constexpr int kPinDriver = 4;                 // MAX3485 DE and /RE together: high while the field end sends
constexpr int kPinLink = 2;                   // LED: on while the other board is heard
constexpr int kPinTraffic = 18;               // LED: a short flash for every frame

// The wired ports until you set others on the console ("port 9600 8N1")
constexpr uint32_t kComputerBaud = 115200;
constexpr char kComputerFormat[] = "8N1";
constexpr uint32_t kFieldBaud = 19200;        // Modbus RTU's usual setting
constexpr char kFieldFormat[] = "8E1";

constexpr uint32_t kJoinMs = 10;              // a frame that is no complete Modbus frame yet may go on after a pause this long
constexpr uint32_t kStaleMs = 500;            // an older frame is dropped: a late command does harm
