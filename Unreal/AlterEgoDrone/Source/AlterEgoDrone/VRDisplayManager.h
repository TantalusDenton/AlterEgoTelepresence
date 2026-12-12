#pragma once
#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "VRDisplayManager.generated.h"

class UWidgetComponent;
class UCameraComponent;
class UVideoScreenWidget;
class UUserWidget;

UCLASS()
class ALTEREGODRONE_API UVRDisplayManager : public UActorComponent
{
    GENERATED_BODY()
public:
    // Default widget class keeps the original DJI video screen.
    void Initialize(USceneComponent* Origin, TSubclassOf<UUserWidget> WidgetClass = nullptr,
                    FName ScreenName = TEXT("VirtualScreen"), bool bInteractive = false);
    void Layout(UCameraComponent* Camera, bool bReanchor = false);
    UVideoScreenWidget* Widget() const;
    UUserWidget* UserWidget() const;
    void SetVisible(bool bVisible);
    bool IsVisible() const;
    UWidgetComponent* ScreenComponent() const { return Screen; }
    bool bFlat = false;   // menus: flat plane, fixed size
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
    bool bInteractiveScreen = false;
};
