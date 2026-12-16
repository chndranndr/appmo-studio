# APPMO Studio — Active Execution Status

> **Last Updated:** 2026-12-16<br>
> **Current Phase:** Harmonic & Rhythm Lab complete (API + web)<br>
> **System of Record:** [`architecture.md`](../../../architecture.md) · [`prd_appmo_studio.md`](../../../prd_appmo_studio.md)

---

## 1. Latest Verification Status (All Green)

| Gate | Command | Status | Notes |
| :--- | :--- | :--- | :--- |
| Backend Lint (`ruff`) | `uv run --project services/api ruff check services/api/app services/api/tests services/api/alembic ml/scripts/audit_license.py ml/scripts/train_sft_lora.py ml/scripts/train_dpo.py ml/scripts/benchmark_gpu.py` | **GREEN** | 0 lint errors |
| Backend Tests (`pytest`) | `uv run --project services/api pytest services/api/tests -v` | **GREEN** | 60/60 passed (includes JUCE WebView2 CORS + Private Network Access preflight test, 8 neural/GPU, real `midigpt` session & native PyTorch REMI+ tests) |
| License Audit | `uv run --project services/api python ml/scripts/audit_license.py --repo-root .` | **GREEN** | 0 violations (12 commercial seed entries audited) |
| RTX 4060 CUDA Benchmark | `uv run --project services/api python ml/scripts/benchmark_gpu.py` | **GREEN** | RTX 4060 (`torch 2.14.1+cu126`, `bfloat16`): **0.76s** (budget `≤ 8.0s`), **0.1133 GB** peak VRAM |
| Live RTX 4060 MIDI-GPT Inference | `Metacreation/MIDI-GPT` (`expressive_medium`) | **GREEN** | Cold load + 4-track `generate()` in **6.34s** (sampling 2.6s), `mutate()` in **2.47s** (both `≤ 8.0s` budget) |
| Live RTX 4060 REMI+ Inference | `ml/checkpoints/sft_commercial/sft_lora_checkpoint.pt` | **GREEN** | 40-step commercial SFT LoRA trained on RTX 4060 (`6.7673 → 3.2902` loss); 2 candidates generated in **2.90s** |
| Frontend Lint (`eslint`) | `pnpm --dir apps/web run lint` | **GREEN** | 0 errors, 0 warnings |
| Frontend Build (`tsc -b && vite build`) | `pnpm --dir apps/web run build` | **GREEN** | Built `dist/` — includes bundled MIT `dist/soundfonts/default.sf3` (22.6 MB) |
| Frontend E2E (`playwright`) | `pnpm --dir apps/web run test:e2e` | **GREEN** | 4/4 Chromium with `LIVE_API=1` (2 mocked + 2 live, including Lab) |
| JUCE 8 Plugin Build (Windows x64) | `cmake apps/plugin/build-release && cmake --build apps/plugin/build-release --target APPMOStudio_VST3 APPMOStudio_Standalone` | **GREEN** | Rebuilt as VST3 Instrument (`IS_SYNTH TRUE`, `Instrument`/`Synth` in `moduleinfo.json`) with VS 2026 MSVC `19.51` + Ninja (0 warnings), embedding latest `apps/web/dist` (Harmonic & Rhythm Lab + JUCE `API_BASE` fix) |
| Plugin Validation (`pluginval`) | `pluginval.exe --strictness-level 5 --validate ".../APPMO Studio.vst3"` | **GREEN** | Passed 100% (`SUCCESS`) on both dev (`APPMO_EMBED_WEB_DIST=OFF`, 5s) and self-contained embedded (`APPMO_EMBED_WEB_DIST=ON`, 4s) VST3 builds |

---

## 2. Completed Backlog Items

- **VST3 Instrument & JUCE WebView2 API Connectivity Fix** (`apps/web/src/lib/apiClient.ts`, `services/api/app/config.py`, `services/api/app/main.py`, `services/api/tests/test_api_phase1.py`, `apps/plugin/CMakeLists.txt`, `apps/plugin/Source/PluginProcessor.cpp`): Resolved JUCE WebView2 `API Offline` bug by defaulting `getApiBase()` to `http://127.0.0.1:8000` when hosted in JUCE (`window.__JUCE__.backend` / `juce.backend`), allowing `https://juce.backend` / `http://juce.backend` / `juce://juce.backend` in `settings.cors_origins`, and enabling Starlette `CORSMiddleware(..., allow_private_network=True)` for Chromium Private Network Access preflights. Converted the plugin from Audio Effect to VST3 Instrument (`IS_SYNTH TRUE`, stereo output-only bus, verified `Sub Categories: ["Instrument", "Synth"]` in `moduleinfo.json`) and rebuilt embedded `APPMO Studio.vst3` + `APPMO Studio.exe`. All gates green (Ruff, 60/60 pytest, license audit, ESLint, Vite build, CMake Release build); `pluginval.exe` was not installed on disk in this session.

