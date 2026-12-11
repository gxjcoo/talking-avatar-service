import shutil
import subprocess
import os
from pathlib import Path

from app.config import (
    LIVEPORTRAIT_DIR,
    LIVEPORTRAIT_DRIVING_MULTIPLIER,
    LIVEPORTRAIT_ENABLED,
    LIVEPORTRAIT_FALLBACK_TO_FFMPEG,
    LIVEPORTRAIT_PYTHON,
)
from app.video.ffmpeg import create_animated_avatar_source_video, normalize_video_size, probe_duration


class LivePortraitError(RuntimeError):
    pass


DRIVING_TEMPLATES = {
    "presenter": "talking.pkl",
    "breathing": "d5.pkl",
    "nod": "shake_face.pkl",
    "sway": "shake_face.pkl",
    "wink": "wink.pkl",
    "open_lip": "open_lip.pkl",
    "talking": "talking.pkl",
    "laugh": "laugh.pkl",
    "shy": "shy.pkl",
}


def _python_command() -> list[str]:
    parts = LIVEPORTRAIT_PYTHON.split()
    if not parts:
        raise LivePortraitError("LIVEPORTRAIT_PYTHON is empty")
    return parts


def _required_weights() -> list[Path]:
    return [
        LIVEPORTRAIT_DIR / "pretrained_weights" / "liveportrait" / "base_models" / "appearance_feature_extractor.pth",
        LIVEPORTRAIT_DIR / "pretrained_weights" / "liveportrait" / "base_models" / "motion_extractor.pth",
        LIVEPORTRAIT_DIR / "pretrained_weights" / "liveportrait" / "base_models" / "spade_generator.pth",
        LIVEPORTRAIT_DIR / "pretrained_weights" / "liveportrait" / "base_models" / "warping_module.pth",
        LIVEPORTRAIT_DIR / "pretrained_weights" / "liveportrait" / "retargeting_models" / "stitching_retargeting_module.pth",
        LIVEPORTRAIT_DIR / "pretrained_weights" / "insightface" / "models" / "buffalo_l" / "det_10g.onnx",
        LIVEPORTRAIT_DIR / "pretrained_weights" / "insightface" / "models" / "buffalo_l" / "2d106det.onnx",
    ]


def liveportrait_ready() -> tuple[bool, list[str]]:
    if not LIVEPORTRAIT_ENABLED:
        return False, ["LIVEPORTRAIT_ENABLED=0"]
    if not LIVEPORTRAIT_DIR.exists():
        return False, [f"LivePortrait directory not found: {LIVEPORTRAIT_DIR}"]
    missing = [str(path) for path in _required_weights() if not path.exists()]
    return not missing, missing


def _driving_path(motion_template: str) -> Path:
    template_name = DRIVING_TEMPLATES.get(motion_template, DRIVING_TEMPLATES["presenter"])
    path = LIVEPORTRAIT_DIR / "assets" / "examples" / "driving" / template_name
    if not path.exists():
        raise LivePortraitError(f"LivePortrait driving template not found: {path}")
    return path


def _find_result(output_dir: Path, source_path: Path, driving_path: Path) -> Path:
    source_stem = source_path.stem
    driving_stem = driving_path.stem
    preferred = output_dir / f"{source_stem}--{driving_stem}.mp4"
    if preferred.exists():
        return preferred
    matches = [
        path
        for path in output_dir.glob("*.mp4")
        if not path.name.endswith("_concat.mp4") and not path.name.endswith("_with_audio.mp4")
    ]
    if not matches:
        raise LivePortraitError(f"LivePortrait did not produce an MP4 in {output_dir}")
    return max(matches, key=lambda path: path.stat().st_mtime)


def render_liveportrait_motion(
    image_path: Path,
    output_path: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
    motion_template: str,
) -> bool:
    ready, missing = liveportrait_ready()
    if not ready:
        if LIVEPORTRAIT_FALLBACK_TO_FFMPEG:
            create_animated_avatar_source_video(
                image_path=image_path,
                output_path=output_path,
                duration=duration,
                width=width,
                height=height,
                fps=fps,
                motion_template=motion_template,
            )
            return False
        raise LivePortraitError("LivePortrait is not ready. Missing: " + "; ".join(missing))

    output_dir = output_path.parent / "liveportrait"
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    driving_path = _driving_path(motion_template)
    command = [
        *_python_command(),
        "inference.py",
        "-s",
        str(image_path.resolve()),
        "-d",
        str(driving_path.resolve()),
        "-o",
        str(output_dir.resolve()),
        "--driving-multiplier",
        str(LIVEPORTRAIT_DRIVING_MULTIPLIER),
        "--animation-region",
        "all",
        "--flag-normalize-lip",
    ]
    result = subprocess.run(
        command,
        cwd=LIVEPORTRAIT_DIR,
        env={
            **os.environ,
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise LivePortraitError(
            "LivePortrait inference failed.\nSTDOUT:\n"
            + result.stdout[-4000:]
            + "\nSTDERR:\n"
            + result.stderr[-4000:]
        )

    result_path = _find_result(output_dir, image_path, driving_path)
    normalized_path = output_path.parent / f"{output_path.stem}_liveportrait_normalized.mp4"
    normalize_video_size(result_path, normalized_path, width, height)

    source_duration = probe_duration(normalized_path)
    if source_duration <= 0:
        raise LivePortraitError("LivePortrait output duration must be greater than zero")

    if source_duration < duration:
        repeat_count = max(1, int(duration / source_duration) + 1)
        list_path = output_path.parent / "liveportrait_loop.txt"
        lines = [f"file '{normalized_path.resolve().as_posix()}'" for _ in range(repeat_count)]
        list_path.write_text("\n".join(lines), encoding="utf-8")
        looped_path = output_path.parent / f"{output_path.stem}_liveportrait_looped.mp4"
        concat = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_path),
                "-t",
                f"{duration:.3f}",
                "-c",
                "copy",
                str(looped_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if concat.returncode != 0:
            raise LivePortraitError(concat.stderr.strip() or "FFmpeg failed to loop LivePortrait output")
        shutil.copy2(looped_path, output_path)
    else:
        trim = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-i",
                str(normalized_path),
                "-t",
                f"{duration:.3f}",
                "-c",
                "copy",
                str(output_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if trim.returncode != 0:
            raise LivePortraitError(trim.stderr.strip() or "FFmpeg failed to trim LivePortrait output")
    return True
