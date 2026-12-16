# APPMO Studio — System Architecture

> **Source of Truth:** Derived from [prd_appmo_studio.md](prd_appmo_studio.md) (Draft v1.1, Dec 14, 2026).  
> **Scope:** Target architecture for MVP (Phases 0–2, Static-First Local/Beta Web App) and V1 evolution (Phase 3, JUCE 8 VST3/AU DAW Plugin & commercial weights).

---

## 1. Architectural Overview & Core Principles

APPMO Studio is a **two-stage generative symbolic music (Text-to-MIDI) system** designed for indie music producers and indie game developers. Instead of generating baked audio, it generates editable, harmonically grounded, multi-track Standard MIDI Files (SMF Type 1) with explicit support for modal harmony, odd time signatures, seamless looping, vertical layering, and targeted bar/track mutation.

### Governing Design Principles

1. **Two-Stage Separation of Concerns:** Decouple musical structure planning (Stage 1: LLM Planner → validated `Blueprint JSON v1.1`) from symbolic note realization (Stage 2: Pluggable Hybrid Symbolic Engine → `Candidate[]` + `.mid`). Users can inspect and edit the blueprint before incurring GPU inference cost.
2. **Static-First Frontend for Zero-Rewrite DAW Embedding:** The MVP web UI MUST be a 100% static SPA (`Vite + React 19`, zero SSR) communicating with host capabilities through a `HostBridge` abstraction, so the exact same bundle can be embedded inside JUCE 8's `WebBrowserComponent` in V1.
3. **Hardware-Bounded Local Inference (RTX 4060 — 8 GB VRAM):** Peak GPU inference VRAM MUST remain `≤ 6.5 GB` (`bf16`, `torch.inference_mode()`, 1024–2048 token window), serialized behind a single-GPU concurrency guard (`asyncio.Semaphore(1)` / bounded queue) with SSE progress streaming.
4. **Deterministic Reproducibility & DPO Flywheel:** Every generation persists its `Blueprint JSON v1.1` snapshot, `seed`, `engine_used`, and `parent_generation_id`. Implicit user choices (mutate/export) log `(chosen, rejected)` preference pairs for Phase 3 DPO fine-tuning.
5. **Strict Licensing Firewall:** Non-commercial R&D corpora (`ml/data/rd/`: GigaMIDI, MidiCaps, Aria-MIDI) are physically and pipeline-isolated from commercial production corpora (`ml/data/commercial/`: Public Domain, CC0, commissioned loops). Copyleft dependencies such as GPL-3.0 `musiclang-predict` are excluded from runtime and production weights.
6. **Runtime Performance Hygiene:** `symusic` (C++-backed) is the primary runtime MIDI engine; `music21` is strictly prohibited from the runtime API hot path and restricted to offline ML curation scripts.

---

## 2. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend SPA (apps/web — Static Vite + React 19)"]
        PB["PromptBar (Mode, Meter, Spice, Loop)"]
        BE["BlueprintEditor (Per-Bar Chord/Track Editor)"]
        PR["PianoRoll (HiDPI Canvas, Odd-Meter Grid, Bar Select)"]
        LM["LayerMixer (Calm ⊂ Exploration ⊂ Combat + Lock/Export)"]
        AE["audioEngine.ts (SpessaSynth AudioWorklet + .sf3)"]
        HB["hostBridge.ts (Web Download / JUCE 8 Native DnD)"]
        AC["apiClient.ts (REST + SSE Client)"]
    end

    subgraph V1Host["[V1] DAW Plugin Host (apps/plugin — JUCE 8 VST3/AU)"]
        JWV["WebBrowserComponent + ResourceProvider"]
        JDAW["AudioPlayHead Sync & performExternalDragDropOfFiles"]
    end

    subgraph API["Backend API & Inference (services/api — FastAPI + uv)"]
        RT["Routes (/v1/plan, /v1/generate, /v1/mutate, /v1/jobs/events, /v1/feedback)"]
        PL["Stage 1: llm_planner.py (Structured Outputs) + anti_cliche.py"]
        Q["Single-GPU Queue (asyncio.Semaphore(1)) + SSE Emitter"]
        subgraph Engine["Stage 2: Pluggable Hybrid Symbolic Engine"]
            SK["skeleton.py (Chord Voicing & Odd-Meter Anchors)"]
            EG1["midigpt_engine.py (4/4 Expressive + Infill)"]
            EG2["midirwkv_engine.py (MIT RWKV-7, Odd-Meter + Infill)"]
            PP["postprocess.py (Scale Guard, InferAlign Rh, Loop Check, Humanizer)"]
        end
        DB["storage/db.py (SQLAlchemy 2.0: SQLite → Postgres + Local Disk → S3/R2)"]
    end

    subgraph OfflineML["Offline ML & Data Pipeline (ml/)"]
        RD["ml/data/rd/ (Non-Commercial Only)"]
        COM["ml/data/commercial/ (Clean Commercial Only)"]
        CUR["5-Stage Curation (01..05, symusic + MidiTok REMI+)"]
    end

    PB --> AC
    BE --> AC
    PR <--> LM
    LM --> AE
    LM --> HB
    HB -. "V1 Bridge" .-> JWV
    JWV <--> JDAW
    AC <-->|"REST + SSE"| RT
    RT --> PL
    RT --> Q
    Q --> SK
    SK --> EG1
    SK --> EG2
    EG1 --> PP
    EG2 --> PP
    PP --> DB
    RT --> DB
    RD -. "R&D Only" .-> CUR
    COM --> CUR
