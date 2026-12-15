# Product Requirements Document (PRD): APPMO Studio

**Status:** Draft v1.1 (Architecture & Tech Stack Audit Applied)  
**Date:** December 14, 2026  
**Target Platform:** Static-First Web App (MVP) → DAW Plugin VST3/AU via JUCE 8 WebView (V1)  
**Target Local Development Hardware:** Ryzen 5, 32 GB RAM, NVIDIA RTX 4060 (8 GB VRAM)

## 1. Executive Summary & Background

**APPMO Studio** is an AI-powered generative symbolic music (Text-to-MIDI) application built specifically for **indie music producers** and **indie game developers**. It is a modern evolution of the *Automatic Music Pattern Generation Application (APPMO)* concept (2016 thesis: Markov Chain + *Interactive Genetic Algorithm* on symbolic notation) upgraded into a two-stage generative architecture powered by an **LLM Planner** (using constrained Structured Outputs) and a **Pluggable Hybrid Symbolic Music Engine**.

Unlike audio-based text-to-song generators (such as Suno) that output baked audio files difficult to edit note-by-note or re-instrument, APPMO Studio generates **clean, harmonically rich, non-cliché multi-track MIDI ready to drop directly into a DAW or game engine**. The *human-in-the-loop* philosophy of the original Interactive Genetic Algorithm is preserved and upgraded into **Targeted Mutation & Bar/Track Inpainting**, paired with implicit preference logging for future DPO fine-tuning.

## 2. Problem Statement & Market Gap

Indie music producers and indie game developers face two primary bottlenecks with existing AI music tools:

1. **Baked audio breaks production workflows:** Raw audio outputs prevent swapping VSTs/synths, fixing a single off-key note, tweaking per-track groove, or separating clean stems required for adaptive game audio middleware (FMOD/Wwise).
2. **Mode collapse into generic pop clichés:** Most MIDI and audio generators repeatedly default to standard progressions (`I–V–vi–IV`), flat 4/4 meters, and generic major/minor scales. Indie producers and game developers specifically seek distinctive harmonic character (*modal interchange*, Dorian/Lydian/Phrygian modes, extended chords), odd time signatures (5/4, 7/8), and seamless loop structures.

### Product Positioning vs. Audio Generators

| Dimension | Text-to-Song Generators (Audio) | APPMO Studio (Symbolic MIDI) |
| :--- | :--- | :--- |
| **Primary Output** | Baked audio files (MP3/WAV) | Multi-track MIDI (`.mid`) + Blueprint JSON + NoteEvent JSON |
| **Musical Control** | Limited to global text prompts | Explicit control over *mode*, *odd meter*, *chord per bar*, *density*, and *looping* |
| **Editability** | Requires regenerating partial or full audio | Note-level DAW editing, bar-level *inpainting*, per-track regeneration |
| **Game Dev Utility** | Static audio; difficult to adapt dynamically | Supports *vertical layering* (Calm / Exploration / Combat) & *seamless loops* |
| **Local Compute** | Heavy (requires large GPU clusters) | Lightweight; inference and initial fine-tuning run smoothly on 8 GB VRAM |

## 3. Target Users & Personas

### Persona A: Indie Music Producer / Songwriter
- **Tools:** Ableton Live, FL Studio, Logic Pro, or Reaper with personal VST libraries.
- **Needs:** Fast creative sparks (motifs, unconventional chord progressions, odd grooves) to break writer's block, then pulling the MIDI directly into a DAW to swap instruments and arrange further.
- **Pain Points:** Existing MIDI generators often sound robotic (flat velocity, rigid timing) and harmonically generic.

### Persona B: Indie Game Developer / Solo Dev / Game Composer
- **Tools:** Unity, Godot, Unreal Engine, FMOD/Wwise, and lightweight DAWs.
- **Needs:** Rapid OST sketches or 8–16 bar background loops that connect seamlessly (*seamless loops*) with intensity layers (*vertical layering*) for exploration vs. combat states.
- **Pain Points:** Stock royalty-free music feels overused, while hiring a composer during prototyping often falls outside indie budgets.

## 4. Product Goals & Success Metrics

For the MVP stage, success is measured by real production utility inside DAW/game workflows rather than vanity generation counts.

