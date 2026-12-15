"""Stage 4: Seamless Loop Slicing (4, 8, and 16-bar segments).

Slices MIDI tracks along exact bar boundaries (supporting odd meters like 5/4 and 7/8)
and trims boundary note bleed so loops connect cleanly.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from symusic import Note, Score, Tempo, TimeSignature, Track


def slice_midi_loops(
    midi_path: Path,
    out_dir: Path,
    bar_lengths: tuple[int, ...] = (4, 8, 16),
    prefix: str = "loop",
) -> list[dict]:
    score = Score(str(midi_path))
    ppq = score.ticks_per_quarter or 480
    ts_num = int(score.time_signatures[0].numerator) if score.time_signatures else 4
    ts_den = int(score.time_signatures[0].denominator) if score.time_signatures else 4
    tempo = float(score.tempos[0].qpm) if score.tempos else 120.0

    ticks_per_bar = ts_num * ((ppq * 4) // ts_den)
    max_tick = max((int(n.time + n.duration) for t in score.tracks for n in t.notes), default=0)
    total_bars = max(1, (max_tick + ticks_per_bar - 1) // ticks_per_bar)

    out_dir.mkdir(parents=True, exist_ok=True)
    slices: list[dict] = []

    for window_bars in bar_lengths:
        if total_bars < window_bars:
            continue
        window_ticks = window_bars * ticks_per_bar
        for start_bar in range(0, total_bars - window_bars + 1, window_bars):
            start_tick = start_bar * ticks_per_bar
            end_tick = start_tick + window_ticks

            sliced = Score(ppq)
            sliced.tempos.append(Tempo(time=0, qpm=tempo))
            sliced.time_signatures.append(
                TimeSignature(time=0, numerator=ts_num, denominator=ts_den)
            )

            note_count = 0
            for tr in score.tracks:
                new_tr = Track(name=tr.name, program=tr.program, is_drum=tr.is_drum)
                for n in tr.notes:
                    nt = int(n.time)
                    if start_tick <= nt < end_tick:
                        rel_t = nt - start_tick
                        rel_dur = min(int(n.duration), window_ticks - rel_t)
                        if rel_dur > 0:
                            new_tr.notes.append(
                                Note(
                                    time=rel_t,
                                    duration=rel_dur,
                                    pitch=int(n.pitch),
                                    velocity=int(n.velocity),
                                )
                            )
                            note_count += 1
                if new_tr.notes:
                    sliced.tracks.append(new_tr)

            if note_count < 8:
                continue

            out_file = out_dir / f"{prefix}_b{window_bars}_s{start_bar}.mid"
            sliced.dump_midi(str(out_file))
            slices.append(
                {
                    "loop_path": str(out_file),
                    "num_bars": window_bars,
                    "start_bar": start_bar + 1,
                    "note_count": note_count,
                }
            )
    return slices


def run_stage(stage03_manifest: Path, output_dir: Path, split: str) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_manifest = output_dir / "stage04_loops.jsonl"
    loops_dir = output_dir / "loops"
    total_loops = 0

    with stage03_manifest.open("r", encoding="utf-8") as inp, out_manifest.open(
        "w", encoding="utf-8"
    ) as out:
        for idx, line in enumerate(inp):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("license_split") != split:
                raise ValueError(f"Split mismatch in stage 4: {row.get('license_split')}.")
            slices = slice_midi_loops(
                Path(row["cleaned_path"]),
                loops_dir,
                prefix=f"{split}_{idx:05d}",
            )
            for sl in slices:
                merged = {
                    "license_split": split,
                    "source": row["source"],
                    "tempo_bpm": row["tempo_bpm"],
                    "theory": row["theory"],
                    **sl,
                }
                out.write(json.dumps(merged) + "\n")
                total_loops += 1

    return {"stage": "04_slice_loops", "total_loops": total_loops, "manifest": str(out_manifest)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 4: Slice 4/8/16-bar seamless loops.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["rd", "commercial"], required=True)
    args = parser.parse_args()
    print(json.dumps(run_stage(args.manifest, args.output_dir, args.split), indent=2))


if __name__ == "__main__":
    main()
