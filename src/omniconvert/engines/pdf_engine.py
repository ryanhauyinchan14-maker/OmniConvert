"""PDF Studio engine: merge, split, compress, render, images->PDF, DOCX/text export, rotate/delete, security, watermark, metadata."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pymupdf as fitz
from PIL import Image

from ..jobs import Job
from ..utils import parse_page_range, safe_output_path

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    pillow_heif.register_avif_opener()
except Exception:
    pass


def run_pdf_merge(job: Job) -> None:
    if len(job.inputs) < 2:
        raise ValueError("Please add at least 2 PDF files to merge.")
    out_name = (job.options.get("output_name") or "merged").strip() or "merged"
    out_path = safe_output_path(job.inputs[0], job.output_dir, suffix="", new_ext="pdf", stem_override=out_name)

    merged = fitz.open()
    try:
        total = len(job.inputs)
        for idx, p in enumerate(job.inputs, start=1):
            job.check_cancelled()
            job.update((idx - 1) / total * 90, f"Merging {Path(p).name} ({idx}/{total})...")
            with fitz.open(p) as src:
                if src.is_encrypted:
                    raise ValueError(f"'{Path(p).name}' is password-protected. Unlock it first before merging.")
                merged.insert_pdf(src)
        job.update(95, "Saving merged PDF...")
        merged.save(str(out_path), garbage=3, deflate=True)
    finally:
        merged.close()

    job.add_output(out_path)
    job.update(100, f"Merged {len(job.inputs)} PDFs into {out_path.name}")


def run_pdf_split(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    mode = job.options.get("mode", "extract")
    page_range = job.options.get("page_range", "1-end")
    chunk_size = max(1, int(job.options.get("chunk_size") or 5))

    total_files = len(job.inputs)
    for fi, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        with fitz.open(src_path) as doc:
            if doc.is_encrypted:
                raise ValueError(f"'{Path(src_path).name}' is password-protected. Unlock it first.")
            total_pages = len(doc)
            if mode == "extract":
                indices = parse_page_range(page_range, total_pages)
                out_path = safe_output_path(src_path, job.output_dir, suffix="_extracted", new_ext="pdf")
                out_doc = fitz.open()
                try:
                    for pi in indices:
                        out_doc.insert_pdf(doc, from_page=pi, to_page=pi)
                    out_doc.save(str(out_path), garbage=3, deflate=True)
                finally:
                    out_doc.close()
                job.add_output(out_path, f"{len(indices)} page(s)")
            elif mode == "every_page":
                for pi in range(total_pages):
                    job.check_cancelled()
                    out_path = safe_output_path(src_path, job.output_dir, suffix=f"_page_{pi + 1}", new_ext="pdf")
                    out_doc = fitz.open()
                    try:
                        out_doc.insert_pdf(doc, from_page=pi, to_page=pi)
                        out_doc.save(str(out_path), garbage=3, deflate=True)
                    finally:
                        out_doc.close()
                    job.add_output(out_path)
                    job.update(((fi - 1) + (pi + 1) / total_pages) / total_files * 100, f"Splitting page {pi + 1}/{total_pages}...")
            elif mode == "every_n":
                part = 1
                for start in range(0, total_pages, chunk_size):
                    job.check_cancelled()
                    end = min(total_pages - 1, start + chunk_size - 1)
                    out_path = safe_output_path(src_path, job.output_dir, suffix=f"_part_{part}", new_ext="pdf")
                    out_doc = fitz.open()
                    try:
                        out_doc.insert_pdf(doc, from_page=start, to_page=end)
                        out_doc.save(str(out_path), garbage=3, deflate=True)
                    finally:
                        out_doc.close()
                    job.add_output(out_path, f"Pages {start + 1}–{end + 1}")
                    part += 1
                    job.update(((fi - 1) + (end + 1) / total_pages) / total_files * 100, f"Saving part {part - 1}...")
            else:
                raise ValueError(f"Unknown split mode: {mode}")
    job.update(100, f"Created {len(job.outputs)} PDF file(s).")


def run_pdf_compress(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    preset = job.options.get("preset", "balanced")
    total = len(job.inputs)

    for idx, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Compressing {Path(src_path).name}...")
        out_path = safe_output_path(src_path, job.output_dir, suffix="_compressed", new_ext="pdf")

        with fitz.open(src_path) as doc:
            if doc.is_encrypted:
                raise ValueError(f"'{Path(src_path).name}' is encrypted. Unlock it first.")
            if preset in ("balanced", "maximum"):
                dpi_thresh = 150 if preset == "balanced" else 100
                dpi_target = 150 if preset == "balanced" else 96
                quality = 75 if preset == "balanced" else 55
                try:
                    doc.rewrite_images(
                        dpi_threshold=dpi_thresh,
                        dpi_target=dpi_target,
                        quality=quality,
                        lossy=True,
                        lossless=True,
                        bitonal=True,
                        set_to_gray=False,
                    )
                except Exception:
                    pass
            doc.save(str(out_path), garbage=4, deflate=True, clean=True)

        job.add_output(out_path)
    job.update(100, f"Compressed {total} PDF(s).")


def run_pdf_to_images(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    fmt = (job.options.get("format") or "png").lower()
    dpi = int(job.options.get("dpi") or 150)
    page_range = job.options.get("page_range", "all")
    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)

    total_files = len(job.inputs)
    for fi, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        with fitz.open(src_path) as doc:
            if doc.is_encrypted:
                raise ValueError(f"'{Path(src_path).name}' is encrypted. Unlock it first.")
            indices = parse_page_range(page_range, len(doc))
            for idx_pos, pi in enumerate(indices, start=1):
                job.check_cancelled()
                page = doc[pi]
                pix = page.get_pixmap(matrix=mat, alpha=(fmt in ("png", "webp")))
                img_mode = "RGBA" if pix.alpha else "RGB"
                im = Image.frombytes(img_mode, [pix.width, pix.height], pix.samples)
                out_path = safe_output_path(src_path, job.output_dir, suffix=f"_page_{pi + 1}", new_ext=fmt)

                if fmt == "jpg":
                    if im.mode != "RGB":
                        im = im.convert("RGB")
                    im.save(out_path, format="JPEG", quality=92, optimize=True)
                elif fmt == "webp":
                    im.save(out_path, format="WEBP", quality=90)
                elif fmt == "tiff":
                    im.save(out_path, format="TIFF", compression="tiff_deflate")
                else:
                    im.save(out_path, format="PNG", optimize=True)

                job.add_output(out_path)
                job.update(
                    ((fi - 1) + idx_pos / len(indices)) / total_files * 100,
                    f"Rendered page {pi + 1} of {Path(src_path).name}...",
                )
    job.update(100, f"Exported {len(job.outputs)} image(s).")


def _load_image_for_pdf(path: Path) -> Image.Image:
    if path.suffix.lower() == ".svg":
        with fitz.open(str(path)) as svg_doc:
            pix = svg_doc[0].get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=True)
            im = Image.frombytes("RGBA", [pix.width, pix.height], pix.samples)
    else:
        im = Image.open(path)
        im.load()
    if im.mode in ("RGBA", "LA", "P"):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        return bg
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def run_images_to_pdf(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 image file.")
    page_size = job.options.get("page_size", "original")
    add_margin = bool(job.options.get("margin", True))
    out_name = (job.options.get("output_name") or "images_bundle").strip() or "images_bundle"
    out_path = safe_output_path(job.inputs[0], job.output_dir, suffix="", new_ext="pdf", stem_override=out_name)

    page_dims = {
        "a4": (595.28, 841.89),
        "letter": (612.0, 792.0),
    }

    pdf_doc = fitz.open()
    try:
        total = len(job.inputs)
        for idx, p in enumerate(job.inputs, start=1):
            job.check_cancelled()
            job.update((idx - 1) / total * 92, f"Adding {Path(p).name} ({idx}/{total})...")
            im = _load_image_for_pdf(Path(p))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=92)
            img_bytes = buf.getvalue()

            if page_size in page_dims:
                pw, ph = page_dims[page_size]
                # Auto-orient page landscape if image is wider than tall
                if im.width > im.height and pw < ph:
                    pw, ph = ph, pw
                margin = 28.0 if add_margin else 0.0
                page = pdf_doc.new_page(width=pw, height=ph)
                rect = fitz.Rect(margin, margin, pw - margin, ph - margin)
                page.insert_image(rect, stream=img_bytes, keep_proportion=True)
            else:
                # 1 pixel = 0.75 pt (96 DPI equivalent) so pages aren't huge
                pw = max(72.0, im.width * 0.75)
                ph = max(72.0, im.height * 0.75)
                page = pdf_doc.new_page(width=pw, height=ph)
                page.insert_image(fitz.Rect(0, 0, pw, ph), stream=img_bytes)

        pdf_doc.save(str(out_path), garbage=3, deflate=True)
    finally:
        pdf_doc.close()

    job.add_output(out_path)
    job.update(100, f"Created {out_path.name} with {len(job.inputs)} page(s).")


def run_pdf_to_docx(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    from pdf2docx import Converter as Pdf2DocxConverter
    from docx import Document

    total = len(job.inputs)
    for idx, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting {Path(src_path).name} to Word...")
        out_path = safe_output_path(src_path, job.output_dir, suffix="", new_ext="docx")

        try:
            cv = Pdf2DocxConverter(str(src_path))
            try:
                cv.convert(str(out_path))
            finally:
                cv.close()
        except Exception:
            # Clean fallback via PyMuPDF + python-docx
            doc_word = Document()
            with fitz.open(src_path) as pdf:
                if pdf.is_encrypted:
                    raise ValueError(f"'{Path(src_path).name}' is password-protected. Unlock it first.")
                for pi, page in enumerate(pdf):
                    if pi > 0:
                        doc_word.add_page_break()
                    text = page.get_text("text").strip()
                    for para in text.split("\n\n"):
                        cleaned = " ".join(para.splitlines()).strip()
                        if cleaned:
                            doc_word.add_paragraph(cleaned)
            doc_word.save(str(out_path))

        job.add_output(out_path)
    job.update(100, f"Converted {total} PDF(s) to Word (.docx).")


def run_pdf_to_text(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    fmt = (job.options.get("format") or "txt").lower()
    total = len(job.inputs)

    for idx, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Extracting {fmt.upper()} from {Path(src_path).name}...")
        out_path = safe_output_path(src_path, job.output_dir, suffix="", new_ext=fmt)

        with fitz.open(src_path) as doc:
            if doc.is_encrypted:
                raise ValueError(f"'{Path(src_path).name}' is password-protected. Unlock it first.")
            chunks: list[str] = []
            for pi, page in enumerate(doc, start=1):
                if fmt == "html":
                    chunks.append(f"<section class='pdf-page' data-page='{pi}'>\n{page.get_text('html')}\n</section>")
                elif fmt == "md":
                    chunks.append(f"## Page {pi}\n\n{page.get_text('text').strip()}")
                else:
                    chunks.append(f"--- Page {pi} ---\n{page.get_text('text').strip()}")

            if fmt == "html":
                body = "\n<hr>\n".join(chunks)
                content = (
                    "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                    f"<title>{Path(src_path).stem}</title>"
                    "<style>body{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;line-height:1.5;}</style>"
                    f"</head><body>{body}</body></html>"
                )
            else:
                content = "\n\n".join(chunks) + "\n"

        out_path.write_text(content, encoding="utf-8")
        job.add_output(out_path)
    job.update(100, f"Extracted text from {total} PDF(s).")


def run_pdf_organize(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    rotate_deg = int(job.options.get("rotate") or 0)
    rotate_spec = job.options.get("rotate_pages", "all")
    delete_spec = (job.options.get("delete_pages") or "").strip()

    total = len(job.inputs)
    for idx, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Updating {Path(src_path).name}...")
        out_path = safe_output_path(src_path, job.output_dir, suffix="_organized", new_ext="pdf")

        with fitz.open(src_path) as doc:
            if doc.is_encrypted:
                raise ValueError(f"'{Path(src_path).name}' is password-protected. Unlock it first.")
            total_pages = len(doc)
            if rotate_deg in (90, 180, 270):
                rot_indices = parse_page_range(rotate_spec, total_pages)
                for pi in rot_indices:
                    page = doc[pi]
                    page.set_rotation((page.rotation + rotate_deg) % 360)

            if delete_spec:
                del_indices = sorted(set(parse_page_range(delete_spec, total_pages)), reverse=True)
                if len(del_indices) >= total_pages:
                    raise ValueError("Cannot delete every page in the PDF.")
                for pi in del_indices:
                    doc.delete_page(pi)

            doc.save(str(out_path), garbage=3, deflate=True)
        job.add_output(out_path)
    job.update(100, f"Updated {total} PDF(s).")


def run_pdf_security(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    from pypdf import PdfReader, PdfWriter

    mode = job.options.get("mode", "lock")
    password = job.options.get("password") or ""
    if not password:
        raise ValueError("Please enter a password.")

    total = len(job.inputs)
    for idx, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"{'Locking' if mode == 'lock' else 'Unlocking'} {Path(src_path).name}...")
        reader = PdfReader(str(src_path))
        writer = PdfWriter()

        if mode == "unlock":
            if reader.is_encrypted:
                res = reader.decrypt(password)
                if res == 0:
                    raise ValueError(f"Incorrect password for '{Path(src_path).name}'.")
            for page in reader.pages:
                writer.add_page(page)
            out_path = safe_output_path(src_path, job.output_dir, suffix="_unlocked", new_ext="pdf")
        else:
            if reader.is_encrypted:
                raise ValueError(f"'{Path(src_path).name}' is already encrypted.")
            for page in reader.pages:
                writer.add_page(page)
            writer.encrypt(password, algorithm="AES-256")
            out_path = safe_output_path(src_path, job.output_dir, suffix="_protected", new_ext="pdf")

        with open(out_path, "wb") as f:
            writer.write(f)
        job.add_output(out_path)
    job.update(100, f"{'Protected' if mode == 'lock' else 'Unlocked'} {total} PDF(s).")


def run_pdf_watermark(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    wm_text = (job.options.get("watermark_text") or "").strip()
    opacity = max(5, min(85, int(job.options.get("opacity") or 20))) / 100.0
    add_numbers = bool(job.options.get("add_page_numbers", True))

    if not wm_text and not add_numbers:
        raise ValueError("Enter watermark text or enable page numbers.")

    total = len(job.inputs)
    for idx, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Stamping {Path(src_path).name}...")
        out_path = safe_output_path(src_path, job.output_dir, suffix="_stamped", new_ext="pdf")

        with fitz.open(src_path) as doc:
            if doc.is_encrypted:
                raise ValueError(f"'{Path(src_path).name}' is password-protected. Unlock it first.")
            total_pages = len(doc)
            for pi, page in enumerate(doc, start=1):
                rect = page.rect
                if wm_text:
                    # Subtle diagonal watermark centered across page
                    fontsize = max(24, min(64, rect.width * 0.085))
                    box = fitz.Rect(rect.width * 0.1, rect.height * 0.35, rect.width * 0.9, rect.height * 0.65)
                    try:
                        page.insert_textbox(
                            box,
                            wm_text,
                            fontsize=fontsize,
                            fontname="helv",
                            color=(0.45, 0.45, 0.50),
                            fill_opacity=opacity,
                            align=fitz.TEXT_ALIGN_CENTER,
                            rotate=45,
                        )
                    except Exception:
                        # Fallback without rotate if font/box aspect rejects 45 deg
                        page.insert_textbox(
                            box,
                            wm_text,
                            fontsize=fontsize,
                            fontname="helv",
                            color=(0.45, 0.45, 0.50),
                            fill_opacity=opacity,
                            align=fitz.TEXT_ALIGN_CENTER,
                        )
                if add_numbers:
                    label = f"Page {pi} of {total_pages}"
                    footer = fitz.Rect(0, rect.height - 28, rect.width, rect.height - 8)
                    page.insert_textbox(
                        footer,
                        label,
                        fontsize=10,
                        fontname="helv",
                        color=(0.35, 0.35, 0.40),
                        align=fitz.TEXT_ALIGN_CENTER,
                    )
            doc.save(str(out_path), garbage=3, deflate=True)
        job.add_output(out_path)
    job.update(100, f"Stamped {total} PDF(s).")


def run_pdf_metadata(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 PDF file.")
    action = job.options.get("action", "strip")
    lines: list[str] = []

    total = len(job.inputs)
    for idx, src_path in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Inspecting {Path(src_path).name}...")
        with fitz.open(src_path) as doc:
            meta: dict[str, Any] = doc.metadata or {}
            lines.append(f"=== {Path(src_path).name} ({len(doc)} pages) ===")
            non_empty = {k: v for k, v in meta.items() if v}
            if non_empty:
                for k, v in non_empty.items():
                    lines.append(f"  {k}: {v}")
            else:
                lines.append("  (No metadata tags found)")

            if action == "strip":
                if doc.is_encrypted:
                    raise ValueError(f"'{Path(src_path).name}' is encrypted. Unlock it first.")
                doc.set_metadata({})
                try:
                    doc.del_xml_metadata()
                except Exception:
                    pass
                out_path = safe_output_path(src_path, job.output_dir, suffix="_clean", new_ext="pdf")
                doc.save(str(out_path), garbage=4, deflate=True, clean=True)
                job.add_output(out_path)
                lines.append(f"  -> Saved privacy-cleaned copy: {out_path.name}")
            lines.append("")

    job.summary_text = "\n".join(lines).strip()
    job.update(100, "Metadata inspection complete." if action == "view" else f"Cleaned metadata from {total} PDF(s).")
