#include "StationClient.h"
#include "IWebSocket.h"
#include "WebSocketsModule.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

DEFINE_LOG_CATEGORY_STATIC(LogAEStation, Log, All);

void UStationClient::Configure(const FString& InUrl, const FString& InToken, const FString& InOperator)
{
    Url = InUrl;
    Token = InToken;
    Operator = InOperator;
    StatusText = Url.IsEmpty() ? TEXT("not configured") : TEXT("connecting");
}

void UStationClient::Open()
{
    if (!FModuleManager::Get().IsModuleLoaded(TEXT("WebSockets")))
        FModuleManager::LoadModuleChecked<FWebSocketsModule>(TEXT("WebSockets"));
    TMap<FString, FString> Headers;
    if (!Token.IsEmpty()) Headers.Add(TEXT("Authorization"), TEXT("Bearer ") + Token);
    Socket = FWebSocketsModule::Get().CreateWebSocket(Url, TEXT(""), Headers);
    bConnecting = true;
    TWeakObjectPtr<UStationClient> Weak(this);
    Socket->OnConnected().AddLambda([Weak]()
    {
        UStationClient* Self = Weak.Get();
        if (!Self) return;
        Self->bOpen = true;
        Self->bConnecting = false;
        Self->BackoffS = 1;
        Self->Builder = AEStation::FMessageBuilder();   // new session: sequence restarts
        Self->Send(Self->Builder.Make(TEXT("station.connect"), [Self](TSharedRef<FJsonObject> O)
        {
            O->SetStringField(TEXT("operator"), Self->Operator);
            O->SetStringField(TEXT("client"), TEXT("unreal"));
        }));
        Self->StatusText = TEXT("authenticating");
    });
    Socket->OnConnectionError().AddLambda([Weak](const FString& Error)
    {
        if (UStationClient* Self = Weak.Get())
        {
            Self->bOpen = Self->bWelcomed = Self->bConnecting = false;
            Self->StatusText = TEXT("connection failed: ") + Error;
            UE_LOG(LogAEStation, Warning, TEXT("Station connection error: %s"), *Error);
        }
    });
    Socket->OnClosed().AddLambda([Weak](int32 Code, const FString& Reason, bool)
    {
        if (UStationClient* Self = Weak.Get())
        {
            Self->bOpen = Self->bWelcomed = Self->bConnecting = false;
            Self->LeaseId.Reset();
            Self->StatusText = FString::Printf(TEXT("disconnected (%d %s)"), Code, *Reason);
            UE_LOG(LogAEStation, Warning, TEXT("Station socket closed %d %s"), Code, *Reason);
        }
    });
    Socket->OnMessage().AddLambda([Weak](const FString& Text)
    {
        if (UStationClient* Self = Weak.Get()) Self->OnMessage(Text);
    });
    UE_LOG(LogAEStation, Log, TEXT("Connecting to Station backend %s"), *Url);
    Socket->Connect();
}

void UStationClient::OnMessage(const FString& Text)
{
    if (Text.Len() > 64 * 1024) return;
    if (Text.Contains(TEXT("\"station.telemetry\"")))
    {
        AEStation::FTelemetry T;
        if (AEStation::ParseTelemetry(Text, T))
        {
            Latest = MoveTemp(T);
            LastTelemetryS = FPlatformTime::Seconds();
            if (!Latest.bLeaseMine) LeaseId.Reset();
            else if (!Latest.LeaseId.IsEmpty()) LeaseId = Latest.LeaseId;
        }
        return;
    }
    TSharedPtr<FJsonObject> O;
    auto Reader = TJsonReaderFactory<>::Create(Text);
    if (!FJsonSerializer::Deserialize(Reader, O) || !O.IsValid()) return;
    FString Type, For, Error;
    O->TryGetStringField(TEXT("type"), Type);
    if (Type == TEXT("station.welcome"))
    {
        bWelcomed = true;
        O->TryGetStringField(TEXT("session_id"), SessionId);
        StatusText = TEXT("connected");
        UE_LOG(LogAEStation, Log, TEXT("Station session established"));
        LastAcquireS = -1e9;
    }
    else if (Type == TEXT("station.error"))
    {
        O->TryGetStringField(TEXT("error"), Error);
        StatusText = TEXT("rejected: ") + Error;
        UE_LOG(LogAEStation, Error, TEXT("Station backend rejected client: %s"), *Error);
    }
    else if (Type == TEXT("ack"))
    {
        bool bOk = false;
        O->TryGetBoolField(TEXT("ok"), bOk);
        O->TryGetStringField(TEXT("for"), For);
        if (For == TEXT("station.acquire_control") && bOk)
        {
            O->TryGetStringField(TEXT("lease_id"), LeaseId);
            UE_LOG(LogAEStation, Log, TEXT("Station control lease acquired"));
        }
        if (!bOk)
        {
            O->TryGetStringField(TEXT("error"), Error);
            StatusText = FString::Printf(TEXT("%s: %s"), *For, *Error);
            if (Error == TEXT("NO_LEASE") || Error == TEXT("STALE_LEASE")) LeaseId.Reset();
        }
    }
}

bool UStationClient::Send(const FString& Text)
{
    if (!Socket.IsValid() || !bOpen) return false;
    Socket->Send(Text);
    return true;
}

