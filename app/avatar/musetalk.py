from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from app.config import (
    AVATAR_NATURAL_MOTION_ENABLED,
    AVATAR_NATURAL_MOTION_STRENGTH,
    ALLOWED_VIDEO_EXTENSIONS,
    MUSETALK_BATCH_SIZE,
    MUSETALK_AUDIO_OFFSET_SECONDS,
    MUSETALK_CHUNK_SECONDS,
    MUSETALK_DIR,
    MUSETALK_FFMPEG_PATH,
    MUSETALK_GPU_ID,
    MUSETALK_HQ_AUDIO_PADDING_LEFT,
    MUSETALK_HQ_AUDIO_PADDING_RIGHT,
    MUSETALK_HQ_EXTRA_MARGIN,
    MUSETALK_HQ_LEFT_CHEEK_WIDTH,
    MUSETALK_HQ_RIGHT_CHEEK_WIDTH,
    MUSETALK_PYTHON,
    MUSETALK_USE_FLOAT16,
    MUSETALK_VERSION,
    TMP_DIR,
)
from app.video.ffmpeg import (
    concat_videos,
    apply_natural_camera_motion,
    create_avatar_source_video,
    cut_audio,
    create_looped_source_video,
    normalize_video_size,
    normalize_speech_audio,
    probe_duration,
    replace_audio,
    shift_audio_for_lipsync,
)
from app.avatar.liveportrait import render_liveportrait_motion


class MuseTalkError(RuntimeError):
    pass


def _python_command() -> list[str]:
    parts = MUSETALK_PYTHON.split()
    if not parts:
        raise MuseTalkError("MUSETALK_PYTHON is empty")
    return parts


def _validate_musetalk() -> tuple[Path, Path]:
    if not MUSETALK_DIR.exists():
        raise MuseTalkError(f"MuseTalk directory not found: {MUSETALK_DIR}")

    if MUSETALK_VERSION == "v15":
        unet_path = MUSETALK_DIR / "models" / "musetalkV15" / "unet.pth"
        config_path = MUSETALK_DIR / "models" / "musetalkV15" / "musetalk.json"
    else:
        unet_path = MUSETALK_DIR / "models" / "musetalk" / "pytorch_model.bin"
        config_path = MUSETALK_DIR / "models" / "musetalk" / "musetalk.json"

    required = [
        unet_path,
        config_path,
        MUSETALK_DIR / "models" / "whisper" / "config.json",
        MUSETALK_DIR / "models" / "sd-vae" / "config.json",
        MUSETALK_DIR / "models" / "face-parse-bisent" / "79999_iter.pth",
    ]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise MuseTalkError(
            "MuseTalk models are incomplete. Run external\\MuseTalk\\download_weights.bat "
            "or place weights manually. Missing: " + "; ".join(missing)
        )
    return unet_path, config_path


def _write_inference_config(config_path: Path, image_path: Path, audio_path: Path, result_name: str) -> None:
    image_value = image_path.resolve().as_posix()
    audio_value = audio_path.resolve().as_posix()
    config_path.write_text(
        "\n".join(
            [
                "task_0:",
                f' video_path: "{image_value}"',
                f' audio_path: "{audio_value}"',
                f' result_name: "{result_name}"',
                "",
            ]
        ),
        encoding="utf-8",
    )


def _find_result(result_dir: Path, result_name: str) -> Path:
    matches = list(result_dir.rglob(result_name))
    if not matches:
        matches = list(result_dir.rglob("*.mp4"))
    if not matches:
        raise MuseTalkError(f"MuseTalk did not produce an MP4 in {result_dir}")
    return max(matches, key=lambda path: path.stat().st_mtime)


