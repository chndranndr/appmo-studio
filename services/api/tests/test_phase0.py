from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest
from miditok import REMI, TokenizerConfig
from pydantic import ValidationError
from symusic import Score

from app.engine.postprocess import score_to_track_events
from app.engine.router import EngineRouter
from app.engine.skeleton import parse_chord_symbol
from app.schemas.blueprint import Blueprint
from scripts.smoke_test_phase0 import make_blueprint_4_4, make_blueprint_7_8


def test_blueprint_v1_1_valid_7_8_and_4_4() -> None:
    bp7 = make_blueprint_7_8()
    bp4 = make_blueprint_4_4()
    assert bp7.schema_version == "1.1"
    assert bp7.global_.time_signature.numerator == 7
    assert bp7.global_.time_signature.grouping == [2, 2, 3]
    assert len(bp7.bars) == 8
    assert len(bp7.tracks) == 4
    assert bp4.global_.time_signature.numerator == 4


def test_blueprint_rejects_invalid_grouping() -> None:
    raw = make_blueprint_7_8().to_json_dict()
    raw["global"]["time_signature"]["grouping"] = [2, 2, 2]  # sum=6 != 7
    with pytest.raises(ValidationError, match="must equal numerator"):
        Blueprint.model_validate(raw)


def test_blueprint_rejects_non_contiguous_bars() -> None:
    raw = make_blueprint_7_8().to_json_dict()
    raw["bars"] = [raw["bars"][0], raw["bars"][-1]]  # missing bars 2..7
    with pytest.raises(ValidationError, match="contiguous"):
        Blueprint.model_validate(raw)


def test_blueprint_rejects_out_of_range_chord_beat() -> None:
    raw = make_blueprint_7_8().to_json_dict()
    raw["bars"][0]["chords"][1]["beat"] = 8.0  # valid for 7/8 is 1.0 <= beat < 8.0
    with pytest.raises(ValidationError, match="denominator pulses"):
        Blueprint.model_validate(raw)


def test_blueprint_rejects_invalid_drum_program() -> None:
    raw = make_blueprint_7_8().to_json_dict()
    raw["tracks"][3]["gm_program"] = 0  # drum must have gm_program=None
    with pytest.raises(ValidationError, match="gm_program=None"):
        Blueprint.model_validate(raw)


def test_chord_symbol_parser_extended_and_altered() -> None:
    dm9 = parse_chord_symbol("Dm9")
    assert dm9.root_pc == 2
    assert {2, 5, 9, 0, 4}.issubset(dm9.pitch_classes)  # D F A C E

    bbmaj7s11 = parse_chord_symbol("Bbmaj7#11")
    assert bbmaj7s11.root_pc == 10
    assert {10, 2, 5, 9, 4}.issubset(bbmaj7s11.pitch_classes)  # Bb D F A E

    a7alt = parse_chord_symbol("A7alt")
    assert a7alt.root_pc == 9
    assert {9, 1, 7}.issubset(a7alt.pitch_classes)  # A C# G + alterations

    slash = parse_chord_symbol("Dm9/G")
    assert slash.root_pc == 2
    assert slash.bass_pc == 7


@pytest.mark.parametrize("bp_factory", [make_blueprint_4_4, make_blueprint_7_8])
def test_generation_invariants_and_midi_roundtrip(bp_factory, tmp_path: Path) -> None:
    bp = bp_factory()
    router = EngineRouter()
    candidates = router.generate_ranked(bp, num_candidates=3)
    assert len(candidates) == 3

    ppq = 480
    total_ticks = bp.global_.num_bars * bp.global_.time_signature.ticks_per_bar(ppq)

    for idx, cand in enumerate(candidates):
        assert cand.scores.harmonic_consistency >= 0.92
        assert cand.scores.loop_smoothness >= 0.85

        # Verify zero overlapping same-pitch notes and zero loop boundary bleed
        for tr in cand.score.tracks:
            by_pitch: dict[int, list[tuple[int, int]]] = {}
            for n in tr.notes:
                assert n.time >= 0
                assert n.duration > 0
                assert n.time + n.duration <= total_ticks
                by_pitch.setdefault(int(n.pitch), []).append((int(n.time), int(n.time + n.duration)))
            for spans in by_pitch.values():
                spans.sort()
                for (_, end_a), (start_b, _) in pairwise(spans):
                    assert end_a <= start_b

        # Verify TrackEvents JSON serialization
        track_events = score_to_track_events(cand.score, bp)
        assert len(track_events) == 4
        assert any(len(te.notes) > 0 for te in track_events)

        # Verify SMF Type 1 dump & reload
        out_mid = tmp_path / f"cand_{idx}.mid"
        cand.score.dump_midi(str(out_mid))
        reloaded = Score(str(out_mid))
        assert len(reloaded.tracks) == 4
        assert reloaded.time_signatures[0].numerator == bp.global_.time_signature.numerator
        assert reloaded.time_signatures[0].denominator == bp.global_.time_signature.denominator


def test_targeted_mutation_preserves_locked_tracks_and_unselected_bars_100_percent() -> None:
    bp = make_blueprint_7_8()
    router = EngineRouter()
    parent = router.generate_ranked(bp, num_candidates=1)[0].score

    mut_dict = bp.to_json_dict()
    mut_dict["tracks"][0]["locked"] = True  # chords
    mut_dict["tracks"][1]["locked"] = True  # bass
    mut_dict["mutation"] = {
        "parent_generation_id": "gen_parent",
        "seed": 77777,
        "operation": "infill_bars",
        "target_tracks": ["melody"],
        "target_bars": [5, 6, 7, 8],
        "preserve_harmony": True,
        "temperature": 1.1,
    }
    bp_mut = Blueprint.model_validate(mut_dict)
    mutated = router.mutate_locked(parent, bp_mut).score

    def notes_tuple(score: Score, track_name: str, bar_filter=None) -> list[tuple[int, int, int, int]]:
        tpb = bp.global_.time_signature.ticks_per_bar(480)
        for tr in score.tracks:
            if tr.name == track_name:
                out = []
                for n in tr.notes:
                    bar_idx = (int(n.time) // tpb) + 1
                    if bar_filter is None or bar_filter(bar_idx):
                        out.append((int(n.time), int(n.duration), int(n.pitch), int(n.velocity)))
                return out
        return []

    # Locked tracks & non-target tracks must be 100% identical
    for untouched in ("chords", "bass", "drums"):
        assert notes_tuple(parent, untouched) == notes_tuple(mutated, untouched)

    # Melody bars 1..4 must be 100% identical
    assert notes_tuple(parent, "melody", lambda b: b <= 4) == notes_tuple(
        mutated, "melody", lambda b: b <= 4
    )
    # Melody bars 5..8 must actually change
    assert notes_tuple(parent, "melody", lambda b: b >= 5) != notes_tuple(
        mutated, "melody", lambda b: b >= 5
    )


def test_miditok_remi_plus_odd_meter_roundtrip(tmp_path: Path) -> None:
    bp = make_blueprint_7_8()
    router = EngineRouter()
    cand = router.generate_ranked(bp, num_candidates=1)[0]
    mid_path = tmp_path / "remi_7_8.mid"
    cand.score.dump_midi(str(mid_path))

    cfg = TokenizerConfig(
        use_programs=True,
        one_token_stream_for_programs=True,
        use_time_signatures=True,
        use_chords=True,
        num_velocities=16,
    )
    tokenizer = REMI(cfg)
    tokens = tokenizer(Score(str(mid_path)))
    assert len(tokens.ids) > 50
    decoded = tokenizer(tokens)
    assert len(decoded.tracks) >= 1
