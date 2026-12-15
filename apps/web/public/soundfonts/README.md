# Bundled General MIDI SoundFont (`default.sf3`)

- **File:** `default.sf3` (auto-loaded at `./soundfonts/default.sf3` by SpessaSynth AudioWorklet in `apps/web/src/lib/audioEngine.ts`)
- **Upstream Source:** `FluidR3Mono_GM.sf3` from [MuseScore v3.6.2](https://github.com/musescore/MuseScore/blob/v3.6.2/share/sound/FluidR3Mono_GM.sf3)
- **License:** MIT License (Frank Wen / MuseScore) — commercial-safe, zero copyleft contamination.

Note: `*.sf3` binaries are excluded from git via `.gitignore` to keep repository size lean. To re-download on a fresh clone:

```powershell
Invoke-WebRequest -Uri "https://raw.githubusercontent.com/musescore/MuseScore/v3.6.2/share/sound/FluidR3Mono_GM.sf3" -OutFile "apps/web/public/soundfonts/default.sf3"
```
