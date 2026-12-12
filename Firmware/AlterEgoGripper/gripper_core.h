// AlterEgo gripper core logic: protocol v1, servo ramp, load cell, safety.
// Platform independent (no Arduino headers) so it is unit-tested on a PC.
// No dynamic memory, no String, no blocking waits.
#pragma once
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "config.h"

#define AEG_PROTOCOL 1
#define AEG_FW_VERSION "1.0.0"
#define AEG_LINE_MAX 64

struct GripperHal {
    virtual uint32_t nowMs() = 0;
    virtual void servoAttach() = 0;
    virtual void servoWriteUs(uint16_t us) = 0;
    virtual void servoDetach() = 0;
    virtual bool hxReady() = 0;
    virtual int32_t hxRead() = 0;          // signed 24-bit value
    virtual int32_t currentMa() = 0;       // -1 when no sensor is fitted
    virtual void writeLine(const char* s) = 0;
    virtual bool loadCalibration(int32_t& offset, float& countsPerGram) = 0;
    virtual void saveCalibration(int32_t offset, float countsPerGram) = 0;
    virtual ~GripperHal() {}
};

enum AegFault : uint8_t { F_NONE = 0, F_HOST_TIMEOUT, F_STALL, F_OVERCURRENT, F_HX711 };

static inline uint8_t aegCrc8(const char* s, size_t n) {
    uint8_t crc = 0;
    for (size_t i = 0; i < n; ++i) {
        crc ^= (uint8_t)s[i];
        for (uint8_t b = 0; b < 8; ++b) crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07) : (uint8_t)(crc << 1);
    }
    return crc;
}

class GripperCore {
public:
    explicit GripperCore(GripperHal& hal) : hal_(hal) {}

    void begin() {
        uint32_t now = hal_.nowMs();
        lastHostMs_ = lastStatusMs_ = lastHxMs_ = lastStepMs_ = now;
        float cpg = 0;
        int32_t off = 0;
        if (hal_.loadCalibration(off, cpg) && cpg > 1.0f) { offset_ = off; countsPerGram_ = cpg; calibrated_ = true; }
        // Servo stays detached at boot: a reset must never move the jaws.
        attached_ = false;
    }

    // Feed received bytes one at a time.
    void onByte(char c) {
        if (c == '\r') return;
        if (c == '\n') {
            if (overflow_) reply(0, false, "?", "OVERFLOW");
            else if (len_ > 0) { line_[len_] = 0; handleLine(); }
            len_ = 0; overflow_ = false;
            return;
        }
        if (len_ < AEG_LINE_MAX - 1) line_[len_++] = c; else overflow_ = true;
    }

    void update() {
        uint32_t now = hal_.nowMs();
        // Host watchdog: freeze in place, do not open (would drop a held object).
        if (now - lastHostMs_ > HOST_TIMEOUT_MS && fault_ == F_NONE) {
            fault_ = F_HOST_TIMEOUT;
            target_ = pos_;
        }
        readLoadCell(now);
        checkCurrent(now);
        stepServo(now);
        if (now - lastStatusMs_ >= STATUS_PERIOD_MS) { lastStatusMs_ = now; sendStatus(); }
    }

    // Accessors for tests.
    int pos() const { return (int)pos_; }
    int target() const { return (int)target_; }
    bool attached() const { return attached_; }
    AegFault fault() const { return fault_; }
    bool saturated() const { return saturated_; }
    bool hxHealthy() const { return hxHealthy_; }
    int32_t forceMn() const { return forceMn_; }
    bool limitHit() const { return limitHit_; }

private:
    GripperHal& hal_;
    char line_[AEG_LINE_MAX];
    uint8_t len_ = 0;
    bool overflow_ = false;
    float pos_ = 0, target_ = 0;           // permille closed
    bool attached_ = false;
    AegFault fault_ = F_NONE;
    uint32_t lastHostMs_ = 0, lastStatusMs_ = 0, lastHxMs_ = 0, lastStepMs_ = 0, stallSinceMs_ = 0;
    bool stallTiming_ = false;
    int32_t raw_ = 0, lastRaw_ = 0, offset_ = 0, forceMn_ = 0, forceLimitMn_ = DEFAULT_FORCE_LIMIT_MN;
    uint16_t sameCount_ = 0;
    float filtered_ = 0, countsPerGram_ = 0;
    bool haveRaw_ = false, hxHealthy_ = false, saturated_ = false, calibrated_ = false, limitHit_ = false;

    static const char* faultName(AegFault f) {
        switch (f) {
            case F_HOST_TIMEOUT: return "HOST_TIMEOUT";
            case F_STALL: return "STALL";
            case F_OVERCURRENT: return "OVERCURRENT";
            case F_HX711: return "HX711";
            default: return "NONE";
        }
    }

    bool latched() const { return fault_ == F_STALL || fault_ == F_OVERCURRENT; }

    void send(char* buf) {
        size_t n = strlen(buf);
        uint8_t crc = aegCrc8(buf, n);
        snprintf(buf + n, 5, "*%02X", crc);
        hal_.writeLine(buf);
    }

