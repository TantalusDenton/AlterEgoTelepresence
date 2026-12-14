# AlterEgo Station commissioning

This is a one-time bring-up of the converted Ender-3. Do every step at the machine, with your hand on the
power switch. Until step 7 is signed off, the service caps all motion at **5 mm/s**
(`commissioning_speed_mm_s`). None of this has been run on real hardware by the software author. Record
the results in `STATION_HARDWARE_TEST.md`.

## 0. Electrical safety

- **The heaters are dead.**
  - Unplug the hotend cartridge, the bed heater and both thermistors from the SKR. Insulate the ends.
  - Never reconnect them, and never energise the removed wiring.
  - The Klipper config has no heater sections and holds PC8/PC9 low. That is a second layer, not a replacement.
- Power the SKR from the original 24 V PSU and plug it into the Linux server by USB.
  - The PortaPow (USB power blocker) goes between server and SKR, so the board is never back-powered over USB 5 V.
  - **Check data still passes**: `ls /dev/serial/by-id/` must list `usb-Klipper_stm32g0b1…`.
- **The servo is on its own supply.**
  - Use a 5–6 V supply rated at least twice the servo stall current.
  - Connect that supply's ground to the Arduino GND (common ground). Signal goes on D9.
  - Do not power the servo from the Arduino or from the SKR 5 V rail.
- HX711 on D3/D4 at 5 V. The load cell is mounted so that the gripping force acts along its sensing axis.

## 1. Klipper bring-up (motors unpowered moves)

1. Flash Klipper (STM32G0B1, 8 KiB bootloader, USB PA11/PA12) with `firmware.bin` on the SD card.
2. Copy `StationService/klipper/printer.cfg` and set `[mcu] serial` to the by-id path. Restart Klipper.
   - Moonraker may warn that `[virtual_sdcard]` is missing. That is intended.
3. With all axes in the middle, run `QUERY_ENDSTOPS`. Press each switch by hand and check that it reads `TRIGGERED`.
4. Run `STEPPER_BUZZ STEPPER=stepper_x` (and y, z) and check that each motor moves a little.
   - This is the only motion before homing, and it is bounded by Klipper.
   - If an axis moves the wrong way, flip its `dir_pin` `!`.

## 2. Z endstop and the gripper

The gripper tip hangs below where the nozzle was. Homing Z with the stock switch position would drive the
jaws into the bed.

1. Raise the Z endstop with a spacer or adjusted bracket. It must trigger while the jaw tips are
   **≥ 10 mm above the bed**.
2. Keep `position_endstop: 0`. The tip height is handled as the tip offset (step 5).
3. Pick a free "parking square" for `safe_z_home home_xy_position` and mark it on the bed. Keep it clear always.

## 3. First homing (VR or API, operator present)

Start `alterego-station`, then connect the VR app (Station body) or use `python -m alterego_station` tools.
Holding **left-stick click (Touch) or G (keyboard) for 2 s** is your confirmation that the workspace is clear.
Watch the first homing and E-stop (Touch **A** or **Esc**) at the first sign of trouble. Check each of these:

- Z lifts 15 mm, X and Y home to the switches, the head moves to the parking square, and Z homes.
- Restart the service (`sudo systemctl restart alterego-station`). **Nothing must move.** The state goes back
  to not homed.
- Unplug the network cable while jogging. The motion must stop within about half a second.

## 4. Gripper current test (before any closed-loop grip)

1. Flash `Firmware/AlterEgoGripper`. Stop the service (`sudo systemctl stop alterego-station`) and check the link:
   `sudo -u alterego /opt/alterego-station/venv/bin/python -m alterego_station gripper --port /dev/serial/by-id/<arduino> HELLO`.
   The same `gripper` command sends `SET_GRIP 1000`, `RELEASE`, `CALIBRATE_ZERO`, `CALIBRATE_SCALE 500` and `READ_FORCE` below.
2. Put a multimeter (10 A range) in series with the servo V+.
3. Open and close with no load and record the running current.
4. Block the jaws with a wooden spacer and command a close for at most 2 s. Record the **stall current**.
5. Set `STALL_CURRENT_MA` to about 70 % of the stall current and `HARD_CURRENT_MA` to about 110 % of it.
   Set `HAS_CURRENT_SENSE 1` if a sensor is fitted. Reflash.
6. Calibrate the load cell:
   - Run `CALIBRATE_ZERO` with the jaws empty.
   - Hang a known weight along the sensing axis and run `CALIBRATE_SCALE <grams>`.
   - Check `READ_FORCE` against the weight.
7. Check the force limit: squeeze a soft object and confirm the jaws stop and back off at the limit
   (`gripper.max_force_n`).

## 5. Measure the tip offset

1. Home. Jog slowly until the closed jaw tips touch a known point, such as a sheet of paper on the bed
   at a marked corner.
2. `tip_offset` = (tip position on the bed) − (Klipper toolhead position). Z is normally negative, for
   example −40 mm.
3. Measure `min_tip_z`, the lowest safe tip height above the bed. Use 2 mm or more.

## 6. Soft limits

Jog to each extreme at 5 mm/s. At each one, record where the gripper body, cables or bed would collide, then
subtract a 5 mm margin. Then run:

```bash
python -m alterego_station calibrate --x 5:210 --y 5:210 --z 0:180 --tip-offset 0,0,-40 --min-tip-z 2
python -m alterego_station calibrate --show
```

## 7. Direction check and validation

In VR, hold a grip and push each stick a little:

- Left stick right: the gripper moves to your right.
- Left stick forward: the bed moves **toward you**, so the gripper goes deeper over the object.
- Right stick up: the gripper goes up.

If any is wrong, flip `teleop.sign_*` in `station.toml`. Do not rewire the motors.
When everything checks out, sign it off. This lifts the 5 mm/s commissioning cap:

```bash
sudo -u alterego python -m alterego_station calibrate --validate --by "<your name>"   # type VALIDATED
```

## 8. Camera

- **Ring**:
  - Put `RING_REFRESH_TOKEN` and `RING_DEVICE_ID` in `/etc/alterego-station/station.env` and keep the `ring:`
    producer in `go2rtc.yaml`.
  - Expect cloud latency (typically 1–3 s), sessions ending after about 10 minutes, and occasional token
    re-authentication. Motion is blocked while video is stale. That is intended.
- **USB webcam**: use the `ffmpeg:device` producer. After checking latency (under 300 ms is the target), set
  `camera.alternate_validated = true`.
- On Windows, run `.\Scripts\start-alterego.ps1 -StationCamera rtsp://<station-tailscale-ip>:8554/station_cam`.
