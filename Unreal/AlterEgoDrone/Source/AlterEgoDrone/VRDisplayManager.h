#pragma once
#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "VRDisplayManager.generated.h"

class UWidgetComponent;
class UCameraComponent;
class UVideoScreenWidget;

UCLASS()
class ALTEREGODRONE_API UVRDisplayManager : public UActorComponent
{
    GENERATED_BODY()
public:
    void Initialize(USceneComponent* Origin);
    void Layout(UCameraComponent* Camera, bool bReanchor = false);
    UVideoScreenWidget* Widget() const;
    void ToggleMode();
    void Adjust(float Direction);
    void CycleSetting();
    FString SettingText() const;
    bool bCockpit = false, bHud = true, bCrosshair = true, bHorizon = false;
    float Distance = 220, FieldOfView = 100, Scale = 1, Curvature = 65, Brightness = 1;
private:
    UPROPERTY(Transient) TObjectPtr<UWidgetComponent> Screen;
    FVector Anchor = FVector::ZeroVector;
    float AnchorYaw = 0;
    int32 SelectedSetting = 0;
};
