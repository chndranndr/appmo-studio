"""Stage 3: Fast Music Theory Auto-Labeling & Anti-Cliché Scoring (symusic).

Extracts key, mode (across all 7 PRD modes), time signature, odd-meter tag,
and harmonic novelty score without music21 runtime overhead.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from symusic import Score

PC_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
MODE_TEMPLATES: dict[str, tuple[int, ...]] = {
    "ionian": (0, 2, 4, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "aeolian": (0, 2, 3, 5, 7, 8, 10),
    "harmonic_minor": (0, 2, 3, 5, 7, 8, 11),
}


def analyze_midi_theory(midi_path: Path) -> dict:
    score = Score(str(midi_path))
    pc_weights = [0.0] * 12
    bass_weights = [0.0] * 12

    for tr in score.tracks:
        if tr.is_drum:
            continue
        is_bass = tr.name == "bass" or (32 <= int(tr.program) <= 39)
        for n in tr.notes:
            pc = int(n.pitch) % 12
            w = max(1.0, float(n.duration)) * (float(n.velocity) / 100.0)
            pc_weights[pc] += w
            if is_bass:
                bass_weights[pc] += w

    total_w = sum(pc_weights) or 1.0
    best_root = 0
    best_mode = "dorian"
    best_score = -1.0

    for root in range(12):
        for mode, ivs in MODE_TEMPLATES.items():
            in_scale = sum(pc_weights[(root + iv) % 12] for iv in ivs) / total_w
            tonic_bonus = 0.08 * (bass_weights[root] / (sum(bass_weights) or 1.0))
            val = in_scale + tonic_bonus
            if val > best_score:
                best_score = val
                best_root = root
                best_mode = mode

    ts_num = int(score.time_signatures[0].numerator) if score.time_signatures else 4
    ts_den = int(score.time_signatures[0].denominator) if score.time_signatures else 4
    is_odd_meter = (ts_num, ts_den) not in {(4, 4), (3, 4), (2, 4)}

    active_pcs = sum(1 for w in pc_weights if w / total_w >= 0.025)
    mode_bonus = 0.18 if best_mode != "ionian" else 0.0
    odd_bonus = 0.20 if is_odd_meter else 0.0
    novelty = min(1.0, round(0.35 + 0.045 * active_pcs + mode_bonus + odd_bonus, 4))

    return {
        "key_root": PC_NAMES[best_root],
        "mode": best_mode,
        "time_signature": f"{ts_num}/{ts_den}",
        "ts_numerator": ts_num,
        "ts_denominator": ts_den,
        "is_odd_meter": is_odd_meter,
        "active_pitch_classes": active_pcs,
        "harmonic_novelty": novelty,
    }


def run_stage(stage02_manifest: Path, output_dir: Path, split: str) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_manifest = output_dir / "stage03_theory.jsonl"
    processed = 0

    with stage02_manifest.open("r", encoding="utf-8") as inp, out_manifest.open(
        "w", encoding="utf-8"
    ) as out:
        for line in inp:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("license_split") != split:
                raise ValueError(f"Split mismatch in stage 3: {row.get('license_split')}.")
            theory = analyze_midi_theory(Path(row["cleaned_path"]))
            row["theory"] = theory
            out.write(json.dumps(row) + "\n")
            processed += 1

    return {"stage": "03_extract_theory", "processed": processed, "manifest": str(out_manifest)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 3: Extract music theory & novelty scores.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["rd", "commercial"], required=True)
    args = parser.parse_args()
    print(json.dumps(run_stage(args.manifest, args.output_dir, args.split), indent=2))


if __name__ == "__main__":
    main()