| Metric | Definition | MVP Target Threshold |
| :--- | :--- | :--- |
| **MIDI Export Rate** | Percentage of generation sessions resulting in a `.mid` download/export | **≥ 30%** of completed sessions |
| **Mutation-to-Export Ratio** | Percentage of exports preceded by at least one *Infill/Mutate* action | **≥ 35%** of exported sessions (Phase 2) |
| **Blueprint Edit Rate** | Percentage of users who edit the Blueprint JSON/chords before generation | **≥ 25%** of sessions |
| **7-Day Production Retention** | Percentage of beta testers returning within 7 days | **≥ 25%** among closed-beta cohort |
| **Local Inference Latency** | Time from clicking Generate until 3 multi-track 8-bar candidates are playable | **p95 ≤ 8 seconds** on RTX 4060 (8 GB) |
| **Harmonic Adherence** | Percentage of non-drum notes conforming to target chord/mode (excluding short passing tones) | **≥ 92%** post-processed output |

## 5. Product Scope

### In-Scope: MVP (Phase 1–2 — Local / Beta Web App)
- Text prompt input + structured musical controls (*Mode/Scale*, *Time Signature + Grouping*, *Harmonic Spice*, *Tempo*, *Seamless Loop*).
- Stage 1 *Blueprint Planner* (Prompt → Blueprint JSON via LLM Structured Outputs) with a lightweight *Blueprint Editor* to inspect/edit chord progressions prior to GPU inference.
- Stage 2 *Batch Generation* (with SSE progress streaming): outputs 3 multi-track candidates (4–8 bars; 4 core tracks: *Chords/Pad*, *Bass*, *Lead Motif*, *Percussion*).
- *Layer Preview Mixer (MVP Vertical Layering)*: interactive `LayerMixer` that toggles cumulative intensity presets (*Calm* ⊂ *Exploration* ⊂ *Combat*) via track `active_layers` within a single generation.
- *Targeted Mutation (Phase 2)*: bar-level regeneration (*inpainting*) and track-level regeneration with a *lock track* toggle and mutation lineage history.
- Interactive HiDPI HTML5 Canvas *Piano Roll* (odd-meter grouping grid) + AudioWorklet in-browser preview using **SpessaSynth (`spessasynth_lib`)** and curated compressed `.sf3` indie/game SoundFonts.
- One-click multi-track `.mid` export (Standard MIDI File Type 1) via a `HostBridge` abstraction (browser download in MVP, JUCE native drag-and-drop in V1).
- Implicit preference logging (*chosen vs. rejected* candidates) to build a DPO dataset.

### In-Scope: V1 (Post-MVP Validation)
- **Full Vertical Layering Stem-Pack Generator:** automated export of harmonically locked multi-file packs (`_calm.mid`, `_exploration.mid`, `_combat.mid`) ready for FMOD/Wwise adaptive audio.
- **Advanced Mutations:** *Reharmonize* (lock melody, swap chord progression), *Mutate Rhythm* (lock pitches, alter syncopation/groove), and *Add Accompaniment* for user-uploaded MIDI.
- **Native DAW Integration (VST3/AU):** built with **JUCE 8 + embedded `WebBrowserComponent`** reusing the static SPA bundle, featuring automatic DAW BPM/Time-Signature sync (`AudioPlayHead`) and native drag-and-drop MIDI clips onto the DAW timeline.
- **Commercial-Safe Model Weights:** fine-tuned + DPO-aligned weights trained exclusively on clean, permissively licensed datasets + proprietary commissioned loops.

### Out-of-Scope
- Vocal synthesis, lyric generation, or full-song audio mastering (Suno/Udio territory).
- Full browser-based DAW features (complex audio FX chains, full mixing console, microphone recording).

## 6. Functional Specifications & User Flows

### F1: Prompt & Anti-Cliché Controls
Users enter a mood/genre prompt (e.g., *"mysterious forest ruin, indie game vibe, slightly melancholic"*) alongside structured controls:
- **Key & Mode:** Ionian, Dorian, Phrygian, Lydian, Mixolydian, Aeolian, Harmonic Minor.
- **Time Signature & Grouping:** 4/4 (`[4]`), 3/4 (`[3]`), 6/8 (`[3,3]`), 5/4 (`[3,2]` or `[2,3]`), 7/8 (`[2,2,3]` or `[3,2,2]`).
- **Harmonic Spice (0.0 – 1.0):** Controls allowance for extended chords (`maj9`, `add11`, `7alt`) and borrowed chords. Values `≥ 0.5` activate an *anti-cliché filter* penalizing overly generic progressions (`I–V–vi–IV`, `vi–IV–I–V`) with automatic retry or harmonic substitution.
- **Seamless Loop (Boolean):** Enforces a harmonic turnaround/cadence in the final bar so it resolves smoothly back into bar 1, pulse 1 without note bleed past the loop boundary.

