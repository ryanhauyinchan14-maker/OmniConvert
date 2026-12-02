"""Native Windows GUI Setup Wizard for OmniConvert (per-user install, no UAC admin prompt)."""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import threading
import time
import winreg
import zipfile
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

APP_NAME = "OmniConvert"
APP_VERSION = "1.1.0"
APP_PUBLISHER = "Ryan Chan"
UNINSTALL_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\OmniConvert"


def resource_path(rel_path: str) -> Path:
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / rel_path
    return Path(__file__).resolve().parents[1] / "build" / rel_path


def find_payload() -> Path:
    for candidate in (
        resource_path("OmniConvert_payload.zip"),
        Path(__file__).resolve().parents[1] / "build" / "OmniConvert_payload.zip",
    ):
        if candidate.exists():
            return candidate
    raise FileNotFoundError("Embedded OmniConvert_payload.zip not found.")


def find_icon() -> Path | None:
    for candidate in (
        resource_path("assets/omniconvert.ico"),
        resource_path("omniconvert.ico"),
        Path(__file__).resolve().parents[1] / "assets" / "omniconvert.ico",
    ):
        if candidate.exists():
            return candidate
    return None


def self_check() -> int:
    for attr in ("_browse_dir", "_start_install", "_run_install", "_finish_success", "_finish_error"):
        if not callable(getattr(SetupApp, attr, None)):
            raise RuntimeError(f"SetupApp is missing expected method: {attr}")
    payload = find_payload()
    with zipfile.ZipFile(payload, "r") as zf:
        names = zf.namelist()
        if not any(n.endswith("OmniConvert.exe") for n in names):
            raise RuntimeError("Payload zip is missing OmniConvert.exe")
    print(f"Installer payload OK: {payload} ({len(names)} files)")
    return 0


def _create_shortcut(lnk_path: Path, target_exe: Path, working_dir: Path, icon_path: Path) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps_script = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$sc = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
        f"$sc.TargetPath = '{str(target_exe).replace(chr(39), chr(39)*2)}'; "
        f"$sc.WorkingDirectory = '{str(working_dir).replace(chr(39), chr(39)*2)}'; "
        f"$sc.IconLocation = '{str(icon_path).replace(chr(39), chr(39)*2)},0'; "
        "$sc.Description = 'OmniConvert Universal File Converter'; "
        "$sc.Save()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        check=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )


def _write_uninstaller(install_dir: Path) -> Path:
    ps1 = install_dir / "uninstall.ps1"
    cmd = install_dir / "Uninstall.cmd"
    ps1.write_text(
        f"""Add-Type -AssemblyName PresentationFramework
$res = [System.Windows.MessageBox]::Show("Uninstall {APP_NAME} from $PSScriptRoot?", "{APP_NAME} Uninstaller", "YesNo", "Question")
if ($res -ne "Yes") {{ exit 0 }}
Get-Process -Name "OmniConvert" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 400
$desktop = [Environment]::GetFolderPath("Desktop")
Remove-Item -Force -ErrorAction SilentlyContinue (Join-Path $desktop "{APP_NAME}.lnk")
$startDir = Join-Path $env:APPDATA "Microsoft\\Windows\\Start Menu\\Programs\\{APP_NAME}"
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $startDir
Remove-Item -Path "HKCU:\\{UNINSTALL_REG_PATH}" -Force -ErrorAction SilentlyContinue
$target = $PSScriptRoot
Start-Process cmd.exe -ArgumentList "/c ping 127.0.0.1 -n 3 > nul & rmdir /s /q `"$target`"" -WindowStyle Hidden
""",
        encoding="utf-8",
    )
    cmd.write_text(
        '@echo off\npowershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0uninstall.ps1"\n',
        encoding="utf-8",
    )
    return cmd


