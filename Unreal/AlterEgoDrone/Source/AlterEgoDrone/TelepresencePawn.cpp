#include "TelepresencePawn.h"
#include "UnrealVideoReceiver.h"
#include "VRDisplayManager.h"
#include "VideoScreenWidget.h"
#include "HomeScreenWidget.h"
#include "StationScreenWidget.h"
#include "StationClient.h"
#include "Camera/CameraComponent.h"
#include "Components/WidgetComponent.h"
#include "Components/WidgetInteractionComponent.h"
#include "MotionControllerComponent.h"
#include "HeadMountedDisplayFunctionLibrary.h"
#include "InputAction.h"
#include "InputActionValue.h"
#include "InputMappingContext.h"
#include "InputModifiers.h"
#include "InputTriggers.h"
#include "EnhancedInputComponent.h"
#include "EnhancedInputSubsystems.h"
#include "EnhancedPlayerInput.h"
#include "Engine/LocalPlayer.h"
#include "GameFramework/PlayerController.h"
#include "Kismet/KismetSystemLibrary.h"
#include "Misc/App.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "UnrealClient.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

DEFINE_LOG_CATEGORY_STATIC(LogAlterEgo, Log, All);

ATelepresencePawn::ATelepresencePawn()
{
    PrimaryActorTick.bCanEverTick = true;
    AutoPossessPlayer = EAutoReceiveInput::Player0;
    Origin = CreateDefaultSubobject<USceneComponent>(TEXT("VROrigin"));
    RootComponent = Origin;
    Camera = CreateDefaultSubobject<UCameraComponent>(TEXT("HeadCamera"));
    Camera->SetupAttachment(Origin);
    Camera->bLockToHmd = true;
    Camera->SetFieldOfView(95);
    LeftHand = CreateDefaultSubobject<UMotionControllerComponent>(TEXT("LeftController"));
    RightHand = CreateDefaultSubobject<UMotionControllerComponent>(TEXT("RightController"));
    LeftHand->SetupAttachment(Origin);
    RightHand->SetupAttachment(Origin);
    LeftHand->SetTrackingMotionSource(TEXT("Left"));
    RightHand->SetTrackingMotionSource(TEXT("Right"));
    LaserPointer = CreateDefaultSubobject<UWidgetInteractionComponent>(TEXT("LaserPointer"));
    LaserPointer->SetupAttachment(RightHand);
    LaserPointer->InteractionDistance = 600;
    LaserPointer->VirtualUserIndex = 0;
    LaserPointer->PointerIndex = 0;
    LaserPointer->DebugColor = FLinearColor(1.f, 0.6f, 0.1f);
    MousePointer = CreateDefaultSubobject<UWidgetInteractionComponent>(TEXT("MousePointer"));
    MousePointer->SetupAttachment(Origin);
    MousePointer->InteractionSource = EWidgetInteractionSource::Mouse;
    MousePointer->InteractionDistance = 2000;
    MousePointer->VirtualUserIndex = 1;
    MousePointer->PointerIndex = 1;
    Display = CreateDefaultSubobject<UVRDisplayManager>(TEXT("VRDisplayManager"));
    StationDisplay = CreateDefaultSubobject<UVRDisplayManager>(TEXT("StationDisplayManager"));
    HomeDisplay = CreateDefaultSubobject<UVRDisplayManager>(TEXT("HomeDisplayManager"));
}

void ATelepresencePawn::BeginPlay()
{
    Super::BeginPlay();
    StartS = FPlatformTime::Seconds();
    Receiver = NewObject<UUnrealVideoReceiver>(this);
    FParse::Value(FCommandLine::Get(), TEXT("AEDMapping="), Receiver->MappingName);
    StationReceiver = NewObject<UUnrealVideoReceiver>(this);
    StationReceiver->MappingName = TEXT("AlterEgoStation.Video.v1");
    FParse::Value(FCommandLine::Get(), TEXT("AEStationMapping="), StationReceiver->MappingName);
    FParse::Value(FCommandLine::Get(), TEXT("AEDStaleMs="), StaleMs);
    StaleMs = FMath::Clamp(StaleMs, 100.f, 10000.f);
    SettingsPath = FPaths::ConvertRelativePathToFull(FPaths::ProjectDir() / TEXT("../../Saved/display.json"));
    FParse::Value(FCommandLine::Get(), TEXT("AEDSettings="), SettingsPath);
    FParse::Value(FCommandLine::Get(), TEXT("AEAutoSelect="), AutoSelect);
    if (AutoSelect.IsEmpty()) FParse::Value(FCommandLine::Get(), TEXT("AEStartBody="), AutoSelect);
    FParse::Value(FCommandLine::Get(), TEXT("AEScreenshot="), ScreenshotPath);
    FParse::Value(FCommandLine::Get(), TEXT("AEScreenshotAt="), ScreenshotAt);
    FParse::Value(FCommandLine::Get(), TEXT("AEExitAfter="), ExitAfter);
    bSimInput = FParse::Param(FCommandLine::Get(), TEXT("AESimInput"));

    Display->Initialize(Origin);
    StationDisplay->Initialize(Origin, UStationScreenWidget::StaticClass(), TEXT("StationScreen"));
    HomeDisplay->Initialize(Origin, UHomeScreenWidget::StaticClass(), TEXT("HomeScreen"), true);
    HomeDisplay->bFlat = true;
    HomeDisplay->Distance = 200;
    LayoutAll(true);

    StationClient = NewObject<UStationClient>(this);
    ConfigureStation();
    DroneBody = MakeUnique<FDroneBody>([this]() { return Receiver && Receiver->IsFresh(StaleMs); });
    DroneBody->Probe = [this]() { return Receiver && Receiver->IsFresh(StaleMs); };
    StationBody = MakeUnique<FStationBody>(StationClient.Get(), [this]()
    {
        FStationCardState S;
        S.bConnected = StationClient && StationClient->HasFreshTelemetry(FPlatformTime::Seconds(), 1.5);
        if (S.bConnected)
        {
            const auto& T = StationClient->Telemetry();
            S.State = T.State;
            S.bSimulation = T.bSimulation;
            S.bCameraLive = T.bCameraLive;
        }
        return S;
    });
    StationBody->OnDeactivated = [this]() { Teleop.Reset(); LastTeleop = FTeleopCommand(); KeyboardGrip = 0; };
    Session.Register(DroneBody.Get());
    Session.Register(StationBody.Get());
    if (auto* Home = Cast<UHomeScreenWidget>(HomeDisplay->UserWidget()))
        Home->OnSelect = [this](EAlterEgoBody Body) { SelectBody(Body); };
    GoHome();
}

