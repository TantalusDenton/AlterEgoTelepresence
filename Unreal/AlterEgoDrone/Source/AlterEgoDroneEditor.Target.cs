using UnrealBuildTool;
public class AlterEgoDroneEditorTarget : TargetRules
{
    public AlterEgoDroneEditorTarget(TargetInfo Target) : base(Target)
    {
        Type = TargetType.Editor;
        DefaultBuildSettings = BuildSettingsVersion.V7;
        IncludeOrderVersion = EngineIncludeOrderVersion.Unreal5_8;
        ExtraModuleNames.Add("AlterEgoDrone");
    }
}
