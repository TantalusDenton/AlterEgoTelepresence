#include "StationScreenWidget.h"
#include "UIPrimitives.h"
#include "Blueprint/WidgetTree.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/Image.h"
#include "Components/TextBlock.h"
#include "Engine/Texture2D.h"

namespace
{
const FVector2D MapPos(990, 412), MapSize(200, 200);
const FVector2D SidePos(1206, 412), SideSize(34, 200);
}

TSharedRef<SWidget> UStationScreenWidget::RebuildWidget()
{
    if (Video) return Super::RebuildWidget();
    if (!WidgetTree) WidgetTree = NewObject<UWidgetTree>(this, TEXT("WidgetTree"));
    UCanvasPanel* Canvas = WidgetTree->ConstructWidget<UCanvasPanel>();
    WidgetTree->RootWidget = Canvas;
    AEUI::Box(WidgetTree, Canvas, FVector2D(0, 0), FVector2D(1280, 720), FLinearColor(0.01f, 0.01f, 0.012f, 1));
    Video = WidgetTree->ConstructWidget<UImage>();
    AEUI::Place(Video, FVector2D(0), FVector2D(1280, 720));
    Canvas->AddChildToCanvas(Video)->SetSize(FVector2D(1280, 720));
    Banner = AEUI::Text(WidgetTree, Canvas, FVector2D(20, 12), FVector2D(900, 40), TEXT(""), 22, FLinearColor(1.f, 0.85f, 0.3f));
    ArmedLamp = AEUI::Box(WidgetTree, Canvas, FVector2D(1040, 14), FVector2D(28, 28), FLinearColor::Gray, 0, 14);
    Armed = AEUI::Text(WidgetTree, Canvas, FVector2D(1076, 12), FVector2D(200, 40), TEXT("DISARMED"), 22, FLinearColor::White);
    HudBack = AEUI::Box(WidgetTree, Canvas, FVector2D(12, 404), FVector2D(950, 306), FLinearColor(0, 0, 0, 0.55f), 0, 8);
    Hud = AEUI::Text(WidgetTree, Canvas, FVector2D(24, 412), FVector2D(930, 292), TEXT(""), 14, FLinearColor::White);
    Hud->SetClipping(EWidgetClipping::ClipToBounds);   // never spill over the workspace map
    MapBack = AEUI::Box(WidgetTree, Canvas, MapPos, MapSize, FLinearColor(0, 0, 0, 0.6f), 0, 6);
    MapBed = AEUI::Box(WidgetTree, Canvas, MapPos, MapSize, FLinearColor(0.35f, 0.38f, 0.45f, 0.85f));
    MapDot = AEUI::Box(WidgetTree, Canvas, MapPos, FVector2D(14, 14), FLinearColor(1.f, 0.55f, 0.1f), 0, 7);
    SideBack = AEUI::Box(WidgetTree, Canvas, SidePos, SideSize, FLinearColor(0, 0, 0, 0.6f), 0, 6);
    SideDot = AEUI::Box(WidgetTree, Canvas, SidePos, FVector2D(34, 8), FLinearColor(1.f, 0.55f, 0.1f));
    JawLeft = AEUI::Box(WidgetTree, Canvas, FVector2D(1100, 640), FVector2D(8, 40), FLinearColor(0.8f, 0.8f, 0.85f));
    JawRight = AEUI::Box(WidgetTree, Canvas, FVector2D(1130, 640), FVector2D(8, 40), FLinearColor(0.8f, 0.8f, 0.85f));
    MapLabel = AEUI::Text(WidgetTree, Canvas, FVector2D(980, 616), FVector2D(110, 90),
                          TEXT("TOP: X / bed Y\nSIDE: Z\nJAWS"), 13, FLinearColor(0.75f, 0.8f, 0.85f));
    Critical = AEUI::Text(WidgetTree, Canvas, FVector2D(60, 210), FVector2D(1160, 200), TEXT(""), 40,
                          FLinearColor(1.f, 0.22f, 0.15f), true);
    return Super::RebuildWidget();
}

