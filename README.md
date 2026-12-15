# APPMO Studio

AI-powered generative symbolic music (**Text-to-MIDI**) studio built for **indie music producers** and **indie game developers**. Generates harmonically rich, non-cliché multi-track MIDI (`.mid`) with odd meters (`7/8`, `5/4`, `6/8`, `4/4`), modal harmony, groove swing, seamless loops, targeted bar/track mutation with 100% lock preservation, vertical layering stem packs (FMOD/Wwise), and a JUCE 8 VST3/AU DAW plugin wrapper.

> **New here?** Read the complete step-by-step setup, GPU, SoundFont, plugin, and deployment walkthrough in **[`docs/running-guide.md`](docs/running-guide.md)**.

## Architecture

- **`apps/web/`** — Static Vite + React 19 + TypeScript + Tailwind CSS SPA (`PromptBar`, `BlueprintEditor`, `PianoRoll`, `LayerMixer`, **SpessaSynth** AudioWorklet `.sf3`/`.sf2` synth with Web Audio fallback, SSE progress streaming, and JUCE `HostBridge`).
- **`apps/plugin/`** — JUCE 8 CMake VST3/AU/Standalone plugin embedding `apps/web/dist` (via disk or single-file `juce_add_binary_data` with `-DAPPMO_EMBED_WEB_DIST=ON`) with lock-free `AudioPlayHead` BPM/meter sync and native OS MIDI drag-and-drop.
- **`services/api/`** — Python 3.12 FastAPI backend (`uv`, Pydantic v2, `symusic`, `MidiTok` REMI+, SQLAlchemy 2.0 + Alembic migrations, Local/S3/R2 `ObjectStore`, single-GPU `asyncio.Semaphore(1)` concurrency guard, `bf16` CUDA runtime, and real-time SSE job streaming).
  - **Stage 1 Planner:** OpenAI JSON-schema, local Ollama, or deterministic modal theory fallback with anti-cliché scoring.
  - **Stage 2 Engines:** `MidiRwkvEngine` (RWKV-7 / native PyTorch REMI+ `.pt`, supports odd meters), `MidiGptEngine` (`midigpt==0.4.2`, 4/4 expressive multi-track & bar/track infilling), and `HybridSkeletonEngine` (deterministic CPU-friendly theory engine).
- **`ml/`** — License-segregated (`rd/` vs `commercial/`) 5-stage MIDI curation pipeline, commercial license audit gatekeeper (`audit_license.py`), RTX 4060 `bf16` SFT LoRA & DPO training scripts, and GPU benchmark (`benchmark_gpu.py`).

## Quickstart (Local Development)

### Prerequisites
- Python 3.12 + [`uv`](https://docs.astral.sh/uv/)
- Node.js 20+ + [`pnpm`](https://pnpm.io/)
- Copy `.env.example` to `.env` (works out of the box without API keys via built-in modal theory planner + `HybridSkeletonEngine`).

### 1. Start Backend (FastAPI on `:8000`)
```powershell
# CPU-only quickstart
uv sync --project services/api --extra dev

# Or with NVIDIA CUDA GPU + MIDI-GPT support
uv sync --project services/api --extra dev --extra cuda --extra midigpt

# Run API server
$env:PYTHONPATH="services/api"
uv run --project services/api uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 2. Start Frontend (Vite on `:5173`)
```powershell
pnpm --dir apps/web install
pnpm --dir apps/web run dev -- --host 127.0.0.1 --port 5173
```

Open **`http://127.0.0.1:5173/`** in your browser.  
Or on Windows, launch both in one command:
```powershell
.\scripts\dev.ps1
```

### 3. Docker Compose (Production Preview)
```bash
docker compose up --build
```
Frontend runs on `http://localhost:8080`, proxying `/v1/*` and `/health` to the FastAPI backend.

## Core API Endpoints

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/health` | `GET` | API health, planner mode, available engines, and live GPU telemetry |
| `/v1/engines` | `GET` | Inspect engine availability, runtime checkpoint config, and GPU status |
| `/v1/engines/config` | `PATCH` | Set `midirwkv_weights_path` or `midigpt_checkpoint` at runtime (no `.env` edit/restart) |
| `/v1/plan` | `POST` | Stage 1 Blueprint v1.1 planner with anti-cliché filter |
| `/v1/generate` | `POST` | Synchronous Stage 2 multi-track candidate generation + reranking |
| `/v1/generate/async` | `POST` | Non-blocking generation (`202 Accepted`) returning SSE `events_url` |
| `/v1/jobs/{job_id}` | `GET` | Poll job status and final result |
| `/v1/jobs/{job_id}/events` | `GET` | Real-time `asyncio.Condition`-driven SSE progress stream |
| `/v1/mutate` | `POST` | Targeted bar infill, track regen, reharmonize, or mutate rhythm (100% lock preservation) |
| `/v1/accompany` | `POST` | Upload a user `.mid` melody (locked 100% intact) and generate accompaniment tracks |
| `/v1/generations/{id}/midi` | `GET` | Download clean SMF Type 1 `.mid` (Local disk or S3/R2) |
| `/v1/generations/{id}/stem-pack` | `GET` | Download Vertical Layering `.zip` (`_calm.mid`, `_exploration.mid`, `_combat.mid` + FMOD/Wwise `manifest.json`) |
| `/v1/generations/{id}/lineage` | `GET` | Trace parent-to-child mutation history |
| `/v1/feedback` | `POST` | Log implicit DPO preference pair (`chosen` vs `rejected`) |
| `/v1/feedback/stats` | `GET` | Count recorded DPO preference pairs |
| `/v1/feedback/export` | `GET` | Export REMI+ DPO preference pairs as JSONL |

## Verification & Quality Gates

```powershell
# Backend lint
uv run --project services/api ruff check services/api/app services/api/tests services/api/alembic ml/scripts/audit_license.py ml/scripts/train_sft_lora.py ml/scripts/train_dpo.py ml/scripts/benchmark_gpu.py

# Backend unit & integration tests
uv run --project services/api pytest services/api/tests -v

# Commercial license & provenance audit
uv run --project services/api python ml/scripts/audit_license.py --repo-root .

# Local CUDA GPU benchmark (RTX 4060 gate: <= 8s, <= 6.5 GB VRAM)
uv run --project services/api python ml/scripts/benchmark_gpu.py

# Frontend lint, static build, and Playwright E2E
pnpm --dir apps/web run lint
pnpm --dir apps/web run build
pnpm --dir apps/web run test:e2e
```

## Documentation
- **[User Guide](docs/user-guide.md)** — Practical walkthrough for using PromptBar, BlueprintEditor, Lock & Mutate, Accompany `.mid`, Vertical Layering, and DAW export.
- **[Full Running & Deployment Guide](docs/running-guide.md)** — Complete setup for CPU, RTX 4060 GPU, SoundFonts, PostgreSQL + S3/R2, JUCE plugin, and live E2E testing.
- **[System Architecture](architecture.md)** — Component boundaries, schemas, and invariants.
- **[Product Requirements](prd_appmo_studio.md)** — User flows, roadmap, and metrics.
- **[JUCE 8 Plugin Guide](apps/plugin/README.md)** — VST3/AU/Standalone build and `pluginval` validation.

## License
MIT License — see [LICENSE](LICENSE) for details. Third-party optional weights (such as gated `Metacreation/MIDI-GPT` checkpoints) remain governed by their own upstream licenses.