void ATelepresencePawn::ConfigureStation()
{
    // Saved/station.json (git-ignored):
    //   {"control_host": "<pi tailscale name>", "camera_host": "<camera pc tailscale name>", "token": "...", "operator": "..."}
    // ("url": "ws://host:8765/api/v1/ws" from the single-host setup still works.)
    // Hosts may be overridden with -AEStationControlHost= / -AEStationCameraHost= / -AEStationHost=.
    // The token is never accepted on the command line, where other processes could read it.
    FString Path = FPaths::ConvertRelativePathToFull(FPaths::ProjectDir() / TEXT("../../Saved/station.json"));
    FParse::Value(FCommandLine::Get(), TEXT("AEStationConfig="), Path);
    AEStation::FEndpointInputs In;
    FString Token, Operator = FPlatformProcess::UserName();
    FString Json;
    if (FFileHelper::LoadFileToString(Json, *Path))
    {
        TSharedPtr<FJsonObject> O;
        auto Reader = TJsonReaderFactory<>::Create(Json);
        if (FJsonSerializer::Deserialize(Reader, O) && O.IsValid())
        {
            if (!O->TryGetStringField(TEXT("control_url"), In.JsonUrl)) O->TryGetStringField(TEXT("url"), In.JsonUrl);
            O->TryGetStringField(TEXT("control_host"), In.JsonControlHost);
            O->TryGetStringField(TEXT("camera_host"), In.JsonCameraHost);
            O->TryGetStringField(TEXT("token"), Token);
            O->TryGetStringField(TEXT("operator"), Operator);
        }
    }
    FParse::Value(FCommandLine::Get(), TEXT("AEStationUrl="), In.CmdUrl);
    FParse::Value(FCommandLine::Get(), TEXT("AEStationControlHost="), In.CmdControlHost);
    FParse::Value(FCommandLine::Get(), TEXT("AEStationCameraHost="), In.CmdCameraHost);
    FParse::Value(FCommandLine::Get(), TEXT("AEStationHost="), In.CmdHost);
    StationEndpoints = AEStation::ResolveEndpoints(In);
    StationClient->Configure(StationEndpoints.ControlUrl, Token, Operator);
    UE_LOG(LogAlterEgo, Log, TEXT("Station control: %s | camera host: %s%s (token %s)"), *StationEndpoints.ControlUrl,
        *StationEndpoints.CameraHost, StationEndpoints.bSplit ? TEXT(" [split]") : TEXT(""),
        Token.IsEmpty() ? TEXT("not set") : TEXT("set"));
}

// ---------------------------------------------------------------------------
// Input
// ---------------------------------------------------------------------------
UInputAction* ATelepresencePawn::NewAction(FName Name, bool bAxis)
{
    auto* Action = NewObject<UInputAction>(this, Name);
    Action->ValueType = bAxis ? EInputActionValueType::Axis1D : EInputActionValueType::Boolean;
    Named.Add(Name, Action);
    return Action;
}

UInputAction* ATelepresencePawn::A(FName Name) const
{
    const TObjectPtr<UInputAction>* Found = Named.Find(Name);
    return Found ? Found->Get() : nullptr;
}

void ATelepresencePawn::Map(UInputMappingContext* Context, UInputAction* Action, const TCHAR* KeyName, bool bNegate,
                            float HoldSeconds, float TapSeconds)
{
    const FKey Key(KeyName);
    if (!Key.IsValid())
    {
        UE_LOG(LogAlterEgo, Warning, TEXT("Input key unavailable in this engine/runtime: %s"), KeyName);
        return;
    }
    FEnhancedActionKeyMapping& Mapping = Context->MapKey(Action, Key);
    if (bNegate) Mapping.Modifiers.Add(NewObject<UInputModifierNegate>(this));
    if (HoldSeconds > 0)
    {
        auto* Hold = NewObject<UInputTriggerHold>(this);
        Hold->HoldTimeThreshold = HoldSeconds;
        Hold->bIsOneShot = true;
        Mapping.Triggers.Add(Hold);
    }
    if (TapSeconds > 0)
    {
        auto* Tap = NewObject<UInputTriggerTap>(this);
        Tap->TapReleaseTimeThreshold = TapSeconds;
        Mapping.Triggers.Add(Tap);
    }
}

void ATelepresencePawn::AddMapping(UInputAction* Action, const TCHAR* KeyName)
{
    Map(MappingContext, Action, KeyName);
}

