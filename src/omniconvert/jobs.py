"""Thread-safe conversion job tracker and local conversion history."""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .catalog import get_tool
from .utils import format_bytes


def get_app_data_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    d = base / "OmniConvert"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class Job:
    id: str
    tool_id: str
    tool_name: str
    inputs: list[str]
    options: dict[str, Any]
    output_dir: str | None
    text_input: str = ""
    status: str = "queued"  # queued | running | done | error | cancelled
    progress: float = 0.0
    message: str = "Waiting to start..."
    outputs: list[dict[str, Any]] = field(default_factory=list)
    summary_text: str = ""
    error: str = ""
    input_total_bytes: int = 0
    output_total_bytes: int = 0
    created_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _processes: list[subprocess.Popen[Any]] = field(default_factory=list, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def register_process(self, proc: subprocess.Popen[Any]) -> None:
        with self._lock:
            self._processes.append(proc)

    def unregister_process(self, proc: subprocess.Popen[Any]) -> None:
        with self._lock:
            if proc in self._processes:
                self._processes.remove(proc)

    def update(self, progress: float | None = None, message: str | None = None) -> None:
        with self._lock:
            if progress is not None:
                self.progress = max(0.0, min(100.0, float(progress)))
            if message is not None:
                self.message = message

    def cancel(self) -> None:
        self.cancel_event.set()
        with self._lock:
            for proc in list(self._processes):
                try:
                    proc.terminate()
                except Exception:
                    pass
            if self.status in ("queued", "running"):
                self.status = "cancelled"
                self.message = "Cancelled by user."

    def check_cancelled(self) -> None:
        if self.cancel_event.is_set():
            raise InterruptedError("Conversion cancelled by user.")

    def add_output(self, path: str | Path, note: str = "") -> None:
        p = Path(path)
        size = p.stat().st_size if p.exists() and p.is_file() else 0
        with self._lock:
            self.outputs.append(
                {
                    "path": str(p),
                    "name": p.name,
                    "size": size,
                    "size_human": format_bytes(size),
                    "note": note,
                }
            )
            self.output_total_bytes += size

    def to_dict(self) -> dict[str, Any]:
        with self._lock:
            saved_pct = None
            if self.input_total_bytes > 0 and self.output_total_bytes > 0:
                diff = self.input_total_bytes - self.output_total_bytes
                saved_pct = round((diff / self.input_total_bytes) * 100, 1)
            return {
                "id": self.id,
                "tool_id": self.tool_id,
                "tool_name": self.tool_name,
                "status": self.status,
                "progress": round(self.progress, 1),
                "message": self.message,
                "outputs": list(self.outputs),
                "summary_text": self.summary_text,
                "error": self.error,
                "input_total_bytes": self.input_total_bytes,
                "input_total_human": format_bytes(self.input_total_bytes),
                "output_total_bytes": self.output_total_bytes,
                "output_total_human": format_bytes(self.output_total_bytes),
                "saved_pct": saved_pct,
                "created_at": self.created_at,
                "finished_at": self.finished_at,
            }


class JobManager:
    """Runs conversion jobs asynchronously and persists recent history locally."""

    def __init__(self, runner: Callable[[Job], None]) -> None:
        self._runner = runner
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._history_file = get_app_data_dir() / "history.json"

    def start_job(
        self,
        tool_id: str,
        inputs: list[str],
        options: dict[str, Any] | None = None,
        output_dir: str | None = None,
        text_input: str = "",
    ) -> dict[str, Any]:
        tool = get_tool(tool_id)
        if not tool:
            raise ValueError(f"Unknown tool: {tool_id}")

        total_in = 0
        for item in inputs:
            p = Path(item)
            if p.is_file():
                total_in += p.stat().st_size
            elif p.is_dir():
                for root, _, files in os.walk(p):
                    for fn in files:
                        try:
                            total_in += (Path(root) / fn).stat().st_size
                        except OSError:
                            pass

        job = Job(
            id=uuid.uuid4().hex[:12],
            tool_id=tool_id,
            tool_name=tool["name"],
            inputs=list(inputs),
            options=dict(options or {}),
            output_dir=output_dir or None,
            text_input=text_input or "",
            input_total_bytes=total_in,
        )
        with self._lock:
            self._jobs[job.id] = job

        thread = threading.Thread(target=self._execute, args=(job,), daemon=True)
        thread.start()
        return job.to_dict()

    def _execute(self, job: Job) -> None:
        job.status = "running"
        job.update(2, f"Starting {job.tool_name}...")
        try:
            self._runner(job)
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.message = "Cancelled by user."
            else:
                job.status = "done"
                job.progress = 100.0
                if not job.message or job.message.startswith("Starting"):
                    job.message = "Completed!"
                self._record_history(job)
        except InterruptedError:
            job.status = "cancelled"
            job.message = "Cancelled by user."
        except Exception as exc:
            if job.cancel_event.is_set():
                job.status = "cancelled"
                job.message = "Cancelled by user."
            else:
                job.status = "error"
                job.error = str(exc)
                job.message = f"Failed: {exc}"
        finally:
            job.finished_at = time.time()

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
        return job.to_dict() if job else None

    def has_running_jobs(self) -> bool:
        with self._lock:
            return any(j.status in ("queued", "running") for j in self._jobs.values())

    def cancel_job(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
        if not job:
            return False
        job.cancel()
        return True

    def _record_history(self, job: Job) -> None:
        entry = {
            "id": job.id,
            "tool_id": job.tool_id,
            "tool_name": job.tool_name,
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "input_count": len(job.inputs),
            "outputs": job.outputs[:10],
            "input_total_human": format_bytes(job.input_total_bytes),
            "output_total_human": format_bytes(job.output_total_bytes),
        }
        try:
            history = self.get_history()
            history.insert(0, entry)
            history = history[:50]
            self._history_file.write_text(json.dumps(history, indent=2), encoding="utf-8")
        except Exception:
            pass

    def get_history(self) -> list[dict[str, Any]]:
        try:
            if self._history_file.exists():
                data = json.loads(self._history_file.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
        except Exception:
            pass
        return []

    def clear_history(self) -> None:
        try:
            if self._history_file.exists():
                self._history_file.unlink()
        except Exception:
            pass
