// A wireless serial cable: RS-232 of a computer at one end, RS-485 (Modbus RTU) at the other. Two ESP32 with this same program.
// What comes in at one end goes out at the other, frame by frame. The wiring and the settings: ../../README.md and config.h.
#include <Arduino.h>
#include <Preferences.h>

#include "config.h"
#include "link.h"
#include "radio.h"

struct Chunk { uint16_t size; uint32_t at; uint8_t data[kMaxFrame]; };
struct Packet { uint16_t size; uint8_t data[kMaxPacket]; };

static Link radioLink;
static Preferences store;
static QueueHandle_t chunks, packets;         // from the port and from the air, to loop()
static QueueHandle_t outgoing;                // from loop() to the port
static TaskHandle_t mainTask;
static bool field;                            // this board is the RS-485 end
static uint32_t baud, flashUntil, overruns, stale;
static char format[4];
static Chunk frame;                           // what came in at the port and has not gone out yet

struct Format { const char* name; uint32_t code; };
static const Format kFormats[] = {{"8N1", SERIAL_8N1}, {"8E1", SERIAL_8E1}, {"8O1", SERIAL_8O1}, {"8N2", SERIAL_8N2},
                                  {"7E1", SERIAL_7E1}, {"7O1", SERIAL_7O1}};

static const Format* formatOf(const char* name) {
  for (const Format& f : kFormats) if (!strcasecmp(f.name, name)) return &f;
  return nullptr;
}

// The port's own timer calls this when the line has been silent for the time of four characters: the end of a frame.
static void portReceived() {
  static Chunk chunk;
  while (Serial2.available()) {
    chunk.size = Serial2.read(chunk.data, sizeof chunk.data);
    if (!chunk.size) return;
    chunk.at = millis();
    if (xQueueSend(chunks, &chunk, 0) != pdTRUE) overruns++;
  }
  xTaskNotifyGive(mainTask);
}

static void radioReceived(const uint8_t* data, size_t size) {
  Packet packet;
  if (size > sizeof packet.data) return;
  packet.size = size;
  memcpy(packet.data, data, size);
  xQueueSend(packets, &packet, 0);
  xTaskNotifyGive(mainTask);
}

static void flash() { digitalWrite(kPinTraffic, HIGH); flashUntil = millis() + 40; }

static void toAir(void*, const uint8_t* packet, size_t size) { radioSend(packet, size); }

static void toPort(void*, const uint8_t* data, size_t size) {
  static Chunk chunk;
  chunk.size = size;
  memcpy(chunk.data, data, size);
  if (xQueueSend(outgoing, &chunk, 0) != pdTRUE) overruns++;
  flash();
}

/** Sends to the port in a task of its own: it waits for the last bit, and the radio must not wait with it. */
static void portWriter(void*) {
  static Chunk chunk;
  for (;;) {
    xQueueReceive(outgoing, &chunk, portMAX_DELAY);
    if (field) digitalWrite(kPinDriver, HIGH);
    Serial2.write(chunk.data, chunk.size);
    Serial2.flush();                          // the answer comes on the same two wires: let go of them at once
    if (field) digitalWrite(kPinDriver, LOW);
  }
}

static void openPort() {
  Serial2.end();
  Serial2.setRxBufferSize(2 * kMaxFrame);
  Serial2.setTxBufferSize(2 * kMaxFrame);
  Serial2.setClockSource(UART_CLK_SRC_APB);   // the fast clock: exact speeds and an exact silence
  Serial2.begin(baud, formatOf(format)->code, kPinRx, kPinTx);
  Serial2.setRxTimeout(4);
  Serial2.onReceive(portReceived, true);
}

static void tell() {
  const Link::Counts& c = radioLink.counts();
  Serial.printf("%s end, %s, port %lu %s, other end %s\n", field ? "field (RS-485)" : "computer (RS-232)", radioName(),
                (unsigned long)baud, format, radioLink.up(millis()) ? "there" : "NOT HEARD");
  Serial.printf("frames sent %lu received %lu lost %lu stale %lu overrun %lu, packets repeated %lu refused %lu\n", (unsigned long)c.sent,
                (unsigned long)c.received, (unsigned long)c.lost, (unsigned long)stale, (unsigned long)overruns,
                (unsigned long)c.repeats, (unsigned long)c.strangers);
}

