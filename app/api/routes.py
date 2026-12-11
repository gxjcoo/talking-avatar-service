from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.assets.storage import UploadValidationError, new_job_id, save_avatar_job_upload
from app.avatar.assets import AvatarAssetError, get_musetalk_avatar, list_musetalk_avatars
from app.config import DEFAULT_FPS, DEFAULT_HEIGHT, DEFAULT_WIDTH
from app.jobs import repository
from app.video.ffmpeg import MediaError, probe_duration


router = APIRouter(prefix="/api")


def resolve_dimensions(aspect_ratio: str, quality: str) -> tuple[int, int]:
    if aspect_ratio == "16:9":
        return (1280, 720) if quality == "720p" else (1920, 1080)
    return (DEFAULT_WIDTH, DEFAULT_HEIGHT) if quality == "720p" else (1080, 1920)


@router.get("/avatars")
def list_avatars() -> list[dict]:
    return list_musetalk_avatars()


@router.get("/avatars/{avatar_id}/preview")
def avatar_preview(avatar_id: str) -> FileResponse:
    try:
        avatar = get_musetalk_avatar(avatar_id)
    except AvatarAssetError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(avatar["path"], media_type="video/mp4", filename=f"{avatar_id}.mp4")


@router.post("/jobs")
def create_job(
    title: str = Form("Untitled video"),
    mode: str = Form("musetalk"),
    aspect_ratio: str = Form("9:16"),
    quality: str = Form("720p"),
    avatar_id: str = Form(...),
    audio: UploadFile = File(...),
) -> dict:
    if mode not in {"musetalk", "musetalk_hq"}:
        raise HTTPException(status_code=400, detail="Unsupported mode")
    if aspect_ratio not in {"9:16", "16:9"}:
        raise HTTPException(status_code=400, detail="Unsupported aspect ratio")
    if quality not in {"720p", "1080p"}:
        raise HTTPException(status_code=400, detail="Unsupported quality")
    job_id = new_job_id()
    try:
        avatar = get_musetalk_avatar(avatar_id)
        avatar_path, audio_path = save_avatar_job_upload(job_id, Path(avatar["path"]), audio)
    except UploadValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AvatarAssetError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        audio_seconds = probe_duration(audio_path)
    except MediaError as exc:
        raise HTTPException(status_code=400, detail=f"Unable to read audio duration: {exc}") from exc

    width, height = resolve_dimensions(aspect_ratio, quality)
    job = repository.create_job(
        job_id=job_id,
        title=title,
        image_path=avatar_path,
        audio_path=audio_path,
        mode=mode,
        aspect_ratio=aspect_ratio,
        width=width,
        height=height,
        fps=DEFAULT_FPS,
        motion_template=avatar_id,
        audio_seconds=audio_seconds,
    )
    return job


@router.get("/jobs")
def list_jobs() -> list[dict]:
    return repository.list_jobs()


@router.get("/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    job = repository.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    job["events"] = repository.list_events(job_id)
    return job


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict:
    if not repository.cancel_job(job_id):
        raise HTTPException(status_code=400, detail="Only queued jobs can be cancelled")
    return {"ok": True}


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: str) -> dict:
    if not repository.retry_job(job_id):
        raise HTTPException(status_code=400, detail="Only finished jobs can be retried")
    return {"ok": True}


@router.get("/jobs/{job_id}/download")
def download_job(job_id: str) -> FileResponse:
    job = repository.get_job(job_id)
    if not job or not job.get("output_path"):
        raise HTTPException(status_code=404, detail="Output not found")
    output_path = Path(job["output_path"])
    if not output_path.exists():
        raise HTTPException(status_code=404, detail="Output file missing")
    return FileResponse(
        output_path,
        media_type="video/mp4",
        filename=f"{job['title'] or job_id}.mp4",
    )


@router.get("/queue")
def queue_snapshot() -> dict:
    return repository.queue_snapshot()
