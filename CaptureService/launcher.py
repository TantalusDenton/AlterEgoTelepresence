import json
import os
from pathlib import Path
import subprocess
from .config import ROOT


class UnrealLauncher:
    def __init__(self):
        self.process = None

    @staticmethod
    def engine_root():
        choices = [os.environ.get("UE_ROOT", "")]
        file = ROOT / "Saved" / "engine.json"
        if file.is_file():
            choices.append(json.loads(file.read_text(encoding="utf-8-sig")).get("root", ""))
        for base in (Path("C:/Program Files/Epic Games"), Path("D:/Epic Games")):
            if base.is_dir():
                choices.extend(str(p) for p in sorted(base.glob("UE_5.*"), reverse=True))
        return next((Path(p) for p in choices if p and (Path(p)/"Engine/Binaries/Win64/UnrealEditor.exe").is_file()), None)

    def start(self, config, vr=True):
        if self.process and self.process.poll() is None:
            return
        project = ROOT / "Unreal/AlterEgoDrone/AlterEgoDrone.uproject"
        packaged = ROOT / "Artifacts/Windows/AlterEgoDrone/Binaries/Win64/AlterEgoDrone.exe"
        options = ["-vr" if vr else "-nohmd", f"-AEDMapping={config.mapping}", f"-AEDStaleMs={config.stale_ms}",
                   f"-AEDSettings={ROOT / 'Saved/display.json'}", "-windowed", "-ResX=1280", "-ResY=720"]
        if packaged.is_file():
            args = [str(packaged), *options]
        else:
            engine = self.engine_root()
            if not engine:
                raise RuntimeError("Unreal Engine is missing. Install UE5, run Scripts/build.ps1, or set UE_ROOT. Desktop preview works now.")
            binaries = project.parent / "Binaries/Win64/UnrealEditor-AlterEgoDrone.dll"
            if not binaries.is_file():
                raise RuntimeError("Build the Unreal project first: Scripts/build.ps1 -EngineRoot <UE folder>")
            args = [str(engine/"Engine/Binaries/Win64/UnrealEditor.exe"), str(project), "-game", *options]
        # Owned game process, never attach to or terminate an existing editor.
        self.process = subprocess.Popen(args, cwd=project.parent,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def stop(self):
        if self.process:
            if self.process.poll() is None:
                # WM_CLOSE gives the game an opportunity to clean up.
                import ctypes
                from ctypes import wintypes
                u = ctypes.WinDLL("user32")
                callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
                u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                @callback
                def close(hwnd, _):
                    pid = wintypes.DWORD()
                    u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    if pid.value == self.process.pid:
                        u.PostMessageW(hwnd, 0x10, 0, 0)
                    return True
                u.EnumWindows(close, 0)
                try:
                    self.process.wait(5)
                except subprocess.TimeoutExpired:
                    self.process.terminate()
                    self.process.wait(5)
            self.process = None
