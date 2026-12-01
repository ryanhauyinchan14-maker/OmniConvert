"""Persistent user preferences (pinned tools and UI theme) stored locally."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .catalog import TOOLS_BY_ID
from .jobs import get_app_data_dir


def _prefs_file(path: str | Path | None = None) -> Path:
    return Path(path) if path is not None else (get_app_data_dir() / "prefs.json")


def load_prefs(path: str | Path | None = None) -> dict[str, Any]:
    fp = _prefs_file(path)
    default = {"pinned": [], "theme": "dark"}
    try:
        if fp.exists():
            raw = json.loads(fp.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                pinned = [t for t in raw.get("pinned", []) if isinstance(t, str) and t in TOOLS_BY_ID]
                theme = raw.get("theme", "dark")
                if theme not in ("dark", "light"):
                    theme = "dark"
                return {"pinned": list(dict.fromkeys(pinned)), "theme": theme}
    except Exception:
        pass
    return default


def save_prefs(data: dict[str, Any], path: str | Path | None = None) -> None:
    fp = _prefs_file(path)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(data, indent=2), encoding="utf-8")


def get_pinned_tools(path: str | Path | None = None) -> list[str]:
    return load_prefs(path)["pinned"]


def toggle_pin(tool_id: str, path: str | Path | None = None) -> list[str]:
    if tool_id not in TOOLS_BY_ID:
        raise ValueError(f"Unknown tool ID: {tool_id}")
    prefs = load_prefs(path)
    pinned: list[str] = prefs["pinned"]
    if tool_id in pinned:
        pinned = [t for t in pinned if t != tool_id]
    else:
        pinned = [*pinned, tool_id]
    prefs["pinned"] = pinned
    save_prefs(prefs, path)
    return pinned


def set_theme(theme: str, path: str | Path | None = None) -> str:
    clean = "light" if theme == "light" else "dark"
    prefs = load_prefs(path)
    prefs["theme"] = clean
    save_prefs(prefs, path)
    return clean
