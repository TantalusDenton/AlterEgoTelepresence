#pragma once
#include "CoreMinimal.h"
#include "GameFramework/Pawn.h"
#include "TelepresencePawn.generated.h"

class UCameraComponent;
class UMotionControllerComponent;
class UInputMappingContext;
class UInputAction;
class UUnrealVideoReceiver;
class UVRDisplayManager;
struct FInputActionValue;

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
private:
    UPROPERTY(VisibleAnywhere) TObjectPtr<USceneComponent> Origin;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UCameraComponent> Camera;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UMotionControllerComponent> LeftHand;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UMotionControllerComponent> RightHand;
    UPROPERTY(VisibleAnywhere) TObjectPtr<UVRDisplayManager> Display;
    UPROPERTY(Transient) TObjectPtr<UUnrealVideoReceiver> Receiver;
    UPROPERTY(Transient) TObjectPtr<UInputMappingContext> MappingContext;
    UPROPERTY(Transient) TArray<TObjectPtr<UInputAction>> Actions;
    void MakeInput();
    void AddMapping(UInputAction* Action, const TCHAR* KeyName);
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
    float StaleMs = 1000, SettingsCountdown = 0, ReanchorCountdown = .5f;
    bool bTrackingWasAvailable = false, bDidInitialReanchor = false;
    FString SettingsPath, LastSettings;
};
