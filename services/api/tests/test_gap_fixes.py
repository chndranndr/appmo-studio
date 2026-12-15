from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from symusic import Note, Score, Track

from app.config import settings
from app.engine.postprocess import sanitize_and_humanize, score_candidate
from app.main import app
from app.planner.llm_planner import PlanRequest, _build_theory_fallback_blueprint, plan_blueprint


def _sample_blueprint(swing: float = 0.0):
    req = PlanRequest(
        prompt="indie math-folk forest",
        key_root="D",
        mode="dorian",
        numerator=4,
        denominator=4,
        grouping=[4],
        tempo_bpm=110,
        num_bars=4,
        harmonic_spice=0.8,
        seamless_loop=True,
        swing=swing,
        seed=42091,
    )
    return _build_theory_fallback_blueprint(req, seed=42091)


def test_swing_shifts_offbeat_notes_deterministically():
    bp_straight = _sample_blueprint(swing=0.0)
    bp_swung = _sample_blueprint(swing=0.35)

    score = Score(480)
    tr = Track(name="melody", program=4, is_drum=False)
    # Bar 1 beat 1 (tick 0, downbeat) and beat 1.5 (tick 240, off-beat)
    tr.notes.append(Note(time=0, duration=200, pitch=62, velocity=90))
    tr.notes.append(Note(time=240, duration=200, pitch=65, velocity=90))
    score.tracks.append(tr)

    straight_out = sanitize_and_humanize(score, bp_straight, seed=1, apply_humanize=False)
    swung_out = sanitize_and_humanize(score, bp_swung, seed=1, apply_humanize=False)

    assert straight_out.tracks[0].notes[0].time == 0
    assert swung_out.tracks[0].notes[0].time == 0
    assert straight_out.tracks[0].notes[1].time == 240
    assert swung_out.tracks[0].notes[1].time > 240


def test_candidate_level_anti_cliche_score_differentiates_candidates():
    bp = _sample_blueprint(swing=0.0)

    # Monotonous root-only on-beat candidate
    boring = Score(480)
    tr_b = Track(name="melody", program=4, is_drum=False)
    for bar in range(4):
        tr_b.notes.append(Note(time=bar * 1920, duration=480, pitch=62, velocity=80))
    boring.tracks.append(tr_b)

    # Syncopated, color-tone, intervallically varied candidate in D dorian
    rich = Score(480)
    tr_r = Track(name="melody", program=4, is_drum=False)
    pitches = [65, 69, 71, 64, 67, 72, 69, 74]
    for i, p in enumerate(pitches):
        tr_r.notes.append(Note(time=i * 720 + 240, duration=360, pitch=p, velocity=90))
    rich.tracks.append(tr_r)

    s_boring = score_candidate(boring, bp)
    s_rich = score_candidate(rich, bp)
    assert s_rich.anti_cliche_score > s_boring.anti_cliche_score


def test_async_generate_and_realtime_sse_stream():
    bp = _sample_blueprint(swing=0.1)
    with TestClient(app) as client:
        accepted = client.post(
            "/v1/generate/async",
            json={"blueprint": bp.to_json_dict(), "num_candidates": 2, "engine": "hybrid"},
        )
        assert accepted.status_code == 202
        body = accepted.json()
        job_id = body["job_id"]
        assert body["events_url"] == f"/v1/jobs/{job_id}/events"

        stages: list[str] = []
        completed_payload: dict | None = None
        with client.stream("GET", body["events_url"]) as resp:
            assert resp.status_code == 200
            for raw_line in resp.iter_lines():
                if not raw_line or not raw_line.startswith("data:"):
                    continue
                ev = json.loads(raw_line.removeprefix("data:").strip())
                stages.append(ev["stage"])
                if ev["stage"] == "completed":
                    completed_payload = ev

        assert "completed" in stages
        assert completed_payload is not None
        assert len(completed_payload["result"]["candidates"]) == 2

        status_resp = client.get(f"/v1/jobs/{job_id}")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["done"] is True
        assert len(status_data["result"]["candidates"]) == 2


def test_ollama_planner_and_fallback(monkeypatch):
    bp = _sample_blueprint(swing=0.08)
    req = PlanRequest(
        prompt="mysterious ruin",
        key_root="D",
        mode="dorian",
        numerator=4,
        denominator=4,
        grouping=[4],
        tempo_bpm=110,
        num_bars=4,
        harmonic_spice=0.75,
        seamless_loop=True,
        swing=0.08,
        seed=42091,
    )

    monkeypatch.setattr(settings, "llm_provider", "ollama")

    def fake_post(*_args, **_kwargs):
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"message": {"content": bp.model_dump_json(by_alias=True)}},
        )

    import httpx

    monkeypatch.setattr(httpx, "post", fake_post)
    res = plan_blueprint(req)
    assert res.planner_source == "ollama"
    assert res.blueprint.meta.seed == 42091

    # Verify graceful fallback if Ollama server is down
    def fake_post_error(*_args, **_kwargs):
        raise RuntimeError("connection refused")

    monkeypatch.setattr(httpx, "post", fake_post_error)
    res_fb = plan_blueprint(req)
    assert res_fb.planner_source == "theory_fallback"