```

---

## 3. Component Breakdown

### 3.1 Frontend Static SPA (`apps/web`)

- **Stack:** Vite + React 19 (TypeScript), Tailwind CSS, HiDPI HTML5 Canvas. Strictly zero SSR so `dist/` is a self-contained static bundle.
- **Core UI Components:**
  - `PromptBar.tsx`: Captures free-text mood/genre prompt plus structured anti-cliché controls: Key & Mode (Ionian, Dorian, Phrygian, Lydian, Mixolydian, Aeolian, Harmonic Minor), Time Signature & Grouping (`4/4 [4]`, `3/4 [3]`, `6/8 [3,3]`, `5/4 [3,2]|[2,3]`, `7/8 [2,2,3]|[3,2,2]`), Harmonic Spice (`0.0–1.0`), Tempo, and Seamless Loop toggle.
  - `BlueprintEditor.tsx`: Displays the Stage 1 `Blueprint JSON v1.1` as an editable per-bar chord progression and track attribute view prior to Stage 2 GPU inference.
  - `PianoRoll.tsx`: HiDPI HTML5 Canvas piano roll rendering multi-track `NoteEvent` data on an odd-meter grouping grid, supporting bar-range selection for targeted mutation/inpainting.
  - `LayerMixer.tsx`: Implements MVP Vertical Layering by toggling cumulative intensity presets (`Calm ⊂ Exploration ⊂ Combat`) using each track's `active_layers` array, alongside per-track lock toggles, mutation triggers, and export actions.
- **Client Runtime Libraries (`src/lib/`):**
  - `audioEngine.ts`: Off-main-thread Web Audio synthesis powered by **SpessaSynth (`spessasynth_lib`, Apache-2.0)** via AudioWorklet (optional `smplr` MIT fallback), loading curated Vorbis-compressed `.sf3` SoundFonts from `public/soundfonts/` (*felt piano, Rhodes/EP, analog synth/pad, FM/chiptune, indie drum kit*) for gapless loop auditioning.
  - `hostBridge.ts`: Abstracts MIDI export and host integration. In MVP web mode, triggers standard browser file download; in V1 JUCE 8 mode, invokes `window.__JUCE__.backend.emitEvent` for OS-level `performExternalDragDropOfFiles` onto the DAW timeline and receives `AudioPlayHead` BPM/meter sync.
  - `apiClient.ts`: Typed REST client for `/v1/*` endpoints and `EventSource`/SSE consumer for `/v1/jobs/{job_id}/events`.

### 3.2 Backend API & Inference Service (`services/api`)

- **Stack:** Python FastAPI, managed by `uv` (`pyproject.toml`), Pydantic v2, PyTorch (`bf16`), `symusic`, `pretty_midi`, SQLAlchemy 2.0.
- **Entry Point & Concurrency (`app/main.py`):**
  - Initializes FastAPI app, database session/lifecycle, and a process-wide **`asyncio.Semaphore(1)`** (or bounded single-GPU job queue) to serialize Stage 2 GPU inference requests and prevent CUDA OOM on 8 GB VRAM.
- **Stage 1 — Blueprint Planner (`app/planner/`):**
  - `llm_planner.py`: Translates user prompt + structured controls into a Pydantic v2-validated `Blueprint JSON v1.1` using an external LLM API with **Native Structured Outputs** (JSON Schema constrained decoding; optional local 3B–4B Ollama fallback). Keeping Stage 1 off-GPU preserves all 8 GB VRAM for Stage 2.
  - `anti_cliche.py`: Evaluates planned chord progressions when `harmonic_spice >= 0.5`, detecting cliché progressions (`I–V–vi–IV`, `vi–IV–I–V`, etc.) and triggering automatic retry or modal/extended harmonic substitution, returning an anti-cliché report.
- **Stage 2 — Pluggable Hybrid Symbolic Engine (`app/engine/`):**
  - `base.py`: Defines the `SymbolicEngine` abstract interface so engines can be benchmarked, routed by meter/capability, and swapped cleanly between MVP and V1.
  - `skeleton.py`: Converts Blueprint per-bar chord symbols (e.g., `Dm9`, `Bbmaj7#11`) and odd-meter groupings (`[2, 2, 3]`) into harmonic pitch-class masks and optional chord/bass guide anchors, enforcing chord and meter fidelity regardless of the underlying neural backbone.
  - `midigpt_engine.py`: Adapter for **MIDI-GPT** (`Metacreation/MIDI-GPT`, MMM/bar-fill tokenizer, expressive microtiming, pitch-class set conditioning). Primary MVP baseline for **4/4** generation and bar/track infilling. *(Weights: non-commercial gated HF via `HF_TOKEN` — R&D/MVP only.)*
  - `midirwkv_engine.py`: Adapter for **MIDI-RWKV** (RWKV-7 linear architecture, MIT license, low VRAM). Co-primary Phase 0 benchmark and target path for **odd meters (`5/4`, `7/8`, `3/4`, `6/8`)**, long-context infilling, and clean commercial fine-tuning.
  - `postprocess.py`:
    - **InferAlign-inspired $R_h$ Reranker:** Scores and ranks generated candidates on `harmonic_consistency`, `anti_cliche_score`, and `loop_smoothness`.
    - **Harmonic & Structural Sanitizer (`symusic`):** Applies scale/chord soft-snapping (target `≥ 92%` harmonic adherence), enforces seamless loop boundary truncation (zero note bleed past `total_ticks`), and eliminates overlapping/stuck notes per pitch/track.
    - **Humanizer:** Applies subtle velocity and micro-timing expression so output is production-ready in DAWs.
- **Routes (`app/routes/`):**
  - `generate.py`: Exposes `/v1/plan`, `/v1/generate`, `/v1/jobs/{job_id}/events` (SSE), `/v1/mutate`, and `/v1/generations/{id}/midi`.
  - `feedback.py`: Exposes `/v1/feedback` to persist implicit DPO preference pairs (`chosen_id`, `rejected_ids`, `blueprint`, `event_type`).
- **Storage (`app/storage/db.py`):**
  - SQLAlchemy 2.0 ORM backed by SQLite + local filesystem in MVP, with Alembic migration path to PostgreSQL + S3/R2 in production.

### 3.3 Offline ML & Data Curation (`ml/`)

- **Physical License Boundary:**
  - `ml/data/rd/`: Non-commercial R&D datasets (`GigaMIDI`, `MidiCaps`, `Aria-MIDI`). **Never** used to train commercial V1 weights.
  - `ml/data/commercial/`: Clean commercial datasets (Public Domain classical/impressionist, verified CC0, commissioned proprietary indie/game loops).
- **5-Stage Curation Pipeline (`ml/scripts/`):**
  1. `01_clean_midi.py` — Sanitize corrupt files/tempos via `symusic`; normalize instruments into 5 core roles.
  2. `02_dedup_intervals.py` — Relative pitch-interval n-gram hashing to remove transposition duplicates.
  3. `03_extract_theory.py` — Offline key/mode/chord/meter extraction & anti-cliché novelty scoring (`music21` allowed here).
  4. `04_slice_loops.py` — Slice 4/8/16-bar seamless loops with clean turnaround transitions.
  5. `05_tokenize_remi.py` — Tokenize to `MidiTok` **REMI+** (`use_time_signatures=True`, `use_chords=True`, `use_programs=True`), augment (±5 semitones, velocity/tempo jitter), and emit Blueprint ↔ MIDI pairs.
- **Training Config (`ml/configs/lora_rtx4060.yaml`):** 8 GB VRAM `bf16` LoRA/state-tuning config for local experiments; full commercial pre-training and DPO sweeps target cloud GPUs (≥24 GB VRAM).

### 3.4 DAW Plugin Wrapper (`apps/plugin` — V1)

- **Stack:** JUCE 8 (C++) + CMake targeting VST3 and AU.
- **Integration:** Serves the built static SPA from `apps/web/dist` via JUCE `ResourceProvider` inside `WebBrowserComponent`. Bridges `HostBridge` calls to native `performExternalDragDropOfFiles` (with valid `sourceComponent` and disk-export fallback) and synchronizes DAW tempo/time signature via `AudioPlayHead`.

---

## 4. Domain Data Contracts (`v1.1`)

### 4.1 Blueprint JSON (`v1.1`) — Validation Invariants

Enforced strictly by Pydantic v2 in `services/api/app/schemas/blueprint.py`:
- `schema_version`: `"1.1"`.
- `bars`: MUST contain contiguous `bar_index` entries for every bar `1..global.num_bars` with no gaps or duplicates.
- `global.time_signature`: `sum(grouping) == numerator`; `pulse_unit == "denominator"`.
- `bars[].chords[].beat`: 1-indexed denominator pulse satisfying `1.0 <= beat < numerator + 1` (e.g., in `7/8` with `[2, 2, 3]`, group downbeats are `1.0`, `3.0`, `5.0`).
- `tracks[].active_layers`: Subset of `["calm", "exploration", "combat"]` (cumulative layering replaces exclusive single-layer assignment).
- `mutation.operation`: One of `null | "infill_bars" | "regenerate_track" | "reharmonize" | "mutate_rhythm"`.

### 4.2 Generation Candidate & NoteEvent Output (`v1.1`)

Enforced by `services/api/app/schemas/generation.py`:
- Top-level: `job_id`, `blueprint_id`, `candidates[]`.
- Per candidate: `generation_id`, `parent_generation_id`, `engine_used`, `seed`, `ppq` (default `480`), `total_ticks`, `scores` (`harmonic_consistency`, `anti_cliche_score`, `loop_smoothness`), `midi_url`, and `tracks[]`.
- Per track: `track_id`, `gm_program` (`null` for drums), `is_drum`, `active_layers`, `notes[]` (`pitch`, `start_tick`, `duration_tick`, `velocity`).

---

## 5. API Contract Surface

| Endpoint | Method | Purpose | Key Input | Key Output |
| :--- | :--- | :--- | :--- | :--- |
| `/v1/plan` | `POST` | Stage 1 Blueprint planning + anti-cliché check | Prompt + musical controls | Validated Blueprint JSON `v1.1` + anti-cliché report |
| `/v1/generate` | `POST` | Stage 2 multi-track batch generation (queued) | Blueprint JSON + `num_candidates` (default 3) | `job_id` / ranked `Candidate[]` + `.mid` URLs |
| `/v1/jobs/{job_id}/events` | `GET` | Real-time pipeline progress stream | `job_id` | SSE (`planning`, `generating`, `reranking`, `completed`, `error`) |
| `/v1/transform` | `POST` | CPU key, mode and meter edits followed by optional serialized AI refinement | Parent generation, Blueprint, targets, transform mode | Persisted child candidate and updated Blueprint |
| `/v1/mutate` | `POST` | Targeted bar/track infilling & mutation | `parent_generation_id` + `mutation` block | Mutated `Candidate` with 100% locked-region preservation |
| `/v1/generations/{id}/midi` | `GET` | Export clean SMF Type 1 binary | `generation_id` | `.mid` file (labeled tracks, tempo/meter meta-events) |
| `/v1/feedback` | `POST` | Implicit DPO preference logging | `chosen_id`, `rejected_ids`, `blueprint`, `event_type` | Confirmation of logged preference pair |

---

## 6. Non-Functional Requirements & Verification Gates

| Dimension | Requirement / Invariant | Verification Method |
| :--- | :--- | :--- |
| **VRAM Budget** | Peak inference `≤ 6.5 GB` on RTX 4060 (8 GB) using `bf16` + `torch.inference_mode()` | Phase 0 GPU benchmark script |
| **Inference Latency** | `p95 ≤ 8 seconds` for 3× 8-bar multi-track candidates | Benchmark harness on target GPU |
| **Concurrency Safety** | Zero CUDA OOM under concurrent requests via `asyncio.Semaphore(1)` | Concurrent API load test |
| **Harmonic Adherence** | `≥ 92%` non-drum notes conform to target chord/mode post-processing | Automated music-theory / $R_h$ test suite |
| **Mutation Lock Integrity** | `100%` exact preservation of all `NoteEvent`s in locked tracks and unselected bars | Unit & integration tests on `/v1/mutate` |
| **MIDI Validity** | Valid SMF Type 1, zero overlapping/stuck notes, zero loop-boundary bleed, embedded tempo & meter meta-events | Automated `symusic` validator tests |
| **SPA Portability** | 100% static build with zero SSR dependencies; `HostBridge` abstraction | Static build (`vite build`) + Playwright E2E |
| **License Compliance** | 0% GigaMIDI / MidiCaps / GPL-3.0 code or weights in commercial V1 artifacts | Directory & dependency license audit |

---

## 7. Target Repository Structure

```text
appmo-studio/
├── apps/
│   ├── web/                          # Vite + React 19 (TS + Tailwind, Static SPA)
│   │   ├── src/components/           # PromptBar, BlueprintEditor, PianoRoll, LayerMixer
│   │   ├── src/lib/                  # audioEngine.ts, hostBridge.ts, apiClient.ts
│   │   └── public/soundfonts/        # Curated compressed .sf3 SoundFonts
│   └── plugin/                       # [V1] JUCE 8 CMake VST3/AU wrapper
├── services/
│   └── api/                          # Python FastAPI (uv)
│       ├── app/
│       │   ├── main.py               # FastAPI entry point + GPU semaphore
│       │   ├── schemas/              # blueprint.py, generation.py
│       │   ├── planner/              # llm_planner.py, anti_cliche.py
│       │   ├── engine/               # base.py, skeleton.py, midigpt_engine.py, midirwkv_engine.py, postprocess.py
│       │   ├── routes/               # generate.py, feedback.py
│       │   └── storage/              # db.py
│       └── pyproject.toml
├── ml/
│   ├── data/{rd,commercial}/         # Strict R&D vs Commercial license separation
│   ├── scripts/                      # 01_clean_midi.py .. 05_tokenize_remi.py
│   └── configs/                      # lora_rtx4060.yaml
└── docs/                             # PRD, architecture, execution plans
```

---

## 8. Phased Evolution Summary

- **Phase 0 (Foundation & GPU Spike):** `blueprint.py`, `generation.py`, `skeleton.py`, `postprocess.py`, and head-to-head RTX 4060 benchmark (`MIDI-GPT` vs `MIDI-RWKV`) proving 4/4 and 7/8 `[2,2,3]` generation within ≤ 8s and ≤ 6.5 GB VRAM.
- **Phase 1 (Vertical Slice MVP):** Stage 1 LLM Planner + `anti_cliche.py`, FastAPI GPU queue + SSE, Vite/React static SPA (`PromptBar`, `BlueprintEditor`, `PianoRoll`, `LayerMixer`, SpessaSynth `.sf3`, Export), Playwright + pytest E2E.
- **Phase 2 (Mutation & Curation):** `/v1/mutate` with 100% exact lock preservation, lineage undo/redo, `/v1/feedback` DPO logger, and the 5-stage curation pipeline producing license-clean `ml/data/commercial/`.
- **Phase 3 (Commercial & DAW V1):** Clean fine-tuned + DPO weights, vertical layering stem-pack export (`_calm.mid`, `_exploration.mid`, `_combat.mid`), and JUCE 8 VST3/AU plugin passing `pluginval`.
