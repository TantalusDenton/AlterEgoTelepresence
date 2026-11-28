# Safety and operating limits

The physical DJI controller is the sole flight-control interface in this MVP.
Head pose, PC input, MQTT and AI do not command the Mini 4K. scrcpy runs with
`--no-control`. Old `apps/` experiments are separate unsupported scaffolds.

Use a co-located visual observer maintaining unaided sight and direct
communication when flying with an opaque headset. Follow all rules and
authorizations for your location and operation; an observer alone does not
automatically make every FPV operation lawful. US references:
[FAA recreational flyer rules](https://www.faa.gov/uas/recreational_flyers) and
[FAA Part 107 guidance](https://www.faa.gov/newsroom/small-unmanned-aircraft-systems-uas-regulations-part-107).

The PC feed can lag/freeze/disappear or mirror another app. A blank screen does
not mean the drone stopped, returned or landed. Keep the physical pilot in
control and follow your loss-of-video plan. Esc/Q/controller exit disables
stereo; remove the headset promptly when needed. No viewer shutdown or link
loss sends a land command. Live battery/GPS/recording are not extracted.

The horizon is a display guide, not measured drone attitude. Changing Fly
overlays can mask a frozen camera. CPU age excludes radio/Android and headset
scanout. Ground-test first and do not rely on this unverified viewer as your
sole flight situational-awareness source. See [hardware checks](HARDWARE_TEST.md).
