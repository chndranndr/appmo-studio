import { useCallback, useEffect, useState } from "react";
import { Activity, Disc3 } from "lucide-react";
import { BlueprintEditor } from "./components/BlueprintEditor";
import { HarmonicRhythmLab } from "./components/harmonic-lab/HarmonicRhythmLab";
import { LayerMixer } from "./components/LayerMixer";
import { PianoRoll } from "./components/PianoRoll";
import { PromptBar } from "./components/PromptBar";
import {
  accompanyMidi,
  generateCandidatesStream,
  getFeedbackStats,
  getHealth,
  logFeedback,
  transformCandidate,
  mutateCandidate,
  planBlueprint,
  type JobProgressEvent,
} from "./lib/apiClient";
import { studioAudio, type AudioBackendMode, type SoundPreset } from "./lib/audioEngine";
import {
  exportMidiFile,
  exportMidiToDisk,
  exportStemPack,
  isJuceHost,
  subscribeDawSync,
} from "./lib/hostBridge";
import type {
  AntiClicheReport,
  Blueprint,
  CandidateResult,
  DawSyncEvent,
  HealthResponse,
  LayerName,
  MutationOperation,
  PlanRequest,
  TransformMode,
} from "./lib/types";

const INITIAL_PLAN_REQ: PlanRequest = {
  prompt: "mysterious forest ruin, indie game vibe, slightly melancholic",
  key_root: "D",
  mode: "dorian",
  numerator: 7,
  denominator: 8,
  grouping: [2, 2, 3],
  tempo_bpm: 108,
  num_bars: 8,
  harmonic_spice: 0.75,
  seamless_loop: true,
  swing: 0.08,
};

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [planReq, setPlanReq] = useState<PlanRequest>(INITIAL_PLAN_REQ);
  const [blueprint, setBlueprint] = useState<Blueprint | null>(null);
  const [antiCliche, setAntiCliche] = useState<AntiClicheReport | null>(null);
  const [plannerSource, setPlannerSource] = useState<string>("theory_fallback");

  const [candidates, setCandidates] = useState<CandidateResult[]>([]);
  const [history, setHistory] = useState<{ candidate: CandidateResult; blueprint: Blueprint }[][]>(
    [],
  );
  const [historyPtr, setHistoryPtr] = useState<number[]>([]);
  const [activeIdx, setActiveIdx] = useState(0);
  const [isComparingOriginal, setIsComparingOriginal] = useState(false);
  const [mutationOp, setMutationOp] = useState<MutationOperation>("infill_bars");
  const [dpoCount, setDpoCount] = useState(0);
  const [activeLayer, setActiveLayer] = useState<LayerName>("combat");
  const [mutedTracks, setMutedTracks] = useState<Set<string>>(new Set());
  const [selectedBars, setSelectedBars] = useState<number[]>([]);

  const [isPlanning, setIsPlanning] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [generationProgress, setGenerationProgress] = useState<JobProgressEvent | null>(null);
  const [audioBackend, setAudioBackend] = useState<AudioBackendMode>(studioAudio.getBackendMode());
  const [soundFontLabel, setSoundFontLabel] = useState<string | null>(null);
  const [isMutating, setIsMutating] = useState(false);
  const [isAccompanying, setIsAccompanying] = useState(false);
  const [isExportingPack, setIsExportingPack] = useState(false);
  const [dawSync, setDawSync] = useState<DawSyncEvent | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [playheadTick, setPlayheadTick] = useState(0);
  const [soundPreset, setSoundPreset] = useState<SoundPreset>("indie_rhodes");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    getHealth()
      .then(setHealth)
      .catch(() => setHealth(null));
    getFeedbackStats()
      .then((res) => setDpoCount(res.total_preference_pairs))
      .catch(() => {});
    studioAudio.onPlayheadTick(setPlayheadTick);
    studioAudio
      .tryLoadDefaultSoundFont()
      .then((loaded) => {
        if (loaded) {
          setAudioBackend(studioAudio.getBackendMode());
          setSoundFontLabel(studioAudio.getSoundFontName());
        }
      })
      .catch(() => {});
    const unsubDaw = subscribeDawSync((ev) => {
      setDawSync(ev);
      setPlanReq((prev) => ({
        ...prev,
        tempo_bpm: ev.bpm,
        numerator: ev.numerator,
        denominator: ev.denominator,
        grouping:
          ev.numerator === 7 && ev.denominator === 8
            ? [2, 2, 3]
            : ev.numerator === 5 && ev.denominator === 4
              ? [3, 2]
              : [ev.numerator],
      }));
    });
    return () => {
      unsubDaw();
      studioAudio.stop();
    };
  }, []);

  const currentStack = history[activeIdx] ?? [];
  const currentPtr = historyPtr[activeIdx] ?? 0;
  const activeCandidate =
    (isComparingOriginal ? currentStack[0] : currentStack[currentPtr])?.candidate ??
    candidates[activeIdx] ??
    null;

  const applyLayerFilter = useCallback((layer: LayerName, bp: Blueprint | null) => {
    setActiveLayer(layer);
    if (!bp) return;
    const nextMuted = new Set<string>();
    for (const tr of bp.tracks) {
      if (!tr.active_layers.includes(layer)) {
        nextMuted.add(tr.id);
      }
    }
    setMutedTracks(nextMuted);
    studioAudio.setMutedTracks(nextMuted);
  }, []);

  const syncPlan = (bp: Blueprint) => {
    const {
      key_root,
      mode,
      time_signature: { numerator, denominator, grouping },
    } = bp.global;
    setPlanReq((prev) => ({ ...prev, key_root, mode, numerator, denominator, grouping }));
  };

  const restore = (index: number, ptr: number, compare = false) => {
    const entry = history[index]?.[compare ? 0 : ptr];
    if (!entry) return;
    setActiveIdx(index);
    setIsComparingOriginal(compare);
    setHistoryPtr((prev) => prev.map((value, i) => (i === index ? ptr : value)));
    setBlueprint(entry.blueprint);
    syncPlan(entry.blueprint);
    studioAudio.updateCandidateLive(entry.candidate, entry.blueprint.global.tempo_bpm);
    setCandidates((prev) => prev.map((c, i) => (i === index ? entry.candidate : c)));
  };

  const pushEdit = (candidate: CandidateResult, bp: Blueprint) => {
    if (!blueprint) return;
    setCandidates((prev) => prev.map((c, i) => (i === activeIdx ? candidate : c)));
    setHistory((prev) =>
      prev.map((stack, i) =>
        i === activeIdx
          ? [
              ...stack.slice(0, currentPtr),
              { ...stack[currentPtr], blueprint },
              { candidate, blueprint: bp },
            ]
          : stack,
      ),
    );
    setHistoryPtr((prev) => prev.map((ptr, i) => (i === activeIdx ? ptr + 1 : ptr)));
    setBlueprint(bp);
    syncPlan(bp);
    studioAudio.updateCandidateLive(candidate, bp.global.tempo_bpm);
  };

  const handleTransform = async (patch: Partial<PlanRequest>, mode: TransformMode = "instant") => {
    if (!blueprint || !activeCandidate) {
      setPlanReq((prev) => ({ ...prev, ...patch }));
      if (blueprint) setStatusMsg("Plan Blueprint to rebuild chords with the new settings.");
      setBlueprint(null);
      return;
    }
    const ts = blueprint.global.time_signature;
    setIsMutating(true);
    setErrorMsg(null);
    try {
      const result = await transformCandidate({
        parent_generation_id: activeCandidate.generation_id,
        blueprint,
        target_key_root: patch.key_root,
        target_mode: patch.mode,
        target_time_signature: patch.grouping
          ? {
              ...ts,
              numerator: patch.numerator ?? ts.numerator,
              denominator: patch.denominator ?? ts.denominator,
              grouping: patch.grouping,
            }
          : undefined,
        transform_mode: mode,
      });
      pushEdit(result.candidate, result.blueprint);
      setStatusMsg("Applied " + mode.replaceAll("_", " ") + " · " + result.candidate.engine_used);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Transform failed.");
    } finally {
      setIsMutating(false);
    }
  };

  const handlePlan = async () => {
    setErrorMsg(null);
    setIsPlanning(true);
    try {
      const res = await planBlueprint(planReq);
      syncPlan(res.blueprint);
      setBlueprint(res.blueprint);
      studioAudio.stop();
      setIsPlaying(false);
      setCandidates([]);
      setHistory([]);
      setHistoryPtr([]);
      setIsComparingOriginal(false);
      setAntiCliche(res.anti_cliche);
      setPlannerSource(res.planner_source);
      setSelectedBars([]);
      setStatusMsg(`Blueprint ready (${res.planner_source}). Review chords or click Generate.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to plan blueprint.");
    } finally {
      setIsPlanning(false);
    }
  };

  const handleGenerate = async () => {
    if (!blueprint) return;
    studioAudio.stop();
    setIsPlaying(false);
    setErrorMsg(null);
    setIsGenerating(true);
    setGenerationProgress({
      job_id: "",
      stage: "queued",
      progress: 0.05,
      detail: "Submitting generation job...",
    });
    try {
      const res = await generateCandidatesStream(blueprint, 3, (ev) => {
        setGenerationProgress(ev);
      });
      setCandidates(res.candidates);
      setHistory(res.candidates.map((candidate) => [{ candidate, blueprint }]));
      setHistoryPtr(res.candidates.map(() => 0));
      setIsComparingOriginal(false);
      setActiveIdx(0);
      applyLayerFilter("combat", blueprint);
      setStatusMsg(`Generated ${res.candidates.length} ranked multi-track candidates.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to generate MIDI.");
    } finally {
      setIsGenerating(false);
      setGenerationProgress(null);
    }
  };

  const handleMutate = async () => {
    if (!blueprint || !activeCandidate) return;
    studioAudio.stop();
    setIsPlaying(false);
    setErrorMsg(null);
    setIsMutating(true);
    try {
      const unlockedTracks = blueprint.tracks.filter((t) => !t.locked).map((t) => t.id);
      if (unlockedTracks.length === 0) {
        setErrorMsg("Unlock at least one track before mutating.");
        return;
      }
      const mutated = await mutateCandidate(blueprint, {
        parent_generation_id: activeCandidate.generation_id,
        seed: Math.floor(Math.random() * 1_000_000),
        operation: mutationOp,
        target_tracks: unlockedTracks,
        target_bars: mutationOp === "infill_bars" ? [...selectedBars].sort((a, b) => a - b) : [],
        preserve_harmony: true,
        temperature: 1.05,
      });

      const rejectedIds = candidates
        .filter((c) => c.generation_id !== activeCandidate.generation_id)
        .map((c) => c.generation_id);
      if (rejectedIds.length > 0) {
        logFeedback({
          blueprint,
          chosen_generation_id: activeCandidate.generation_id,
          rejected_generation_ids: rejectedIds,
          event_type: "mutate",
        })
          .then(() => setDpoCount((n) => n + 1))
          .catch(() => {});
      }

      pushEdit(mutated, blueprint);
      setStatusMsg(
        `Mutated (${mutationOp}) on ${unlockedTracks.join(", ")} — locked tracks preserved 100%.`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to mutate candidate.");
    } finally {
      setIsMutating(false);
    }
  };

  const handleExport = async () => {
    if (!blueprint || !activeCandidate) return;
    try {
      await exportMidiFile(activeCandidate.generation_id, activeCandidate.midi_url);
      const rejectedIds = candidates
        .filter((c) => c.generation_id !== activeCandidate.generation_id)
        .map((c) => c.generation_id);
      if (rejectedIds.length > 0) {
        logFeedback({
          blueprint,
          chosen_generation_id: activeCandidate.generation_id,
          rejected_generation_ids: rejectedIds,
          event_type: "export",
        })
          .then(() => setDpoCount((n) => n + 1))
          .catch(() => {});
      }
      setStatusMsg(`Exported appmo_${activeCandidate.generation_id}.mid (SMF Type 1).`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to export MIDI.");
    }
  };

  const handleExportToDisk = async () => {
    if (!activeCandidate) return;
    try {
      await exportMidiToDisk(activeCandidate.generation_id, activeCandidate.midi_url);
      setStatusMsg(`Saved appmo_${activeCandidate.generation_id}.mid to disk.`);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to save MIDI to disk.");
    }
  };

  const handleExportStemPack = async () => {
    if (!blueprint || !activeCandidate) return;
    setErrorMsg(null);
    setIsExportingPack(true);
    try {
      await exportStemPack(activeCandidate.generation_id);
      const rejectedIds = candidates
        .filter((c) => c.generation_id !== activeCandidate.generation_id)
        .map((c) => c.generation_id);
      if (rejectedIds.length > 0) {
        logFeedback({
          blueprint,
          chosen_generation_id: activeCandidate.generation_id,
          rejected_generation_ids: rejectedIds,
          event_type: "export",
        })
          .then(() => setDpoCount((n) => n + 1))
          .catch(() => {});
      }
      setStatusMsg(
        `Exported Vertical Layering stem pack (Calm / Exploration / Combat + FMOD/Wwise manifest).`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to export stem pack.");
    } finally {
      setIsExportingPack(false);
    }
  };

  const handleUploadMidi = async (file: File) => {
    studioAudio.stop();
    setIsPlaying(false);
    setErrorMsg(null);
    setIsAccompanying(true);
    try {
      const res = await accompanyMidi(file, {
        prompt: planReq.prompt || `Accompaniment for ${file.name}`,
        harmonic_spice: planReq.harmonic_spice,
        seamless_loop: planReq.seamless_loop,
      });
      syncPlan(res.blueprint);
      setBlueprint(res.blueprint);
      setAntiCliche(null);
      setPlannerSource("theory_fallback");
      setCandidates([res.candidate]);
      setHistory([[{ candidate: res.candidate, blueprint: res.blueprint }]]);
      setHistoryPtr([0]);
      setActiveIdx(0);
      setIsComparingOriginal(false);
      setSelectedBars([]);
      applyLayerFilter("combat", res.blueprint);
      setStatusMsg(
        `Accompaniment generated for '${file.name}' — uploaded melody track locked 100% intact.`,
      );
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to accompany uploaded MIDI.");
    } finally {
      setIsAccompanying(false);
    }
  };

  const handleTogglePlay = () => {
    if (!activeCandidate || !blueprint) return;
    if (isPlaying) {
      studioAudio.stop();
      setIsPlaying(false);
    } else {
      studioAudio.setPreset(soundPreset);
      studioAudio.setMutedTracks(mutedTracks);
      studioAudio.start(activeCandidate, blueprint.global.tempo_bpm);
      setIsPlaying(true);
    }
  };

  return (
    <div className="min-h-screen bg-[#0d0f12] text-zinc-100">
      <header className="border-b border-[#222631] bg-[#11141a] px-5 py-3">
        <div className="mx-auto flex max-w-7xl items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Disc3 className="h-5 w-5 text-amber-400" />
            <span className="text-sm font-bold tracking-tight">APPMO Studio</span>
            <span className="rounded bg-[#1d222d] px-1.5 py-0.5 font-mono text-[10px] text-zinc-400">
              v1.1 V1
            </span>
            {isJuceHost() && (
              <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                DAW Sync
                {dawSync ? `: ${dawSync.bpm} BPM ${dawSync.numerator}/${dawSync.denominator}` : ""}
              </span>
            )}
          </div>

          <div className="flex items-center gap-3 font-mono text-[11px] text-zinc-400">
            <span className="inline-flex items-center gap-1.5">
              <Activity
                className={`h-3.5 w-3.5 ${health ? "text-emerald-400" : "text-rose-400"}`}
              />
              {health ? "API Online" : "API Offline"}
            </span>
            {health && (
              <span className="hidden sm:inline text-zinc-500">
                OpenAI: {health.planner.openai_configured ? health.planner.model : "fallback mode"}
              </span>
            )}
            <label className="cursor-pointer rounded bg-[#1d222d] px-2 py-0.5 text-[10px] text-cyan-300 transition hover:bg-[#262d3c]">
              {audioBackend === "spessasynth_sf3"
                ? `SF3: ${soundFontLabel ?? "Loaded"}`
                : "Load .sf3/.sf2"}
              <input
                type="file"
                accept=".sf3,.sf2"
                className="hidden"
                onChange={async (e) => {
                  const file = e.target.files?.[0];
                  if (!file) return;
                  try {
                    const buf = await file.arrayBuffer();
                    const ok = await studioAudio.loadSoundFontBuffer(buf, file.name);
                    if (ok) {
                      setAudioBackend(studioAudio.getBackendMode());
                      setSoundFontLabel(studioAudio.getSoundFontName());
                      setStatusMsg(
                        `Loaded SoundFont '${file.name}' into SpessaSynth AudioWorklet.`,
                      );
                    }
                  } catch (err) {
                    setErrorMsg(
                      err instanceof Error ? err.message : "Failed to load SoundFont file.",
                    );
                  } finally {
                    e.target.value = "";
                  }
                }}
              />
            </label>
            <span className="rounded bg-[#1d222d] px-2 py-0.5 text-[10px] text-amber-300">
              DPO Pairs: {dpoCount}
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto flex max-w-7xl flex-col gap-4 px-5 py-5">
        <div inert={isMutating || isGenerating}>
          <PromptBar
            value={planReq}
            onChange={setPlanReq}
            onPlan={handlePlan}
            isPlanning={isPlanning}
            onUploadMidi={handleUploadMidi}
            isAccompanying={isAccompanying}
          />
        </div>
        {errorMsg && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-200">
            {errorMsg}
          </div>
        )}
        {statusMsg && !errorMsg && (
          <div className="rounded-lg border border-[#262b36] bg-[#14171d] px-4 py-2 font-mono text-xs text-zinc-400">
            {statusMsg}
          </div>
        )}

        {blueprint && (
          <div inert={isMutating || isComparingOriginal}>
            <BlueprintEditor
              blueprint={blueprint}
              antiCliche={antiCliche}
              plannerSource={plannerSource}
              onUpdateChord={(barIndex, chordIdx, symbol) => {
                setBlueprint((prev) => {
                  if (!prev) return prev;
                  return {
                    ...prev,
                    bars: prev.bars.map((b) =>
                      b.bar_index === barIndex
                        ? {
                            ...b,
                            chords: b.chords.map((c, idx) =>
                              idx === chordIdx ? { ...c, symbol } : c,
                            ),
                          }
                        : b,
                    ),
                  };
                });
              }}
              onUpdateChordBeat={(barIndex, chordIdx, beat) => {
                setBlueprint((prev) => {
                  if (!prev) return prev;
                  return {
                    ...prev,
                    bars: prev.bars.map((b) =>
                      b.bar_index === barIndex
                        ? {
                            ...b,
                            chords: b.chords.map((c, idx) =>
                              idx === chordIdx ? { ...c, beat } : c,
                            ),
                          }
                        : b,
                    ),
                  };
                });
              }}
              onUpdateTrack={(trackId, patch) => {
                setBlueprint((prev) => {
                  if (!prev) return prev;
                  return {
                    ...prev,
                    tracks: prev.tracks.map((t) => (t.id === trackId ? { ...t, ...patch } : t)),
                  };
                });
              }}
              onGenerate={handleGenerate}
              isGenerating={isGenerating}
              generationProgress={generationProgress}
            />
          </div>
        )}

        <HarmonicRhythmLab
          plan={
            activeCandidate && blueprint
              ? {
                  ...planReq,
                  ...blueprint.global.time_signature,
                  key_root: blueprint.global.key_root,
                  mode: blueprint.global.mode,
                }
              : planReq
          }
          candidate={activeCandidate}
          busy={isComparingOriginal || isPlanning || isGenerating || isMutating || isAccompanying}
          tick={isPlaying ? playheadTick : null}
          muted={mutedTracks}
          change={handleTransform}
        />

        {blueprint && activeCandidate && (
          <>
            <div inert={isMutating}>
              <LayerMixer
                blueprint={blueprint}
                candidates={candidates}
                activeIdx={activeIdx}
                onSelectCandidate={(idx) => restore(idx, historyPtr[idx])}
                activeLayer={activeLayer}
                onSelectLayer={(layer) => applyLayerFilter(layer, blueprint)}
                mutedTracks={mutedTracks}
                onToggleMute={(trackId) => {
                  setMutedTracks((prev) => {
                    const next = new Set(prev);
                    if (next.has(trackId)) next.delete(trackId);
                    else next.add(trackId);
                    studioAudio.setMutedTracks(next);
                    return next;
                  });
                }}
                onToggleLock={(trackId) => {
                  setBlueprint((prev) => {
                    if (!prev) return prev;
                    return {
                      ...prev,
                      tracks: prev.tracks.map((t) =>
                        t.id === trackId ? { ...t, locked: !t.locked } : t,
                      ),
                    };
                  });
                }}
                isPlaying={isPlaying}
                onTogglePlay={handleTogglePlay}
                soundPreset={soundPreset}
                onChangePreset={(p) => {
                  setSoundPreset(p);
                  studioAudio.setPreset(p);
                }}
                selectedBars={selectedBars}
                mutationOp={mutationOp}
                onChangeMutationOp={setMutationOp}
                onMutate={handleMutate}
                isMutating={isMutating}
                canUndo={currentPtr > 0 && !isComparingOriginal}
                canRedo={currentPtr < currentStack.length - 1 && !isComparingOriginal}
                onUndo={() => restore(activeIdx, currentPtr - 1)}
                onRedo={() => restore(activeIdx, currentPtr + 1)}
                isComparingOriginal={isComparingOriginal}
                hasOriginal={currentStack.length > 1}
                onToggleCompare={() => restore(activeIdx, currentPtr, !isComparingOriginal)}
                onExport={handleExport}
                onExportToDisk={handleExportToDisk}
                onExportStemPack={handleExportStemPack}
                isExportingPack={isExportingPack}
              />
            </div>
            <PianoRoll
              blueprint={blueprint}
              candidate={activeCandidate}
              playheadTick={playheadTick}
              mutedTracks={mutedTracks}
              selectedBars={selectedBars}
              onToggleBar={(barIdx) => {
                setSelectedBars((prev) =>
                  prev.includes(barIdx)
                    ? prev.filter((b) => b !== barIdx)
                    : [...prev, barIdx].sort((a, b) => a - b),
                );
              }}
            />
          </>
        )}
      </main>
    </div>
  );
}

export default App;
