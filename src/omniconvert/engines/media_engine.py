"""Video & Audio streaming engine powered by bundled modern FFmpeg (zero size cap)."""
from __future__ import annotations

import subprocess
import tempfile
import threading
from pathlib import Path

from ..jobs import Job
from ..utils import (
    get_ffmpeg_exe,
    parse_time_to_seconds,
    probe_media,
    safe_output_path,
    windows_subprocess_kwargs,
)


def _run_ffmpeg(
    job: Job,
    args: list[str],
    duration_sec: float = 0.0,
    progress_start: float = 0.0,
    progress_span: float = 100.0,
    label: str = "Processing media...",
) -> None:
    ffmpeg = get_ffmpeg_exe()
    cmd = [ffmpeg, "-hide_banner", "-y", *args, "-progress", "pipe:1", "-nostats"]
    # Note: -progress pipe:1 must appear BEFORE output path or as global flag; place global flags right after ffmpeg!
    # Reorder: put global flags before input/output args safely.
    cmd = [ffmpeg, "-hide_banner", "-y", "-progress", "pipe:1", "-nostats", *args]

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        **windows_subprocess_kwargs(),
    )
    job.register_process(proc)
    stderr_lines: list[str] = []

    def _drain_stderr() -> None:
        assert proc.stderr is not None
        for ln in proc.stderr:
            stderr_lines.append(ln)

    err_thread = threading.Thread(target=_drain_stderr, daemon=True)
    err_thread.start()
    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            job.check_cancelled()
            line = raw_line.strip()
            if line.startswith("out_time_us=") and duration_sec > 0:
                try:
                    us = int(line.split("=", 1)[1])
                    pct = min(0.99, max(0.0, (us / 1_000_000.0) / duration_sec))
                    job.update(progress_start + pct * progress_span, label)
                except ValueError:
                    pass
        err_thread.join(timeout=5)
        ret = proc.wait()
        if job.cancel_event.is_set():
            raise InterruptedError("Cancelled by user.")
        if ret != 0:
            tail = "".join(stderr_lines[-12:]).strip()
            raise RuntimeError(f"FFmpeg failed (code {ret}): {tail}")
    finally:
        job.unregister_process(proc)


def _video_codec_args(fmt: str, crf: int) -> list[str]:
    fmt = fmt.lower()
    if fmt == "webm":
        return ["-c:v", "libvpx-vp9", "-crf", str(min(45, crf + 8)), "-b:v", "0", "-c:a", "libopus", "-b:a", "128k"]
    if fmt == "wmv":
        return ["-c:v", "wmv2", "-q:v", "4", "-c:a", "wmav2", "-b:a", "192k"]
    if fmt == "avi":
        return ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-c:a", "libmp3lame", "-b:a", "192k"]
    # mp4, mkv, mov, m4v
    extra = ["-movflags", "+faststart"] if fmt in ("mp4", "mov", "m4v") else []
    return ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", *extra]


def _audio_codec_args(fmt: str, bitrate: str = "192k", channels: str = "keep") -> list[str]:
    fmt = fmt.lower()
    ch_args = ["-ac", channels] if channels in ("1", "2") else []
    if fmt == "mp3":
        return ["-c:a", "libmp3lame", "-b:a", bitrate, *ch_args]
    if fmt == "wav":
        return ["-c:a", "pcm_s16le", *ch_args]
    if fmt == "flac":
        return ["-c:a", "flac", *ch_args]
    if fmt in ("m4a", "aac"):
        return ["-c:a", "aac", "-b:a", bitrate, *ch_args]
    if fmt == "ogg":
        return ["-c:a", "libvorbis", "-b:a", bitrate, *ch_args]
    if fmt == "opus":
        return ["-c:a", "libopus", "-b:a", bitrate, *ch_args]
    if fmt == "wma":
        return ["-c:a", "wmav2", "-b:a", bitrate, *ch_args]
    if fmt == "aiff":
        return ["-c:a", "pcm_s16be", *ch_args]
    if fmt == "ac3":
        return ["-c:a", "ac3", "-b:a", bitrate, *ch_args]
    return ["-c:a", "aac", "-b:a", bitrate, *ch_args]


def run_video_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 video file.")
    fmt = (job.options.get("format") or "mp4").lower()
    quality = job.options.get("quality", "balanced")
    resolution = job.options.get("resolution", "original")

    crf_map = {"high": 18, "balanced": 23, "small": 28}
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        meta = probe_media(src)
        dur = meta.get("duration") or 0.0
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        span = 100.0 / total
        start_pct = (idx - 1) * span

        if quality == "remux":
            args = ["-i", str(src), "-c", "copy", str(out_path)]
            _run_ffmpeg(job, args, dur, start_pct, span, f"Remuxing {Path(src).name} to {fmt.upper()}...")
        else:
            crf = crf_map.get(quality, 23)
            vf_args: list[str] = []
            if resolution != "original":
                h = int(resolution)
                vf_args = ["-vf", f"scale=-2:'min({h},ih)'"]
            codec_args = _video_codec_args(fmt, crf)
            args = ["-i", str(src), *vf_args, *codec_args, str(out_path)]
            _run_ffmpeg(job, args, dur, start_pct, span, f"Converting {Path(src).name} to {fmt.upper()}...")

        job.add_output(out_path)
    job.update(100, f"Converted {total} video(s) to {fmt.upper()}.")


