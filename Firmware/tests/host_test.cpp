// Host-side unit tests for gripper_core.h (g++ -std=c++17). No Arduino required.
#include <cassert>
#include <cstdio>
#include <string>
#include <vector>
#include "../AlterEgoGripper/gripper_core.h"

struct FakeHal : GripperHal {
    uint32_t t = 0;
    bool attached = false, ready = true;
    uint16_t us = 0;
    int32_t raw = 0, noise = 0, current = -1;
    std::vector<std::string> out;
    int32_t calOffset = 0; float calCpg = 0; bool haveCal = false;
    uint32_t nowMs() override { return t; }
    void servoAttach() override { attached = true; }
    void servoWriteUs(uint16_t v) override { us = v; }
    void servoDetach() override { attached = false; }
    bool hxReady() override { return ready; }
    int32_t hxRead() override { noise = (noise + 7) % 13; return raw + noise - 6; }
    int32_t currentMa() override { return current; }
    void writeLine(const char* s) override { out.emplace_back(s); }
    bool loadCalibration(int32_t& o, float& c) override { o = calOffset; c = calCpg; return haveCal; }
    void saveCalibration(int32_t o, float c) override { calOffset = o; calCpg = c; haveCal = true; }
};

static std::string frame(unsigned seq, const char* body) {
    char buf[80];
    snprintf(buf, sizeof(buf), "@%u %s", seq, body);
    char out[90];
    snprintf(out, sizeof(out), "%s*%02X\n", buf, aegCrc8(buf, strlen(buf)));
    return out;
}

static void feed(GripperCore& c, const std::string& s) { for (char ch : s) c.onByte(ch); }

static bool lastContains(FakeHal& h, const char* needle) {
    for (auto it = h.out.rbegin(); it != h.out.rend(); ++it)
        if (it->rfind("!", 0) == 0) return it->find(needle) != std::string::npos;
    return false;
}

static void run(GripperCore& c, FakeHal& h, uint32_t ms, uint32_t step = 10, unsigned* seq = nullptr) {
    for (uint32_t i = 0; i < ms; i += step) {
        h.t += step;
        if (seq && i % 200 == 0) feed(c, frame((*seq)++, "GET_STATUS"));
        c.update();
    }
}

