# Implementation Plan — APPMO Studio: Harmonic & Rhythm Lab

> **Status:** Completed 2026-12-16<br>
> **Created:** 2026-12-16<br>
> **Related Docs:** [`architecture.md`](../../../architecture.md) · [`prd_appmo_studio.md`](../../../prd_appmo_studio.md) · [`docs/exec-plans/active/status.md`](../active/status.md)

## Goal Description

Enable composers in **APPMO Studio** to visually and interactively experiment with **Key, Scale/Mode, and Time Signature after generation** (as well as during planning), backed by a fast symbolic transformation engine and an interactive dark-mode **Harmonic & Rhythm Lab** studio deck.

Specifically, this plan delivers:
1. **Expanded 17-Scale Theory Catalog** across three creative tiers (*Mainstream*, *Hip & Jazzy*, *Weird*) — fully backward-compatible with Blueprint Schema `v1.1`.
2. **Post-Generation Symbolic Transform API (`POST /v1/transform`)**:
   - **Instant Key Transpose & Modal Remap (`< 50ms`, CPU/`symusic`)**: Shifts non-drum tracks, remaps scale degrees to the target mode, octave-clamps within `pitch_range`, updates all Blueprint chord symbols, and keeps drum tracks 100% untouched.
   - **Instant Metric Reflow (`< 50ms`, CPU/`symusic`)**: Reflows notes and chord beats into a new time signature & grouping while guaranteeing `1.0 <= beat < numerator + 1` and seamless loop bounds.
   - **Optional AI Polish & AI Re-Groove**: Runs the transformed Blueprint through `EngineRouter` (`mutate_locked` / `generate_ranked`) for natural voice-leading or odd-meter groove regeneration, while preserving locked tracks and full generation lineage (`parent_generation_id`).
3. **Interactive Visual Studio Deck ("Harmonic & Rhythm Lab")**:
   - **Interactive Circle of Fifths + Live Geometric Constellation** (outer Major / inner Relative Minor dual-ring, diatonic sector highlight, real-time playhead-reactive chord polygon, `Instant Transpose` vs `AI Polish`).
   - **Scale & Mode Matrix** (3 columns with 12-segment interval-colored chromatic rings + `Dark ↔ Bright` mood spectrum slider).
   - **Rhythm & Meter Wheel** (Euclidean beat polygon with colored grouping arcs, rotating playhead hand, clickable meter presets, `Quick Reflow` vs `AI Re-Groove`).
   - **Seamless History & Playback Integration**: Live hot-swap during playback, plus full `Undo / Redo`, `Compare Original`, `Export MIDI`, and `Stem Pack` support.

---

## System Architecture Flow

```mermaid
flowchart LR
    subgraph UI["apps/web — Harmonic & Rhythm Lab"]
        COF["CircleOfFifths.tsx\n(Key + Constellation)"]
        SMM["ScaleModeMatrix.tsx\n(17 Scales + Dark↔Bright)"]
        RMW["RhythmMeterWheel.tsx\n(Meter Polygon + Grouping)"]
        AUD["StudioAudioEngine\n(Hot-Swap Playhead)"]
    end

    subgraph API["services/api — FastAPI + symusic"]
        EP["POST /v1/transform"]
        DET["transform.py\n(Instant Transpose / Modal Remap / Reflow)"]
        AI["EngineRouter\n(AI Polish / AI Re-Groove)"]
        DB["SQLite + MIDI Store\n(Lineage & Export)"]
    end

    COF & SMM & RMW -->|"POST /v1/transform"| EP
    EP -->|"mode=instant"| DET
    EP -->|"mode=ai_polish / ai_regroove"| DET --> AI
    DET & AI --> DB
    DB -->|"Updated Blueprint + CandidateResult"| AUD
    AUD -->|"playheadTick (60fps)"| COF & RMW
```

---

## Key Architectural Decisions

> [!IMPORTANT]
> **Schema `v1.1` Mode Expansion (Backward-Compatible):**
> Expanding `ModeName` in `services/api/app/schemas/blueprint.py` from 7 modes to 17 scales is strictly additive (all existing Blueprints remain 100% valid). Non-heptatonic scales (`major_pentatonic`, `minor_pentatonic`, `blues`, `whole_tone`, `diminished`) are handled safely in `_build_theory_fallback_blueprint` without assuming 7 scale degrees.

> [!NOTE]
> **Server-Backed Instant Transform (`POST /v1/transform`):**
> Executing instant transforms via `POST /v1/transform` (`symusic`, `< 50ms` local round-trip, zero `music21` in hot path) ensures every transformed state is **immediately persisted as a real `.mid` with lineage**, so `Export MIDI`, `Stem Pack`, and `DAW Drag-and-Drop` always export the exact transformed music with zero desync.