### F2: Stage 1 — Blueprint Planner & Editor
The system calls `POST /v1/plan`, which uses an LLM with **Native Structured Outputs** (JSON Schema constrained decoding) + `anti_cliche.py` to output a Pydantic v2-validated **Blueprint JSON (`v1.1`)** containing contiguous per-bar chords, musical tension, and track attributes. Users can immediately click **Generate** or tweak chord symbols/instruments in `BlueprintEditor` before triggering GPU inference.

### F3: Stage 2 — Hybrid Multi-Track Generation & Layer Audition
The system calls `POST /v1/generate` (protected by a single-GPU inference queue and emitting progress via SSE `GET /v1/jobs/{job_id}/events`) to produce 3 ranked multi-track candidates. Each track declares `active_layers` (e.g., `["calm", "exploration", "combat"]` for `chords`, `["combat"]` for `drums`) so game developers can audition cumulative intensity transitions seamlessly inside `LayerMixer`.

### F4: Targeted Mutation & Inpainting (APPMO Evolution)
On any candidate they like, users can:
1. Lock specific tracks (e.g., *Chords* and *Bass*).
2. Highlight a bar range on the *Piano Roll* (e.g., bars 5–8 on the *Melody* track).
3. Click **Mutate / Infill** (`POST /v1/mutate`) to regenerate only the selected region while strictly preserving every note event in locked tracks and unselected bars (100% exact preservation verified by tests).

### F5: Audition & Frictionless MIDI Export
- Browser preview runs off-main-thread via **SpessaSynth (`spessasynth_lib`) AudioWorklet** using curated `.sf3` (Vorbis-compressed SoundFont) character soundbanks (*felt piano*, *Rhodes/EP*, *analog synth/pad*, *FM/chiptune*, *indie drum kit*) for gapless loop auditioning.
- **Export `.mid`** generates a clean SMF Type 1 file with labeled tracks, embedded tempo/time-signature meta-events, zero overlapping/stuck notes, and optional velocity/micro-timing humanization. In MVP web mode this triggers a browser download; in V1 JUCE 8 mode it routes through `HostBridge` to trigger OS-level drag-and-drop directly onto the DAW timeline.

### F6: Implicit Preference Logging (DPO Flywheel)
Whenever a user selects 1 of 3 candidates to mutate or export, the frontend logs `(blueprint, chosen_generation_id, rejected_generation_ids, event_type)` to `POST /v1/feedback` to accumulate organic musical preference pairs for Phase 3 DPO fine-tuning.

## 7. Data Contracts (`v1.1`)

### 7.1 Blueprint JSON Schema (`v1.1`)

**Validation Invariants (enforced by Pydantic v2):**
- `bars` MUST contain contiguous entries for every bar `1..global.num_bars` with no gaps (abbreviated below for readability).
- `sum(global.time_signature.grouping) == global.time_signature.numerator`.
- `beat` inside `bars[].chords[]` is explicitly measured in **1-indexed denominator pulses** (`pulse_unit: "denominator"`), satisfying `1.0 <= beat < numerator + 1` (e.g., in `7/8` with grouping `[2, 2, 3]`, group downbeats fall on pulses `1.0`, `3.0`, and `5.0`).
- `tracks[].active_layers` replaces exclusive single-layer assignment so foundational tracks remain audible across higher intensity tiers.

```json
{
  "schema_version": "1.1",
  "meta": {
    "prompt": "mysterious forest ruin, indie game vibe, slightly melancholic",
    "seed": 42091,
    "tags": ["indie-game", "ambient", "math-folk"]
  },
  "global": {
    "tempo_bpm": 108,
    "time_signature": {
      "numerator": 7,
      "denominator": 8,
      "grouping": [2, 2, 3],
      "pulse_unit": "denominator"
    },
    "key_root": "D",
    "mode": "dorian",
    "num_bars": 8,
    "seamless_loop": true,
    "harmonic_spice": 0.75,
    "swing": 0.1
  },
  "bars": [
    {
      "bar_index": 1,
      "section": "motif_a",
      "chords": [
        { "beat": 1.0, "symbol": "Dm9" },
        { "beat": 5.0, "symbol": "G13" }
      ],
      "tension": 0.35,
      "cadence_hint": null
    },
    {
      "bar_index": 8,
      "section": "motif_a",
      "chords": [
        { "beat": 1.0, "symbol": "Bbmaj7#11" },
        { "beat": 5.0, "symbol": "A7alt" }
      ],
      "tension": 0.8,
      "cadence_hint": "loop_turnaround"
    }
  ],
  "tracks": [
    {
      "id": "chords",
      "role": "pad_chords",
      "active_layers": ["calm", "exploration", "combat"],
      "gm_program": 88,
      "is_drum": false,
      "pitch_range": [48, 72],
      "density": 0.3,
      "polyphony": 4,
      "locked": false
    },
    {
      "id": "bass",
      "role": "bass",
      "active_layers": ["exploration", "combat"],
      "gm_program": 33,
      "is_drum": false,
      "pitch_range": [28, 52],
      "density": 0.4,
      "polyphony": 1,
      "locked": false
    },
    {
      "id": "melody",
      "role": "lead_motif",
      "active_layers": ["exploration", "combat"],
      "gm_program": 4,
      "is_drum": false,
      "pitch_range": [62, 86],
      "density": 0.55,
      "polyphony": 1,
      "locked": false
    },
    {
      "id": "drums",
      "role": "percussion",
      "active_layers": ["combat"],
      "gm_program": null,
      "is_drum": true,
      "pitch_range": [36, 60],
      "density": 0.6,
      "polyphony": 3,
      "locked": false
    }
  ],
  "mutation": {
    "parent_generation_id": null,
    "seed": null,
    "operation": null,
    "target_tracks": [],
    "target_bars": [],
    "preserve_harmony": true,
    "temperature": 1.05
  }
}
```

