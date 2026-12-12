#include "StationProtocol.h"
#include "Dom/JsonObject.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Policies/CondensedJsonPrintPolicy.h"

namespace AEStation
{
namespace
{
FVector ReadVec(const TSharedPtr<FJsonObject>& Obj, const TCHAR* Field)
{
    const TArray<TSharedPtr<FJsonValue>>* Arr = nullptr;
    if (Obj.IsValid() && Obj->TryGetArrayField(Field, Arr) && Arr->Num() >= 3)
        return FVector((*Arr)[0]->AsNumber(), (*Arr)[1]->AsNumber(), (*Arr)[2]->AsNumber());
    return FVector::ZeroVector;
}

const TSharedPtr<FJsonObject> Obj(const TSharedPtr<FJsonObject>& Root, const TCHAR* Field)
{
    const TSharedPtr<FJsonObject>* Out = nullptr;
    return Root->TryGetObjectField(Field, Out) ? *Out : TSharedPtr<FJsonObject>();
}

bool Bool(const TSharedPtr<FJsonObject>& O, const TCHAR* F, bool Default = false)
{
    bool V = Default;
    if (O.IsValid()) O->TryGetBoolField(F, V);
    return V;
}

FString Str(const TSharedPtr<FJsonObject>& O, const TCHAR* F)
{
    FString V;
    if (O.IsValid()) O->TryGetStringField(F, V);
    return V;
}

double Num(const TSharedPtr<FJsonObject>& O, const TCHAR* F, double Default = 0)
{
    double V = Default;
    if (O.IsValid()) O->TryGetNumberField(F, V);
    return V;
}
}

bool ParseTelemetry(const FString& Json, FTelemetry& Out)
{
    TSharedPtr<FJsonObject> Root;
    auto Reader = TJsonReaderFactory<>::Create(Json);
    if (!FJsonSerializer::Deserialize(Reader, Root) || !Root.IsValid()) return false;
    if (Str(Root, TEXT("type")) != TEXT("station.telemetry")) return false;
    if (static_cast<int32>(Num(Root, TEXT("v"))) != ProtocolVersion) return false;
    FTelemetry T;
    T.bValid = true;
    T.ServerTMs = static_cast<int64>(Num(Root, TEXT("t_ms")));
    T.Seq = static_cast<int64>(Num(Root, TEXT("seq")));
    T.State = Str(Root, TEXT("state"));
    T.bArmed = Bool(Root, TEXT("armed"));
    T.bSimulation = Bool(Root, TEXT("simulation"));
    T.bCalibrated = Bool(Root, TEXT("calibrated"));
    T.HomedAxes = Str(Root, TEXT("homed_axes"));
    T.HomingError = Str(Root, TEXT("homing_error"));
    const TArray<TSharedPtr<FJsonValue>>* Gate = nullptr;
    if (Root->TryGetArrayField(TEXT("gate"), Gate))
        for (const auto& G : *Gate) T.Gate.Add(G->AsString());
    const auto Pos = Obj(Root, TEXT("position"));
    T.Machine = ReadVec(Pos, TEXT("machine"));
    T.TipBed = ReadVec(Pos, TEXT("tip_bed"));
    T.BedWorldY = Num(Pos, TEXT("bed_world_y"));
    T.bMoving = Bool(Pos, TEXT("moving"));
    if (const auto Lim = Obj(Root, TEXT("limits")))
    {
        const TArray<TSharedPtr<FJsonValue>>* A = nullptr;
        const TCHAR* Axes[] = {TEXT("x"), TEXT("y"), TEXT("z")};
        for (int32 i = 0; i < 3; ++i)
            if (Lim->TryGetArrayField(Axes[i], A) && A->Num() == 2)
            {
                T.LimitMin[i] = (*A)[0]->AsNumber();
                T.LimitMax[i] = (*A)[1]->AsNumber();
            }
    }
    if (const auto Grip = Obj(Root, TEXT("gripper")))
    {
        T.bGripperConnected = Bool(Grip, TEXT("connected"));
        T.bGripperAttached = Bool(Grip, TEXT("attached"));
        T.GripperPosition = Num(Grip, TEXT("position"));
        double Pct = -1;
        T.OpeningPct = Grip->TryGetNumberField(TEXT("opening_pct"), Pct) ? Pct : -1;
        T.GripperFault = Str(Grip, TEXT("fault"));
    }
    if (const auto Force = Obj(Root, TEXT("force")))
    {
        double N = 0;
        if (Force->TryGetNumberField(TEXT("value_n"), N)) T.ForceN = N;
        T.bForceSaturated = Bool(Force, TEXT("saturated"));
        T.bForceHealthy = Bool(Force, TEXT("healthy"));
        T.bForceCalibrated = Bool(Force, TEXT("calibrated"));
        T.ForceLimitN = Num(Force, TEXT("limit_n"));
        T.RatedN = Num(Force, TEXT("rated_n"));
    }
    if (const auto Cam = Obj(Root, TEXT("camera")))
    {
        T.CameraKind = Str(Cam, TEXT("kind"));
        T.CameraState = Str(Cam, TEXT("state"));
        T.CameraLabel = Str(Cam, TEXT("label"));
        T.CameraMessage = Str(Cam, TEXT("message"));
        T.bCameraLive = Bool(Cam, TEXT("live"));
        T.bCameraSimulated = Bool(Cam, TEXT("simulated"));
    }
    if (const auto Health = Obj(Root, TEXT("health")))
        for (const auto& Pair : Health->Values)
        {
            const TSharedPtr<FJsonObject>* Item = nullptr;
            if (Pair.Value->TryGetObject(Item))
            {
                FHealthItem H;
                H.bOk = Bool(*Item, TEXT("ok"));
                H.State = Str(*Item, TEXT("state"));
                T.Health.Add(FString(Pair.Key), H);
            }
        }
    if (const auto Lease = Obj(Root, TEXT("lease")))
    {
        T.bLeaseHeld = Bool(Lease, TEXT("held"));
        T.bLeaseMine = Bool(Lease, TEXT("mine"));
        T.LeaseId = Str(Lease, TEXT("lease_id"));
    }
    if (const auto EStop = Obj(Root, TEXT("estop")))
    {
        T.bEStop = Bool(EStop, TEXT("latched"));
        T.EStopReason = Str(EStop, TEXT("reason"));
    }
    Out = MoveTemp(T);
    return true;
}

FString FMessageBuilder::Make(const FString& Type, const TFunctionRef<void(TSharedRef<FJsonObject>)>& Fill)
{
    TSharedRef<FJsonObject> O = MakeShared<FJsonObject>();
    O->SetNumberField(TEXT("v"), ProtocolVersion);
    O->SetStringField(TEXT("type"), Type);
    O->SetStringField(TEXT("id"), FString::Printf(TEXT("ue-%lld"), ++IdCounter));
    O->SetNumberField(TEXT("seq"), static_cast<double>(++Seq));
    O->SetNumberField(TEXT("t_ms"), FPlatformTime::Seconds() * 1000.0);
    Fill(O);
    FString Out;
    auto Writer = TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Out);
    FJsonSerializer::Serialize(O, Writer);
    return Out;
}

FString FMessageBuilder::Make(const FString& Type)
{
    return Make(Type, [](TSharedRef<FJsonObject>) {});
}
}
