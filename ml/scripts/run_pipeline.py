"""End-to-End Orchestrator for the 5-Stage APPMO MIDI Data Curation Pipeline.

Usage:
  uv run --project services/api python ml/scripts/run_pipeline.py \
      --input-dir ml/data/commercial/raw --output-dir ml/data/commercial/curated --split commercial
"""

from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path


def _load_stage(script_name: str):
    path = Path(__file__).parent / script_name
    spec = importlib.util.spec_from_file_location(script_name.replace(".py", ""), path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load stage script: {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_all_stages(input_dir: Path, output_dir: Path, split: str) -> dict:
    s1 = _load_stage("01_clean_midi.py")
    s2 = _load_stage("02_dedup_intervals.py")
    s3 = _load_stage("03_extract_theory.py")
    s4 = _load_stage("04_slice_loops.py")
    s5 = _load_stage("05_tokenize_remi.py")

    r1 = s1.run_stage(input_dir, output_dir / "stage01", split)
    r2 = s2.run_stage(Path(r1["manifest"]), output_dir / "stage02", split)
    r3 = s3.run_stage(Path(r2["manifest"]), output_dir / "stage03", split)
    r4 = s4.run_stage(Path(r3["manifest"]), output_dir / "stage04", split)
    r5 = s5.run_stage(Path(r4["manifest"]), output_dir / "stage05", split)

    return {"split": split, "stages": [r1, r2, r3, r4, r5]}


def main() -> None:
    parser = argparse.ArgumentParser(description="Run all 5 MIDI curation stages.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--split", choices=["rd", "commercial"], required=True)
    args = parser.parse_args()
    summary = run_all_stages(args.input_dir, args.output_dir, args.split)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
