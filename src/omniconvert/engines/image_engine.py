"""Universal Image engine: convert (incl. HEIC/AVIF/SVG), compress/resize, EXIF strip, ICO pack, GIF/WebP animation."""
from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageColor, ImageOps

from ..jobs import Job
from ..utils import safe_output_path

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    pillow_heif.register_avif_opener()
except Exception:
    pass


def _open_any_image(path: str | Path) -> Image.Image:
    p = Path(path)
    if p.suffix.lower() == ".svg":
        with fitz.open(str(p)) as doc:
            pix = doc[0].get_pixmap(matrix=fitz.Matrix(2.0, 2.0), alpha=True)
            return Image.frombytes("RGBA", [pix.width, pix.height], pix.samples)
    im = Image.open(p)
    im.load()
    im = ImageOps.exif_transpose(im)
    return im


def _flatten_alpha(im: Image.Image, bg_hex: str = "#FFFFFF") -> Image.Image:
    if im.mode in ("RGBA", "LA", "P"):
        rgba = im.convert("RGBA")
        rgb = ImageColor.getrgb(bg_hex)
        canvas = Image.new("RGB", rgba.size, rgb[:3])
        canvas.paste(rgba, mask=rgba.split()[3])
        return canvas
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def _save_image_to_format(im: Image.Image, out_path: Path, fmt: str, quality: int, bg_color: str) -> None:
    fmt = fmt.lower()
    if fmt in ("jpg", "jpeg"):
        _flatten_alpha(im, bg_color).save(out_path, format="JPEG", quality=quality, optimize=True)
    elif fmt == "png":
        im.save(out_path, format="PNG", optimize=True)
    elif fmt == "webp":
        im.save(out_path, format="WEBP", quality=quality, method=4)
    elif fmt == "avif":
        im.save(out_path, format="AVIF", quality=quality)
    elif fmt == "bmp":
        _flatten_alpha(im, bg_color).save(out_path, format="BMP")
    elif fmt in ("tiff", "tif"):
        im.save(out_path, format="TIFF", compression="tiff_deflate")
    elif fmt == "gif":
        im.convert("RGBA").save(out_path, format="GIF")
    elif fmt == "ico":
        sq = _square_pad(im)
        sq.save(out_path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    elif fmt == "pdf":
        _flatten_alpha(im, bg_color).save(out_path, format="PDF", resolution=150.0)
    else:
        raise ValueError(f"Unsupported image target format: {fmt}")


def _square_pad(im: Image.Image) -> Image.Image:
    rgba = im.convert("RGBA")
    side = max(rgba.width, rgba.height, 256)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(rgba, ((side - rgba.width) // 2, (side - rgba.height) // 2))
    return canvas


def run_image_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 image file.")
    fmt = (job.options.get("format") or "png").lower()
    quality = max(1, min(100, int(job.options.get("quality") or 90)))
    max_width = max(0, int(job.options.get("max_width") or 0))
    bg_color = job.options.get("bg_color") or "#FFFFFF"

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Converting {Path(src).name} to {fmt.upper()}...")
        im = _open_any_image(src)
        if max_width > 0 and im.width > max_width:
            new_h = max(1, int(round(im.height * (max_width / im.width))))
            im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)

        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        _save_image_to_format(im, out_path, fmt, quality, bg_color)
        job.add_output(out_path)
    job.update(100, f"Converted {total} image(s) to {fmt.upper()}.")


def run_image_compress(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 image file.")
    preset = job.options.get("resolution_preset", "original")
    quality = max(10, min(95, int(job.options.get("quality") or 78)))
    out_fmt_opt = (job.options.get("output_format") or "same").lower()
    max_dim = 0 if preset == "original" else int(preset)

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Compressing {Path(src).name}...")
        im = _open_any_image(src)
        if max_dim > 0 and max(im.width, im.height) > max_dim:
            im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)

        src_ext = Path(src).suffix.lower().lstrip(".")
        if out_fmt_opt == "same":
            target_ext = "jpg" if src_ext in ("jpeg", "heic", "heif") else src_ext
        else:
            target_ext = out_fmt_opt

        out_path = safe_output_path(src, job.output_dir, suffix="_compressed", new_ext=target_ext)
        if target_ext == "png":
            # Quantize to 256 adaptive colors only if huge RGBA/RGB? Keep lossless optimize + optional palette when quality < 70
            if quality < 70:
                im.quantize(colors=256, method=Image.Quantize.FASTOCTREE).save(out_path, format="PNG", optimize=True)
            else:
                im.save(out_path, format="PNG", optimize=True)
        else:
            _save_image_to_format(im, out_path, target_ext, quality, "#FFFFFF")
        job.add_output(out_path)
    job.update(100, f"Compressed {total} image(s).")


def run_image_strip_exif(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 image file.")
    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Stripping EXIF/GPS from {Path(src).name}...")
        im = _open_any_image(src)
        # Reconstruct pure pixel image without info/exif/icc/xmp
        clean = Image.frombytes(im.mode, im.size, im.tobytes())

        src_ext = Path(src).suffix.lower().lstrip(".")
        target_ext = "jpg" if src_ext in ("jpeg", "heic", "heif") else src_ext
        out_path = safe_output_path(src, job.output_dir, suffix="_no_exif", new_ext=target_ext)
        _save_image_to_format(clean, out_path, target_ext, 94, "#FFFFFF")
        job.add_output(out_path)
    job.update(100, f"Stripped hidden metadata from {total} image(s).")


def run_image_to_ico(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 image file.")
    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 95, f"Creating .ico icon pack for {Path(src).name}...")
        im = _open_any_image(src)
        sq = _square_pad(im)
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext="ico")
        sq.save(
            out_path,
            format="ICO",
            sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
        )
        job.add_output(out_path, "16–256px layers")
    job.update(100, f"Created {total} Windows .ico file(s).")


def run_images_to_gif(job: Job) -> None:
    if len(job.inputs) < 2:
        raise ValueError("Please add at least 2 images to build an animation.")
    fmt = (job.options.get("format") or "gif").lower()
    fps = max(1, min(30, int(job.options.get("fps") or 4)))
    max_width = max(64, min(3840, int(job.options.get("max_width") or 800)))
    duration_ms = max(20, int(round(1000 / fps)))

    frames: list[Image.Image] = []
    target_size: tuple[int, int] | None = None

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        job.update((idx - 1) / total * 80, f"Loading frame {idx}/{total}...")
        im = _open_any_image(src).convert("RGBA")
        if im.width > max_width:
            new_h = max(1, int(round(im.height * (max_width / im.width))))
            im = im.resize((max_width, new_h), Image.Resampling.LANCZOS)
        if target_size is None:
            target_size = im.size
        elif im.size != target_size:
            im = ImageOps.pad(im, target_size, color=(0, 0, 0, 0))
        frames.append(im)

    out_path = safe_output_path(job.inputs[0], job.output_dir, suffix="_animated", new_ext=fmt)
    job.update(90, f"Encoding animated {fmt.upper()}...")
    if fmt == "webp":
        frames[0].save(
            out_path,
            format="WEBP",
            save_all=True,
            append_images=frames[1:],
            duration=duration_ms,
            loop=0,
            quality=85,
        )
    else:
        pal_frames = [f.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT) for f in frames]
        pal_frames[0].save(
            out_path,
            format="GIF",
            save_all=True,
            append_images=pal_frames[1:],
            duration=duration_ms,
            loop=0,
            optimize=True,
        )

    job.add_output(out_path, f"{len(frames)} frames @ {fps} FPS")
    job.update(100, f"Created animated {out_path.name}.")
