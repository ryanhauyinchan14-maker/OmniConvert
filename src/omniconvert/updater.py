"""Self-update checker & 1-click Restart-to-Update runner (local manifest + GitHub Releases)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from . import APP_BUILD_ID, APP_VERSION
from .jobs import get_app_data_dir
from .utils import safe_extract_path, windows_subprocess_kwargs

_LAST_GH_CHECK_AT: float = 0.0
_LAST_GH_RESULT: dict[str, Any] | None = None
_GH_THROTTLE_SECONDS = 600.0


def _parse_version(ver: str) -> tuple[int, ...]:
    cleaned = (ver or "").strip().lstrip("vV")
    nums = [int(x) for x in re.findall(r"\d+", cleaned)]
    return tuple(nums) if nums else (0,)


def is_newer_version(latest_ver: str, current_ver: str) -> bool:
    """Return True if latest_ver is strictly greater than current_ver."""
    a = list(_parse_version(latest_ver))
    b = list(_parse_version(current_ver))
    n = max(len(a), len(b))
    a.extend([0] * (n - len(a)))
    b.extend([0] * (n - len(b)))
    return tuple(a) > tuple(b)


def current_app_dir(app_dir: Path | None = None) -> Path:
    if app_dir is not None:
        return Path(app_dir)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def load_update_config(
    app_dir: Path | None = None,
    override_path: Path | None = None,
) -> dict[str, str]:
    base_dir = current_app_dir(app_dir)
    cfg: dict[str, str] = {"local_manifest": "", "github_repo": ""}
    for candidate in (
        base_dir / "update_config.json",
        override_path if override_path is not None else (get_app_data_dir() / "update_source.json"),
    ):
        try:
            if candidate.exists():
                raw = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    if isinstance(raw.get("local_manifest"), str):
                        cfg["local_manifest"] = raw["local_manifest"].strip()
                    if isinstance(raw.get("github_repo"), str):
                        cfg["github_repo"] = raw["github_repo"].strip()
        except Exception:
            pass
    return cfg


def _is_trusted_github_url(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        host = (parsed.hostname or "").lower()
        return parsed.scheme == "https" and (
            host == "github.com" or host.endswith(".github.com") or host.endswith(".githubusercontent.com")
        )
    except Exception:
        return False


def _check_github_release(
    github_repo: str,
    current_version: str,
    force: bool = False,
) -> dict[str, Any] | None:
    global _LAST_GH_CHECK_AT, _LAST_GH_RESULT
    if not github_repo or "/" not in github_repo:
        return None
    now = time.time()
    if not force and _LAST_GH_RESULT is not None and (now - _LAST_GH_CHECK_AT) < _GH_THROTTLE_SECONDS:
        return _LAST_GH_RESULT

    url = f"https://api.github.com/repos/{github_repo}/releases/latest"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"OmniConvert/{current_version}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception:
        return None

    _LAST_GH_CHECK_AT = now
    tag = str(data.get("tag_name") or "").strip()
    if not tag or not is_newer_version(tag, current_version):
        _LAST_GH_RESULT = None
        return None

    assets = data.get("assets") or []
    chosen_url = ""
    chosen_kind = ""
    for a in assets:
        name = str(a.get("name") or "")
        dl = str(a.get("browser_download_url") or "")
        if name.lower().startswith("omniconvert-portable-") and name.lower().endswith(".zip") and _is_trusted_github_url(dl):
            chosen_url = dl
            chosen_kind = "zip"
            break
    if not chosen_url:
        for a in assets:
            name = str(a.get("name") or "")
            dl = str(a.get("browser_download_url") or "")
            if name.lower().startswith("omniconvert-setup-") and name.lower().endswith(".exe") and _is_trusted_github_url(dl):
                chosen_url = dl
                chosen_kind = "exe"
                break

    if not chosen_url:
        _LAST_GH_RESULT = None
        return None

    notes = str(data.get("body") or "").strip().splitlines()[0] if data.get("body") else f"Version {tag.lstrip('vV')} is ready."
    result = {
        "available": True,
        "channel": "github",
        "version": tag.lstrip("vV"),
        "build_id": f"gh-{tag.lstrip('vV')}",
        "notes": notes[:240],
        "download_url": chosen_url,
        "asset_kind": chosen_kind,
    }
    _LAST_GH_RESULT = result
    return result


def check_for_update(
    current_version: str = APP_VERSION,
    current_build_id: str = APP_BUILD_ID,
    app_dir: Path | None = None,
    override_path: Path | None = None,
    force_github: bool = False,
) -> dict[str, Any]:
    base_resp: dict[str, Any] = {
        "available": False,
        "current_version": current_version,
        "current_build_id": current_build_id,
    }
    if current_build_id == "dev" and app_dir is None:
        return base_resp

    cfg = load_update_config(app_dir=app_dir, override_path=override_path)
    cur_dir = current_app_dir(app_dir).resolve()

    # Channel 1: Local workspace dist/update.json
    manifest_raw = cfg.get("local_manifest", "")
    if manifest_raw:
        manifest_path = Path(manifest_raw)
        try:
            if manifest_path.exists():
                m = json.loads(manifest_path.read_text(encoding="utf-8"))
                src_dir = Path(str(m.get("app_dir") or ""))
                latest_ver = str(m.get("version") or current_version)
                latest_build = str(m.get("build_id") or "")
                notes = str(m.get("notes") or "New update ready.")
                if (
                    latest_build
                    and src_dir.exists()
                    and (src_dir / "OmniConvert.exe").exists()
                    and src_dir.resolve() != cur_dir
                ):
                    newer_build = latest_build != current_build_id and (
                        latest_build > current_build_id or is_newer_version(latest_ver, current_version)
                    )
                    if newer_build:
                        return {
                            **base_resp,
                            "available": True,
                            "channel": "local",
                            "version": latest_ver,
                            "build_id": latest_build,
                            "notes": notes,
                            "source_app_dir": str(src_dir),
                        }
        except Exception:
            pass

    # Channel 2: Public GitHub Releases
    gh_repo = cfg.get("github_repo", "")
    if gh_repo:
        gh_res = _check_github_release(gh_repo, current_version, force=force_github)
        if gh_res:
            return {**base_resp, **gh_res}

    return base_resp


def _ps_quote(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def build_local_swap_script(
    source_dir: Path,
    install_dir: Path,
    wait_pid: int,
    new_version: str,
    log_path: Path,
    cleanup_source: bool = False,
) -> str:
    cleanup_block = (
        f"Remove-Item -Recurse -Force -ErrorAction SilentlyContinue {_ps_quote(source_dir)}\n"
        if cleanup_source
        else ""
    )
    return f"""$ErrorActionPreference = 'Continue'
