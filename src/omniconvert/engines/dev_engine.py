"""Fonts & Developer Utilities engine: TTF/OTF/WOFF/WOFF2, QR PNG/SVG, Base64, File Hash, Text Encoding."""
from __future__ import annotations

import base64
import hashlib
import mimetypes
import re
from pathlib import Path

import qrcode
import qrcode.image.svg
from fontTools.ttLib import TTFont

from ..jobs import Job
from ..utils import format_bytes, inspect_file, safe_output_path

_HASH_CHUNK = 1024 * 1024


def run_font_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 font file (.ttf, .otf, .woff, .woff2).")
    fmt = (job.options.get("format") or "woff2").lower()

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting {Path(src).name} to {fmt.upper()}...")
        font = TTFont(str(src))
        try:
            is_cff = "CFF " in font or "CFF2" in font
            if fmt == "ttf" and is_cff:
                raise ValueError(
                    f"'{Path(src).name}' uses PostScript CFF outlines (OpenType). "
                    "Convert it to OTF (for desktop install), WOFF, or WOFF2 instead."
                )
            if fmt == "otf" and not is_cff:
                raise ValueError(
                    f"'{Path(src).name}' uses TrueType quadratic outlines. "
                    "Convert it to TTF (for desktop install), WOFF, or WOFF2 instead."
                )

            if fmt in ("ttf", "otf"):
                font.flavor = None
            elif fmt == "woff":
                font.flavor = "woff"
            elif fmt == "woff2":
                font.flavor = "woff2"
            else:
                raise ValueError(f"Unsupported target font format: {fmt}")

            out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
            font.save(str(out_path))
            job.add_output(out_path)
        finally:
            font.close()

    job.update(100, f"Converted {total} font(s) to {fmt.upper()}.")


def run_qr_generate(job: Job) -> None:
    payload = (job.text_input or "").strip()
    if not payload:
        raise ValueError("Please enter text, a URL, or a Wi-Fi string to encode into a QR code.")
    fmt = (job.options.get("format") or "png").lower()
    box_size = max(4, min(40, int(job.options.get("box_size") or 12)))
    ec_map = {
        "L": qrcode.constants.ERROR_CORRECT_L,
        "M": qrcode.constants.ERROR_CORRECT_M,
        "Q": qrcode.constants.ERROR_CORRECT_Q,
        "H": qrcode.constants.ERROR_CORRECT_H,
    }
    ec = ec_map.get((job.options.get("error_correction") or "M").upper(), qrcode.constants.ERROR_CORRECT_M)
    out_name = (job.options.get("output_name") or "qrcode").strip() or "qrcode"
    base_dir = Path(job.output_dir) if job.output_dir else Path.home() / "Downloads"
    out_path = safe_output_path(base_dir / f"{out_name}.{fmt}", base_dir, suffix="", new_ext=fmt, stem_override=out_name)

    qr = qrcode.QRCode(error_correction=ec, box_size=box_size, border=4)
    qr.add_data(payload)
    qr.make(fit=True)

    if fmt == "svg":
        img = qr.make_image(image_factory=qrcode.image.svg.SvgPathImage)
        img.save(str(out_path))
    else:
        img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
        img.save(str(out_path), format="PNG")

    job.add_output(out_path)
    job.update(100, f"Generated QR code {out_path.name}.")


