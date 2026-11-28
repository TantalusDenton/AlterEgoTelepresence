# Local video protocol v1

`Local\AlterEgoDrone.Video.v1` is a Windows named page-file mapping. Override the
suffix using capture `mapping` and Unreal `-AEDMapping=...`. Scope is the current
Windows session, default Windows access checks apply, and there are no sockets.
All clients run as the same user and integrity level. One writer owns the named
`.Writer` mutex; the `.Mutex` mutex protects both header and payload. Readers and
writer use a zero-timeout acquisition and skip a busy frame. This is a single
latest-frame slot, never a playback queue. Reader handles keep the mapping alive
across producer restarts. Stop all readers before changing resolution/mapping size.

The packed 128-byte little-endian header is defined by `VideoProtocol.h` and
Python `struct.Struct('<8I4Q3dfI32x')`. BGRA8 rows immediately follow the header,
top row first, tightly packed. The mapping is exactly 128 + width*height*4 bytes.
Header validation and mapping-size validation precede every Unreal payload copy.

| Offset | Type | Meaning |
|---|---|---|
| 0 | 8 × uint32 | magic AED1, version, header bytes, width, height, stride, payload bytes, flags |
| 32 | 4 × uint64 | sequence, capture QPC, QPC frequency, session start QPC |
| 64 | 3 × double | battery percent, latitude, longitude (NaN = unavailable) |
| 88 | float | recent producer FPS |
| 92 | uint32 | recording: 0 unavailable, 1 off, 2 on |
| 96 | 32 bytes | reserved, zero |

Flags: 1 simulated video, 2 connected producer, 4 explicitly simulated telemetry.
The consumer displays telemetry only when flag 4 is set in this MVP. Live Android
has no telemetry provider. Simulation labels remain visible when HUD is hidden.

The timestamp is sampled at CPU capture callback arrival or MP4 decode completion.
QPC is system-wide, not process-relative. Consumer age includes CPU capture,
configured synthetic delay, IPC, and game-thread polling; it excludes Android,
drone radio, physical camera, GPU presentation and headset scanout. It must never
be labeled camera-to-eye latency. A stalled callback or missing connected bit
blanks the image independently of the HUD toggle.
