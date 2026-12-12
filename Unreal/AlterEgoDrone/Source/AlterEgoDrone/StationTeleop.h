#pragma once
#include "CoreMinimal.h"

// Pure teleoperation logic for AlterEgo Station (no engine objects, unit tested).
// Converts Touch/keyboard input into rate-limited, coalesced velocity intents.
// Physical motion is also gated on the Linux backend; this is the client-side layer.

struct FTeleopInput
{
    float LeftX = 0, LeftY = 0;   // X carriage, Y bed (operator frame: +right, +away)
    float RightY = 0;             // Z carriage (+up)
    float RightX = 0;             // reserved for a future wrist; ignored in this build
    float Trigger = 0;            // right index trigger, 0 open .. 1 closed
    bool bDeadman = false;        // grip button held
    bool bPrecision = false;      // left trigger held
};

struct FTeleopContext
{
    bool bBodyActive = false;     // Station body selected in the VR app
    bool bConnected = false;      // WebSocket open
    bool bTelemetryFresh = false; // recent telemetry from the backend
    bool bLeaseHeld = false;
    bool bHomed = false;
    bool bEStopLatched = false;
    bool bVideoFresh = false;     // client-side frame freshness of the Station camera
    bool bCameraLive = false;     // backend camera status (or validated alternate)
    bool bFocused = true;         // app/VR focus
    bool bTracking = true;        // headset + controller tracking (HMD mode only)
};

struct FTeleopCommand
{
    bool bArmed = false;
    TArray<FString> Blockers;     // human readable, shown in the HUD
    bool bSendVelocity = false;   // send set_velocity this tick
    FVector Intent = FVector::ZeroVector;
    bool bDeadman = false;
    bool bPrecision = false;
    bool bSendStop = false;       // one-shot when disarming while previously armed
    bool bSendGrip = false;
    float GripClosed = 0;
};

class ALTEREGODRONE_API FStationTeleop
{
public:
    float Deadzone = 0.12f;
    float SendHz = 20.f;           // set_velocity stream rate while armed or deadman held
    float GripEpsilon = 0.01f;
    float GripKeepAliveS = 0.25f;

    FTeleopCommand Update(const FTeleopInput& In, const FTeleopContext& Ctx, double NowS);
    void Reset();
    static float ApplyDeadzone(float V, float Deadzone);

private:
    double LastSendS = -1e9, LastGripS = -1e9;
    float LastGrip = -1;
    bool bWasArmed = false, bWasStreaming = false;
};