def _register_uninstall_entry(install_dir: Path, exe_path: Path, uninstall_cmd: Path, total_kb: int) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_PATH) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_PUBLISHER)
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(exe_path))
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'"{uninstall_cmd}"')
        winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, max(1, total_kb))
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def _perform_install(
    install_dir: Path,
    create_desktop: bool = True,
    create_startmenu: bool = True,
    progress_cb=None,
) -> Path:
    payload = find_payload()
    if install_dir.exists():
        if progress_cb:
            progress_cb(2, "Closing running app & cleaning previous version...")
        subprocess.run(
            ["taskkill", "/IM", "OmniConvert.exe", "/T", "/F"],
            creationflags=subprocess.CREATE_NO_WINDOW,
            capture_output=True,
        )
        for attempt in range(5):
            time.sleep(0.3)
            try:
                shutil.rmtree(install_dir)
                break
            except PermissionError as exc:
                if attempt == 4:
                    raise RuntimeError(
                        f"Could not replace files in {install_dir} because a file is still open. "
                        "Close OmniConvert and try again."
                    ) from exc
            except FileNotFoundError:
                break
    install_dir.mkdir(parents=True, exist_ok=True)

    total_bytes = 0
    with zipfile.ZipFile(payload, "r") as zf:
        infos = zf.infolist()
        total = max(1, len(infos))
        for idx, info in enumerate(infos, start=1):
            target = (install_dir / info.filename).resolve()
            if target != install_dir and install_dir not in target.parents:
                raise ValueError(f"Unsafe path in payload: {info.filename}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src_f, open(target, "wb") as dst_f:
                    shutil.copyfileobj(src_f, dst_f)
                total_bytes += info.file_size
            if progress_cb and (idx % 15 == 0 or idx == total):
                pct = (idx / total) * 90.0
                progress_cb(pct, f"Extracting files ({idx}/{total})...")

    exe_path = install_dir / "OmniConvert.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Expected executable missing: {exe_path}")

    if progress_cb:
        progress_cb(94, "Creating shortcuts & registering app...")
    uninstall_cmd = _write_uninstaller(install_dir)
    _register_uninstall_entry(install_dir, exe_path, uninstall_cmd, max(1, total_bytes // 1024))

    if create_desktop:
        desktop = Path(os.environ.get("USERPROFILE") or Path.home()) / "Desktop"
        _create_shortcut(desktop / f"{APP_NAME}.lnk", exe_path, install_dir, exe_path)

    if create_startmenu:
        start_menu = (
            Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs"
            / APP_NAME
        )
        _create_shortcut(start_menu / f"{APP_NAME}.lnk", exe_path, install_dir, exe_path)
        _create_shortcut(start_menu / f"Uninstall {APP_NAME}.lnk", uninstall_cmd, install_dir, exe_path)

    return exe_path


class SetupApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} {APP_VERSION} Setup")
        self.geometry("540x390")
        self.resizable(False, False)
        self.configure(bg="#0f172a")

        ico = find_icon()
        if ico:
            try:
                self.iconbitmap(str(ico))
            except Exception:
                pass

        default_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / APP_NAME
        self.install_dir_var = tk.StringVar(value=str(default_dir))
        self.desktop_var = tk.BooleanVar(value=True)
        self.startmenu_var = tk.BooleanVar(value=True)
        self.launch_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="Ready to install OmniConvert on your computer.")

        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background="#0f172a")
        style.configure("TLabel", background="#0f172a", foreground="#e2e8f0", font=("Segoe UI", 10))
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 16), foreground="#ffffff")
        style.configure("Sub.TLabel", font=("Segoe UI", 9.5), foreground="#94a3b8")
        style.configure("TCheckbutton", background="#0f172a", foreground="#e2e8f0", font=("Segoe UI", 10))
        style.configure("TProgressbar", troughcolor="#1e293b", background="#6366f1")

        root = ttk.Frame(self, padding=22)
        root.pack(fill="both", expand=True)

        ttk.Label(root, text=f"Install {APP_NAME} v{APP_VERSION}", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            root,
            text="Ad-free, 100% offline, unlimited-size universal file converter for Windows.",
            style="Sub.TLabel",
        ).pack(anchor="w", pady=(3, 18))

        ttk.Label(root, text="Install Folder:").pack(anchor="w")
        dir_row = ttk.Frame(root)
        dir_row.pack(fill="x", pady=(5, 14))
        self.dir_entry = ttk.Entry(dir_row, textvariable=self.install_dir_var)
        self.dir_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.browse_btn = ttk.Button(dir_row, text="Browse…", command=self._browse_dir)
        self.browse_btn.pack(side="right")

        ttk.Checkbutton(root, text="Create Desktop shortcut", variable=self.desktop_var).pack(anchor="w", pady=3)
        ttk.Checkbutton(root, text="Create Start Menu shortcut", variable=self.startmenu_var).pack(anchor="w", pady=3)
        ttk.Checkbutton(root, text="Launch OmniConvert after installation", variable=self.launch_var).pack(anchor="w", pady=3)

        self.progress = ttk.Progressbar(root, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(22, 6))
        ttk.Label(root, textvariable=self.status_var, style="Sub.TLabel").pack(anchor="w")

        btn_row = ttk.Frame(root)
        btn_row.pack(fill="x", side="bottom", pady=(14, 0))
        self.cancel_btn = ttk.Button(btn_row, text="Cancel", command=self.destroy)
        self.cancel_btn.pack(side="right")
        self.install_btn = ttk.Button(btn_row, text="Install Now", command=self._start_install)
        self.install_btn.pack(side="right", padx=(0, 8))

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.install_dir_var.get())
        if chosen:
            p = Path(chosen)
            if p.name.lower() != APP_NAME.lower():
                p = p / APP_NAME
            self.install_dir_var.set(str(p))

    def _start_install(self) -> None:
        self.install_btn.config(state="disabled")
        self.browse_btn.config(state="disabled")
        self.dir_entry.config(state="disabled")
        threading.Thread(target=self._run_install, daemon=True).start()

    def _run_install(self) -> None:
        try:
            install_dir = Path(self.install_dir_var.get()).resolve()

            def _ui_progress(pct: float, msg: str) -> None:
                self.after(0, lambda p=pct, m=msg: (self.progress.configure(value=p), self.status_var.set(m)))

            exe_path = _perform_install(
                install_dir,
                create_desktop=self.desktop_var.get(),
                create_startmenu=self.startmenu_var.get(),
                progress_cb=_ui_progress,
            )
            self.after(0, lambda: self._finish_success(exe_path))
        except Exception as exc:
            self.after(0, lambda err=str(exc): self._finish_error(err))

    def _finish_success(self, exe_path: Path) -> None:
        self.progress.configure(value=100)
        self.status_var.set("Installation complete!")
        if self.launch_var.get():
            subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent))
        else:
            messagebox.showinfo(f"{APP_NAME} Setup", f"{APP_NAME} was installed successfully!")
        self.destroy()

    def _finish_error(self, err: str) -> None:
        self.install_btn.config(state="normal")
        self.browse_btn.config(state="normal")
        self.dir_entry.config(state="normal")
        self.status_var.set(f"Installation failed: {err}")
        messagebox.showerror(f"{APP_NAME} Setup Error", err)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OmniConvert Windows Setup Wizard")
    parser.add_argument("--self-check", action="store_true", help="Verify embedded payload archive and exit.")
    parser.add_argument("--silent", action="store_true", help="Perform unattended upgrade without GUI.")
    parser.add_argument("--install-dir", default="", help="Target install directory for silent mode.")
    parser.add_argument("--wait-pid", type=int, default=0, help="Optional PID to wait on before silent install.")
    parser.add_argument("--launch", action="store_true", help="Launch OmniConvert after silent install.")
    args = parser.parse_args(argv)
    if args.self_check:
        return self_check()
    if args.silent:
        if args.wait_pid > 0:
            deadline = time.time() + 12.0
            while time.time() < deadline:
                res = subprocess.run(
                    ["tasklist", "/FI", f"PID eq {args.wait_pid}"],
                    capture_output=True,
                    text=True,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                if str(args.wait_pid) not in (res.stdout or ""):
                    break
                time.sleep(0.25)
        default_dir = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "Programs" / APP_NAME
        target_dir = Path(args.install_dir).resolve() if args.install_dir else default_dir
        exe_path = _perform_install(target_dir, create_desktop=True, create_startmenu=True)
        if args.launch:
            subprocess.Popen([str(exe_path)], cwd=str(exe_path.parent))
        return 0
    app = SetupApp()
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