---

## Proposed Changes

### 1. Backend Schemas & Theory Engine (`services/api`)

#### [MODIFY] `services/api/app/schemas/blueprint.py`
- Expand `ModeName` `Literal` to include all 17 curated scales across *Mainstream*, *Hip & Jazzy*, and *Weird*:
  ```python
  ModeName = Literal[
      # Mainstream
      "ionian",
      "aeolian",
      "harmonic_minor",
      "mixolydian",
      "major_pentatonic",
      "minor_pentatonic",
      "blues",
      # Hip & Jazzy
      "dorian",
      "lydian",
      "phrygian",
      "phrygian_dominant",
      "lydian_dominant",
      # Weird
      "locrian",
      "melodic_minor",
      "whole_tone",
      "diminished",
      "altered",
  ]
  ```

#### [MODIFY] `services/api/app/schemas/generation.py`
- Add `TransformMode = Literal["instant", "ai_polish", "ai_regroove"]`.
- Add `TransformRequest`:
  - `parent_generation_id: str`
  - `blueprint: Blueprint`
  - `target_key_root: KeyRoot | None = None`
  - `target_mode: ModeName | None = None`
  - `target_time_signature: TimeSignatureSpec | None = None`
  - `transform_mode: TransformMode = "instant"`
  - `engine: Literal["auto", "hybrid", "midigpt", "midirwkv"] = "auto"`
- Add `TransformResponse`:
  - `blueprint_id: str`
  - `blueprint: Blueprint`
  - `candidate: CandidateResult`

#### [MODIFY] `services/api/app/engine/skeleton.py`
- Populate `MODE_INTERVALS` for all 17 scales:
  - `major_pentatonic`: `(0, 2, 4, 7, 9)`
  - `minor_pentatonic`: `(0, 3, 5, 7, 10)`
  - `blues`: `(0, 3, 5, 6, 7, 10)`
  - `phrygian_dominant`: `(0, 1, 4, 5, 7, 8, 10)`
  - `lydian_dominant`: `(0, 2, 4, 6, 7, 9, 10)`
  - `locrian`: `(0, 1, 3, 5, 6, 8, 10)`
  - `melodic_minor`: `(0, 2, 3, 5, 7, 9, 11)`
  - `whole_tone`: `(0, 2, 4, 6, 8, 10)`
  - `diminished`: `(0, 2, 3, 5, 6, 8, 9, 11)`
  - `altered`: `(0, 1, 3, 4, 6, 8, 10)`

#### [MODIFY] `services/api/app/planner/llm_planner.py`
- Generalize `chord_on_degree()` inside `_build_theory_fallback_blueprint` to use `n = len(mode_ivs)` instead of hardcoded `% 7`, deriving chord qualities cleanly for 5-, 6-, 7-, and 8-note scales.

---

### 2. Post-Generation Symbolic Transform Engine (`services/api`)

#### [NEW] `services/api/app/engine/transform.py`
Pure `symusic` symbolic transformation module (zero `music21`, zero GPU required for instant path):
- **`transpose_chord_symbol(symbol, semitone_delta, old_root_pc, old_scale, new_root_pc, new_scale)`**:
  - Parses chord root, quality, and optional slash bass via `parse_chord_symbol`.
  - Shifts root & slash bass by `semitone_delta` (or remaps root degree into `new_scale` when changing mode), and adapts triad quality (`maj`/`min`/`dim`) to match the new scale's diatonic 3rd/5th when modal-remapping.
- **`transform_key_and_mode(score, blueprint, target_key_root, target_mode)`**:
  - Builds pitch-class mapping table (`old_pc -> new_pc`) using scale-degree alignment between `(old_root, old_mode)` and `(target_root, target_mode)`.
  - For every non-drum track: transposes each note smoothly (preserving relative octave contour, folding by `±12` only if outside `TrackSpec.pitch_range`).
  - Drum tracks (`is_drum=True`) are copied **100% bit-for-bit untouched**.
  - Returns `(new_score, updated_blueprint)`.
- **`reflow_time_signature(score, blueprint, target_ts)`**:
  - Computes `old_tpb = old_ts.ticks_per_bar(ppq)` and `new_tpb = target_ts.ticks_per_bar(ppq)`.
  - Per bar `b`: maps notes in `[b * old_tpb, (b+1) * old_tpb)` into `[b * new_tpb, (b+1) * new_tpb)`:
    - Notes starting inside `new_tpb` keep their rhythmic feel and clamp `duration` cleanly to `(b+1) * new_tpb`.
    - When expanding a bar (`new_tpb > old_tpb`), optionally extends sustained pad/bass notes to fill the new bar tail cleanly.
  - Remaps each bar's `ChordEvent.beat` proportionally onto valid denominator pulses (`1.0 <= beat < target_ts.numerator + 1`) and deduplicates beats.
  - Updates `Score.time_signatures` with `TimeSignature(time=0, numerator=target_ts.numerator, denominator=target_ts.denominator)`.
  - Runs `sanitize_and_humanize(..., apply_humanize=False)` so zero overlapping/out-of-bounds notes exist.

