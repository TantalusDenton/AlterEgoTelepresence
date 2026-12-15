#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "AlterEgoBodies.h"
#include "StationTeleop.h"
#include "StationProtocol.h"
#include "TelepresencePawn.generated.h"

class UCameraComponent;
class UMotionControllerComponent;
class UWidgetInteractionComponent;
class UInputMappingContext;
class UInputAction;
class UUnrealVideoReceiver;
class UVRDisplayManager;
class UStationClient;
struct FInputActionValue;

// One VR application, several physical bodies. Startup shows the AlterEgo home
// screen; the operator selects the DJI Drone (video-only, unchanged behaviour)
// or the Station (Ender-3 manipulator) and can return home at any time.
UCLASS()
class ALTEREGODRONE_API ATelepresencePawn : public APawn
{
    GENERATED_BODY()
public:
    ATelepresencePawn();
    virtual void BeginPlay() override;
    virtual void Tick(float DeltaSeconds) override;
    virtual void SetupPlayerInputComponent(UInputComponent* Input) override;
    virtual void EndPlay(const EEndPlayReason::Type Reason) override;
    EAlterEgoBody ActiveBody() const { return Session.Active(); }
private:
    UPROPERTY(VisibleAnywhere) TObjectPtr<USceneComponent> Origin;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UCameraComponent> Camera;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UMotionControllerComponent> LeftHand;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UMotionControllerComponent> RightHand;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UWidgetInteractionComponent> LaserPointer;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UWidgetInteractionComponent> MousePointer;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UVRDisplayManager> Display;          // DJI drone screen (original)
    UPROPERTY(VisibleAnywhere) TObjectPtr<UVRDisplayManager> StationDisplay;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UVRDisplayManager> HomeDisplay;
    UPROPERTY(Transient) TObjectPtr<UUnrealVideoReceiver> Receiver;            // DJI shared memory
    UPROPERTY(Transient) TObjectPtr<UUnrealVideoReceiver> StationReceiver;     // Station camera shared memory
    UPROPERTY(Transient) TObjectPtr<UStationClient> StationClient;
    UPROPERTY(Transient) TObjectPtr<UInputMappingContext> MappingContext;      // Drone context (original bindings)
    UPROPERTY(Transient) TObjectPtr<UInputMappingContext> HomeContext;
    UPROPERTY(Transient) TObjectPtr<UInputMappingContext> StationContext;
    UPROPERTY(Transient) TArray<TObjectPtr<UInputAction>> Actions;
    UPROPERTY(Transient) TMap<FName, TObjectPtr<UInputAction>> Named;

    // ---- input construction ----
    void MakeInput();
    void AddMapping(UInputAction* Action, const TCHAR* KeyName);
    void Map(UInputMappingContext* Context, UInputAction* Action, const TCHAR* KeyName, bool bNegate = false,
             float HoldSeconds = 0, float TapSeconds = 0);
    UInputAction* NewAction(FName Name, bool bAxis);
    UInputAction* A(FName Name) const;
    float AxisValue(FName Name) const;
    void ApplyContexts();

    // ---- body selection ----
    void SelectBody(EAlterEgoBody Body);
    void GoHome();
    void LayoutAll(bool bReanchor);

    // ---- drone (original behaviour) ----
    void TickDrone();
    void SwitchMode();
    void Recenter();
    void ToggleHud();
    void Fullscreen();
    void AdjustUp();
    void AdjustDown();
    void CycleSetting();
    void ToggleCrosshair();
    void ToggleHorizon();
    void ExitImmersive();
    void Look(const FInputActionValue& Value);
    void ReadSettings();

    // ---- home ----
    void TickHome();
    void HomeFocusLeft() { HomeFocus = 0; }
    void HomeFocusRight() { HomeFocus = 1; }
    void HomeConfirm() { SelectBody(HomeFocus == 0 ? EAlterEgoBody::Drone : EAlterEgoBody::Station); }
    void HomeDrone() { SelectBody(EAlterEgoBody::Drone); }
    void HomeStation() { SelectBody(EAlterEgoBody::Station); }
    void LaserPress();
    void LaserRelease();
    void MousePress();
    void MouseRelease();

    // ---- station ----
    void ConfigureStation();
    void TickStation(double NowS, float DeltaSeconds);
    void StationEStop();
    void StationResetEStop();
    void StationHomeAxes();
    void StationToggleHud() { bStationHud = !bStationHud; }
    bool IsTracking() const;
    bool IsFocused() const;

    // ---- automation hooks (desktop smoke tests) ----
    void TickAutomation(double NowS);

    float StaleMs = 1000, SettingsCountdown = 0, ReanchorCountdown = .5f;
    bool bTrackingWasAvailable = false, bDidInitialReanchor = false;
    FString SettingsPath, LastSettings;
    FAlterEgoSession Session;
    TUniquePtr<FDroneBody> DroneBody;
    TUniquePtr<FStationBody> StationBody;
    FStationTeleop Teleop;
    FTeleopCommand LastTeleop;
    int32 HomeFocus = 0;
    bool bStationHud = true;
    AEStation::FEndpoints StationEndpoints;
    float KeyboardGrip = 0;
    double StartS = 0, SelectedAtS = 0, LastPositionLogS = 0;
    FString AutoSelect, ScreenshotPath;
    float ScreenshotAt = 0, ExitAfter = 0;
    bool bScreenshotDone = false, bAutoSelected = false, bSimInput = false, bSimHomeSent = false;
    int32 AutomationFrames = 0;   // automation timers start after the first frames (shader warm-up)
};