int main() {
    int passed = 0;
    {   // CRC matches the Python implementation (crc8 of "@1 HELLO" == 0x4D computed by the host tests)
        const char* s = "123456789";
        assert(aegCrc8(s, 9) == 0xF4);   // CRC-8/SMBUS check value
        ++passed;
    }
    {   // Boot never moves the servo; HELLO reports protocol version.
        FakeHal h; GripperCore c(h); c.begin();
        run(c, h, 500);
        assert(!h.attached && !c.attached());
        feed(c, frame(1, "HELLO"));
        assert(lastContains(h, "!1 OK HELLO proto=1"));
        ++passed;
    }
    {   // Bad CRC, bad frames and overflow are rejected without side effects.
        FakeHal h; GripperCore c(h); c.begin();
        feed(c, "@1 SET_GRIP 1000*00\n");
        assert(lastContains(h, "ERR ? CRC") && !c.attached());
        feed(c, std::string(200, 'A') + "\n");
        assert(lastContains(h, "OVERFLOW"));
        feed(c, frame(2, "SET_GRIP 5000"));
        assert(lastContains(h, "!2 ERR SET_GRIP BAD_ARG"));
        feed(c, frame(3, "FLY_AWAY"));
        assert(lastContains(h, "UNKNOWN_CMD"));
        ++passed;
    }
    {   // SET_GRIP ramps (no jump), STOP freezes, RELEASE opens.
        FakeHal h; GripperCore c(h); c.begin();
        unsigned seq = 1;
        feed(c, frame(seq++, "SET_GRIP 0"));
        feed(c, frame(seq++, "SET_GRIP 1000"));
        run(c, h, 300, 10, &seq);
        assert(c.pos() > 100 && c.pos() < 400);   // ramping at ~700/s
        feed(c, frame(seq++, "STOP"));
        int held = c.pos();
        run(c, h, 300, 10, &seq);
        assert(c.pos() == held);
        feed(c, frame(seq++, "RELEASE"));
        run(c, h, 2000, 10, &seq);
        assert(c.pos() == 0 && h.us == SERVO_OPEN_US);
        ++passed;
    }
    {   // Host timeout freezes in place (does not open/drop) and is reported.
        FakeHal h; GripperCore c(h); c.begin();
        unsigned seq = 1;
        feed(c, frame(seq++, "SET_GRIP 0"));
        feed(c, frame(seq++, "SET_GRIP 1000"));
        run(c, h, 400);                           // host goes silent mid-move
        run(c, h, 1500);
        assert(c.fault() == F_HOST_TIMEOUT);
        int frozen = c.pos();
        assert(frozen > 0 && frozen < 1000);
        run(c, h, 500);
        assert(c.pos() == frozen);
        feed(c, frame(seq++, "GET_STATUS"));
        assert(c.fault() == F_NONE);
        ++passed;
    }
    {   // Calibration, force reporting, force limit stop with back-off, saturation.
        FakeHal h; GripperCore c(h); c.begin();
        unsigned seq = 1;
        h.raw = 1000;
        run(c, h, 300, 10, &seq);
        feed(c, frame(seq++, "CALIBRATE_ZERO"));
        assert(lastContains(h, "OK CALIBRATE_ZERO"));
        h.raw = 1000 + 400 * 200;                 // 200 g reference at 400 counts/g
        run(c, h, 300, 10, &seq);
        feed(c, frame(seq++, "CALIBRATE_SCALE 200"));
        assert(lastContains(h, "OK CALIBRATE_SCALE") && h.haveCal);
        run(c, h, 200, 10, &seq);
        assert(c.forceMn() > 1900 && c.forceMn() < 2030);   // 200 g ~= 1961 mN
        feed(c, frame(seq++, "SET_FORCE_LIMIT 1500"));
        h.raw = 1000;
        run(c, h, 300, 10, &seq);
        feed(c, frame(seq++, "SET_GRIP 0"));
        feed(c, frame(seq++, "SET_GRIP 1000"));
        run(c, h, 400, 10, &seq);
        h.raw = 1000 + 400 * 300;                 // object contact: ~2.9 N > 1.5 N limit
        run(c, h, 300, 10, &seq);
        assert(c.limitHit() && c.target() < c.pos() + 1);
        feed(c, frame(seq++, "SET_GRIP 1000"));
        assert(lastContains(h, "ERR SET_GRIP FORCE_LIMIT"));
        h.raw = 1000 + 400 * 990;                 // 990 g: beyond 95 % of the 1 kg rating
        run(c, h, 400, 10, &seq);
        assert(c.saturated());
        h.raw = 0x7FFFFF;                         // ADC rail
        run(c, h, 400, 10, &seq);
        assert(c.saturated());
        ++passed;
    }
    {   // HX711 timeout and stuck readings are sensor faults.
        FakeHal h; GripperCore c(h); c.begin();
        unsigned seq = 1;
        run(c, h, 200, 10, &seq);
        assert(c.hxHealthy());
        h.ready = false;
        run(c, h, 600, 10, &seq);
        assert(!c.hxHealthy() && c.fault() == F_HX711);
        h.ready = true;
        run(c, h, 100, 10, &seq);
        assert(c.hxHealthy() && c.fault() == F_NONE);
        ++passed;
    }
    {   // Stall (sustained current) latches and backs off; hard overcurrent detaches.
        FakeHal h; GripperCore c(h); c.begin();
        unsigned seq = 1;
        h.current = 300;
        feed(c, frame(seq++, "SET_GRIP 0"));
        feed(c, frame(seq++, "SET_GRIP 800"));
        run(c, h, 600, 10, &seq);
        h.current = STALL_CURRENT_MA + 100;
        run(c, h, 500, 10, &seq);
        assert(c.fault() == F_STALL && c.target() < c.pos() + 1);
        feed(c, frame(seq++, "SET_GRIP 1000"));
        assert(lastContains(h, "ERR SET_GRIP FAULT"));
        h.current = 300;
        feed(c, frame(seq++, "CLEAR_FAULT"));
        assert(c.fault() == F_NONE);
        h.current = HARD_CURRENT_MA + 100;
        run(c, h, 20, 10, &seq);
        assert(c.fault() == F_OVERCURRENT && !h.attached);
        ++passed;
    }
    {   // Status frames carry a valid CRC and the documented fields.
        FakeHal h; GripperCore c(h); c.begin();
        run(c, h, 150);
        const std::string& s = h.out.back();
        assert(s.rfind("#STATUS pos=-1 ", 0) == 0);
        size_t star = s.rfind('*');
        unsigned crc = strtoul(s.c_str() + star + 1, nullptr, 16);
        assert(crc == aegCrc8(s.c_str(), star));
        assert(s.find("att=0") != std::string::npos && s.find("flt=") != std::string::npos);
        ++passed;
    }
    printf("firmware host tests: %d passed\n", passed);
    return 0;
}