#### [MODIFY] `services/api/app/routes/generate.py`
- Add `POST /v1/transform` endpoint (`response_model=TransformResponse`):
  1. Loads `parent_rec` & `parent_score` from storage (`404` if missing).
  2. Applies `transform_key_and_mode` (if `target_key_root` or `target_mode` changed) and/or `reflow_time_signature` (if `target_time_signature` changed).
  3. Branches on `req.transform_mode`:
     - `"instant"`: Scores the transformed `Score` directly (no GPU semaphore needed — `< 50ms`).
     - `"ai_polish"`: Acquires `gpu_semaphore` and runs `engine_router.mutate_locked` (`operation="reharmonize"`, preserving locked tracks) on the transformed `Score` + `Blueprint`.
     - `"ai_regroove"`: Acquires `gpu_semaphore` and runs `engine_router.generate_ranked(..., num_candidates=1)` on the updated `Blueprint` (keeping chord progression & prompt in the new time signature).
  4. Saves the new `Blueprint` and `GenerationRecord` (with `parent_generation_id=req.parent_generation_id`) and returns `TransformResponse`.

---

### 3. Frontend Theory Library, API Client & Live Audio Hot-Swap (`apps/web`)

#### [MODIFY] `apps/web/src/lib/types.ts`
- Sync `ModeName` with all 17 scales.
- Add `TransformMode`, `TransformRequest`, and `TransformResponse` interfaces.

#### [NEW] `apps/web/src/lib/musicTheory.ts`
Pure TypeScript music-theory & geometry helpers:
- `CIRCLE_OF_FIFTHS`: 12 clockwise entries (`C, G, D, A, E, B, F#, Db, Ab, Eb, Bb, F`) with `major`, `relativeMinor`, `pc`, and angle.
- `SCALE_CATALOG`: All 17 scales with `{ id, label, shortLabel, category: "mainstream" | "hip_jazzy" | "weird", intervals, brightnessRank }`.
- `INTERVAL_COLOR`: Pitch-class interval quality classifier (`0, 5, 7` → purple `#a855f7`; `2, 4, 6, 9, 11` → emerald `#22c55e`; `1, 3, 8, 10` → sky blue `#3b82f6`).
- `BRIGHTNESS_ORDER`: Ordered 7-mode spectrum (`locrian` → `phrygian` → `aeolian` → `dorian` → `mixolydian` → `ionian` → `lydian`) for the `Dark ↔ Bright` slider.
- `getDiatonicWedge(keyRoot, mode)` & `getActivePitchClassesAtTick(candidate, tick, mutedTracks)` to drive the live geometric constellation inside the Circle of Fifths.
- `METER_PRESETS`: `4/4`, `3/4`, `5/4 [3+2]`, `5/4 [2+3]`, `7/8 [2+2+3]`, `7/8 [3+2+2]`, `6/8 [3+3]`, `9/8 [2+2+2+3]`.

#### [MODIFY] `apps/web/src/lib/apiClient.ts`
- Add `transformCandidate(payload: TransformRequest): Promise<TransformResponse>` calling `POST /v1/transform`.

#### [MODIFY] `apps/web/src/lib/audioEngine.ts`
- Add `updateCandidateLive(candidate: CandidateResult, tempoBpm: number)`:
  - When already playing and `total_ticks` is unchanged (e.g., Instant Transpose / Modal Remap), hot-swaps `this.candidate` in place without resetting `loopStartCtxTime` so the music morphs smoothly mid-bar.
  - If `total_ticks` changed (e.g., Time Signature Reflow), cleanly restarts loop phase from bar 1.

---

### 4. Frontend Interactive UI — "Harmonic & Rhythm Lab" (`apps/web`)

#### [NEW] `apps/web/src/components/harmonic-lab/CircleOfFifths.tsx`
- Interactive SVG dual-ring Circle of Fifths:
  - Outer 12 Major slices + inner 12 Relative Minor slices (clickable to transpose immediately).
  - Highlighted diatonic sector wedge (`I, ii, iii, IV, V, vi, vii°`) with subtle amber/cyan glow.
  - Center **Live Geometric Constellation**: SVG polygon + glowing vertex nodes connecting active pitch classes at `playheadTick` (or active key triad when stopped).
  - Bottom segmented mode bar: `Instant Transpose` vs `AI Polish`.

