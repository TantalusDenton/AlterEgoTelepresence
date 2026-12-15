# AlterEgo Station protocol v1 (Unreal ↔ StationService)

The Station is split over two hosts:

- **Control host**: a Raspberry Pi 2 running `alterego-station` (this protocol), Klipper's host
  process and Moonraker. It owns the lease, auth, heartbeats, the stale-command stop, motion and the gripper.
- **Camera host**: a Linux PC running go2rtc and `alterego-camera`. The VR PC pulls video from it
  as RTSP at `rtsp://<camera-host>:8554/station_cam` (`station_cam_left`/`_right` for a stereo pair).
  The video never passes through the control host.

In simulation and in the old single-host setup both run on one machine, and nothing below changes.

Transport: a WebSocket at `ws://<control-host-tailscale-address>:8765/api/v1/ws`, over the Tailscale tailnet
only. Every message is a JSON object of at most 4 KiB. It carries `"v": 1` and a `type`. Messages
with another `v` are ignored.

Client messages also carry:

- `id`: a unique command ID, the idempotency key. A repeated `id` returns the original ACK with
  `"duplicate": true` and is **not executed again**.
- `seq`: increases monotonically per connection. A `set_velocity` or `gripper.set` whose seq is not
  newer than the last one is rejected (`OUT_OF_ORDER`), so delayed or replayed commands never move the machine.
- `t_ms`: the client timestamp, for logs and latency only. Freshness is judged on the server clock at receipt.

## Handshake and auth

1. The client opens the socket and sends `station.connect` within 5 s:
   `{"v":1,"type":"station.connect","id":"…","token":"…","operator":"…","client":"unreal"}`.
   The token may also be sent as `Authorization: Bearer …`. It is compared in constant time.
   - Wrong version: `station.error PROTOCOL_VERSION`, then close 4426.
   - Bad token: `station.error UNAUTHORIZED`, then close 4401.
2. The server replies `station.welcome` with `session_id`, `server_version`, `simulation` and `timeouts_ms`
   (`command`, `heartbeat` and `lease`).
3. The server pushes `station.telemetry` at 15 Hz with its own `seq` and `t_ms`.

The token lives in `Saved/station.json` on Windows (git-ignored) and in `/etc/alterego-station/station.env`
on Linux. It is never logged and never passed on a command line.

## Client → server

| type | lease | fields | notes |
|---|---|---|---|
| `station.heartbeat` | – | `video_age_ms`, `video_fresh`, `tracking`, `focused` | Sent at 10 Hz. No ACK when OK. |
| `station.acquire_control` | – | | Single lease. Fails with `LEASE_HELD` while another live session holds it. |
| `station.release_control` | own | | Also sent automatically when leaving the Station body. |
| `station.set_velocity` | yes | `lease_id vx vy vz deadman precision ttl_ms` + heartbeat fields | `v*` is the operator intent in −1…1. TTL is capped at 200 ms. No ACK when OK. |
| `station.gripper.set` | yes | `lease_id closed` (0 = open … 1 = closed) | Applied only while the dead-man stream is held |
| `station.gripper.release` | yes | `lease_id` | |
| `station.stop` | – | `reason` | Always allowed, from any client |
| `station.estop` | – | `reason` | Latches. Klipper `M112` via `/printer/emergency_stop` and gripper STOP. |
| `station.reset_estop` | yes | `lease_id`, `confirm: true` | Refused while the dead-man is held. Homing is required afterwards. |
| `station.home` | yes | `lease_id`, `confirm_clear: true` | Only on an explicit operator request. The server never homes on its own. |
| `station.move_to` | yes | `x y z frame(bed/machine) speed_mm_s` | Absolute target. Moves only while the dead-man stream is held. |
| `station.jog` | yes | `dx dy dz` (≤ 20 mm) | Incremental. Moves only while the dead-man stream is held. |
| `station.status` | – | | Returns the telemetry in the ACK. |

ACK: `{"v":1,"type":"ack","ref":"<id>","for":"<type>","ok":true|false,"error":"…","message":"…"}`.
Error codes:

