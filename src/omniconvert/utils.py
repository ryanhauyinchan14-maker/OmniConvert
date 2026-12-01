"""Shared utilities for path safety, FFmpeg discovery, media probing, and file inspection."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


def get_resource_path(rel_path: str) -> Path:
    """Resolve a bundled resource path in both source tree and PyInstaller frozen builds."""
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / rel_path
    return Path(__file__).resolve().parents[2] / rel_path


def get_ffmpeg_exe() -> str:
    """Return the modern FFmpeg binary bundled via imageio-ffmpeg (never the ancient PATH copy)."""
    try:
        import imageio_ffmpeg

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return exe
    except Exception:
        pass
    raise RuntimeError(
        "Bundled FFmpeg binary from imageio-ffmpeg was not found. "
        "Please reinstall dependencies or rebuild OmniConvert."
    )


def windows_subprocess_kwargs() -> dict[str, Any]:
    """Prevent child CLI tools like FFmpeg from flashing console windows on Windows."""
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def format_bytes(num_bytes: int | float) -> str:
    """Format byte counts into human-friendly strings."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.2f} {unit}" if size < 10 else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{int(num_bytes)} B"


def safe_output_path(
    input_path: str | Path,
    output_dir: str | Path | None = None,
    suffix: str = "",
    new_ext: str | None = None,
    stem_override: str | None = None,
) -> Path:
    """Build a non-colliding output path that never overwrites the source file."""
    src = Path(input_path)
    target_dir = Path(output_dir) if output_dir else src.parent
    target_dir.mkdir(parents=True, exist_ok=True)

    stem = stem_override if stem_override is not None else src.stem
    if new_ext is None:
        ext = src.suffix
    elif new_ext == "":
        ext = ""
    else:
        ext = new_ext if new_ext.startswith(".") else f".{new_ext}"

    candidate = target_dir / f"{stem}{suffix}{ext}"
    src_resolved = src.resolve() if src.exists() else src.absolute()

    counter = 1
    while candidate.exists() or candidate.absolute() == src_resolved:
        counter += 1
        candidate = target_dir / f"{stem}{suffix}_{counter}{ext}"
    return candidate


def safe_extract_path(base_dir: str | Path, member_path: str) -> Path:
    """Resolve an archive member path inside base_dir, rejecting path traversal (zip-slip)."""
    base = Path(base_dir).resolve()
    cleaned = member_path.replace("\\", "/").lstrip("/")
    target = (base / cleaned).resolve()
    if target != base and base not in target.parents:
        raise ValueError(f"Unsafe archive entry blocked: {member_path}")
    return target


def parse_page_range(spec: str, total_pages: int) -> list[int]:
    """Parse human page ranges like '1-3, 5, 8-end' into sorted unique 0-based page indices."""
    if total_pages <= 0:
        raise ValueError("Document has no pages.")
    raw = (spec or "").strip()
    if not raw or raw.lower() == "all":
        return list(range(total_pages))

    indices: list[int] = []
    seen: set[int] = set()
    for part in raw.split(","):
        token = part.strip().lower()
        if not token:
            continue
        if "-" in token:
            pieces = token.split("-", 1)
            start_s, end_s = pieces[0].strip(), pieces[1].strip()
            start = 1 if start_s in ("", "start") else int(start_s)
            end = total_pages if end_s in ("", "end", "last") else int(end_s)
            if start < 1 or end < 1 or start > total_pages or end > total_pages:
                raise ValueError(
                    f"Page range '{part.strip()}' is out of bounds (document has {total_pages} pages)."
                )
            step = 1 if end >= start else -1
            for p in range(start, end + step, step):
                idx = p - 1
                if idx not in seen:
                    seen.add(idx)
                    indices.append(idx)
        else:
            p = total_pages if token in ("end", "last") else int(token)
            if p < 1 or p > total_pages:
                raise ValueError(
                    f"Page {p} is out of bounds (document has {total_pages} pages)."
                )
            idx = p - 1
            if idx not in seen:
                seen.add(idx)
                indices.append(idx)

    if not indices:
        raise ValueError("No valid pages matched the specified range.")
    return indices


def parse_time_to_seconds(ts: str) -> float:
    """Parse HH:MM:SS(.ms), MM:SS(.ms), or seconds string into float seconds."""
    val = (ts or "").strip()
    if not val:
        return 0.0
    parts = val.split(":")
    try:
        if len(parts) == 1:
            return max(0.0, float(parts[0]))
        if len(parts) == 2:
            return max(0.0, int(parts[0]) * 60 + float(parts[1]))
        if len(parts) == 3:
            return max(0.0, int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2]))
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp '{ts}'. Use HH:MM:SS or seconds.") from exc
    raise ValueError(f"Invalid timestamp '{ts}'. Use HH:MM:SS or seconds.")


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_BITRATE_RE = re.compile(r"bitrate:\s*(\d+)\s*kb/s")
_VIDEO_RE = re.compile(r"Video:\s*([^,\n]+).*?(\d{2,5}x\d{2,5})")
_AUDIO_RE = re.compile(r"Audio:\s*([^,\n]+)")


