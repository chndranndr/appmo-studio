# APPMO Studio — User Guide

A practical guide for indie music producers and indie game developers on creating, editing, auditioning, and exporting multi-track MIDI music in **APPMO Studio**.

---

## 1. Interface Overview

When you open `http://127.0.0.1:5173/`, the workspace is organized into four main areas:

1. **Header Bar (Top):**
   - **API Online / Offline** — Live connection status to the FastAPI backend.
   - **SF3: default.sf3 / Load `.sf3/.sf2`** — SpessaSynth SoundFont status. Click it anytime to load a custom `.sf3` or `.sf2` SoundFont from disk.
   - **DPO Pairs** — Counter of implicit preference pairs recorded automatically whenever you pick a candidate to mutate or export.
2. **PromptBar** — Describe your scene/mood, choose musical constraints (key, mode, time signature, tempo, bars, harmonic spice, loop cadence), or upload a melody with **Accompany `.mid`**.
3. **BlueprintEditor** *(appears after clicking Plan Blueprint)* — Displays the planned bar-by-bar chord progression and track roster, all editable before MIDI generation.
4. **LayerMixer & PianoRoll** *(appears after clicking Generate)* — Playback transport, Candidate `1 / 2 / 3` switcher, Vertical Layering (`Calm` / `Exploration` / `Combat`), Track Lock & Mutate controls, Undo/Redo, A/B Compare, and PianoRoll note visualization.

---

## 2. Core Workflow: From Prompt to MIDI (4 Steps)

### Step 1 — Write a Prompt & Set Musical Constraints
In the **PromptBar**:
1. Enter the mood, genre, or game scene you want.
   - *Example:* `"mysterious forest ruin, indie game vibe, slightly melancholic"`
2. Configure the musical controls below the prompt:
   - **Key & Mode:** Choose root (`C`–`B`) and mode (`Dorian`, `Lydian`, `Phrygian`, `Mixolydian`, `Aeolian`, `Harmonic Minor`, `Ionian`).
   - **Time Sig & Grouping:** Pick standard meters (`4/4`, `3/4`, `6/8`) or odd meters (`7/8 [2,2,3]`, `7/8 [3,2,2]`, `5/4 [3,2]`, `5/4 [2,3]`).
   - **Tempo (BPM):** Adjust between `60–180 BPM`.
   - **Bars:** Select loop length (`4`, `8`, or `16` bars).
   - **Harmonic Spice:** `0%` = simple diatonic harmony; `75%–100%` = richer modal interchange, extensions (`9`, `11`, `#11`, `alt`), and non-cliché voicings.
   - **Loop Cadence (`Seamless Loop: ON/OFF`):** Keep **ON** for game loops and beat sketches so the final bar resolves smoothly back into bar 1.
3. Click **Plan Blueprint**.

---

### Step 2 — Review & Edit the Blueprint (Optional)
Once the Blueprint appears, you can generate immediately **or** customize it first:
- **Edit Chords:** Click any chord symbol input (e.g., change `Dm9` to `Dm11` or `Bbmaj7#11`) and adjust its **beat** position for mid-bar chord changes.
- **Edit Tracks:** Adjust each track's General MIDI program (`gm_program` `0–127`), `polyphony`, and `density` (`chords`, `bass`, `melody`, `drums`).
- **Anti-Cliché Score:** Check the badge in the Blueprint header to verify the progression avoids generic pop clichés.

When ready, click **Generate**.
- A live SSE progress bar tracks `queued → generating → reranking → completed`.
- APPMO generates **3 ranked candidates** sorted by harmonic consistency, loop smoothness, and anti-cliché score.

---

### Step 3 — Audition & Pick Your Favorite Candidate
1. Click **Play** to audition the loop.
   - With `default.sf3` loaded, playback runs through **SpessaSynth AudioWorklet** with realistic General MIDI instruments.
   - If using the Web Audio fallback, you can switch synth character via the preset dropdown.
2. Switch between **Candidate 1 / 2 / 3** to compare variations.
3. Click **Mute** on individual tracks to isolate parts.

---

### Step 4 — Lock Favorite Tracks & Mutate What Needs Work
For example, if you love the `chords` and `bass` but want a new melody on bars 2–3:

1. **Lock Tracks:** Click the **Lock** toggle on tracks you want to keep. Locked tracks are guaranteed **100% identical** (every note pitch, tick, duration, and velocity is preserved verbatim).
2. **Select Specific Bars (Optional):** Click bar numbers along the **PianoRoll** header (e.g., Bar 2 and Bar 3) to target only those bars. Leave unselected to mutate all bars on unlocked tracks.
3. **Choose a Mutation Operation:**
   - **`infill_bars`** — Regenerates the selected bars on unlocked tracks while keeping transitions smooth.
   - **`regen_track`** — Regenerates unlocked tracks from scratch against the Blueprint harmony.
   - **`reharmonize`** — Automatically locks `melody` and `drums` and rewrites the underlying `chords` and `bass`.
   - **`mutate_rhythm`** — Introduces rhythmic and syncopation variations while respecting the chord structure.
4. Click **Mutate**.
5. **Undo / Redo & A/B Compare:**
   - Use **Undo / Redo** to step backward or forward through mutation history.
   - Click **Compare Original** to A/B test your latest mutation against the original candidate.

---

## 3. Advanced Features

### A. Accompany `.mid` (Upload Your Own Melody)
Have a melody MIDI clip and want AI-generated backing tracks?
1. Click **Accompany `.mid`** next to *Plan Blueprint*.
2. Select a `.mid` / `.midi` file from your computer.
3. APPMO Studio detects the melody structure, **locks your uploaded melody track 100% intact**, and generates harmonically aligned `chords`, `bass`, and `drums`.

### B. Vertical Layering for Game Audio (FMOD / Wwise)
In **LayerMixer**, toggle between intensity layers:
- **Calm** — Minimal ambient layer (e.g., pad/chords).
- **Exploration** — Adds bass and light rhythmic motion.
- **Combat** — Full arrangement (`melody` + `drums` + `chords` + `bass`).

Click **Export Stem Pack (`.zip`)** to download a ready-to-import game audio bundle containing:
- `appmo_<id>_calm.mid`
- `appmo_<id>_exploration.mid`
- `appmo_<id>_combat.mid`
- `manifest.json` (BPM, time signature, tick length, and layer metadata for FMOD/Wwise).

### C. Export to Your DAW (Ableton, FL Studio, Logic, Reaper, etc.)
- **In Browser:** Click **Export `.mid`** to download a clean **SMF Type 1** multi-track MIDI file (with embedded tempo and time-signature maps), then drag it into your DAW.
- **In JUCE 8 Plugin (VST3/AU):** Tempo and meter stay synced automatically via *DAW Sync*, and **Export `.mid`** triggers native OS drag-and-drop straight onto your DAW timeline.

---

## 4. Quick Prompt Recipes

| Style / Use Case | Prompt | Key & Mode | Time Sig | Tempo | Spice |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Indie RPG / Forest Ruin** | `mysterious forest ruin, indie game vibe, slightly melancholic` | `D Dorian` | `7/8 [2,2,3]` | `108 BPM` | `75%` |
| **Dark Synthwave / Boss Loop** | `118 bpm dark synthwave night drive, driving bass, retro arps` | `A Aeolian` | `4/4 [4]` *(uses MIDI-GPT when enabled)* | `118 BPM` | `60%` |
| **Dreamy Sci-Fi / Floating** | `floating sky temple, ethereal ambient math-folk, shimmering pads` | `F Lydian` | `5/4 [3,2]` | `96 BPM` | `85%` |

---

## 5. Tips for Best Results

- **Use `4/4`** when you want neural generation via **MIDI-GPT (`expressive_medium`)** on your local RTX 4060 GPU.
- **Use `7/8`, `5/4`, or `6/8`** for indie VGM, math-rock, or progressive grooves — APPMO automatically routes odd meters to odd-meter-capable engines (`MidiRwkvEngine` / `HybridSkeletonEngine`).
- **Iterate incrementally:** Generate once → lock your favorite track (e.g., `chords`) → mutate the remaining tracks → lock the next keeper → export. This converges on a great musical idea much faster than regenerating from scratch.
- For installation, GPU activation, runtime checkpoint switching, and production deployment, see the **[Full Running & Deployment Guide](running-guide.md)**.
