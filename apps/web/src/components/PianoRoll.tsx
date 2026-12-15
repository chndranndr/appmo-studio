import { useEffect, useMemo, useRef } from "react";
import type { Blueprint, CandidateResult } from "../lib/types";

const TRACK_COLORS: Record<string, string> = {
  chords: "#f59e0b", // amber
  bass: "#06b6d4",   // cyan
  melody: "#10b981", // emerald
  drums: "#f43f5e",  // rose
};

interface PianoRollProps {
  blueprint: Blueprint;
  candidate: CandidateResult;
  playheadTick: number;
  mutedTracks: Set<string>;
  selectedBars: number[];
  onToggleBar: (barIndex: number) => void;
}

export function PianoRoll({
  blueprint,
  candidate,
  playheadTick,
  mutedTracks,
  selectedBars,
  onToggleBar,
}: PianoRollProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const ts = blueprint.global.time_signature;
  const numBars = blueprint.global.num_bars;
  const selectedSet = useMemo(() => new Set(selectedBars), [selectedBars]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const dpr = window.devicePixelRatio || 1;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    ctx.scale(dpr, dpr);

    // Background
    ctx.fillStyle = "#0b0d10";
    ctx.fillRect(0, 0, width, height);

    const minPitch = 28;
    const maxPitch = 88;
    const pitchSpan = maxPitch - minPitch + 1;
    const rowH = height / pitchSpan;
    const totalTicks = candidate.total_ticks;
    const ticksPerPulse = (candidate.ppq * 4) / ts.denominator;
    const ticksPerBar = ticksPerPulse * ts.numerator;

    // 1. Highlight selected mutation bars
    for (let b = 1; b <= numBars; b++) {
      if (selectedSet.has(b)) {
        const x0 = (((b - 1) * ticksPerBar) / totalTicks) * width;
        const bw = (ticksPerBar / totalTicks) * width;
        ctx.fillStyle = "rgba(245, 158, 11, 0.08)";
        ctx.fillRect(x0, 0, bw, height);
      }
    }

    // 2. Subtle horizontal octave guide lines
    for (let p = minPitch; p <= maxPitch; p++) {
      if (p % 12 === 0) {
        const y = height - (p - minPitch + 1) * rowH;
        ctx.fillStyle = "rgba(255,255,255,0.025)";
        ctx.fillRect(0, y, width, rowH);
      }
    }

    // 3. Vertical grid respecting odd-meter grouping (e.g. 7/8 [2,2,3])
    const groupAccents = new Set<number>();
    let acc = 0;
    for (const g of ts.grouping) {
      groupAccents.add(acc);
      acc += g;
    }

    for (let b = 0; b < numBars; b++) {
      for (let pulse = 0; pulse < ts.numerator; pulse++) {
        const tick = b * ticksPerBar + pulse * ticksPerPulse;
        const x = (tick / totalTicks) * width;
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, height);
        if (pulse === 0) {
          ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
          ctx.lineWidth = 1.25;
        } else if (groupAccents.has(pulse)) {
          ctx.strokeStyle = "rgba(245, 158, 11, 0.22)";
          ctx.lineWidth = 1;
        } else {
          ctx.strokeStyle = "rgba(148, 163, 184, 0.08)";
          ctx.lineWidth = 0.75;
        }
        ctx.stroke();
      }
    }

    // 4. Draw multi-track MIDI notes
    for (const track of candidate.tracks) {
      const color = TRACK_COLORS[track.track_id] ?? "#a78bfa";
      const isMuted = mutedTracks.has(track.track_id);
      ctx.fillStyle = color;

      for (const note of track.notes) {
        if (note.pitch < minPitch || note.pitch > maxPitch) continue;
        const x = (note.start_tick / totalTicks) * width;
        const w = Math.max(3, (note.duration_tick / totalTicks) * width - 1);
        const y = height - (note.pitch - minPitch + 1) * rowH;
        const h = Math.max(3, rowH - 1);

        const velAlpha = 0.45 + (note.velocity / 127) * 0.55;
        ctx.globalAlpha = isMuted ? 0.14 : velAlpha;
        ctx.fillRect(x, y, w, h);
      }
    }
    ctx.globalAlpha = 1;

    // 5. Playhead
    const px = (playheadTick / totalTicks) * width;
    ctx.beginPath();
    ctx.moveTo(px, 0);
    ctx.lineTo(px, height);
    ctx.strokeStyle = "#f8fafc";
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }, [blueprint, candidate, playheadTick, mutedTracks, selectedSet, numBars, ts]);

  return (
    <div className="flex flex-col overflow-hidden rounded-xl border border-[#262b36] bg-[#0b0d10]">
      {/* Clickable Bar Header for Targeted Mutation Selection */}
      <div
        className="grid border-b border-[#242934] bg-[#14171d]"
        style={{ gridTemplateColumns: `repeat(${numBars}, minmax(0, 1fr))` }}
      >
        {blueprint.bars.map((bar) => {
          const isSel = selectedSet.has(bar.bar_index);
          return (
            <button
              key={bar.bar_index}
              type="button"
              onClick={() => onToggleBar(bar.bar_index)}
              title="Click to toggle bar for Targeted Mutation / Infill"
              className={`border-r border-[#242934] px-2 py-1.5 text-left font-mono text-[11px] transition last:border-r-0 ${
                isSel
                  ? "bg-amber-500/20 text-amber-300"
                  : "text-zinc-400 hover:bg-[#1c2029] hover:text-zinc-200"
              }`}
            >
              <span className="font-semibold">B{bar.bar_index}</span>{" "}
              <span className="text-[10px] opacity-75">{bar.chords[0]?.symbol}</span>
            </button>
          );
        })}
      </div>

      <canvas ref={canvasRef} className="h-[300px] w-full block" />

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#242934] bg-[#14171d] px-3 py-1.5 text-[11px] text-zinc-400">
        <div className="flex items-center gap-3">
          {Object.entries(TRACK_COLORS).map(([id, color]) => (
            <span key={id} className="inline-flex items-center gap-1.5 font-mono">
              <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: color }} />
              {id}
            </span>
          ))}
        </div>
        <span className="font-mono text-[10px] text-zinc-500">
          Click bar headers above to select target bars for mutation
          {selectedBars.length > 0 ? ` (Selected: Bars ${selectedBars.join(", ")})` : ""}
        </span>
      </div>
    </div>
  );
}