def _run_musetalk(
    config_path: Path,
    result_dir: Path,
    output_name: str,
    fps: int,
    *,
    extra_margin: int | None = None,
    audio_padding_left: int | None = None,
    audio_padding_right: int | None = None,
    left_cheek_width: int | None = None,
    right_cheek_width: int | None = None,
) -> Path:
    unet_path, unet_config = _validate_musetalk()
    command = [
        *_python_command(),
        "-m",
        "scripts.inference",
        "--inference_config",
        str(config_path),
        "--result_dir",
        str(result_dir),
        "--unet_model_path",
        str(unet_path),
        "--unet_config",
        str(unet_config),
        "--version",
        MUSETALK_VERSION,
        "--fps",
        str(fps),
        "--batch_size",
        str(MUSETALK_BATCH_SIZE),
        "--gpu_id",
        str(MUSETALK_GPU_ID),
        "--output_vid_name",
        output_name,
    ]
    if extra_margin is not None:
        command.extend(["--extra_margin", str(extra_margin)])
    if audio_padding_left is not None:
        command.extend(["--audio_padding_length_left", str(audio_padding_left)])
    if audio_padding_right is not None:
        command.extend(["--audio_padding_length_right", str(audio_padding_right)])
    if left_cheek_width is not None:
        command.extend(["--left_cheek_width", str(left_cheek_width)])
    if right_cheek_width is not None:
        command.extend(["--right_cheek_width", str(right_cheek_width)])
    if MUSETALK_FFMPEG_PATH:
        command.extend(["--ffmpeg_path", MUSETALK_FFMPEG_PATH])
    if MUSETALK_USE_FLOAT16:
        command.append("--use_float16")

    result = subprocess.run(
        command,
        cwd=MUSETALK_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise MuseTalkError(
            "MuseTalk inference failed.\nSTDOUT:\n"
            + result.stdout[-4000:]
            + "\nSTDERR:\n"
            + result.stderr[-4000:]
        )
    return _find_result(result_dir, output_name)


def _run_musetalk_avatar(
    avatar_dir: Path,
    audio_path: Path,
    output_path: Path,
    fps: int,
    *,
    high_quality: bool = False,
) -> None:
    unet_path, unet_config = _validate_musetalk()
    command = [
        *_python_command(),
        str((MUSETALK_DIR.parent.parent / "scripts" / "musetalk_avatar_inference.py").resolve()),
        "--musetalk_dir",
        str(MUSETALK_DIR),
        "--avatar_dir",
        str(avatar_dir),
        "--audio_path",
        str(audio_path),
        "--output_path",
        str(output_path),
        "--unet_model_path",
        str(unet_path),
        "--unet_config",
        str(unet_config),
        "--whisper_dir",
        str(MUSETALK_DIR / "models" / "whisper"),
        "--version",
        MUSETALK_VERSION,
        "--fps",
        str(fps),
        "--batch_size",
        str(MUSETALK_BATCH_SIZE),
        "--gpu_id",
        str(MUSETALK_GPU_ID),
    ]
    if high_quality:
        command.extend(
            [
                "--audio_padding_length_left",
                str(MUSETALK_HQ_AUDIO_PADDING_LEFT),
                "--audio_padding_length_right",
                str(MUSETALK_HQ_AUDIO_PADDING_RIGHT),
                "--left_cheek_width",
                str(MUSETALK_HQ_LEFT_CHEEK_WIDTH),
                "--right_cheek_width",
                str(MUSETALK_HQ_RIGHT_CHEEK_WIDTH),
            ]
        )
    if MUSETALK_FFMPEG_PATH:
        command.extend(["--ffmpeg_path", MUSETALK_FFMPEG_PATH])
    if MUSETALK_USE_FLOAT16:
        command.append("--use_float16")

    result = subprocess.run(
        command,
        cwd=MUSETALK_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise MuseTalkError(
            "MuseTalk avatar inference failed.\nSTDOUT:\n"
            + result.stdout[-4000:]
            + "\nSTDERR:\n"
            + result.stderr[-4000:]
        )


def _is_musetalk_avatar_dir(path: Path) -> bool:
    return (
        path.is_dir()
        and (path / "full_imgs").exists()
        and (path / "coords.pkl").exists()
        and (path / "mask").exists()
        and (path / "mask_coords.pkl").exists()
        and (path / "latents.pt").exists()
    )


def _render_with_musetalk_avatar(
    avatar_dir: Path,
    audio_path: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    high_quality: bool,
    progress_callback: Callable[[int, str], None] | None = None,
) -> None:
    work_dir = TMP_DIR / output_path.stem / "musetalk_avatar"
    source_audio_path = audio_path
    work_dir.mkdir(parents=True, exist_ok=True)
    if high_quality:
        if progress_callback:
            progress_callback(12, "Normalizing speech audio")
        source_audio_path = work_dir / "normalized_audio.wav"
        normalize_speech_audio(audio_path, source_audio_path)
    if abs(MUSETALK_AUDIO_OFFSET_SECONDS) >= 0.001:
        if progress_callback:
            progress_callback(14, "Applying lipsync audio offset")
        shifted_audio_path = work_dir / "lipsync_audio.wav"
        shift_audio_for_lipsync(source_audio_path, shifted_audio_path, MUSETALK_AUDIO_OFFSET_SECONDS)
        source_audio_path = shifted_audio_path

    duration = probe_duration(source_audio_path)
    chunk_count = max(1, math.ceil(duration / MUSETALK_CHUNK_SECONDS))
    chunks_dir = work_dir / "audio_chunks"
    generated_chunks_dir = work_dir / "video_chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    generated_chunks_dir.mkdir(parents=True, exist_ok=True)

    generated_chunks: list[Path] = []
    for index in range(chunk_count):
        start = index * MUSETALK_CHUNK_SECONDS
        chunk_duration = min(MUSETALK_CHUNK_SECONDS, duration - start)
        chunk_audio = chunks_dir / f"chunk_{index:04d}.wav"
        chunk_output = generated_chunks_dir / f"chunk_{index:04d}.mp4"
        if progress_callback:
            progress_callback(20 + int(index / chunk_count * 65), f"Preparing avatar chunk {index + 1}/{chunk_count}")
        cut_audio(source_audio_path, chunk_audio, start, chunk_duration)
        if progress_callback:
            progress_callback(25 + int(index / chunk_count * 65), f"Running MuseTalk avatar chunk {index + 1}/{chunk_count}")
        _run_musetalk_avatar(
            avatar_dir=avatar_dir,
            audio_path=chunk_audio,
            output_path=chunk_output,
            fps=fps,
            high_quality=high_quality,
        )
        result_duration = probe_duration(chunk_output)
        if result_duration + 0.5 < chunk_duration:
            raise MuseTalkError(
                f"MuseTalk avatar chunk {index + 1} is too short: "
                f"{result_duration:.2f}s generated for {chunk_duration:.2f}s audio"
            )
        generated_chunks.append(chunk_output)

    if progress_callback:
        progress_callback(92, "Concatenating MuseTalk avatar chunks")
    merged_output_path = work_dir / "merged.mp4"
    if len(generated_chunks) == 1:
        shutil.copy2(generated_chunks[0], merged_output_path)
    else:
        concat_videos(generated_chunks, merged_output_path, work_dir / "concat.txt")
    if progress_callback:
        progress_callback(95, "Normalizing output video")
    normalize_video_size(merged_output_path, output_path, width, height)
    if abs(MUSETALK_AUDIO_OFFSET_SECONDS) >= 0.001:
        if progress_callback:
            progress_callback(97, "Restoring original audio")
        audio_restored_path = work_dir / "audio_restored.mp4"
        replace_audio(output_path, audio_path, audio_restored_path)
        shutil.copy2(audio_restored_path, output_path)


def render_with_musetalk(
    image_path: Path,
    audio_path: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
    high_quality: bool = False,
    motion_template: str = "presenter",
    progress_callback: Callable[[int, str], None] | None = None,
) -> None:
    if _is_musetalk_avatar_dir(image_path):
        if progress_callback:
            progress_callback(10, "Using MuseTalk virtual avatar assets")
        _render_with_musetalk_avatar(
            avatar_dir=image_path,
            audio_path=audio_path,
            output_path=output_path,
            width=width,
            height=height,
            fps=fps,
            high_quality=high_quality,
            progress_callback=progress_callback,
        )
        return

    work_dir = TMP_DIR / output_path.stem / "musetalk"
    source_audio_path = audio_path
    if high_quality:
        if progress_callback:
            progress_callback(12, "Normalizing speech audio")
        source_audio_path = work_dir / "normalized_audio.wav"
        normalize_speech_audio(audio_path, source_audio_path)
    if abs(MUSETALK_AUDIO_OFFSET_SECONDS) >= 0.001:
        if progress_callback:
            progress_callback(14, "Applying lipsync audio offset")
        shifted_audio_path = work_dir / "lipsync_audio.wav"
        shift_audio_for_lipsync(source_audio_path, shifted_audio_path, MUSETALK_AUDIO_OFFSET_SECONDS)
        source_audio_path = shifted_audio_path

    duration = probe_duration(source_audio_path)
    chunk_count = max(1, math.ceil(duration / MUSETALK_CHUNK_SECONDS))
    chunks_dir = work_dir / "audio_chunks"
    results_dir = work_dir / "results"
    final_chunks_dir = work_dir / "video_chunks"
    for path in (chunks_dir, results_dir, final_chunks_dir):
        path.mkdir(parents=True, exist_ok=True)

    generated_chunks: list[Path] = []
    for index in range(chunk_count):
        start = index * MUSETALK_CHUNK_SECONDS
        chunk_duration = min(MUSETALK_CHUNK_SECONDS, duration - start)
        chunk_audio = chunks_dir / f"chunk_{index:04d}.wav"
        chunk_video_name = f"chunk_{index:04d}.mp4"
        chunk_output = final_chunks_dir / chunk_video_name
        config_path = work_dir / f"chunk_{index:04d}.yaml"
        if progress_callback:
            progress = 20 + int(index / chunk_count * 65)
            progress_callback(progress, f"Preparing MuseTalk chunk {index + 1}/{chunk_count}")
        cut_audio(source_audio_path, chunk_audio, start, chunk_duration)
        chunk_source_video = chunks_dir / f"source_{index:04d}.mp4"
        if image_path.suffix.lower() in ALLOWED_VIDEO_EXTENSIONS:
            create_looped_source_video(
                input_path=image_path,
                output_path=chunk_source_video,
                duration=chunk_duration,
                width=width,
                height=height,
                fps=fps,
            )
        elif high_quality:
            used_liveportrait = render_liveportrait_motion(
                image_path=image_path,
                output_path=chunk_source_video,
                duration=chunk_duration,
                width=width,
                height=height,
                fps=fps,
                motion_template=motion_template,
            )
            if progress_callback and used_liveportrait:
                progress_callback(progress + 2, f"Prepared LivePortrait motion {index + 1}/{chunk_count}")
        else:
            create_avatar_source_video(
                image_path=image_path,
                output_path=chunk_source_video,
                duration=chunk_duration,
                width=width,
                height=height,
                fps=fps,
            )
        _write_inference_config(config_path, chunk_source_video, chunk_audio, chunk_video_name)
        if progress_callback:
            progress = 25 + int(index / chunk_count * 65)
            progress_callback(progress, f"Running MuseTalk chunk {index + 1}/{chunk_count}")
        result_path = _run_musetalk(
            config_path,
            results_dir / f"chunk_{index:04d}",
            chunk_video_name,
            fps,
            extra_margin=MUSETALK_HQ_EXTRA_MARGIN if high_quality else None,
            audio_padding_left=MUSETALK_HQ_AUDIO_PADDING_LEFT if high_quality else None,
            audio_padding_right=MUSETALK_HQ_AUDIO_PADDING_RIGHT if high_quality else None,
            left_cheek_width=MUSETALK_HQ_LEFT_CHEEK_WIDTH if high_quality else None,
            right_cheek_width=MUSETALK_HQ_RIGHT_CHEEK_WIDTH if high_quality else None,
        )
        result_duration = probe_duration(result_path)
        if result_duration + 0.5 < chunk_duration:
            raise MuseTalkError(
                f"MuseTalk chunk {index + 1} is too short: "
                f"{result_duration:.2f}s generated for {chunk_duration:.2f}s audio"
            )
        shutil.copy2(result_path, chunk_output)
        generated_chunks.append(chunk_output)

    if progress_callback:
        progress_callback(92, "Concatenating MuseTalk chunks")
    merged_output_path = work_dir / "merged.mp4"
    if len(generated_chunks) == 1:
        shutil.copy2(generated_chunks[0], merged_output_path)
    else:
        concat_videos(generated_chunks, merged_output_path, work_dir / "concat.txt")
    if progress_callback:
        progress_callback(95, "Normalizing output video")
    normalize_video_size(merged_output_path, output_path, width, height)
    if abs(MUSETALK_AUDIO_OFFSET_SECONDS) >= 0.001:
        if progress_callback:
            progress_callback(97, "Restoring original audio")
        audio_restored_path = work_dir / "audio_restored.mp4"
        replace_audio(output_path, audio_path, audio_restored_path)
        shutil.copy2(audio_restored_path, output_path)
    if high_quality and AVATAR_NATURAL_MOTION_ENABLED:
        if progress_callback:
            progress_callback(98, "Applying natural body motion")
        natural_motion_path = work_dir / "natural_motion.mp4"
        apply_natural_camera_motion(
            input_path=output_path,
            output_path=natural_motion_path,
            width=width,
            height=height,
            strength=AVATAR_NATURAL_MOTION_STRENGTH,
        )
        shutil.copy2(natural_motion_path, output_path)
    output_duration = probe_duration(output_path)
    if output_duration + 0.5 < duration:
        raise MuseTalkError(
            f"Output video is too short: {output_duration:.2f}s generated for {duration:.2f}s audio"
        )