def probe_media(path: str | Path) -> dict[str, Any]:
    """Probe media file duration, resolution, and codecs using bundled ffmpeg -i stderr."""
    info: dict[str, Any] = {
        "duration": 0.0,
        "bitrate_kbps": None,
        "resolution": None,
        "width": None,
        "height": None,
        "video_codec": None,
        "audio_codec": None,
    }
    try:
        ffmpeg = get_ffmpeg_exe()
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=15,
            **windows_subprocess_kwargs(),
        )
        stderr = proc.stderr or ""
        m_dur = _DURATION_RE.search(stderr)
        if m_dur:
            h, m, s = int(m_dur.group(1)), int(m_dur.group(2)), float(m_dur.group(3))
            info["duration"] = h * 3600 + m * 60 + s
        m_br = _BITRATE_RE.search(stderr)
        if m_br:
            info["bitrate_kbps"] = int(m_br.group(1))
        m_vid = _VIDEO_RE.search(stderr)
        if m_vid:
            info["video_codec"] = m_vid.group(1).strip().split()[0]
            res = m_vid.group(2)
            info["resolution"] = res
            w_s, h_s = res.split("x", 1)
            info["width"] = int(w_s)
            info["height"] = int(h_s)
        m_aud = _AUDIO_RE.search(stderr)
        if m_aud:
            info["audio_codec"] = m_aud.group(1).strip().split()[0]
    except Exception:
        pass
    return info


def detect_extension(path: str | Path) -> str:
    """Return normalized lowercase extension without dot (handling .tar.gz / .tar.bz2 / .tar.xz)."""
    name = Path(path).name.lower()
    for compound in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if name.endswith(compound):
            return compound[1:]
    return Path(path).suffix.lower().lstrip(".")


def inspect_file(path: str | Path) -> dict[str, Any]:
    """Inspect a file or folder and return quick metadata for the UI queue."""
    p = Path(path)
    if not p.exists():
        return {"path": str(p), "name": p.name, "exists": False, "size": 0, "size_human": "0 B", "ext": ""}

    if p.is_dir():
        total_size = 0
        count = 0
        for root, _, files in os.walk(p):
            for fn in files:
                count += 1
                try:
                    total_size += (Path(root) / fn).stat().st_size
                except OSError:
                    pass
        return {
            "path": str(p),
            "name": p.name,
            "exists": True,
            "is_dir": True,
            "size": total_size,
            "size_human": format_bytes(total_size),
            "ext": "folder",
            "meta": f"Folder · {count} file(s)",
        }

    size = p.stat().st_size
    ext = detect_extension(p)
    meta_parts: list[str] = []

    try:
        if ext == "pdf":
            import pymupdf as fitz

            with fitz.open(str(p)) as doc:
                meta_parts.append(f"{len(doc)} page{'s' if len(doc) != 1 else ''}")
                if doc.is_encrypted:
                    meta_parts.append("Encrypted")
        elif ext in {"png", "jpg", "jpeg", "webp", "bmp", "gif", "tiff", "tif", "ico", "heic", "heif", "avif"}:
            try:
                import pillow_heif

                pillow_heif.register_heif_opener()
                pillow_heif.register_avif_opener()
            except Exception:
                pass
            from PIL import Image

            with Image.open(p) as im:
                meta_parts.append(f"{im.width}×{im.height}px")
        elif ext in {"mp4", "mkv", "mov", "webm", "avi", "wmv", "m4v", "flv", "ts", "mp3", "wav", "flac", "m4a", "ogg", "opus", "wma", "aiff", "ac3"}:
            m = probe_media(p)
            if m.get("resolution"):
                meta_parts.append(m["resolution"])
            dur = m.get("duration") or 0.0
            if dur > 0:
                mins, secs = divmod(int(round(dur)), 60)
                hrs, mins = divmod(mins, 60)
                meta_parts.append(f"{hrs}:{mins:02d}:{secs:02d}" if hrs else f"{mins}:{secs:02d}")
    except Exception:
        pass

    return {
        "path": str(p),
        "name": p.name,
        "exists": True,
        "is_dir": False,
        "size": size,
        "size_human": format_bytes(size),
        "ext": ext,
        "meta": " · ".join(meta_parts),
    }
