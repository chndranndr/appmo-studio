"""Stage 1: MIDI Sanitization & Role Normalization (symusic).

Filters corrupt files, extreme durations/tempos, and normalizes GM programs
into 5 core roles: pad_chords, lead, bass, keys, drums.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from symusic import Score, Track

ROLE_PROGRAM_CANONICAL: dict[str, int] = {
    "keys": 0,
    "bass": 33,
    "pad_chords": 88,
    "lead": 4,
    "drums": 0,
}


def map_program_to_role(program: int, is_drum: bool) -> str:
    if is_drum:
        return "drums"
    if 32 <= program <= 39:
        return "bass"
    if 0 <= program <= 23:
        return "keys"
    if 40 <= program <= 55 or 88 <= program <= 95:
        return "pad_chords"
    return "lead"


def clean_midi_file(src: Path, dst: Path) -> dict | None:
    try:
        score = Score(str(src))
    except Exception:  # noqa: BLE001
        return None

    if not score.tracks or sum(len(t.notes) for t in score.tracks) < 8:
        return None

    # Tempo sanity check
    tempos = [float(t.qpm) for t in score.tempos] if score.tempos else [120.0]
    if any(q < 40.0 or q > 240.0 for q in tempos):
        return None
    if len(tempos) > 1 and (max(tempos) - min(tempos)) / max(1.0, min(tempos)) > 0.08:
        return None

    # Duration sanity check (approximate seconds using primary tempo)
    ppq = score.ticks_per_quarter or 480
    end_tick = max((int(n.time + n.duration) for t in score.tracks for n in t.notes), default=0)
    duration_sec = (end_tick / ppq) * (60.0 / tempos[0])
    if duration_sec < 2.0 or duration_sec > 600.0:
        return None

    # Merge tracks into 5 canonical roles
    role_tracks: dict[str, Track] = {}
    for tr in score.tracks:
        if not tr.notes:
            continue
        role = map_program_to_role(int(tr.program), bool(tr.is_drum))
        if role not in role_tracks:
            role_tracks[role] = Track(
                name=role,
                program=ROLE_PROGRAM_CANONICAL[role],
                is_drum=(role == "drums"),
            )
        target = role_tracks[role]
        for n in tr.notes:
            if int(n.duration) > 0 and 0 <= int(n.pitch) <= 127:
                target.notes.append(n.copy())

    clean_score = Score(ppq)
    for t in score.tempos:
        clean_score.tempos.append(t.copy())
    for ts in score.time_signatures:
        clean_score.time_signatures.append(ts.copy())
    for tr in role_tracks.values():
        tr.notes.sort(key=lambda x: (x.time, x.pitch))
        clean_score.tracks.append(tr)

    dst.parent.mkdir(parents=True, exist_ok=True)
    clean_score.dump_midi(str(dst))
    return {
        "source": str(src),
        "cleaned_path": str(dst),
        "roles": sorted(role_tracks.keys()),
        "tempo_bpm": round(tempos[0], 2),
        "duration_sec": round(duration_sec, 2),
        "total_notes": sum(len(t.notes) for t in clean_score.tracks),
    }


def run_stage(input_dir: Path, output_dir: Path, split: str) -> dict:
    if split == "commercial" and "rd" in [p.lower() for p in input_dir.parts]:
        raise ValueError("License violation: refusing to read R&D directory in commercial split.")

    midi_files = sorted(list(input_dir.rglob("*.mid")) + list(input_dir.rglob("*.midi")))
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "stage01_clean.jsonl"

    kept = 0
    with manifest_path.open("w", encoding="utf-8") as mf:
        for idx, src in enumerate(midi_files):
            dst = output_dir / "midi" / f"{split}_{idx:06d}_{src.stem}.mid"
            meta = clean_midi_file(src, dst)
            if meta is not None:
                meta["license_split"] = split
                mf.write(json.dumps(meta) + "\n")
                kept += 1

    return {"stage": "01_clean_midi", "input_count": len(midi_files), "kept": kept, "manifest": str(manifest_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 1: Sanitize & normalize MIDI files.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["rd", "commercial"], required=True)
    args = parser.parse_args()
    summary = run_stage(args.input_dir, args.output_dir, args.split)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