void ATelepresencePawn::MakeInput()
{
    if (MappingContext) return;
    // ---- Drone context: the original bindings, unchanged except B. ----
    // B was "recenter on press"; it is now recenter on a short tap and return-home on
    // a 0.8 s hold, so the two never conflict. Keyboard R still recenters instantly.
    MappingContext = NewObject<UInputMappingContext>(this, TEXT("DroneContext"));
    for (int32 Index=0; Index<12; ++Index)
    {
        auto* Action = NewObject<UInputAction>(this);
        Action->ValueType = Index == 11 ? EInputActionValueType::Axis1D : EInputActionValueType::Boolean;
        Actions.Add(Action);
    }
    AddMapping(Actions[0], TEXT("M")); AddMapping(Actions[0], TEXT("OculusTouch_Right_A_Click"));
    AddMapping(Actions[1], TEXT("R"));
    Map(MappingContext, NewAction(TEXT("DroneRecenterTap"), false), TEXT("OculusTouch_Right_B_Click"), false, 0, .5f);
    AddMapping(Actions[2], TEXT("H")); AddMapping(Actions[2], TEXT("OculusTouch_Left_Y_Click"));
    AddMapping(Actions[3], TEXT("F11")); AddMapping(Actions[3], TEXT("OculusTouch_Left_Thumbstick_Click"));
    AddMapping(Actions[4], TEXT("Equals")); AddMapping(Actions[4], TEXT("Add")); AddMapping(Actions[4], TEXT("OculusTouch_Right_Thumbstick_Up"));
    AddMapping(Actions[5], TEXT("Hyphen")); AddMapping(Actions[5], TEXT("Subtract")); AddMapping(Actions[5], TEXT("OculusTouch_Right_Thumbstick_Down"));
    AddMapping(Actions[6], TEXT("Tab")); AddMapping(Actions[6], TEXT("OculusTouch_Left_X_Click"));
    AddMapping(Actions[7], TEXT("C")); AddMapping(Actions[8], TEXT("V"));
    AddMapping(Actions[9], TEXT("Escape")); AddMapping(Actions[9], TEXT("OculusTouch_Left_Menu_Click"));
    AddMapping(Actions[10], TEXT("Q")); AddMapping(Actions[10], TEXT("OculusTouch_Right_Thumbstick_Click"));
    AddMapping(Actions[11], TEXT("MouseX"));
    UInputAction* DroneHome = NewAction(TEXT("DroneReturnHome"), false);
    Map(MappingContext, DroneHome, TEXT("OculusTouch_Right_B_Click"), false, .8f);
    Map(MappingContext, DroneHome, TEXT("BackSpace"));
    Map(MappingContext, DroneHome, TEXT("Gamepad_Special_Right"));

    // ---- Home context ----
    HomeContext = NewObject<UInputMappingContext>(this, TEXT("HomeContext"));
    UInputAction* Left = NewAction(TEXT("HomeLeft"), false);
    UInputAction* Right = NewAction(TEXT("HomeRight"), false);
    UInputAction* Confirm = NewAction(TEXT("HomeConfirm"), false);
    UInputAction* One = NewAction(TEXT("HomeDrone"), false);
    UInputAction* Two = NewAction(TEXT("HomeStation"), false);
    UInputAction* Laser = NewAction(TEXT("HomeLaser"), false);
    UInputAction* Mouse = NewAction(TEXT("HomeMouse"), false);
    UInputAction* HomeRecenter = NewAction(TEXT("HomeRecenter"), false);
    for (const TCHAR* K : {TEXT("Left"), TEXT("A"), TEXT("OculusTouch_Left_Thumbstick_Left"), TEXT("OculusTouch_Right_Thumbstick_Left"), TEXT("Gamepad_DPad_Left"), TEXT("Gamepad_LeftStick_Left")})
        Map(HomeContext, Left, K);
    for (const TCHAR* K : {TEXT("Right"), TEXT("D"), TEXT("OculusTouch_Left_Thumbstick_Right"), TEXT("OculusTouch_Right_Thumbstick_Right"), TEXT("Gamepad_DPad_Right"), TEXT("Gamepad_LeftStick_Right")})
        Map(HomeContext, Right, K);
    for (const TCHAR* K : {TEXT("Enter"), TEXT("SpaceBar"), TEXT("OculusTouch_Right_A_Click"), TEXT("OculusTouch_Left_X_Click"), TEXT("Gamepad_FaceButton_Bottom")})
        Map(HomeContext, Confirm, K);
    Map(HomeContext, One, TEXT("One"));
    Map(HomeContext, Two, TEXT("Two"));
    Map(HomeContext, Laser, TEXT("OculusTouch_Right_Trigger_Click"));
    Map(HomeContext, Mouse, TEXT("LeftMouseButton"));
    Map(HomeContext, HomeRecenter, TEXT("R"));
    Map(HomeContext, HomeRecenter, TEXT("OculusTouch_Right_B_Click"));

    // ---- Station context (no overlap concerns: only one context is active) ----
    StationContext = NewObject<UInputMappingContext>(this, TEXT("StationContext"));
    UInputAction* MoveX = NewAction(TEXT("StationMoveX"), true);
    UInputAction* MoveY = NewAction(TEXT("StationMoveY"), true);
    UInputAction* MoveZ = NewAction(TEXT("StationMoveZ"), true);
    UInputAction* Wrist = NewAction(TEXT("StationReservedWrist"), true);
    UInputAction* Grip = NewAction(TEXT("StationGripper"), true);
    UInputAction* Deadman = NewAction(TEXT("StationDeadman"), true);
    UInputAction* Precision = NewAction(TEXT("StationPrecision"), true);
    UInputAction* GripOpenKey = NewAction(TEXT("StationGripOpenKey"), true);
    UInputAction* GripCloseKey = NewAction(TEXT("StationGripCloseKey"), true);
    UInputAction* EStop = NewAction(TEXT("StationEStop"), false);
    UInputAction* ResetEStop = NewAction(TEXT("StationResetEStop"), false);
    UInputAction* HomeAxes = NewAction(TEXT("StationHomeAxes"), false);
    UInputAction* Hud = NewAction(TEXT("StationHud"), false);
    UInputAction* StationRecenter = NewAction(TEXT("StationRecenter"), false);
    UInputAction* StationReturn = NewAction(TEXT("StationReturnHome"), false);
    Map(StationContext, MoveX, TEXT("OculusTouch_Left_Thumbstick_X"));
    Map(StationContext, MoveX, TEXT("Gamepad_LeftX"));
    Map(StationContext, MoveX, TEXT("D"));
    Map(StationContext, MoveX, TEXT("A"), true);
    Map(StationContext, MoveY, TEXT("OculusTouch_Left_Thumbstick_Y"));
    Map(StationContext, MoveY, TEXT("Gamepad_LeftY"));
    Map(StationContext, MoveY, TEXT("W"));
    Map(StationContext, MoveY, TEXT("S"), true);
    Map(StationContext, MoveZ, TEXT("OculusTouch_Right_Thumbstick_Y"));
    Map(StationContext, MoveZ, TEXT("Gamepad_RightY"));
    Map(StationContext, MoveZ, TEXT("E"));
    Map(StationContext, MoveZ, TEXT("Q"), true);
    Map(StationContext, Wrist, TEXT("OculusTouch_Right_Thumbstick_X"));   // reserved: no wrist motor fitted
    Map(StationContext, Grip, TEXT("OculusTouch_Right_Trigger_Axis"));
    Map(StationContext, Grip, TEXT("Gamepad_RightTriggerAxis"));
    Map(StationContext, Deadman, TEXT("OculusTouch_Right_Grip_Axis"));
    Map(StationContext, Deadman, TEXT("OculusTouch_Left_Grip_Axis"));
    Map(StationContext, Deadman, TEXT("Gamepad_LeftShoulder"));
    Map(StationContext, Deadman, TEXT("SpaceBar"));
    Map(StationContext, Precision, TEXT("OculusTouch_Left_Trigger_Axis"));
    Map(StationContext, Precision, TEXT("Gamepad_LeftTriggerAxis"));
    Map(StationContext, Precision, TEXT("LeftControl"));
    Map(StationContext, GripOpenKey, TEXT("LeftBracket"));
    Map(StationContext, GripCloseKey, TEXT("RightBracket"));
    Map(StationContext, EStop, TEXT("OculusTouch_Right_A_Click"));
    Map(StationContext, EStop, TEXT("Gamepad_FaceButton_Bottom"));
    Map(StationContext, EStop, TEXT("Escape"));
    Map(StationContext, EStop, TEXT("P"));
    Map(StationContext, ResetEStop, TEXT("OculusTouch_Left_X_Click"), false, 2.f);
    Map(StationContext, ResetEStop, TEXT("Gamepad_FaceButton_Left"), false, 2.f);
    Map(StationContext, ResetEStop, TEXT("T"), false, 2.f);
    Map(StationContext, HomeAxes, TEXT("OculusTouch_Left_Thumbstick_Click"), false, 2.f);
    Map(StationContext, HomeAxes, TEXT("Gamepad_LeftThumbstick"), false, 2.f);
    Map(StationContext, HomeAxes, TEXT("G"), false, 2.f);
    Map(StationContext, Hud, TEXT("OculusTouch_Left_Y_Click"));
    Map(StationContext, Hud, TEXT("H"));
    Map(StationContext, NewAction(TEXT("StationRecenterTap"), false), TEXT("OculusTouch_Right_B_Click"), false, 0, .5f);
    Map(StationContext, StationRecenter, TEXT("R"));
    Map(StationContext, StationReturn, TEXT("OculusTouch_Right_B_Click"), false, .8f);
    Map(StationContext, StationReturn, TEXT("OculusTouch_Left_Menu_Click"));
    Map(StationContext, StationReturn, TEXT("BackSpace"));
    Map(StationContext, StationReturn, TEXT("Gamepad_Special_Right"));
}

