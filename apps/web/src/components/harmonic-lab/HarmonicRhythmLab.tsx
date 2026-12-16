import { useState } from "react";
import type { CandidateResult, PlanRequest, TransformMode } from "../../lib/types";
import { CircleOfFifths } from "./CircleOfFifths";
import { ScaleModeMatrix } from "./ScaleModeMatrix";
import { RhythmMeterWheel } from "./RhythmMeterWheel";
import "./lab.css";

export interface LabProps {
  plan: PlanRequest;
  candidate: CandidateResult | null;
  tick: number | null;
  muted: Set<string>;
  change: (patch: Partial<PlanRequest>, mode?: TransformMode) => void;
}
export function HarmonicRhythmLab(props: LabProps & { busy: boolean }) {
  const [polish, setPolish] = useState(false);
  const [groove, setGroove] = useState(false);
  const { plan, candidate, busy, change } = props;
  const harmonic = {
    ...props,
    change: (patch: Partial<PlanRequest>) => change(patch, polish ? "ai_polish" : "instant"),
  };
  return (
    <details open className="lab rounded-xl border border-[#292f39] bg-[#14171d]">
      <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">
        Harmonic &amp; Rhythm Lab
        <span className="float-right font-mono text-xs font-normal text-amber-300">
          {plan.key_root} {plan.mode.replaceAll("_", " ")} · {plan.numerator}/{plan.denominator}
        </span>
      </summary>
      <fieldset
        disabled={busy}
        inert={busy}
        className="grid min-w-0 border-t border-[#292f39] lg:grid-cols-12"
      >
        <section className="lg:col-span-5">
          <h3>Circle of fifths</h3>
          <CircleOfFifths {...harmonic} />
          {candidate && (
            <div className="flex justify-center gap-1">
              <button aria-pressed={!polish} onClick={() => setPolish(false)}>
                Instant Transpose
              </button>
              <button aria-pressed={polish} onClick={() => setPolish(true)}>
                AI Polish
              </button>
            </div>
          )}
        </section>
        <section className="lg:col-span-4">
          <h3>Scale &amp; mode</h3>
          <ScaleModeMatrix {...harmonic} />
        </section>
        <section className="lg:col-span-3">
          <h3>Rhythm &amp; meter</h3>
          <RhythmMeterWheel
            {...props}
            change={(p) => change(p, groove ? "ai_regroove" : "instant")}
          />
          {candidate && (
            <div className="mt-3 flex justify-center gap-1">
              <button aria-pressed={!groove} onClick={() => setGroove(false)}>
                Quick Reflow
              </button>
              <button aria-pressed={groove} onClick={() => setGroove(true)}>
                AI Re-Groove
              </button>
            </div>
          )}
        </section>
      </fieldset>
    </details>
  );
}
