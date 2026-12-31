// The radio link of the bridge: takes a frame at one end and gives it out once, whole and in order at the other, or not at all.
// Plain C++ without Arduino, so that it can be tested on a computer (tests/mechatronics/test_wireless_bridge.py).
//
// A packet: network, type, session (4), sequence (2), part, parts, data (0 ... 200), tag (8). The tag is SipHash-2-4 of all before
// it with the network's key: a packet that was damaged or comes from a stranger is ignored. Nothing is encrypted.
// A frame goes in parts of 200 bytes. Every part is repeated until it is acknowledged, six times at most.
#pragma once
#include <stdint.h>
#include <string.h>

constexpr size_t kMaxFrame = 1024;            // of the wired side; Modbus RTU has 256 at most
constexpr size_t kMaxPart = 200;
constexpr size_t kHead = 10, kTag = 8;
constexpr size_t kMaxPacket = kHead + kMaxPart + kTag;       // ESP-NOW carries 250

inline uint64_t sipHash(const uint8_t key[16], const uint8_t* data, size_t size) {
  auto load = [](const uint8_t* p) { uint64_t v = 0; for (int i = 7; i >= 0; i--) v = v << 8 | p[i]; return v; };
  auto rotate = [](uint64_t v, int n) { return v << n | v >> (64 - n); };
  const uint64_t k0 = load(key), k1 = load(key + 8);
  uint64_t a = k0 ^ 0x736f6d6570736575ULL, b = k1 ^ 0x646f72616e646f6dULL, c = k0 ^ 0x6c7967656e657261ULL, d = k1 ^ 0x7465646279746573ULL;
  auto rounds = [&](int n) {
    while (n--) {
      a += b; b = rotate(b, 13) ^ a; a = rotate(a, 32); c += d; d = rotate(d, 16) ^ c;
      a += d; d = rotate(d, 21) ^ a; c += b; b = rotate(b, 17) ^ c; c = rotate(c, 32);
    }
  };
  size_t at = 0;
  for (; at + 8 <= size; at += 8) { const uint64_t m = load(data + at); d ^= m; rounds(2); a ^= m; }
  uint8_t last[8] = {0, 0, 0, 0, 0, 0, 0, uint8_t(size)};
  memcpy(last, data + at, size - at);
  const uint64_t m = load(last);
  d ^= m; rounds(2); a ^= m; c ^= 0xff; rounds(4);
  return a ^ b ^ c ^ d;
}

/** CRC-16 of Modbus RTU; a whole frame with its CRC gives 0. */
inline uint16_t modbusCrc(const uint8_t* data, size_t size) {
  uint16_t crc = 0xFFFF;
  while (size--) {
    crc ^= *data++;
    for (int i = 0; i < 8; i++) crc = crc & 1 ? (crc >> 1) ^ 0xA001 : crc >> 1;
  }
  return crc;
}

inline bool isModbusFrame(const uint8_t* data, size_t size) { return size >= 4 && size <= 256 && modbusCrc(data, size) == 0; }

class Link {
 public:
  using Send = void (*)(void* context, const uint8_t* packet, size_t size);          // onto the air
  using Deliver = void (*)(void* context, const uint8_t* frame, size_t size);        // out of the wired port

  struct Counts { uint32_t sent = 0, received = 0, repeats = 0, lost = 0, strangers = 0; };

  static constexpr uint32_t kAckMs = 12, kTries = 6, kHelloMs = 1000, kGoneMs = 3500;

  /** `session` is a new random number at every start: the other end then knows that the sequence begins anew. */
  void begin(const uint8_t* key, uint8_t network, uint32_t session, Send send, Deliver deliver, void* context) {
    key_ = key; network_ = network; session_ = session; send_ = send; deliver_ = deliver; context_ = context;
  }

  bool idle() const { return size_ == 0; }
  bool up(uint32_t now) const { return heard_ && now - heardAt_ < kGoneMs; }
  const Counts& counts() const { return counts_; }

  /** Take a frame for the other end. False: one is still on its way, or it is empty or too long. */
  bool frame(const uint8_t* data, size_t size, uint32_t now) {
    if (!idle() || size == 0 || size > kMaxFrame) return false;
    memcpy(out_, data, size);
    size_ = size; part_ = 0; tries_ = 0; sequence_++;
    sendPart(now);
    return true;
  }