void UStationClient::AddClientState(TSharedRef<FJsonObject> O) const
{
    O->SetNumberField(TEXT("video_age_ms"), FMath::Min(VideoAgeMs, 1e7));
    O->SetBoolField(TEXT("video_fresh"), bVideoFresh);
    O->SetBoolField(TEXT("tracking"), bTracking);
    O->SetBoolField(TEXT("focused"), bFocused);
}

void UStationClient::Tick(double NowS)
{
    if (Url.IsEmpty()) return;
    if (!bOpen && !bConnecting && NowS >= NextConnectS)
    {
        NextConnectS = NowS + BackoffS;
        BackoffS = FMath::Min(BackoffS * 2, 10.0);
        Open();
    }
    if (!IsConnected()) return;
    if (NowS - LastHeartbeatS >= 0.1)
    {
        LastHeartbeatS = NowS;
        Send(Builder.Make(TEXT("station.heartbeat"), [this](TSharedRef<FJsonObject> O) { AddClientState(O); }));
    }
    if (bWantLease && LeaseId.IsEmpty() && NowS - LastAcquireS > 1.0)
    {
        LastAcquireS = NowS;
        Send(Builder.Make(TEXT("station.acquire_control")));
    }
}

bool UStationClient::HasFreshTelemetry(double NowS, double MaxAgeS) const
{
    return IsConnected() && Latest.bValid && TelemetryAgeS(NowS) <= MaxAgeS;
}

void UStationClient::SetWantLease(bool bWant)
{
    bWantLease = bWant;
    if (bWant) LastAcquireS = -1e9;
}

void UStationClient::SetClientState(double InVideoAgeMs, bool bInVideoFresh, bool bInTracking, bool bInFocused)
{
    VideoAgeMs = InVideoAgeMs;
    bVideoFresh = bInVideoFresh;
    bTracking = bInTracking;
    bFocused = bInFocused;
}

void UStationClient::SendStop(const FString& Reason)
{
    Send(Builder.Make(TEXT("station.stop"), [&Reason](TSharedRef<FJsonObject> O) { O->SetStringField(TEXT("reason"), Reason); }));
}

void UStationClient::ReleaseControl()
{
    bWantLease = false;
    if (!LeaseId.IsEmpty() || Latest.bLeaseMine)
    {
        Send(Builder.Make(TEXT("station.release_control")));
        UE_LOG(LogAEStation, Log, TEXT("Station control lease released"));
    }
    LeaseId.Reset();
}

void UStationClient::SendVelocity(const FVector& Intent, bool bDeadman, bool bPrecision)
{
    if (LeaseId.IsEmpty()) return;
    Send(Builder.Make(TEXT("station.set_velocity"), [&](TSharedRef<FJsonObject> O)
    {
        O->SetStringField(TEXT("lease_id"), LeaseId);
        O->SetNumberField(TEXT("vx"), Intent.X);
        O->SetNumberField(TEXT("vy"), Intent.Y);
        O->SetNumberField(TEXT("vz"), Intent.Z);
        O->SetBoolField(TEXT("deadman"), bDeadman);
        O->SetBoolField(TEXT("precision"), bPrecision);
        O->SetNumberField(TEXT("ttl_ms"), 200);
        AddClientState(O);
    }));
}

void UStationClient::SendGripper(float Closed)
{
    if (LeaseId.IsEmpty()) return;
    Send(Builder.Make(TEXT("station.gripper.set"), [&](TSharedRef<FJsonObject> O)
    {
        O->SetStringField(TEXT("lease_id"), LeaseId);
        O->SetNumberField(TEXT("closed"), FMath::Clamp(Closed, 0.f, 1.f));
        AddClientState(O);
    }));
}

void UStationClient::SendEStop(const FString& Reason)
{
    // Sent unconditionally (no lease needed); the backend latches until reset.
    Send(Builder.Make(TEXT("station.estop"), [&Reason](TSharedRef<FJsonObject> O) { O->SetStringField(TEXT("reason"), Reason); }));
    UE_LOG(LogAEStation, Warning, TEXT("EMERGENCY STOP requested: %s"), *Reason);
}

void UStationClient::SendResetEStop()
{
    Send(Builder.Make(TEXT("station.reset_estop"), [this](TSharedRef<FJsonObject> O)
    {
        O->SetStringField(TEXT("lease_id"), LeaseId);
        O->SetBoolField(TEXT("confirm"), true);
    }));
}

void UStationClient::SendHome()
{
    Send(Builder.Make(TEXT("station.home"), [this](TSharedRef<FJsonObject> O)
    {
        O->SetStringField(TEXT("lease_id"), LeaseId);
        O->SetBoolField(TEXT("confirm_clear"), true);
    }));
}

void UStationClient::Shutdown()
{
    if (Socket.IsValid())
    {
        if (bOpen)
        {
            SendStop(TEXT("client shutdown"));
            ReleaseControl();
            Socket->Close(1000, TEXT("client shutdown"));
        }
        Socket->OnConnected().Clear();
        Socket->OnConnectionError().Clear();
        Socket->OnClosed().Clear();
        Socket->OnMessage().Clear();
        Socket.Reset();
    }
    bOpen = bWelcomed = bConnecting = false;
}
