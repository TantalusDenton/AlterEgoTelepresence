#include "HomeScreenWidget.h"
#include "UIPrimitives.h"
#include "Blueprint/WidgetTree.h"
#include "Components/Border.h"
#include "Components/Button.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/TextBlock.h"

TSharedRef<SWidget> UHomeScreenWidget::RebuildWidget()
{
    if (bBuilt) return Super::RebuildWidget();
    bBuilt = true;
    if (!WidgetTree) WidgetTree = NewObject<UWidgetTree>(this, TEXT("WidgetTree"));
    UCanvasPanel* Canvas = WidgetTree->ConstructWidget<UCanvasPanel>();
    WidgetTree->RootWidget = Canvas;
    AEUI::Box(WidgetTree, Canvas, FVector2D(0, 0), FVector2D(1280, 720), FLinearColor(0.02f, 0.025f, 0.035f, 0.92f));
    AEUI::Text(WidgetTree, Canvas, FVector2D(0, 22), FVector2D(1280, 60), TEXT("ALTEREGO"), 40, FLinearColor::White, true);
    AEUI::Text(WidgetTree, Canvas, FVector2D(0, 72), FVector2D(1280, 36), TEXT("Choose a body"), 20,
               FLinearColor(0.7f, 0.75f, 0.8f), true);
    DroneCard = BuildCard(Canvas, 70, true);
    StationCard = BuildCard(Canvas, 670, false);
    DroneCard.Button->OnClicked.AddDynamic(this, &UHomeScreenWidget::HandleDrone);
    StationCard.Button->OnClicked.AddDynamic(this, &UHomeScreenWidget::HandleStation);
    Footer = AEUI::Text(WidgetTree, Canvas, FVector2D(40, 676), FVector2D(1200, 40), TEXT(""), 15,
                        FLinearColor(0.65f, 0.7f, 0.75f), true);
    return Super::RebuildWidget();
}

UHomeScreenWidget::FCard UHomeScreenWidget::BuildCard(UCanvasPanel* Canvas, float X, bool bDrone)
{
    FCard C;
    const FVector2D Pos(X, 120), Size(540, 545);
    C.Frame = WidgetTree->ConstructWidget<UBorder>();
    C.Frame->SetBrushColor(FLinearColor(0.3f, 0.3f, 0.3f, 1));
    C.Frame->SetPadding(FMargin(0));
    auto* FrameSlot = Canvas->AddChildToCanvas(C.Frame);
    FrameSlot->SetPosition(Pos - FVector2D(5, 5));
    FrameSlot->SetSize(Size + FVector2D(10, 10));
    AEUI::Box(WidgetTree, Canvas, Pos, Size, FLinearColor(0.06f, 0.07f, 0.09f, 1));
    const FVector2D IconOrigin = Pos + FVector2D(Size.X / 2, 125);
    if (bDrone) DrawDroneIcon(Canvas, IconOrigin); else DrawStationIcon(Canvas, IconOrigin);
    C.Title = AEUI::Text(WidgetTree, Canvas, Pos + FVector2D(0, 240), FVector2D(Size.X, 48), TEXT(""), 34, FLinearColor::White, true);
    C.Subtitle = AEUI::Text(WidgetTree, Canvas, Pos + FVector2D(0, 288), FVector2D(Size.X, 30), TEXT(""), 17,
                            FLinearColor(0.7f, 0.72f, 0.75f), true);
    C.Description = AEUI::Text(WidgetTree, Canvas, Pos + FVector2D(0, 322), FVector2D(Size.X, 34), TEXT(""), 22,
                               FLinearColor(0.9f, 0.9f, 0.9f), true);
    C.Status = AEUI::Text(WidgetTree, Canvas, Pos + FVector2D(0, 370), FVector2D(Size.X, 34), TEXT(""), 21,
                          FLinearColor::White, true);
    C.Button = WidgetTree->ConstructWidget<UButton>();
    auto* ButtonSlot = Canvas->AddChildToCanvas(C.Button);
    ButtonSlot->SetPosition(Pos + FVector2D(90, 440));
    ButtonSlot->SetSize(FVector2D(Size.X - 180, 78));
    C.ButtonLabel = WidgetTree->ConstructWidget<UTextBlock>();
    AEUI::Style(C.ButtonLabel, 26, FLinearColor::White);
    C.ButtonLabel->SetJustification(ETextJustify::Center);
    C.Button->AddChild(C.ButtonLabel);
    return C;
}

