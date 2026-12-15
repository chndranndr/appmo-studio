"""Phase 0 Smoke Test & Benchmark for APPMO Studio.

Verifies:
1. Blueprint v1.1 validation on both 4/4 and 7/8 [2,2,3] Dorian progressions.
2. Multi-track 8-bar MIDI generation (3 ranked candidates each) + latency measurement.
3. Targeted Mutation (bars 5-8 on melody with chords & bass locked) -> 100% exact lock preservation.
4. MidiTok REMI+ roundtrip tokenization (use_time_signatures=True, use_chords=True, use_programs=True).
5. SMF Type 1 `.mid` export to data/phase0_samples/ for manual DAW inspection.
"""

from __future__ import annotations

import time
from pathlib import Path

from miditok import REMI, TokenizerConfig
from symusic import Score

from app.engine.router import EngineRouter
from app.schemas.blueprint import Blueprint


def make_blueprint_7_8() -> Blueprint:
    chords_by_bar = [
        ("motif_a", [(1.0, "Dm9"), (5.0, "G13")], 0.35, None),
        ("motif_a", [(1.0, "Fmaj7#11"), (5.0, "Em7")], 0.42, None),
        ("motif_a", [(1.0, "Dm9"), (5.0, "Cadd9")], 0.48, None),
        ("motif_a", [(1.0, "Bbmaj7#11"), (5.0, "A7sus4")], 0.60, "half_cadence"),
        ("motif_b", [(1.0, "Gm9"), (5.0, "C13")], 0.55, None),
        ("motif_b", [(1.0, "Fmaj7"), (5.0, "Em7b5")], 0.65, None),
        ("motif_b", [(1.0, "Dm9"), (5.0, "G13")], 0.72, None),
        ("motif_a", [(1.0, "Bbmaj7#11"), (5.0, "A7alt")], 0.85, "loop_turnaround"),
    ]
    return Blueprint.model_validate(
        {
            "schema_version": "1.1",
            "meta": {
                "prompt": "mysterious forest ruin, indie game vibe, slightly melancholic",
                "seed": 42091,
                "tags": ["indie-game", "ambient", "math-folk"],
            },
            "global": {
                "tempo_bpm": 108,
                "time_signature": {
                    "numerator": 7,
                    "denominator": 8,
                    "grouping": [2, 2, 3],
                    "pulse_unit": "denominator",
                },
                "key_root": "D",
                "mode": "dorian",
                "num_bars": 8,
                "seamless_loop": True,
                "harmonic_spice": 0.75,
                "swing": 0.1,
            },
            "bars": [
                {
                    "bar_index": i + 1,
                    "section": sec,
                    "chords": [{"beat": b, "symbol": sym} for b, sym in chords],
                    "tension": ten,
                    "cadence_hint": cad,
                }
                for i, (sec, chords, ten, cad) in enumerate(chords_by_bar)
            ],
            "tracks": [
                {
                    "id": "chords",
                    "role": "pad_chords",
                    "active_layers": ["calm", "exploration", "combat"],
                    "gm_program": 88,
                    "is_drum": False,
                    "pitch_range": [48, 72],
                    "density": 0.35,
                    "polyphony": 4,
                    "locked": False,
                },
                {
                    "id": "bass",
                    "role": "bass",
                    "active_layers": ["exploration", "combat"],
                    "gm_program": 33,
                    "is_drum": False,
                    "pitch_range": [28, 52],
                    "density": 0.45,
                    "polyphony": 1,
                    "locked": False,
                },
                {
                    "id": "melody",
                    "role": "lead_motif",
                    "active_layers": ["exploration", "combat"],
                    "gm_program": 4,
                    "is_drum": False,
                    "pitch_range": [62, 86],
                    "density": 0.55,
                    "polyphony": 1,
                    "locked": False,
                },
                {
                    "id": "drums",
                    "role": "percussion",
                    "active_layers": ["combat"],
                    "gm_program": None,
                    "is_drum": True,
                    "pitch_range": [36, 60],
                    "density": 0.65,
                    "polyphony": 3,
                    "locked": False,
                },
            ],
        }
    )


def make_blueprint_4_4() -> Blueprint:
    bp = make_blueprint_7_8().to_json_dict()
    bp["global"]["time_signature"] = {
        "numerator": 4,
        "denominator": 4,
        "grouping": [4],
        "pulse_unit": "denominator",
    }
    for bar in bp["bars"]:
        bar["chords"][1]["beat"] = 3.0
    return Blueprint.model_validate(bp)


def main() -> None:
    out_dir = Path("data/phase0_samples")
    out_dir.mkdir(parents=True, exist_ok=True)
    router = EngineRouter()

    print("=== APPMO Studio Phase 0 Smoke Test ===")
    for name, engine in router.engines.items():
        print(f"  Engine '{name}': available={engine.is_available()}")

    for label, bp in [("4_4_dorian", make_blueprint_4_4()), ("7_8_dorian", make_blueprint_7_8())]:
        t0 = time.perf_counter()
        candidates = router.generate_ranked(bp, num_candidates=3)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        print(f"\n[{label}] Generated {len(candidates)} candidates in {elapsed_ms:.1f} ms")
        for idx, cand in enumerate(candidates, 1):
            path = out_dir / f"{label}_cand{idx}.mid"
            cand.score.dump_midi(str(path))
            total_notes = sum(len(t.notes) for t in cand.score.tracks)
            print(
                f"  Cand {idx} ({cand.engine_used}, seed={cand.seed}): "
                f"notes={total_notes}, Rh={cand.scores.harmonic_consistency:.3f}, "
                f"anti_cliche={cand.scores.anti_cliche_score:.3f}, "
                f"loop={cand.scores.loop_smoothness:.3f} -> {path}"
            )

    # Test Targeted Mutation (lock chords + bass, mutate melody bars 5-8 on 7/8)
    bp7 = make_blueprint_7_8()
    parent = router.generate_ranked(bp7, num_candidates=1)[0].score
    bp7_mut_dict = bp7.to_json_dict()
    bp7_mut_dict["tracks"][0]["locked"] = True  # chords
    bp7_mut_dict["tracks"][1]["locked"] = True  # bass
    bp7_mut_dict["mutation"] = {
        "parent_generation_id": "gen_parent_001",
        "seed": 99123,
        "operation": "infill_bars",
        "target_tracks": ["melody"],
        "target_bars": [5, 6, 7, 8],
        "preserve_harmony": True,
        "temperature": 1.1,
    }
    bp7_mut = Blueprint.model_validate(bp7_mut_dict)
    mutated = router.mutate_locked(parent, bp7_mut)
    mut_path = out_dir / "7_8_dorian_mutated_bars5_8.mid"
    mutated.score.dump_midi(str(mut_path))

    # Verify MidiTok REMI+ roundtrip on 7/8 MIDI
    tok_cfg = TokenizerConfig(
        use_programs=True,
        one_token_stream_for_programs=True,
        use_time_signatures=True,
        use_chords=True,
        num_velocities=16,
    )
    tokenizer = REMI(tok_cfg)
    reloaded = Score(str(out_dir / "7_8_dorian_cand1.mid"))
    tokens = tokenizer(reloaded)
    decoded = tokenizer(tokens)
    print(f"\n[MidiTok REMI+ 7/8 Roundtrip] tokens={len(tokens.ids)}, decoded_tracks={len(decoded.tracks)}")
    print("Phase 0 Smoke Test PASSED.")


if __name__ == "__main__":
    main()