void ATelepresencePawn::SetupPlayerInputComponent(UInputComponent* Input)
{
    Super::SetupPlayerInputComponent(Input);
    MakeInput();
    auto* Enhanced = Cast<UEnhancedInputComponent>(Input);
    if (!Enhanced) return;
    Enhanced->BindAction(Actions[0], ETriggerEvent::Started, this, &ATelepresencePawn::SwitchMode);
    Enhanced->BindAction(Actions[1], ETriggerEvent::Started, this, &ATelepresencePawn::Recenter);
    Enhanced->BindAction(A(TEXT("DroneRecenterTap")), ETriggerEvent::Triggered, this, &ATelepresencePawn::Recenter);
    Enhanced->BindAction(Actions[2], ETriggerEvent::Started, this, &ATelepresencePawn::ToggleHud);
    Enhanced->BindAction(Actions[3], ETriggerEvent::Started, this, &ATelepresencePawn::Fullscreen);
    Enhanced->BindAction(Actions[4], ETriggerEvent::Started, this, &ATelepresencePawn::AdjustUp);
    Enhanced->BindAction(Actions[5], ETriggerEvent::Started, this, &ATelepresencePawn::AdjustDown);
    Enhanced->BindAction(Actions[6], ETriggerEvent::Started, this, &ATelepresencePawn::CycleSetting);
    Enhanced->BindAction(Actions[7], ETriggerEvent::Started, this, &ATelepresencePawn::ToggleCrosshair);
    Enhanced->BindAction(Actions[8], ETriggerEvent::Started, this, &ATelepresencePawn::ToggleHorizon);
    Enhanced->BindAction(Actions[9], ETriggerEvent::Started, this, &ATelepresencePawn::ExitImmersive);
    Enhanced->BindAction(Actions[10], ETriggerEvent::Started, this, &ATelepresencePawn::ExitImmersive);
    Enhanced->BindAction(Actions[11], ETriggerEvent::Triggered, this, &ATelepresencePawn::Look);
    Enhanced->BindAction(A(TEXT("DroneReturnHome")), ETriggerEvent::Triggered, this, &ATelepresencePawn::GoHome);

    Enhanced->BindAction(A(TEXT("HomeLeft")), ETriggerEvent::Started, this, &ATelepresencePawn::HomeFocusLeft);
    Enhanced->BindAction(A(TEXT("HomeRight")), ETriggerEvent::Started, this, &ATelepresencePawn::HomeFocusRight);
    Enhanced->BindAction(A(TEXT("HomeConfirm")), ETriggerEvent::Started, this, &ATelepresencePawn::HomeConfirm);
    Enhanced->BindAction(A(TEXT("HomeDrone")), ETriggerEvent::Started, this, &ATelepresencePawn::HomeDrone);
    Enhanced->BindAction(A(TEXT("HomeStation")), ETriggerEvent::Started, this, &ATelepresencePawn::HomeStation);
    Enhanced->BindAction(A(TEXT("HomeLaser")), ETriggerEvent::Started, this, &ATelepresencePawn::LaserPress);
    Enhanced->BindAction(A(TEXT("HomeLaser")), ETriggerEvent::Completed, this, &ATelepresencePawn::LaserRelease);
    Enhanced->BindAction(A(TEXT("HomeMouse")), ETriggerEvent::Started, this, &ATelepresencePawn::MousePress);
    Enhanced->BindAction(A(TEXT("HomeMouse")), ETriggerEvent::Completed, this, &ATelepresencePawn::MouseRelease);
    Enhanced->BindAction(A(TEXT("HomeRecenter")), ETriggerEvent::Started, this, &ATelepresencePawn::Recenter);

    Enhanced->BindAction(A(TEXT("StationEStop")), ETriggerEvent::Started, this, &ATelepresencePawn::StationEStop);
    Enhanced->BindAction(A(TEXT("StationResetEStop")), ETriggerEvent::Triggered, this, &ATelepresencePawn::StationResetEStop);
    Enhanced->BindAction(A(TEXT("StationHomeAxes")), ETriggerEvent::Triggered, this, &ATelepresencePawn::StationHomeAxes);
    Enhanced->BindAction(A(TEXT("StationHud")), ETriggerEvent::Started, this, &ATelepresencePawn::StationToggleHud);
    Enhanced->BindAction(A(TEXT("StationRecenter")), ETriggerEvent::Started, this, &ATelepresencePawn::Recenter);
    Enhanced->BindAction(A(TEXT("StationRecenterTap")), ETriggerEvent::Triggered, this, &ATelepresencePawn::Recenter);
    Enhanced->BindAction(A(TEXT("StationReturnHome")), ETriggerEvent::Triggered, this, &ATelepresencePawn::GoHome);
    ApplyContexts();
}

