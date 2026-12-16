from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.planner.anti_cliche import apply_harmonic_upgrade, evaluate_blueprint_cliche
from app.schemas.blueprint import Blueprint
from app.storage.db import StorageManager, set_storage
from scripts.smoke_test_phase0 import make_blueprint_4_4


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "test_appmo.db"
    gen_dir = tmp_path / "generations"
    set_storage(StorageManager(database_url=f"sqlite:///{db_path}", generations_dir=gen_dir))
    return TestClient(app)


def test_health_endpoint(client: TestClient) -> None:
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["engines"]["hybrid"] is True


def test_juce_webview_cors_and_private_network_preflight(client: TestClient) -> None:
    preflight = client.options(
        "/health",
        headers={
            "Origin": "https://juce.backend",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Private-Network": "true",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == "https://juce.backend"
    assert preflight.headers.get("access-control-allow-private-network") == "true"

    res = client.get("/health", headers={"Origin": "https://juce.backend"})
    assert res.status_code == 200
    assert res.headers.get("access-control-allow-origin") == "https://juce.backend"


def test_anti_cliche_detects_and_upgrades_axis_of_awesome() -> None:
    raw = make_blueprint_4_4().to_json_dict()
    raw["global"]["key_root"] = "C"
    raw["global"]["mode"] = "ionian"
    raw["global"]["harmonic_spice"] = 0.8
    # Classic I - V - vi - IV cliché repeated
    cliche_chords = ["C", "G", "Am", "F", "C", "G", "Am", "F"]
    for i, sym in enumerate(cliche_chords):
        raw["bars"][i]["chords"] = [{"beat": 1.0, "symbol": sym}]

    bp = Blueprint.model_validate(raw)
    report = evaluate_blueprint_cliche(bp)
    assert report.is_cliche is True
    assert any("I-V-vi-IV" in p for p in report.matched_patterns)

    upgraded = apply_harmonic_upgrade(bp)
    assert upgraded.bars[-1].cadence_hint == "loop_turnaround"
    assert upgraded.bars[-1].chords[-1].symbol == "G7alt"


def test_full_api_flow_plan_generate_mutate_download_feedback(client: TestClient) -> None:
    # 1. Plan (uses theory fallback cleanly when OPENAI_API_KEY is unset)
    plan_res = client.post(
        "/v1/plan",
        json={
            "prompt": "mysterious forest ruin, indie game vibe, slightly melancholic",
            "key_root": "D",
            "mode": "dorian",
            "numerator": 7,
            "denominator": 8,
            "grouping": [2, 2, 3],
            "tempo_bpm": 108,
            "num_bars": 8,
            "harmonic_spice": 0.78,
            "seamless_loop": True,
            "seed": 12345,
        },
    )
    assert plan_res.status_code == 200
    plan_data = plan_res.json()
    blueprint = plan_data["blueprint"]
    assert blueprint["schema_version"] == "1.1"
    assert len(blueprint["bars"]) == 8
    assert len(blueprint["tracks"]) == 4

    # 2. Generate 3 candidates
    gen_res = client.post(
        "/v1/generate",
        json={"blueprint": blueprint, "num_candidates": 3, "engine": "auto"},
    )
    assert gen_res.status_code == 200
    gen_data = gen_res.json()
    assert len(gen_data["candidates"]) == 3
    chosen = gen_data["candidates"][0]
    rejected_ids = [c["generation_id"] for c in gen_data["candidates"][1:]]

    # 3. Download SMF Type 1 .mid binary
    midi_res = client.get(chosen["midi_url"])
    assert midi_res.status_code == 200
    assert midi_res.headers["content-type"].startswith("audio/midi")
    assert midi_res.content[:4] == b"MThd"

    # 4. Targeted Mutation (lock chords & bass, mutate melody bars 5-8)
    blueprint["tracks"][0]["locked"] = True
    blueprint["tracks"][1]["locked"] = True
    mut_res = client.post(
        "/v1/mutate",
        json={
            "blueprint": blueprint,
            "mutation": {
                "parent_generation_id": chosen["generation_id"],
                "seed": 54321,
                "operation": "infill_bars",
                "target_tracks": ["melody"],
                "target_bars": [5, 6, 7, 8],
                "preserve_harmony": True,
                "temperature": 1.1,
            },
        },
    )
    assert mut_res.status_code == 200
    mut_data = mut_res.json()
    assert mut_data["parent_generation_id"] == chosen["generation_id"]
    # Locked chords track notes must be 100% preserved
    assert mut_data["tracks"][0]["notes"] == chosen["tracks"][0]["notes"]

    # 5. Log DPO preference feedback
    fb_res = client.post(
        "/v1/feedback",
        json={
            "blueprint": blueprint,
            "chosen_generation_id": chosen["generation_id"],
            "rejected_generation_ids": rejected_ids,
            "event_type": "export",
        },
    )
    assert fb_res.status_code == 200
    assert fb_res.json()["logged"] is True

    stats_res = client.get("/v1/feedback/stats")
    assert stats_res.status_code == 200
    assert stats_res.json()["total_preference_pairs"] == 1
