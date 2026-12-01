"""Build standalone OmniConvert desktop application into dist/OmniConvert/OmniConvert.exe."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "build" / "_app_entry.py"


def main() -> None:
    ENTRY.write_text(
        "import sys\nfrom omniconvert.main import main\nif __name__ == '__main__':\n    raise SystemExit(main())\n",
        encoding="utf-8",
    )

    dist_dir = ROOT / "dist"
    work_dir = ROOT / "build" / "pyinstaller_app"
    if (dist_dir / "OmniConvert").exists():
        shutil.rmtree(dist_dir / "OmniConvert", ignore_errors=True)
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--name", "OmniConvert",
        "--icon", str(ROOT / "assets" / "omniconvert.ico"),
        "--paths", str(ROOT / "src"),
        "--distpath", str(dist_dir),
        "--workpath", str(work_dir),
        "--specpath", str(ROOT / "build"),
        "--add-data", f"{ROOT / 'src' / 'omniconvert' / 'ui'};src/omniconvert/ui",
        "--add-data", f"{ROOT / 'assets' / 'omniconvert.ico'};assets",
        "--collect-all", "webview",
        "--collect-all", "pythonnet",
        "--collect-all", "clr_loader",
        "--collect-all", "imageio_ffmpeg",
        "--collect-all", "pillow_heif",
        "--collect-submodules", "omniconvert",
        "--exclude-module", "pytest",
        "--exclude-module", "tkinter",
        "--exclude-module", "matplotlib",
        "--exclude-module", "scipy",
        str(ENTRY),
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=str(ROOT))
    print(f"\nBuilt desktop app at: {dist_dir / 'OmniConvert' / 'OmniConvert.exe'}")


if __name__ == "__main__":
    main()