    int statusFields(char* out, size_t cap) {
        return snprintf(out, cap, "pos=%d tgt=%d mv=%d att=%d fmn=%ld raw=%ld sat=%d hx=%d cal=%d lim=%d flt=%s",
                        attached_ ? (int)(pos_ + 0.5f) : -1, (int)(target_ + 0.5f),
                        (attached_ && (int)pos_ != (int)target_) ? 1 : 0, attached_ ? 1 : 0,
                        (long)forceMn_, (long)raw_, saturated_ ? 1 : 0, hxHealthy_ ? 1 : 0,
                        calibrated_ ? 1 : 0, limitHit_ ? 1 : 0, faultName(fault_));
    }

    void sendStatus() {
        char buf[140];
        int n = snprintf(buf, sizeof(buf), "#STATUS ");
        statusFields(buf + n, sizeof(buf) - n - 4);
        send(buf);
    }

    void reply(unsigned seq, bool ok, const char* cmd, const char* extra) {
        char buf[140];
        int n = snprintf(buf, sizeof(buf), "!%u %s %s", seq, ok ? "OK" : "ERR", cmd);
        if (extra && *extra) snprintf(buf + n, sizeof(buf) - n - 4, " %s", extra);
        send(buf);
    }

    void replyStatus(unsigned seq, const char* cmd) {
        char fields[110];
        statusFields(fields, sizeof(fields));
        reply(seq, true, cmd, fields);
    }

    void handleLine() {
        char* star = strrchr(line_, '*');
        if (line_[0] != '@' || !star || strlen(star) != 3) { reply(0, false, "?", "FRAME"); return; }
        unsigned crc = (unsigned)strtoul(star + 1, nullptr, 16);
        if (crc != aegCrc8(line_, (size_t)(star - line_))) { reply(0, false, "?", "CRC"); return; }
        *star = 0;
        char* tokens[4] = {0};
        uint8_t count = 0;
        for (char* p = line_ + 1; *p && count < 4;) {
            while (*p == ' ') ++p;
            if (!*p) break;
            tokens[count++] = p;
            while (*p && *p != ' ') ++p;
            if (*p) *p++ = 0;
        }
        if (count < 2) { reply(0, false, "?", "FRAME"); return; }
        char* end = nullptr;
        unsigned long seq = strtoul(tokens[0], &end, 10);
        if (*end || seq < 1 || seq > 65535) { reply(0, false, "?", "SEQ"); return; }
        lastHostMs_ = hal_.nowMs();
        if (fault_ == F_HOST_TIMEOUT) fault_ = F_NONE;
        execute((unsigned)seq, tokens[1], count > 2 ? tokens[2] : nullptr);
    }

    bool argInt(const char* a, long lo, long hi, long& out) {
        if (!a) return false;
        char* end = nullptr;
        out = strtol(a, &end, 10);
        return *end == 0 && out >= lo && out <= hi;
    }

    void execute(unsigned seq, const char* cmd, const char* arg) {
        long v = 0;
        if (!strcmp(cmd, "HELLO")) {
            char extra[60];
            snprintf(extra, sizeof(extra), "proto=%d fw=%s rated_g=%d", AEG_PROTOCOL, AEG_FW_VERSION, RATED_LOAD_G);
            reply(seq, true, cmd, extra);
        } else if (!strcmp(cmd, "GET_STATUS")) {
            replyStatus(seq, cmd);
        } else if (!strcmp(cmd, "SET_GRIP")) {
            if (!argInt(arg, 0, 1000, v)) { reply(seq, false, cmd, "BAD_ARG"); return; }
            if (latched()) { reply(seq, false, cmd, "FAULT"); return; }
            if (!attached_) attachAt((float)v);
            // Closing further is refused while the force limit is active.
            if (limitHit_ && v > target_) { reply(seq, false, cmd, "FORCE_LIMIT"); return; }
            if (v < target_) limitHit_ = false;
            target_ = (float)v;
            replyStatus(seq, cmd);
        } else if (!strcmp(cmd, "RELEASE")) {
            if (fault_ == F_OVERCURRENT) { reply(seq, false, cmd, "FAULT"); return; }
            if (!attached_) attachAt(0);
            target_ = 0; limitHit_ = false;
            replyStatus(seq, cmd);
        } else if (!strcmp(cmd, "STOP")) {
            target_ = pos_;
            replyStatus(seq, cmd);
        } else if (!strcmp(cmd, "READ_FORCE")) {
            char extra[70];
            snprintf(extra, sizeof(extra), "fmn=%ld raw=%ld sat=%d hx=%d cal=%d", (long)forceMn_, (long)raw_,
                     saturated_ ? 1 : 0, hxHealthy_ ? 1 : 0, calibrated_ ? 1 : 0);
            reply(seq, true, cmd, extra);
        } else if (!strcmp(cmd, "CALIBRATE_ZERO")) {
            if (!hxHealthy_) { reply(seq, false, cmd, "HX_UNAVAILABLE"); return; }
            offset_ = (int32_t)filtered_;
            if (calibrated_) hal_.saveCalibration(offset_, countsPerGram_);
            reply(seq, true, cmd, "");
        } else if (!strcmp(cmd, "CALIBRATE_SCALE")) {
            // Hang a known reference mass (grams) along the cell's calibrated axis.
            if (!argInt(arg, 10, RATED_LOAD_G, v)) { reply(seq, false, cmd, "BAD_ARG"); return; }
            if (!hxHealthy_) { reply(seq, false, cmd, "HX_UNAVAILABLE"); return; }
            float cpg = (filtered_ - (float)offset_) / (float)v;
            if (cpg < 0) cpg = -cpg;
            if (cpg < 1.0f) { reply(seq, false, cmd, "NO_SIGNAL"); return; }
            countsPerGram_ = cpg; calibrated_ = true;
            hal_.saveCalibration(offset_, countsPerGram_);
            reply(seq, true, cmd, "");
        } else if (!strcmp(cmd, "SET_FORCE_LIMIT")) {
            if (!argInt(arg, 100, MAX_FORCE_LIMIT_MN, v)) { reply(seq, false, cmd, "BAD_ARG"); return; }
            forceLimitMn_ = (int32_t)v;
            reply(seq, true, cmd, "");
        } else if (!strcmp(cmd, "CLEAR_FAULT")) {
            if (fault_ != F_HX711) fault_ = F_NONE;
            stallTiming_ = false;
            reply(seq, true, cmd, "");
        } else {
            reply(seq, false, cmd, "UNKNOWN_CMD");
        }
    }

