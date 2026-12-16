import {
  CIRCLE_OF_FIFTHS as circle,
  getActivePitchClassesAtTick,
  getDiatonicWedge,
  point,
  pitchClass,
} from "../../lib/musicTheory";
import type { LabProps } from "./HarmonicRhythmLab";

export function CircleOfFifths({ plan, candidate, tick, muted, change }: LabProps) {
  const wedge = getDiatonicWedge(plan.key_root, plan.mode);
  const active =
    candidate && tick !== null
      ? getActivePitchClassesAtTick(candidate, tick, muted)
      : [wedge[0], wedge[2], wedge[4]];
  const nodes = circle.filter((k) => active.includes(k.pc)).map((k) => point(k.angle, 49));
  return (
    <svg viewBox="0 0 240 240" className="mx-auto w-full max-w-72" aria-label="Circle of fifths">
      {circle.map(({ major, relativeMinor, angle }) =>
        [major, relativeMinor].map((key, i) => {
          const r = i ? 73 : 103,
            pc = pitchClass(key);
          const selected =
            pc === wedge[0] &&
            Boolean(i) === (wedge.includes((pc + 3) % 12) && !wedge.includes((pc + 4) % 12));
          const choose = () => change({ key_root: key, mode: i ? "aeolian" : "ionian" });
          const [x, y] = point(angle, r);
          return (
            <g
              key={major + i}
              role="button"
              tabIndex={0}
              aria-label={key + (i ? " minor" : " major")}
              aria-pressed={selected}
              onClick={choose}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  choose();
                }
              }}
            >
              <path
                d={`M${point(angle - 14.6, r)} A${r} ${r} 0 0 1 ${point(angle + 14.6, r)}`}
                strokeWidth="28"
                stroke={
                  selected
                    ? "#fbbf24"
                    : wedge.includes(pc)
                      ? i
                        ? "#17434b"
                        : "#493821"
                      : "#242a34"
                }
                fill="none"
              />
              <text
                x={x}
                y={y}
                textAnchor="middle"
                dominantBaseline="central"
                fontSize={i ? 10 : 13}
                fontWeight={600}
                fill={selected ? "#14171d" : i ? "#a5f3fc" : "#fafafa"}
              >
                {key}
                {i ? "m" : ""}
              </text>
            </g>
          );
        }),
      )}
      <circle cx="120" cy="120" r="49" stroke="#394351" fill="none" strokeDasharray="2 4" />
      <polygon points={nodes.join(" ")} stroke="#67e8f9" fill="#22d3ee25" strokeWidth="1.5" />
      {nodes.map(([x, y]) => (
        <circle
          key={x + "," + y}
          cx={x}
          cy={y}
          r="3.5"
          fill="#67e8f9"
          className="drop-shadow-[0_0_4px_cyan]"
        />
      ))}
      <text x="120" y="126" textAnchor="middle" fill="white" fontSize="18">
        {plan.key_root}
      </text>
    </svg>
  );
}
