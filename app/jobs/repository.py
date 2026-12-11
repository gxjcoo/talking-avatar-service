from __future__ import annotations

from pathlib import Path

from app.db import connect, row_to_dict, utc_now


TERMINAL_STATUSES = {"completed", "failed", "cancelled"}


def create_job(
    *,
    job_id: str,
    title: str,
    image_path: Path,
    audio_path: Path,
    mode: str,
    aspect_ratio: str,
    width: int,
    height: int,
    fps: int,
    motion_template: str,
    audio_seconds: float | None = None,
) -> dict:
    now = utc_now()
    with connect() as connection:
        connection.execute(
            """
            INSERT INTO jobs (
                id, title, status, progress, message, image_path, audio_path,
                mode, aspect_ratio, width, height, fps, motion_template,
                audio_seconds, created_at, updated_at
            )
            VALUES (?, ?, 'queued', 0, 'Waiting in queue', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                title,
                str(image_path),
                str(audio_path),
                mode,
                aspect_ratio,
                width,
                height,
                fps,
                motion_template,
                audio_seconds,
                now,
                now,
            ),
        )
        add_event(connection, job_id, "info", "Job created")
    return get_job(job_id)


def add_event(connection, job_id: str, level: str, message: str) -> None:
    connection.execute(
        "INSERT INTO events (job_id, level, message, created_at) VALUES (?, ?, ?, ?)",
        (job_id, level, message, utc_now()),
    )


def list_jobs(limit: int = 100) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [row_to_dict(row) for row in rows]


def get_job(job_id: str) -> dict | None:
    with connect() as connection:
        row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return row_to_dict(row) if row else None


def get_next_queued_job() -> dict | None:
    with connect() as connection:
        row = connection.execute(
            "SELECT * FROM jobs WHERE status = 'queued' ORDER BY created_at ASC LIMIT 1"
        ).fetchone()
    return row_to_dict(row) if row else None


def update_job(job_id: str, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = utc_now()
    keys = list(fields.keys())
    assignments = ", ".join(f"{key} = ?" for key in keys)
    values = [fields[key] for key in keys]
    values.append(job_id)
    with connect() as connection:
        connection.execute(
            f"UPDATE jobs SET {assignments} WHERE id = ?",
            values,
        )


def mark_started(job_id: str) -> None:
    now = utc_now()
    with connect() as connection:
        connection.execute(
            """
            UPDATE jobs
            SET status = 'running', progress = 5, message = 'Preparing media',
                started_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (now, now, job_id),
        )
        add_event(connection, job_id, "info", "Job started")


def mark_completed(job_id: str, output_path: Path, audio_seconds: float) -> None:
    now = utc_now()
    with connect() as connection:
        connection.execute(
            """
            UPDATE jobs
            SET status = 'completed', progress = 100, message = 'Completed',
                output_path = ?, audio_seconds = ?, finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (str(output_path), audio_seconds, now, now, job_id),
        )
        add_event(connection, job_id, "info", "Job completed")


def mark_failed(job_id: str, error: str) -> None:
    now = utc_now()
    with connect() as connection:
        connection.execute(
            """
            UPDATE jobs
            SET status = 'failed', message = 'Failed', error = ?,
                finished_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (error, now, now, job_id),
        )
        add_event(connection, job_id, "error", error)


def cancel_job(job_id: str) -> bool:
    job = get_job(job_id)
    if not job or job["status"] != "queued":
        return False
    update_job(job_id, status="cancelled", progress=0, message="Cancelled")
    return True


def retry_job(job_id: str) -> bool:
    job = get_job(job_id)
    if not job or job["status"] not in TERMINAL_STATUSES:
        return False
    update_job(
        job_id,
        status="queued",
        progress=0,
        message="Waiting in queue",
        error=None,
        output_path=None,
        started_at=None,
        finished_at=None,
    )
    return True


def list_events(job_id: str) -> list[dict]:
    with connect() as connection:
        rows = connection.execute(
            "SELECT * FROM events WHERE job_id = ? ORDER BY id ASC",
            (job_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def queue_snapshot() -> dict:
    jobs = list_jobs(limit=500)
    queued = [job for job in jobs if job["status"] == "queued"]
    running = [job for job in jobs if job["status"] == "running"]
    return {
        "queued": len(queued),
        "running": len(running),
        "completed": len([job for job in jobs if job["status"] == "completed"]),
        "failed": len([job for job in jobs if job["status"] == "failed"]),
        "next_jobs": list(reversed(queued[-10:])),
        "running_jobs": running,
    }