*(Valid `mutation.operation` values: `null | "infill_bars" | "regenerate_track" | "reharmonize" | "mutate_rhythm"`.)*

### 7.2 Generation Candidate & NoteEvent Output Schema (`v1.1`)

Returned by `POST /v1/generate` and `POST /v1/mutate` to drive the Canvas Piano Roll and SpessaSynth preview player deterministically:

```json
{
  "job_id": "job_01J...",
  "blueprint_id": "bp_01J...",
  "candidates": [
    {
      "generation_id": "gen_01J...",
      "parent_generation_id": null,
      "engine_used": "midirwkv_hybrid",
      "seed": 42091,
      "ppq": 480,
      "total_ticks": 13440,
      "scores": {
        "harmonic_consistency": 0.96,
        "anti_cliche_score": 0.84,
        "loop_smoothness": 0.91
      },
      "midi_url": "/v1/generations/gen_01J.../midi",
      "tracks": [
        {
          "track_id": "melody",
          "gm_program": 4,
          "is_drum": false,
          "active_layers": ["exploration", "combat"],
          "notes": [
            {
              "pitch": 65,
              "start_tick": 0,
              "duration_tick": 480,
              "velocity": 86
            }
          ]
        }
      ]
    }
  ]
}
```

## 8. System Architecture & Tech Stack

### Two-Stage Hybrid Pipeline
1. **Stage 1 (Planner):** External LLM API (default during dev via Structured Outputs; optional local 3B–4B quantized model via Ollama) + `anti_cliche.py` produces a Pydantic v2-validated Blueprint JSON (`v1.1`).
2. **Stage 2 (Pluggable Hybrid Symbolic Engine):**
   - **Chord & Meter Skeleton Builder (`skeleton.py`):** Translates the Blueprint's exact per-bar chord symbols (`Dm9`, `Bbmaj7#11`) and odd-meter groupings (`[2,2,3]`) into harmonic pitch-class masks and optional chord/bass guide anchors. This guarantees strict chord and meter fidelity even when underlying pre-trained models lack native chord-symbol inputs.
   - **Symbolic Neural Engine (`SymbolicEngine` interface):**
     - **`MidiGptEngine`:** Handles 4/4 multi-track expressive generation and bar/track infilling using `MIDI-GPT`'s native MMM/bar-fill tokenizer + pitch-class set conditioning.
     - **`MidiRwkvEngine`:** Handles odd-meter (`5/4`, `7/8`, `3/4`, `6/8`) & long-context multi-track infilling on a linear RWKV-7 backbone (**MIT license**, low VRAM) — benchmarked head-to-head against `MIDI-GPT` in Phase 0.
     - *(Note: `MidiTok` **REMI+** tokenization with `use_time_signatures=True`, `use_chords=True`, `use_programs=True` is used in the `ml/` dataset curation and Phase 2–3 custom fine-tuning pipeline, rather than forced into pre-trained `MIDI-GPT` weights.)*
   - **Post-Processing & Reranking (`postprocess.py`):** Applies an **InferAlign-inspired harmonic consistency scorer ($R_h$)** to rank candidates, enforces scale/chord soft-snapping, validates seamless loop boundaries (`symusic`), eliminates overlapping/stuck notes, and applies velocity/micro-timing humanization.

### Core API Contract

