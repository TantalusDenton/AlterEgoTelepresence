#include "TelepresencePawn.h"
#include "UnrealVideoReceiver.h"
#include "VRDisplayManager.h"
#include "VideoScreenWidget.h"
#include "Camera/CameraComponent.h"
#include "MotionControllerComponent.h"
#include "HeadMountedDisplayFunctionLibrary.h"
#include "InputAction.h"
#include "InputActionValue.h"
#include "InputMappingContext.h"
#include "EnhancedInputComponent.h"
#include "EnhancedInputSubsystems.h"
#include "Engine/LocalPlayer.h"
#include "GameFramework/PlayerController.h"
#include "Kismet/KismetSystemLibrary.h"
#include "Misc/CommandLine.h"
#include "Misc/Parse.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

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
    Display = CreateDefaultSubobject<UVRDisplayManager>(TEXT("VRDisplayManager"));
}

void ATelepresencePawn::BeginPlay()
{
    Super::BeginPlay();
    Receiver = NewObject<UUnrealVideoReceiver>(this);
    FParse::Value(FCommandLine::Get(), TEXT("AEDMapping="), Receiver->MappingName);
    FParse::Value(FCommandLine::Get(), TEXT("AEDStaleMs="), StaleMs);
    StaleMs = FMath::Clamp(StaleMs, 100.f, 10000.f);
    SettingsPath = FPaths::ConvertRelativePathToFull(FPaths::ProjectDir() / TEXT("../../Saved/display.json"));
    FParse::Value(FCommandLine::Get(), TEXT("AEDSettings="), SettingsPath);
    Display->Initialize(Origin);
    Display->Layout(Camera, true);
    if (auto* PC = Cast<APlayerController>(GetController()))
    {
        PC->SetInputMode(FInputModeGameOnly());
        PC->bShowMouseCursor = false;
    }
}

void ATelepresencePawn::MakeInput()
{
    if (MappingContext) return;
    MappingContext = NewObject<UInputMappingContext>(this);
    for (int32 Index=0; Index<12; ++Index)
    {
        auto* Action = NewObject<UInputAction>(this);
        Action->ValueType = Index == 11 ? EInputActionValueType::Axis1D : EInputActionValueType::Boolean;
        Actions.Add(Action);
    }
    AddMapping(Actions[0], TEXT("M")); AddMapping(Actions[0], TEXT("OculusTouch_Right_A_Click"));
    AddMapping(Actions[1], TEXT("R")); AddMapping(Actions[1], TEXT("OculusTouch_Right_B_Click"));
    AddMapping(Actions[2], TEXT("H")); AddMapping(Actions[2], TEXT("OculusTouch_Left_Y_Click"));
    AddMapping(Actions[3], TEXT("F11")); AddMapping(Actions[3], TEXT("OculusTouch_Left_Thumbstick_Click"));
    AddMapping(Actions[4], TEXT("Equals")); AddMapping(Actions[4], TEXT("Add")); AddMapping(Actions[4], TEXT("OculusTouch_Right_Thumbstick_Up"));
    AddMapping(Actions[5], TEXT("Hyphen")); AddMapping(Actions[5], TEXT("Subtract")); AddMapping(Actions[5], TEXT("OculusTouch_Right_Thumbstick_Down"));
    AddMapping(Actions[6], TEXT("Tab")); AddMapping(Actions[6], TEXT("OculusTouch_Left_X_Click"));
    AddMapping(Actions[7], TEXT("C")); AddMapping(Actions[8], TEXT("V"));
    AddMapping(Actions[9], TEXT("Escape")); AddMapping(Actions[9], TEXT("OculusTouch_Left_Menu_Click"));
    AddMapping(Actions[10], TEXT("Q")); AddMapping(Actions[10], TEXT("OculusTouch_Right_Thumbstick_Click"));
    AddMapping(Actions[11], TEXT("MouseX"));
}

void ATelepresencePawn::AddMapping(UInputAction* Action, const TCHAR* KeyName)
{
    const FKey Key(KeyName);
    if (Key.IsValid()) MappingContext->MapKey(Action, Key);
    else UE_LOG(LogTemp, Warning, TEXT("Input key unavailable in this engine/runtime: %s"), KeyName);
}

void ATelepresencePawn::SetupPlayerInputComponent(UInputComponent* Input)
{
    Super::SetupPlayerInputComponent(Input);
    MakeInput();
    auto* Enhanced = Cast<UEnhancedInputComponent>(Input);
    if (!Enhanced) return;
    Enhanced->BindAction(Actions[0], ETriggerEvent::Started, this, &ATelepresencePawn::SwitchMode);
    Enhanced->BindAction(Actions[1], ETriggerEvent::Started, this, &ATelepresencePawn::Recenter);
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
    if (auto* PC = Cast<APlayerController>(GetController()))
        if (auto* Local = PC->GetLocalPlayer())
            if (auto* Subsystem = Local->GetSubsystem<UEnhancedInputLocalPlayerSubsystem>())
                Subsystem->AddMappingContext(MappingContext, 0);
}

void ATelepresencePawn::Tick(float DeltaSeconds)
{
    Super::Tick(DeltaSeconds);
    if (!Receiver) return;
    Receiver->Poll();
    const bool bTracking = UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayEnabled()
        && UHeadMountedDisplayFunctionLibrary::IsHeadMountedDisplayConnected()
        && UHeadMountedDisplayFunctionLibrary::HasValidTrackingPosition();
    if (bTracking && !bTrackingWasAvailable) Recenter();
    bTrackingWasAvailable = bTracking;
    // HMD poses settle after BeginPlay. Initial anchor uses an actual camera pose.
    ReanchorCountdown -= DeltaSeconds;
    if (!bDidInitialReanchor && ReanchorCountdown <= 0)
    {
        Display->Layout(Camera, true);
        bDidInitialReanchor = true;
    }
    SettingsCountdown -= DeltaSeconds;
    if (SettingsCountdown <= 0) { ReadSettings(); SettingsCountdown = .5f; }
    const auto& H = Receiver->Header;
    const bool bSim = (H.Flags & AED::Simulated) != 0;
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
    Info += Display->SettingText() + TEXT("\nM/A mode | R/B recenter | H/Y HUD | C crosshair | V horizon | Esc/Menu exit VR");
    if (!bTracking) Info += TEXT("\nHeadset tracking unavailable - desktop session continues");
    if (auto* Widget = Display->Widget())
        Widget->Present(Receiver->Texture, Receiver->IsFresh(StaleMs), Info, Display->bHud, bSim,
            Display->bCrosshair, Display->bHorizon, Display->Brightness);
}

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
    Display->Layout(Camera, true);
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
    if (Receiver) Receiver->Close();
    Super::EndPlay(Reason);
}
