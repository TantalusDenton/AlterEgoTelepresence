#include "StationTeleop.h"

float FStationTeleop::ApplyDeadzone(float V, float Zone)
{
    if (!FMath::IsFinite(V)) return 0;
    V = FMath::Clamp(V, -1.f, 1.f);
    const float Mag = FMath::Abs(V);
    if (Mag <= Zone) return 0;
    return FMath::Sign(V) * (Mag - Zone) / (1.f - Zone);
}

void FStationTeleop::Reset()
{
    LastSendS = LastGripS = -1e9;
    LastGrip = -1;
    bWasArmed = bWasStreaming = false;
}

FTeleopCommand FStationTeleop::Update(const FTeleopInput& In, const FTeleopContext& Ctx, double NowS)
{
    FTeleopCommand Out;
    auto Block = [&Out](const TCHAR* Why) { Out.Blockers.Add(Why); };
    if (!Ctx.bBodyActive) Block(TEXT("STATION NOT SELECTED"));
    if (!Ctx.bConnected) Block(TEXT("BACKEND OFFLINE"));
    else if (!Ctx.bTelemetryFresh) Block(TEXT("BACKEND TELEMETRY STALE"));
    if (Ctx.bEStopLatched) Block(TEXT("E-STOP LATCHED (hold X / T 2 s to reset)"));
    if (Ctx.bConnected && !Ctx.bLeaseHeld) Block(TEXT("NO CONTROL LEASE"));
    if (!Ctx.bCameraLive) Block(TEXT("CAMERA UNAVAILABLE"));
    else if (!Ctx.bVideoFresh) Block(TEXT("WAITING FOR FRESH VIDEO"));
    if (!Ctx.bFocused) Block(TEXT("APP NOT FOCUSED"));
    if (!Ctx.bTracking) Block(TEXT("TRACKING LOST"));
    const bool bGripOk = Out.Blockers.Num() == 0;   // gripper does not need homing
    if (!Ctx.bHomed) Block(TEXT("NOT HOMED (hold left stick click / G 2 s)"));
    if (!In.bDeadman) Block(TEXT("HOLD GRIP TO ENABLE"));

    Out.bArmed = Out.Blockers.Num() == 0;
    Out.bDeadman = In.bDeadman && bGripOk;
    Out.bPrecision = In.bPrecision;
    if (Out.bArmed)
    {
        // Operator frame: +X right, +Y away from operator (the bed moves toward you), +Z up.
        Out.Intent = FVector(ApplyDeadzone(In.LeftX, Deadzone), ApplyDeadzone(In.LeftY, Deadzone),
                             ApplyDeadzone(In.RightY, Deadzone));
    }
    // Stream while armed, and while the dead-man is held for the gripper. The
    // latest values are sent at a fixed rate; superseded stick values are never queued.
    const bool bStream = Out.bArmed || Out.bDeadman;
    if (bStream && NowS - LastSendS >= 1.0 / SendHz)
    {
        Out.bSendVelocity = true;
        LastSendS = NowS;
    }
    if (!bStream && bWasStreaming)
    {
        // Explicit zero/dead-man-released command plus stop, immediately.
        Out.bSendVelocity = true;
        Out.Intent = FVector::ZeroVector;
        Out.bDeadman = false;
        Out.bSendStop = true;
        LastSendS = NowS;
    }
    if (Out.bDeadman)
    {
        const float Grip = FMath::Clamp(FMath::IsFinite(In.Trigger) ? In.Trigger : 0.f, 0.f, 1.f);
        if (LastGrip < 0 || FMath::Abs(Grip - LastGrip) >= GripEpsilon || NowS - LastGripS >= GripKeepAliveS)
        {
            Out.bSendGrip = true;
            Out.GripClosed = Grip;
            LastGrip = Grip;
            LastGripS = NowS;
        }
    }
    else
    {
        LastGrip = -1;   // re-send the real trigger value as soon as the dead-man is held again
    }
    bWasArmed = Out.bArmed;
    bWasStreaming = bStream;
    return Out;
}