| Endpoint | Method | Primary Input | Output |
| :--- | :--- | :--- | :--- |
| `/v1/plan` | `POST` | Text prompt + musical controls | Validated Blueprint JSON (`v1.1`) + anti-cliché report |
| `/v1/generate` | `POST` | Blueprint JSON + `num_candidates` (default 3) | `job_id` or ranked `Candidate[]` (JSON note events + `.mid` URLs) |
| `/v1/jobs/{job_id}/events` | `GET` | `job_id` | SSE stream (`planning`, `generating`, `reranking`, `completed`, `error`) |
| `/v1/mutate` | `POST` | `parent_generation_id` + `mutation` block | Mutated candidate strictly preserving all `locked` regions |
| `/v1/generations/{id}/midi` | `GET` | `generation_id` | Clean SMF Type 1 `.mid` binary download |
| `/v1/feedback` | `POST` | `chosen_id`, `rejected_ids`, `blueprint`, `event_type` | Confirmation of logged DPO preference pair |

### Tech Stack (2025–2026 Verified)

| Layer | Technology | Rationale |
| :--- | :--- | :--- |
| **Frontend (MVP → V1)** | **Vite + React 19 (TypeScript)**, Tailwind CSS, HiDPI HTML5 Canvas *(or Next.js strict `output: 'export'`)* | 100% static SPA bundle with zero SSR dependency — fast Canvas HMR and directly embeddable inside **JUCE 8 `WebBrowserComponent`** |
| **Web Audio Preview** | **SpessaSynth (`spessasynth_lib`, Apache-2.0)** *(optional `smplr` MIT fallback)* | True `.sf2` / Vorbis-compressed `.sf3` SoundFont synthesis running in **AudioWorklet** (off main thread, full modulators, reverb/chorus, 5–10× smaller `.sf3` banks) |
| **Backend & Inference** | Python FastAPI, **`uv`**, Pydantic v2, PyTorch (`bf16`), asyncio GPU semaphore + SSE | Native ML ecosystem, reproducible fast dependency resolution, safe single-GPU concurrency control on RTX 4060 |
| **MIDI Processing** | **`symusic`** (runtime & curation primary), **[MidiTok](https://github.com/Natooz/MidiTok)** (`REMI+`), `pretty_midi` | C++-backed ultra-fast MIDI parsing & manipulation (`symusic`); `music21` restricted strictly to offline theory scripts (excluded from runtime API hot path) |
| **Storage (MVP → Prod)** | SQLAlchemy 2.0 + SQLite + local disk → PostgreSQL + S3/R2 | Zero-overhead local dev with clean ORM migration path via Alembic |
| **DAW Plugin (V1)** | **JUCE 8 (C++) + `WebBrowserComponent`** | Serves static SPA via `ResourceProvider`; bridges JS `HostBridge` (`window.__JUCE__.backend.emitEvent`) to native `performExternalDragDropOfFiles` & `AudioPlayHead` sync |

## 9. Open-Source Model Selection & Benchmark Matrix

| Model / Library | Key Strengths | Role in APPMO Studio | Technical Constraints & Licensing |
| :--- | :--- | :--- | :--- |
| **[MIDI-GPT](https://github.com/Metacreation-Lab/MIDI-GPT)** ([HF](https://huggingface.co/Metacreation/MIDI-GPT)) | Strong bar/track infilling, expressive microtiming (`expressive_medium`), per-bar density/polyphony/pitch-class set controls | **MVP 4/4 Engine & R&D Baseline** | Trained primarily on **4/4** GigaMIDI; uses custom MMM/bar-fill tokenizer (not REMI+); no native chord-symbol input. **Code: MIT; Weights: Non-Commercial Research License (gated HF — requires `HF_TOKEN`)**. |
| **[MIDI-RWKV](https://github.com/christianazinn/MIDI-RWKV)** | Linear **RWKV-7** architecture for long-context multi-track infilling; handles chords, scales, and time signatures; ~294k-param state-tuning; ultra-low VRAM (runs on RTX 4060 or CPU) | **Co-Primary Phase 0 Benchmark (Odd Meter & Commercial Path)** | **MIT License** (permissive code/architecture); strong candidate for odd meters (`5/4`, `7/8`) and clean commercial fine-tuning without quadratic transformer memory overhead. |
| **[Text2midi](https://github.com/amaai-lab/text2midi)** + **[InferAlign](https://github.com/amaai-lab/t2m-inferalign)** | End-to-end text-to-MIDI (`flan-t5-base` + REMI); InferAlign adds inference-time harmonic ($R_h$) & text-audio ($R_a$) alignment without retraining | **Reranker Design Reference** (adopt $R_h$ scoring in `postprocess.py`) | Trained on SymphonyNet + MidiCaps (`CC-BY-SA-4.0`); fits in 8 GB VRAM at `fp16`. |
| **[MIDI-LLM](https://huggingface.co/slseanwu/MIDI-LLM_Llama-3.2-1B)** | Extends Llama-3.2-1B with AMT MIDI tokens for multi-track text-to-MIDI; vLLM-compatible | **V1 Benchmark / Reference** | **Llama 3.2 Community License**; optimal at 16 GB+ VRAM (quantized fits 8 GB), less direct per-bar chord control than Two-Stage Blueprint. |
| **[Anticipatory Music Transformer](https://huggingface.co/papers/2306.08620)** | High-coherence infilling & accompaniment conditioned on existing melody/chords | **V1 "Add Accompaniment"** feature for user-uploaded MIDI | Strong accompaniment benchmark; Apache-2.0 / permissive research ecosystem. |
| **[NotaGen](https://github.com/ElectricAlexis/NotaGen)** & **[Moonbeam](https://github.com/guozixunnicolas/Moonbeam-MIDI-Foundation-Model)** | NotaGen: 3-stage training + **CLaMP-DPO**; Moonbeam: 18B-token foundation model with Multidimensional Relative Attention (MRA) | **Phase 3 Fine-Tuning & DPO Reference** | Large training runs require ≥24 GB VRAM (on-demand cloud GPUs). |
| **[MusicLang](https://huggingface.co/musiclang/musiclang-v2)** | Strict tonal chord progression control | **Music-theory reference only (Excluded from production)** | Core is BSD-3, but `musiclang-predict` is **GPL-3.0** (copyleft conflict with commercial VST3/AU). |

## 10. MIDI Dataset Curation Strategy & Licensing Compliance

Strict physical and pipeline separation (`ml/data/rd/` vs `ml/data/commercial/`) is enforced from day one so commercial model weights remain 100% legally clean.

### Dataset Sources
- **R&D & Prototyping Phase (`ml/data/rd/` — Strictly Excluded from Commercial Weights):**
  - **[GigaMIDI](https://huggingface.co/datasets/Metacreation/GigaMIDI):** 2.1M+ unique MIDI files with expressiveness annotations (*NOMML*) and loop detection. **Strictly non-commercial research/education only.**
  - **[MidiCaps](https://huggingface.co/datasets/amaai-lab/MidiCaps):** ~168k MIDI files with rich musical text captions (**CC-BY-SA-4.0**; ShareAlike copyleft obligations make it unsuitable for proprietary commercial weights without legal clearance).
  - **[Aria-MIDI](https://openreview.net/forum?id=X5hrhgndxW):** 1M+ transcribed piano MIDI files useful for studying human velocity and micro-timing distributions in R&D.
- **Commercial Production Phase (`ml/data/commercial/` — Product Model Weights):**
  - Public-domain corpora (classical, baroque, and impressionist works such as Debussy, Ravel, and Satie — rich in modal harmony prized in indie/game scoring).
  - Verified CC0 / permissively licensed MIDI collections.
  - **Proprietary Clean Seed Dataset (500–2,000 multi-track loops):** Legally commissioned indie producers and game composers creating clean *odd-meter* (`5/4`, `7/8`), *modal jazz*, *math-rock*, *ambient*, and *chiptune* loops with explicit commercial rights assignment.

### Automated 5-Stage Data Curation Pipeline (`ml/scripts/`)
1. **Sanitization & Normalization (`01_clean_midi.py`):** Filter corrupt files, extreme durations, or unstable tempos via `symusic`; normalize instrument programs into 5 core roles (*Pad/Chords, Lead, Bass, Keys, Drums*).
2. **Interval Deduplication (`02_dedup_intervals.py`):** Hash relative pitch-interval n-grams to remove transposition duplicates and prevent verbatim memorization.
3. **Music Theory Auto-Labeling & Anti-Cliché Scoring (`03_extract_theory.py`):** Offline extraction of key, mode, per-bar chord progressions, time signature, and harmonic novelty scores (tagging modal interchange and odd meters).
4. **Loop Slicing (`04_slice_loops.py`):** Slice 4-, 8-, and 16-bar segments whose ending-to-beginning harmonic transitions resolve cleanly for *Seamless Loop* training.
5. **Tokenization & Augmentation (`05_tokenize_remi.py`):** Convert to **REMI+** tokens via [MidiTok](https://github.com/Natooz/MidiTok) (`use_time_signatures=True`, `use_chords=True`, `use_programs=True`), apply pitch transposition (±5 semitones) and subtle velocity/tempo jitter, and synthesize structured Blueprint ↔ MIDI pairs.

## 11. MVP Repository Structure

```text
appmo-studio/
├── apps/
│   ├── web/                          # Vite + React 19 (TypeScript + Tailwind, Static SPA)
│   │   ├── src/
│   │   │   ├── components/
│   │   │   │   ├── PromptBar.tsx         # Prompt + controls (Mode, Meter/Grouping, Spice, Loop)
│   │   │   │   ├── BlueprintEditor.tsx   # Preview/edit per-bar chords before generation
│   │   │   │   ├── PianoRoll.tsx         # HiDPI Canvas piano roll (odd-meter grid + bar select)
│   │   │   │   └── LayerMixer.tsx        # Cumulative layer presets (Calm/Expl/Combat) + Export
│   │   │   └── lib/
│   │   │       ├── audioEngine.ts        # SpessaSynth AudioWorklet (.sf3) gapless loop player
│   │   │       ├── hostBridge.ts         # Web download vs JUCE 8 WebView native DnD bridge
│   │   │       └── apiClient.ts          # REST + SSE progress client
│   │   └── public/soundfonts/            # Curated compressed .sf3 indie/game SoundFonts
│   └── plugin/                       # [V1] JUCE 8 CMake VST3/AU wrapper (WebBrowserComponent)
│
├── services/
│   └── api/                          # Python FastAPI (managed via uv)
│       ├── app/
│       │   ├── main.py                   # FastAPI entry point + GPU semaphore lifecycle
│       │   ├── schemas/
│       │   │   ├── blueprint.py          # Pydantic v2 Blueprint v1.1 schema & validators
│       │   │   └── generation.py         # Candidate, TrackEvents, NoteEvent, Feedback schemas
│       │   ├── planner/
│       │   │   ├── llm_planner.py        # Structured Outputs LLM -> Blueprint v1.1
│       │   │   └── anti_cliche.py        # Cliché progression detector & harmonic substitution
│       │   ├── engine/
│       │   │   ├── base.py               # Pluggable SymbolicEngine interface
│       │   │   ├── skeleton.py           # Chord-voicing & odd-meter groove anchor builder
│       │   │   ├── midigpt_engine.py     # MIDI-GPT adapter (4/4 expressive + infill)
│       │   │   ├── midirwkv_engine.py    # MIDI-RWKV adapter (MIT, odd-meter + infill)
│       │   │   └── postprocess.py        # Scale guard, InferAlign Rh reranker, loop check, humanizer
│       │   ├── routes/
│       │   │   ├── generate.py           # /v1/plan, /v1/generate, /v1/mutate, /v1/jobs/{id}/events
│       │   │   └── feedback.py           # /v1/feedback (DPO preference logger)
│       │   └── storage/
│       │       └── db.py                 # SQLAlchemy 2.0: SQLite (MVP) -> PostgreSQL (prod)
│       └── pyproject.toml
│
├── ml/                               # Dataset Curation & Fine-Tuning
│   ├── data/
│   │   ├── rd/                           # Non-commercial R&D only (GigaMIDI, MidiCaps)
│   │   └── commercial/                   # Clean commercial only (Public Domain, CC0, Commissioned)
│   ├── scripts/
│   │   ├── 01_clean_midi.py
│   │   ├── 02_dedup_intervals.py
│   │   ├── 03_extract_theory.py
│   │   ├── 04_slice_loops.py
│   │   └── 05_tokenize_remi.py
│   └── configs/
│       └── lora_rtx4060.yaml             # 8 GB VRAM fine-tuning config (bf16)
│
└── docs/
    └── prd.md
```

## 12. Non-Functional Requirements (NFR) & Local Hardware Optimization

- **Local VRAM Budget (RTX 4060 — 8 GB VRAM):**
  - Peak inference VRAM MUST stay **≤ 6.5 GB** using native Ada Lovelace **`bf16`** precision, 1024–2048 token context windows (4–8 bar multi-track focus), and `torch.inference_mode()`.
  - **Single-GPU Concurrency Guard:** All GPU inference routes MUST run behind an `asyncio.Semaphore(1)` / bounded job queue with **SSE progress streaming** so concurrent browser tabs or rapid clicks never trigger CUDA OOM.
  - Stage 1 (LLM Planner) defaults to an external API during development so the full 8 GB VRAM stays dedicated to Stage 2.
  - Large-scale training runs (clean commercial pre-training or full DPO sweeps) are offloaded temporarily to on-demand cloud GPUs (24 GB+ VRAM).
- **Reproducibility:** Every generation stores its `seed`, `engine_used`, and exact `Blueprint JSON v1.1` snapshot so favorite outputs can be deterministically reproduced or mutated.
- **MIDI Compatibility:** Exported SMF Type 1 `.mid` files must pass automated `symusic` validation (zero overlapping notes per pitch/track, zero notes extending past loop boundary, embedded tempo & time-signature meta-events) and import cleanly in Ableton Live, FL Studio, Logic Pro, Reaper, and Unity/FMOD.

## 13. Execution Roadmap & Validation Milestones

| Phase | Primary Focus | Concrete Deliverables | Exit Criteria |
| :--- | :--- | :--- | :--- |
| **Phase 0: Foundation & GPU Spike** | Schema v1.1 + Engine Benchmark | `blueprint.py`, `generation.py`, `skeleton.py`, head-to-head RTX 4060 benchmark of `MIDI-GPT` vs `MIDI-RWKV`, `postprocess.py` | Generates 3 valid 8-bar multi-track `.mid` files in both **4/4** and **7/8 `[2,2,3]`** within **≤ 8s** and **≤ 6.5 GB VRAM**; clean DAW import |
| **Phase 1: Vertical Slice MVP** | Planner + FastAPI + Static SPA | Structured-Output Planner, `anti_cliche.py`, GPU queue + SSE, Vite/React UI (*PromptBar*, *BlueprintEditor*, *PianoRoll*, *LayerMixer*, *SpessaSynth `.sf3` preview*, *Export*) | E2E Playwright + pytest pass; closed beta with 10–15 indie producers/game devs hits **≥ 30% MIDI Export Rate** and **≥ 25% Blueprint Edit Rate** |
| **Phase 2: Mutation & Curation** | APPMO v2 + Dataset Pipeline | Bar/track infill (`/v1/mutate`), track locking (100% exact lock preservation), lineage undo/redo, `/v1/feedback` DPO logger, 5-stage curation pipeline | **≥ 35% Mutation-to-Export Ratio** in beta; verified license-clean `ml/data/commercial/` dataset ready for fine-tuning |
| **Phase 3: Commercial & DAW (V1)** | Commercial Weights + JUCE 8 VST3/AU | Legally clean fine-tuned + DPO weights (0% GigaMIDI/GPL); Vertical Layering stem-pack export; JUCE 8 VST3/AU plugin wrapper with DAW BPM sync & native DnD | Clean license audit; plugin passes `pluginval` and runs reliably in ≥2 major DAWs; public beta ready |

## 14. Key Risks & Mitigations

| Risk | Impact | Mitigation Strategy |
| :--- | :--- | :--- |
| **Odd-meter & chord-symbol drift in pre-trained 4/4 models (`MIDI-GPT`)** | Core USP (`5/4`, `7/8`, extended chords) fails in MVP | Use `skeleton.py` to anchor per-bar harmony & grouping, benchmark `MIDI-RWKV` (odd-meter & chord aware) in Phase 0, and enforce InferAlign-inspired $R_h$ reranking + harmonic guard in `postprocess.py` |
| **Generated MIDI sounds robotic or out-of-key** | Users abandon the tool on first impression | Enforce scale/chord soft-snapping, zero-overlap sanitization, and expressive velocity/micro-timing humanizer before preview |
| **Concurrent request CUDA OOM on RTX 4060 (8 GB)** | API crashes under multiple tabs or rapid retries | Enforce `asyncio.Semaphore(1)` inference queue, `bf16` + 1024–2048 token cap, and SSE progress updates so UI shows queue status cleanly |
| **Non-commercial dataset/weight contamination** | Blocks commercial launch and monetization | Hard separation between `ml/data/rd/` (GigaMIDI, MidiCaps) and `ml/data/commercial/` (Public Domain, CC0, commissioned loops); exclude GPL-3.0 `musiclang-predict`; pursue MIT-licensed architecture for V1 |
| **Weak in-browser preview sound quality or UI audio glitches** | Users mistake poor playback for poor composition | Use **SpessaSynth (`spessasynth_lib`) AudioWorklet** with 4–5 curated `.sf3` character soundbanks (*felt piano, Rhodes, analog synth, FM, indie drums*) |
| **JUCE 8 WebView incompatibility or DAW DnD edge cases** | Costly frontend rewrite when shipping V1 VST3/AU | Build MVP as a 100% static SPA (`Vite + React`, zero SSR) behind a `HostBridge` interface; always pass valid `sourceComponent` to `performExternalDragDropOfFiles` and include an "Export to Disk" fallback |
