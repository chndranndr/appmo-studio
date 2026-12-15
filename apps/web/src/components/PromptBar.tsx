import { useRef } from "react";
import { Sparkles, Loader2, Upload } from "lucide-react";
import type { KeyRoot, ModeName, PlanRequest } from "../lib/types";

const KEY_ROOTS: KeyRoot[] = [
  "C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B",
];

const MODES: { value: ModeName; label: string }[] = [
  { value: "dorian", label: "Dorian" },
  { value: "lydian", label: "Lydian" },
  { value: "phrygian", label: "Phrygian" },
  { value: "mixolydian", label: "Mixolydian" },
  { value: "aeolian", label: "Aeolian (Minor)" },
  { value: "harmonic_minor", label: "Harmonic Minor" },
  { value: "ionian", label: "Ionian (Major)" },
];

const METER_PRESETS: { label: string; numerator: number; denominator: 2 | 4 | 8 | 16; grouping: number[] }[] = [
  { label: "7/8 [2,2,3]", numerator: 7, denominator: 8, grouping: [2, 2, 3] },
  { label: "7/8 [3,2,2]", numerator: 7, denominator: 8, grouping: [3, 2, 2] },
  { label: "5/4 [3,2]", numerator: 5, denominator: 4, grouping: [3, 2] },
  { label: "5/4 [2,3]", numerator: 5, denominator: 4, grouping: [2, 3] },
  { label: "4/4 [4]", numerator: 4, denominator: 4, grouping: [4] },
  { label: "6/8 [3,3]", numerator: 6, denominator: 8, grouping: [3, 3] },
  { label: "3/4 [3]", numerator: 3, denominator: 4, grouping: [3] },
];

interface PromptBarProps {
  value: PlanRequest;
  onChange: (next: PlanRequest) => void;
  onPlan: () => void;
  isPlanning: boolean;
  onUploadMidi?: (file: File) => void;
  isAccompanying?: boolean;
}

