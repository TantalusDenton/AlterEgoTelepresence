using UnrealBuildTool;
public class AlterEgoDroneTarget : TargetRules
{
    public AlterEgoDroneTarget(TargetInfo Target) : base(Target)
    {
        Type = TargetType.Game;
        DefaultBuildSettings = BuildSettingsVersion.V5;
        ExtraModuleNames.Add("AlterEgoDrone");
    }
}
