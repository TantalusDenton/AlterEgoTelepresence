// AlterEgo gripper firmware configuration. Adjust pins and limits for your build.
// All limits marked COMMISSION are set during Docs/STATION_COMMISSIONING.md.
#pragma once

// ---- Pins (Arduino Uno/Nano numbering) -------------------------------------
#define PIN_SERVO        9    // servo signal only; servo power comes from the external 5-6 V supply
#define PIN_HX_DOUT      3    // HX711 DT
#define PIN_HX_SCK       4    // HX711 SCK
#define PIN_CURRENT_SENSE A0  // optional current sensor (e.g. ACS712-5A / INA169) on the servo supply
#define HAS_CURRENT_SENSE 0   // set to 1 only when a current sensor is actually fitted

// ---- Servo travel (COMMISSION) ---------------------------------------------
// Pulse widths for "fully open" and "fully closed" jaws. Find them with the
// servo disconnected from the jaw linkage first, then with the jaw fitted, and
// stay a few degrees inside the mechanical stops so the servo never stalls.
#define SERVO_OPEN_US     1100
#define SERVO_CLOSED_US   1900
#define SERVO_RATE_PERMILLE_PER_S 700   // ramp speed (0..1000 travel per second)
#define BACKOFF_PERMILLE  25            // open this much after a force/stall stop

// ---- Safety ---------------------------------------------------------------
#define HOST_TIMEOUT_MS   1000  // no valid host command -> freeze in place (HOST_TIMEOUT)
#define STATUS_PERIOD_MS  100   // unsolicited #STATUS rate
#define DEFAULT_FORCE_LIMIT_MN 4000   // stop closing above 4 N on the load-cell axis
#define MAX_FORCE_LIMIT_MN     9000   // never accept a limit above ~90 % of rating
#define STALL_CURRENT_MA  1800  // sustained current that means the servo is stalled (COMMISSION)
#define STALL_TIME_MS     300
#define HARD_CURRENT_MA   2600  // immediate detach above this (protects the 5 V 3 A supply)

// ---- Load cell (1 kg bar cell + HX711, channel A gain 128) -----------------
#define RATED_LOAD_G      1000
#define SATURATION_MARGIN 0.95f // report saturation at 95 % of rating
#define HX_TIMEOUT_MS     400   // no conversion for this long -> HX711 fault
#define HX_STUCK_SAMPLES  80    // identical raw readings in a row -> sensor fault
#define FORCE_FILTER_ALPHA 0.3f // exponential moving average
