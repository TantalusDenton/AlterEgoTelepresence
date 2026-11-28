#pragma once
#include "CoreMinimal.h"
#include "UObject/Object.h"
#include "VideoProtocol.h"
#include <atomic>
#include "UnrealVideoReceiver.generated.h"

class UTexture2D;

UCLASS()
class ALTEREGODRONE_API UUnrealVideoReceiver : public UObject
{
    GENERATED_BODY()
public:
    bool Poll();
    void Close();
    virtual void BeginDestroy() override;
    bool IsFresh(double LimitMs) const;
    double FrameAgeMs() const;
    double SessionSeconds() const;
    FString MappingName = TEXT("AlterEgoDrone.Video.v1");
    AED::VideoHeader Header{};
    UPROPERTY(Transient) TObjectPtr<UTexture2D> Texture;
private:
    void* Mapping = nullptr;
    void* Mutex = nullptr;
    const void* View = nullptr;
    size_t ViewSize = 0;
    uint64 LastSequence = 0, LastCapture = 0;
    bool bHaveFrame = false;
    TSharedPtr<std::atomic<bool>, ESPMode::ThreadSafe> UploadPending = MakeShared<std::atomic<bool>, ESPMode::ThreadSafe>(false);
};