export function PromptBar({
  value,
  onChange,
  onPlan,
  isPlanning,
  onUploadMidi,
  isAccompanying = false,
}: PromptBarProps) {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const currentMeterKey = `${value.numerator}/${value.denominator} [${value.grouping.join(",")}]`;

  return (
    <section className="rounded-xl border border-[#262b36] bg-[#14171d] p-4 shadow-lg">
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-2 md:flex-row">
          <input
            type="text"
            value={value.prompt}
            onChange={(e) => onChange({ ...value, prompt: e.target.value })}
            placeholder="Describe mood, genre, or game scene (e.g. mysterious forest ruin, math-folk, melancholic)..."
            className="flex-1 rounded-lg border border-[#2c3240] bg-[#0d0f12] px-3.5 py-2.5 text-sm text-zinc-100 placeholder:text-zinc-500 focus:border-amber-500/70 focus:outline-none"
          />
          <button
            type="button"
            onClick={onPlan}
            disabled={isPlanning || !value.prompt.trim()}
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-amber-500 px-5 py-2.5 text-sm font-semibold text-zinc-950 transition hover:bg-amber-400 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isPlanning ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
            {isPlanning ? "Planning..." : "Plan Blueprint"}
          </button>
          {onUploadMidi && (
            <>
              <input
                ref={fileInputRef}
                type="file"
                accept=".mid,.midi"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) {
                    onUploadMidi(file);
                    e.target.value = "";
                  }
                }}
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={isAccompanying}
                title="Upload a melody .mid to generate locked-melody accompaniment"
                className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-[#2c3240] bg-[#1a1f29] px-3.5 py-2.5 text-xs font-semibold text-zinc-200 transition hover:border-cyan-400/50 hover:text-cyan-200 disabled:opacity-50"
              >
                {isAccompanying ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Upload className="h-3.5 w-3.5" />
                )}
                {isAccompanying ? "Accompanying..." : "Accompany .mid"}
              </button>
            </>
          )}
        </div>

        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-6">
          <label className="flex flex-col gap-1 text-xs text-zinc-400">
            <span>Key &amp; Mode</span>
            <div className="flex gap-1">
              <select
                value={value.key_root}
                onChange={(e) => onChange({ ...value, key_root: e.target.value as KeyRoot })}
                className="w-16 rounded-md border border-[#2c3240] bg-[#0d0f12] px-2 py-1.5 font-mono text-xs text-zinc-100"
              >
                {KEY_ROOTS.map((k) => (
                  <option key={k} value={k}>{k}</option>
                ))}
              </select>
              <select
                value={value.mode}
                onChange={(e) => onChange({ ...value, mode: e.target.value as ModeName })}
                className="flex-1 rounded-md border border-[#2c3240] bg-[#0d0f12] px-2 py-1.5 text-xs text-zinc-100"
              >
                {MODES.map((m) => (
                  <option key={m.value} value={m.value}>{m.label}</option>
                ))}
              </select>
            </div>
          </label>

          <label className="flex flex-col gap-1 text-xs text-zinc-400">
            <span>Time Sig &amp; Grouping</span>
            <select
              value={currentMeterKey}
              onChange={(e) => {
                const preset = METER_PRESETS.find((p) => p.label === e.target.value);
                if (preset) {
                  onChange({
                    ...value,
                    numerator: preset.numerator,
                    denominator: preset.denominator,
                    grouping: preset.grouping,
                  });
                }
              }}
              className="rounded-md border border-[#2c3240] bg-[#0d0f12] px-2.5 py-1.5 font-mono text-xs text-zinc-100"
            >
              {METER_PRESETS.map((p) => (
                <option key={p.label} value={p.label}>{p.label}</option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-xs text-zinc-400">
            <span>Tempo ({value.tempo_bpm} BPM)</span>
            <input
              type="range"
              min={60}
              max={180}
              step={1}
              value={value.tempo_bpm}
              onChange={(e) => onChange({ ...value, tempo_bpm: Number(e.target.value) })}
              className="mt-1.5 accent-amber-500"
            />
          </label>

          <label className="flex flex-col gap-1 text-xs text-zinc-400">
            <span>Bars</span>
            <div className="flex gap-1">
              {[4, 8, 16].map((n) => (
                <button
                  key={n}
                  type="button"
                  onClick={() => onChange({ ...value, num_bars: n })}
                  className={`flex-1 rounded-md border py-1.5 font-mono text-xs transition ${
                    value.num_bars === n
                      ? "border-amber-500/80 bg-amber-500/15 text-amber-300"
                      : "border-[#2c3240] bg-[#0d0f12] text-zinc-400 hover:text-zinc-200"
                  }`}
                >
                  {n}
                </button>
              ))}
            </div>
          </label>

          <label className="flex flex-col gap-1 text-xs text-zinc-400">
            <span>Harmonic Spice ({Math.round(value.harmonic_spice * 100)}%)</span>
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={value.harmonic_spice}
              onChange={(e) => onChange({ ...value, harmonic_spice: Number(e.target.value) })}
              className="mt-1.5 accent-emerald-400"
            />
          </label>

          <label className="flex flex-col justify-between gap-1 text-xs text-zinc-400">
            <span>Loop Cadence</span>
            <button
              type="button"
              onClick={() => onChange({ ...value, seamless_loop: !value.seamless_loop })}
              className={`rounded-md border px-3 py-1.5 text-xs font-medium transition ${
                value.seamless_loop
                  ? "border-emerald-500/60 bg-emerald-500/15 text-emerald-300"
                  : "border-[#2c3240] bg-[#0d0f12] text-zinc-400"
              }`}
            >
              {value.seamless_loop ? "Seamless Loop: ON" : "Seamless Loop: OFF"}
            </button>
          </label>
        </div>
      </div>
    </section>
  );
}
