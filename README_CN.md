# Talking Avatar Service

[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110%2B-009688)](https://fastapi.tiangolo.com/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

把 **MuseTalk / LivePortrait 这类"只能跑脚本"的口播模型，包成一个能排队、能查询、能下载、能被外部系统调用的服务。**

上传一段音频 + 选一个形象 → 后台队列生成 → 拿到 MP4。中间不需要你手动改 YAML、不手拼 FFmpeg 命令、不盯着终端数第几段。

> 这个仓库只包含**服务层**（约 2000 行）：API、任务队列、状态机、存储、后端适配、管理台。
> 模型权重和上游仓库不进仓库，按 [models.md](#接入真实模型) 自行准备。

---

## 为什么需要它

直接跑 MuseTalk 的真实体验是这样的：

| 裸脚本 | 这个服务 |
|---|---|
| 手动写 `yaml` 配置每段音频 | 一个 `POST /api/jobs` |
| 长音频要自己切片 | 按 `MUSETALK_CHUNK_SECONDS` 自动切 |
| 切片要自己拼接 | FFmpeg 自动拼接 + 统一分辨率 |
| 进度只能看终端滚屏 | `GET /api/jobs/{id}` 返回 0–100 与阶段文案 |
| 崩了要从头再来 | 失败记录 + `retry` 一键重跑 |
| 只能本机手动点 | 有 HTTP API，能接进任何系统 |

## 架构

```text
                     ┌──────────────────────────────────────────┐
  浏览器 / 外部系统 → │  FastAPI (app/main.py)                   │
                     │   ├── /              管理台 (Jinja2)      │
                     │   └── /api/*         对外 JSON API        │
                     └───────────────┬──────────────────────────┘
                                     │ 写入 job（SQLite）
                                     ▼
                     ┌──────────────────────────────────────────┐
                     │  JobWorker (app/jobs/worker.py)          │
                     │   单线程轮询，取队列 → 渲染 → 写状态      │
                     └───────────────┬──────────────────────────┘
                                     │ get_avatar_backend(mode)
                     ┌───────────────▼──────────────────────────┐
                     │  AvatarBackend 抽象 (app/avatar/backend) │
                     │   ├── DemoAvatarBackend      FFmpeg 演示  │
                     │   ├── MuseTalkBackend        v15 真实     │
                     │   └── MuseTalkHighQualityBackend          │
                     │         └── LivePortrait 微动 / FFmpeg 回退│
                     └───────────────┬──────────────────────────┘
                                     ▼
                       data/outputs/<job_id>.mp4  →  /api/jobs/{id}/download
```

分层的好处：换掉 MuseTalk 换成 LatentSync、换成任意云端 API，只要再实现一个 `AvatarBackend`，上层队列、API、管理台一行不用改。

## 特性

- **三种后端**：`demo`（无需 GPU，验证全链路）、`musetalk`（真实对口型）、`musetalk_hq`（真实对口型 + 微动底片）
- **形象即资产**：`avatar_id` 指向一个预处理好的形象目录，服务自动扫出可用列表、帧数、时长、预览视频
- **9 种微动模板**：LivePortrait 可用时走真实表情（`talking` / `wink` / `open_lip` / `laugh` / `shy`），缺失时自动回退 FFmpeg 轻量微动（`presenter` / `breathing` / `nod` / `sway` / `still`）
- **完整任务生命周期**：queued → running → completed / failed / canceled，含事件流
- **零框架依赖的重量级部分**：数据库就是 SQLite，队列就是一个 `threading.Thread`，没有 Redis、没有 Celery
- **配置全走环境变量**：`app/config.py` 里没有任何硬编码路径

## 快速开始（5 分钟，不需要 GPU）

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。没有形象素材时列表为空，此时走 `demo` 后端可直接验证：上传音频即生成一段"静态图 + 音轨"的 MP4，用来确认上传、队列、进度、下载四处都通。

Windows 也可以双击 `scripts/start_dev.bat`（带 `--reload`）。

## API

| 方法 | 路径 | 说明 |
|---|---|---|
| `GET` | `/api/avatars` | 可用形象列表（id / name / 帧数 / 时长 / 是否就绪） |
| `GET` | `/api/avatars/{id}/preview` | 形象预览 MP4（首次访问自动用 FFmpeg 合成并缓存） |
| `POST` | `/api/jobs` | 创建生成任务（`multipart/form-data`） |
| `GET` | `/api/jobs` | 任务列表 |
| `GET` | `/api/jobs/{id}` | 单个任务详情 + 事件流 |
| `POST` | `/api/jobs/{id}/cancel` | 取消（仅 `queued` 可取消） |
| `POST` | `/api/jobs/{id}/retry` | 重试（仅终态可重试） |
| `GET` | `/api/jobs/{id}/download` | 下载成品 MP4 |
| `GET` | `/api/queue` | 队列快照 |

`POST /api/jobs` 表单字段：

| 字段 | 必填 | 取值 |
|---|---|---|
| `avatar_id` | ✅ | 形象 id（同时作为微动底片来源） |
| `audio` | ✅ | 音频文件，≤ 10 分钟 |
| `title` | | 默认 `Untitled video` |
| `mode` | | `demo` / `musetalk` / `musetalk_hq`，默认 `musetalk` |
| `aspect_ratio` | | `9:16`（默认）/ `16:9` |
| `quality` | | `720p`（默认）/ `1080p` |

输出分辨率：`9:16` → 720×1280 或 1080×1920；`16:9` → 1280×720 或 1920×1080；统一 25 fps。

```bash
curl -X POST http://127.0.0.1:8000/api/jobs \
  -F "avatar_id=girl_01" \
  -F "audio=@voice.wav" \
  -F "mode=musetalk_hq" \
  -F "quality=1080p"
```

## 真实生成流程

1. 校验音频时长（上限 10 分钟）
2. 按 `MUSETALK_CHUNK_SECONDS` 切成小段
3. 把形象帧序列转成对应时长 / 比例 / 分辨率的临时底片
4. 为每段生成 MuseTalk 推理配置
5. 调用 MuseTalk 1.5 逐段推理
6. FFmpeg 拼接成完整 MP4
7. 归一化到任务指定的分辨率与帧率
8. 全程回写进度到数据库，管理台与 API 同步可见

## 接入真实模型

> 权重和上游仓库体积巨大（数十 GB），不进本仓库。本仓库另外提供 `downloads.txt` 记录用过的下载地址。

### 目录约定

```text
<项目根>/
├── external/
│   ├── MuseTalk/           # 上游仓库 + .venv + models/
│   └── LivePortrait/       # 可选，pretrained_weights/
└── avatars/                # 形象素材库（MUSETALK_AVATAR_DIR 可改指向别处）
```

### MuseTalk

```powershell
# Windows
scripts\setup_musetalk_windows.bat      # 建 venv + 装 torch 2.0.1 / mmcv / mmpose
scripts\download_musetalk_weights.bat   # 拉 musetalkV15 + sd-vae + whisper
```

torch 大包断了就反复跑 `scripts\resume_download_torch.bat`（`curl -C -` 断点续传）。

### LivePortrait（可选，用于真实微表情）

```bash
huggingface-cli download KlingTeam/LivePortrait --local-dir external/LivePortrait/pretrained_weights
```

没有权重也不影响使用，`musetalk_hq` 会自动回退到 FFmpeg 轻量微动。

### 形象素材格式

`MUSETALK_AVATAR_DIR` 下每个子目录就是一个形象，就绪判定要求同时满足：

```text
avatars/girl_01/
├── full_imgs/00000001.png   # 帧序列，用于合成预览与底片
├── coords.pkl               # MuseTalk 预处理产物
├── latents.pt               # MuseTalk 预处理产物
├── avator_info.json         # 显示名（可选）
├── status.json              # {"status":"ready","avatar_model":"musetalk"}
└── model_type.txt           # 可选，覆盖模型类型
```

`coords.pkl` / `latents.pt` 由上游客化流程（`musetalk/utils/preprocessing`）生成。

## 配置

全部环境变量见 [`.env.example`](.env.example)。服务直接读进程环境变量，不自动加载 `.env`：

```powershell
$env:MUSETALK_DIR="D:\models\MuseTalk"
$env:MUSETALK_PYTHON="D:\models\MuseTalk\.venv\Scripts\python.exe"
$env:MUSETALK_AVATAR_DIR="D:\avatars"
python -m uvicorn app.main:app --port 8000
```

## 目录结构

```text
app/
├── main.py            FastAPI 组装 + 页面路由
├── config.py          全部配置（环境变量优先）
├── db.py              SQLite 建表与连接
├── api/routes.py      /api/* JSON 接口
├── jobs/
│   ├── repository.py  任务与事件的读写、状态机
│   └── worker.py      单线程队列消费
├── avatar/
│   ├── backend.py     后端抽象 + 工厂
│   ├── musetalk.py    MuseTalk 调用（切片/拼接/归一化）
│   ├── liveportrait.py LivePortrait 微动底片
│   └── assets.py      形象素材扫描与预览
├── assets/storage.py  上传落盘与校验
├── video/ffmpeg.py    探测/裁剪/拼接/渲染/归一化
├── templates/         Jinja2 管理台
└── static/            前端资源
scripts/               Windows 环境准备与权重下载
```

## 已知限制

- 单 GPU 单并发：worker 是单线程，这是刻意的（一张卡同时跑两个 MuseTalk 会互相拖死）
- SQLite + 内存队列：够单机用，多实例部署需要换成真队列
- 上传与输出同盘：没做对象存储抽象
- 只做"图 + 音频 → 口播视频"，字幕 / BGM / 封面 / 多平台发布仍是 roadmap

## Roadmap

- [ ] `LatentSync` 后端接入（高质量通道）
- [ ] 对象存储适配（S3 / OSS）
- [ ] 多卡并发调度
- [ ] 文本 → TTS → 视频的串联入口
- [ ] 字幕烧录 / BGM 混音 / 封面生成

## 致谢

服务层之外的一切归上游作者：

- [MuseTalk](https://github.com/TMElyralab/MuseTalk) — 实时口型驱动
- [LivePortrait](https://github.com/KwaiVGI/LivePortrait) — 肖像动画与表情驱动
- [FastAPI](https://fastapi.tiangolo.com/) / [Uvicorn](https://www.uvicorn.org/) / [FFmpeg](https://ffmpeg.org/)

## License

[MIT](LICENSE) © 2026 gxjcoo

上游模型与权重遵循各自的许可协议，商用前请自行确认。