void ATelepresencePawn::ApplyContexts()
{
    auto* PC = Cast<APlayerController>(GetController());
    if (!PC || !MappingContext) return;
    auto* Local = PC->GetLocalPlayer();
    auto* Subsystem = Local ? Local->GetSubsystem<UEnhancedInputLocalPlayerSubsystem>() : nullptr;
    if (!Subsystem) return;
    // Exactly one context at a time, so Drone/Station/Home bindings never conflict.
    Subsystem->RemoveMappingContext(MappingContext);
    Subsystem->RemoveMappingContext(HomeContext);
    Subsystem->RemoveMappingContext(StationContext);
    const EAlterEgoBody Body = Session.Active();
    UInputMappingContext* Ctx = Body == EAlterEgoBody::Drone ? MappingContext.Get()
        : Body == EAlterEgoBody::Station ? StationContext.Get() : HomeContext.Get();
    Subsystem->AddMappingContext(Ctx, 0);
    const bool bDesktopHome = Body == EAlterEgoBody::None && !UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled();
    PC->bShowMouseCursor = bDesktopHome;
    PC->bEnableClickEvents = bDesktopHome;
    if (bDesktopHome)
    {
        FInputModeGameAndUI Mode;
        Mode.SetHideCursorDuringCapture(false);
        PC->SetInputMode(Mode);
    }
    else
    {
        PC->SetInputMode(FInputModeGameOnly());
    }
}

float ATelepresencePawn::AxisValue(FName Name) const
{
    auto* PC = Cast<APlayerController>(GetController());
    auto* Local = PC ? PC->GetLocalPlayer() : nullptr;
    auto* Subsystem = Local ? Local->GetSubsystem<UEnhancedInputLocalPlayerSubsystem>() : nullptr;
    UEnhancedPlayerInput* PlayerInput = Subsystem ? Subsystem->GetPlayerInput() : nullptr;
    UInputAction* Action = A(Name);
    if (!PlayerInput || !Action) return 0;
    return PlayerInput->GetActionValue(Action).Get<float>();
}

// ---------------------------------------------------------------------------
// Body selection
// ---------------------------------------------------------------------------
void ATelepresencePawn::SelectBody(EAlterEgoBody Body)
{
    if (Body == EAlterEgoBody::None) { GoHome(); return; }
    // FAlterEgoSession deactivates the previous body first: the Station lease is
    // released and a stop sent before the Drone becomes active, and vice versa.
    Session.Select(Body);
    SelectedAtS = FPlatformTime::Seconds();
    Display->SetVisible(Body == EAlterEgoBody::Drone);
    StationDisplay->SetVisible(Body == EAlterEgoBody::Station);
    HomeDisplay->SetVisible(false);
    LaserPointer->bShowDebug = false;
    LaserPointer->bEnableHitTesting = false;
    MousePointer->bEnableHitTesting = false;
    LayoutAll(false);
    ApplyContexts();
    UE_LOG(LogAlterEgo, Log, TEXT("AlterEgo body selected: %s"), Body == EAlterEgoBody::Drone ? TEXT("Drone") : TEXT("Station"));
}

void ATelepresencePawn::GoHome()
{
    const bool bWasStation = Session.Active() == EAlterEgoBody::Station;
    Session.ReturnHome();
    Display->SetVisible(false);
    StationDisplay->SetVisible(false);
    HomeDisplay->SetVisible(true);
    const bool bHmd = UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled();
    LaserPointer->bEnableHitTesting = bHmd;
    LaserPointer->bShowDebug = bHmd;   // visible laser in Development builds
    MousePointer->bEnableHitTesting = !bHmd;
    LayoutAll(true);
    ApplyContexts();
    UE_LOG(LogAlterEgo, Log, TEXT("AlterEgo home screen%s"), bWasStation ? TEXT(" (Station control released)") : TEXT(""));
}

void ATelepresencePawn::LayoutAll(bool bReanchor)
{
    Display->Layout(Camera, bReanchor);
    StationDisplay->Layout(Camera, bReanchor);
    HomeDisplay->Layout(Camera, bReanchor);
}

void ATelepresencePawn::LaserPress() { if (LaserPointer->bEnableHitTesting) LaserPointer->PressPointerKey(EKeys::LeftMouseButton); }
void ATelepresencePawn::LaserRelease() { if (LaserPointer->bEnableHitTesting) LaserPointer->ReleasePointerKey(EKeys::LeftMouseButton); }
void ATelepresencePawn::MousePress() { if (MousePointer->bEnableHitTesting) MousePointer->PressPointerKey(EKeys::LeftMouseButton); }
void ATelepresencePawn::MouseRelease() { if (MousePointer->bEnableHitTesting) MousePointer->ReleasePointerKey(EKeys::LeftMouseButton); }

// ---------------------------------------------------------------------------
// Tick
// ---------------------------------------------------------------------------
void ATelepresencePawn::Tick(float DeltaSeconds)
{
    Super::Tick(DeltaSeconds);
    if (!Receiver) return;
    const double NowS = FPlatformTime::Seconds();
    Receiver->Poll();
    StationReceiver->Poll();
    StationClient->Tick(NowS);
    const bool bTracking = UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled()
        && UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayConnected()
        && UHeadMountedDisplayFunctionLibrary::HasValidTrackingPosition();
    if (bTracking && !bTrackingWasAvailable) Recenter();
    bTrackingWasAvailable = bTracking;
    // HMD poses settle after BeginPlay. Initial anchor uses an actual camera pose.
    ReanchorCountdown -= DeltaSeconds;
    if (!bDidInitialReanchor && ReanchorCountdown <= 0)
    {
        LayoutAll(true);
        bDidInitialReanchor = true;
    }
    SettingsCountdown -= DeltaSeconds;
    if (SettingsCountdown <= 0) { ReadSettings(); SettingsCountdown = .5f; }

    switch (Session.Active())
    {
    case EAlterEgoBody::Drone: TickDrone(); break;
    case EAlterEgoBody::Station: TickStation(NowS, DeltaSeconds); break;
    default: TickHome(); break;
    }
    TickAutomation(NowS);
}

