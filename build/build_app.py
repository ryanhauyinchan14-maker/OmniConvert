"""Build standalone OmniConvert desktop application into dist/OmniConvert/OmniConvert.exe."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "build" / "_app_entry.py"
BUILD_INFO = ROOT / "src" / "omniconvert" / "_build_info.py"
sys.path.insert(0, str(ROOT / "src"))

from omniconvert import APP_VERSION  # noqa: E402


def _write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build OmniConvert desktop executable")
    parser.add_argument("--notes", default="Latest improvements and fixes", help="Release notes shown in update popup")
    parser.add_argument(
        "--github-repo",
        default=os.environ.get("GITHUB_REPOSITORY", ""),
        help="Optional GitHub repo (owner/repo) for GitHub Releases update checks",
    )
    args = parser.parse_args(argv)

    build_id = time.strftime("%Y%m%d-%H%M%S")
    BUILD_INFO.write_text(
        f'"""Auto-generated build stamp (gitignored)."""\nAPP_BUILD_ID = {build_id!r}\nAPP_RELEASE_NOTES = {args.notes!r}\n',
        encoding="utf-8",
    )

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

    app_out_dir = dist_dir / "OmniConvert"
    local_manifest = "" if os.environ.get("GITHUB_ACTIONS") else str(dist_dir / "update.json")
    _write_json_atomic(
        app_out_dir / "update_config.json",
        {
            "local_manifest": local_manifest,
            "github_repo": args.github_repo.strip(),
        },
    )
    _write_json_atomic(
        dist_dir / "update.json",
        {
            "version": APP_VERSION,
            "build_id": build_id,
            "notes": args.notes,
            "app_dir": str(app_out_dir),
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        },
    )

    print(f"\nBuilt desktop app at: {app_out_dir / 'OmniConvert.exe'} (build_id={build_id})")


if __name__ == "__main__":
    main()
