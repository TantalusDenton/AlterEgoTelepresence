#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include "VideoProtocol.h"
#include <iostream>
#include <string>
#include <vector>

int wmain(int argc, wchar_t** argv)
{
    if (argc != 2) return 1;
    std::wstring Name = L"Local\\" + std::wstring(argv[1]);
    HANDLE Map = OpenFileMappingW(FILE_MAP_READ, FALSE, Name.c_str());
    HANDLE Mutex = OpenMutexW(SYNCHRONIZE | MUTEX_MODIFY_STATE, FALSE, (Name+L".Mutex").c_str());
    if (!Map || !Mutex) { std::cerr << "Cannot open frame mapping\n"; return 2; }
    const void* View = MapViewOfFile(Map, FILE_MAP_READ, 0, 0, 0);
    if (!View) return 3;
    MEMORY_BASIC_INFORMATION Info{};
    VirtualQuery(View, &Info, sizeof(Info));
    bool Valid = false;
    uint64_t Last = 0;
    int Changes = 0;
    double MaxAge = 0;
    for (int Index=0; Index<120; ++Index)
    {
        DWORD Result = WaitForSingleObject(Mutex, 0);
        if (Result == WAIT_OBJECT_0 || Result == WAIT_ABANDONED)
        {
            AED::VideoHeader H{};
            memcpy(&H, View, sizeof(H));
            Valid = AED::IsValid(H) && H.PayloadBytes <= Info.RegionSize-sizeof(H)
                && (H.Flags & AED::Connected) && (H.Flags & AED::Simulated);
            if (Valid && H.Sequence != Last)
            {
                std::vector<uint8_t> Frame(H.PayloadBytes);
                memcpy(Frame.data(), static_cast<const uint8_t*>(View)+sizeof(H), H.PayloadBytes);
                if (Frame[3] != 255) Valid = false;
                LARGE_INTEGER Counter;
                QueryPerformanceCounter(&Counter);
                double Age = (Counter.QuadPart-H.CaptureQpc)*1000.0/H.QpcFrequency;
                if (Age < 0 || Age > 2000) Valid = false;
                if (Age > MaxAge) MaxAge = Age;
                Last = H.Sequence;
                ++Changes;
            }
            ReleaseMutex(Mutex);
        }
        if (!Valid && Index > 20) break;
        Sleep(10);
    }
    UnmapViewOfFile(View);
    CloseHandle(Mutex);
    CloseHandle(Map);
    std::cout << "native receiver: " << Changes << " distinct frames; maximum local CPU frame age " << MaxAge << " ms\n";
    return Valid && Changes >= 5 ? 0 : 4;
}
