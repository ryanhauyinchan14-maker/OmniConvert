"""Python-to-JS bridge exposed via pywebview for native dialogs, jobs, and shell actions."""
from __future__ import annotations

import os
import subprocess
import threading
from pathlib import Path
from typing import Any

import webview

from . import APP_BUILD_ID, APP_NAME, APP_TAGLINE, APP_VERSION
from .catalog import get_catalog_payload, get_tool
from .engines import dispatch_job
from .jobs import JobManager
from .prefs import get_pinned_tools, load_prefs, set_theme as save_theme, toggle_pin as toggle_tool_pin
from .updater import check_for_update, prepare_and_launch_update
from .utils import inspect_file


class DesktopAPI:
    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._jobs = JobManager(dispatch_job)

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def get_bootstrap(self) -> dict[str, Any]:
        payload = get_catalog_payload()
        prefs = load_prefs()
        payload["app"] = {
            "name": APP_NAME,
            "version": APP_VERSION,
            "build_id": APP_BUILD_ID,
            "tagline": APP_TAGLINE,
        }
        payload["history"] = self._jobs.get_history()
        payload["pinned"] = prefs["pinned"]
        payload["theme"] = prefs["theme"]
        return payload

    def get_pins(self) -> list[str]:
        return get_pinned_tools()

    def toggle_pin(self, tool_id: str) -> list[str]:
        return toggle_tool_pin(tool_id)

    def set_theme(self, theme: str) -> str:
        return save_theme(theme)

    def check_update(self, force: bool = False) -> dict[str, Any]:
        return check_for_update(force_github=bool(force))

    def apply_update(self) -> dict[str, Any]:
        if self._jobs.has_running_jobs():
            return {
                "ok": False,
                "error": "A conversion is currently running. Wait for it to finish or cancel it first.",
            }
        info = check_for_update(force_github=False)
        if not info.get("available"):
            return {"ok": False, "error": "No update is currently available."}
        try:
            prepare_and_launch_update(info)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        def _shutdown() -> None:
            try:
                if self._window:
                    self._window.destroy()
            except Exception:
                pass
            os._exit(0)

        threading.Timer(0.25, _shutdown).start()
        return {"ok": True}

    def inspect_paths(self, paths: list[str]) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for p in paths:
            if p:
                results.append(inspect_file(p))
        return results

    def browse_files(self, tool_id: str) -> list[dict[str, Any]]:
        if not self._window:
            return []
        tool = get_tool(tool_id)
        allow_multiple = bool(tool.get("multi_file", True)) if tool else True
        accepts = tool.get("accepts", []) if tool else []

        file_types: tuple[str, ...] = ("All files (*.*)",)
        if accepts and "*" not in accepts:
            patterns = ";".join(f"*.{ext}" for ext in accepts)
            file_types = (f"Supported files ({patterns})", "All files (*.*)")

        dialog_type = getattr(webview, "FileDialog", None)
        open_const = dialog_type.OPEN if dialog_type else webview.OPEN_DIALOG
        chosen = self._window.create_file_dialog(
            open_const,
            allow_multiple=allow_multiple,
            file_types=file_types,
        )
        if not chosen:
            return []
        return [inspect_file(p) for p in chosen]

    def browse_folder(self) -> list[dict[str, Any]]:
        if not self._window:
            return []
        dialog_type = getattr(webview, "FileDialog", None)
        folder_const = dialog_type.FOLDER if dialog_type else webview.FOLDER_DIALOG
        chosen = self._window.create_file_dialog(folder_const)
        if not chosen:
            return []
        return [inspect_file(p) for p in chosen]

    def choose_output_dir(self) -> str | None:
        if not self._window:
            return None
        dialog_type = getattr(webview, "FileDialog", None)
        folder_const = dialog_type.FOLDER if dialog_type else webview.FOLDER_DIALOG
        chosen = self._window.create_file_dialog(folder_const)
        if not chosen:
            return None
        return str(chosen[0])

    def start_job(
        self,
        tool_id: str,
        inputs: list[str],
        options: dict[str, Any],
        output_dir: str | None = None,
        text_input: str = "",
    ) -> dict[str, Any]:
        return self._jobs.start_job(tool_id, inputs, options, output_dir, text_input)

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        return self._jobs.get_job(job_id)

    def cancel_job(self, job_id: str) -> bool:
        return self._jobs.cancel_job(job_id)

    def get_history(self) -> list[dict[str, Any]]:
        return self._jobs.get_history()

    def clear_history(self) -> list[dict[str, Any]]:
        self._jobs.clear_history()
        return []

    def open_path(self, path: str) -> bool:
        p = Path(path)
        if not p.exists():
            return False
        if os.name == "nt":
            os.startfile(str(p))  # type: ignore[attr-defined]
        return True

    def reveal_in_folder(self, path: str) -> bool:
        p = Path(path)
        if not p.exists():
            return False
        if os.name == "nt":
            if p.is_dir():
                subprocess.Popen(["explorer", str(p)])
            else:
                subprocess.Popen(["explorer", "/select,", os.path.normpath(str(p))])
        return True
