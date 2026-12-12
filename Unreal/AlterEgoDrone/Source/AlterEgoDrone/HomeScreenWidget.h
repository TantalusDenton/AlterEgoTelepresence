#pragma once
#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "AlterEgoBody.h"
#include "HomeScreenWidget.generated.h"

class UBorder;
class UButton;
class UTextBlock;
class UCanvasPanel;

// AlterEgo VR home: two large body cards. Built entirely in C++ (no assets).
// Selection: Touch laser + trigger, thumbstick/arrow focus + A/Enter, mouse, keys 1/2.
UCLASS()
class ALTEREGODRONE_API UHomeScreenWidget : public UUserWidget
{
    GENERATED_BODY()
public:
    void Present(const FBodyCardInfo& Drone, const FBodyCardInfo& Station, int32 Focused, const FString& Footer);
    TFunction<void(EAlterEgoBody)> OnSelect;
protected:
    virtual TSharedRef<SWidget> RebuildWidget() override;
private:
    UFUNCTION() void HandleDrone();
    UFUNCTION() void HandleStation();
    struct FCard
    {
        UBorder* Frame = nullptr;
        UTextBlock* Title = nullptr;
        UTextBlock* Subtitle = nullptr;
        UTextBlock* Description = nullptr;
        UTextBlock* Status = nullptr;
        UTextBlock* ButtonLabel = nullptr;
        UButton* Button = nullptr;
    };
    FCard BuildCard(UCanvasPanel* Canvas, float X, bool bDrone);
    void DrawDroneIcon(UCanvasPanel* Canvas, FVector2D Origin);
    void DrawStationIcon(UCanvasPanel* Canvas, FVector2D Origin);
    void Fill(FCard& Card, const FBodyCardInfo& Info, bool bFocused);
    FCard DroneCard, StationCard;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Footer;
    UPROPERTY(Transient) TArray<TObjectPtr<UWidget>> Keep;
    bool bBuilt = false;
};
