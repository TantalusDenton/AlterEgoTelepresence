// Unreal automation tests: run with
//   UnrealEditor-Cmd.exe AlterEgoDrone.uproject -ExecCmds="Automation RunTests AlterEgo;Quit" -unattended -nullrhi
#include "Misc/AutomationTest.h"
#include "AlterEgoBodies.h"
#include "StationClient.h"
#include "StationProtocol.h"
#include "StationTeleop.h"

#if WITH_DEV_AUTOMATION_TESTS

namespace
{
FTeleopContext ReadyContext()
{
    FTeleopContext C;
    C.bBodyActive = C.bConnected = C.bTelemetryFresh = C.bLeaseHeld = C.bHomed = true;
    C.bVideoFresh = C.bCameraLive = C.bFocused = C.bTracking = true;
    return C;
}

FTeleopInput Stick(float X, float Y, float Z, bool bDeadman = true)
{
    FTeleopInput In;
    In.LeftX = X; In.LeftY = Y; In.RightY = Z; In.bDeadman = bDeadman;
    return In;
}

struct FFakeLink : IStationLink
{
    bool bWantLease = false;
    int32 Stops = 0, Releases = 0;
    void SetWantLease(bool b) override { bWantLease = b; }
    void SendStop(const FString&) override { ++Stops; }
    void ReleaseControl() override { ++Releases; bWantLease = false; }
};
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAEHomeListsBothBodies, "AlterEgo.Home.ListsBothBodies",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAEHomeListsBothBodies::RunTest(const FString&)
{
    FFakeLink Link;
    FDroneBody Drone([]() { return false; });
    FStationBody Station(&Link, []() { return FStationCardState(); });
    FAlterEgoSession Session;
    Session.Register(&Drone);
    Session.Register(&Station);
    TestEqual(TEXT("two bodies"), Session.All().Num(), 2);
    const FBodyCardInfo D = Drone.Card(), S = Station.Card();
    TestEqual(TEXT("drone title"), D.Title, FString(TEXT("AlterEgo Drone")));
    TestEqual(TEXT("drone description"), D.Description, FString(TEXT("Aerial Telepresence")));
    TestEqual(TEXT("drone status offline"), D.Status, FString(TEXT("Camera disconnected")));
    TestEqual(TEXT("drone button"), D.ButtonText, FString(TEXT("Enter Drone")));
    TestEqual(TEXT("station title"), S.Title, FString(TEXT("AlterEgo Station")));
    TestEqual(TEXT("station description"), S.Description, FString(TEXT("Stationary Robotic Telepresence")));
    TestEqual(TEXT("station offline"), S.Status, FString(TEXT("Offline")));
    TestEqual(TEXT("station button"), S.ButtonText, FString(TEXT("Enter Station")));
    TestFalse(TEXT("visibly distinct accents"), D.Accent.Equals(S.Accent));
    // Home stays usable with both bodies offline (simulation/demo mode).
    TestTrue(TEXT("select station while offline"), Session.Select(EAlterEgoBody::Station));
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAECapabilities, "AlterEgo.Bodies.Capabilities",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAECapabilities::RunTest(const FString&)
{
    FFakeLink Link;
    FDroneBody Drone([]() { return true; });
    FStationBody Station(&Link, []() { FStationCardState S; S.bConnected = true; S.State = TEXT("READY"); S.bSimulation = true; return S; });
    // Drone: video only, never motion control (no DJI flight control is implemented).
    TestTrue(TEXT("drone video"), Drone.Has(AlterEgoCaps::Video));
    TestFalse(TEXT("drone has no motion control"), Drone.Has(AlterEgoCaps::MotionControl));
    TestFalse(TEXT("drone has no manipulator"), Drone.Has(AlterEgoCaps::Manipulator));
    TestTrue(TEXT("station motion"), Station.Has(AlterEgoCaps::MotionControl));
    TestTrue(TEXT("station manipulator"), Station.Has(AlterEgoCaps::Manipulator));
    TestTrue(TEXT("station sim flagged"), Station.Has(AlterEgoCaps::Simulation));
    TestEqual(TEXT("ready card"), Station.Card().Status, FString(TEXT("Ready  [SIMULATION]")));
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAESwitchingReleasesStation, "AlterEgo.Bodies.SwitchingReleasesStationControl",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAESwitchingReleasesStation::RunTest(const FString&)
{
    FFakeLink Link;
    FDroneBody Drone([]() { return true; });
    FStationBody Station(&Link, []() { return FStationCardState(); });
    int32 TeleopResets = 0;
    Station.OnDeactivated = [&TeleopResets]() { ++TeleopResets; };
    FAlterEgoSession Session;
    Session.Register(&Drone);
    Session.Register(&Station);
    Session.Select(EAlterEgoBody::Station);
    TestTrue(TEXT("station requests lease"), Link.bWantLease);
    TestTrue(TEXT("station active"), Station.IsActive());
    // Selecting the drone retains the DJI experience and releases Station control.
    Session.Select(EAlterEgoBody::Drone);
    TestTrue(TEXT("active drone"), Session.Active() == EAlterEgoBody::Drone);
    TestTrue(TEXT("drone active"), Drone.IsActive());
    TestFalse(TEXT("station inactive"), Station.IsActive());
    TestEqual(TEXT("stop sent"), Link.Stops, 1);
    TestEqual(TEXT("lease released"), Link.Releases, 1);
    TestFalse(TEXT("lease no longer wanted"), Link.bWantLease);
    TestEqual(TEXT("client teleop reset"), TeleopResets, 1);
    // Return home from the station also releases.
    Session.Select(EAlterEgoBody::Station);
    Session.ReturnHome();
    TestTrue(TEXT("home"), Session.Active() == EAlterEgoBody::None);
    TestEqual(TEXT("released again"), Link.Releases, 2);
    TestFalse(TEXT("drone inactive at home"), Drone.IsActive());
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAEJoystickMapping, "AlterEgo.Station.JoystickMapsToAxes",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAEJoystickMapping::RunTest(const FString&)
{
    FStationTeleop T;
    const FTeleopContext C = ReadyContext();
    FTeleopCommand Cmd = T.Update(Stick(1, 0, 0), C, 1.0);
    TestTrue(TEXT("armed"), Cmd.bArmed);
    TestTrue(TEXT("sends velocity"), Cmd.bSendVelocity);
    TestEqual(TEXT("left X -> X"), Cmd.Intent, FVector(1, 0, 0));
    Cmd = T.Update(Stick(0, 1, 0), C, 2.0);
    // Left stick forward = +Y operator intent (gripper deeper over the bed; the backend
    // drives machine +Y, which moves the bed toward the operator).
    TestEqual(TEXT("left Y -> Y"), Cmd.Intent, FVector(0, 1, 0));
    Cmd = T.Update(Stick(0, 0, -1), C, 3.0);
    TestEqual(TEXT("right Y -> Z"), Cmd.Intent, FVector(0, 0, -1));
    FTeleopInput Wrist = Stick(0, 0, 0);
    Wrist.RightX = 1;    // reserved for a future wrist; must not move anything
    Cmd = T.Update(Wrist, C, 4.0);
    TestEqual(TEXT("right X ignored"), Cmd.Intent, FVector::ZeroVector);
    Cmd = T.Update(Stick(0.05f, -0.1f, 0.11f), C, 5.0);
    TestEqual(TEXT("deadzone"), Cmd.Intent, FVector::ZeroVector);
    FTeleopInput Precise = Stick(1, 0, 0);
    Precise.bPrecision = true;
    Cmd = T.Update(Precise, C, 6.0);
    TestTrue(TEXT("precision flag"), Cmd.bPrecision);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAERateLimit, "AlterEgo.Station.RateLimitedAndCoalesced",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAERateLimit::RunTest(const FString&)
{
    FStationTeleop T;
    const FTeleopContext C = ReadyContext();
    int32 Sends = 0;
    FVector Last = FVector::ZeroVector;
    // 90 Hz frame loop for one second with a changing stick: at most ~20 sends,
    // each carrying only the newest value.
    for (int32 i = 0; i < 90; ++i)
    {
        const FTeleopCommand Cmd = T.Update(Stick(i / 90.f, 0, 0), C, i / 90.0);
        if (Cmd.bSendVelocity) { ++Sends; Last = Cmd.Intent; }
    }
    TestTrue(TEXT("rate limited"), Sends <= 21 && Sends >= 15);
    TestTrue(TEXT("latest value"), Last.X > 0.8);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAEDeadmanStops, "AlterEgo.Station.ReleasingDeadmanOrSticksStops",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAEDeadmanStops::RunTest(const FString&)
{
    FStationTeleop T;
    const FTeleopContext C = ReadyContext();
    T.Update(Stick(1, 0, 0), C, 1.0);
    FTeleopCommand Cmd = T.Update(Stick(1, 0, 0, false), C, 1.01);
    TestFalse(TEXT("disarmed"), Cmd.bArmed);
    TestTrue(TEXT("immediate send"), Cmd.bSendVelocity);
    TestTrue(TEXT("explicit stop"), Cmd.bSendStop);
    TestEqual(TEXT("zero velocity"), Cmd.Intent, FVector::ZeroVector);
    TestFalse(TEXT("dead-man false"), Cmd.bDeadman);
    TestTrue(TEXT("blocker shown"), Cmd.Blockers.Contains(TEXT("HOLD GRIP TO ENABLE")));
    Cmd = T.Update(Stick(1, 0, 0, false), C, 2.0);
    TestFalse(TEXT("nothing further streamed"), Cmd.bSendVelocity);
    // Releasing the sticks streams zero velocity while still armed.
    FStationTeleop T2;
    T2.Update(Stick(1, 0, 0), C, 1.0);
    Cmd = T2.Update(Stick(0, 0, 0), C, 1.1);
    TestTrue(TEXT("still armed"), Cmd.bArmed);
    TestEqual(TEXT("zero intent"), Cmd.Intent, FVector::ZeroVector);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAEGatingStops, "AlterEgo.Station.GatesNetworkCameraFocusTracking",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAEGatingStops::RunTest(const FString&)
{
    struct FCase { const TCHAR* Name; bool FTeleopContext::* Field; };
    const FCase Cases[] = {
        {TEXT("network lost"), &FTeleopContext::bConnected},
        {TEXT("telemetry stale"), &FTeleopContext::bTelemetryFresh},
        {TEXT("no lease"), &FTeleopContext::bLeaseHeld},
        {TEXT("not homed"), &FTeleopContext::bHomed},
        {TEXT("video stale"), &FTeleopContext::bVideoFresh},
        {TEXT("camera expired"), &FTeleopContext::bCameraLive},
        {TEXT("focus lost"), &FTeleopContext::bFocused},
        {TEXT("tracking lost"), &FTeleopContext::bTracking},
        {TEXT("body not selected"), &FTeleopContext::bBodyActive},
    };
    for (const FCase& Case : Cases)
    {
        FStationTeleop T;
        FTeleopContext C = ReadyContext();
        TestTrue(FString(Case.Name) + TEXT(" armed first"), T.Update(Stick(1, 0, 0), C, 1.0).bArmed);
        C.*Case.Field = false;
        const FTeleopCommand Cmd = T.Update(Stick(1, 0, 0), C, 1.2);
        TestFalse(FString(Case.Name) + TEXT(" disarms"), Cmd.bArmed);
        TestEqual(FString(Case.Name) + TEXT(" zero intent"), Cmd.Intent, FVector::ZeroVector);
    }
    FStationTeleop T;
    FTeleopContext C = ReadyContext();
    C.bEStopLatched = true;
    TestFalse(TEXT("e-stop disarms"), T.Update(Stick(1, 0, 0), C, 1).bArmed);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAETriggerGripper, "AlterEgo.Station.TriggerDrivesGripper",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAETriggerGripper::RunTest(const FString&)
{
    FStationTeleop T;
    FTeleopContext C = ReadyContext();
    C.bHomed = false;   // gripper does not require homed axes
    FTeleopInput In = Stick(0, 0, 0);
    In.Trigger = 1.f;
    FTeleopCommand Cmd = T.Update(In, C, 1.0);
    TestTrue(TEXT("grip sent"), Cmd.bSendGrip);
    TestEqual(TEXT("closed"), Cmd.GripClosed, 1.f);
    TestTrue(TEXT("dead-man streamed for gripper"), Cmd.bSendVelocity && Cmd.bDeadman);
    In.Trigger = 0.f;
    Cmd = T.Update(In, C, 1.1);
    TestTrue(TEXT("open sent"), Cmd.bSendGrip && Cmd.GripClosed == 0.f);
    In.bDeadman = false;
    In.Trigger = 1.f;
    Cmd = T.Update(In, C, 1.2);
    TestFalse(TEXT("no gripper without dead-man"), Cmd.bSendGrip);
    In.Trigger = TNumericLimits<float>::Max();
    In.bDeadman = true;
    Cmd = T.Update(In, C, 1.3);
    TestTrue(TEXT("clamped"), Cmd.GripClosed <= 1.f);
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAETelemetryParse, "AlterEgo.Station.ProtocolTelemetryParse",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAETelemetryParse::RunTest(const FString&)
{
    const FString Json = TEXT(R"({"v":1,"type":"station.telemetry","t_ms":1234,"seq":7,"state":"READY","armed":true,
        "simulation":true,"gate":[],"homed_axes":"xyz","calibrated":true,
        "position":{"machine":[10,20,30],"tip_bed":[10,20,-10],"bed_world_y":-20,"moving":false},
        "limits":{"x":[0,220],"y":[0,220],"z":[42,200]},
        "gripper":{"connected":true,"attached":true,"position":0.25,"opening_pct":75.0,"fault":""},
        "force":{"value_n":1.5,"saturated":false,"healthy":true,"calibrated":true,"limit_n":4,"rated_n":9.81},
        "camera":{"kind":"sim","state":"LIVE","label":"SIMULATED CAMERA","live":true,"simulated":true},
        "health":{"camera":{"ok":true,"state":"LIVE"}},
        "lease":{"held":true,"mine":true,"lease_id":"abc"},"estop":{"latched":false,"reason":""}})");
    AEStation::FTelemetry T;
    TestTrue(TEXT("parsed"), AEStation::ParseTelemetry(Json, T));
    TestTrue(TEXT("homed"), T.Homed());
    TestEqual(TEXT("machine"), T.Machine, FVector(10, 20, 30));
    TestEqual(TEXT("bed y"), T.BedWorldY, -20.0);
    TestEqual(TEXT("z min"), T.LimitMin.Z, 42.0);
    TestEqual(TEXT("opening"), T.OpeningPct, 75.0);
    TestTrue(TEXT("force"), T.HasForce() && FMath::IsNearlyEqual(T.ForceN, 1.5));
    TestTrue(TEXT("camera live"), T.bCameraLive && T.bCameraSimulated);
    TestEqual(TEXT("lease"), T.LeaseId, FString(TEXT("abc")));
    TestTrue(TEXT("health"), T.Health.FindRef(TEXT("camera")).bOk);
    AEStation::FTelemetry Null;
    TestTrue(TEXT("null force parses"), AEStation::ParseTelemetry(
        TEXT(R"({"v":1,"type":"station.telemetry","force":{"value_n":null},"gripper":{"opening_pct":null}})"), Null));
    TestFalse(TEXT("null force unavailable"), Null.HasForce());
    TestEqual(TEXT("unknown opening"), Null.OpeningPct, -1.0);
    TestFalse(TEXT("wrong version"), AEStation::ParseTelemetry(TEXT(R"({"v":2,"type":"station.telemetry"})"), Null));
    TestFalse(TEXT("garbage"), AEStation::ParseTelemetry(TEXT("{not json"), Null));
    AEStation::FMessageBuilder B;
    const FString A1 = B.Make(TEXT("station.stop")), A2 = B.Make(TEXT("station.stop"));
    TestTrue(TEXT("seq increments"), A1.Contains(TEXT("\"seq\":1")) && A2.Contains(TEXT("\"seq\":2")));
    TestTrue(TEXT("version"), A1.Contains(TEXT("\"v\":1")));
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAESplitCameraGate, "AlterEgo.Station.SplitHostCameraGate",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAESplitCameraGate::RunTest(const FString&)
{
    AEStation::FTelemetry T;
    // Control host without a camera-host link: the backend camera check does not veto.
    TestTrue(TEXT("parse unmonitored"), AEStation::ParseTelemetry(TEXT(R"({"v":1,"type":"station.telemetry",
        "camera":{"state":"NOT_MONITORED","live":false,"monitored":false,"reachable":false}})"), T));
    TestFalse(TEXT("unmonitored flag"), T.bCameraMonitored);
    TestTrue(TEXT("unmonitored gate ok"), T.CameraGateOk());
    // Monitored camera host that stopped answering: vetoes.
    TestTrue(TEXT("parse unreachable"), AEStation::ParseTelemetry(TEXT(R"({"v":1,"type":"station.telemetry",
        "camera":{"state":"UNREACHABLE","live":false,"monitored":true,"reachable":false,"host":"http://cam:8780"}})"), T));
    TestFalse(TEXT("unreachable gate"), T.CameraGateOk());
    TestFalse(TEXT("unreachable flag"), T.bCameraHostReachable);
    // Old single-host server (no monitored field): live decides, as before.
    TestTrue(TEXT("parse legacy"), AEStation::ParseTelemetry(TEXT(R"({"v":1,"type":"station.telemetry",
        "camera":{"state":"EXPIRED","live":false}})"), T));
    TestTrue(TEXT("legacy monitored"), T.bCameraMonitored);
    TestFalse(TEXT("legacy expired vetoes"), T.CameraGateOk());
    return true;
}

IMPLEMENT_SIMPLE_AUTOMATION_TEST(FAEEndpoints, "AlterEgo.Station.EndpointResolution",
    EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)
bool FAEEndpoints::RunTest(const FString&)
{
    using namespace AEStation;
    FEndpointInputs In;
    FEndpoints E = ResolveEndpoints(In);
    TestEqual(TEXT("sim default"), E.ControlUrl, FString(TEXT("ws://127.0.0.1:8765/api/v1/ws")));
    TestEqual(TEXT("sim camera same host"), E.CameraHost, FString(TEXT("127.0.0.1")));
    TestFalse(TEXT("sim not split"), E.bSplit);

    In = FEndpointInputs();
    In.CmdControlHost = TEXT("pi-control");
    In.CmdCameraHost = TEXT("camera-pc");
    E = ResolveEndpoints(In);
    TestEqual(TEXT("split control url"), E.ControlUrl, FString(TEXT("ws://pi-control:8765/api/v1/ws")));
    TestEqual(TEXT("split camera"), E.CameraHost, FString(TEXT("camera-pc")));
    TestTrue(TEXT("split"), E.bSplit);

    In = FEndpointInputs();
    In.CmdHost = TEXT("station-box:9000");
    E = ResolveEndpoints(In);
    TestEqual(TEXT("single host keeps port"), E.ControlUrl, FString(TEXT("ws://station-box:9000/api/v1/ws")));
    TestEqual(TEXT("single host camera"), E.CameraHost, FString(TEXT("station-box")));
    TestFalse(TEXT("single host not split"), E.bSplit);

    In = FEndpointInputs();
    In.JsonUrl = TEXT("ws://legacy-host:8765/api/v1/ws");
    E = ResolveEndpoints(In);
    TestEqual(TEXT("legacy json url"), E.ControlUrl, In.JsonUrl);
    TestEqual(TEXT("legacy camera falls back"), E.CameraHost, FString(TEXT("legacy-host")));

    In.JsonCameraHost = TEXT("camera-pc");
    In.CmdUrl = TEXT("ws://127.0.0.1:8765/api/v1/ws");
    E = ResolveEndpoints(In);
    TestEqual(TEXT("cmd url wins"), E.ControlUrl, In.CmdUrl);
    TestEqual(TEXT("json camera host"), E.CameraHost, FString(TEXT("camera-pc")));

    In = FEndpointInputs();
    In.JsonControlHost = TEXT("pi-control");
    In.CmdControlHost = TEXT("other-pi");
    TestEqual(TEXT("cmd host beats json"), ResolveEndpoints(In).ControlHost, FString(TEXT("other-pi")));
    TestEqual(TEXT("ipv6 host"), HostOf(TEXT("ws://[fd00::1]:8765/api/v1/ws")), FString(TEXT("fd00::1")));
    return true;
}

#endif
