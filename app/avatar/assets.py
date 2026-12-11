import json
import subprocess
from pathlib import Path

from app.config import MUSETALK_AVATAR_DIR


class AvatarAssetError(ValueError):
    pass


def _avatar_dir(avatar_id: str) -> Path:
    if not avatar_id or any(part in avatar_id for part in ("/", "\\", "..")):
        raise AvatarAssetError("Invalid avatar id")
    return MUSETALK_AVATAR_DIR / avatar_id


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}


def _frame_count(full_imgs_dir: Path) -> int:
    if not full_imgs_dir.exists():
        return 0
    return len(list(full_imgs_dir.glob("*.png")))


def ensure_avatar_preview(avatar_dir: Path) -> Path:
    preview_path = avatar_dir / "preview.mp4"
    if preview_path.exists():
        return preview_path
    full_imgs_dir = avatar_dir / "full_imgs"
    if not full_imgs_dir.exists():
        raise AvatarAssetError(f"Avatar frames not found: {full_imgs_dir}")
    result = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-framerate",
            "25",
            "-i",
            str(full_imgs_dir / "%08d.png"),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-crf",
            "18",
            str(preview_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise AvatarAssetError(result.stderr.strip() or "Failed to build avatar preview")
    return preview_path


def list_musetalk_avatars() -> list[dict]:
    if not MUSETALK_AVATAR_DIR.exists():
        return []
    avatars: list[dict] = []
    for avatar_dir in sorted(path for path in MUSETALK_AVATAR_DIR.iterdir() if path.is_dir()):
        status = _read_json(avatar_dir / "status.json")
        info = _read_json(avatar_dir / "avator_info.json")
        full_imgs_dir = avatar_dir / "full_imgs"
        model_type_path = avatar_dir / "model_type.txt"
        frames = _frame_count(full_imgs_dir)
        model_type = status.get("avatar_model") or "musetalk"
        if model_type == "musetalk" and model_type_path.exists():
            model_type = model_type_path.read_text(encoding="utf-8").strip() or model_type
        ready = (
            status.get("status") == "ready"
            and (avatar_dir / "coords.pkl").exists()
            and (avatar_dir / "latents.pt").exists()
            and frames > 0
        )
        avatars.append(
            {
                "id": avatar_dir.name,
                "name": info.get("name") or avatar_dir.name,
                "model_type": model_type,
                "status": status.get("status") or ("ready" if ready else "unknown"),
                "ready": ready,
                "frames": frames,
                "duration": round(frames / 25, 2) if frames else 0,
                "preview_url": f"/api/avatars/{avatar_dir.name}/preview" if frames else None,
            }
        )
    return avatars


def get_musetalk_avatar(avatar_id: str) -> dict:
    avatar_dir = _avatar_dir(avatar_id)
    if not avatar_dir.exists():
        raise AvatarAssetError("Avatar not found")
    avatars = {avatar["id"]: avatar for avatar in list_musetalk_avatars()}
    avatar = avatars.get(avatar_id)
    if not avatar or not avatar["ready"]:
        raise AvatarAssetError("Avatar is not ready")
    return {**avatar, "path": avatar_dir}
