#pragma once
#include "CoreMinimal.h"
#include "UObject/Object.h"
#include "StationProtocol.h"
#include "StationClient.generated.h"

class IWebSocket;

// The link a Station body needs. Implemented by UStationClient; faked in tests.
class IStationLink
{
public:
    virtual ~IStationLink() = default;
    virtual void SetWantLease(bool bWant) = 0;
    virtual void SendStop(const FString& Reason) = 0;
    virtual void ReleaseControl() = 0;
};

// WebSocket client for the AlterEgo Station backend (protocol v1).
// Reconnects with backoff. Never queues motion: velocity is sent only from the
// current tick and discarded if the socket is not open.
UCLASS()
class ALTEREGODRONE_API UStationClient : public UObject, public IStationLink
{
    GENERATED_BODY()
public:
    void Configure(const FString& InUrl, const FString& InToken, const FString& InOperator);
    bool IsConfigured() const { return !Url.IsEmpty(); }
    void Tick(double NowS);
    void Shutdown();

    bool IsConnected() const { return bOpen && bWelcomed; }
    bool HasFreshTelemetry(double NowS, double MaxAgeS = 0.5) const;
    double TelemetryAgeS(double NowS) const { return LastTelemetryS > 0 ? NowS - LastTelemetryS : 1e9; }
    const AEStation::FTelemetry& Telemetry() const { return Latest; }
    const FString& Status() const { return StatusText; }
    bool LeaseHeld() const { return IsConnected() && Latest.bLeaseMine && !LeaseId.IsEmpty(); }

    // IStationLink
    virtual void SetWantLease(bool bWant) override;
    virtual void SendStop(const FString& Reason) override;
    virtual void ReleaseControl() override;

    void SetClientState(double VideoAgeMs, bool bVideoFresh, bool bTracking, bool bFocused);
    void SendVelocity(const FVector& Intent, bool bDeadman, bool bPrecision);
    void SendGripper(float Closed);
    void SendEStop(const FString& Reason);
    void SendResetEStop();
    void SendHome();

private:
    void Open();
    void OnMessage(const FString& Text);
    bool Send(const FString& Text);
    void AddClientState(TSharedRef<class FJsonObject> O) const;

    TSharedPtr<IWebSocket> Socket;
    FString Url, Token, Operator, StatusText = TEXT("not configured"), LeaseId, SessionId;
    AEStation::FMessageBuilder Builder;
    AEStation::FTelemetry Latest;
    double LastTelemetryS = 0, NextConnectS = 0, LastHeartbeatS = 0, LastAcquireS = -1e9, BackoffS = 1;
    double VideoAgeMs = 1e9;
    bool bVideoFresh = false, bTracking = false, bFocused = false;
    bool bOpen = false, bWelcomed = false, bConnecting = false, bWantLease = false;
};
