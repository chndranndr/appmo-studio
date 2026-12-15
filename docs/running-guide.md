# APPMO Studio — Full Running & Deployment Guide

This guide covers every way to install, run, configure, test, and deploy **APPMO Studio**, from a zero-GPU laptop quickstart to a local NVIDIA RTX 4060 neural setup, SoundFont preview, JUCE 8 DAW plugin, and PostgreSQL + S3/R2 production deployment.

---

## 1. Prerequisites

| Tool | Version | Purpose |
| :--- | :--- | :--- |
| **Python** | 3.12 (`>=3.11,<3.13`) | FastAPI backend & symbolic/neural engines |
| **[`uv`](https://docs.astral.sh/uv/)** | Latest | Fast Python environment & dependency manager |
| **Node.js** | 20+ (22 recommended) | Frontend toolchain |
| **[`pnpm`](https://pnpm.io/)** | 10+ | Frontend package manager |
| **NVIDIA GPU (Optional)** | 8 GB+ VRAM (e.g. RTX 4060) | Local `bf16` CUDA inference (`MIDI-GPT` / `MIDI-RWKV` / REMI+ LoRA) |
| **CMake + VS 2022 / Xcode (Optional)** | CMake 3.22+ | Building the JUCE 8 VST3/AU/Standalone plugin |

---

## 2. Environment Configuration (`.env`)

Copy `.env.example` to `.env` in the repository root:

```powershell
Copy-Item .env.example .env
```

APPMO Studio works **out of the box with zero API keys** (using the built-in modal theory planner + `HybridSkeletonEngine` + local SQLite). Edit `.env` only for optional features:

| Variable | Default | Description |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `openai` | Stage 1 planner: `openai`, `ollama`, or `mock` (automatically falls back to built-in theory planner if unconfigured) |
| `OPENAI_API_KEY` | *(empty)* | Optional OpenAI key for LLM Blueprint planning |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | `http://127.0.0.1:11434` / `qwen2.5:3b` | Local Ollama planner settings when `LLM_PROVIDER=ollama` |
| `SYMBOLIC_ENGINE` | `auto` | `auto` (MIDI-RWKV → MIDI-GPT 4/4 → Hybrid), `hybrid`, `midigpt`, or `midirwkv` |
| `DEVICE` / `DTYPE` / `MAX_VRAM_GB` | `cuda` / `bfloat16` / `6.5` | Local GPU inference guardrails |
| `HF_TOKEN` | *(empty)* | Hugging Face token for gated `Metacreation/MIDI-GPT` weights |
| `MIDIGPT_CHECKPOINT` | `expressive_medium` | `expressive_medium`, `yellow_medium`, or `prism_medium` |
| `MIDIRWKV_WEIGHTS_PATH` | *(empty)* | Path to local `.pth`/`.pt` checkpoint (also configurable at runtime via `PATCH /v1/engines/config`) |

---

## 3. Running Locally (Mode A: CPU-Only Quickstart)

Ideal for fast development or machines without an NVIDIA GPU.

### Step 1 — Install Dependencies
```powershell
uv sync --project services/api --extra dev
pnpm --dir apps/web install
```

### Step 2 — Start Backend (`http://127.0.0.1:8000`)
```powershell
$env:PYTHONPATH="services/api"
uv run --project services/api uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Step 3 — Start Frontend (`http://127.0.0.1:5173`)
In a second terminal:
```powershell
pnpm --dir apps/web run dev -- --host 127.0.0.1 --port 5173
```

Open **`http://127.0.0.1:5173/`** in your browser. Verify the header badge displays **`API Online`**.

> **Windows one-liner:** Run `.\scripts\dev.ps1` to launch both servers together.

---

## 4. Running with Local NVIDIA GPU (Mode B: RTX 4060 Neural Engines)

### Step 1 — Install CUDA PyTorch (`cu126`) & `midigpt`
`services/api/pyproject.toml` is pre-configured with the explicit `pytorch-cu126` wheel index:

```powershell
uv sync --project services/api --extra dev --extra cuda --extra midigpt
```

### Step 2 — Verify Your GPU (`≤ 8.0s`, `≤ 6.5 GB VRAM`)
```powershell
uv run --project services/api python ml/scripts/benchmark_gpu.py
```
Expected output: `"passed": true`, `"cuda_available": true`, `"resolved_dtype": "bfloat16"`.

### Step 3 — Activate `MIDI-GPT` (4/4 Expressive Multi-Track & Infilling)
1. Visit [https://huggingface.co/Metacreation/MIDI-GPT](https://huggingface.co/Metacreation/MIDI-GPT) and click **Agree and access repository** (non-commercial research license).
2. Add your Hugging Face token to `.env`:
   ```env
   HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxxx
   MIDIGPT_CHECKPOINT=expressive_medium
   ```
3. On your next **4/4** generation, `MidiGptEngine` automatically downloads and caches `expressive_medium-final.safetensors` and runs on CUDA `bf16`. (Odd meters like `7/8` or `5/4` automatically route to `MidiRwkvEngine` or `HybridSkeletonEngine`.)

### Step 4 — Activate `MidiRwkvEngine` (Odd-Meter + Runtime Checkpoint Switching)
You can point `MidiRwkvEngine` at either:
- An upstream `midi_rwkv.pth` checkpoint (with `midi_rwkv` installed), **or**
- A commercial APPMO REMI+ LoRA `.pt` checkpoint trained locally on your RTX 4060:

```powershell
# Train a starter 100% commercial-clean REMI+ checkpoint on your RTX 4060 (~11s)
uv run --project services/api python ml/scripts/train_sft_lora.py `
  --dataset ml/data/commercial/curated/stage05/train_remi_plus_commercial.jsonl `
  --output-dir ml/checkpoints/sft_commercial `
  --max-steps 40
```

Load or switch the checkpoint **at runtime without editing `.env` or restarting the server**:
```powershell
Invoke-RestMethod -Method Patch -Uri "http://127.0.0.1:8000/v1/engines/config" `
  -ContentType "application/json" `
  -Body '{"midirwkv_weights_path": "ml/checkpoints/sft_commercial/sft_lora_checkpoint.pt"}'
```

Check live engine & GPU status anytime at **`http://127.0.0.1:8000/v1/engines`** or **`http://127.0.0.1:8000/health`**.

---

## 5. Bundled `.sf3` SoundFont (SpessaSynth AudioWorklet)

For realistic General MIDI playback (piano, flute, strings, drums) out of the box without manual upload, place a permissive `.sf3` SoundFont at `apps/web/public/soundfonts/default.sf3`:

```powershell
New-Item -ItemType Directory -Force -Path "apps/web/public/soundfonts" | Out-Null
Invoke-WebRequest `
  -Uri "https://raw.githubusercontent.com/musescore/MuseScore/v3.6.2/share/sound/FluidR3Mono_GM.sf3" `
  -OutFile "apps/web/public/soundfonts/default.sf3"
```

- **License:** MIT (`FluidR3Mono_GM.sf3` from MuseScore v3.6.2).
- When present, the web app auto-loads `./soundfonts/default.sf3` into SpessaSynth and displays **`SF3: default.sf3`** in the header.
- You can also load any custom `.sf3` or `.sf2` file directly from the header button at runtime.
- If no `.sf3` is present, playback seamlessly falls back to the built-in Web Audio synthesizer.

---

## 6. Studio Workflow Walkthrough (UI)

1. **Prompt & Musical Constraints (`PromptBar`):**
   - Enter a mood/scene prompt (e.g., *"mysterious forest ruin, indie game vibe, slightly melancholic"*).
   - Pick **Key & Mode** (e.g., `D Dorian`), **Time Signature & Grouping** (`7/8 [2,2,3]`, `5/4 [3,2]`, `4/4 [4]`, etc.), **Tempo**, **Bars** (`4`/`8`/`16`), **Harmonic Spice**, and **Seamless Loop**.
   - Click **Plan Blueprint** (or upload an existing melody via **Accompany .mid** to lock your melody 100% intact and generate accompaniment).
2. **Review & Edit Blueprint (`BlueprintEditor`):**
   - Inspect anti-cliché score and edit chord symbols, chord beat positions, or per-track `gm_program`, `polyphony`, and `density` before generating.
   - Click **Generate** — watches real-time SSE progress (`queued → generating → reranking → completed`) and produces 3 ranked candidates.
3. **Audition, Lock & Mutate (`LayerMixer` + `PianoRoll`):**
   - Switch between Candidates `1 / 2 / 3` and click **Play** to audition with SpessaSynth.
   - Test **Vertical Layering** (`Calm` / `Exploration` / `Combat`) to preview adaptive game-audio stems.
   - Click the **Lock** icon on tracks you want to keep 100% unchanged, optionally select specific bars on the PianoRoll header, choose a mutation operation (`infill_bars`, `regen_track`, `reharmonize`, `mutate_rhythm`), and click **Mutate**.
   - Use **Undo / Redo** and **A/B Compare** to compare against the original candidate.
4. **Export to DAW / Game Engine:**
   - **Export `.mid`** — Downloads a clean SMF Type 1 MIDI file (or triggers native OS drag-and-drop inside the JUCE plugin).
   - **Export Stem Pack (`.zip`)** — Downloads harmonically locked `_calm.mid`, `_exploration.mid`, `_combat.mid` + FMOD/Wwise `manifest.json`.
   - Every mutation or export automatically logs an implicit DPO preference pair (`DPO Pairs` counter in header).

---

## 7. Production Deployment (PostgreSQL + S3 / Cloudflare R2)

For multi-instance cloud hosting instead of local SQLite + disk:

### Step 1 — Install Production Extras
```bash
uv sync --project services/api --extra postgres --extra s3
```

### Step 2 — Configure Production Environment
```env
DATABASE_URL=postgresql+psycopg://user:password@db-host:5432/appmo
AUTO_CREATE_TABLES=false
STORAGE_BACKEND=s3
S3_BUCKET=appmo-midi-prod
S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com   # omit for AWS S3
S3_REGION=auto
S3_ACCESS_KEY_ID=...
S3_SECRET_ACCESS_KEY=...
S3_KEY_PREFIX=generations
```

### Step 3 — Run Alembic Database Migrations
```bash
uv run --project services/api alembic -c services/api/alembic.ini upgrade head
```

### Step 4 — Build Static Frontend & Run with Docker Compose
```bash
pnpm --dir apps/web run build
docker compose up --build -d
```

---

## 8. Building the JUCE 8 DAW Plugin (VST3 / AU / Standalone)

1. Build the static web SPA first (including `default.sf3` if desired):
   ```powershell
   pnpm --dir apps/web run build
   ```
2. Configure & build the self-contained plugin (embeds `apps/web/dist` into `BinaryData` via `APPMO_EMBED_WEB_DIST=ON`):
   ```powershell
   cd apps/plugin
   cmake -B build -G "Visual Studio 17 2022" -DAPPMO_EMBED_WEB_DIST=ON
   cmake --build build --config Release --target APPMOStudio_VST3 APPMOStudio_Standalone
   ```
   *(On macOS, use `-G "Xcode"` and add `APPMOStudio_AU`.)*
3. Runtime environment overrides for the plugin:
   - `APPMO_API_BASE` — API URL (default `http://127.0.0.1:8000`)
   - `APPMO_WEB_DIST_DIR` — Optional local `dist/` directory override for UI development without rebuilding C++

See [`apps/plugin/README.md`](../apps/plugin/README.md) for `pluginval` strictness-5 validation details.

---

## 9. Testing & Verification

### Automated CI Gates
```powershell
# 1. Backend lint (Ruff)
uv run --project services/api ruff check services/api/app services/api/tests services/api/alembic ml/scripts/audit_license.py ml/scripts/train_sft_lora.py ml/scripts/train_dpo.py ml/scripts/benchmark_gpu.py

# 2. Backend unit & integration suite (Pytest)
uv run --project services/api pytest services/api/tests -v

# 3. Commercial license & provenance audit
uv run --project services/api python ml/scripts/audit_license.py --repo-root .

# 4. Frontend lint, TypeScript check & static build
pnpm --dir apps/web run lint
pnpm --dir apps/web run build

# 5. Playwright E2E (mocked API, fast)
pnpm --dir apps/web run test:e2e
```

### Live Black-Box E2E Test (Zero Mocks)
With the FastAPI backend running on `http://127.0.0.1:8000`:
```powershell
$env:LIVE_API="1"
pnpm --dir apps/web exec playwright test e2e/blackbox.live.spec.ts
```

---

## 10. Troubleshooting

- **`403 GatedRepoError` on `Metacreation/MIDI-GPT`:** Sign in to Hugging Face with the account that owns `HF_TOKEN`, open [https://huggingface.co/Metacreation/MIDI-GPT](https://huggingface.co/Metacreation/MIDI-GPT), and click **Agree and access repository**.
- **Hugging Face `xet_get` / CAS middleware download error:** Already handled automatically (`HF_HUB_DISABLE_XET=1` is set in `MidiGptEngine`), or set `$env:HF_HUB_DISABLE_XET="1"` manually in your shell.
- **No SoundFont audio / synth sounds simple:** Ensure `apps/web/public/soundfonts/default.sf3` exists (Section 5) and reload the page, or click **`Load .sf3/.sf2`** in the top bar.
- **`API Offline` in the web UI:** Verify the FastAPI server is running on `http://127.0.0.1:8000` (`GET http://127.0.0.1:8000/health`).
- **Playwright Chromium missing:** Run `pnpm --dir apps/web exec playwright install chromium`.
