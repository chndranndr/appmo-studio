import { useState } from "react";
import { BRIGHTNESS_ORDER, categories, INTERVAL_COLOR, SCALE_CATALOG } from "../../lib/musicTheory";
import type { LabProps } from "./HarmonicRhythmLab";
export function ScaleModeMatrix({ plan, change }: LabProps) {
  const [drag, setDrag] = useState<number | null>(null);
  const rank = BRIGHTNESS_ORDER.indexOf(plan.mode);
  return (
    <>
      <div className="grid grid-cols-3 gap-1">
        {categories.map(([category, title]) => (
          <div key={category}>
            <h4 className="mb-2 text-center text-xs text-zinc-400">{title}</h4>
            {SCALE_CATALOG.filter((s) => s.category === category).map((s) => (
              <button
                key={s.id}
                aria-label={s.label}
                title={s.label}
                aria-pressed={plan.mode === s.id}
                className="mb-1 flex w-full items-center gap-1 text-left"
                onClick={() => change({ mode: s.id })}
              >
                <svg width="21" height="21" viewBox="0 0 24 24" className="shrink-0">
                  {INTERVAL_COLOR.map((color, i) => (
                    <circle
                      key={i}
                      cx="12"
                      cy="12"
                      r="9"
                      pathLength="120"
                      strokeDasharray="8 112"
                      transform={`rotate(${i * 30 - 102} 12 12)`}
                      fill="none"
                      strokeWidth="3.5"
                      stroke={s.intervals.includes(i) ? color : "#363b45"}
                    />
                  ))}
                </svg>
                {s.shortLabel}
              </button>
            ))}
          </div>
        ))}
      </div>
      <label className="mt-3 flex items-center gap-3">
        Dark
        <input
          className="min-w-0 flex-1 accent-amber-400"
          type="range"
          aria-label="Dark to bright"
          min={0}
          max={6}
          value={drag ?? (rank < 0 ? 3 : rank)}
          onPointerDown={(e) => {
            e.currentTarget.setPointerCapture(e.pointerId);
            setDrag(+e.currentTarget.value);
          }}
          onPointerCancel={() => setDrag(null)}
          onPointerUp={(e) => {
            setDrag(null);
            change({ mode: BRIGHTNESS_ORDER[+e.currentTarget.value] });
          }}
          onChange={(e) =>
            drag === null
              ? change({ mode: BRIGHTNESS_ORDER[+e.target.value] })
              : setDrag(+e.target.value)
          }
        />
        Bright
      </label>
    </>
  );
}
