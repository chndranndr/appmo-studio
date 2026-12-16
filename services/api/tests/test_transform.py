from typing import get_args

import pytest
from fastapi.testclient import TestClient
from symusic import Note, Score, Track

from app.engine.skeleton import MODE_INTERVALS, get_scale_pcs
from app.engine.transform import reflow_time_signature, transform_key_and_mode
from app.main import app
from app.planner.llm_planner import PlanRequest, _build_theory_fallback_blueprint
from app.schemas.blueprint import Blueprint, ModeName, TimeSignatureSpec
from app.storage.db import StorageManager, set_storage


def plan(mode="ionian"):
    return _build_theory_fallback_blueprint(
        PlanRequest(
            prompt="lab", key_root="C", mode=mode, numerator=4, denominator=4, grouping=[2, 2]
        ),
        42,
    )


def music():
    score = Score(480)
    track = Track(name="line")
    track.notes = [Note(i * 160, 350, 60 + i, 90) for i in range(12)] + [Note(1920, 500, 60, 80)]
    drum = Track(name="drums", is_drum=True)
    drum.notes = [Note(0, 120, 36, 90)]
    score.tracks = [track, drum]
    return score


def test_instant_transpose_preserves_drums_and_shifts_chords():
    bp, score = plan(), music()
    bp.bars[0].chords[0].symbol = "Cmaj7/E"
    result, updated = transform_key_and_mode(score, bp, "D")
    assert result.tracks[1] == score.tracks[1]
    assert updated.bars[0].chords[0].symbol == "Dmaj7/F#"
    assert result.tracks[0].notes[0].pitch == 62
    assert score.tracks[0].notes[0].pitch == 60
    assert bp.global_.key_root == "C"


@pytest.mark.parametrize("mode", get_args(ModeName))
def test_modal_remap_all_17_scales(mode):
    assert len(MODE_INTERVALS) == 17
    Blueprint.model_validate(plan(mode).to_json_dict())
    score, bp = transform_key_and_mode(
        music(), plan("dorian" if mode == "ionian" else "ionian"), "F", mode
    )
    assert bp.global_.mode == mode
    assert {n.pitch % 12 for n in score.tracks[0].notes} <= get_scale_pcs("F", mode)
    assert score.tracks[1] == music().tracks[1]


@pytest.mark.parametrize("num,den,groups", [(7, 8, [2, 2, 3]), (5, 4, [3, 2]), (2, 16, [2])])
def test_time_signature_reflow(num, den, groups):
    ts = TimeSignatureSpec(numerator=num, denominator=den, grouping=groups)
    score, bp = reflow_time_signature(music(), plan(), ts)
    Blueprint.model_validate(bp.to_json_dict())
    assert score.time_signatures[0].numerator == num
    assert all(1 <= c.beat < num + 1 for b in bp.bars for c in b.chords)
    assert score.tracks[0].notes[-1].time == ts.ticks_per_bar()
    for track in score.tracks:
        ends = {}
        for note in track.notes:
            assert ends.get(note.pitch, 0) <= note.time
            ends[note.pitch] = note.time + note.duration
            assert ends[note.pitch] <= (note.time // ts.ticks_per_bar() + 1) * ts.ticks_per_bar()


def test_post_v1_transform_endpoint_and_lineage(tmp_path):
    set_storage(
        StorageManager(
            database_url=f"sqlite:///{tmp_path}/lab.db", generations_dir=tmp_path / "midi"
        )
    )
    client = TestClient(app)
    bp = plan().to_json_dict()
    data = {"blueprint": bp, "engine": "hybrid", "parent_generation_id": "missing"}
    assert client.post("/v1/transform", json=data).status_code == 404
    parent = client.post(
        "/v1/generate", json={"blueprint": bp, "engine": "hybrid", "num_candidates": 1}
    ).json()["candidates"][0]
    for depth, mode in enumerate(("instant", "ai_polish", "ai_regroove"), 2):
        bp["tracks"][0]["locked"] = True
        data.update(
            blueprint=bp,
            parent_generation_id=parent["generation_id"],
            transform_mode=mode,
            target_mode="blues",
        )
        res = client.post("/v1/transform", json=data)
        assert res.status_code == 200, res.text
        bp, child = res.json()["blueprint"], res.json()["candidate"]
        assert child["parent_generation_id"] == parent["generation_id"]
        assert bp["global"]["mode"] == "blues"
        if mode != "instant":
            assert child["tracks"][0] == parent["tracks"][0]
        assert client.get(child["midi_url"]).content.startswith(b"MThd")
        base = "/v1/generations/" + child["generation_id"]
        assert client.get(base + "/lineage").json()["depth"] == depth
        assert client.get(base + "/stem-pack").content.startswith(b"PK")
        parent = child


def test_router_normalizes_native_resolution_before_loop_clamping(monkeypatch):
    from types import SimpleNamespace

    from app.engine.router import EngineRouter

    router = EngineRouter()
    score = music().resample(960)
    raw = SimpleNamespace(score=score, seed=42, engine_used="hybrid")
    monkeypatch.setattr(router.engines["hybrid"], "generate", lambda *args, **kwargs: [raw])
    result = router.generate_ranked(plan(), 1, "hybrid")[0].score
    assert result.ticks_per_quarter == 480
    assert abs(result.tracks[0].notes[-1].time - 1920) <= 6


def test_neural_guard_checks_short_notes_at_final_onsets():
    from app.engine.postprocess import sanitize_and_humanize, score_candidate

    bp = plan()
    score = music()
    for note in score.tracks[0].notes:
        note.duration = 20
    assert score_candidate(score, bp).harmonic_consistency < 1
    guarded = sanitize_and_humanize(score, bp, 42, strict_harmony=True)
    assert score_candidate(guarded, bp).harmonic_consistency == 1
    assert len(guarded.tracks[0].notes) == len(score.tracks[0].notes)
