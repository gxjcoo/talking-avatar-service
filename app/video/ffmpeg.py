import json
import subprocess
from pathlib import Path


class MediaError(RuntimeError):
    pass


def run_command(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, check=False)


def probe_duration(path: Path) -> float:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "Unable to inspect media duration")
    payload = json.loads(result.stdout)
    duration = float(payload["format"]["duration"])
    if duration <= 0:
        raise MediaError("Media duration must be greater than zero")
    return duration


def render_demo_talking_video(
    image_path: Path,
    audio_path: Path,
    output_path: Path,
    width: int,
    height: int,
    fps: int,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scale_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        "format=yuv420p"
    )
    command = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-framerate",
        str(fps),
        "-i",
        str(image_path),
        "-i",
        str(audio_path),
        "-vf",
        scale_filter,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-tune",
        "stillimage",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to render video")


def create_avatar_source_video(
    image_path: Path,
    output_path: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scale_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        "format=yuv420p"
    )
    command = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-framerate",
        str(fps),
        "-i",
        str(image_path),
        "-t",
        f"{duration:.3f}",
        "-vf",
        scale_filter,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to create avatar source video")


def create_animated_avatar_source_video(
    image_path: Path,
    output_path: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
    motion_template: str = "presenter",
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frames = max(1, int(duration * fps))
    scale_width = int(width * 1.12)
    scale_height = int(height * 1.12)
    templates = {
        "still": {
            "zoom": "1",
            "x": "iw/2-(iw/zoom/2)",
            "y": "ih/2-(ih/zoom/2)",
        },
        "breathing": {
            "zoom": "1+0.010*sin(on*2*PI/130)",
            "x": "iw/2-(iw/zoom/2)",
            "y": "ih/2-(ih/zoom/2)+4*sin(on*2*PI/160)",
        },
        "nod": {
            "zoom": "1.006+0.006*sin(on*2*PI/150)",
            "x": "iw/2-(iw/zoom/2)",
            "y": "ih/2-(ih/zoom/2)+9*sin(on*2*PI/115)",
        },
        "sway": {
            "zoom": "1.008+0.005*sin(on*2*PI/150)",
            "x": "iw/2-(iw/zoom/2)+12*sin(on*2*PI/130)",
            "y": "ih/2-(ih/zoom/2)+3*sin(on*2*PI/170)",
        },
        "presenter": {
            "zoom": "1+0.012*sin(on*2*PI/150)",
            "x": "iw/2-(iw/zoom/2)+8*sin(on*2*PI/120)",
            "y": "ih/2-(ih/zoom/2)+5*sin(on*2*PI/170)",
        },
    }
    selected = templates.get(motion_template, templates["presenter"])
    motion_filter = (
        f"scale={scale_width}:{scale_height}:force_original_aspect_ratio=increase,"
        f"crop={scale_width}:{scale_height},"
        "zoompan="
        f"z='{selected['zoom']}':"
        f"x='{selected['x']}':"
        f"y='{selected['y']}':"
        f"d={frames}:s={width}x{height}:fps={fps},"
        "format=yuv420p"
    )
    command = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-i",
        str(image_path),
        "-vf",
        motion_filter,
        "-t",
        f"{duration:.3f}",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to create animated avatar source video")


def create_looped_source_video(
    input_path: Path,
    output_path: Path,
    duration: float,
    width: int,
    height: int,
    fps: int,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scale_filter = (
        f"fps={fps},"
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        "format=yuv420p"
    )
    command = [
        "ffmpeg",
        "-y",
        "-stream_loop",
        "-1",
        "-i",
        str(input_path),
        "-t",
        f"{duration:.3f}",
        "-vf",
        scale_filter,
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to create looped source video")


def normalize_speech_audio(input_path: Path, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-af",
        "highpass=f=80,lowpass=f=8000,dynaudnorm=f=75:g=15,loudnorm=I=-16:TP=-1.5:LRA=11",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to normalize speech audio")


def shift_audio_for_lipsync(input_path: Path, output_path: Path, offset_seconds: float) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    duration = probe_duration(input_path)
    if abs(offset_seconds) < 0.001:
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(output_path),
        ]
    elif offset_seconds > 0:
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-af",
            f"atrim=start={offset_seconds:.3f},asetpts=PTS-STARTPTS,apad,atrim=0:{duration:.3f}",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(output_path),
        ]
    else:
        delay_ms = int(abs(offset_seconds) * 1000)
        command = [
            "ffmpeg",
            "-y",
            "-i",
            str(input_path),
            "-vn",
            "-af",
            f"adelay={delay_ms}:all=1,atrim=0:{duration:.3f}",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "16000",
            "-ac",
            "1",
            str(output_path),
        ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to shift lipsync audio")


def replace_audio(video_path: Path, audio_path: Path, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-shortest",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to replace video audio")


def apply_natural_camera_motion(
    input_path: Path,
    output_path: Path,
    width: int,
    height: int,
    strength: float = 1.0,
) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    safe_strength = max(0.0, min(strength, 2.0))
    zoom = 1.018 + 0.010 * safe_strength
    sway = 3.5 * safe_strength
    bob = 2.5 * safe_strength
    filter_expr = (
        f"scale=ceil({width}*{zoom}/2)*2:ceil({height}*{zoom}/2)*2,"
        f"crop={width}:{height}:"
        f"x='(in_w-out_w)/2+{sway:.3f}*sin(t*2*PI/4.7)':"
        f"y='(in_h-out_h)/2+{bob:.3f}*sin(t*2*PI/5.9)',"
        "format=yuv420p"
    )
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-vf",
        filter_expr,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to apply natural camera motion")


def cut_audio(input_path: Path, output_path: Path, start_seconds: float, duration: float) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{start_seconds:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        str(input_path),
        "-vn",
        "-acodec",
        "pcm_s16le",
        "-ar",
        "16000",
        "-ac",
        "1",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to cut audio")


def concat_videos(video_paths: list[Path], output_path: Path, list_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    list_path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for path in video_paths:
        normalized = path.resolve().as_posix().replace("'", "'\\''")
        lines.append(f"file '{normalized}'")
    list_path.write_text("\n".join(lines), encoding="utf-8")
    command = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
        "-c",
        "copy",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to concatenate videos")


def normalize_video_size(input_path: Path, output_path: Path, width: int, height: int) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    scale_filter = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        "format=yuv420p"
    )
    command = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-vf",
        scale_filter,
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-c:a",
        "aac",
        "-b:a",
        "160k",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    result = run_command(command)
    if result.returncode != 0:
        raise MediaError(result.stderr.strip() or "FFmpeg failed to normalize video size")