void UStationScreenWidget::Present(const FStationView& V)
{
    if (!Video) return;
    if (V.Texture != CurrentTexture)
    {
        CurrentTexture = V.Texture;
        Video->SetBrushFromTexture(V.Texture);
    }
    if (V.Texture)
    {
        // Preserve the source aspect ratio inside the 16:9 reference canvas.
        const float Ratio = static_cast<float>(V.Texture->GetSizeX()) / FMath::Max(1, V.Texture->GetSizeY());
        const float W = FMath::Min(1280.f, 720.f * Ratio), H = W / Ratio;
        AEUI::Place(Video, FVector2D((1280 - W) / 2, (720 - H) / 2), FVector2D(W, H));
    }
    Video->SetColorAndOpacity(FLinearColor(V.Brightness, V.Brightness, V.Brightness, 1));
    // Never show a frozen image as if it were live.
    Video->SetVisibility(V.bVideoFresh && V.Texture ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden);
    Banner->SetText(FText::FromString(V.CameraBanner));
    Banner->SetColorAndOpacity(FSlateColor(V.bSimulatedCamera ? FLinearColor::Yellow : FLinearColor(0.85f, 0.9f, 1.f)));
    Critical->SetText(FText::FromString(V.Critical));
    Critical->SetVisibility(V.Critical.IsEmpty() ? ESlateVisibility::Hidden : ESlateVisibility::HitTestInvisible);
    Armed->SetText(FText::FromString(V.ArmText));
    ArmedLamp->SetColorAndOpacity(V.bArmed ? FLinearColor(0.1f, 1.f, 0.25f) : FLinearColor(0.45f, 0.45f, 0.45f));
    const ESlateVisibility HudVis = V.bShowHud ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden;
    Hud->SetText(FText::FromString(V.Hud));
    Hud->SetVisibility(HudVis);
    HudBack->SetVisibility(HudVis);
    const ESlateVisibility MapVis = V.bShowHud && V.bHaveWorkspace ? ESlateVisibility::HitTestInvisible : ESlateVisibility::Hidden;
    for (UWidget* W : {(UWidget*)MapBack, (UWidget*)MapBed, (UWidget*)MapDot, (UWidget*)SideBack, (UWidget*)SideDot,
                       (UWidget*)JawLeft, (UWidget*)JawRight, (UWidget*)MapLabel})
        W->SetVisibility(MapVis);
    if (!V.bHaveWorkspace) return;

    // Top view in the printer-chassis frame: the carriage moves in X on a fixed
    // line; the bed (objects) slides in world Y opposite to machine Y.
    const FVector Range = (V.LimitMax - V.LimitMin).ComponentMax(FVector(1));
    const float SX = (MapSize.X - 20) / Range.X;
    const float SY = (MapSize.Y / 2 - 10) / Range.Y;
    const float CarriageX = MapPos.X + 10 + (V.Machine.X - V.LimitMin.X) * SX;
    const float LineY = MapPos.Y + MapSize.Y / 2;
    // Bed point b (bed Y) appears at LineY - (b - machineY) * SY ("deeper" = up).
    const float BedTop = LineY - (V.LimitMax.Y - V.Machine.Y) * SY;
    const float BedBottom = LineY - (V.LimitMin.Y - V.Machine.Y) * SY;
    AEUI::Place(MapBed, FVector2D(MapPos.X + 10, BedTop), FVector2D(MapSize.X - 20, BedBottom - BedTop));
    AEUI::Place(MapDot, FVector2D(CarriageX - 7, LineY - 7), FVector2D(14, 14));
    const float Zf = FMath::Clamp((V.Machine.Z - V.LimitMin.Z) / Range.Z, 0.f, 1.f);
    AEUI::Place(SideDot, FVector2D(SidePos.X, SidePos.Y + SideSize.Y - 8 - Zf * (SideSize.Y - 8)), FVector2D(34, 8));
    const float Open = V.GripperClosed < 0 ? 0.5f : 1.f - FMath::Clamp(V.GripperClosed, 0.f, 1.f);
    AEUI::Place(JawLeft, FVector2D(1112 - Open * 22, 640), FVector2D(8, 40));
    AEUI::Place(JawRight, FVector2D(1124 + Open * 22, 640), FVector2D(8, 40));
}
