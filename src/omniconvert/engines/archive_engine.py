"""Archive engine: create, safely extract (with zip-slip protection), and repack ZIP, 7z, and TAR.* archives."""
from __future__ import annotations

import gzip
import os
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

import py7zr

from ..jobs import Job
from ..utils import detect_extension, safe_extract_path, safe_output_path


def _collect_entries(inputs: list[str]) -> list[tuple[Path, str]]:
    """Collect (disk_path, arcname) pairs for files and folders."""
    entries: list[tuple[Path, str]] = []
    for raw in inputs:
        p = Path(raw)
        if p.is_file():
            entries.append((p, p.name))
        elif p.is_dir():
            base_parent = p.parent
            for root, _, files in os.walk(p):
                for fn in files:
                    fp = Path(root) / fn
                    entries.append((fp, fp.relative_to(base_parent).as_posix()))
    return entries


def _pack_entries(entries: list[tuple[Path, str]], fmt: str, out_path: Path, job: Job) -> None:
    fmt = fmt.lower()
    total = max(1, len(entries))

    if fmt == "zip":
        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for idx, (fp, arcname) in enumerate(entries, start=1):
                job.check_cancelled()
                zf.write(fp, arcname=arcname)
                job.update(idx / total * 95, f"Packing {arcname}...")
        return

    if fmt == "7z":
        with py7zr.SevenZipFile(out_path, "w") as sz:
            for idx, (fp, arcname) in enumerate(entries, start=1):
                job.check_cancelled()
                sz.write(fp, arcname=arcname)
                job.update(idx / total * 95, f"Packing {arcname}...")
        return

    mode_map = {"tar.gz": "w:gz", "tar.bz2": "w:bz2", "tar.xz": "w:xz", "tar": "w"}
    tar_mode = mode_map.get(fmt)
    if not tar_mode:
        raise ValueError(f"Unsupported archive format: {fmt}")
    with tarfile.open(out_path, tar_mode) as tf:
        for idx, (fp, arcname) in enumerate(entries, start=1):
            job.check_cancelled()
            tf.add(fp, arcname=arcname)
            job.update(idx / total * 95, f"Packing {arcname}...")


def _extract_single(archive_path: Path, dest_dir: Path, job: Job) -> int:
    ext = detect_extension(archive_path)
    dest_dir.mkdir(parents=True, exist_ok=True)
    count = 0

    if ext == "zip":
        with zipfile.ZipFile(archive_path, "r") as zf:
            infos = zf.infolist()
            for idx, info in enumerate(infos, start=1):
                job.check_cancelled()
                target = safe_extract_path(dest_dir, info.filename)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info, "r") as src_f, open(target, "wb") as dst_f:
                        shutil.copyfileobj(src_f, dst_f)
                    count += 1
                job.update(idx / max(1, len(infos)) * 95, f"Extracting {info.filename}...")
        return count

    if ext == "7z":
        with py7zr.SevenZipFile(archive_path, "r") as sz:
            names = sz.getnames()
            for name in names:
                safe_extract_path(dest_dir, name)
            sz.extractall(path=dest_dir)
            count = len(names)
        return count

    if ext in ("tar", "tar.gz", "tgz", "tar.bz2", "tar.xz"):
        with tarfile.open(archive_path, "r:*") as tf:
            members = tf.getmembers()
            for idx, member in enumerate(members, start=1):
                job.check_cancelled()
                if member.issym() or member.islnk():
                    raise ValueError(f"Unsafe symlink inside archive blocked: {member.name}")
                target = safe_extract_path(dest_dir, member.name)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif member.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    extracted = tf.extractfile(member)
                    if extracted is not None:
                        with extracted, open(target, "wb") as dst_f:
                            shutil.copyfileobj(extracted, dst_f)
                        count += 1
                job.update(idx / max(1, len(members)) * 95, f"Extracting {member.name}...")
        return count

    if ext == "gz":
        inner_name = archive_path.stem or "extracted_file"
        target = safe_extract_path(dest_dir, inner_name)
        with gzip.open(archive_path, "rb") as src_f, open(target, "wb") as dst_f:
            shutil.copyfileobj(src_f, dst_f)
        return 1

    raise ValueError(f"Unsupported archive format: .{ext}")


def run_archive_create(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 file or folder to archive.")
    fmt = (job.options.get("format") or "zip").lower()
    name = (job.options.get("archive_name") or "archive").strip() or "archive"
    entries = _collect_entries(job.inputs)
    if not entries:
        raise ValueError("No files found inside the selected items.")

    out_path = safe_output_path(job.inputs[0], job.output_dir, suffix="", new_ext=fmt, stem_override=name)
    _pack_entries(entries, fmt, out_path, job)
    job.add_output(out_path, f"{len(entries)} file(s)")
    job.update(100, f"Created {out_path.name}.")


def run_archive_extract(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 archive to extract.")
    for src in job.inputs:
        job.check_cancelled()
        p = Path(src)
        ext = detect_extension(p)
        stem = p.name[: -(len(ext) + 1)] if p.name.lower().endswith(f".{ext}") else p.stem
        out_folder = safe_output_path(src, job.output_dir, suffix="_extracted", new_ext="", stem_override=stem)
        count = _extract_single(p, out_folder, job)
        job.add_output(out_folder, f"{count} item(s)")
    job.update(100, f"Extracted {len(job.inputs)} archive(s) safely.")


def run_archive_repack(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 archive to convert.")
    fmt = (job.options.get("format") or "zip").lower()
    for src in job.inputs:
        job.check_cancelled()
        p = Path(src)
        ext = detect_extension(p)
        stem = p.name[: -(len(ext) + 1)] if p.name.lower().endswith(f".{ext}") else p.stem
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt, stem_override=stem)

        with tempfile.TemporaryDirectory(prefix="omni_repack_") as tmp:
            tmp_dir = Path(tmp)
            _extract_single(p, tmp_dir, job)
            entries: list[tuple[Path, str]] = []
            for root, _, files in os.walk(tmp_dir):
                for fn in files:
                    fp = Path(root) / fn
                    entries.append((fp, fp.relative_to(tmp_dir).as_posix()))
            _pack_entries(entries, fmt, out_path, job)
        job.add_output(out_path)
    job.update(100, f"Converted {len(job.inputs)} archive(s) to {fmt.upper()}.")
