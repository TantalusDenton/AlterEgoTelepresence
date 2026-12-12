using UnrealBuildTool;
public class AlterEgoDroneTarget : TargetRules
{
    public AlterEgoDroneTarget(TargetInfo Target) : base(Target)
    {
        Type = TargetType.Game;
        DefaultBuildSettings = BuildSettingsVersion.V7;
        IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_8;
        ExtraModuleNames.Add("AlterEgoDrone");
    }
}
