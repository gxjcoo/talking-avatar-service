# Talking Avatar Service

[![CI](https://github.com/gxjcoo/talking-avatar-service/actions/workflows/ci.yml/badge.svg)](https://github.com/gxjcoo/talking-avatar-service/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[中文文档 (README_CN.md)](./README_CN.md)

Wrap script-only talking-head models (**MuseTalk / LivePortrait**) into a **production-ready HTTP service** with a SQLite job queue, state machine, automatic audio chunking, FFmpeg stitching, retry handling, and a built-in web admin console.

Upload an audio clip + pick an avatar → queued background rendering → download normalized MP4. No hand-editing YAML files, no manual FFmpeg pipelines, no babysitting terminal logs.

> This repository contains the **service layer (~2,000 LOC)**: REST API, job queue, state machine, storage, backend adapters, and web dashboard.
> Model weights and upstream repos are intentionally excluded; see [Connecting Real Models](#connecting-real-models).

---

## Why This Service?

| Raw Model Scripts | Talking Avatar Service |
| --- | --- |
| Hand-write YAML per audio clip | Single `POST /api/jobs` request |
| Manually slice long audio | Auto-chunked by `MUSETALK_CHUNK_SECONDS` |
| Manually stitch segments | Auto FFmpeg concat + resolution/FPS normalization |
| Watch terminal scroll for progress | `GET /api/jobs/{id}` returns `0-100` progress & stage logs |
| Crash means restart from scratch | Persistent failure state + one-click `retry` |
| Local manual execution only | Clean HTTP JSON API ready for any external workflow |

## Architecture

```text
                       ┌────────────────────────────────────────────┐
  Browser / Clients →  │  FastAPI (app/main.py)                     │
                       │   ├── /              Admin UI (Jinja2)     │
                       │   └── /api/*         REST JSON API         │
                       └────────────────────┬───────────────────────┘
                                            │ write job (SQLite)
                                            ▼
                       ┌────────────────────────────────────────────┐
                       │  JobWorker (app/jobs/worker.py)            │
                       │   Single-thread queue poller & state sync  │
                       └────────────────────┬───────────────────────┘
                                            │ get_avatar_backend(mode)
                       ┌────────────────────▼───────────────────────┐
                       │  AvatarBackend (app/avatar/backend.py)     │
                       │   ├── DemoAvatarBackend      FFmpeg demo   │
                       │   ├── MuseTalkBackend        v1.5 lip-sync │
                       │   └── MuseTalkHighQualityBackend           │
                       │         └── LivePortrait / FFmpeg fallback │
                       └────────────────────┬───────────────────────┘
                                            ▼
                         data/outputs/<job_id>.mp4 → /api/jobs/{id}/download
```

Swapping MuseTalk for LatentSync or a cloud rendering API only requires implementing a new `AvatarBackend` — the queue, REST API, and web dashboard remain untouched.

## Key Features

- **3 Pluggable Backends**: `demo` (CPU-only full pipeline check), `musetalk` (real-time lip-sync), and `musetalk_hq` (lip-sync + micro-expression motion base).
- **Avatars as Assets**: Point `MUSETALK_AVATAR_DIR` at preprocessed avatar directories; the service auto-discovers readiness, frame counts, durations, and cached preview MP4s.
- **9 Motion Templates**: Uses LivePortrait expressions (`talking` / `wink` / `open_lip` / `laugh` / `shy`) when available, gracefully falling back to FFmpeg motion (`presenter` / `breathing` / `nod` / `sway` / `still`).
- **Full Job Lifecycle**: `queued → running → completed / failed / cancelled` with structured event streams.
- **Zero Heavy Infra**: SQLite + a single `threading.Thread` worker (intentionally single-concurrency to avoid GPU OOM). No Redis or Celery required.

## Quick Start (No GPU Required)

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows:     .venv\Scripts\activate
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000> to access the web dashboard, or submit a job via `curl`:

```bash
curl -X POST http://127.0.0.1:8000/api/jobs \
  -F "avatar_id=girl_01" \
  -F "audio=@voice.wav" \
  -F "mode=musetalk_hq" \
  -F "quality=1080p"
```

## REST API

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/avatars` | List discovered avatars (id, name, frames, duration, readiness) |
| `GET` | `/api/avatars/{id}/preview` | Cached avatar preview MP4 (auto-synthesized via FFmpeg) |
| `POST` | `/api/jobs` | Create a render job (`multipart/form-data`) |
| `GET` | `/api/jobs` | List jobs |
| `GET` | `/api/jobs/{id}` | Job detail + structured event stream |
| `POST` | `/api/jobs/{id}/cancel` | Cancel a `queued` job |
| `POST` | `/api/jobs/{id}/retry` | Retry a terminal job |
| `GET` | `/api/jobs/{id}/download` | Download rendered MP4 |
| `GET` | `/api/queue` | Live queue snapshot |

## Connecting Real Models

Weights and upstream repositories are not committed due to size. See [`.env.example`](.env.example), [`downloads.txt`](downloads.txt), and [`README_CN.md`](README_CN.md#接入真实模型) for full Windows/Linux setup scripts for MuseTalk v1.5 and LivePortrait.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE) © 2026 [gxjcoo](https://github.com/gxjcoo)
