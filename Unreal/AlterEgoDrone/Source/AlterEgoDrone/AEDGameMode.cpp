#include "AEDGameMode.h"
#include "TelepresencePawn.h"
AAEDGameMode::AAEDGameMode()
{
    DefaultPawnClass = ATelepresencePawn::StaticClass();
}
