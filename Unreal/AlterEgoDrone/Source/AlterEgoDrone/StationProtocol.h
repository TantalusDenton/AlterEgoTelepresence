#pragma once
#include "CoreMinimal.h"

// AlterEgo Station control protocol v1 (Shared/STATION_PROTOCOL.md).
namespace AEStation
{
constexpr int32 ProtocolVersion = 1;

struct FHealthItem
{
    bool bOk = false;
    FString State;
};

struct FTelemetry
{
    bool bValid = false;
    int64 ServerTMs = 0;
    int64 Seq = 0;
    FString State = TEXT("OFFLINE");   // OFFLINE ONLINE HOMING READY FAULT CAMERA_UNAVAILABLE
    bool bArmed = false;
    bool bSimulation = false;
    bool bCalibrated = false;
    TArray<FString> Gate;
    FString HomedAxes, HomingError;
    FVector Machine = FVector::ZeroVector;   // Klipper toolhead mm
    FVector TipBed = FVector::ZeroVector;    // gripper tip in the bed/object frame, mm
    double BedWorldY = 0;
    bool bMoving = false;
    FVector LimitMin = FVector(0, 0, 0), LimitMax = FVector(220, 220, 200);
    bool bGripperConnected = false, bGripperAttached = false;
    double OpeningPct = -1;    // -1 = unknown (servo detached)
    double GripperPosition = 0;
    FString GripperFault;
    double ForceN = TNumericLimits<double>::Lowest();  // Lowest() = unavailable
    bool bForceSaturated = false, bForceHealthy = false, bForceCalibrated = false;
    double ForceLimitN = 0, RatedN = 0;
    FString CameraKind, CameraState, CameraLabel, CameraMessage, CameraHost;
    bool bCameraLive = false, bCameraSimulated = false;
    // The control host may not monitor the camera host (split setup without a health link).
    // Missing fields (older single-host servers) mean "monitored".
    bool bCameraMonitored = true, bCameraHostReachable = true;
    TMap<FString, FHealthItem> Health;
    bool bLeaseHeld = false, bLeaseMine = false;
    FString LeaseId;
    bool bEStop = false;
    FString EStopReason;

    bool Homed() const { return HomedAxes.Contains(TEXT("x")) && HomedAxes.Contains(TEXT("y")) && HomedAxes.Contains(TEXT("z")); }
    bool HasForce() const { return ForceN > TNumericLimits<double>::Lowest(); }
    // Backend camera check: only a monitored camera host can veto. The client's own
    // video freshness is checked separately and always applies.
    bool CameraGateOk() const { return !bCameraMonitored || bCameraLive; }
};

// Where the Station lives. Split setup: a control host (Raspberry Pi 2: lease, motion,
// gripper) and a camera host (Linux PC running go2rtc). Single-host and sim setups
// use one address for both.
struct FEndpointInputs
{
    // Command line: -AEStationUrl= (full ws URL), -AEStationControlHost=, -AEStationCameraHost=,
    // -AEStationHost= (single host for both, the old setup).
    FString CmdUrl, CmdControlHost, CmdCameraHost, CmdHost;
    // Saved/station.json: "control_url" (or legacy "url"), "control_host", "camera_host".
    FString JsonUrl, JsonControlHost, JsonCameraHost;
};

struct FEndpoints
{
    FString ControlUrl;   // ws://host:8765/api/v1/ws
    FString ControlHost;  // host part of ControlUrl
    FString CameraHost;   // where go2rtc serves RTSP (:8554); same as ControlHost when not split
    bool bSplit = false;  // control and camera on different hosts
};

constexpr int32 DefaultControlPort = 8765;
// Resolve with precedence: full URL > control host > single host > station.json > local simulator.
FEndpoints ResolveEndpoints(const FEndpointInputs& In);
// "host", "host:port" or a ws:// URL -> host only.
FString HostOf(const FString& HostOrUrl);

// Parse one server message of type station.telemetry. Returns false if malformed.
bool ParseTelemetry(const FString& Json, FTelemetry& Out);

// Message builders. All carry "v", "type", "id" and a monotonic per-session "seq".
struct FMessageBuilder
{
    int64 Seq = 0;
    int64 IdCounter = 0;
    FString Make(const FString& Type, const TFunctionRef<void(TSharedRef<class FJsonObject>)>& Fill);
    FString Make(const FString& Type);
};
}
