#pragma once
#include "CoreMinimal.h"

struct FVehicleTelemetry
{
    TOptional<double> BatteryPercent, Latitude, Longitude;
    TOptional<bool> Recording;
    bool bSimulated = false;
};

class IVehicleAdapter
{
public:
    virtual ~IVehicleAdapter() = default;
    virtual bool Connect() = 0;
    virtual void Disconnect() = 0;
    virtual bool IsConnected() const = 0;
    virtual FVehicleTelemetry GetTelemetry() const = 0;
    virtual bool SupportsFlightControl() const { return false; }
};

// Future vehicle plugins must explicitly implement this separate capability.
// No implementation or call site exists in the Mini 4K viewer.
class IFlightControlCapability
{
public:
    virtual ~IFlightControlCapability() = default;
    virtual bool IsAuthorizedForControl() const = 0;
    virtual bool RequestHold() = 0;
};

class FDjiMini4KAdapter final : public IVehicleAdapter
{
    TFunction<bool()> QueryScreenConnection;
    bool bActive = false;
public:
    explicit FDjiMini4KAdapter(TFunction<bool()> InQuery) : QueryScreenConnection(MoveTemp(InQuery)) {}
    bool Connect() override { bActive = true; return IsConnected(); }
    void Disconnect() override { bActive = false; }
    bool IsConnected() const override { return bActive && QueryScreenConnection && QueryScreenConnection(); }
    FVehicleTelemetry GetTelemetry() const override { return {}; }
};