- Circle focus fix (`apps/web/src/components/harmonic-lab/lab.css`, `apps/web/e2e/circle.spec.ts`). Verified F major visually and keyboard focus on D minor. Lint and build passed, default E2E 3 passed, 2 live tests skipped. No blockers. Repeat with `pnpm --dir apps/web run test:e2e -- circle.spec.ts`.

- [x] [Harmonic & Rhythm Lab](../completed/2026-12-16-harmonic-rhythm-lab.md) — 17 scales, persisted `POST /v1/transform`, AI refinement under the GPU semaphore, live playback and per-candidate Blueprint history. Updated `architecture.md`, API schemas, planner, skeleton, transform, postprocess, router, generation routes and `test_transform.py`. Updated web App, PromptBar, LayerMixer, harmonic-lab components, musicTheory, types, apiClient, audioEngine and `lab.live.spec.ts`.
- All six Lab gates passed. Local instant transform median 21.95 ms over 10 requests. No open blockers. GPU benchmark, native plugin and pluginval rows describe earlier runs. The embedded plugin has not been rebuilt for this web change.
- To repeat the live check, run `uv run --project services/api uvicorn app.main:app --app-dir services/api --port 8000` then in another PowerShell run `$env:LIVE_API="1"; pnpm --dir apps/web run test:e2e`. For a listening check, run `pnpm --dir apps/web run dev` and use the archived walkthrough.

- [x] **Native JUCE 8 VST3 & Standalone Build + `pluginval` Level 5 Validation** (`apps/plugin/CMakeLists.txt`, `apps/plugin/Source/PluginProcessor.cpp`, `apps/plugin/README.md`): Auto-provisioned `Microsoft.Web.WebView2` NuGet SDK (`1.0.2903.40`) for static linking on Windows, gated `APPMO_COPY_PLUGIN_AFTER_BUILD` (default `OFF`), enabled `/bigobj` for embedded `BinaryData`, resolved C4458 warning, built both dev and self-contained release VST3 (`22.59 MB`) + Standalone (`23.44 MB`), passed `pluginval --strictness-level 5` (`SUCCESS`), and smoke-tested Standalone startup.
- [x] **Live `Metacreation/MIDI-GPT` (`expressive_medium`) on RTX 4060** (`services/api/app/engine/midigpt_engine.py`): Pulled `expressive_medium-final.safetensors` into local HF cache (`HF_HUB_DISABLE_XET=1`), tuned `SamplingSession` (`temperature_escalation=1.15`, `bars_per_step`, `novelty_check=False` on infill), and verified live 4-track `generate()` (6.34s cold / 2.6s sampling) and `mutate()` (2.47s).
- [x] **Bundled MIT General MIDI `.sf3` SoundFont** (`apps/web/public/soundfonts/default.sf3`, `apps/web/public/soundfonts/README.md`): Downloaded MIT-licensed `FluidR3Mono_GM.sf3` (MuseScore v3.6.2, 22.6 MB) and rebuilt `apps/web/dist/soundfonts/default.sf3` for out-of-the-box SpessaSynth AudioWorklet playback.
- [x] **Starter Commercial REMI+ LoRA Checkpoint on RTX 4060** (`ml/checkpoints/sft_commercial/sft_lora_checkpoint.pt`): Trained 40 steps (`bf16`) on 100% license-audited commercial dataset (`loss 6.7673 → 3.2902`) and verified live 7/8 generation in `MidiRwkvEngine` (`2.90s`). Configurable at runtime via `PATCH /v1/engines/config`.
- [x] **Local GPU & Neural Engine Integration** (`services/api/app/engine/gpu_runtime.py`, `midigpt_engine.py`, `midirwkv_engine.py`, `router.py`, `services/api/pyproject.toml`): Installed `torch==2.14.1+cu126` & `midigpt==0.4.2`, wired real `midigpt` session API + native PyTorch REMI+ runner + runtime config endpoints (`GET /v1/engines`, `PATCH /v1/engines/config`).
- [x] **Alembic Migrations & S3/R2 Storage Adapter** (`services/api/alembic/`, `services/api/app/storage/object_store.py`).
- [x] **Frontend ESLint, Playwright E2E (Mocked & Live Black-Box), & JUCE `BinaryData` Embedding**.

---

## 3. Remaining Optional Scale-Up Items

- [ ] **Commercial Dataset Scale (Optional, for Production Fine-Tuning):** Scale `ml/data/commercial/` from 12 seed loops (108 samples) to 500–2,000 licensed loops and run full `train_sft_lora.py` + `train_dpo.py`.

2026-12-16 handoff — Staged Lab, API, plugin, tests and documentation passed detect-secrets and local credential checks. Application gates above were not rerun for this Git-only handoff. No known push blockers. Next check after push is `git status -sb`.
