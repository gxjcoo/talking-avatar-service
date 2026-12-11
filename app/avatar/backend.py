from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.video.ffmpeg import render_demo_talking_video

from app.avatar.musetalk import render_with_musetalk


@dataclass(frozen=True)
class AvatarRenderOptions:
    mode: str
    width: int
    height: int
    fps: int
    motion_template: str = "presenter"
    progress_callback: Callable[[int, str], None] | None = None


class AvatarBackend:
    name = "base"

    def render(
        self,
        image_path: Path,
        audio_path: Path,
        output_path: Path,
        options: AvatarRenderOptions,
    ) -> None:
        raise NotImplementedError


class DemoAvatarBackend(AvatarBackend):
    name = "demo"

    def render(
        self,
        image_path: Path,
        audio_path: Path,
        output_path: Path,
        options: AvatarRenderOptions,
    ) -> None:
        render_demo_talking_video(
            image_path=image_path,
            audio_path=audio_path,
            output_path=output_path,
            width=options.width,
            height=options.height,
            fps=options.fps,
        )


class MuseTalkBackend(AvatarBackend):
    name = "musetalk"
    high_quality = False

    def render(
        self,
        image_path: Path,
        audio_path: Path,
        output_path: Path,
        options: AvatarRenderOptions,
    ) -> None:
        render_with_musetalk(
            image_path=image_path,
            audio_path=audio_path,
            output_path=output_path,
            width=options.width,
            height=options.height,
            fps=options.fps,
            high_quality=self.high_quality,
            motion_template=options.motion_template,
            progress_callback=options.progress_callback,
        )


class MuseTalkHighQualityBackend(MuseTalkBackend):
    name = "musetalk_hq"
    high_quality = True


def get_avatar_backend(mode: str) -> AvatarBackend:
    if mode == "musetalk_hq":
        return MuseTalkHighQualityBackend()
    if mode == "musetalk":
        return MuseTalkBackend()
    return DemoAvatarBackend()