- `NO_LEASE`, `LEASE_HELD`, `OUT_OF_ORDER`
- `CONFIRM_REQUIRED`, `DEADMAN_HELD`, `ESTOP_LATCHED`
- `NOT_HOMED`, `OUT_OF_RANGE`
- `BAD_REQUEST`, `UNKNOWN_TYPE`, `INTERNAL`

## Velocity semantics (no unbounded queue)

The server keeps **only the latest** velocity command. A 25 Hz control loop turns it into short absolute
`G1` segments of 60 ms each. It issues a segment only while less than 100 ms of motion is queued in Klipper.
Motion stops when any of these happens:

- The latest command is older than its TTL (≤ 200 ms).
- The dead-man is false, or the stick is centred.
- The heartbeat is older than 600 ms.
- The client reports stale video (> 700 ms), lost focus or lost tracking. This always applies.
- The camera host is monitored and reports the view not live (`CAMERA_UNAVAILABLE`), or has not
  answered for `camera_host.stale_s` (3 s, `CAMERA_HOST_UNREACHABLE`).
- The lease is lost or the E-stop is latched.

After the last command, the worst-case extra travel is bounded by TTL + lead + one segment (≈ 0.36 s × speed).
This timeout runs on the control host and does not depend on the network or on the camera host.

Coordinate frames:

- **Operator intent**: +x to the operator's right, +y away from the operator, +z up.
- **Machine**: Klipper toolhead.
- **Bed/object**: the gripper tip relative to the bed, which is machine + tip offset.

Pushing the left stick forward drives machine +Y. On a bed-slinger the bed moves toward the operator, so
the gripper goes deeper over the object. Signs are set by `teleop.sign_*` and checked during commissioning.

## Telemetry (`station.telemetry`)

- **Machine state**: `state` (OFFLINE/ONLINE/HOMING/READY/FAULT/CAMERA_UNAVAILABLE), `armed`, `gate[]`
  (reasons motion is blocked), `simulation`, `homed_axes`, `calibrated`.
- **Position**: `position.machine[3]`, `position.tip_bed[3]`, `position.bed_world_y`, `limits.{x,y,z}`.
- **Gripper**: `gripper.{connected, attached, position, opening_pct|null, fault}`.
- **Force**: `force.{value_n|null, saturated, healthy, calibrated, limit_n, rated_n}`.
- **Camera**: `camera.{kind, state, label, live, simulated, message, layout, monitored, reachable, host,
  report_age_s}`. `monitored: false` (state `NOT_MONITORED`) means the control host has no camera-host
  link configured: then only the client's video freshness gates motion. A client that receives no
  `monitored` field (an older single-host server) treats the camera as monitored.
- **Health**: `health.{motor_controller, arduino, force_sensor, camera, network}.{ok, state, message}`.
- **Control**: `lease.{held, mine, lease_id}`, `estop.{latched, reason}`, `capabilities`
  (`six_dof` and `wrist` are always false).

The client treats telemetry older than 1 s as stale and disarms.

## Camera host health API (control host → camera host)

Plain HTTP on the wired Ethernet link between the Pi 2 and the camera PC, port 8780. The Pi polls it once
a second with a 1 s timeout, on its own task: the control loop only reads the cached answer, so a slow or
dead camera host can never delay a stop. The camera host can only **block** motion, never enable it.

| Request | Auth | Reply |
|---|---|---|
| `GET /healthz` | none | `{"ok": true, "api": 1, "role": "camera"}`, no device details |
| `GET /api/v1/camera` | `Authorization: Bearer <ALTEREGO_CAMERA_TOKEN>` | `camera.status` (below), 401 without the token |
| `GET /api/v1/health` | same | `camera.status`, HTTP 200 when every stream is LIVE, else 503 |

`camera.status`: `{"v":1, "type":"camera.status", "live", "state", "kind", "label", "simulated", "layout"
(mono|stereo_pair), "encoder" (software|vaapi|nvenc|v4l2m2m|passthrough), "rtsp_port", "message",
"poll_age_s", "streams":[{"stream", "eye" (mono|left|right), "state", "live", "last_frame_age_s",
"rtsp_path", "monoscopic", ...}]}`. Stream states: `LIVE`, `IDLE` (no viewer, on-demand source not
running), `STARTING`, `EXPIRED` (frames stopped, e.g. a Ring session ended), `UNAVAILABLE`.