def run_video_compress(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 video file.")
    mode = job.options.get("mode", "preset")
    preset = job.options.get("preset", "medium")
    target_mb = max(1.0, float(job.options.get("target_mb") or 20))

    crf_map = {"light": 22, "medium": 26, "heavy": 30}
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        meta = probe_media(src)
        dur = meta.get("duration") or 0.0
        out_path = safe_output_path(src, job.output_dir, suffix="_compressed", new_ext="mp4")
        span = 100.0 / total
        start_pct = (idx - 1) * span

        if mode == "target_mb" and dur > 0.5:
            # Target total bits minus audio budget (96 kbps)
            total_kbps = (target_mb * 8192.0) / dur
            audio_kbps = 96 if total_kbps > 220 else 64
            video_kbps = max(120, int(total_kbps - audio_kbps))
            args = [
                "-i", str(src),
                "-c:v", "libx264", "-preset", "medium",
                "-b:v", f"{video_kbps}k",
                "-maxrate", f"{int(video_kbps * 1.35)}k",
                "-bufsize", f"{int(video_kbps * 2)}k",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", f"{audio_kbps}k",
                "-movflags", "+faststart",
                str(out_path),
            ]
        else:
            crf = crf_map.get(preset, 26)
            args = ["-i", str(src), *_video_codec_args("mp4", crf), str(out_path)]

        _run_ffmpeg(job, args, dur, start_pct, span, f"Compressing {Path(src).name}...")
        job.add_output(out_path)
    job.update(100, f"Compressed {total} video(s).")


def run_video_extract_audio(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 video file.")
    fmt = (job.options.get("format") or "mp3").lower()
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        dur = probe_media(src).get("duration") or 0.0
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        span = 100.0 / total
        args = ["-i", str(src), "-vn", *_audio_codec_args(fmt, "192k"), str(out_path)]
        _run_ffmpeg(job, args, dur, (idx - 1) * span, span, f"Extracting {fmt.upper()} from {Path(src).name}...")
        job.add_output(out_path)
    job.update(100, f"Extracted audio from {total} video(s).")


def run_video_trim(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add a video file.")
    src = job.inputs[0]
    start_s = parse_time_to_seconds(job.options.get("start", "0"))
    end_raw = (job.options.get("end") or "").strip()
    accurate = bool(job.options.get("accurate", True))

    dur = probe_media(src).get("duration") or 0.0
    end_args: list[str] = []
    clip_dur = max(1.0, dur - start_s) if dur > 0 else 0.0
    if end_raw:
        end_s = parse_time_to_seconds(end_raw)
        if end_s <= start_s:
            raise ValueError("End time must be greater than Start time.")
        clip_dur = end_s - start_s
        end_args = ["-t", f"{clip_dur:.3f}"]

    ext = Path(src).suffix.lower().lstrip(".") or "mp4"
    out_path = safe_output_path(src, job.output_dir, suffix="_trimmed", new_ext=ext)
    if accurate:
        args = ["-ss", f"{start_s:.3f}", "-i", str(src), *end_args, *_video_codec_args(ext, 21), str(out_path)]
    else:
        args = ["-ss", f"{start_s:.3f}", "-i", str(src), *end_args, "-c", "copy", str(out_path)]

    _run_ffmpeg(job, args, clip_dur, 0.0, 100.0, f"Trimming {Path(src).name}...")
    job.add_output(out_path)
    job.update(100, f"Saved trimmed clip {out_path.name}.")


def run_video_mute(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 video file.")
    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        dur = probe_media(src).get("duration") or 0.0
        ext = Path(src).suffix.lower().lstrip(".") or "mp4"
        out_path = safe_output_path(src, job.output_dir, suffix="_muted", new_ext=ext)
        span = 100.0 / total
        args = ["-i", str(src), "-c:v", "copy", "-an", str(out_path)]
        _run_ffmpeg(job, args, dur, (idx - 1) * span, span, f"Muting {Path(src).name}...")
        job.add_output(out_path)
    job.update(100, f"Removed audio from {total} video(s).")


def run_video_to_gif(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 video file.")
    start_s = parse_time_to_seconds(job.options.get("start", "0"))
    max_dur = max(0.0, float(job.options.get("duration") or 10))
    fps = max(1, min(30, int(job.options.get("fps") or 12)))
    width = max(120, min(1920, int(job.options.get("width") or 640)))

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        dur = probe_media(src).get("duration") or 0.0
        target_dur = min(max_dur, max(0.5, dur - start_s)) if max_dur > 0 and dur > 0 else dur
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext="gif")

        dur_args = ["-t", f"{max_dur:.3f}"] if max_dur > 0 else []
        vf = (
            f"fps={fps},scale={width}:-1:flags=lanczos,"
            "split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer"
        )
        span = 100.0 / total
        args = ["-ss", f"{start_s:.3f}", "-i", str(src), *dur_args, "-vf", vf, "-loop", "0", str(out_path)]
        _run_ffmpeg(job, args, target_dur, (idx - 1) * span, span, f"Creating GIF from {Path(src).name}...")
        job.add_output(out_path)
    job.update(100, f"Created {total} animated GIF(s).")


def run_audio_convert(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 audio file.")
    fmt = (job.options.get("format") or "mp3").lower()
    bitrate = job.options.get("bitrate", "192k")
    channels = job.options.get("channels", "keep")

    total = len(job.inputs)
    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        dur = probe_media(src).get("duration") or 0.0
        out_path = safe_output_path(src, job.output_dir, suffix="", new_ext=fmt)
        span = 100.0 / total
        args = ["-i", str(src), "-vn", *_audio_codec_args(fmt, bitrate, channels), str(out_path)]
        _run_ffmpeg(job, args, dur, (idx - 1) * span, span, f"Converting {Path(src).name} to {fmt.upper()}...")
        job.add_output(out_path)
    job.update(100, f"Converted {total} audio file(s) to {fmt.upper()}.")


def run_audio_trim(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add an audio file.")
    src = job.inputs[0]
    start_s = parse_time_to_seconds(job.options.get("start", "0"))
    end_raw = (job.options.get("end") or "").strip()

    dur = probe_media(src).get("duration") or 0.0
    end_args: list[str] = []
    clip_dur = max(1.0, dur - start_s) if dur > 0 else 0.0
    if end_raw:
        end_s = parse_time_to_seconds(end_raw)
        if end_s <= start_s:
            raise ValueError("End time must be greater than Start time.")
        clip_dur = end_s - start_s
        end_args = ["-t", f"{clip_dur:.3f}"]

    ext = Path(src).suffix.lower().lstrip(".") or "mp3"
    out_path = safe_output_path(src, job.output_dir, suffix="_trimmed", new_ext=ext)
    args = ["-ss", f"{start_s:.3f}", "-i", str(src), *end_args, "-vn", *_audio_codec_args(ext, "192k"), str(out_path)]
    _run_ffmpeg(job, args, clip_dur, 0.0, 100.0, f"Trimming {Path(src).name}...")
    job.add_output(out_path)
    job.update(100, f"Saved trimmed audio {out_path.name}.")


def run_audio_merge(job: Job) -> None:
    if len(job.inputs) < 2:
        raise ValueError("Please add at least 2 audio files to join.")
    fmt = (job.options.get("format") or "mp3").lower()
    out_name = (job.options.get("output_name") or "merged_audio").strip() or "merged_audio"
    out_path = safe_output_path(job.inputs[0], job.output_dir, suffix="", new_ext=fmt, stem_override=out_name)

    total_dur = sum((probe_media(p).get("duration") or 0.0) for p in job.inputs)
    input_args: list[str] = []
    filter_parts: list[str] = []
    for idx, src in enumerate(job.inputs):
        input_args.extend(["-i", str(src)])
        filter_parts.append(f"[{idx}:a]aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo[a{idx}]")
    streams = "".join(f"[a{idx}]" for idx in range(len(job.inputs)))
    filter_complex = ";".join(filter_parts) + f";{streams}concat=n={len(job.inputs)}:v=0:a=1[out]"

    args = [
        *input_args,
        "-filter_complex", filter_complex,
        "-map", "[out]",
        *_audio_codec_args(fmt, "192k"),
        str(out_path),
    ]
    _run_ffmpeg(job, args, total_dur, 0.0, 100.0, f"Joining {len(job.inputs)} audio tracks...")
    job.add_output(out_path)
    job.update(100, f"Merged {len(job.inputs)} audio files into {out_path.name}.")


def run_audio_normalize(job: Job) -> None:
    if not job.inputs:
        raise ValueError("Please add at least 1 audio file.")
    lufs = int(job.options.get("target_lufs") or -16)
    total = len(job.inputs)

    for idx, src in enumerate(job.inputs, start=1):
        job.check_cancelled()
        dur = probe_media(src).get("duration") or 0.0
        ext = Path(src).suffix.lower().lstrip(".") or "mp3"
        out_path = safe_output_path(src, job.output_dir, suffix="_normalized", new_ext=ext)
        span = 100.0 / total
        args = [
            "-i", str(src),
            "-af", f"loudnorm=I={lufs}:TP=-1.5:LRA=11",
            *_audio_codec_args(ext, "192k"),
            str(out_path),
        ]
        _run_ffmpeg(job, args, dur, (idx - 1) * span, span, f"Normalizing {Path(src).name}...")
        job.add_output(out_path)
    job.update(100, f"Normalized volume on {total} audio file(s).")