def run_base64_tool(job: Job) -> None:
    mode = job.options.get("mode", "encode")
    decode_ext = (job.options.get("decode_ext") or "bin").strip().lstrip(".") or "bin"
    text_in = (job.text_input or "").strip()

    if mode in ("encode", "data_uri"):
        if job.inputs:
            src = Path(job.inputs[0])
            size = src.stat().st_size
            b64_chunks: list[str] = []
            read_so_far = 0
            # Read multiples of 3 bytes (3 * 256 KB = 768 KB) so intermediate base64 chunks never pad early
            chunk_sz = 3 * 256 * 1024
            with open(src, "rb") as f:
                while True:
                    job.check_cancelled()
                    chunk = f.read(chunk_sz)
                    if not chunk:
                        break
                    b64_chunks.append(base64.b64encode(chunk).decode("ascii"))
                    read_so_far += len(chunk)
                    if size > 0:
                        job.update(read_so_far / size * 90, f"Encoding {src.name}...")
            encoded = "".join(b64_chunks)
            if mode == "data_uri":
                mime, _ = mimetypes.guess_type(str(src))
                encoded = f"data:{mime or 'application/octet-stream'};base64,{encoded}"
            out_path = safe_output_path(src, job.output_dir, suffix="_b64", new_ext="txt")
            out_path.write_text(encoded, encoding="utf-8")
            job.add_output(out_path)
            if len(encoded) <= 8000:
                job.summary_text = encoded
            else:
                job.summary_text = encoded[:1200] + f"\n\n... ({len(encoded):,} characters total; saved to {out_path.name})"
            job.update(100, f"Encoded {src.name} to Base64.")
        elif text_in:
            encoded = base64.b64encode(text_in.encode("utf-8")).decode("ascii")
            if mode == "data_uri":
                encoded = f"data:text/plain;charset=utf-8;base64,{encoded}"
            base_dir = Path(job.output_dir) if job.output_dir else Path.home() / "Downloads"
            out_path = safe_output_path(base_dir / "base64_encoded.txt", base_dir, suffix="", new_ext="txt", stem_override="base64_encoded")
            out_path.write_text(encoded, encoding="utf-8")
            job.add_output(out_path)
            job.summary_text = encoded
            job.update(100, "Encoded text to Base64.")
        else:
            raise ValueError("Add a file or paste text to encode.")
        return

    # Decode mode
    if job.inputs:
        src = Path(job.inputs[0])
        raw_b64 = src.read_text(encoding="utf-8", errors="replace").strip()
        base_for_out = src
    elif text_in:
        raw_b64 = text_in
        base_dir = Path(job.output_dir) if job.output_dir else Path.home() / "Downloads"
        base_for_out = base_dir / "decoded"
    else:
        raise ValueError("Add a Base64 text file or paste a Base64 string to decode.")

    m = re.match(r"^data:([^;,]+)(?:;[^,]*)?,(.*)$", raw_b64, flags=re.DOTALL | re.IGNORECASE)
    if m:
        mime = m.group(1).strip().lower()
        raw_b64 = m.group(2)
        guessed = mimetypes.guess_extension(mime)
        if guessed:
            decode_ext = guessed.lstrip(".")

    cleaned = re.sub(r"\s+", "", raw_b64)
    try:
        raw_bytes = base64.b64decode(cleaned, validate=True)
    except Exception:
        # Retry forgivingly for URL-safe base64
        raw_bytes = base64.urlsafe_b64decode(cleaned + "=" * (-len(cleaned) % 4))

    out_path = safe_output_path(base_for_out, job.output_dir, suffix="_decoded", new_ext=decode_ext)
    out_path.write_bytes(raw_bytes)
    job.add_output(out_path)
    try:
        preview = raw_bytes.decode("utf-8")
        if len(preview) <= 4000 and all(ch.isprintable() or ch in "\r\n\t" for ch in preview):
            job.summary_text = preview
    except UnicodeDecodeError:
        pass
    job.update(100, f"Decoded {format_bytes(len(raw_bytes))} into {out_path.name}.")


def run_file_hash(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 file to hash.")
    expected = (job.options.get("expected_hash") or "").strip().lower()
    lines: list[str] = []

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        p = Path(src)
        size = p.stat().st_size
        md5 = hashlib.md5()
        sha1 = hashlib.sha1()
        sha256 = hashlib.sha256()
        sha512 = hashlib.sha512()

        read_bytes = 0
        with open(p, "rb") as f:
            while True:
                job.check_cancelled()
                chunk = f.read(_HASH_CHUNK)
                if not chunk:
                    break
                md5.update(chunk)
                sha1.update(chunk)
                sha256.update(chunk)
                sha512.update(chunk)
                read_bytes += len(chunk)
                if size > 0:
                    pct = ((idx - 1) + read_bytes / size) / total * 100
                    job.update(pct, f"Hashing {p.name}...")

        digests = {
            "MD5": md5.hexdigest(),
            "SHA-1": sha1.hexdigest(),
            "SHA-256": sha256.hexdigest(),
            "SHA-512": sha512.hexdigest(),
        }
        info = inspect_file(p)
        lines.append(f"=== {p.name} ({info.get('size_human')}) ===")
        if info.get("meta"):
            lines.append(f"  Details : {info['meta']}")
        for alg, val in digests.items():
            lines.append(f"  {alg:<8}: {val}")
        if expected:
            matched = [alg for alg, val in digests.items() if val.lower() == expected]
            if matched:
                lines.append(f"  Verify  : MATCH ({matched[0]})")
            else:
                lines.append("  Verify  : MISMATCH (does not match expected hash)")
        lines.append("")

    job.summary_text = "\n".join(lines).strip()
    job.update(100, f"Computed hashes for {total} file(s).")


def run_text_encoding(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 text file.")
    target_enc = job.options.get("encoding", "utf-8")
    line_endings = job.options.get("line_endings", "keep")

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting encoding of {Path(src).name}...")
        raw_bytes = Path(src).read_bytes()
        text: str | None = None
        for enc in ("utf-8-sig", "utf-16", "utf-8", "cp1252", "latin-1"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw_bytes.decode("utf-8", errors="replace")

        if line_endings == "lf":
            text = text.replace("\r\n", "\n").replace("\r", "\n")
        elif line_endings == "crlf":
            text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")

        out_path = safe_output_path(src, job.output_dir, suffix=f"_{target_enc}", new_ext=Path(src).suffix.lstrip(".") or "txt")
        encoded_bytes = text.encode(target_enc, errors="replace")
        out_path.write_bytes(encoded_bytes)
        job.add_output(out_path)
    job.update(100, f"Converted {total} text file(s) to {target_enc}.")
