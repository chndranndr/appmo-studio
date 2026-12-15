"""Stage 5: MidiTok REMI+ Tokenization & Pitch/Velocity Augmentation.

Converts sliced loops into REMI+ token sequences (use_time_signatures=True,
use_chords=True, use_programs=True), applies ±5 semitone transposition
(preserving drums) + velocity jitter, caps to 2048 tokens for RTX 4060 training,
and writes structured caption <-> token_ids JSONL shards.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from miditok import REMI, TokenizerConfig
from symusic import Score

PC_NAMES = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
PC_INDEX = {n: i for i, n in enumerate(PC_NAMES)}


def transpose_score(score: Score, semitones: int, vel_jitter: int, rng: random.Random) -> Score:
    out = score.copy()
    for tr in out.tracks:
        for n in tr.notes:
            if not tr.is_drum and semitones != 0:
                n.pitch = max(0, min(127, int(n.pitch) + semitones))
            if vel_jitter > 0:
                n.velocity = max(1, min(127, int(n.velocity) + rng.randint(-vel_jitter, vel_jitter)))
    return out


def build_caption(row: dict, transposed_root: str) -> str:
    th = row["theory"]
    return (
        f"Key: {transposed_root} {th['mode']} | "
        f"Meter: {th['time_signature']} | "
        f"Tempo: {row['tempo_bpm']} BPM | "
        f"Bars: {row['num_bars']} | "
        f"OddMeter: {th['is_odd_meter']} | "
        f"Novelty: {th['harmonic_novelty']}"
    )


def run_stage(
    stage04_manifest: Path,
    output_dir: Path,
    split: str,
    shifts: tuple[int, ...] = (0, -2, 2),
    max_tokens: int = 2048,
    seed: int = 42,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_jsonl = output_dir / f"train_remi_plus_{split}.jsonl"
    tok_cfg_path = output_dir / "tokenizer_remi_plus.json"

    tokenizer = REMI(
        TokenizerConfig(
            use_programs=True,
            one_token_stream_for_programs=True,
            use_time_signatures=True,
            use_chords=True,
            num_velocities=16,
        )
    )
    tokenizer.save(tok_cfg_path)

    rng = random.Random(seed)
    examples_written = 0
    skipped_too_long = 0

    with stage04_manifest.open("r", encoding="utf-8") as inp, out_jsonl.open(
        "w", encoding="utf-8"
    ) as out:
        for line in inp:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("license_split") != split:
                raise ValueError(f"Split mismatch in stage 5: {row.get('license_split')}.")
            base_score = Score(row["loop_path"])
            base_root_idx = PC_INDEX.get(row["theory"]["key_root"], 0)

            for shift in shifts:
                aug_score = transpose_score(base_score, semitones=shift, vel_jitter=3, rng=rng)
                tokens = tokenizer(aug_score)
                ids = list(tokens.ids)
                if len(ids) > max_tokens:
                    skipped_too_long += 1
                    continue
                new_root = PC_NAMES[(base_root_idx + shift) % 12]
                record = {
                    "license_split": split,
                    "caption": build_caption(row, new_root),
                    "transpose_semitones": shift,
                    "num_tokens": len(ids),
                    "token_ids": ids,
                    "meta": {
                        "num_bars": row["num_bars"],
                        "time_signature": row["theory"]["time_signature"],
                        "mode": row["theory"]["mode"],
                        "harmonic_novelty": row["theory"]["harmonic_novelty"],
                    },
                }
                out.write(json.dumps(record) + "\n")
                examples_written += 1

    return {
        "stage": "05_tokenize_remi",
        "license_split": split,
        "examples_written": examples_written,
        "skipped_too_long": skipped_too_long,
        "dataset_jsonl": str(out_jsonl),
        "tokenizer_config": str(tok_cfg_path),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 5: Tokenize loops to MidiTok REMI+.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["rd", "commercial"], required=True)
    parser.add_argument("--max-tokens", type=int, default=2048)
    args = parser.parse_args()
    print(
        json.dumps(
            run_stage(args.manifest, args.output_dir, args.split, max_tokens=args.max_tokens),
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
