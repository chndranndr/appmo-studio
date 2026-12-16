import { Download, Layers, Lock, Play, Redo2, Save, Shuffle, Square, Undo2, Unlock } from "lucide-react";
import type { SoundPreset } from "../lib/audioEngine";
import { isJuceHost } from "../lib/hostBridge";
import type { Blueprint, CandidateResult, LayerName, MutationOperation } from "../lib/types";

interface LayerMixerProps {
  blueprint: Blueprint;
  candidates: CandidateResult[];
  activeIdx: number;
  onSelectCandidate: (idx: number) => void;
  activeLayer: LayerName;
  onSelectLayer: (layer: LayerName) => void;
  mutedTracks: Set<string>;
  onToggleMute: (trackId: string) => void;
  onToggleLock: (trackId: string) => void;
  isPlaying: boolean;
  onTogglePlay: () => void;
  soundPreset: SoundPreset;
  onChangePreset: (preset: SoundPreset) => void;
  selectedBars: number[];
  mutationOp: MutationOperation;
  onChangeMutationOp: (op: MutationOperation) => void;
  onMutate: () => void;
  isMutating: boolean;
  canUndo: boolean;
  canRedo: boolean;
  onUndo: () => void;
  onRedo: () => void;
  isComparingOriginal: boolean;
  hasOriginal: boolean;
  onToggleCompare: () => void;
  onExport: () => void;
  onExportToDisk?: () => void;
  onExportStemPack: () => void;
  isExportingPack?: boolean;
}

const LAYERS: { id: LayerName; label: string }[] = [
  { id: "calm", label: "Calm" },
  { id: "exploration", label: "Exploration" },
  { id: "combat", label: "Combat (Full)" },
];

