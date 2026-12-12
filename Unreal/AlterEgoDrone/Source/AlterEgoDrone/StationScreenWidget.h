#pragma once
#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "StationScreenWidget.generated.h"

class UImage;
class UTextBlock;
class UTexture2D;
class UCanvasPanel;

struct FStationView
{
    UTexture2D* Texture = nullptr;
    bool bVideoFresh = false;
    FString CameraBanner;            // e.g. "RING DOORBELL (LIVE VIEW) - fixed, monoscopic"
    bool bSimulatedCamera = false;
    FString Critical;                // always visible, empty when none
    bool bArmed = false;
    FString ArmText;
    FString Hud;                     // toggleable detail panel
    bool bShowHud = true;
    // Workspace map (machine mm and limits). Shown when telemetry is valid.
    bool bHaveWorkspace = false;
    FVector Machine = FVector::ZeroVector, LimitMin = FVector::ZeroVector, LimitMax = FVector(220, 220, 200);
    float GripperClosed = 0;          // 0 open .. 1 closed, < 0 unknown
    float Brightness = 1;
};

// Station-mode presentation: camera video, critical warnings, armed indicator,
// telemetry HUD and a top/side map of the Ender-3 workspace. No DJI telemetry.
UCLASS()
class ALTEREGODRONE_API UStationScreenWidget : public UUserWidget
{
    GENERATED_BODY()
public:
    void Present(const FStationView& View);
protected:
    virtual TSharedRef<SWidget> RebuildWidget() override;
private:
    UPROPERTY(Transient) TObjectPtr<UImage> Video;
    UPROPERTY(Transient) TObjectPtr<UTexture2D> CurrentTexture;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Banner;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Critical;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Armed;
    UPROPERTY(Transient) TObjectPtr<UImage> ArmedLamp;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Hud;
    UPROPERTY(Transient) TObjectPtr<UImage> HudBack;
    UPROPERTY(Transient) TObjectPtr<UImage> MapBack;
    UPROPERTY(Transient) TObjectPtr<UImage> MapBed;
    UPROPERTY(Transient) TObjectPtr<UImage> MapDot;
    UPROPERTY(Transient) TObjectPtr<UImage> SideBack;
    UPROPERTY(Transient) TObjectPtr<UImage> SideDot;
    UPROPERTY(Transient) TObjectPtr<UImage> JawLeft;
    UPROPERTY(Transient) TObjectPtr<UImage> JawRight;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> MapLabel;
};