void ATelepresencePawn::TickHome()
{
    auto* Home = Cast<UHomeScreenWidget>(HomeDisplay->UserWidget());
    if (!Home || !DroneBody || !StationBody) return;
    const bool bHmd = UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled();
    const FString Footer = bHmd
        ? TEXT("Point with the right controller and pull the trigger, or use a thumbstick left/right and A.  B: recenter")
        : TEXT("Click a button, press 1 / 2, or use Left/Right + Enter.  R: recenter.  Both bodies work in simulation when offline.");
    Home->Present(DroneBody->Card(), StationBody->Card(), HomeFocus, Footer);
}

void ATelepresencePawn::TickDrone()
{
    const auto& H = Receiver->Header;
    const bool bSim = (H.Flags & AED::Simulated) != 0;
    const bool bTracking = UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled()
        && UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayConnected()
        && UHeadMountedDisplayFunctionLibrary::HasValidTrackingPosition();
    FString Info = FString::Printf(TEXT("%s | %s | %.1f FPS | local CPU frame age %.1f ms | session %.0f s\n"),
        Display->bCockpit ? TEXT("COCKPIT") : TEXT("IMMERSIVE FPV"),
        Receiver->IsFresh(StaleMs) ? TEXT("VIDEO CONNECTED") : TEXT("VIDEO UNAVAILABLE"),
        H.CaptureFps, Receiver->FrameAgeMs() < 100000 ? Receiver->FrameAgeMs() : 0.0, Receiver->SessionSeconds());
    if (Display->bCockpit)
    {
        const bool bMock = bSim && (H.Flags & AED::MockTelemetry);
        const FString Battery = bMock && FMath::IsFinite(H.Battery) ? FString::Printf(TEXT("%.0f%% [SIM]"), H.Battery) : TEXT("Unavailable");
        const FString Gps = bMock && FMath::IsFinite(H.Latitude) && FMath::IsFinite(H.Longitude)
            ? FString::Printf(TEXT("%.5f, %.5f [SIM]"), H.Latitude, H.Longitude) : TEXT("Unavailable");
        const FString Recording = bMock && H.Recording ? (H.Recording == 2 ? TEXT("ON [SIM]") : TEXT("OFF [SIM]")) : TEXT("Unavailable");
        Info += FString::Printf(TEXT("Battery: %s | GPS: %s | Recording: %s\n"), *Battery, *Gps, *Recording);
    }
    Info += Display->SettingText() + TEXT("\nM/A mode | R/B recenter | H/Y HUD | C crosshair | V horizon | Esc/Menu exit VR | Backspace/hold B: AlterEgo home");
    if (!bTracking) Info += TEXT("\nHeadset tracking unavailable - desktop session continues");
    if (auto* Widget = Display->Widget())
        Widget->Present(Receiver->Texture, Receiver->IsFresh(StaleMs), Info, Display->bHud, bSim,
            Display->bCrosshair, Display->bHorizon, Display->Brightness);
}

bool ATelepresencePawn::IsTracking() const
{
    if (!UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled()) return true;   // desktop testing
    return UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayConnected()
        && UHeadMountedDisplayFunctionLibrary::HasValidTrackingPosition()
        && RightHand->IsTracked() && LeftHand->IsTracked()
        && UHeadMountedDisplayFunctionLibrary::GetHMDWornState() != EHMDWornState::NotWorn;
}

bool ATelepresencePawn::IsFocused() const
{
    return FApp::UseVRFocus() ? FApp::HasVRFocus() : FApp::HasFocus();
}

