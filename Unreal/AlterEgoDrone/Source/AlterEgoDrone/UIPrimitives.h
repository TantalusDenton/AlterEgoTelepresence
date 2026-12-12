#pragma once
#include "CoreMinimal.h"
#include "Blueprint/WidgetTree.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/Image.h"
#include "Components/TextBlock.h"

// Small helpers for asset-free UMG drawing on a 1280x720 reference canvas.
namespace AEUI
{
inline void Style(UTextBlock* Block, int32 Size, FLinearColor Color)
{
    FSlateFontInfo Font = Block->GetFont();
    Font.Size = Size;
    Block->SetFont(Font);
    Block->SetColorAndOpacity(FSlateColor(Color));
    Block->SetShadowColorAndOpacity(FLinearColor(0, 0, 0, 0.9f));
    Block->SetShadowOffset(FVector2D(2, 2));
}

inline UImage* Box(UWidgetTree* Tree, UCanvasPanel* Canvas, FVector2D Pos, FVector2D Size, FLinearColor Color,
                   float Angle = 0, float Radius = 0)
{
    UImage* Image = Tree->ConstructWidget<UImage>();
    FSlateBrush Brush;
    Brush.TintColor = FSlateColor(FLinearColor::White);
    if (Radius > 0)
    {
        Brush.DrawAs = ESlateBrushDrawType::RoundedBox;
        Brush.OutlineSettings = FSlateBrushOutlineSettings(FVector4(Radius, Radius, Radius, Radius));
        Brush.OutlineSettings.RoundingType = ESlateBrushRoundingType::FixedRadius;
    }
    Image->SetBrush(Brush);
    Image->SetColorAndOpacity(Color);
    UCanvasPanelSlot* Slot = Canvas->AddChildToCanvas(Image);
    Slot->SetPosition(Pos);
    Slot->SetSize(Size);
    if (Angle != 0) Image->SetRenderTransformAngle(Angle);
    Image->SetVisibility(ESlateVisibility::HitTestInvisible);
    return Image;
}

inline UTextBlock* Text(UWidgetTree* Tree, UCanvasPanel* Canvas, FVector2D Pos, FVector2D Size, const FString& Value,
                        int32 FontSize, FLinearColor Color, bool bCenter = false)
{
    UTextBlock* Block = Tree->ConstructWidget<UTextBlock>();
    Style(Block, FontSize, Color);
    Block->SetText(FText::FromString(Value));
    if (bCenter) Block->SetJustification(ETextJustify::Center);
    UCanvasPanelSlot* Slot = Canvas->AddChildToCanvas(Block);
    Slot->SetPosition(Pos);
    Slot->SetSize(Size);
    Block->SetVisibility(ESlateVisibility::HitTestInvisible);
    return Block;
}

inline void Place(UWidget* Widget, FVector2D Pos, FVector2D Size)
{
    if (UCanvasPanelSlot* Slot = Cast<UCanvasPanelSlot>(Widget->Slot))
    {
        Slot->SetPosition(Pos);
        Slot->SetSize(Size);
    }
}
}