  /** Call it often: repeats what was not acknowledged and says hello. */
  void poll(uint32_t now) {
    if (!idle() && now - sentAt_ >= kAckMs) {
      if (tries_ >= kTries) { size_ = 0; counts_.lost++; }
      else { counts_.repeats++; sendPart(now); }
    }
    if (!greeted_ || now - helloAt_ >= kHelloMs) { greeted_ = true; helloAt_ = now; packet(kHello, session_, 0, 0, 1, nullptr, 0); }
  }

  /** A packet from the air. */
  void receive(const uint8_t* p, size_t size, uint32_t now) {
    if (size < kHead + kTag || size > kMaxPacket || p[0] != network_) return;
    const size_t body = size - kTag;
    const uint64_t tag = sipHash(key_, p, body);
    uint8_t wrong = 0;
    for (size_t i = 0; i < kTag; i++) wrong |= p[body + i] ^ uint8_t(tag >> 8 * i);
    if (wrong) { counts_.strangers++; return; }
    const uint32_t session = uint32_t(p[2]) | uint32_t(p[3]) << 8 | uint32_t(p[4]) << 16 | uint32_t(p[5]) << 24;
    const uint16_t sequence = uint16_t(p[6] | p[7] << 8);
    const uint8_t part = p[8], parts = p[9];
    if (p[1] == kAck) {                       // names the session of the board whose part it confirms
      if (session != session_) return;
      heard_ = true; heardAt_ = now;
      if (idle() || sequence != sequence_ || part != part_) return;
      if (++part_ >= partsOf(size_)) { size_ = 0; counts_.sent++; return; }
      tries_ = 0; sendPart(now);
      return;
    }
    if (session == session_) return;          // an echo of our own
    heard_ = true; heardAt_ = now;
    if (p[1] != kData || parts == 0 || part >= parts) return;
    packet(kAck, session, sequence, part, parts, nullptr, 0);
    if (session != theirs_ || sequence != theirSequence_) {
      if (part != 0) return;                  // the beginning is missing: the frame is given up
      theirs_ = session; theirSequence_ = sequence; next_ = 0; length_ = 0;
    }
    if (part != next_) return;                // had it already: the acknowledgement was lost
    const size_t data = body - kHead;
    if (length_ + data > kMaxFrame) return;
    memcpy(in_ + length_, p + kHead, data);
    length_ += data; next_++;
    if (next_ == parts) { counts_.received++; deliver_(context_, in_, length_); }
  }

 private:
  enum Type : uint8_t { kData = 1, kAck = 2, kHello = 3 };

  static size_t partsOf(size_t size) { return (size + kMaxPart - 1) / kMaxPart; }

  void sendPart(uint32_t now) {
    const size_t at = part_ * kMaxPart, left = size_ - at;
    tries_++; sentAt_ = now;
    packet(kData, session_, sequence_, part_, uint8_t(partsOf(size_)), out_ + at, left < kMaxPart ? left : kMaxPart);
  }

  void packet(Type type, uint32_t session, uint16_t sequence, uint8_t part, uint8_t parts, const uint8_t* data, size_t size) {
    uint8_t p[kMaxPacket] = {network_, type, uint8_t(session), uint8_t(session >> 8), uint8_t(session >> 16), uint8_t(session >> 24),
                             uint8_t(sequence), uint8_t(sequence >> 8), part, parts};
    if (size) memcpy(p + kHead, data, size);
    const uint64_t tag = sipHash(key_, p, kHead + size);
    for (size_t i = 0; i < kTag; i++) p[kHead + size + i] = uint8_t(tag >> 8 * i);
    send_(context_, p, kHead + size + kTag);
  }

  const uint8_t* key_ = nullptr;
  Send send_ = nullptr;
  Deliver deliver_ = nullptr;
  void* context_ = nullptr;
  uint32_t session_ = 0, sentAt_ = 0, helloAt_ = 0, heardAt_ = 0, theirs_ = 0;
  uint16_t sequence_ = 0, theirSequence_ = 0;
  uint8_t network_ = 0, part_ = 0, next_ = 0;
  uint32_t tries_ = 0;
  bool heard_ = false, greeted_ = false;
  size_t size_ = 0, length_ = 0;
  uint8_t out_[kMaxFrame], in_[kMaxFrame];
  Counts counts_;
};