void ATelepresencePawn::TickStation(double NowS, float DeltaSeconds)
{
    const AEStation::FTelemetry& T = StationClient->Telemetry();
    const bool bFreshTelemetry = StationClient->HasFreshTelemetry(NowS, 0.5);
    const bool bVideoFresh = StationReceiver->IsFresh(StaleMs);
    const bool bTracking = IsTracking();
    const bool bFocused = IsFocused() || bSimInput;
    StationClient->SetClientState(StationReceiver->FrameAgeMs(), bVideoFresh, bTracking, bFocused);

    KeyboardGrip = FMath::Clamp(KeyboardGrip + (AxisValue(TEXT("StationGripCloseKey")) - AxisValue(TEXT("StationGripOpenKey"))) * 0.8f * DeltaSeconds, 0.f, 1.f);
    FTeleopInput In;
    In.LeftX = AxisValue(TEXT("StationMoveX"));
    In.LeftY = AxisValue(TEXT("StationMoveY"));
    In.RightY = AxisValue(TEXT("StationMoveZ"));
    In.RightX = AxisValue(TEXT("StationReservedWrist"));
    In.Trigger = FMath::Max(AxisValue(TEXT("StationGripper")), KeyboardGrip);
    In.bDeadman = AxisValue(TEXT("StationDeadman")) > 0.5f;
    In.bPrecision = AxisValue(TEXT("StationPrecision")) > 0.5f;
    if (bSimInput)
    {
        // Automated desktop smoke test: hold the dead-man and push X briefly once homed.
        const double Since = NowS - SelectedAtS;
        In.bDeadman = Since > 6 && Since < 14;
        In.LeftX = Since > 8 && Since < 10 && T.Homed() ? .8f : 0.f;
        In.Trigger = Since > 10 && Since < 13 ? .7f : 0.f;
    }
    FTeleopContext Ctx;
    Ctx.bBodyActive = StationBody && StationBody->IsActive();
    Ctx.bConnected = StationClient->IsConnected();
    Ctx.bTelemetryFresh = bFreshTelemetry;
    Ctx.bLeaseHeld = StationClient->LeaseHeld();
    Ctx.bHomed = bFreshTelemetry && T.Homed();
    Ctx.bEStopLatched = T.bEStop;
    Ctx.bVideoFresh = bVideoFresh;
    Ctx.bCameraLive = bFreshTelemetry && T.CameraGateOk();
    Ctx.bFocused = bFocused;
    Ctx.bTracking = bTracking;
    LastTeleop = Teleop.Update(In, Ctx, NowS);
    if (LastTeleop.bSendVelocity) StationClient->SendVelocity(LastTeleop.Intent, LastTeleop.bDeadman, LastTeleop.bPrecision);
    if (LastTeleop.bSendStop) StationClient->SendStop(TEXT("dead-man released or control disarmed"));
    if (LastTeleop.bSendGrip) StationClient->SendGripper(LastTeleop.GripClosed);

    // ---- presentation ----
    FStationView V;
    V.Texture = StationReceiver->Texture;
    V.bVideoFresh = bVideoFresh;
    V.bSimulatedCamera = (T.bCameraSimulated || (StationReceiver->Header.Flags & AED::Simulated) != 0);
    const FString CamLabel = T.CameraLabel.IsEmpty() ? FString(TEXT("STATION CAMERA")) : T.CameraLabel;
    V.CameraBanner = V.bSimulatedCamera
        ? TEXT("SIMULATED CAMERA - NOT A LIVE VIEW OF THE ROBOT")
        : CamLabel + TEXT("  -  fixed monoscopic camera (does not follow your head)");
    // Critical warnings stay visible even when the HUD is hidden.
    TArray<FString> Critical;
    if (!StationClient->IsConnected()) Critical.Add(TEXT("STATION BACKEND OFFLINE"));
    else if (!bFreshTelemetry) Critical.Add(TEXT("BACKEND TELEMETRY STALE"));
    if (T.bEStop) Critical.Add(TEXT("EMERGENCY STOP LATCHED"));
    if (!bVideoFresh || (bFreshTelemetry && !T.CameraGateOk()))
        Critical.Add(bFreshTelemetry && !T.bCameraHostReachable ? TEXT("CAMERA HOST UNREACHABLE") : TEXT("CAMERA UNAVAILABLE"));
    if (bFreshTelemetry && T.bForceSaturated) Critical.Add(TEXT("FORCE SENSOR SATURATED"));
    if (bFreshTelemetry && !T.bGripperConnected) Critical.Add(TEXT("GRIPPER (ARDUINO) DISCONNECTED"));
    if (!bTracking) Critical.Add(TEXT("TRACKING LOST - MOTION STOPPED"));
    V.Critical = FString::Join(Critical, TEXT("\n"));
    V.bArmed = LastTeleop.bArmed && T.bArmed;
    V.ArmText = V.bArmed ? TEXT("ARMED") : (T.bEStop ? TEXT("E-STOP") : TEXT("DISARMED"));
    V.bShowHud = bStationHud;
    V.Brightness = StationDisplay->Brightness;
    V.bHaveWorkspace = bFreshTelemetry;
    V.Machine = T.Machine;
    V.LimitMin = T.LimitMin;
    V.LimitMax = T.LimitMax;
    V.GripperClosed = T.bGripperAttached ? static_cast<float>(T.GripperPosition) : -1.f;

    auto HealthText = [&T](const TCHAR* Key)
    {
        const AEStation::FHealthItem* H = T.Health.Find(Key);
        return H ? FString::Printf(TEXT("%s %s"), H->bOk ? TEXT("OK") : TEXT("!!"), *H->State) : FString(TEXT("--"));
    };
    FString Hud;
    Hud += FString::Printf(TEXT("STATION %s%s | backend %s | telemetry age %.0f ms | video age %.0f ms\n"),
        *T.State, T.bSimulation ? TEXT(" [SIMULATION]") : TEXT(""), *StationClient->Status(),
        FMath::Min(StationClient->TelemetryAgeS(NowS) * 1000.0, 99999.0),
        FMath::Min(StationReceiver->FrameAgeMs(), 99999.0));
    Hud += FString::Printf(TEXT("Gripper tip (bed frame): X %.1f  Y %.1f  Z %.1f mm   | machine X %.1f Y %.1f Z %.1f | bed travel %.1f mm\n"),
        T.TipBed.X, T.TipBed.Y, T.TipBed.Z, T.Machine.X, T.Machine.Y, T.Machine.Z, -T.BedWorldY);
    Hud += FString::Printf(TEXT("Homed axes: %s%s%s\n"), T.HomedAxes.IsEmpty() ? TEXT("NONE") : *T.HomedAxes.ToUpper(),
        T.bCalibrated ? TEXT("") : TEXT("  | NOT CALIBRATED: commissioning speed limit"),
        T.HomingError.IsEmpty() ? TEXT("") : *(TEXT("  | homing error: ") + T.HomingError));
    const FString Opening = T.OpeningPct >= 0 ? FString::Printf(TEXT("%.0f %% open"), T.OpeningPct) : FString(TEXT("unknown (servo idle)"));
    const FString Force = T.HasForce() ? FString::Printf(TEXT("%.2f N%s"), T.ForceN, T.bForceSaturated ? TEXT(" SATURATED") : TEXT("")) : FString(TEXT("unavailable"));
    Hud += FString::Printf(TEXT("Gripper: %s (closing %.0f %%)%s | Force on load-cell axis: %s (limit %.1f N)\n"),
        *Opening, T.GripperPosition * 100.0, T.GripperFault.IsEmpty() ? TEXT("") : *(TEXT(" FAULT ") + T.GripperFault), *Force, T.ForceLimitN);
    Hud += FString::Printf(TEXT("Health: motion %s | arduino %s | force %s | camera %s | network %s\n"),
        *HealthText(TEXT("motor_controller")), *HealthText(TEXT("arduino")), *HealthText(TEXT("force_sensor")),
        *HealthText(TEXT("camera")), *HealthText(TEXT("network")));
    Hud += FString::Printf(TEXT("Hosts: control %s | camera %s%s\n"), *StationEndpoints.ControlHost, *StationEndpoints.CameraHost,
        StationEndpoints.bSplit ? TEXT(" (split)") : TEXT(""));
    Hud += FString::Printf(TEXT("Camera: %s %s %s | Lease: %s | E-stop: %s\n"), *T.CameraKind, *T.CameraState, *T.CameraMessage,
        StationClient->LeaseHeld() ? TEXT("held") : TEXT("not held"), T.bEStop ? *(TEXT("LATCHED ") + T.EStopReason) : TEXT("clear"));
    if (!LastTeleop.bArmed)
        Hud += TEXT("Disarmed: ") + FString::Join(LastTeleop.Blockers, TEXT(" | ")) + TEXT("\n");
    if (T.Gate.Num() && !T.bArmed)
        Hud += TEXT("Backend gate: ") + FString::Join(T.Gate, TEXT(", ")) + TEXT("\n");
    Hud += TEXT("Grip: dead-man | L stick X/Y bed | R stick Z | R trigger jaws | L trigger precision | A E-STOP | hold X reset | hold L-stick home | hold B / Menu: home\n");
    Hud += TEXT("Keys: Space dead-man | WASD | Q/E Z | [ ] jaws | Ctrl precision | Esc/P E-STOP | hold T reset | hold G home | Backspace home");
    V.Hud = Hud;
    if (auto* Widget = Cast<UStationScreenWidget>(StationDisplay->UserWidget())) Widget->Present(V);

    if (NowS - LastPositionLogS > 1.0 && bFreshTelemetry)
    {
        LastPositionLogS = NowS;
        UE_LOG(LogAlterEgo, Verbose, TEXT("Station %s armed=%d machine=(%.2f, %.2f, %.2f) grip=%.2f"), *T.State, T.bArmed,
               T.Machine.X, T.Machine.Y, T.Machine.Z, T.GripperPosition);
        if (bSimInput)
            UE_LOG(LogAlterEgo, Log, TEXT("SIMTEST station state=%s homed=%s armed=%d lease=%d video=%d machine=(%.2f, %.2f, %.2f) grip=%.2f gate=[%s] blockers=[%s]"),
                *T.State, *T.HomedAxes, T.bArmed, StationClient->LeaseHeld(), bVideoFresh, T.Machine.X, T.Machine.Y, T.Machine.Z,
                T.GripperPosition, *FString::Join(T.Gate, TEXT(",")), *FString::Join(LastTeleop.Blockers, TEXT(",")));
    }
}

