import argparse
import copy
import json
import os
import pickle
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import torch
from tqdm import tqdm
from transformers import WhisperModel


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--musetalk_dir", required=True)
    parser.add_argument("--avatar_dir", required=True)
    parser.add_argument("--audio_path", required=True)
    parser.add_argument("--output_path", required=True)
    parser.add_argument("--unet_model_path", required=True)
    parser.add_argument("--unet_config", required=True)
    parser.add_argument("--whisper_dir", required=True)
    parser.add_argument("--vae_type", default="sd-vae")
    parser.add_argument("--gpu_id", type=int, default=0)
    parser.add_argument("--fps", type=int, default=25)
    parser.add_argument("--batch_size", type=int, default=4)
    parser.add_argument("--version", default="v15", choices=["v1", "v15"])
    parser.add_argument("--audio_padding_length_left", type=int, default=3)
    parser.add_argument("--audio_padding_length_right", type=int, default=3)
    parser.add_argument("--left_cheek_width", type=int, default=110)
    parser.add_argument("--right_cheek_width", type=int, default=110)
    parser.add_argument("--parsing_mode", default="jaw")
    parser.add_argument("--ffmpeg_path", default="")
    parser.add_argument("--use_float16", action="store_true")
    return parser.parse_args()


def fast_check_ffmpeg() -> bool:
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        return True
    except Exception:
        return False


def read_images(paths: list[Path]) -> list[np.ndarray]:
    images = []
    for path in paths:
        image = cv2.imread(str(path))
        if image is None:
            raise RuntimeError(f"Unable to read avatar frame: {path}")
        images.append(image)
    return images


def sorted_pngs(path: Path) -> list[Path]:
    files = list(path.glob("*.png"))
    return sorted(files, key=lambda item: int(item.stem) if item.stem.isdigit() else item.stem)


def load_avatar_assets(avatar_dir: Path) -> dict:
    required = [
        avatar_dir / "full_imgs",
        avatar_dir / "mask",
        avatar_dir / "coords.pkl",
        avatar_dir / "mask_coords.pkl",
        avatar_dir / "latents.pt",
    ]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise RuntimeError("Avatar assets are incomplete: " + "; ".join(missing))

    with (avatar_dir / "coords.pkl").open("rb") as handle:
        coords = pickle.load(handle)
    with (avatar_dir / "mask_coords.pkl").open("rb") as handle:
        mask_coords = pickle.load(handle)

    latents = torch.load(avatar_dir / "latents.pt", map_location="cpu")
    frames = read_images(sorted_pngs(avatar_dir / "full_imgs"))
    masks = read_images(sorted_pngs(avatar_dir / "mask"))
    if not frames or not masks or not coords or not mask_coords or not latents:
        raise RuntimeError("Avatar assets are empty")
    return {
        "coords": coords,
        "mask_coords": mask_coords,
        "latents": latents,
        "frames": frames,
        "masks": masks,
    }


