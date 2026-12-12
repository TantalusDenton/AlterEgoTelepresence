# AlterEgo Station gripper firmware (Arduino)

`AlterEgoGripper/` drives the gripper servo and reads the HX711 load cell. It is
the only firmware in AlterEgo Station besides Klipper on the SKR Mini E3 V3.
Klipper owns X/Y/Z. The Arduino owns the jaws and nothing else.

- Board: any ATmega328P Arduino (Uno/Nano). Pins are in `config.h`.
- Libraries: only `Servo.h` and `EEPROM.h`, which ship with the Arduino IDE. The HX711 is bit-banged.
- No `String`, no `delay()` in the loop, and no blocking HX711 reads. The main loop is non-blocking.
- Build: open `AlterEgoGripper/AlterEgoGripper.ino` in the Arduino IDE or run `arduino-cli compile -b arduino:avr:uno`.
  This repository has only compiled the portable core on a PC (see host tests). It has **not**
  been compiled for AVR or flashed to a board.

## Wiring (verify against your parts)

| Signal | Arduino pin | Notes |
|---|---|---|
| Servo signal | D9 | Servo **power from an external 5–6 V supply** rated for stall current. Never power it from the Arduino 5 V pin. |
| Servo ground | GND | **Common ground**: join the servo supply ground and the Arduino GND. |
| HX711 DOUT | D3 | HX711 VCC to 5 V, GND to GND |
| HX711 SCK | D4 | |
| Current sense (optional) | A0 | e.g. ACS712 in series with servo V+. Set `HAS_CURRENT_SENSE 1` and the conversion in the `.ino`. |

The servo stays **detached (unpowered PWM) at boot** until the host sends a grip command.

## Serial protocol v1 (115200 8N1, line-based ASCII)

Host → device: `@<seq> <CMD> [arg]*<CC>\n`. Device → host: `!<seq> OK|ERR <CMD> [fields]*<CC>`.
Unsolicited status is `#STATUS <fields>*<CC>` at 5 Hz.

- `seq` is 1–65535. Every command gets exactly one reply with the same seq, so it serves as the command ID.
- `CC` is a CRC-8 (poly 0x07, init 0) over everything before `*`, written as two hex digits.
- Host lines are at most 63 characters. Longer lines are rejected with `ERR ? OVERFLOW`.
- Bad framing returns `ERR ? FRAME`, `ERR ? CRC` or `ERR ? SEQ`. The host times out a reply after 300 ms.

| Command | Arg | Effect |
|---|---|---|
| `HELLO` | | `proto=1 fw=… rated_g=1000`. The host refuses to run on a protocol mismatch. |
| `GET_STATUS` | | status fields |
| `SET_GRIP` | 0–1000 (‰ closed) | Rate-limited move toward target. Refused while a stall/overcurrent fault is latched, or when closing further after the force limit. |
| `RELEASE` | | Opens fully. |
| `STOP` | | Holds the current position. |
| `READ_FORCE` | | `fmn raw sat hx cal` |
| `CALIBRATE_ZERO` | | Tare with an empty gripper. |
| `CALIBRATE_SCALE` | grams (10–1000) | Scale from a known weight. Stored in EEPROM with a CRC. |
| `SET_FORCE_LIMIT` | mN (100–9000) | Grip force limit along the load-cell axis |
| `CLEAR_FAULT` | | Clears a latched fault. The host only sends it after an E-stop reset. |

Status fields: `pos tgt mv att fmn raw sat hx cal lim flt`. `pos` is -1 while the servo is detached.
`fmn` is the filtered force in millinewtons on the single load-cell axis. Faults are
`NONE`, `HOST_TIMEOUT`, `STALL`, `OVERCURRENT` and `HX711`.

## Safety behaviour

- **Host watchdog**: if no valid command arrives for 1 s, the jaws freeze (no further closing) and `HOST_TIMEOUT` is reported.
- **Force limit**: when the filtered force reaches the limit, the jaws stop and back off by 2.5 %.
- **Stall/overcurrent** (current sense fitted):
  - Sustained current above `STALL_CURRENT_MA` for 300 ms latches `STALL` and backs off.
  - Current above `HARD_CURRENT_MA` detaches the servo (`OVERCURRENT`).
- **Load cell health**:
  - The HX711 is unhealthy when there is no data for 400 ms or the raw value is stuck for 80 samples.
  - Readings at or above 95 % of full scale are flagged `sat=1`. The host treats them as unknown, not as a valid force.
- **1 kg is the load cell's rating, not a grip limit.** The reading is single-axis only. It is not a grip-force
  measurement in other directions.

## Commissioning current test

Do this before the first closed-loop grip. The steps are in `Docs/STATION_COMMISSIONING.md`, step 4:
- Measure the servo stall current with the jaws blocked, on the bench supply.
- Set `STALL_CURRENT_MA` to about 70 % of that value and `HARD_CURRENT_MA` to about 110 %.

## Host tests (no hardware)

```
g++ -std=c++17 -Wall -Wextra -Werror -fsanitize=address,undefined -I AlterEgoGripper tests/host_test.cpp -o host_test && ./host_test
```

These cover framing, CRC, sequence handling, the watchdog, the force limit, stall, saturation, HX711 loss and the detached-at-boot behaviour.
