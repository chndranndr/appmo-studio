from __future__ import annotations

import importlib.util
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from symusic import Note, Score, Tempo, TimeSignature, Track

from app.main import app
from app.storage.db import StorageManager, set_storage

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_ml_script(script_name: str):
    path = REPO_ROOT / "ml" / "scripts" / script_name
    spec = importlib.util.spec_from_file_location(script_name.replace(".py", ""), path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    db_file = tmp_path / "test_phase3.db"
    gen_dir = tmp_path / "generations"
    set_storage(StorageManager(database_url=f"sqlite:///{db_file}", generations_dir=gen_dir))
    return TestClient(app)


def test_vertical_layering_stem_pack_export(client: TestClient) -> None:
    plan_res = client.post(
        "/v1/plan",
        json={
            "prompt": "ancient temple courtyard, indie RPG adaptive OST",
            "key_root": "D",
            "mode": "dorian",
            "numerator": 7,
            "denominator": 8,
            "grouping": [2, 2, 3],
            "tempo_bpm": 108,
            "num_bars": 8,
            "harmonic_spice": 0.75,
            "seamless_loop": True,
        },
    )
    assert plan_res.status_code == 200
    bp = plan_res.json()["blueprint"]

    gen_res = client.post(
        "/v1/generate",
        json={"blueprint": bp, "num_candidates": 2, "engine": "hybrid"},
    )
    assert gen_res.status_code == 200
    gen_id = gen_res.json()["candidates"][0]["generation_id"]

    pack_res = client.get(f"/v1/generations/{gen_id}/stem-pack")
    assert pack_res.status_code == 200
    assert pack_res.headers["content-type"] == "application/zip"

    with zipfile.ZipFile(io.BytesIO(pack_res.content), "r") as zf:
        names = set(zf.namelist())
        assert f"appmo_{gen_id}_calm.mid" in names
        assert f"appmo_{gen_id}_exploration.mid" in names
        assert f"appmo_{gen_id}_combat.mid" in names
        assert "manifest.json" in names

        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["generation_id"] == gen_id
        assert manifest["format"] == "fmod_wwise_vertical_stem_pack"
        assert manifest["tempo_bpm"] == 108.0
        assert manifest["time_signature"]["numerator"] == 7
        assert manifest["time_signature"]["denominator"] == 8

        calm_score = Score.from_midi(zf.read(f"appmo_{gen_id}_calm.mid"))
        expl_score = Score.from_midi(zf.read(f"appmo_{gen_id}_exploration.mid"))
        comb_score = Score.from_midi(zf.read(f"appmo_{gen_id}_combat.mid"))

        assert [tr.name for tr in calm_score.tracks] == ["chords"]
        assert {tr.name for tr in expl_score.tracks} == {"chords", "bass", "melody"}
        assert {tr.name for tr in comb_score.tracks} == {"chords", "bass", "melody", "drums"}

        for sc in (calm_score, expl_score, comb_score):
            assert sc.time_signatures[0].numerator == 7
            assert sc.time_signatures[0].denominator == 8
            assert abs(sc.tempos[0].qpm - 108.0) < 0.5


def test_add_accompaniment_preserves_uploaded_melody_exact(client: TestClient) -> None:
    # Build a synthetic 4-bar D Dorian melody in 4/4
    src = Score(480)
    src.tempos.append(Tempo(time=0, qpm=112.0))
    src.time_signatures.append(TimeSignature(time=0, numerator=4, denominator=4))
    mel = Track(name="user_lead", program=4, is_drum=False)
    expected_notes = [
        (0, 480, 62, 90),     # D4
        (480, 480, 65, 88),   # F4
        (960, 960, 69, 92),   # A4
        (1920, 480, 71, 86),  # B4 (Dorian 6th)
        (2400, 480, 69, 84),  # A4
        (3840, 960, 67, 90),  # G4
        (5760, 960, 65, 85),  # F4
    ]
    for t, d, p, v in expected_notes:
        mel.notes.append(Note(time=t, duration=d, pitch=p, velocity=v))
    src.tracks.append(mel)
    midi_bytes = src.dumps_midi()

    res = client.post(
        "/v1/accompany",
        files={"file": ("user_sketch.mid", midi_bytes, "audio/midi")},
        data={"prompt": "indie folk accompaniment", "harmonic_spice": "0.7", "seamless_loop": "true"},
    )
    assert res.status_code == 200
    body = res.json()
    bp = body["blueprint"]
    cand = body["candidate"]

    melody_spec = next(t for t in bp["tracks"] if t["id"] == "melody")
    assert melody_spec["locked"] is True

    track_map = {t["track_id"]: t for t in cand["tracks"]}
    assert {"chords", "bass", "melody", "drums"}.issubset(track_map.keys())
    assert len(track_map["chords"]["notes"]) > 0
    assert len(track_map["bass"]["notes"]) > 0
    assert len(track_map["drums"]["notes"]) > 0

    actual_melody = [
        (n["start_tick"], n["duration_tick"], n["pitch"], n["velocity"])
        for n in track_map["melody"]["notes"]
    ]
    assert actual_melody == expected_notes
    assert cand["scores"]["harmonic_consistency"] >= 0.90


def test_commercial_license_audit_passes_clean_and_blocks_contamination(tmp_path: Path) -> None:
    audit_mod = _load_ml_script("audit_license.py")

    # 1. Clean repository passes
    clean_report = audit_mod.audit_repository(REPO_ROOT)
    assert clean_report["passed"] is True, clean_report["violations"]

    # 2. Contaminated manifest referencing GigaMIDI / CC-BY-SA fails
    bad_manifest = tmp_path / "bad_manifest.jsonl"
    bad_manifest.write_text(
        json.dumps(
            {
                "path": "ml/data/rd/gigamidi_clip.mid",
                "split": "rd",
                "license": "CC-BY-SA-4.0",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    bad_report = audit_mod.audit_repository(REPO_ROOT, commercial_manifest=bad_manifest)
    assert bad_report["passed"] is False
    assert len(bad_report["violations"]) >= 2


def test_sft_and_dpo_dry_run_pipelines(client: TestClient, tmp_path: Path) -> None:
    sft_mod = _load_ml_script("train_sft_lora.py")
    dpo_mod = _load_ml_script("train_dpo.py")

    # Clean commercial SFT JSONL
    sft_data = tmp_path / "commercial_tokens.jsonl"
    sft_data.write_text(
        json.dumps(
            {
                "id": "comm_001",
                "split": "commercial",
                "license": "CC0-1.0",
                "tokens": [1, 14, 28, 42, 55, 67, 89],
            }
        )
        + "\n",
        encoding="utf-8",
    )
    sft_plan = sft_mod.validate_and_prepare_sft(
        config_path=REPO_ROOT / "ml" / "configs" / "lora_rtx4060.yaml",
        dataset_jsonl=sft_data,
        output_dir=tmp_path / "sft_out",
        repo_root=REPO_ROOT,
        split="commercial",
    )
    assert sft_plan["license_audit_passed"] is True
    assert sft_plan["sample_count"] == 1

    # SFT refuses non-commercial split
    with pytest.raises(ValueError, match="commercial"):
        sft_mod.validate_and_prepare_sft(
            config_path=REPO_ROOT / "ml" / "configs" / "lora_rtx4060.yaml",
            dataset_jsonl=sft_data,
            output_dir=tmp_path / "sft_out_bad",
            repo_root=REPO_ROOT,
            split="rd",
        )

    # Generate + log feedback + export DPO JSONL + run DPO dry-run validation
    bp = client.post(
        "/v1/plan",
        json={"prompt": "dpo dry run test", "key_root": "D", "mode": "dorian"},
    ).json()["blueprint"]
    cands = client.post(
        "/v1/generate",
        json={"blueprint": bp, "num_candidates": 2, "engine": "hybrid"},
    ).json()["candidates"]
    client.post(
        "/v1/feedback",
        json={
            "blueprint": bp,
            "chosen_generation_id": cands[0]["generation_id"],
            "rejected_generation_ids": [cands[1]["generation_id"]],
            "event_type": "export",
        },
    )
    dpo_jsonl_text = client.get("/v1/feedback/export").text
    pairs_path = tmp_path / "appmo_dpo_pairs.jsonl"
    pairs_path.write_text(dpo_jsonl_text, encoding="utf-8")

    dpo_plan = dpo_mod.validate_and_prepare_dpo(
        config_path=REPO_ROOT / "ml" / "configs" / "dpo_rtx4060.yaml",
        pairs_jsonl=pairs_path,
        output_dir=tmp_path / "dpo_out",
        repo_root=REPO_ROOT,
    )
    assert dpo_plan["license_audit_passed"] is True
    assert dpo_plan["pair_count"] == 1
    assert dpo_plan["beta"] == 0.1


def test_juce8_plugin_wrapper_files_and_dnd_safety() -> None:
    plugin_dir = REPO_ROOT / "apps" / "plugin"
    cmake = (plugin_dir / "CMakeLists.txt").read_text(encoding="utf-8")
    proc_cpp = (plugin_dir / "Source" / "PluginProcessor.cpp").read_text(encoding="utf-8")
    editor_cpp = (plugin_dir / "Source" / "PluginEditor.cpp").read_text(encoding="utf-8")

    assert "juce_add_plugin(APPMOStudio" in cmake
    assert "FORMATS AU VST3 Standalone" in cmake
    assert "getPlayHead()" in proc_cpp
    assert "performExternalDragDropOfFiles" in editor_cpp
    assert ", this)" in editor_cpp  # Valid sourceComponent required by PRD Risk #6
    assert "withResourceProvider" in editor_cpp
    assert "exportToDisk" in editor_cpp
