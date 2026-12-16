from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.blueprint import (
    Blueprint,
    KeyRoot,
    LayerName,
    ModeName,
    MutationSpec,
    TimeSignatureSpec,
)


class NoteEvent(BaseModel):
    pitch: int = Field(..., ge=0, le=127)
    start_tick: int = Field(..., ge=0)
    duration_tick: int = Field(..., ge=1)
    velocity: int = Field(..., ge=1, le=127)


class TrackEvents(BaseModel):
    track_id: str
    gm_program: int | None = Field(default=None, ge=0, le=127)
    is_drum: bool = False
    active_layers: list[LayerName] = Field(default_factory=lambda: ["calm", "exploration", "combat"])
    notes: list[NoteEvent] = Field(default_factory=list)


class CandidateScores(BaseModel):
    harmonic_consistency: float = Field(..., ge=0.0, le=1.0)
    anti_cliche_score: float = Field(..., ge=0.0, le=1.0)
    loop_smoothness: float = Field(..., ge=0.0, le=1.0)


class CandidateResult(BaseModel):
    generation_id: str
    parent_generation_id: str | None = None
    engine_used: str
    seed: int
    ppq: int = 480
    total_ticks: int = Field(..., ge=1)
    scores: CandidateScores
    midi_url: str
    tracks: list[TrackEvents]


class GenerateRequest(BaseModel):
    blueprint: Blueprint
    num_candidates: int = Field(default=3, ge=1, le=6)
    engine: Literal["auto", "hybrid", "midigpt", "midirwkv"] = "auto"


class GenerateResponse(BaseModel):
    job_id: str
    blueprint_id: str
    candidates: list[CandidateResult]


class GenerateJobAccepted(BaseModel):
    job_id: str
    status: Literal["queued", "generating", "reranking", "completed", "error"] = "queued"
    events_url: str


class MutateRequest(BaseModel):
    blueprint: Blueprint
    mutation: MutationSpec
    engine: Literal["auto", "hybrid", "midigpt", "midirwkv"] = "auto"


class FeedbackRequest(BaseModel):
    blueprint: Blueprint
    chosen_generation_id: str
    rejected_generation_ids: list[str] = Field(..., min_length=1)
    event_type: Literal["export", "mutate", "favorite"] = "export"


class FeedbackResponse(BaseModel):
    feedback_id: str
    logged: bool = True


class AccompanyResponse(BaseModel):
    blueprint_id: str
    blueprint: Blueprint
    candidate: CandidateResult


TransformMode = Literal["instant", "ai_polish", "ai_regroove"]


class TransformRequest(BaseModel):
    parent_generation_id: str
    blueprint: Blueprint
    target_key_root: KeyRoot | None = None
    target_mode: ModeName | None = None
    target_time_signature: TimeSignatureSpec | None = None
    transform_mode: TransformMode = "instant"
    engine: Literal["auto", "hybrid", "midigpt", "midirwkv"] = "auto"


class TransformResponse(BaseModel):
    blueprint_id: str
    blueprint: Blueprint
    candidate: CandidateResult
