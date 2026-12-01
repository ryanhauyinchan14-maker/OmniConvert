"""Application entrypoint for OmniConvert (GUI desktop window + --self-check CLI)."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import APP_BUILD_ID, APP_NAME, APP_VERSION
from .catalog import FORMAT_GUIDE, TOOLS
from .engines import ENGINE_REGISTRY
from .utils import get_ffmpeg_exe, get_resource_path, windows_subprocess_kwargs


def run_self_check() -> int:
    """Verify bundled engines, catalog wiring, UI assets, and modern FFmpeg availability."""
    missing = [t["id"] for t in TOOLS if t["id"] not in ENGINE_REGISTRY]
    if missing:
        raise RuntimeError(f"Unwired tools in catalog: {missing}")

    ui_index = get_resource_path("src/omniconvert/ui/index.html")
    if not ui_index.exists():
        # Support frozen layout where ui/ might be placed under omniconvert/ui
        alt = Path(__file__).resolve().parent / "ui" / "index.html"
        if not alt.exists():
            raise RuntimeError(f"UI index not found at {ui_index} or {alt}")
        ui_index = alt

    ffmpeg_exe = get_ffmpeg_exe()
    proc = subprocess.run(
        [ffmpeg_exe, "-version"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=10,
        **windows_subprocess_kwargs(),
    )
    ffmpeg_line = (proc.stdout or "").splitlines()[0] if proc.stdout else "unknown"

    report = {
        "app": APP_NAME,
        "version": APP_VERSION,
        "build_id": APP_BUILD_ID,
        "tools_count": len(TOOLS),
        "formats_count": len(FORMAT_GUIDE),
        "ui_index": str(ui_index),
        "ffmpeg_exe": ffmpeg_exe,
        "ffmpeg_version": ffmpeg_line,
        "status": "ok",
    }
    print(json.dumps(report, indent=2))
    return 0


def _resolve_ui_url() -> str:
    local_ui = Path(__file__).resolve().parent / "ui" / "index.html"
    if local_ui.exists():
        return local_ui.resolve().as_uri()
    res_ui = get_resource_path("src/omniconvert/ui/index.html")
    return res_ui.resolve().as_uri()


def _resolve_icon_path() -> Path | None:
    for candidate in (
        get_resource_path("assets/omniconvert.ico"),
        Path(__file__).resolve().parents[2] / "assets" / "omniconvert.ico",
    ):
        if candidate.exists():
            return candidate
    return None


def launch_desktop() -> None:
    import webview
    from webview.dom import DOMEventHandler

    from .api import DesktopAPI

    api = DesktopAPI()
    ui_url = _resolve_ui_url()

    window = webview.create_window(
        title=f"{APP_NAME} — Universal File Converter",
        url=ui_url,
        js_api=api,
        width=1280,
        height=840,
        min_size=(960, 640),
        background_color="#0e0f12",
    )
    api.attach_window(window)

    def _on_drop(e: dict) -> None:
        try:
            files = (e.get("dataTransfer") or {}).get("files") or []
            paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
            if paths:
                window.evaluate_js(f"window.__omniDropFiles && window.__omniDropFiles({json.dumps(paths)})")
        except Exception:
            pass

    def _on_loaded() -> None:
        try:
            window.dom.document.events.dragover += DOMEventHandler(lambda e: None, prevent_default=True)
            window.dom.document.events.drop += DOMEventHandler(_on_drop, prevent_default=True, stop_propagation=True)
        except Exception:
            pass
        # Apply Windows icon to native WinForms window if available
        ico = _resolve_icon_path()
        if ico:
            try:
                import System.Drawing  # type: ignore

                native_win = getattr(window, "gui", None)
                if native_win and hasattr(native_win, "BrowserView"):
                    form = native_win.BrowserView.instances.get(window.uid)
                    if form is not None:
                        form.Icon = System.Drawing.Icon(str(ico))
            except Exception:
                pass

    window.events.loaded += _on_loaded
    webview.start(gui="edgechromium")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OmniConvert Universal File Converter")
    parser.add_argument("--self-check", action="store_true", help="Verify engines, FFmpeg, and UI assets then exit.")
    args = parser.parse_args(argv)
    if args.self_check:
        return run_self_check()
    launch_desktop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
