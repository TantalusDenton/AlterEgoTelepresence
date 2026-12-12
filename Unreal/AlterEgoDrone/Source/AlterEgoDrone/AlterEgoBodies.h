#pragma once
#include "CoreMinimal.h"
#include "AlterEgoBody.h"
#include "VehicleAdapter.h"

class IStationLink;

// AlterEgo Drone: DJI Mini 4K screen video only. Flight stays on the physical RC-N1.
class FDroneBody final : public IAlterEgoBody
{
public:
    explicit FDroneBody(TFunction<bool()> InCameraFresh) : Adapter(MoveTemp(InCameraFresh)) {}
    EAlterEgoBody Id() const override { return EAlterEgoBody::Drone; }
    uint32 Capabilities() const override { return AlterEgoCaps::Video | AlterEgoCaps::Health; }
    FBodyCardInfo Card() const override
    {
        FBodyCardInfo C;
        C.Title = TEXT("AlterEgo Drone");
        C.Subtitle = TEXT("DJI Mini 4K");
        C.Description = TEXT("Aerial Telepresence");
        C.bOnline = Adapter.IsConnected() || ProbeCamera();
        C.Status = C.bOnline ? TEXT("Camera connected") : TEXT("Camera disconnected");
        C.ButtonText = TEXT("Enter Drone");
        C.Accent = FLinearColor(0.15f, 0.55f, 1.f);
        return C;
    }
    void Activate() override { Adapter.Connect(); bActive = true; }
    void Deactivate() override { Adapter.Disconnect(); bActive = false; }   // video capture keeps running
    bool IsActive() const override { return bActive; }
    TFunction<bool()> Probe;
private:
    bool ProbeCamera() const { return Probe && Probe(); }
    FDjiMini4KAdapter Adapter;
    bool bActive = false;
};

struct FStationCardState
{
    bool bConnected = false;
    FString State = TEXT("OFFLINE");
    bool bSimulation = false;
    bool bCameraLive = false;
};

// AlterEgo Station: converted Ender-3 with servo gripper, Ring/fallback camera.
class FStationBody final : public IAlterEgoBody
{
public:
    FStationBody(IStationLink* InLink, TFunction<FStationCardState()> InState)
        : Link(InLink), StateFn(MoveTemp(InState)) {}
    EAlterEgoBody Id() const override { return EAlterEgoBody::Station; }
    uint32 Capabilities() const override
    {
        const FStationCardState S = StateFn ? StateFn() : FStationCardState();
        return AlterEgoCaps::Video | AlterEgoCaps::Telemetry | AlterEgoCaps::MotionControl
            | AlterEgoCaps::Manipulator | AlterEgoCaps::Health | (S.bSimulation ? AlterEgoCaps::Simulation : 0);
    }
    FBodyCardInfo Card() const override;
    void Activate() override;
    void Deactivate() override;
    bool IsActive() const override { return bActive; }
    TFunction<void()> OnDeactivated;   // e.g. reset client-side teleop state
    int32 DeactivateCount = 0;
private:
    IStationLink* Link = nullptr;
    TFunction<FStationCardState()> StateFn;
    bool bActive = false;
};