def main() -> None:
    args = parse_args()
    musetalk_dir = Path(args.musetalk_dir).resolve()
    avatar_dir = Path(args.avatar_dir).resolve()
    audio_path = Path(args.audio_path).resolve()
    output_path = Path(args.output_path).resolve()
    sys.path.insert(0, str(musetalk_dir))
    os.chdir(musetalk_dir)

    from musetalk.utils.audio_processor import AudioProcessor
    from musetalk.utils.blending import get_image_blending
    from musetalk.utils.utils import datagen, load_all_model

    if args.ffmpeg_path and not fast_check_ffmpeg():
        separator = ";" if sys.platform == "win32" else ":"
        os.environ["PATH"] = f"{args.ffmpeg_path}{separator}{os.environ['PATH']}"

    device = torch.device(f"cuda:{args.gpu_id}" if torch.cuda.is_available() else "cpu")
    vae, unet, pe = load_all_model(
        unet_model_path=args.unet_model_path,
        vae_type=args.vae_type,
        unet_config=args.unet_config,
        device=device,
    )
    timesteps = torch.tensor([0], device=device)
    if args.use_float16:
        pe = pe.half().to(device)
        vae.vae = vae.vae.half().to(device)
        unet.model = unet.model.half().to(device)
    else:
        pe = pe.to(device)
        vae.vae = vae.vae.to(device)
        unet.model = unet.model.to(device)

    weight_dtype = unet.model.dtype
    audio_processor = AudioProcessor(feature_extractor_path=args.whisper_dir)
    whisper = WhisperModel.from_pretrained(args.whisper_dir)
    whisper = whisper.to(device=device, dtype=weight_dtype).eval()
    whisper.requires_grad_(False)

    assets = load_avatar_assets(avatar_dir)
    tmp_dir = output_path.parent / f"{output_path.stem}_avatar_frames"
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    whisper_input_features, librosa_length = audio_processor.get_audio_feature(
        str(audio_path),
        weight_dtype=weight_dtype,
    )
    whisper_chunks = audio_processor.get_whisper_chunk(
        whisper_input_features,
        device,
        weight_dtype,
        whisper,
        librosa_length,
        fps=args.fps,
        audio_padding_length_left=args.audio_padding_length_left,
        audio_padding_length_right=args.audio_padding_length_right,
    )
    video_len = len(whisper_chunks)
    result_queue: queue.Queue[np.ndarray] = queue.Queue()
    frame_index = 0

    def process_frames() -> None:
        nonlocal frame_index
        while frame_index < video_len - 1:
            try:
                result_frame = result_queue.get(block=True, timeout=1)
            except queue.Empty:
                continue

            bbox = assets["coords"][frame_index % len(assets["coords"])]
            original_frame = copy.deepcopy(assets["frames"][frame_index % len(assets["frames"])])
            x1, y1, x2, y2 = bbox
            if x2 <= x1 or y2 <= y1:
                frame_index += 1
                continue
            result_frame = cv2.resize(result_frame.astype(np.uint8), (x2 - x1, y2 - y1))
            mask = assets["masks"][frame_index % len(assets["masks"])]
            mask_crop_box = assets["mask_coords"][frame_index % len(assets["mask_coords"])]
            combined_frame = get_image_blending(original_frame, result_frame, bbox, mask, mask_crop_box)
            cv2.imwrite(str(tmp_dir / f"{frame_index:08d}.png"), combined_frame)
            frame_index += 1

    process_thread = threading.Thread(target=process_frames)
    process_thread.start()

    generator = datagen(whisper_chunks, assets["latents"], args.batch_size)
    total = int(np.ceil(float(video_len) / args.batch_size))
    start_time = time.time()
    for whisper_batch, latent_batch in tqdm(generator, total=total):
        audio_feature_batch = pe(whisper_batch.to(device))
        latent_batch = latent_batch.to(device=device, dtype=unet.model.dtype)
        pred_latents = unet.model(
            latent_batch,
            timesteps,
            encoder_hidden_states=audio_feature_batch,
        ).sample
        pred_latents = pred_latents.to(device=device, dtype=vae.vae.dtype)
        reconstructed = vae.decode_latents(pred_latents)
        for result_frame in reconstructed:
            result_queue.put(result_frame)

    process_thread.join()
    print(f"Generated {frame_index} avatar frames in {time.time() - start_time:.2f}s")

    silent_video = output_path.parent / f"{output_path.stem}_silent.mp4"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "warning",
            "-r",
            str(args.fps),
            "-f",
            "image2",
            "-i",
            str(tmp_dir / "%08d.png"),
            "-vcodec",
            "libx264",
            "-vf",
            "format=yuv420p",
            "-crf",
            "18",
            str(silent_video),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "warning",
            "-i",
            str(audio_path),
            "-i",
            str(silent_video),
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            str(output_path),
        ],
        check=True,
    )
    shutil.rmtree(tmp_dir, ignore_errors=True)
    silent_video.unlink(missing_ok=True)

    metadata = {
        "avatar_dir": str(avatar_dir),
        "audio_path": str(audio_path),
        "output_path": str(output_path),
        "frames": frame_index,
    }
    print(json.dumps(metadata, ensure_ascii=False))


if __name__ == "__main__":
    main()
