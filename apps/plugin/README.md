# APPMO Studio — JUCE 8 VST3 / AU Plugin Wrapper (V1 / Phase 3)

Embeds the static Vite/React SPA (`apps/web/dist`) inside a JUCE 8 `WebBrowserComponent`
with lock-free DAW `AudioPlayHead` BPM/Time-Signature sync and native OS MIDI drag-and-drop
onto the DAW timeline.

## Prerequisites
1. Build the static web bundle first:
   ```bash
   cd apps/web
   pnpm install
   pnpm run build
   ```
2. Install CMake (>= 3.22) and a C++20 compiler:
   - **Windows:** Visual Studio 2022 (Desktop Development with C++) + WebView2 SDK (bundled with JUCE 8).
   - **macOS:** Xcode 15+.
3. Run the local FastAPI backend (`uv run uvicorn app.main:app --port 8000` in `services/api`).

## Build Commands

### Windows (VST3 + Standalone)
```powershell
cd apps/plugin
cmake -B build -G "Visual Studio 17 2022" -A x64
cmake --build build --config Release --target APPMOStudio_VST3 APPMOStudio_Standalone
```

### macOS (VST3 + AU + Standalone)
```bash
cd apps/plugin
cmake -B build -G Xcode
cmake --build build --config Release --target APPMOStudio_VST3 APPMOStudio_AU
```

## Plugin Validation (`pluginval`)
```bash
pluginval --strictness-level 5 --validate "apps/plugin/build/APPMOStudio_artefacts/Release/VST3/APPMO Studio.vst3"
```

## DAW Bridge Events (`HostBridge`)
- **JS -> C++ `startMidiDrag`**: `{ generationId, midiUrl }` downloads the `.mid` file to temp storage and invokes `performExternalDragDropOfFiles({ path }, false, this)` (always passing a valid `sourceComponent`).
- **JS -> C++ `exportToDisk`**: Native `FileChooser` fallback for DAWs that restrict external file DnD.
- **JS -> C++ `requestDawSync`**: Requests an immediate transport snapshot.
- **C++ -> JS `dawSync`**: `{ bpm, numerator, denominator, isPlaying }` emitted whenever the host DAW transport changes.
