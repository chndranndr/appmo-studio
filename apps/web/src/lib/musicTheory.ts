import type { CandidateResult, KeyRoot, ModeName, TimeSignatureSpec } from "./types";
const intervals = {
  ionian: [0, 2, 4, 5, 7, 9, 11],
  aeolian: [0, 2, 3, 5, 7, 8, 10],
  harmonic_minor: [0, 2, 3, 5, 7, 8, 11],
  mixolydian: [0, 2, 4, 5, 7, 9, 10],
  major_pentatonic: [0, 2, 4, 7, 9],
  minor_pentatonic: [0, 3, 5, 7, 10],
  blues: [0, 3, 5, 6, 7, 10],
  dorian: [0, 2, 3, 5, 7, 9, 10],
  lydian: [0, 2, 4, 6, 7, 9, 11],
  phrygian: [0, 1, 3, 5, 7, 8, 10],
  phrygian_dominant: [0, 1, 4, 5, 7, 8, 10],
  lydian_dominant: [0, 2, 4, 6, 7, 9, 10],
  locrian: [0, 1, 3, 5, 6, 8, 10],
  melodic_minor: [0, 2, 3, 5, 7, 9, 11],
  whole_tone: [0, 2, 4, 6, 8, 10],
  diminished: [0, 2, 3, 5, 6, 8, 9, 11],
  altered: [0, 1, 3, 4, 6, 8, 10],
};

export const categories = [
  ["mainstream", "Mainstream"],
  ["hip_jazzy", "Hip & Jazzy"],
  ["weird", "Weird"],
] as const;
export const BRIGHTNESS_ORDER: ModeName[] = [
  "locrian",
  "phrygian",
  "aeolian",
  "dorian",
  "mixolydian",
  "ionian",
  "lydian",
];
export const SCALE_CATALOG = (Object.keys(intervals) as ModeName[]).map((id, i) => {
  const label = id
    .split("_")
    .map((s) => s[0].toUpperCase() + s.slice(1))
    .join(" ");
  return {
    id,
    label,
    shortLabel: label.replace("Pentatonic", "Pent.").replace("Dominant", "Dom."),
    category: categories[i < 7 ? 0 : i < 12 ? 1 : 2][0],
    intervals: intervals[id],
    brightnessRank: BRIGHTNESS_ORDER.indexOf(id),
  };
});
export const INTERVAL_COLOR = Array.from({ length: 12 }, (_, i) =>
  [0, 5, 7].includes(i) ? "#a855f7" : [2, 4, 6, 9, 11].includes(i) ? "#22c55e" : "#3b82f6",
);
const keys: KeyRoot[] = ["C", "G", "D", "A", "E", "B", "F#", "Db", "Ab", "Eb", "Bb", "F"];
const minors: KeyRoot[] = ["A", "E", "B", "F#", "C#", "G#", "D#", "Bb", "F", "C", "G", "D"];
export const CIRCLE_OF_FIFTHS = keys.map((major, i) => ({
  major,
  relativeMinor: minors[i],
  pc: (i * 7) % 12,
  angle: i * 30,
}));
export function pitchClass(key: KeyRoot) {
  return (
    ("C D EF G A B".indexOf(key[0]) + (key[1] === "#" ? 1 : key[1] === "b" ? -1 : 0) + 12) % 12
  );
}
export function getDiatonicWedge(key: KeyRoot, mode: ModeName) {
  return intervals[mode].map((iv) => (pitchClass(key) + iv) % 12);
}
export function getActivePitchClassesAtTick(
  candidate: CandidateResult,
  tick: number,
  muted: Set<string>,
) {
  const active = new Set<number>();
  for (const track of candidate.tracks) {
    if (track.is_drum || muted.has(track.track_id)) continue;
    for (const n of track.notes) {
      if (n.start_tick > tick) break;
      if (n.start_tick + n.duration_tick > tick) active.add(n.pitch % 12);
    }
  }
  return [...active];
}
export function point(deg: number, r: number) {
  const a = (deg * Math.PI) / 180;
  return [120 + r * Math.sin(a), 120 - r * Math.cos(a)];
}
export const METER_PRESETS: {
  label: string;
  numerator: number;
  denominator: TimeSignatureSpec["denominator"];
  grouping: number[];
}[] = [
  { label: "7/8 [2,2,3]", numerator: 7, denominator: 8, grouping: [2, 2, 3] },
  { label: "7/8 [3,2,2]", numerator: 7, denominator: 8, grouping: [3, 2, 2] },
  { label: "5/4 [3,2]", numerator: 5, denominator: 4, grouping: [3, 2] },
  { label: "5/4 [2,3]", numerator: 5, denominator: 4, grouping: [2, 3] },
  { label: "4/4 [4]", numerator: 4, denominator: 4, grouping: [4] },
  { label: "6/8 [3,3]", numerator: 6, denominator: 8, grouping: [3, 3] },
  { label: "3/4 [3]", numerator: 3, denominator: 4, grouping: [3] },
  { label: "9/8 [2,2,2,3]", numerator: 9, denominator: 8, grouping: [2, 2, 2, 3] },
];
