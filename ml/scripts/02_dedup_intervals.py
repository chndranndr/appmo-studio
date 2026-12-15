"""Stage 2: Transposition-Invariant Interval Deduplication.

Hashes relative pitch-interval n-grams from melodic/harmonic tracks to remove
exact and transposed duplicates and prevent verbatim memorization.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from symusic import Score


def compute_interval_signature(midi_path: Path, ngram_size: int = 8) -> str:
    """Compute a transposition-invariant hash from relative pitch intervals."""
    score = Score(str(midi_path))
    pitched_notes: list[tuple[int, int]] = []
    for tr in score.tracks:
        if tr.is_drum:
            continue
        for n in tr.notes:
            pitched_notes.append((int(n.time), int(n.pitch)))

    pitched_notes.sort(key=lambda x: (x[0], x[1]))
    if len(pitched_notes) < 2:
        return hashlib.sha256(midi_path.read_bytes()).hexdigest()

    # Collapse simultaneous chord strikes into highest voice for melodic contour + intervals
    contour: list[int] = []
    last_t = -1
    for t, p in pitched_notes:
        if t == last_t:
            contour[-1] = max(contour[-1], p)
        else:
            contour.append(p)
            last_t = t

    intervals = [contour[i + 1] - contour[i] for i in range(len(contour) - 1)]
    if len(intervals) < ngram_size:
        payload = ",".join(map(str, intervals)).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    ngrams = sorted(
        {
            tuple(intervals[i : i + ngram_size])
            for i in range(len(intervals) - ngram_size + 1)
        }
    )
    payload = ";".join(",".join(map(str, ng)) for ng in ngrams).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def run_stage(stage01_manifest: Path, output_dir: Path, split: str) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    out_manifest = output_dir / "stage02_dedup.jsonl"
    seen_hashes: set[str] = set()
    total = 0
    kept = 0
    duplicates = 0

    with stage01_manifest.open("r", encoding="utf-8") as inp, out_manifest.open(
        "w", encoding="utf-8"
    ) as out:
        for line in inp:
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("license_split") != split:
                raise ValueError(f"Split mismatch: expected {split}, found {row.get('license_split')}.")
            total += 1
            sig = compute_interval_signature(Path(row["cleaned_path"]))
            if sig in seen_hashes:
                duplicates += 1
                continue
            seen_hashes.add(sig)
            row["interval_hash"] = sig
            out.write(json.dumps(row) + "\n")
            kept += 1

    return {
        "stage": "02_dedup_intervals",
        "total": total,
        "kept": kept,
        "duplicates_removed": duplicates,
        "manifest": str(out_manifest),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Stage 2: Interval-based MIDI deduplication.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["rd", "commercial"], required=True)
    args = parser.parse_args()
    print(json.dumps(run_stage(args.manifest, args.output_dir, args.split), indent=2))


if __name__ == "__main__":
    main()
