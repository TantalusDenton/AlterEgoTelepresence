// AlterEgo Station gripper firmware (Arduino Uno/Nano/Mega compatible).
// One servo opens/closes the metal gripper; an HX711 reads the 1 kg bar load cell.
// Protocol: Firmware/AlterEgoGripper/PROTOCOL.md (v1). Logic: gripper_core.h.
//
// POWER: the servo is powered from the external regulated supply, never from the
// Arduino 5V pin, a GPIO or USB. Join supply GND, servo GND and Arduino GND.
// Use a PortaPow-style USB power blocker on the Linux-server USB cable so the
// Arduino is powered from its own supply rather than back-feeding the server.
#include <Servo.h>
#include <EEPROM.h>
#include "config.h"
#include "gripper_core.h"

namespace {
const uint16_t EEPROM_MAGIC = 0xAE61;

struct StoredCal {
    uint16_t magic;
    int32_t offset;
    float countsPerGram;
    uint8_t crc;
};

class ArduinoHal : public GripperHal {
public:
    Servo servo;
    uint32_t nowMs() override { return millis(); }
    void servoAttach() override { servo.attach(PIN_SERVO); }
    void servoWriteUs(uint16_t us) override { servo.writeMicroseconds(us); }
    void servoDetach() override { servo.detach(); }
    bool hxReady() override { return digitalRead(PIN_HX_DOUT) == LOW; }
    int32_t hxRead() override {
        // 24 bits MSB first, then one extra pulse selects channel A, gain 128.
        // Total ~ 50 us with interrupts off; well under the HX711 60 us SCK-high limit per bit.
        uint32_t value = 0;
        noInterrupts();
        for (uint8_t i = 0; i < 24; ++i) {
            digitalWrite(PIN_HX_SCK, HIGH);
            delayMicroseconds(1);
            value = (value << 1) | (digitalRead(PIN_HX_DOUT) ? 1 : 0);
            digitalWrite(PIN_HX_SCK, LOW);
            delayMicroseconds(1);
        }
        digitalWrite(PIN_HX_SCK, HIGH);
        delayMicroseconds(1);
        digitalWrite(PIN_HX_SCK, LOW);
        interrupts();
        if (value & 0x800000UL) value |= 0xFF000000UL;  // sign-extend
        return (int32_t)value;
    }
    int32_t currentMa() override {
#if HAS_CURRENT_SENSE
        // COMMISSION: convert for your sensor. Example ACS712-5A: 185 mV/A, 2.5 V at 0 A.
        long mv = (long)analogRead(PIN_CURRENT_SENSE) * 5000L / 1023L;
        long ma = (mv - 2500L) * 1000L / 185L;
        return ma < 0 ? -ma : ma;
#else
        return -1;
#endif
    }
    void writeLine(const char* s) override { Serial.println(s); }
    bool loadCalibration(int32_t& offset, float& cpg) override {
        StoredCal c;
        EEPROM.get(0, c);
        if (c.magic != EEPROM_MAGIC || c.crc != aegCrc8((const char*)&c, sizeof(c) - 1)) return false;
        offset = c.offset;
        cpg = c.countsPerGram;
        return true;
    }
    void saveCalibration(int32_t offset, float cpg) override {
        StoredCal c{EEPROM_MAGIC, offset, cpg, 0};
        c.crc = aegCrc8((const char*)&c, sizeof(c) - 1);
        EEPROM.put(0, c);
    }
};

ArduinoHal hal;
GripperCore core(hal);
}  // namespace

void setup() {
    pinMode(PIN_HX_DOUT, INPUT);
    pinMode(PIN_HX_SCK, OUTPUT);
    digitalWrite(PIN_HX_SCK, LOW);  // HX711 powers down if SCK stays high > 60 us
    Serial.begin(115200);
    core.begin();                   // servo intentionally left detached
}

void loop() {
    // Bounded per-iteration work: drain at most 64 bytes, then service the core.
    for (uint8_t i = 0; i < 64 && Serial.available(); ++i) core.onByte((char)Serial.read());
    core.update();
}
