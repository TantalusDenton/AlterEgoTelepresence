#include "VRDisplayManager.h"
#include "Camera/CameraComponent.h"
#include "Components/WidgetComponent.h"
#include "VideoScreenWidget.h"

void UVRDisplayManager::Initialize(USceneComponent* Origin, TSubclassOf<UUserWidget> WidgetClass, FName ScreenName,
                                   bool bInteractive)
{
    Screen = NewObject<UWidgetComponent>(GetOwner(), ScreenName);
    Screen->SetupAttachment(Origin);
    Screen->SetWidgetSpace(EWidgetSpace::World);
    Screen->SetWidgetClass(WidgetClass ? WidgetClass : TSubclassOf<UUserWidget>(UVideoScreenWidget::StaticClass()));
    Screen->SetDrawSize(FVector2D(1280, 720));
    Screen->SetTwoSided(true);
    bInteractiveScreen = bInteractive;
    if (bInteractive)
    {
        // Laser/mouse widget interaction traces the Visibility channel.
        Screen->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
        Screen->SetCollisionResponseToAllChannels(ECR_Ignore);
        Screen->SetCollisionResponseToChannel(ECC_Visibility, ECR_Block);
    }
    else
    {
        Screen->SetCollisionEnabled(ECollisionEnabled::NoCollision);
    }
    Screen->SetTickWhenOffscreen(true);
    Screen->SetManuallyRedraw(false);
    Screen->RegisterComponent();
    Screen->InitWidget();
}

void UVRDisplayManager::Layout(UCameraComponent* Camera, bool bReanchor)
{
    if (!Screen || !Camera) return;
    if (bReanchor)
    {
        // Anchor to yaw only. Roll/pitch do not tilt the fixed-horizon display.
        Anchor = Camera->GetComponentLocation();
        AnchorYaw = Camera->GetComponentRotation().Yaw;
    }
    const float ActualFov = bFlat ? 70.f : (bCockpit ? FMath::Min(FieldOfView, 65.f) : FieldOfView);
    const float PhysicalWidth = 2 * Distance * FMath::Tan(FMath::DegreesToRadians(ActualFov/2)) * Scale;
    Screen->SetWorldLocation(Anchor + FRotator(0, AnchorYaw, 0).Vector() * Distance);
    Screen->SetWorldRotation(FRotator(0, AnchorYaw+180, 0));
    Screen->SetWorldScale3D(FVector(PhysicalWidth/1280));
    Screen->SetGeometryMode(bFlat || Curvature < 1 ? EWidgetGeometryMode::Plane : EWidgetGeometryMode::Cylinder);
    Screen->SetCylinderArcAngle(FMath::Clamp(Curvature, 1.f, 150.f));
}

UVideoScreenWidget* UVRDisplayManager::Widget() const
{
    return Screen ? Cast<UVideoScreenWidget>(Screen->GetUserWidgetObject()) : nullptr;
}

UUserWidget* UVRDisplayManager::UserWidget() const
{
    return Screen ? Screen->GetUserWidgetObject() : nullptr;
}

void UVRDisplayManager::SetVisible(bool bVisible)
{
    if (!Screen) return;
    Screen->SetVisibility(bVisible, true);
    Screen->SetHiddenInGame(!bVisible, true);
    Screen->SetCollisionEnabled(bVisible && bInteractiveScreen ? ECollisionEnabled::QueryOnly : ECollisionEnabled::NoCollision);
}

bool UVRDisplayManager::IsVisible() const
{
    return Screen && Screen->IsVisible();
}

void UVRDisplayManager::ToggleMode() { bCockpit = !bCockpit; }
void UVRDisplayManager::CycleSetting() { SelectedSetting = (SelectedSetting + 1) % 5; }
void UVRDisplayManager::Adjust(float Direction)
{
    switch (SelectedSetting)
    {
    case 0: Scale = FMath::Clamp(Scale+Direction*.05f, .3f, 2.f); break;
    case 1: Distance = FMath::Clamp(Distance+Direction*10, 80.f, 800.f); break;
    case 2: FieldOfView = FMath::Clamp(FieldOfView+Direction*5, 40.f, 130.f); break;
    case 3: Curvature = FMath::Clamp(Curvature+Direction*5, 0.f, 150.f); break;
    case 4: Brightness = FMath::Clamp(Brightness+Direction*.05f, .1f, 1.5f); break;
    }
}
FString UVRDisplayManager::SettingText() const
{
    static const TCHAR* Names[] = {TEXT("Scale"), TEXT("Distance"), TEXT("FOV"), TEXT("Curvature"), TEXT("Brightness")};
    const float Values[] = {Scale, Distance, FieldOfView, Curvature, Brightness};
    return FString::Printf(TEXT("Selected: %s %.2f | X/Tab next, stick up/down or +/- adjust"), Names[SelectedSetting], Values[SelectedSetting]);
}
