using UnrealBuildTool;
public class AlterEgoDroneEditorTarget : TargetRules
{
    public AlterEgoDroneEditorTarget(TargetInfo Target) : base(Target)
    {
        Type = TargetType.Editor;
        DefaultBuildSettings = BuildSettingsVersion.V5;
        ExtraModuleNames.Add("AlterEgoDrone");
    }
}
