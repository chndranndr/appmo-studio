from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.engine.router import EngineRouter
from app.main import app
from app.storage.db import StorageManager, set_storage
from scripts.smoke_test_phase0 import make_blueprint_4_4, make_blueprint_7_8


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "test_phase2.db"
    gen_dir = tmp_path / "generations"
    set_storage(StorageManager(database_url=f"sqlite:///{db_path}", generations_dir=gen_dir))
    return TestClient(app)


def test_reharmonize_mutate_rhythm_lineage_and_dpo_export(client: TestClient) -> None:
    bp = make_blueprint_7_8().to_json_dict()

    # 1. Generate 3 candidates
    gen_res = client.post("/v1/generate", json={"blueprint": bp, "num_candidates": 3})
    assert gen_res.status_code == 200
    cands = gen_res.json()["candidates"]
    parent = cands[0]
    rejected_ids = [c["generation_id"] for c in cands[1:]]

    # 2. Reharmonize: change chords in bar 1 & verify melody + drums stay 100% locked
    bp_reharm = json.loads(json.dumps(bp))
    bp_reharm["bars"][0]["chords"] = [
        {"beat": 1.0, "symbol": "Em9"},
        {"beat": 5.0, "symbol": "A13"},
    ]
    reharm_res = client.post(
        "/v1/mutate",
        json={
            "blueprint": bp_reharm,
            "mutation": {
                "parent_generation_id": parent["generation_id"],
                "seed": 11111,
                "operation": "reharmonize",
                "target_tracks": ["chords", "bass"],
                "target_bars": [],
                "preserve_harmony": True,
                "temperature": 1.0,
            },
        },
    )
    assert reharm_res.status_code == 200
    mut1 = reharm_res.json()
    assert mut1["tracks"][2]["notes"] == parent["tracks"][2]["notes"]  # melody 100% preserved
    assert mut1["tracks"][3]["notes"] == parent["tracks"][3]["notes"]  # drums 100% preserved

    # 3. Mutate Rhythm on melody (lock chords, bass, drums)
    bp_rhy = json.loads(json.dumps(bp_reharm))
    bp_rhy["tracks"][0]["locked"] = True
    bp_rhy["tracks"][1]["locked"] = True
    bp_rhy["tracks"][3]["locked"] = True
    rhy_res = client.post(
        "/v1/mutate",
        json={
            "blueprint": bp_rhy,
            "mutation": {
                "parent_generation_id": mut1["generation_id"],
                "seed": 22222,
                "operation": "mutate_rhythm",
                "target_tracks": ["melody"],
                "target_bars": [1, 2, 3, 4],
                "preserve_harmony": True,
                "temperature": 1.0,
            },
        },
    )
    assert rhy_res.status_code == 200
    mut2 = rhy_res.json()
    assert mut2["tracks"][0]["notes"] == mut1["tracks"][0]["notes"]

    # 4. Lineage API tracks parent -> mut1 -> mut2 (depth = 3)
    lin_res = client.get(f"/v1/generations/{mut2['generation_id']}/lineage")
    assert lin_res.status_code == 200
    lin = lin_res.json()
    assert lin["depth"] == 3
    assert [x["generation_id"] for x in lin["lineage"]] == [
        parent["generation_id"],
        mut1["generation_id"],
        mut2["generation_id"],
    ]

    # 5. Feedback + REMI+ DPO JSONL export
    fb_res = client.post(
        "/v1/feedback",
        json={
            "blueprint": bp,
            "chosen_generation_id": parent["generation_id"],
            "rejected_generation_ids": rejected_ids,
            "event_type": "export",
        },
    )
    assert fb_res.status_code == 200

    export_res = client.get("/v1/feedback/export")
    assert export_res.status_code == 200
    lines = [ln for ln in export_res.text.strip().splitlines() if ln]
    assert len(lines) == 2  # 1 chosen vs 2 rejected
    first_row = json.loads(lines[0])
    assert first_row["chosen_generation_id"] == parent["generation_id"]
    assert len(first_row["chosen_tokens"]) > 30
    assert len(first_row["rejected_tokens"]) > 30


def test_five_stage_ml_curation_pipeline_and_license_guard(tmp_path: Path) -> None:
    repo_root = Path(__file__).resolve().parents[3]
    pipeline_path = repo_root / "ml" / "scripts" / "run_pipeline.py"
    spec = importlib.util.spec_from_file_location("run_pipeline", pipeline_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    # Create clean commercial raw test MIDI folder (4/4 + 7/8 + transposed duplicate of 7/8)
    raw_dir = tmp_path / "commercial_raw"
    raw_dir.mkdir(parents=True)
    router = EngineRouter()
    s4 = router.generate_ranked(make_blueprint_4_4(), num_candidates=1)[0].score
    s7 = router.generate_ranked(make_blueprint_7_8(), num_candidates=1)[0].score
    s4.dump_midi(str(raw_dir / "track_4_4.mid"))
    s7.dump_midi(str(raw_dir / "track_7_8.mid"))

    # Create a +3 semitone transposed duplicate of s7 (Stage 2 MUST detect & remove it)
    s7_transposed = s7.copy()
    for tr in s7_transposed.tracks:
        if not tr.is_drum:
            for n in tr.notes:
                n.pitch = min(127, int(n.pitch) + 3)
    s7_transposed.dump_midi(str(raw_dir / "track_7_8_transposed_dup.mid"))

    out_dir = tmp_path / "curated_out"
    summary = mod.run_all_stages(raw_dir, out_dir, split="commercial")
    s1, s2, s3, s4_res, s5 = summary["stages"]

    assert s1["kept"] == 3
    assert s2["duplicates_removed"] == 1
    assert s2["kept"] == 2
    assert s3["processed"] == 2
    assert s4_res["total_loops"] >= 4  # 4-bar and 8-bar slices from both files
    assert s5["examples_written"] >= 12  # 3 transpose shifts per loop

    # Verify license guard blocks reading an 'rd' folder in commercial mode
    rd_dir = tmp_path / "rd"
    rd_dir.mkdir()
    with pytest.raises(ValueError, match="License violation"):
        mod.run_all_stages(rd_dir, tmp_path / "bad_out", split="commercial")