void UHomeScreenWidget::DrawDroneIcon(UCanvasPanel* Canvas, FVector2D O)
{
    const FLinearColor Body(0.82f, 0.84f, 0.86f), Dark(0.25f, 0.27f, 0.3f), Rotor(0.6f, 0.75f, 0.95f, 0.55f);
    // Arms (diagonal), rotors (round), body, camera gimbal: a top-down Mini-class quadcopter.
    for (float Angle : {35.f, -35.f})
        AEUI::Box(WidgetTree, Canvas, O - FVector2D(115, 5), FVector2D(230, 10), Dark, Angle);
    const FVector2D Rotors[] = {{-95, -66}, {95, -66}, {-95, 66}, {95, 66}};
    for (const FVector2D& R : Rotors)
    {
        AEUI::Box(WidgetTree, Canvas, O + R - FVector2D(42, 42), FVector2D(84, 84), Rotor, 0, 42);
        AEUI::Box(WidgetTree, Canvas, O + R - FVector2D(8, 8), FVector2D(16, 16), Dark, 0, 8);
    }
    AEUI::Box(WidgetTree, Canvas, O - FVector2D(34, 52), FVector2D(68, 104), Body, 0, 18);
    AEUI::Box(WidgetTree, Canvas, O - FVector2D(14, 68), FVector2D(28, 22), Dark, 0, 6);
    AEUI::Text(WidgetTree, Canvas, O + FVector2D(-120, 96), FVector2D(240, 24), TEXT("MINI 4K - VIDEO ONLY"), 13,
               FLinearColor(0.55f, 0.7f, 1.f), true);
}

void UHomeScreenWidget::DrawStationIcon(UCanvasPanel* Canvas, FVector2D O)
{
    const FLinearColor Frame(0.18f, 0.2f, 0.22f), Alu(0.65f, 0.67f, 0.7f), Accent(1.f, 0.55f, 0.1f), Bed(0.3f, 0.32f, 0.36f);
    // Front view of an Ender-3: base, Y bed, two uprights, top bar, X gantry, carriage + claw.
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-120, 82), FVector2D(240, 14), Frame);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-100, 66), FVector2D(200, 12), Bed);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-112, -104), FVector2D(14, 190), Alu);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(98, -104), FVector2D(14, 190), Alu);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-112, -112), FVector2D(224, 12), Alu);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-104, -22), FVector2D(208, 10), Frame);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-22, -34), FVector2D(44, 34), Accent, 0, 4);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-4, 0), FVector2D(8, 18), Alu);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-16, 14), FVector2D(6, 30), Alu, 12);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(10, 14), FVector2D(6, 30), Alu, -12);
    AEUI::Box(WidgetTree, Canvas, O + FVector2D(-30, 50), FVector2D(24, 16), FLinearColor(0.2f, 0.6f, 0.3f), 0, 3);
    AEUI::Text(WidgetTree, Canvas, O + FVector2D(-150, 100), FVector2D(300, 24), TEXT("ENDER-3  X / Y BED / Z  +  GRIPPER"), 13,
               FLinearColor(1.f, 0.7f, 0.35f), true);
}

void UHomeScreenWidget::Fill(FCard& Card, const FBodyCardInfo& Info, bool bFocused)
{
    Card.Title->SetText(FText::FromString(Info.Title));
    Card.Subtitle->SetText(FText::FromString(Info.Subtitle));
    Card.Description->SetText(FText::FromString(Info.Description));
    Card.Status->SetText(FText::FromString(TEXT("Status: ") + Info.Status));
    Card.Status->SetColorAndOpacity(FSlateColor(Info.bOnline ? FLinearColor(0.35f, 1.f, 0.45f) : FLinearColor(1.f, 0.45f, 0.35f)));
    Card.ButtonLabel->SetText(FText::FromString(Info.ButtonText));
    Card.Frame->SetBrushColor(bFocused ? Info.Accent : Info.Accent * 0.35f);
    FButtonStyle Style = Card.Button->GetStyle();
    Style.Normal.TintColor = FSlateColor(Info.Accent * (bFocused ? 0.85f : 0.45f));
    Style.Hovered.TintColor = FSlateColor(Info.Accent);
    Style.Pressed.TintColor = FSlateColor(Info.Accent * 0.6f);
    Card.Button->SetStyle(Style);
}

void UHomeScreenWidget::Present(const FBodyCardInfo& Drone, const FBodyCardInfo& Station, int32 Focused, const FString& FooterText)
{
    if (!bBuilt || !DroneCard.Title) return;
    Fill(DroneCard, Drone, Focused == 0);
    Fill(StationCard, Station, Focused == 1);
    Footer->SetText(FText::FromString(FooterText));
}

void UHomeScreenWidget::HandleDrone() { if (OnSelect) OnSelect(EAlterEgoBody::Drone); }
void UHomeScreenWidget::HandleStation() { if (OnSelect) OnSelect(EAlterEgoBody::Station); }
