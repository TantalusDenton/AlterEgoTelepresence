using UnrealBuildTool;
using System.IO;
public class AlterEgoDrone : ModuleRules
{
    public AlterEgoDrone(ReadOnlyTargetRules Target) : base(Target)
    {
        PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
        PublicDependencyModuleNames.AddRange(new[] {
            "Core", "CoreUObject", "Engine", "InputCore", "EnhancedInput",
            "HeadMountedDisplay", "XRBase", "UMG", "Slate", "SlateCore", "RenderCore", "RHI", "Json"
        });
        PublicIncludePaths.Add(Path.GetFullPath(Path.Combine(ModuleDirectory, "../../../../Shared")));
    }
}
