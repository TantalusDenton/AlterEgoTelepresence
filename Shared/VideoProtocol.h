#pragma once
#include <cstdint>
#include <cstddef>

namespace AED
{
constexpr uint32_t Magic = 0x31444541;
constexpr uint32_t Version = 1;
constexpr uint32_t Simulated = 1, Connected = 2, MockTelemetry = 4;
constexpr size_t MaxPayload = 3840ULL * 2160 * 4;
#pragma pack(push, 1)
struct VideoHeader
{
    uint32_t MagicValue, VersionValue, HeaderBytes, Width, Height, Stride, PayloadBytes, Flags;
    uint64_t Sequence, CaptureQpc, QpcFrequency, SessionStartQpc;
    double Battery, Latitude, Longitude;
    float CaptureFps;
    uint32_t Recording; // 0 unavailable, 1 off, 2 on
    uint8_t Reserved[32];
};
#pragma pack(pop)
static_assert(sizeof(VideoHeader) == 128, "Wire ABI must match Python");
static_assert(offsetof(VideoHeader, Sequence) == 32, "Sequence offset");
static_assert(offsetof(VideoHeader, CaptureQpc) == 40, "Timestamp offset");
static_assert(offsetof(VideoHeader, Battery) == 64, "Telemetry offset");
static_assert(offsetof(VideoHeader, CaptureFps) == 88, "FPS offset");

inline bool IsValid(const VideoHeader& H)
{
    return H.MagicValue == Magic && H.VersionValue == Version && H.HeaderBytes == sizeof(VideoHeader)
        && H.Width >= 1 && H.Width <= 3840 && H.Height >= 1 && H.Height <= 2160
        && H.Stride == H.Width * 4 && H.PayloadBytes == H.Stride * H.Height
        && H.PayloadBytes <= MaxPayload && H.QpcFrequency > 0;
}
}
