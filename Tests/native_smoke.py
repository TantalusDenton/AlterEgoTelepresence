"""Compile a real Win32 C++ consumer and exercise the shared ABI across processes."""
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from CaptureService.config import CaptureConfig
from CaptureService.service import SessionManager


def main():
    vswhere = Path('C:/Program Files (x86)/Microsoft Visual Studio/Installer/vswhere.exe')
    vs = subprocess.check_output([str(vswhere), '-latest', '-products', '*', '-requires',
        'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'], text=True).strip()
    if not vs:
        raise RuntimeError('MSVC x64 build tools are required for the native ABI smoke test')
    saved = ROOT/'Saved'
    saved.mkdir(exist_ok=True)
    exe = saved/'VideoReceiverProbe.exe'
    script = saved/'compile_native.cmd'
    script.write_text('@echo off\ncall "'+vs+'\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
        +'if errorlevel 1 exit /b %errorlevel%\n'
        +f'cl /nologo /std:c++17 /EHsc /W4 /I"{ROOT / "Shared"}" "{ROOT / "Tests/VideoReceiverProbe.cpp"}" /Fe:"{exe}" /Fo:"{saved / "VideoReceiverProbe.obj"}"\n'
        +'exit /b %errorlevel%\n', encoding='utf-8')
    result = subprocess.run(['cmd', '/d', '/c', str(script)], cwd=ROOT, check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, text=True)
    print(result.stdout, end='')
    if result.stderr:
        print(result.stderr, file=sys.stderr, end='')
    session = SessionManager(CaptureConfig(mapping='AED.NativeSmoke'))
    try:
        session.start()
        deadline = time.monotonic()+5
        while session.capture.snapshot()['frames'] < 1 and time.monotonic() < deadline:
            time.sleep(.02)
        result = subprocess.run([str(exe), 'AED.NativeSmoke'], check=True,
            creationflags=subprocess.CREATE_NO_WINDOW, capture_output=True, text=True)
        print(result.stdout, end='')
    finally:
        session.stop()


if __name__ == '__main__':
    main()