void ATelepresencePawn::StationEStop()
{
    StationClient->SendEStop(TEXT("operator E-STOP button"));
    Teleop.Reset();
}

void ATelepresencePawn::StationResetEStop()
{
    if (StationClient->Telemetry().bEStop) StationClient->SendResetEStop();
}

void ATelepresencePawn::StationHomeAxes()
{
    // Holding the button for 2 s is the operator's confirmation that the axes and
    // gripper path are clear. The backend never homes on its own.
    StationClient->SendHome();
    UE_LOG(LogAlterEgo, Log, TEXT("Station homing requested by operator"));
}

void ATelepresencePawn::TickAutomation(double NowS)
{
    // The first frames can stall for many seconds while shaders compile; start the
    // automation clock only once frames are flowing so screenshots show a rendered scene.
    if (++AutomationFrames < 30) StartS = NowS;
    const double Since = NowS - StartS;
    if (!bAutoSelected && !AutoSelect.IsEmpty() && Since > 2.0)
    {
        bAutoSelected = true;
        SelectBody(AutoSelect.Equals(TEXT("station"), ESearchCase::IgnoreCase) ? EAlterEgoBody::Station : EAlterEgoBody::Drone);
    }
    if (bSimInput && !bSimHomeSent && Session.Active() == EAlterEgoBody::Station && StationClient->LeaseHeld()
        && NowS - SelectedAtS > 3.0)
    {
        bSimHomeSent = true;
        StationHomeAxes();
    }
    if (!ScreenshotPath.IsEmpty() && !bScreenshotDone && Since > ScreenshotAt && ScreenshotAt > 0)
    {
        bScreenshotDone = true;
        FScreenshotRequest::RequestScreenshot(ScreenshotPath, false, false);
        UE_LOG(LogAlterEgo, Log, TEXT("Screenshot requested: %s"), *ScreenshotPath);
    }
    if (ExitAfter > 0 && Since > ExitAfter)
    {
        ExitAfter = 0;
        UE_LOG(LogAlterEgo, Log, TEXT("AEExitAfter reached; quitting"));
        GoHome();
        UKismetSystemLibrary::QuitGame(this, nullptr, EQuitPreference::Quit, false);
    }
}

// ---------------------------------------------------------------------------
// Original drone behaviour (unchanged)
// ---------------------------------------------------------------------------
void ATelepresencePawn::ReadSettings()
{
    FString Json;
    if (!FFileHelper::LoadFileToString(Json, *SettingsPath) || Json == LastSettings) return;
    TSharedPtr<FJsonObject> Object;
    auto Reader = TJsonReaderFactory<>::Create(Json);
    if (!FJsonSerializer::Deserialize(Reader, Object) || !Object.IsValid()) return;
    LastSettings = Json;
    FString Mode;
    if (Object->TryGetStringField(TEXT("mode"), Mode) && (Mode == TEXT("fpv") || Mode == TEXT("cockpit")))
        Display->bCockpit = Mode == TEXT("cockpit");
    Display->Layout(Camera);
}

void ATelepresencePawn::SwitchMode() { Display->ToggleMode(); Display->Layout(Camera); }
void ATelepresencePawn::Recenter()
{
    UHeadMountedDisplayFunctionLibrary::ResetOrientationAndPosition(0, EOrientPositionSelector::OrientationAndPosition);
    LayoutAll(true);
    // The camera component receives the reset tracking pose on a later frame.
    ReanchorCountdown = .1f;
    bDidInitialReanchor = false;
}
void ATelepresencePawn::ToggleHud() { Display->bHud = !Display->bHud; }
void ATelepresencePawn::Fullscreen()
{
    if (auto* PC = Cast<APlayerController>(GetController())) PC->ConsoleCommand(TEXT("ToggleFullscreen"));
}
void ATelepresencePawn::AdjustUp() { Display->Adjust(1); Display->Layout(Camera); }
void ATelepresencePawn::AdjustDown() { Display->Adjust(-1); Display->Layout(Camera); }
void ATelepresencePawn::CycleSetting() { Display->CycleSetting(); }
void ATelepresencePawn::ToggleCrosshair() { Display->bCrosshair = !Display->bCrosshair; }
void ATelepresencePawn::ToggleHorizon() { Display->bHorizon = !Display->bHorizon; }
void ATelepresencePawn::ExitImmersive()
{
    // Disable stereo immediately; capture and physical flight continue independently.
    UHeadMountedDisplayFunctionLibrary::EnableHMD(false);
    Display->bCockpit = true;
    Camera->SetRelativeRotation(FRotator::ZeroRotator);
    Display->Layout(Camera, true);
}
void ATelepresencePawn::Look(const FInputActionValue& Value)
{
    if (!UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled())
        Camera->AddRelativeRotation(FRotator(0, Value.Get<float>()*.1f, 0));
}
void ATelepresencePawn::EndPlay(const EEndPlayReason::Type Reason)
{
    Session.ReturnHome();   // releases the Station lease and stops motion
    if (StationClient) StationClient->Shutdown();
    if (Receiver) Receiver->Close();
    if (StationReceiver) StationReceiver->Close();
    Super::EndPlay(Reason);
}
