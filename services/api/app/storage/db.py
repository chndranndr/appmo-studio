from __future__ import annotations

import json
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import DateTime, Integer, String, Text, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.config import settings
from app.storage.object_store import LocalObjectStore, ObjectStore, create_object_store


class Base(DeclarativeBase):
    pass


class BlueprintRecord(Base):
    __tablename__ = "blueprints"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    blueprint_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class GenerationRecord(Base):
    __tablename__ = "generations"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    blueprint_id: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    parent_generation_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    engine_used: Mapped[str] = mapped_column(String(64), nullable=False)
    seed: Mapped[int] = mapped_column(Integer, nullable=False)
    ppq: Mapped[int] = mapped_column(Integer, default=480)
    total_ticks: Mapped[int] = mapped_column(Integer, nullable=False)
    midi_path: Mapped[str] = mapped_column(Text, nullable=False)
    scores_json: Mapped[str] = mapped_column(Text, nullable=False)
    tracks_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class FeedbackRecord(Base):
    __tablename__ = "feedback_pairs"

    id: Mapped[str] = mapped_column(String(48), primary_key=True)
    chosen_generation_id: Mapped[str] = mapped_column(String(48), index=True, nullable=False)
    rejected_generation_ids_json: Mapped[str] = mapped_column(Text, nullable=False)
    blueprint_json: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class StorageManager:
    def __init__(
        self,
        database_url: str | None = None,
        generations_dir: Path | None = None,
        object_store: ObjectStore | None = None,
        auto_create_tables: bool | None = None,
    ) -> None:
        self.database_url = database_url or settings.database_url
        self.generations_dir = Path(generations_dir or settings.generations_dir)
        self.generations_dir.mkdir(parents=True, exist_ok=True)
        if object_store is not None:
            self.object_store: ObjectStore = object_store
        elif generations_dir is not None:
            self.object_store = LocalObjectStore(self.generations_dir)
        else:
            self.object_store = create_object_store(
                backend=settings.storage_backend,
                generations_dir=self.generations_dir,
                s3_bucket=settings.s3_bucket,
                s3_endpoint_url=settings.s3_endpoint_url,
                s3_region=settings.s3_region,
                s3_access_key_id=settings.s3_access_key_id,
                s3_secret_access_key=settings.s3_secret_access_key,
                s3_key_prefix=settings.s3_key_prefix,
            )

        if self.database_url.startswith("sqlite:///"):
            db_path = Path(self.database_url.removeprefix("sqlite:///"))
            if str(db_path) != ":memory:":
                db_path.parent.mkdir(parents=True, exist_ok=True)

        connect_args = {"check_same_thread": False} if self.database_url.startswith("sqlite") else {}
        self.engine = create_engine(self.database_url, connect_args=connect_args, future=True)
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False, class_=Session)
        should_create = settings.auto_create_tables if auto_create_tables is None else auto_create_tables
        if should_create:
            Base.metadata.create_all(self.engine)

    def new_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid.uuid4().hex[:12]}"

    def save_blueprint(self, prompt: str, blueprint_dict: dict) -> str:
        bp_id = self.new_id("bp")
        with self.SessionLocal() as db:
            db.add(
                BlueprintRecord(
                    id=bp_id,
                    prompt=prompt,
                    blueprint_json=json.dumps(blueprint_dict),
                )
            )
            db.commit()
        return bp_id

    def save_generation(
        self,
        *,
        blueprint_id: str,
        parent_generation_id: str | None,
        engine_used: str,
        seed: int,
        ppq: int,
        total_ticks: int,
        midi_bytes_writer,
        scores_dict: dict,
        tracks_list: list[dict],
    ) -> GenerationRecord:
        gen_id = self.new_id("gen")
        midi_key = f"{gen_id}.mid"
        if isinstance(self.object_store, LocalObjectStore):
            midi_dest = self.object_store.base_dir / midi_key
            midi_dest.parent.mkdir(parents=True, exist_ok=True)
            midi_bytes_writer(str(midi_dest))
            stored_uri = str(midi_dest)
        else:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_midi = Path(tmpdir) / midi_key
                midi_bytes_writer(str(tmp_midi))
                stored_uri = self.object_store.put_bytes(
                    midi_key,
                    tmp_midi.read_bytes(),
                    content_type="audio/midi",
                )

        rec = GenerationRecord(
            id=gen_id,
            blueprint_id=blueprint_id,
            parent_generation_id=parent_generation_id,
            engine_used=engine_used,
            seed=seed,
            ppq=ppq,
            total_ticks=total_ticks,
            midi_path=stored_uri,
            scores_json=json.dumps(scores_dict),
            tracks_json=json.dumps(tracks_list),
        )
        with self.SessionLocal() as db:
            db.add(rec)
            db.commit()
            db.refresh(rec)
        return rec

    def midi_exists(self, rec: GenerationRecord) -> bool:
        return self.object_store.exists(rec.midi_path)

    def read_midi_bytes(self, rec: GenerationRecord) -> bytes:
        return self.object_store.get_bytes(rec.midi_path)

    def get_local_midi_path(self, rec: GenerationRecord) -> Path | None:
        return self.object_store.local_path(rec.midi_path)

    def get_generation(self, generation_id: str) -> GenerationRecord | None:
        with self.SessionLocal() as db:
            return db.get(GenerationRecord, generation_id)

    def get_blueprint(self, blueprint_id: str) -> BlueprintRecord | None:
        with self.SessionLocal() as db:
            return db.get(BlueprintRecord, blueprint_id)

    def get_lineage(self, generation_id: str, max_depth: int = 20) -> list[GenerationRecord]:
        """Walk parent_generation_id chain from oldest ancestor to the given generation."""
        chain: list[GenerationRecord] = []
        visited: set[str] = set()
        curr_id: str | None = generation_id
        with self.SessionLocal() as db:
            while curr_id and curr_id not in visited and len(chain) < max_depth:
                visited.add(curr_id)
                rec = db.get(GenerationRecord, curr_id)
                if rec is None:
                    break
                chain.append(rec)
                curr_id = rec.parent_generation_id
        chain.reverse()
        return chain

    def list_feedback(self) -> list[FeedbackRecord]:
        with self.SessionLocal() as db:
            return list(db.scalars(select(FeedbackRecord).order_by(FeedbackRecord.created_at.asc())))

    def save_feedback(
        self,
        *,
        blueprint_dict: dict,
        chosen_generation_id: str,
        rejected_generation_ids: list[str],
        event_type: str,
    ) -> str:
        fb_id = self.new_id("fb")
        with self.SessionLocal() as db:
            db.add(
                FeedbackRecord(
                    id=fb_id,
                    chosen_generation_id=chosen_generation_id,
                    rejected_generation_ids_json=json.dumps(rejected_generation_ids),
                    blueprint_json=json.dumps(blueprint_dict),
                    event_type=event_type,
                )
            )
            db.commit()
        return fb_id

    def count_feedback(self) -> int:
        with self.SessionLocal() as db:
            return int(db.scalar(select(func.count(FeedbackRecord.id))) or 0)


_storage: StorageManager | None = None


def get_storage() -> StorageManager:
    global _storage
    if _storage is None:
        _storage = StorageManager()
    return _storage


def set_storage(manager: StorageManager) -> None:
    global _storage
    _storage = manager
