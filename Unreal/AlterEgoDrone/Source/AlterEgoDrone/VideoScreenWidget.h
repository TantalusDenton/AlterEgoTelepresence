#pragma once
#include "CoreMinimal.h"
#include "Blueprint/UserWidget.h"
#include "VideoScreenWidget.generated.h"

class UImage;
class UTextBlock;
class UTexture2D;

UCLASS()
class ALTEREGODRONE_API UVideoScreenWidget : public UUserWidget
{
    GENERATED_BODY()
public:
    void Present(UTexture2D* Texture, bool bFresh, const FString& Info, bool bShowHud,
                 bool bSimulated, bool bCrosshair, bool bHorizon, float Brightness);
protected:
    virtual TSharedRef<SWidget> RebuildWidget() override;
private:
    UPROPERTY(Transient) TObjectPtr<UImage> Video;
    UPROPERTY(Transient) TObjectPtr<UImage> CrossH;
    UPROPERTY(Transient) TObjectPtr<UImage> CrossV;
    UPROPERTY(Transient) TObjectPtr<UImage> Horizon;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Status;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Warning;
    UPROPERTY(Transient) TObjectPtr<UTextBlock> Simulation;
    UPROPERTY(Transient) TObjectPtr<UTexture2D> CurrentTexture;
};
