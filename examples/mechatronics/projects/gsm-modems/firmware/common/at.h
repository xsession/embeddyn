// A modem that speaks AT commands: send one, wait for its answer, and keep the lines that come unasked.
#pragma once
#include <Arduino.h>

class Modem {
 public:
  Modem(HardwareSerial& port, const char* name) : port_(port), name_(name) {}

  // Presses PWRKEY and waits until the module answers. The pin drives a transistor, as on most boards: high presses.
  bool begin(int rx, int tx, int key, uint32_t baud, uint32_t press) {
    port_.setRxBufferSize(1024);
    port_.begin(baud, SERIAL_8N1, rx, tx);
    pinMode(key, OUTPUT);
    digitalWrite(key, LOW);
    delay(100);
    if (!ask("AT", 300)) {                                    // it may still be on from before
      digitalWrite(key, HIGH);
      delay(press);
      digitalWrite(key, LOW);
      const uint32_t start = millis();
      while (!ask("AT", 300)) {
        if (millis() - start > 15000) return false;
      }
    }
    return ask("ATE0") && ask("AT+CMGF=1");
  }

  // Waits for the network: 1 at home, 5 roaming.
  bool waitForNetwork(const char* question, uint32_t limit) {
    for (const uint32_t start = millis(); millis() - start < limit; delay(500)) {
      if (!ask(question)) continue;
      const int comma = answer.indexOf(',');
      const int state = comma < 0 ? 0 : answer.substring(comma + 1).toInt();
      if (state == 1 || state == 5) return true;
    }
    return false;
  }

  // True for OK. What stood before it is in `answer`.
  bool ask(const String& command, uint32_t limit = 2000) {
    port_.print(command);
    port_.print('\r');
    return wait(limit);
  }

  // A command that asks for a text with "> ".
  bool give(const String& command, const String& text, uint32_t limit = 10000) {
    port_.print(command);
    port_.print('\r');
    for (const uint32_t start = millis(); port_.read() != '>';) {
      if (millis() - start > 3000) return false;
      delay(1);
    }
    port_.print(text);
    port_.write(0x1A);
    return wait(limit);
  }

  bool sms(const String& to, const String& text) {
    const bool good = give("AT+CMGS=\"" + to + "\"", text);
    Serial.printf("%s: text message to %s: %s (%s)\n", name_, to.c_str(), text.c_str(), good ? "sent" : "NOT sent");
    return good;
  }

  // The next line that came unasked, or "".
  String unasked() {
    pump();
    if (count_ == 0) return "";
    const String first = lines_[0];
    for (int i = 1; i < count_; i++) lines_[i - 1] = lines_[i];
    count_--;
    return first;
  }

  // Waits for the line that starts so; others stay for unasked(). True when it ends in ",0": all went well.
  bool news(const char* start, uint32_t limit) {
    for (const uint32_t from = millis(); millis() - from < limit; delay(5)) {
      pump();
      for (int i = 0; i < count_; i++) {
        if (!lines_[i].startsWith(start)) continue;
        const bool good = lines_[i].endsWith(",0");
        for (count_--; i < count_; i++) lines_[i] = lines_[i + 1];
        return good;
      }
    }
    return false;
  }

  // Reads the message of a "+CMTI: ..." line and deletes it.
  bool readSms(const String& line, String& from, String& text) {
    const String index = line.substring(line.lastIndexOf(',') + 1);
    if (!ask("AT+CMGR=" + index)) return false;
    const int end = answer.indexOf('\n');
    from = answer.substring(0, end);
    for (int i = 0; i < 3; i++) from = from.substring(from.indexOf('"') + 1);
    from = from.substring(0, from.indexOf('"'));
    text = answer.substring(end + 1);
    text.trim();
    ask("AT+CMGD=" + index);
    return true;
  }

  String answer;

 private:
  bool wait(uint32_t limit) {
    answer = "";
    String line;
    for (const uint32_t start = millis(); millis() - start < limit;) {
      if (!next(line)) {
        delay(1);
        continue;
      }
      if (line == "OK") return true;
      if (line == "ERROR" || line.startsWith("+CME ERROR") || line.startsWith("+CMS ERROR")) {
        answer = line;
        return false;
      }
      if (isNews(line)) keep(line);
      else answer += (answer.length() ? "\n" : "") + line;
    }
    return false;
  }
  static bool isNews(const String& line) {
    for (const char* start : {"+CMTI:", "+QMTRECV:", "+QMTSTAT:", "+QMTOPEN:", "+QMTCONN:", "+QMTPUB:", "+QIURC:", "RING", "RDY", "APP RDY", "Call Ready"}) {
      if (line.startsWith(start)) return true;
    }
    return false;
  }
  void keep(const String& line) {
    if (count_ < 8) lines_[count_++] = line;
  }
  void pump() {
    String line;
    while (next(line)) keep(line);
  }
  bool next(String& line) {
    while (port_.available()) {
      const char c = port_.read();
      if (c == '\n' || c == '\r') {
        if (part_.length() == 0) continue;
        line = part_;
        part_ = "";
        return true;
      }
      part_ += c;
    }
    return false;
  }

  HardwareSerial& port_;
  const char* name_;
  String part_, lines_[8];
  int count_ = 0;
};