#### [NEW] `apps/web/src/components/harmonic-lab/ScaleModeMatrix.tsx`
- 3-column grid (`Mainstream`, `Hip & Jazzy`, `Weird`).
- Each scale button renders a mini 12-segment SVG chromatic ring color-coded by interval quality (purple/green/blue/charcoal), with glowing amber border on the active scale.
- Bottom `Dark ↔ Bright` gradient slider snapping across the brightness spectrum (`Locrian` → `Lydian`).

#### [NEW] `apps/web/src/components/harmonic-lab/RhythmMeterWheel.tsx`
- Interactive SVG beat polygon with `numerator` evenly spaced nodes around a circle.
- Colored outer arcs for each group in `grouping` (e.g., `[2, 2, 3]` in amber, cyan, violet).
- Rotating cyan playhead hand computed from `(playheadTick % ticksPerBar) / ticksPerBar`, pulsing the active beat node.
- Clickable preset pills (`4/4`, `3/4`, `5/4`, `7/8`, `6/8`, `9/8`) + grouping cycle toggle + `Quick Reflow` & `AI Re-Groove` buttons.

#### [NEW] `apps/web/src/components/harmonic-lab/HarmonicRhythmLab.tsx`
- Collapsible 3-column studio deck container uniting `CircleOfFifths`, `ScaleModeMatrix`, and `RhythmMeterWheel` in a responsive grid (`lg:grid-cols-12`: 5 / 4 / 3 split).
- Works both **before generation** (updating `PlanRequest` visually) and **after generation** (calling `POST /v1/transform`, pushing to `history` stack, and hot-swapping playback in `studioAudio`).

#### [MODIFY] `apps/web/src/App.tsx` & `apps/web/src/components/PromptBar.tsx`
- Mount `<HarmonicRhythmLab />` directly above `LayerMixer` & `PianoRoll` (with collapsible toggle).
- Wire `handleTransform(patch, transformMode)` with `history` / `historyPtr` updates, `studioAudio.updateCandidateLive`, and synced `blueprint` + `planReq`.
- Update `PromptBar.tsx` mode `<select>` to group all 17 scales via `<optgroup>` (`Mainstream`, `Hip & Jazzy`, `Weird`).

---

## Verification Plan

### Automated Tests
1. **New Backend Unit & Integration Tests (`services/api/tests/test_transform.py`):**
   - `test_instant_transpose_preserves_drums_and_shifts_chords`
   - `test_modal_remap_all_17_scales`
   - `test_time_signature_reflow_4_4_to_7_8_and_5_4`
   - `test_post_v1_transform_endpoint_and_lineage`
2. **Full Mandatory Verification Suite (from repo root):**
   ```powershell
   uv run --project services/api ruff check services/api/app services/api/tests services/api/alembic ml/scripts/audit_license.py ml/scripts/train_sft_lora.py ml/scripts/train_dpo.py ml/scripts/benchmark_gpu.py
   uv run --project services/api pytest services/api/tests -v
   uv run --project services/api python ml/scripts/audit_license.py --repo-root .
   pnpm --dir apps/web run lint
   pnpm --dir apps/web run build
   pnpm --dir apps/web run test:e2e
   ```

### Manual Verification
1. Start API + Web dev server, generate a `D Dorian` `7/8 [2,2,3]` track, and press **Play**.
2. Click keys on the **Circle of Fifths** while playing → verify instant live transposition, glowing diatonic sector, and morphing geometric constellation in sync with the playhead.
3. Click scales in **Scale & Mode Matrix** (e.g., `Dorian` → `Phrygian Dominant` → `Whole Tone`) and drag the **Dark ↔ Bright** slider → verify audible modal shift and updated Blueprint chords.
4. Click `5/4` or `4/4` on the **Rhythm & Meter Wheel** → test both **Quick Reflow** and **AI Re-Groove**, then toggle **Compare Original** / **Undo** and verify **Export MIDI** downloads the transformed `.mid`.

## Execution record

All six gates passed on 2026-12-16. Pytest passed 59 tests and Chromium passed 4 with LIVE_API=1. The live lab flow exercised planning, playback, both AI routes with automatic engine selection, the brightness slider, meter changes, history, comparison and MIDI export. Browser assertions covered transport state, without subjective listening. Ten local HTTP requests for an eight-bar hybrid candidate transformed to F whole tone took 18.5–29.5 ms (median 21.95 ms).

For unequal scale sizes the mapper snaps to the nearest target interval. Shortening a bar compresses its overflow into the last target pulse. AI locks apply to the deterministic transformed score. Generation normalizes model output to 480 PPQ and mutation uses the parent resolution. MIDI-GPT generation checks short notes against harmony after timing adjustments.
