"""Comprehensive end-to-end tests for OmniConvert catalog, utilities, and all 7 converter engines."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from omniconvert.catalog import CATEGORIES, FORMAT_GUIDE, TOOLS
from omniconvert.engines import ENGINE_REGISTRY, dispatch_job
from omniconvert.jobs import Job
from omniconvert.utils import get_ffmpeg_exe, safe_extract_path, windows_subprocess_kwargs


def _run_tool(tool_id: str, inputs: list[Path], out_dir: Path, options: dict | None = None, text_input: str = "") -> Job:
    job = Job(
        id="test",
        tool_id=tool_id,
        tool_name=tool_id,
        inputs=[str(p) for p in inputs],
        options=options or {},
        output_dir=str(out_dir),
        text_input=text_input,
    )
    dispatch_job(job)
    return job


def _make_pdf(path: Path, text: str = "Hello OmniConvert", pages: int = 2) -> Path:
    import pymupdf as fitz

    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"{text} - Page {i + 1}")
    doc.save(str(path))
    doc.close()
    return path


def _make_image(path: Path, size: tuple[int, int] = (120, 80), color: tuple[int, int, int, int] = (80, 120, 240, 255)) -> Path:
    im = Image.new("RGBA", size, color)
    im.save(path)
    return path


def _make_synthetic_media(tmp_path: Path) -> tuple[Path, Path]:
    ffmpeg = get_ffmpeg_exe()
    mp4 = tmp_path / "sample.mp4"
    wav = tmp_path / "sample.wav"
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "lavfi", "-i", "testsrc=duration=1.2:size=320x240:rate=15",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1.2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            str(mp4),
        ],
        check=True,
        capture_output=True,
        **windows_subprocess_kwargs(),
    )
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "sine=frequency=523:duration=1.0", str(wav)],
        check=True,
        capture_output=True,
        **windows_subprocess_kwargs(),
    )
    return mp4, wav


def test_catalog_and_descriptions_complete():
    assert len(CATEGORIES) == 8
    assert len(TOOLS) == 38
    assert len(FORMAT_GUIDE) >= 50
    for cat in CATEGORIES:
        assert cat["name"].strip()
        assert cat["tagline"].strip()
    for tool in TOOLS:
        assert tool["id"] in ENGINE_REGISTRY, f"Missing engine for {tool['id']}"
        assert tool["short_desc"].strip()
        assert tool["long_desc"].strip()
        assert tool["when_to_use"].strip()
        for opt in tool.get("options", []):
            assert opt["label"].strip()
            assert opt["help"].strip()
    for ext, info in FORMAT_GUIDE.items():
        assert info["name"].strip(), ext
        assert info["summary"].strip(), ext
        assert info["best_for"].strip(), ext
        assert info["tradeoffs"].strip(), ext


def test_bundled_ffmpeg_is_modern():
    exe = get_ffmpeg_exe()
    assert "imageio_ffmpeg" in exe.lower()
    out = subprocess.check_output([exe, "-version"], text=True, **windows_subprocess_kwargs())
    assert "2013" not in out.splitlines()[0]


def test_pdf_suite(tmp_path: Path):
    p1 = _make_pdf(tmp_path / "a.pdf", "Doc A", pages=2)
    p2 = _make_pdf(tmp_path / "b.pdf", "Doc B", pages=2)
    out_dir = tmp_path / "out"

    # Merge
    j_merge = _run_tool("pdf_merge", [p1, p2], out_dir, {"output_name": "combined"})
    merged = Path(j_merge.outputs[0]["path"])
    assert merged.exists()

    # Split extract
    j_split = _run_tool("pdf_split", [merged], out_dir, {"mode": "extract", "page_range": "1, 3-4"})
    assert Path(j_split.outputs[0]["path"]).exists()

    # Compress
    j_comp = _run_tool("pdf_compress", [merged], out_dir, {"preset": "balanced"})
    assert Path(j_comp.outputs[0]["path"]).exists()

    # PDF -> Images
    j_img = _run_tool("pdf_to_images", [p1], out_dir, {"format": "png", "dpi": "72", "page_range": "all"})
    assert len(j_img.outputs) == 2

    # Images -> PDF (including SVG)
    img1 = _make_image(tmp_path / "pic.png")
    svg = tmp_path / "vec.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64"><rect width="64" height="64" fill="#6366f1"/></svg>', encoding="utf-8")
    j_i2p = _run_tool("images_to_pdf", [img1, svg], out_dir, {"page_size": "a4", "margin": True, "output_name": "pics"})
    assert Path(j_i2p.outputs[0]["path"]).exists()

    # PDF -> DOCX & Text/MD/HTML
    j_docx = _run_tool("pdf_to_docx", [p1], out_dir)
    assert Path(j_docx.outputs[0]["path"]).suffix == ".docx"
    for fmt in ("txt", "md", "html"):
        j_txt = _run_tool("pdf_to_text", [p1], out_dir, {"format": fmt})
        assert Path(j_txt.outputs[0]["path"]).exists()

    # Organize (rotate + delete)
    j_org = _run_tool("pdf_organize", [merged], out_dir, {"rotate": "90", "rotate_pages": "1", "delete_pages": "4"})
    assert Path(j_org.outputs[0]["path"]).exists()

    # Protect + Unlock roundtrip
    j_lock = _run_tool("pdf_security", [p1], out_dir, {"mode": "lock", "password": "secret123"})
    locked = Path(j_lock.outputs[0]["path"])
    j_unlock = _run_tool("pdf_security", [locked], out_dir, {"mode": "unlock", "password": "secret123"})
    assert Path(j_unlock.outputs[0]["path"]).exists()

    # Watermark & metadata strip
    j_wm = _run_tool("pdf_watermark", [p1], out_dir, {"watermark_text": "DRAFT", "opacity": 25, "add_page_numbers": True})
    assert Path(j_wm.outputs[0]["path"]).exists()
    j_meta = _run_tool("pdf_metadata", [p1], out_dir, {"action": "strip"})
    assert Path(j_meta.outputs[0]["path"]).exists()
    assert "===" in j_meta.summary_text


def test_image_suite(tmp_path: Path):
    out_dir = tmp_path / "out"
    png = _make_image(tmp_path / "logo.png", (160, 120))
    svg = tmp_path / "icon.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><circle cx="40" cy="40" r="35" fill="#0ea5e9"/></svg>', encoding="utf-8")

    for fmt in ("jpg", "webp", "bmp", "tiff", "ico", "pdf"):
        j = _run_tool("image_convert", [png], out_dir, {"format": fmt, "quality": 85, "max_width": 100})
        assert Path(j.outputs[0]["path"]).exists()

    j_svg = _run_tool("image_convert", [svg], out_dir, {"format": "png"})
    assert Path(j_svg.outputs[0]["path"]).exists()

    assert Path(_run_tool("image_compress", [png], out_dir, {"resolution_preset": "512", "quality": 75, "output_format": "webp"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("image_strip_exif", [png], out_dir).outputs[0]["path"]).exists()
    assert Path(_run_tool("image_to_ico", [svg], out_dir).outputs[0]["path"]).exists()

    png2 = _make_image(tmp_path / "frame2.png", (160, 120), (200, 80, 100, 255))
    j_gif = _run_tool("images_to_gif", [png, png2], out_dir, {"format": "gif", "fps": 2, "max_width": 120})
    assert Path(j_gif.outputs[0]["path"]).exists()


def test_video_and_audio_suite(tmp_path: Path):
    mp4, wav = _make_synthetic_media(tmp_path)
    out_dir = tmp_path / "out"

    assert Path(_run_tool("video_convert", [mp4], out_dir, {"format": "mkv", "quality": "remux"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("video_convert", [mp4], out_dir, {"format": "webm", "quality": "small", "resolution": "480"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("video_compress", [mp4], out_dir, {"mode": "preset", "preset": "medium"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("video_compress", [mp4], out_dir, {"mode": "target_mb", "target_mb": 1}).outputs[0]["path"]).exists()
    assert Path(_run_tool("video_extract_audio", [mp4], out_dir, {"format": "mp3"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("video_trim", [mp4], out_dir, {"start": "0", "end": "0.6", "accurate": True}).outputs[0]["path"]).exists()
    assert Path(_run_tool("video_mute", [mp4], out_dir).outputs[0]["path"]).exists()
    assert Path(_run_tool("video_to_gif", [mp4], out_dir, {"start": "0", "duration": 1, "fps": 8, "width": 160}).outputs[0]["path"]).exists()

    for afmt in ("mp3", "flac", "ogg", "opus", "m4a"):
        assert Path(_run_tool("audio_convert", [wav], out_dir, {"format": afmt, "bitrate": "128k"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("audio_trim", [wav], out_dir, {"start": "0", "end": "0.5"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("audio_merge", [wav, wav], out_dir, {"format": "mp3", "output_name": "joined"}).outputs[0]["path"]).exists()
    assert Path(_run_tool("audio_normalize", [wav], out_dir, {"target_lufs": "-16"}).outputs[0]["path"]).exists()


def test_documents_and_ebooks_suite(tmp_path: Path):
    from pptx import Presentation

    out_dir = tmp_path / "out"
    md = tmp_path / "notes.md"
    md.write_text("# Chapter One\n\nHello **world** & <safe> text.\n\n- Item A\n- Item B\n", encoding="utf-8")

    for fmt in ("pdf", "docx", "html", "txt"):
        assert Path(_run_tool("doc_convert", [md], out_dir, {"format": fmt}).outputs[0]["path"]).exists()

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Demo Slide"
    prs.save(str(tmp_path / "deck.pptx"))
    assert Path(_run_tool("doc_convert", [tmp_path / "deck.pptx"], out_dir, {"format": "md"}).outputs[0]["path"]).exists()

    j_epub = _run_tool("ebook_convert", [md], out_dir, {"format": "epub", "book_title": "Test Book"})
    epub_file = Path(j_epub.outputs[0]["path"])
    assert epub_file.exists()
    assert Path(_run_tool("ebook_convert", [epub_file], out_dir, {"format": "pdf"}).outputs[0]["path"]).exists()


def test_spreadsheets_and_data_suite(tmp_path: Path):
    out_dir = tmp_path / "out"
    csv_file = tmp_path / "sales.csv"
    csv_file.write_text("name,amount\nWidget,12\nGadget,25\n", encoding="utf-8")

    for fmt in ("xlsx", "json", "html", "md", "pdf", "sqlite"):
        j = _run_tool("spreadsheet_convert", [csv_file], out_dir, {"format": fmt})
        assert Path(j.outputs[0]["path"]).exists()

    db = out_dir / "sales.sqlite"
    assert Path(_run_tool("spreadsheet_convert", [db], out_dir, {"format": "csv"}).outputs[0]["path"]).exists()

    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"app": {"name": "Omni", "port": 8080}}), encoding="utf-8")
    yaml_out = Path(_run_tool("data_convert", [cfg], out_dir, {"format": "yaml", "pretty": True}).outputs[0]["path"])
    toml_out = Path(_run_tool("data_convert", [yaml_out], out_dir, {"format": "toml"}).outputs[0]["path"])
    xml_out = Path(_run_tool("data_convert", [toml_out], out_dir, {"format": "xml"}).outputs[0]["path"])
    ini_out = Path(_run_tool("data_convert", [cfg], out_dir, {"format": "ini"}).outputs[0]["path"])
    assert all(p.exists() for p in (yaml_out, toml_out, xml_out, ini_out))


def test_archives_and_zipslip_protection(tmp_path: Path):
    out_dir = tmp_path / "out"
    folder = tmp_path / "bundle"
    folder.mkdir()
    (folder / "hello.txt").write_text("hi", encoding="utf-8")

    j_zip = _run_tool("archive_create", [folder], out_dir, {"format": "zip", "archive_name": "pack"})
    zip_path = Path(j_zip.outputs[0]["path"])
    assert zip_path.exists()

    j_repack = _run_tool("archive_repack", [zip_path], out_dir, {"format": "7z"})
    sz_path = Path(j_repack.outputs[0]["path"])
    assert sz_path.exists()

    j_ext = _run_tool("archive_extract", [sz_path], out_dir)
    assert (Path(j_ext.outputs[0]["path"]) / "bundle" / "hello.txt").exists()

    with pytest.raises(ValueError):
        safe_extract_path(out_dir, "../../evil.txt")

    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.txt", "nope")
    with pytest.raises(ValueError):
        _run_tool("archive_extract", [bad_zip], out_dir)


def test_dev_fonts_qr_base64_hash_encoding(tmp_path: Path):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    out_dir = tmp_path / "out"

    # Minimal valid TTF font -> WOFF -> WOFF2
    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "A"])
    fb.setupCharacterMap({65: "A"})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 500))
    pen.lineTo((500, 500))
    pen.lineTo((500, 0))
    pen.closePath()
    glyph = pen.glyph()
    fb.setupGlyf({".notdef": glyph, "A": glyph})
    fb.setupHorizontalMetrics({".notdef": (500, 0), "A": (500, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Test", "styleName": "Regular"})
    fb.setupOS2()
    fb.setupPost()
    ttf = tmp_path / "test.ttf"
    fb.save(str(ttf))

    woff = Path(_run_tool("font_convert", [ttf], out_dir, {"format": "woff"}).outputs[0]["path"])
    woff2 = Path(_run_tool("font_convert", [woff], out_dir, {"format": "woff2"}).outputs[0]["path"])
    assert woff.exists() and woff2.exists()

    # QR PNG & SVG
    assert Path(_run_tool("qr_generate", [], out_dir, {"format": "png", "output_name": "qr1"}, text_input="https://github.com").outputs[0]["path"]).exists()
    assert Path(_run_tool("qr_generate", [], out_dir, {"format": "svg", "output_name": "qr2"}, text_input="WIFI:T:WPA;S:Test;P:1234;;").outputs[0]["path"]).exists()

    # Base64 roundtrip
    src_txt = tmp_path / "msg.txt"
    src_txt.write_text("OmniConvert rocks!", encoding="utf-8")
    b64_job = _run_tool("base64_tool", [src_txt], out_dir, {"mode": "data_uri"})
    b64_file = Path(b64_job.outputs[0]["path"])
    dec_job = _run_tool("base64_tool", [b64_file], out_dir, {"mode": "decode"})
    assert Path(dec_job.outputs[0]["path"]).read_text(encoding="utf-8") == "OmniConvert rocks!"

    # Hash & verify
    h_job = _run_tool("file_hash", [src_txt], out_dir, {})
    assert "SHA-256" in h_job.summary_text
    sha256_val = [ln.split(":", 1)[1].strip() for ln in h_job.summary_text.splitlines() if "SHA-256" in ln][0]
    h_match = _run_tool("file_hash", [src_txt], out_dir, {"expected_hash": sha256_val})
    assert "MATCH" in h_match.summary_text

    # Text encoding & CRLF
    enc_job = _run_tool("text_encoding", [src_txt], out_dir, {"encoding": "utf-16", "line_endings": "crlf"})
    assert Path(enc_job.outputs[0]["path"]).exists()


def test_prefs_pin_and_theme_and_bootstrap(tmp_path: Path):
    from omniconvert import prefs
    from omniconvert.api import DesktopAPI

    prefs_path = tmp_path / "prefs.json"
    assert prefs.get_pinned_tools(prefs_path) == []

    # Pin preserves order
    p1 = prefs.toggle_pin("pdf_merge", prefs_path)
    assert p1 == ["pdf_merge"]
    p2 = prefs.toggle_pin("image_convert", prefs_path)
    assert p2 == ["pdf_merge", "image_convert"]
    assert prefs.get_pinned_tools(prefs_path) == ["pdf_merge", "image_convert"]

    # Unpin removes cleanly while preserving remaining order
    p3 = prefs.toggle_pin("pdf_merge", prefs_path)
    assert p3 == ["image_convert"]

    # Invalid tool ID rejected
    with pytest.raises(ValueError):
        prefs.toggle_pin("nonexistent_tool", prefs_path)

    # Theme persistence
    assert prefs.set_theme("light", prefs_path) == "light"
    assert prefs.load_prefs(prefs_path)["theme"] == "light"

    # Bootstrap payload shape
    boot = DesktopAPI().get_bootstrap()
    assert isinstance(boot["pinned"], list)
    assert boot["theme"] in ("dark", "light")
    assert "build_id" in boot["app"]
    assert len(boot["tools"]) == 38
    assert len(boot["formats"]) >= 50


def test_updater_and_job_running_guard(tmp_path: Path):
    import threading
    from omniconvert.jobs import JobManager
    from omniconvert.updater import build_local_swap_script, check_for_update, is_newer_version

    assert is_newer_version("1.1.0", "1.0.0") is True
    assert is_newer_version("v1.2.0", "1.1.0") is True
    assert is_newer_version("1.1.0", "1.1.0") is False
    assert is_newer_version("1.0.9", "1.1.0") is False

    installed_dir = tmp_path / "installed"
    installed_dir.mkdir()
    (installed_dir / "OmniConvert.exe").write_bytes(b"old")

    src_dir = tmp_path / "new_dist"
    src_dir.mkdir()
    (src_dir / "OmniConvert.exe").write_bytes(b"new")

    manifest = tmp_path / "update.json"
    (installed_dir / "update_config.json").write_text(
        json.dumps({"local_manifest": str(manifest), "github_repo": ""}),
        encoding="utf-8",
    )
    override_file = tmp_path / "no_override.json"

    # Newer build detected
    manifest.write_text(
        json.dumps({
            "version": "1.1.0",
            "build_id": "20261201-180000",
            "notes": "Pinning + 1-click update",
            "app_dir": str(src_dir),
        }),
        encoding="utf-8",
    )
    res = check_for_update("1.0.0", "20261201-170000", app_dir=installed_dir, override_path=override_file)
    assert res["available"] is True
    assert res["channel"] == "local"
    assert res["version"] == "1.1.0"
    assert res["notes"] == "Pinning + 1-click update"

    # Same build_id -> not available
    res_same = check_for_update("1.1.0", "20261201-180000", app_dir=installed_dir, override_path=override_file)
    assert res_same["available"] is False

    # Self-update guard when source_app_dir == current_app_dir
    manifest.write_text(
        json.dumps({
            "version": "1.2.0",
            "build_id": "20261201-190000",
            "notes": "Self",
            "app_dir": str(installed_dir),
        }),
        encoding="utf-8",
    )
    res_self = check_for_update("1.1.0", "20261201-180000", app_dir=installed_dir, override_path=override_file)
    assert res_self["available"] is False

    # Swap script safety checks
    script = build_local_swap_script(src_dir, installed_dir, 12345, "1.1.0", tmp_path / "update.log")
    assert "robocopy" in script
    assert "/MIR" in script
    assert "/XF uninstall.ps1 Uninstall.cmd unins000.exe unins000.dat" in script
    assert "Wait-Process -Id 12345" in script
    assert "OmniConvert.exe" in script

    # Running job guard
    gate = threading.Event()
    started = threading.Event()

    def _slow_runner(job):
        started.set()
        gate.wait(timeout=3)

    jm = JobManager(_slow_runner)
    assert jm.has_running_jobs() is False
    sample = tmp_path / "a.txt"
    sample.write_text("hi", encoding="utf-8")
    jm.start_job("file_hash", [str(sample)])
    started.wait(timeout=2)
    assert jm.has_running_jobs() is True
    gate.set()


def test_setup_wizard_class_methods():
    import importlib.util

    wizard_path = ROOT / "installer" / "setup_wizard.py"
    spec = importlib.util.spec_from_file_location("setup_wizard", wizard_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    for attr in ("_browse_dir", "_start_install", "_run_install", "_finish_success", "_finish_error"):
        assert callable(getattr(mod.SetupApp, attr, None)), f"Missing SetupApp.{attr}"
    assert callable(getattr(mod, "_perform_install", None))
