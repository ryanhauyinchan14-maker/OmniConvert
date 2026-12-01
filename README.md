# OmniConvert

**Ad-free, 100% offline, unlimited-file-size universal Windows desktop file converter.**

Instead of uploading private documents, photos, or multi-gigabyte videos to ad-filled websites with strict MB limits, **OmniConvert** installs once on your Windows desktop like any normal app and does everything privately on your own hardware.

---

## Download for Windows (Installer)

1. Go to the **Releases** page on GitHub (`../../releases/latest`).
2. Download **`OmniConvert-Setup-v1.0.0.exe`** (or `OmniConvert-Setup.exe`).
3. Double-click it to install **OmniConvert** to your Desktop & Start Menu (no admin rights required, clean Windows uninstaller included).

---

## What OmniConvert Can Do (38 Built-In Tools)

Every tool, option, and format inside the app includes a plain-English explanation of what it is and when to use it, plus a searchable **Format Guide ("What is this?")** covering 56 formats.

### 1. PDF Studio (11 Tools)
- **Merge PDFs** — Join multiple PDFs in your chosen order.
- **Split / Extract PDF Pages** — Pull specific pages (e.g. `1-3, 5, 8-end`), burst every page, or split in N-page chunks.
- **Compress PDF** — Light lossless cleanup, Balanced (150 DPI), or Maximum shrink.
- **PDF to Images** — Render PDF pages as crisp PNG, JPG, WebP, or TIFF (72 / 150 / 300 DPI).
- **Images to PDF** — Combine PNG, JPG, iPhone HEIC, WebP, or SVG images into one PDF (Original / A4 / Letter).
- **PDF to Word (.docx)** — Turn PDFs back into editable Word documents.
- **PDF to Text / Markdown / HTML** — Extract clean selectable text, Markdown, or HTML.
- **Rotate / Delete PDF Pages** — Fix sideways scans (90°/180°/270°) and strip unwanted pages.
- **Protect / Unlock PDF** — Lock with AES-256 encryption or unlock a PDF when you know the password.
- **Watermark & Page Numbers** — Stamp diagonal text and/or `Page X of Y` footers.
- **PDF Metadata Viewer & Cleaner** — View and scrub hidden Author/Creator/Software tags.

### 2. Images (5 Tools)
- **Universal Image Converter** — Convert PNG, JPG, WebP, iPhone HEIC/HEIF, AVIF, SVG, TIFF, BMP, GIF, ICO, and PDF.
- **Compress & Resize Images** — Shrink photos with quality slider + 4K/1080p/720p/Thumbnail presets.
- **Strip Photo Metadata (EXIF / GPS)** — Remove hidden GPS coordinates & camera info before sharing.
- **Windows Icon (.ico) Pack Creator** — Generate multi-resolution (16px–256px) `.ico` files.
- **Images to Animated GIF / WebP** — Turn image sequences into smooth looping animations.

### 3. Video (6 Tools — Streaming FFmpeg, Zero Size Limit)
- **Universal Video Converter** — MP4, MKV, MOV, WebM, AVI, WMV, M4V, TS, FLV (including Instant Remux).
- **Compress Video** — Smart quality presets OR aim for an exact Target Size in MB.
- **Extract Audio from Video** — Save soundtracks as MP3, WAV, FLAC, M4A, OGG, or Opus.
- **Trim / Cut Video** — Cut clips cleanly using Start & End timestamps.
- **Remove Audio (Mute Video)** — Instant lossless audio removal.
- **Video to Animated GIF** — Palette-optimized looping GIFs.

### 4. Audio (4 Tools)
- **Universal Audio Converter** — MP3, WAV, FLAC, M4A, OGG, Opus, WMA, AIFF, AC3.
- **Trim Audio Clip** — Cut audio to exact timestamps.
- **Merge / Join Audio Files** — Stitch multiple tracks seamlessly.
- **Normalize Audio Volume** — EBU R128 loudness leveling for quiet voice/video recordings.

### 5. Docs & eBooks (2 Tools)
- **Universal Document Converter** — DOCX, PPTX, Markdown, HTML, RTF, TXT → PDF, DOCX, HTML, MD, TXT.
- **eBook Converter (.epub)** — Convert EPUB ↔ PDF, DOCX, HTML, Markdown, and Plain Text.

### 6. Data & Tables (2 Tools)
- **Spreadsheet & Table Converter** — Excel `.xlsx`, CSV, TSV, JSON, SQLite `.db` ↔ XLSX, CSV, TSV, JSON, HTML, MD, PDF, SQLite.
- **Data & Config Converter** — JSON, YAML, TOML, XML, INI, and CSV with pretty-print/minify.

### 7. Archives (3 Tools)
- **Create Archive** — Pack files & folders into `.zip`, `.7z`, `.tar.gz`, `.tar.bz2`, or `.tar.xz`.
- **Extract Archive** — Safely unpack `.zip`, `.7z`, `.tar*`, `.gz` with zip-slip path traversal protection.
- **Convert Archive Format** — Repack directly between archive formats (e.g. `.7z` → `.zip`).

### 8. Fonts & Utilities (5 Tools)
- **Font Converter** — Convert `.ttf`, `.otf`, `.woff`, `.woff2`.
- **QR Code Generator** — Create offline PNG or vector SVG QR codes for URLs, text, or Wi-Fi.
- **Base64 & Data URI Tool** — Stream-encode/decode files or pasted text.
- **File Checksum & Verifier** — Stream-compute MD5, SHA-1, SHA-256, SHA-512 & verify against expected hashes.
- **Text Encoding & Line Endings** — Convert UTF-8 / UTF-8 BOM / UTF-16 / Windows-1252 and CRLF ↔ LF.

---

## Build from Source (Developers)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Run automated test suite
$env:PYTHONPATH="src"; .\.venv\Scripts\pytest.exe -v

# Launch app in dev mode
.\run_dev.bat

# Build standalone OmniConvert.exe and OmniConvert-Setup.exe
.\.venv\Scripts\python.exe build\build_app.py
.\.venv\Scripts\python.exe build\build_installer.py
```

## Publishing a New GitHub Release

Push a version tag (for example `v1.0.0`) to GitHub and `.github/workflows/release.yml` will automatically run tests, build the Windows installer (`OmniConvert-Setup-v1.0.0.exe`) and portable `.zip`, and publish them to GitHub Releases.
