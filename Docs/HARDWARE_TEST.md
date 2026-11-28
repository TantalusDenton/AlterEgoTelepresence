# Hardware acceptance procedure

All hardware criteria remain **unverified** until tested on the target equipment.
Record date, Windows/GPU/driver, UE build log/version, headset model, OpenXR/Meta
runtime, Android model/version, DJI Fly, ADB and scrcpy versions, connection type,
FPS and CPU frame age. Begin on the ground with appropriate propeller precautions.
Use the physical RC-N1 for all flight control. Before flight satisfy local rules,
airspace requirements and a co-located unaided visual observer/direct communication.

1. Run `test.ps1 -Native -UI -WGC`; verify synthetic and MP4 previews, aspect ratio,
   explicit simulation labels, telemetry unavailable except mocks, and restart.
2. Run `build.ps1`, then `build.ps1 -Package`. Attach build/cook logs. Launch
   desktop Unreal and packaged game; verify startup map, screen and live texture.
3. Use an MP4 with corner markers/motion. Verify BGRA colors, orientation and
   preserved aspect ratio. Test plane/cylinder limits, distance, scale, FOV and
   brightness. Check both eyes see the same monoscopic image without clipping.
4. Activate Meta OpenXR, verify CV1/Rift S in the PC app, start VR. Verify head
   position/orientation tracking and yaw-only fixed horizon. Recenter from several
   poses. Test every Touch binding and keyboard fallback, especially immediate exit.
5. Switch cockpit/FPV through keys, Touch and panel. Verify FPS, CPU age, timer,
   status and nullable battery/GPS/recording. Hide HUD; stale/simulation warnings
   must remain. The reference horizon must not be interpreted as measured attitude.
6. USB Android: authorize/select the serial, open Fly camera, start capture. Verify
   named borderless scrcpy, panel and Unreal feed. Confirm `--no-control`; no
   pointer/controller actions should reach the phone. Record actual frame rate.
7. Wireless with RC-N1: pair via pairing port, connect via debugging port, detach
   PC USB, attach RC-N1 and reopen Fly. Validate link quality before wearing HMD.
   Test long sessions for phone heat/battery and Windows power-saving effects.
8. Close Fly: verify clear recovery guidance, image blanking, and reopen/recovery.
   Switching to another Android app will mirror it; this is not a protected
   camera-only channel. Foreground/camera/recording recognition is not implemented.
9. Unplug USB, interrupt Wi-Fi, toggle debugging, terminate scrcpy and kill capture.
   Within stale threshold the video must blank with flight warning even when HUD
   is hidden. Reconnect without restarting Unreal. New wireless ports need a new
   serial. Stop all mapping readers before changing resolution.
10. Freeze content: identical WGC images stop refreshing. A static healthy scene
    may warn conservatively; changing Fly overlays can mask a frozen camera.
11. Disconnect/reconnect the headset during capture. Verify desktop responsiveness,
    ongoing session, tracking recovery/recenter. Record any runtime-required relaunch.
12. Test 150/500/1500 ms delay and 0/0.2/1.0 drop rates. Observe bounded latency and
    stale blanking when delayed beyond threshold. This models decoded-frame loss,
    not codec packet damage.
13. Measure real camera-to-eye latency only with a documented optical/high-speed
    camera setup, such as a physical timer filmed with the headset image. CPU age
    excludes radio/Android and scanout; do not use it as end-to-end evidence.
14. Only after ground checks, perform a controlled legal flight with direct RC
    pilot control, observer, immediate headset removal/exit and loss-of-video plan.
    A viewer crash never establishes that the drone has landed.

Record `check / result / versions / evidence / tester`. Complete the end-to-end
acceptance only when Unreal builds/launches, actual live video renders on Rift,
tracking/modes work and capture reconnects without restarting Unreal.
