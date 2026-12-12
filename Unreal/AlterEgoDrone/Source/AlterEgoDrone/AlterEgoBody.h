#pragma once
#include "CoreMinimal.h"

// Shared AlterEgo abstraction: a physical body the operator can inhabit.
// Each body advertises only the capabilities it actually has; the UI shows
// controls for advertised capabilities only.

enum class EAlterEgoBody : uint8 { None, Drone, Station };

namespace AlterEgoCaps
{
constexpr uint32 Video = 1 << 0;
constexpr uint32 Telemetry = 1 << 1;
constexpr uint32 MotionControl = 1 << 2;   // operator-driven motion of the body itself
constexpr uint32 Manipulator = 1 << 3;     // gripper / force feedback
constexpr uint32 Health = 1 << 4;
constexpr uint32 Simulation = 1 << 5;      // currently running in simulation/demo mode
}

struct FBodyCardInfo
{
    FString Title, Subtitle, Description, Status, ButtonText;
    FLinearColor Accent = FLinearColor::White;
    bool bOnline = false;
    bool bSimulated = false;
};

class IAlterEgoBody
{
public:
    virtual ~IAlterEgoBody() = default;
    virtual EAlterEgoBody Id() const = 0;
    virtual uint32 Capabilities() const = 0;
    virtual FBodyCardInfo Card() const = 0;
    // Activate when selected. Deactivate must stop pending motion and release
    // any motion-control lease before another body becomes active.
    virtual void Activate() = 0;
    virtual void Deactivate() = 0;
    virtual bool IsActive() const = 0;
    bool Has(uint32 Cap) const { return (Capabilities() & Cap) != 0; }
};

// Selects at most one active body. Switching always deactivates the previous
// body first, so the inactive body's lease is released and its motion stopped.
class FAlterEgoSession
{
public:
    void Register(IAlterEgoBody* Body) { if (Body) Bodies.Add(Body); }
    const TArray<IAlterEgoBody*>& All() const { return Bodies; }
    IAlterEgoBody* Find(EAlterEgoBody Id) const
    {
        for (IAlterEgoBody* B : Bodies) if (B->Id() == Id) return B;
        return nullptr;
    }
    EAlterEgoBody Active() const { return ActiveId; }
    bool Select(EAlterEgoBody Id)
    {
        IAlterEgoBody* Next = Find(Id);
        if (!Next) return false;
        if (ActiveId == Id) return true;
        ReturnHome();
        Next->Activate();
        ActiveId = Id;
        return true;
    }
    void ReturnHome()
    {
        if (IAlterEgoBody* Current = Find(ActiveId)) Current->Deactivate();
        ActiveId = EAlterEgoBody::None;
    }
private:
    TArray<IAlterEgoBody*> Bodies;
    EAlterEgoBody ActiveId = EAlterEgoBody::None;
};
