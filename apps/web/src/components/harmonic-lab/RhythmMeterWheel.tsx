import { METER_PRESETS, point } from "../../lib/musicTheory";
import type { LabProps } from "./HarmonicRhythmLab";
export function RhythmMeterWheel({ plan, candidate, tick, change }: LabProps) {
  const { numerator: n, denominator: d, grouping } = plan;
  const tpb = (((candidate?.ppq ?? 480) * 4) / d) * n;
  const phase = ((tick ?? 0) % tpb) / tpb;
  const dots = Array.from({ length: n }, (_, i) => point((i * 360) / n, 90));
  const [x, y] = point(phase * 360, 85);
  const variants = METER_PRESETS.filter((p) => p.numerator === n && p.denominator === d);
  const next =
    variants[
      (variants.findIndex((p) => String(p.grouping) === String(grouping)) + 1) % variants.length
    ];
  return (
    <>
      <svg viewBox="0 0 240 240" className="mx-auto w-full max-w-48">
        {grouping.map((g, i) => {
          const angle = (grouping.slice(0, i).reduce((a, b) => a + b, 0) * 360) / n - 180 / n;
          const span = (g * 360) / n - 4;
          return (
            <path
              key={i}
              d={`M${point(angle + 2, 108)} A108 108 0 ${span > 180 ? 1 : 0} 1 ${point(angle + 2 + span, 108)}`}
              fill="none"
              stroke={["#fbbf24", "#67e8f9", "#a78bfa"][i % 3]}
              strokeWidth="7"
              strokeLinecap="round"
            />
          );
        })}
        <polygon points={dots.join(" ")} fill="#19232b" stroke="#526072" strokeWidth="2" />
        <line x1="120" y1="120" x2={x} y2={y} stroke="#22d3ee" strokeWidth="3" />
        {dots.map(([x, y], i) => (
          <circle
            key={i}
            cx={x}
            cy={y}
            r={i === Math.floor(phase * n) ? 10 : 6}
            fill={i === Math.floor(phase * n) ? "#67e8f9" : "#94a3b8"}
          />
        ))}
        <circle cx="120" cy="120" r="43" fill="#10141a" />
        <text x="120" y="129" textAnchor="middle" fontSize="27" fill="white">
          {n}/{d}
        </text>
      </svg>
      <div className="flex flex-wrap justify-center gap-1">
        {METER_PRESETS.filter(
          (p, i, a) =>
            a.findIndex((q) => q.numerator === p.numerator && q.denominator === p.denominator) ===
            i,
        ).map(({ numerator, denominator, grouping }) => (
          <button
            key={numerator}
            aria-pressed={n === numerator && d === denominator}
            onClick={() => change({ numerator, denominator, grouping })}
          >
            {numerator}/{denominator}
          </button>
        ))}
      </div>
      <button
        className="mx-auto mt-2 block"
        disabled={variants.length < 2}
        onClick={() => change({ grouping: next.grouping })}
      >
        Grouping {grouping.join(" + ")} {variants.length > 1 ? "↻" : ""}
      </button>
    </>
  );
}
