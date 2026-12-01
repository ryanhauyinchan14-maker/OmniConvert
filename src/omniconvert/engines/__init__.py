"""Converter engine registry dispatching every catalog tool ID to its implementation."""
from __future__ import annotations

from typing import Callable

from ..jobs import Job
from .archive_engine import run_archive_create, run_archive_extract, run_archive_repack
from .data_engine import run_data_convert, run_spreadsheet_convert
from .dev_engine import (
    run_base64_tool,
    run_file_hash,
    run_font_convert,
    run_qr_generate,
    run_text_encoding,
)
from .document_engine import run_doc_convert, run_ebook_convert
from .image_engine import (
    run_image_compress,
    run_image_convert,
    run_image_strip_exif,
    run_image_to_ico,
    run_images_to_gif,
)
from .media_engine import (
    run_audio_convert,
    run_audio_merge,
    run_audio_normalize,
    run_audio_trim,
    run_video_compress,
    run_video_convert,
    run_video_extract_audio,
    run_video_mute,
    run_video_to_gif,
    run_video_trim,
)
from .pdf_engine import (
    run_images_to_pdf,
    run_pdf_compress,
    run_pdf_merge,
    run_pdf_metadata,
    run_pdf_organize,
    run_pdf_security,
    run_pdf_split,
    run_pdf_to_docx,
    run_pdf_to_images,
    run_pdf_to_text,
    run_pdf_watermark,
)

ENGINE_REGISTRY: dict[str, Callable[[Job], None]] = {
    "pdf_merge": run_pdf_merge,
    "pdf_split": run_pdf_split,
    "pdf_compress": run_pdf_compress,
    "pdf_to_images": run_pdf_to_images,
    "images_to_pdf": run_images_to_pdf,
    "pdf_to_docx": run_pdf_to_docx,
    "pdf_to_text": run_pdf_to_text,
    "pdf_organize": run_pdf_organize,
    "pdf_security": run_pdf_security,
    "pdf_watermark": run_pdf_watermark,
    "pdf_metadata": run_pdf_metadata,
    "image_convert": run_image_convert,
    "image_compress": run_image_compress,
    "image_strip_exif": run_image_strip_exif,
    "image_to_ico": run_image_to_ico,
    "images_to_gif": run_images_to_gif,
    "video_convert": run_video_convert,
    "video_compress": run_video_compress,
    "video_extract_audio": run_video_extract_audio,
    "video_trim": run_video_trim,
    "video_mute": run_video_mute,
    "video_to_gif": run_video_to_gif,
    "audio_convert": run_audio_convert,
    "audio_trim": run_audio_trim,
    "audio_merge": run_audio_merge,
    "audio_normalize": run_audio_normalize,
    "doc_convert": run_doc_convert,
    "ebook_convert": run_ebook_convert,
    "spreadsheet_convert": run_spreadsheet_convert,
    "data_convert": run_data_convert,
    "archive_create": run_archive_create,
    "archive_extract": run_archive_extract,
    "archive_repack": run_archive_repack,
    "font_convert": run_font_convert,
    "qr_generate": run_qr_generate,
    "base64_tool": run_base64_tool,
    "file_hash": run_file_hash,
    "text_encoding": run_text_encoding,
}


def dispatch_job(job: Job) -> None:
    fn = ENGINE_REGISTRY.get(job.tool_id)
    if not fn:
        raise ValueError(f"No converter engine registered for tool '{job.tool_id}'.")
    fn(job)
