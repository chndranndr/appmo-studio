"""Generate a 100% original, CC0-1.0 commercial seed MIDI corpus for APPMO Studio.

Creates diverse multi-track loops across odd meters (7/8, 5/4, 6/8, 3/4, 4/4) and
modal scales (Dorian, Lydian, Phrygian, Mixolydian, Harmonic Minor, Aeolian) inside
`ml/data/commercial/raw/` along with a provenance manifest (`seed_manifest.json`).

Usage:
  uv run --project services/api python ml/scripts/generate_commercial_seed.py --count 12
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
API_DIR = REPO_ROOT / "services" / "api"
if str(API_DIR) not in sys.path:
    sys.path.insert(0, str(API_DIR))

from app.engine.router import EngineRouter
from app.planner.llm_planner import PlanRequest, _build_theory_fallback_blueprint

SEED_RECIPES: list[dict] = [
    {"prompt": "mysterious forest ruin math-folk", "key_root": "D", "mode": "dorian", "numerator": 7, "denominator": 8, "grouping": [2, 2, 3], "tempo_bpm": 108, "num_bars": 8},
    {"prompt": "floating sky citadel dreamy indie", "key_root": "F", "mode": "lydian", "numerator": 5, "denominator": 4, "grouping": [3, 2], "tempo_bpm": 102, "num_bars": 8},
    {"prompt": "desert temple stealth ambient", "key_root": "E", "mode": "phrygian", "numerator": 7, "denominator": 8, "grouping": [3, 2, 2], "tempo_bpm": 116, "num_bars": 8},
    {"prompt": "clockwork workshop upbeat puzzle", "key_root": "G", "mode": "mixolydian", "numerator": 5, "denominator": 4, "grouping": [2, 3], "tempo_bpm": 124, "num_bars": 8},
    {"prompt": "gothic cathedral boss prelude", "key_root": "A", "mode": "harmonic_minor", "numerator": 6, "denominator": 8, "grouping": [3, 3], "tempo_bpm": 132, "num_bars": 8},
    {"prompt": "rainy pixel town melancholic", "key_root": "C", "mode": "aeolian", "numerator": 4, "denominator": 4, "grouping": [4], "tempo_bpm": 92, "num_bars": 8},
    {"prompt": "moonlit waltz music box", "key_root": "Bb", "mode": "dorian", "numerator": 3, "denominator": 4, "grouping": [3], "tempo_bpm": 110, "num_bars": 8},
    {"prompt": "cyberpunk alley synth groove", "key_root": "F#", "mode": "phrygian", "numerator": 4, "denominator": 4, "grouping": [4], "tempo_bpm": 118, "num_bars": 8},
    {"prompt": "celestial observatory arpeggio", "key_root": "Eb", "mode": "lydian", "numerator": 7, "denominator": 8, "grouping": [2, 2, 3], "tempo_bpm": 104, "num_bars": 8},
    {"prompt": "autumn village tavern acoustic", "key_root": "A", "mode": "mixolydian", "numerator": 6, "denominator": 8, "grouping": [3, 3], "tempo_bpm": 128, "num_bars": 8},
    {"prompt": "subterranean crystal cavern", "key_root": "Db", "mode": "dorian", "numerator": 5, "denominator": 4, "grouping": [3, 2], "tempo_bpm": 96, "num_bars": 8},
    {"prompt": "alchemist laboratory nocturnal", "key_root": "G", "mode": "harmonic_minor", "numerator": 4, "denominator": 4, "grouping": [4], "tempo_bpm": 114, "num_bars": 8},
]


def generate_seed_corpus(output_dir: Path, count: int = 12) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    router = EngineRouter()
    entries: list[dict] = []

    for idx in range(count):
        recipe = SEED_RECIPES[idx % len(SEED_RECIPES)]
        req = PlanRequest(
            prompt=recipe["prompt"],
            key_root=recipe["key_root"],
            mode=recipe["mode"],
            numerator=recipe["numerator"],
            denominator=recipe["denominator"],
            grouping=recipe["grouping"],
            tempo_bpm=recipe["tempo_bpm"],
            num_bars=recipe["num_bars"],
            harmonic_spice=0.75,
            seamless_loop=True,
            swing=0.06,
        )
        seed = 90001 + idx * 733
        bp = _build_theory_fallback_blueprint(req, seed=seed)
        ranked = router.generate_ranked(bp, 1, "hybrid")
        top = ranked[0]

        fname = f"seed_{idx + 1:03d}_{recipe['key_root'].replace('#', 's')}_{recipe['mode']}_{recipe['numerator']}_{recipe['denominator']}.mid"
        midi_path = output_dir / fname
        top.score.dump_midi(str(midi_path))

        entries.append(
            {
                "id": f"seed_{idx + 1:03d}",
                "filename": fname,
                "split": "commercial",
                "license": "CC0-1.0",
                "origin": "APPMO Studio Synthetic Theory Seed",
                "key_root": recipe["key_root"],
                "mode": recipe["mode"],
                "time_signature": f"{recipe['numerator']}/{recipe['denominator']}",
                "grouping": recipe["grouping"],
                "tempo_bpm": recipe["tempo_bpm"],
                "scores": top.scores.model_dump(),
            }
        )

    manifest_path = output_dir / "seed_manifest.json"
    manifest_path.write_text(json.dumps({"split": "commercial", "items": entries}, indent=2), encoding="utf-8")
    return {"generated": len(entries), "output_dir": str(output_dir), "manifest": str(manifest_path)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate CC0-1.0 commercial seed MIDI loops.")
    parser.add_argument("--output-dir", type=Path, default=Path("ml/data/commercial/raw"))
    parser.add_argument("--count", type=int, default=12)
    args = parser.parse_args()
    summary = generate_seed_corpus(args.output_dir, count=args.count)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