export function LayerMixer({
  blueprint,
  candidates,
  activeIdx,
  onSelectCandidate,
  activeLayer,
  onSelectLayer,
  mutedTracks,
  onToggleMute,
  onToggleLock,
  isPlaying,
  onTogglePlay,
  soundPreset,
  onChangePreset,
  selectedBars,
  mutationOp,
  onChangeMutationOp,
  onMutate,
  isMutating,
  canUndo,
  canRedo,
  onUndo,
  onRedo,
  isComparingOriginal,
  hasOriginal,
  onToggleCompare,
  onExport,
  onExportToDisk,
  onExportStemPack,
  isExportingPack = false,
}: LayerMixerProps) {
  const active = candidates[activeIdx];
  const juceHost = isJuceHost();

  return (
    <section className="flex flex-col gap-3 rounded-xl border border-[#262b36] bg-[#14171d] p-4">
      {/* Transport + Candidate Switcher + Export */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={onTogglePlay}
            className={`inline-flex items-center gap-2 rounded-lg px-4 py-2 text-xs font-semibold transition ${
              isPlaying
                ? "bg-rose-500 text-white hover:bg-rose-400"
                : "bg-zinc-100 text-zinc-950 hover:bg-white"
            }`}
          >
            {isPlaying ? <Square className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            {isPlaying ? "Stop" : "Play Loop"}
          </button>

          <select
            value={soundPreset}
            onChange={(e) => onChangePreset(e.target.value as SoundPreset)}
            className="rounded-lg border border-[#2c3240] bg-[#0d0f12] px-2.5 py-2 text-xs text-zinc-200"
          >
            <option value="indie_rhodes">Sound: Felt Rhodes</option>
            <option value="analog_pad">Sound: Analog Synth</option>
            <option value="chiptune_fm">Sound: Chiptune FM</option>
          </select>

          <div className="flex items-center gap-1 rounded-lg border border-[#242934] bg-[#0d0f12] p-1">
            {candidates.map((cand, idx) => (
              <button
                key={cand.generation_id}
                type="button"
                onClick={() => onSelectCandidate(idx)}
                className={`rounded-md px-2.5 py-1 font-mono text-xs transition ${
                  idx === activeIdx
                    ? "bg-amber-500/20 text-amber-300"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                Cand {String.fromCharCode(65 + idx)}
                <span className="ml-1.5 text-[10px] opacity-75">
                  Rh {Math.round(cand.scores.harmonic_consistency * 100)}%
                </span>
              </button>
            ))}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            value={mutationOp}
            onChange={(e) => onChangeMutationOp(e.target.value as MutationOperation)}
            className="rounded-lg border border-[#2c3240] bg-[#0d0f12] px-2.5 py-2 text-xs text-zinc-200"
          >
            <option value="infill_bars">Op: Infill Bars</option>
            <option value="regenerate_track">Op: Regenerate Track</option>
            <option value="reharmonize">Op: Reharmonize</option>
            <option value="mutate_rhythm">Op: Mutate Rhythm</option>
          </select>

          <button
            type="button"
            onClick={onMutate}
            disabled={isMutating || isComparingOriginal}
            className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/50 bg-amber-500/10 px-3.5 py-2 text-xs font-semibold text-amber-300 transition hover:bg-amber-500/20 disabled:opacity-50"
          >
            <Shuffle className="h-3.5 w-3.5" />
            {isMutating
              ? "Mutating..."
              : selectedBars.length > 0 && mutationOp === "infill_bars"
                ? `Mutate Bars (${selectedBars.join(",")})`
                : "Mutate"}
          </button>

          <div className="flex items-center gap-1 rounded-lg border border-[#242934] bg-[#0d0f12] p-1">
            <button
              type="button"
              onClick={onUndo}
              disabled={!canUndo}
              title="Undo mutation"
              className="rounded p-1 text-zinc-300 hover:bg-[#1e232e] disabled:opacity-30"
            >
              <Undo2 className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={onRedo}
              disabled={!canRedo}
              title="Redo mutation"
              className="rounded p-1 text-zinc-300 hover:bg-[#1e232e] disabled:opacity-30"
            >
              <Redo2 className="h-3.5 w-3.5" />
            </button>
            {hasOriginal && (
              <button
                type="button"
                onClick={onToggleCompare}
                title="Toggle A/B compare with original unmutated candidate"
                className={`rounded px-2 py-0.5 font-mono text-[10px] font-semibold transition ${
                  isComparingOriginal
                    ? "bg-cyan-400/20 text-cyan-200"
                    : "text-zinc-400 hover:text-zinc-200"
                }`}
              >
                {isComparingOriginal ? "Return to edit" : "Compare Original"}
              </button>
            )}
          </div>

          <button
            type="button"
            onClick={onExport}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-400 px-4 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-cyan-300"
          >
            <Download className="h-3.5 w-3.5" />
            {juceHost ? "Drag to DAW" : "Export .mid"}
          </button>

          {juceHost && onExportToDisk && (
            <button
              type="button"
              onClick={onExportToDisk}
              title="Save .mid directly to disk (fallback if DAW restricts drag-and-drop)"
              className="inline-flex items-center gap-1 rounded-lg border border-[#2c3240] bg-[#1a1f29] px-2.5 py-2 text-xs font-medium text-zinc-200 transition hover:border-cyan-400/50"
            >
              <Save className="h-3.5 w-3.5" />
              Disk
            </button>
          )}

          <button
            type="button"
            onClick={onExportStemPack}
            disabled={isExportingPack}
            title="Download harmonically locked Calm / Exploration / Combat .mid stems + FMOD/Wwise manifest"
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-2 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/20 disabled:opacity-50"
          >
            <Layers className="h-3.5 w-3.5" />
            {isExportingPack ? "Packing..." : "Stem Pack (.zip)"}
          </button>
        </div>
      </div>

      {/* Vertical Layering Intensity Bar + Per-Track Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#242934] pt-3">
        <div className="flex items-center gap-1.5">
          <span className="mr-1 text-[11px] font-medium uppercase tracking-wider text-zinc-500">
            Game Layer:
          </span>
          {LAYERS.map((layer) => (
            <button
              key={layer.id}
              type="button"
              onClick={() => onSelectLayer(layer.id)}
              className={`rounded-md border px-2.5 py-1 text-xs transition ${
                activeLayer === layer.id
                  ? "border-cyan-400/60 bg-cyan-400/15 text-cyan-200"
                  : "border-[#242934] bg-[#0d0f12] text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {layer.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {blueprint.tracks.map((track) => {
            const isMuted = mutedTracks.has(track.id);
            const noteCount =
              active?.tracks.find((t) => t.track_id === track.id)?.notes.length ?? 0;
            return (
              <div
                key={track.id}
                className="flex items-center gap-1.5 rounded-md border border-[#242934] bg-[#0d0f12] px-2.5 py-1 text-xs"
              >
                <span className="font-mono font-medium text-zinc-200">{track.id}</span>
                <span className="font-mono text-[10px] text-zinc-500">({noteCount})</span>
                <button
                  type="button"
                  onClick={() => onToggleMute(track.id)}
                  title="Mute / Unmute track"
                  className={`rounded px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                    isMuted
                      ? "bg-rose-500/20 text-rose-300"
                      : "bg-[#1e232e] text-zinc-400 hover:text-zinc-100"
                  }`}
                >
                  M
                </button>
                <button
                  type="button"
                  onClick={() => onToggleLock(track.id)}
                  title="Lock track during Mutation / Infill"
                  className={`rounded p-0.5 ${
                    track.locked
                      ? "bg-amber-500/20 text-amber-300"
                      : "text-zinc-500 hover:text-zinc-200"
                  }`}
                >
                  {track.locked ? <Lock className="h-3 w-3" /> : <Unlock className="h-3 w-3" />}
                </button>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