$logFile = {_ps_quote(log_path)}
New-Item -ItemType Directory -Force -Path (Split-Path $logFile) | Out-Null
function Log-Msg($msg) {{
  Add-Content -Path $logFile -Value ("[" + (Get-Date -Format 's') + "] " + $msg)
}}

Log-Msg "Starting OmniConvert update to v{new_version} (wait PID {wait_pid})"
try {{
  Wait-Process -Id {wait_pid} -Timeout 12 -ErrorAction SilentlyContinue
}} catch {{}}
Get-Process -Name 'OmniConvert' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 350

$src = {_ps_quote(source_dir)}
$dst = {_ps_quote(install_dir)}
& robocopy $src $dst /MIR /XF uninstall.ps1 Uninstall.cmd unins000.exe unins000.dat /R:4 /W:1 | Out-Null
$rc = $LASTEXITCODE
Log-Msg "robocopy exit code: $rc"

if ($rc -lt 8) {{
  $regPath = 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\OmniConvert'
  if (Test-Path $regPath) {{
    Set-ItemProperty -Path $regPath -Name 'DisplayVersion' -Value {_ps_quote(new_version)} -ErrorAction SilentlyContinue
  }}
  {cleanup_block}
  $exe = Join-Path $dst 'OmniConvert.exe'
  if (Test-Path $exe) {{
    Start-Process -FilePath $exe -WorkingDirectory $dst
    Log-Msg "Relaunched $exe"
  }}
}} else {{
  Log-Msg "Update failed with robocopy code $rc"
}}
"""


def _spawn_detached(cmd: list[str]) -> None:
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    subprocess.Popen(
        cmd,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )


def prepare_and_launch_update(
    update_info: dict[str, Any],
    install_dir: Path | None = None,
    wait_pid: int | None = None,
) -> Path:
    if not update_info.get("available"):
        raise ValueError("No update is available.")

    dst_dir = Path(install_dir) if install_dir is not None else current_app_dir()
    pid = int(wait_pid if wait_pid is not None else os.getpid())
    new_version = str(update_info.get("version") or APP_VERSION)
    log_path = get_app_data_dir() / "update.log"
    channel = update_info.get("channel")

    if channel == "local":
        src_dir = Path(str(update_info.get("source_app_dir") or ""))
        if not (src_dir / "OmniConvert.exe").exists():
            raise FileNotFoundError(f"Updated build missing at {src_dir}")
        script_path = Path(tempfile.gettempdir()) / "omniconvert_apply_update.ps1"
        script_path.write_text(
            build_local_swap_script(src_dir, dst_dir, pid, new_version, log_path, cleanup_source=False),
            encoding="utf-8",
        )
        _spawn_detached(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)])
        return script_path

    if channel == "github":
        url = str(update_info.get("download_url") or "")
        if not _is_trusted_github_url(url):
            raise ValueError("Untrusted update download URL blocked.")
        dl_dir = get_app_data_dir() / "updates"
        dl_dir.mkdir(parents=True, exist_ok=True)
        kind = update_info.get("asset_kind")
        filename = "OmniConvert-Update.zip" if kind == "zip" else "OmniConvert-Update-Setup.exe"
        asset_path = dl_dir / filename

        req = urllib.request.Request(url, headers={"User-Agent": f"OmniConvert/{APP_VERSION}"})
        with urllib.request.urlopen(req, timeout=120) as resp, open(asset_path, "wb") as out_f:
            shutil.copyfileobj(resp, out_f)

        if kind == "zip":
            stage_dir = dl_dir / f"stage_{new_version}"
            if stage_dir.exists():
                shutil.rmtree(stage_dir, ignore_errors=True)
            stage_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(asset_path, "r") as zf:
                for info in zf.infolist():
                    target = safe_extract_path(stage_dir, info.filename)
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(info, "r") as src_f, open(target, "wb") as dst_f:
                            shutil.copyfileobj(src_f, dst_f)
            try:
                asset_path.unlink()
            except OSError:
                pass
            if not (stage_dir / "OmniConvert.exe").exists():
                raise FileNotFoundError("Downloaded archive does not contain OmniConvert.exe")
            script_path = Path(tempfile.gettempdir()) / "omniconvert_apply_update.ps1"
            script_path.write_text(
                build_local_swap_script(stage_dir, dst_dir, pid, new_version, log_path, cleanup_source=True),
                encoding="utf-8",
            )
            _spawn_detached(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)])
            return script_path

        _spawn_detached(
            [
                str(asset_path),
                "--silent",
                "--install-dir",
                str(dst_dir),
                "--wait-pid",
                str(pid),
                "--launch",
            ]
        )
        return asset_path

    raise ValueError(f"Unsupported update channel: {channel}")
