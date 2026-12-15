from __future__ import annotations

import io
from pathlib import Path

from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from alembic import command
from app.main import app
from app.storage.db import StorageManager, get_storage, set_storage
from app.storage.object_store import LocalObjectStore, S3ObjectStore


class _FakeS3Client:
    """Minimal in-memory boto3 S3/R2 stub for unit & API integration tests."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, ContentType: str = "") -> dict:
        _ = ContentType
        self.objects[(Bucket, Key)] = bytes(Body)
        return {"ETag": "fake"}

    def get_object(self, *, Bucket: str, Key: str) -> dict:
        if (Bucket, Key) not in self.objects:
            raise KeyError(Key)
        return {"Body": io.BytesIO(self.objects[(Bucket, Key)])}

    def head_object(self, *, Bucket: str, Key: str) -> dict:
        if (Bucket, Key) not in self.objects:
            raise KeyError(Key)
        return {"ContentLength": len(self.objects[(Bucket, Key)])}


def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    api_root = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(api_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(api_root / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    tables = set(inspect(engine).get_table_names())
    assert {"blueprints", "generations", "feedback_pairs", "alembic_version"}.issubset(tables)

    # StorageManager with auto_create_tables=False works directly against Alembic-migrated schema
    mgr = StorageManager(
        database_url=db_url,
        generations_dir=tmp_path / "gens",
        auto_create_tables=False,
    )
    bp_id = mgr.save_blueprint("test prompt", {"meta": {"prompt": "test prompt"}})
    assert mgr.get_blueprint(bp_id) is not None

    # Dispose engine before downgrade so SQLite file handles are released cleanly on Windows
    mgr.engine.dispose()
    engine.dispose()

    command.downgrade(alembic_cfg, "base")
    engine2 = create_engine(db_url)
    tables_after = set(inspect(engine2).get_table_names())
    assert "blueprints" not in tables_after
    assert "generations" not in tables_after
    assert "feedback_pairs" not in tables_after
    engine2.dispose()


def test_local_and_s3_object_stores(tmp_path: Path) -> None:
    local = LocalObjectStore(tmp_path / "local_gens")
    uri = local.put_bytes("clip_1.mid", b"MThd\x00\x00\x00\x06")
    assert local.exists(uri)
    assert local.get_bytes(uri).startswith(b"MThd")
    assert local.local_path(uri) is not None

    fake_client = _FakeS3Client()
    s3 = S3ObjectStore(
        bucket="appmo-test-bucket",
        endpoint_url="https://example.r2.cloudflarestorage.com",
        key_prefix="midi",
        client=fake_client,
    )
    s3_uri = s3.put_bytes("clip_2.mid", b"MThd\x00\x00\x00\x06")
    assert s3_uri == "s3://appmo-test-bucket/midi/clip_2.mid"
    assert s3.exists(s3_uri)
    assert not s3.exists("s3://appmo-test-bucket/midi/missing.mid")
    assert s3.get_bytes(s3_uri).startswith(b"MThd")
    assert s3.local_path(s3_uri) is None


def test_api_routes_with_s3_object_store(tmp_path: Path) -> None:
    prev_storage = get_storage()
    fake_client = _FakeS3Client()
    s3_store = S3ObjectStore(bucket="appmo-r2", key_prefix="generations", client=fake_client)
    test_storage = StorageManager(
        database_url=f"sqlite:///{(tmp_path / 's3_api.db').as_posix()}",
        generations_dir=tmp_path / "unused_local",
        object_store=s3_store,
    )
    set_storage(test_storage)
    try:
        client = TestClient(app)
        plan_resp = client.post(
            "/v1/plan",
            json={"prompt": "118 bpm dark synthwave loop in D minor", "num_bars": 4},
        )
        assert plan_resp.status_code == 200
        bp = plan_resp.json()["blueprint"]

        gen_resp = client.post("/v1/generate", json={"blueprint": bp, "num_candidates": 1})
        assert gen_resp.status_code == 200
        cand = gen_resp.json()["candidates"][0]
        gen_id = cand["generation_id"]

        rec = test_storage.get_generation(gen_id)
        assert rec is not None
        assert rec.midi_path.startswith("s3://appmo-r2/generations/")

        # Download MIDI via S3-backed endpoint
        midi_resp = client.get(f"/v1/generations/{gen_id}/midi")
        assert midi_resp.status_code == 200
        assert midi_resp.content.startswith(b"MThd")

        # Download stem pack via S3-backed endpoint
        zip_resp = client.get(f"/v1/generations/{gen_id}/stem-pack")
        assert zip_resp.status_code == 200
        assert zip_resp.content.startswith(b"PK")

        # Mutate parent stored in S3
        mut_resp = client.post(
            "/v1/mutate",
            json={
                "blueprint": bp,
                "mutation": {
                    "parent_generation_id": gen_id,
                    "locked_track_ids": [bp["tracks"][0]["id"]],
                    "regenerate_bars": [2, 3],
                    "variation_strength": 0.4,
                },
            },
        )
        assert mut_resp.status_code == 200
        assert mut_resp.json()["parent_generation_id"] == gen_id
    finally:
        test_storage.engine.dispose()
        set_storage(prev_storage)