    void attachAt(float p) {
        // First command after boot: the real jaw position is unknown, so start there.
        pos_ = target_ = p;
        hal_.servoAttach();
        hal_.servoWriteUs(toUs(pos_));
        attached_ = true;
        lastStepMs_ = hal_.nowMs();
    }

    static uint16_t toUs(float p) {
        return (uint16_t)(SERVO_OPEN_US + (SERVO_CLOSED_US - SERVO_OPEN_US) * (p / 1000.0f) + 0.5f);
    }

    void stepServo(uint32_t now) {
        uint32_t dt = now - lastStepMs_;
        lastStepMs_ = now;
        if (!attached_) return;
        // Force limit along the load-cell axis while closing.
        if (calibrated_ && hxHealthy_ && target_ > pos_ &&
            (forceMn_ > forceLimitMn_ || -forceMn_ > forceLimitMn_ || saturated_)) {
            limitHit_ = true;
            target_ = pos_ - BACKOFF_PERMILLE < 0 ? 0 : pos_ - BACKOFF_PERMILLE;
        }
        float step = SERVO_RATE_PERMILLE_PER_S * (float)dt / 1000.0f;
        float d = target_ - pos_;
        if (d > step) d = step; else if (d < -step) d = -step;
        if (d != 0) { pos_ += d; hal_.servoWriteUs(toUs(pos_)); }
    }

    void checkCurrent(uint32_t now) {
        int32_t ma = hal_.currentMa();
        if (ma < 0 || !attached_) return;
        if (ma > HARD_CURRENT_MA) {
            hal_.servoDetach();
            attached_ = false;
            fault_ = F_OVERCURRENT;
            return;
        }
        if (ma > STALL_CURRENT_MA) {
            if (!stallTiming_) { stallTiming_ = true; stallSinceMs_ = now; }
            else if (now - stallSinceMs_ > STALL_TIME_MS && fault_ != F_STALL) {
                fault_ = F_STALL;
                target_ = pos_ - BACKOFF_PERMILLE < 0 ? 0 : pos_ - BACKOFF_PERMILLE;
            }
        } else {
            stallTiming_ = false;
        }
    }

    void readLoadCell(uint32_t now) {
        if (hal_.hxReady()) {
            int32_t r = hal_.hxRead();
            lastHxMs_ = now;
            sameCount_ = (haveRaw_ && r == lastRaw_) ? sameCount_ + 1 : 0;
            lastRaw_ = raw_ = r;
            filtered_ = haveRaw_ ? filtered_ + FORCE_FILTER_ALPHA * ((float)r - filtered_) : (float)r;
            haveRaw_ = true;
            hxHealthy_ = sameCount_ < HX_STUCK_SAMPLES;
            const int32_t rail = 0x7FFFFF - 2048;
            bool adcSat = r >= rail || r <= -rail;
            float grams = calibrated_ ? (filtered_ - (float)offset_) / countsPerGram_ : 0.0f;
            forceMn_ = (int32_t)(grams * 9.80665f);
            float ag = grams < 0 ? -grams : grams;
            saturated_ = adcSat || ag >= RATED_LOAD_G * SATURATION_MARGIN;
        } else if (now - lastHxMs_ > HX_TIMEOUT_MS) {
            hxHealthy_ = false;
        }
        if (!hxHealthy_ && fault_ == F_NONE) fault_ = F_HX711;
        if (hxHealthy_ && fault_ == F_HX711) fault_ = F_NONE;
    }
};
