from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import UploadFile

from app.config import (
    ALLOWED_AUDIO_EXTENSIONS,
    ALLOWED_IMAGE_EXTENSIONS,
    ALLOWED_VIDEO_EXTENSIONS,
    OUTPUT_DIR,
    UPLOAD_DIR,
)


class UploadValidationError(ValueError):
    pass


def safe_extension(filename: str) -> str:
    return Path(filename or "").suffix.lower()


def validate_upload(filename: str, allowed_extensions: set[str], label: str) -> str:
    extension = safe_extension(filename)
    if extension not in allowed_extensions:
        allowed = ", ".join(sorted(allowed_extensions))
        raise UploadValidationError(f"{label} format must be one of: {allowed}")
    return extension


def create_job_asset_dir(job_id: str) -> Path:
    path = UPLOAD_DIR / job_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def create_output_path(job_id: str) -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR / f"{job_id}.mp4"


def save_upload(file: UploadFile, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as handle:
        shutil.copyfileobj(file.file, handle)


def save_job_uploads(job_id: str, image: UploadFile, audio: UploadFile) -> tuple[Path, Path]:
    media_extension = validate_upload(
        image.filename,
        ALLOWED_IMAGE_EXTENSIONS | ALLOWED_VIDEO_EXTENSIONS,
        "Source media",
    )
    audio_extension = validate_upload(audio.filename, ALLOWED_AUDIO_EXTENSIONS, "Audio")
    asset_dir = create_job_asset_dir(job_id)
    image_path = asset_dir / f"source_media{media_extension}"
    audio_path = asset_dir / f"source_audio{audio_extension}"
    save_upload(image, image_path)
    save_upload(audio, audio_path)
    return image_path, audio_path


def save_avatar_job_upload(job_id: str, avatar_dir: Path, audio: UploadFile) -> tuple[Path, Path]:
    if not avatar_dir.exists() or not avatar_dir.is_dir():
        raise UploadValidationError("Avatar asset directory is missing")
    audio_extension = validate_upload(audio.filename, ALLOWED_AUDIO_EXTENSIONS, "Audio")
    asset_dir = create_job_asset_dir(job_id)
    audio_path = asset_dir / f"source_audio{audio_extension}"
    save_upload(audio, audio_path)
    return avatar_dir, audio_path


def new_job_id() -> str:
    return uuid.uuid4().hex
