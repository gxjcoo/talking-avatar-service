from __future__ import annotations

import threading
import time
from pathlib import Path

from app.avatar.backend import AvatarRenderOptions, get_avatar_backend
from app.config import MAX_AUDIO_SECONDS
from app.assets.storage import create_output_path
from app.jobs import repository
from app.video.ffmpeg import probe_duration


class JobWorker:
    def __init__(self, poll_seconds: float = 1.0) -> None:
        self.poll_seconds = poll_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="job-worker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            job = repository.get_next_queued_job()
            if not job:
                time.sleep(self.poll_seconds)
                continue
            self._process(job)

    def _process(self, job: dict) -> None:
        job_id = job["id"]
        try:
            repository.mark_started(job_id)
            audio_path = Path(job["audio_path"])
            image_path = Path(job["image_path"])
            output_path = create_output_path(job_id)

            audio_seconds = probe_duration(audio_path)
            if audio_seconds > MAX_AUDIO_SECONDS:
                raise ValueError("Audio must be 10 minutes or shorter")

            repository.update_job(
                job_id,
                progress=20,
                message=f"Rendering with {job['mode']} backend",
                audio_seconds=audio_seconds,
            )
            backend = get_avatar_backend(job["mode"])
            def update_progress(progress: int, message: str) -> None:
                repository.update_job(job_id, progress=progress, message=message)

            backend.render(
                image_path=image_path,
                audio_path=audio_path,
                output_path=output_path,
                options=AvatarRenderOptions(
                    mode=job["mode"],
                    width=job["width"],
                    height=job["height"],
                    fps=job["fps"],
                    motion_template=job.get("motion_template") or "presenter",
                    progress_callback=update_progress,
                ),
            )
            repository.mark_completed(job_id, output_path, audio_seconds)
        except Exception as exc:
            repository.mark_failed(job_id, str(exc))


worker = JobWorker()
