"""Package dist/OmniConvert into an LZMA zip payload and build dist/OmniConvert-Setup.exe."""
from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    app_dir = ROOT / "dist" / "OmniConvert"
    if not (app_dir / "OmniConvert.exe").exists():
        raise FileNotFoundError("Run build/build_app.py first so dist/OmniConvert/OmniConvert.exe exists.")

    payload_zip = ROOT / "build" / "OmniConvert_payload.zip"
    print(f"Creating compressed payload {payload_zip}...")
    with zipfile.ZipFile(payload_zip, "w", compression=zipfile.ZIP_LZMA) as zf:
        for root, _, files in os.walk(app_dir):
            for fn in files:
                fp = Path(root) / fn
                arcname = fp.relative_to(app_dir).as_posix()
                zf.write(fp, arcname=arcname)
    print(f"Payload size: {payload_zip.stat().st_size / (1024 * 1024):.1f} MB")

    work_dir = ROOT / "build" / "pyinstaller_setup"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--name", "OmniConvert-Setup",
        "--icon", str(ROOT / "assets" / "omniconvert.ico"),
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(work_dir),
        "--specpath", str(ROOT / "build"),
        "--add-data", f"{payload_zip};.",
        "--add-data", f"{ROOT / 'assets' / 'omniconvert.ico'};assets",
        str(ROOT / "installer" / "setup_wizard.py"),
    ]
    print("Running:", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=str(ROOT))
    print(f"\nBuilt Windows Setup Wizard at: {ROOT / 'dist' / 'OmniConvert-Setup.exe'}")


if __name__ == "__main__":
    main()
