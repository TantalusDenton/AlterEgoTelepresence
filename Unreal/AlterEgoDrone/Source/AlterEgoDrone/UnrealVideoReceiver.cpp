#include "UnrealVideoReceiver.h"
#include "Engine/Texture2D.h"
#include "Windows/WindowsHWrapper.h"

namespace
{
uint64 NowQpc()
{
    LARGE_INTEGER Value;
    ::QueryPerformanceCounter(&Value);
    return static_cast<uint64>(Value.QuadPart);
}
}

bool UUnrealVideoReceiver::Poll()
{
    if (!View)
    {
        const FString Name = TEXT("Local\\") + MappingName;
        Mapping = ::OpenFileMappingW(FILE_MAP_READ, FALSE, *Name);
        Mutex = ::OpenMutexW(SYNCHRONIZE | MUTEX_MODIFY_STATE, FALSE, *(Name + TEXT(".Mutex")));
        if (!Mapping || !Mutex) { Close(); return false; }
        View = ::MapViewOfFile(Mapping, FILE_MAP_READ, 0, 0, 0);
        if (!View) { Close(); return false; }
        MEMORY_BASIC_INFORMATION Info{};
        if (!::VirtualQuery(View, &Info, sizeof(Info))) { Close(); return false; }
        ViewSize = Info.RegionSize;
    }
    const DWORD LockResult = ::WaitForSingleObject(Mutex, 0);
    if (LockResult != WAIT_OBJECT_0 && LockResult != WAIT_ABANDONED) return false;
    AED::VideoHeader Next{};
    if (ViewSize >= sizeof(Next)) FMemory::Memcpy(&Next, View, sizeof(Next));
    if (!AED::IsValid(Next) || Next.PayloadBytes > ViewSize - sizeof(Next))
    {
        ::ReleaseMutex(Mutex);
        bHaveFrame = false;
        Header = {};
        return false;
    }
    if ((Next.Sequence == LastSequence && Next.CaptureQpc == LastCapture) || UploadPending->load())
    {
        // Connection can disappear with an unchanged sequence. Keep the age of
        // the submitted texture, so a stalled GPU cannot make an old image fresh.
        Header.Flags = Next.Flags;
        Header.CaptureFps = Next.CaptureFps;
        ::ReleaseMutex(Mutex);
        return false;
    }
    uint8* Pixels = static_cast<uint8*>(FMemory::Malloc(Next.PayloadBytes));
    FMemory::Memcpy(Pixels, static_cast<const uint8*>(View) + sizeof(Next), Next.PayloadBytes);
    ::ReleaseMutex(Mutex);
    if (!Texture || Texture->GetSizeX() != static_cast<int32>(Next.Width) || Texture->GetSizeY() != static_cast<int32>(Next.Height))
    {
        Texture = UTexture2D::CreateTransient(Next.Width, Next.Height, PF_B8G8R8A8);
        if (!Texture) { FMemory::Free(Pixels); return false; }
        Texture->SRGB = true;
        Texture->NeverStream = true;
        Texture->UpdateResource();
    }
    auto* Region = new FUpdateTextureRegion2D(0, 0, 0, 0, Next.Width, Next.Height);
    UploadPending->store(true);
    const auto Pending = UploadPending;
    Texture->UpdateTextureRegions(0, 1, Region, Next.Stride, 4, Pixels,
        [Pending](uint8* Data, const FUpdateTextureRegion2D* Regions)
        {
            FMemory::Free(Data);
            delete Regions;
            Pending->store(false);
        });
    LastSequence = Next.Sequence;
    LastCapture = Next.CaptureQpc;
    Header = Next;
    bHaveFrame = true;
    return true;
}

double UUnrealVideoReceiver::FrameAgeMs() const
{
    if (!Header.QpcFrequency || !Header.CaptureQpc) return DBL_MAX;
    const uint64 Now = NowQpc();
    return Now >= Header.CaptureQpc ? (Now - Header.CaptureQpc) * 1000.0 / Header.QpcFrequency : DBL_MAX;
}

double UUnrealVideoReceiver::SessionSeconds() const
{
    return Header.QpcFrequency && Header.SessionStartQpc
        ? static_cast<double>(NowQpc() - Header.SessionStartQpc) / Header.QpcFrequency : 0.0;
}

bool UUnrealVideoReceiver::IsFresh(double LimitMs) const
{
    return bHaveFrame && (Header.Flags & AED::Connected) && FrameAgeMs() <= LimitMs;
}

void UUnrealVideoReceiver::Close()
{
    if (View) ::UnmapViewOfFile(View);
    if (Mapping) ::CloseHandle(Mapping);
    if (Mutex) ::CloseHandle(Mutex);
    View = Mapping = Mutex = nullptr;
    ViewSize = 0;
    Header = {};
    bHaveFrame = false;
    LastSequence = LastCapture = 0;
}

void UUnrealVideoReceiver::BeginDestroy()
{
    Close();
    Super::BeginDestroy();
}
