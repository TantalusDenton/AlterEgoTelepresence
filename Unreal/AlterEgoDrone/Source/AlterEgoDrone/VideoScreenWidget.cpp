#include "VideoScreenWidget.h"
#include "Blueprint/WidgetTree.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/Image.h"
#include "Components/TextBlock.h"
#include "Engine/Texture2D.h"

TSharedRef<SWidget> UVideoScreenWidget::RebuildWidget()
{
    if (Video) return Super::RebuildWidget();
    if (!WidgetTree) WidgetTree = NewObject<UWidgetTree>(this, TEXT("WidgetTree"));
    UCanvasPanel* Canvas = WidgetTree->ConstructWidget<UCanvasPanel>();
    WidgetTree->RootWidget = Canvas;
    Video = WidgetTree->ConstructWidget<UImage>();
    auto* VideoSlot = Canvas->AddChildToCanvas(Video);
    VideoSlot->SetAnchors(FAnchors(0, 0, 1, 1));
    VideoSlot->SetOffsets(FMargin(0));

    auto Text = [this, Canvas](FVector2D Position, FVector2D Size, int32 FontSize, FLinearColor Color)
    {
        auto* Block = WidgetTree->ConstructWidget<UTextBlock>();
        auto* Slot = Canvas->AddChildToCanvas(Block);
        Slot->SetPosition(Position);
        Slot->SetSize(Size);
        FSlateFontInfo Font = Block->GetFont();
        Font.Size = FontSize;
        Block->SetFont(Font);
        Block->SetColorAndOpacity(FSlateColor(Color));
        Block->SetShadowColorAndOpacity(FLinearColor::Black);
        Block->SetShadowOffset(FVector2D(2, 2));
        return Block;
    };
    Status = Text(FVector2D(24, 515), FVector2D(1232, 200), 23, FLinearColor::White);
    Warning = Text(FVector2D(70, 260), FVector2D(1140, 200), 34, FLinearColor(1, .25f, .15f));
    Warning->SetJustification(ETextJustify::Center);
    Simulation = Text(FVector2D(24, 16), FVector2D(1200, 60), 25, FLinearColor::Yellow);
    auto Line = [this, Canvas](FVector2D Position, FVector2D Size)
    {
        auto* Image = WidgetTree->ConstructWidget<UImage>();
        Image->SetColorAndOpacity(FLinearColor(0, 1, .3f, .6f));
        auto* Slot = Canvas->AddChildToCanvas(Image);
        Slot->SetPosition(Position);
        Slot->SetSize(Size);
        return Image;
    };
    CrossH = Line(FVector2D(625, 359), FVector2D(30, 2));
    CrossV = Line(FVector2D(639, 345), FVector2D(2, 30));
    Horizon = Line(FVector2D(300, 359), FVector2D(680, 2));
    Warning->SetText(FText::FromString(TEXT("WAITING FOR VIDEO\nAircraft may still be flying. Use the physical controller.")));
    return Super::RebuildWidget();
}

void UVideoScreenWidget::Present(UTexture2D* Texture, bool bFresh, const FString& Info, bool bShowHud,
    bool bSimulated, bool bCrosshair, bool bHorizon, float Brightness)
{
    if (!Video) return;
    if (Texture != CurrentTexture)
    {
        CurrentTexture = Texture;
        Video->SetBrushFromTexture(Texture);
    }
    // Whole widget uses a 16:9 reference canvas. Preserve any other source ratio
    // inside it, independently of the virtual cylinder's scale.
    if (Texture)
    {
        const float Ratio = static_cast<float>(Texture->GetSizeX()) / Texture->GetSizeY();
        const float W = FMath::Min(1280.f, 720.f * Ratio), H = W / Ratio;
        auto* CanvasSlot = Cast<UCanvasPanelSlot>(Video->Slot);
        CanvasSlot->SetAnchors(FAnchors(0));
        CanvasSlot->SetPosition(FVector2D((1280-W)/2, (720-H)/2));
        CanvasSlot->SetSize(FVector2D(W, H));
    }
    Video->SetColorAndOpacity(FLinearColor(Brightness, Brightness, Brightness, 1));
    Video->SetVisibility(bFresh ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden);
    Warning->SetVisibility(bFresh ? ESlateVisibility::Hidden : ESlateVisibility::HitTestInvisible);
    Warning->SetText(FText::FromString(TEXT("VIDEO STALE / DISCONNECTED\nAircraft may still be flying. Use the physical controller.")));
    Simulation->SetText(FText::FromString(bSimulated ? TEXT("SIMULATED VIDEO / NOT A DRONE VIEW") : TEXT("")));
    Status->SetText(FText::FromString(Info));
    Status->SetVisibility(bShowHud ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden);
    CrossH->SetVisibility(bCrosshair && bFresh ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden);
    CrossV->SetVisibility(bCrosshair && bFresh ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden);
    Horizon->SetVisibility(bHorizon && bFresh ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden);
}
