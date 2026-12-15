import { Cpu, Loader2, ShieldCheck, Sliders } from "lucide-react";
import type { AntiClicheReport, Blueprint, TrackSpec } from "../lib/types";

interface BlueprintEditorProps {
  blueprint: Blueprint;
  antiCliche: AntiClicheReport | null;
  plannerSource: string;
  onUpdateChord: (barIndex: number, chordIdx: number, symbol: string) => void;
  onUpdateChordBeat?: (barIndex: number, chordIdx: number, beat: number) => void;
  onUpdateTrack?: (
    trackId: string,
    patch: Partial<Pick<TrackSpec, "gm_program" | "density" | "polyphony">>,
  ) => void;
  onGenerate: () => void;
  isGenerating: boolean;
  generationProgress?: { stage: string; progress: number; detail: string } | null;
}

export function BlueprintEditor({
  blueprint,
  antiCliche,
  plannerSource,
  onUpdateChord,
  onUpdateChordBeat,
  onUpdateTrack,
  onGenerate,
  isGenerating,
  generationProgress,
}: BlueprintEditorProps) {
  const ts = blueprint.global.time_signature;

  return (
    <section className="rounded-xl border border-[#262b36] bg-[#14171d] p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-sm font-semibold tracking-tight text-zinc-100">
            Stage 1 Blueprint
          </h2>
          <span className="rounded bg-[#1e232e] px-2 py-0.5 font-mono text-[11px] text-amber-300">
            {blueprint.global.key_root} {blueprint.global.mode}
          </span>
          <span className="rounded bg-[#1e232e] px-2 py-0.5 font-mono text-[11px] text-cyan-300">
            {ts.numerator}/{ts.denominator} [{ts.grouping.join("+")}]
          </span>
          <span className="rounded bg-[#1e232e] px-2 py-0.5 font-mono text-[11px] text-zinc-400">
            planner: {plannerSource}
          </span>
          {antiCliche && (
            <span className="inline-flex items-center gap-1 rounded bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-300">
              <ShieldCheck className="h-3 w-3" />
              novelty {(antiCliche.novelty_score * 100).toFixed(0)}%
              {antiCliche.applied_upgrade ? " (upgraded)" : ""}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onGenerate}
          disabled={isGenerating}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isGenerating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Cpu className="h-3.5 w-3.5" />}
          {isGenerating
            ? generationProgress
              ? `${generationProgress.stage} (${Math.round(generationProgress.progress * 100)}%)`
              : "Generating..."
            : "Generate 3 Candidates"}
        </button>
      </div>

      {isGenerating && generationProgress && (
        <div className="mb-3 rounded-lg border border-emerald-500/20 bg-[#0d0f12] px-3 py-2">
          <div className="mb-1 flex items-center justify-between font-mono text-[11px] text-emerald-300">
            <span>{generationProgress.detail}</span>
            <span>{Math.round(generationProgress.progress * 100)}%</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#1e232e]">
            <div
              className="h-full bg-emerald-400 transition-all duration-200"
              style={{ width: `${Math.round(generationProgress.progress * 100)}%` }}
            />
          </div>
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
        {blueprint.bars.map((bar) => (
          <div
            key={bar.bar_index}
            className="flex flex-col gap-1.5 rounded-lg border border-[#242934] bg-[#0d0f12] p-2.5"
          >
            <div className="flex items-center justify-between text-[10px] font-mono text-zinc-500">
              <span>BAR {bar.bar_index}</span>
              {bar.cadence_hint === "loop_turnaround" && (
                <span className="rounded bg-amber-500/15 px-1 text-[9px] text-amber-300">LOOP</span>
              )}
            </div>
            <div className="flex flex-col gap-1">
              {bar.chords.map((chord, cIdx) => (
                <div key={`${bar.bar_index}-${cIdx}`} className="flex items-center gap-1">
                  {onUpdateChordBeat ? (
                    <input
                      type="number"
                      min={1}
                      max={ts.numerator}
                      step={0.5}
                      value={chord.beat}
                      aria-label={`Bar ${bar.bar_index} chord ${cIdx + 1} beat`}
                      onChange={(e) => {
                        const val = Number(e.target.value);
                        if (!Number.isNaN(val) && val >= 1 && val < ts.numerator + 1) {
                          onUpdateChordBeat(bar.bar_index, cIdx, val);
                        }
                      }}
                      className="w-9 rounded border border-[#242934] bg-[#14171d] px-1 py-0.5 font-mono text-[10px] text-zinc-400 focus:border-cyan-500/70 focus:outline-none"
                    />
                  ) : (
                    <span className="w-4 font-mono text-[10px] text-zinc-600">{chord.beat}</span>
                  )}
                  <input
                    type="text"
                    value={chord.symbol}
                    onChange={(e) => onUpdateChord(bar.bar_index, cIdx, e.target.value)}
                    className="w-full rounded border border-[#242934] bg-[#14171d] px-1.5 py-0.5 font-mono text-xs font-medium text-zinc-100 focus:border-amber-500/70 focus:outline-none"
                  />
                </div>
              ))}
            </div>
            <div className="mt-auto pt-1">
              <div className="h-1 w-full overflow-hidden rounded-full bg-[#1e232e]">
                <div
                  className="h-full bg-amber-500/70"
                  style={{ width: `${Math.round(bar.tension * 100)}%` }}
                />
              </div>
            </div>
          </div>
        ))}
      </div>

      {onUpdateTrack && (
        <div className="mt-3 border-t border-[#242934] pt-3">
          <div className="mb-2 flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-wider text-zinc-500">
            <Sliders className="h-3 w-3" />
            Track Attributes (Pre-Generation)
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
            {blueprint.tracks.map((tr) => (
              <div
                key={tr.id}
                className="flex flex-col gap-1.5 rounded-lg border border-[#242934] bg-[#0d0f12] p-2"
              >
                <div className="flex items-center justify-between font-mono text-[11px]">
                  <span className="font-semibold text-zinc-200">{tr.id}</span>
                  <span className="text-[10px] text-zinc-500">{tr.role}</span>
                </div>
                <div className="flex items-center gap-2 font-mono text-[10px] text-zinc-400">
                  {!tr.is_drum && (
                    <label className="flex items-center gap-1">
                      GM
                      <input
                        type="number"
                        min={0}
                        max={127}
                        value={tr.gm_program ?? 0}
                        onChange={(e) =>
                          onUpdateTrack(tr.id, {
                            gm_program: Math.max(0, Math.min(127, Number(e.target.value) || 0)),
                          })
                        }
                        className="w-12 rounded border border-[#242934] bg-[#14171d] px-1 py-0.5 text-zinc-200"
                      />
                    </label>
                  )}
                  <label className="flex items-center gap-1">
                    Poly
                    <input
                      type="number"
                      min={1}
                      max={8}
                      value={tr.polyphony}
                      onChange={(e) =>
                        onUpdateTrack(tr.id, {
                          polyphony: Math.max(1, Math.min(8, Number(e.target.value) || 1)),
                        })
                      }
                      className="w-10 rounded border border-[#242934] bg-[#14171d] px-1 py-0.5 text-zinc-200"
                    />
                  </label>
                  <label className="flex flex-1 items-center gap-1">
                    Dens
                    <input
                      type="range"
                      min={0.1}
                      max={1}
                      step={0.05}
                      value={tr.density}
                      onChange={(e) => onUpdateTrack(tr.id, { density: Number(e.target.value) })}
                      className="w-full accent-amber-400"
                    />
                  </label>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}