static void command(char* line) {
  char* word = strtok(line, " ");
  if (!word) return;
  if (!strcasecmp(word, "port")) {
    const char *speed = strtok(nullptr, " "), *shape = strtok(nullptr, " ");
    const long wanted = speed ? atol(speed) : 0;
    const Format* f = formatOf(shape ? shape : format);
    if (wanted < 300 || wanted > 1000000 || !f) { Serial.println("port <300 ... 1000000> [8N1 8E1 8O1 8N2 7E1 7O1]"); return; }
    baud = wanted;
    strcpy(format, f->name);
    store.putUInt("baud", baud);
    store.putString("format", format);
    openPort();
  } else if (strcasecmp(word, "status")) {
    Serial.println("status | port <baud> [format]");
    return;
  }
  tell();
}

static void console() {
  static char line[40];
  static size_t size;
  while (Serial.available()) {
    const char c = Serial.read();
    if (c == '\r' || c == '\n') { line[size] = 0; size = 0; command(line); }
    else if (size < sizeof line - 1) line[size++] = c;
  }
}

/** Put what the port gave together to a frame, and hand it to the radio. */
static void sendFrames(uint32_t now) {
  static Chunk chunk;
  while (radioLink.idle()) {
    const bool whole = isModbusFrame(frame.data, frame.size) || (frame.size && now - frame.at >= kJoinMs);
    if (whole) {
      if (now - frame.at > kStaleMs) stale++;
      else if (radioLink.frame(frame.data, frame.size, now)) flash();
      frame.size = 0;
      continue;
    }
    if (xQueuePeek(chunks, &chunk, 0) != pdTRUE) return;
    if (frame.size + chunk.size > sizeof frame.data) { frame.at = now - kJoinMs; continue; }      // full: off with it
    xQueueReceive(chunks, &chunk, 0);
    memcpy(frame.data + frame.size, chunk.data, chunk.size);
    frame.size += chunk.size;
    frame.at = chunk.at;
  }
}

void setup() {
  mainTask = xTaskGetCurrentTaskHandle();
  Serial.begin(115200);
  pinMode(kPinRole, INPUT_PULLUP);
  pinMode(kPinDriver, OUTPUT);                // low: listen
  pinMode(kPinLink, OUTPUT);
  pinMode(kPinTraffic, OUTPUT);
  delay(2);
  field = digitalRead(kPinRole) == LOW;
  chunks = xQueueCreate(4, sizeof(Chunk));
  packets = xQueueCreate(8, sizeof(Packet));
  outgoing = xQueueCreate(3, sizeof(Chunk));

  store.begin("bridge");
  baud = store.getUInt("baud", field ? kFieldBaud : kComputerBaud);
  String kept = store.getString("format", field ? kFieldFormat : kComputerFormat);
  strcpy(format, formatOf(kept.c_str()) ? formatOf(kept.c_str())->name : "8N1");
  openPort();
  xTaskCreate(portWriter, "port", 3072, nullptr, 10, nullptr);

  radioLink.begin(kNetworkKey, kNetwork, esp_random(), toAir, toPort, nullptr);
  if (!radioBegin(radioReceived)) Serial.println("the radio does not start");
  tell();
}

void loop() {
  static Packet packet;
  static bool wasUp;
  ulTaskNotifyTake(pdTRUE, 1);                // until something comes, one millisecond at most
  while (xQueueReceive(packets, &packet, 0) == pdTRUE) radioLink.receive(packet.data, packet.size, millis());
  const uint32_t now = millis();
  radioLink.poll(now);
  sendFrames(now);
  const bool up = radioLink.up(now);
  if (up != wasUp) { wasUp = up; digitalWrite(kPinLink, up); tell(); }
  if (flashUntil && int32_t(now - flashUntil) >= 0) { flashUntil = 0; digitalWrite(kPinTraffic, LOW); }
  console();
}
