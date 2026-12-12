#include "AlterEgoBodies.h"
#include "StationClient.h"

FBodyCardInfo FStationBody::Card() const
{
    const FStationCardState S = StateFn ? StateFn() : FStationCardState();
    FBodyCardInfo C;
    C.Title = TEXT("AlterEgo Station");
    C.Subtitle = TEXT("Converted Creality Ender-3");
    C.Description = TEXT("Stationary Robotic Telepresence");
    C.bOnline = S.bConnected;
    C.bSimulated = S.bSimulation;
    if (!S.bConnected) C.Status = TEXT("Offline");
    else if (S.State == TEXT("READY")) C.Status = TEXT("Ready");
    else if (S.State == TEXT("HOMING")) C.Status = TEXT("Homing");
    else if (S.State == TEXT("FAULT")) C.Status = TEXT("Fault");
    else if (S.State == TEXT("CAMERA_UNAVAILABLE")) C.Status = TEXT("Camera Unavailable");
    else if (S.State == TEXT("OFFLINE")) C.Status = TEXT("Offline (motion controller)");
    else C.Status = TEXT("Online - not homed");
    if (S.bSimulation) C.Status += TEXT("  [SIMULATION]");
    C.ButtonText = TEXT("Enter Station");
    C.Accent = FLinearColor(1.f, 0.55f, 0.1f);
    return C;
}

void FStationBody::Activate()
{
    bActive = true;
    if (Link) Link->SetWantLease(true);
}

void FStationBody::Deactivate()
{
    ++DeactivateCount;
    if (Link)
    {
        Link->SendStop(TEXT("operator left Station body"));
        Link->ReleaseControl();
    }
    bActive = false;
    if (OnDeactivated) OnDeactivated();
}
