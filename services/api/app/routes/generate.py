from __future__ import annotations

import asyncio
import json
import logging
from collections import OrderedDict
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse
from symusic import Score

from app.engine.accompany import prepare_accompaniment_inputs
from app.engine.gpu_runtime import probe_gpu_status
from app.engine.midigpt_engine import MidiGptEngine
from app.engine.midirwkv_engine import MidiRwkvEngine
from app.engine.postprocess import preserve_locked_regions, score_candidate, score_to_track_events
from app.engine.router import EngineRouter
from app.engine.stem_pack import build_stem_pack_zip
from app.engine.transform import reflow_time_signature, transform_key_and_mode
from app.planner.llm_planner import PlanRequest, PlanResponse, plan_blueprint
from app.schemas.blueprint import Blueprint, KeyRoot, ModeName, MutationSpec
from app.schemas.generation import (
    AccompanyResponse,
    CandidateResult,
    GenerateJobAccepted,
    GenerateRequest,
    GenerateResponse,
    MutateRequest,
    TransformRequest,
    TransformResponse,
)
from app.storage.db import get_storage

router = APIRouter(prefix="/v1", tags=["generation"])
logger = logging.getLogger(__name__)

# Single-GPU concurrency guard (prevents CUDA OOM on RTX 4060 8 GB VRAM)
gpu_semaphore = asyncio.Semaphore(1)
engine_router = EngineRouter()

MAX_TRACKED_JOBS = 256
MAX_PENDING_JOBS = 16


@dataclass
class _JobRecord:
    job_id: str
    events: list[dict] = field(default_factory=list)
    done: bool = False
    result: GenerateResponse | None = None
    error: str | None = None
    condition: asyncio.Condition = field(default_factory=asyncio.Condition)


_jobs: OrderedDict[str, _JobRecord] = OrderedDict()
_background_tasks: set[asyncio.Task] = set()


def _create_job(job_id: str) -> _JobRecord:
    pending = sum(1 for j in _jobs.values() if not j.done)
    if pending >= MAX_PENDING_JOBS:
        raise HTTPException(
            status_code=429,
            detail=f"Generation queue full ({MAX_PENDING_JOBS} active jobs). Retry shortly.",
        )
    rec = _JobRecord(job_id=job_id)
    _jobs[job_id] = rec
    while len(_jobs) > MAX_TRACKED_JOBS:
        _jobs.popitem(last=False)
    return rec


async def _emit_job_event(
    job: _JobRecord,
    stage: str,
    progress: float,
    detail: str,
    result: GenerateResponse | None = None,
    done: bool = False,
) -> None:
    payload: dict = {
        "job_id": job.job_id,
        "stage": stage,
        "progress": progress,
        "detail": detail,
    }
    if result is not None:
        payload["result"] = result.model_dump(mode="json")
        job.result = result
    if stage == "error":
        job.error = detail
    async with job.condition:
        job.events.append(payload)
        if done:
            job.done = True
        job.condition.notify_all()


async def _execute_generation_job(job: _JobRecord, req: GenerateRequest) -> GenerateResponse:
    storage = get_storage()
    try:
        await _emit_job_event(job, "queued", 0.1, "Waiting for symbolic inference slot")
        bp = req.blueprint
        bp_id = storage.save_blueprint(bp.meta.prompt, bp.to_json_dict())

        async with gpu_semaphore:
            await _emit_job_event(
                job, "generating", 0.4, f"Generating {req.num_candidates} candidates"
            )
            ranked = await asyncio.to_thread(
                engine_router.generate_ranked,
                bp,
                req.num_candidates,
                req.engine,
            )
            await _emit_job_event(job, "reranking", 0.85, "Persisting MIDI and NoteEvents")

        ppq = 480
        total_ticks = bp.global_.num_bars * bp.global_.time_signature.ticks_per_bar(ppq)
        candidates: list[CandidateResult] = []

        for cand in ranked:
            track_events = score_to_track_events(cand.score, bp)
            rec = storage.save_generation(
                blueprint_id=bp_id,
                parent_generation_id=None,
                engine_used=cand.engine_used,
                seed=cand.seed,
                ppq=ppq,
                total_ticks=total_ticks,
                midi_bytes_writer=cand.score.dump_midi,
                scores_dict=cand.scores.model_dump(),
                tracks_list=[te.model_dump() for te in track_events],
            )
            candidates.append(
                CandidateResult(
                    generation_id=rec.id,
                    parent_generation_id=None,
                    engine_used=cand.engine_used,
                    seed=cand.seed,
                    ppq=ppq,
                    total_ticks=total_ticks,
                    scores=cand.scores,
                    midi_url=f"/v1/generations/{rec.id}/midi",
                    tracks=track_events,
                )
            )

        response = GenerateResponse(job_id=job.job_id, blueprint_id=bp_id, candidates=candidates)
        await _emit_job_event(
            job,
            "completed",
            1.0,
            f"Ready ({len(candidates)} candidates)",
            result=response,
            done=True,
        )
        return response
    except Exception as exc:
        await _emit_job_event(job, "error", 1.0, str(exc), done=True)
        raise


@router.post("/plan", response_model=PlanResponse)
async def create_plan(req: PlanRequest) -> PlanResponse:
    return await asyncio.to_thread(plan_blueprint, req)


@router.post("/generate", response_model=GenerateResponse)
async def generate_candidates(req: GenerateRequest) -> GenerateResponse:
    storage = get_storage()
    job = _create_job(storage.new_id("job"))
    return await _execute_generation_job(job, req)


@router.post("/generate/async", response_model=GenerateJobAccepted, status_code=202)
async def generate_candidates_async(req: GenerateRequest) -> GenerateJobAccepted:
    """Enqueue a non-blocking generation job and stream real-time progress via SSE."""
    storage = get_storage()
    job = _create_job(storage.new_id("job"))

    async def _runner() -> None:
        try:
            await _execute_generation_job(job, req)
        except Exception:
            logger.exception("Async generation job %s failed", job.job_id)

    task = asyncio.create_task(_runner())
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return GenerateJobAccepted(
        job_id=job.job_id,
        status="queued",
        events_url=f"/v1/jobs/{job.job_id}/events",
    )


@router.post("/mutate", response_model=CandidateResult)
async def mutate_generation(req: MutateRequest) -> CandidateResult:
    storage = get_storage()
    parent_id = req.mutation.parent_generation_id
    if not parent_id:
        raise HTTPException(status_code=422, detail="mutation.parent_generation_id is required.")

    parent_rec = storage.get_generation(parent_id)
    if parent_rec is None or not storage.midi_exists(parent_rec):
        raise HTTPException(status_code=404, detail=f"Parent generation '{parent_id}' not found.")

    bp = req.blueprint.model_copy(deep=True)
    bp.mutation = req.mutation
    parent_score = Score.from_midi(storage.read_midi_bytes(parent_rec))

    async with gpu_semaphore:
        mutated = await asyncio.to_thread(
            engine_router.mutate_locked,
            parent_score,
            bp,
            req.engine,
        )

    return _persist_child(bp, parent_id, mutated.score, mutated.engine_used, mutated.seed, mutated.scores).candidate


@router.post("/transform", response_model=TransformResponse)
async def transform_generation(req: TransformRequest) -> TransformResponse:
    storage = get_storage()
    parent_id = req.parent_generation_id
    parent = storage.get_generation(parent_id)
    if parent is None or not storage.midi_exists(parent):
        raise HTTPException(404, "Parent generation not found")
    bp = req.blueprint.model_copy(deep=True)
    score = Score.from_midi(storage.read_midi_bytes(parent))
    if req.target_key_root or req.target_mode:
        score, bp = transform_key_and_mode(score, bp, req.target_key_root, req.target_mode)
    if req.target_time_signature and req.target_time_signature != bp.global_.time_signature:
        score, bp = reflow_time_signature(score, bp, req.target_time_signature)

    bp.mutation = MutationSpec(parent_generation_id=parent_id)
    engine, seed = "instant", parent.seed
    if req.transform_mode != "instant":
        async with gpu_semaphore:
            if req.transform_mode == "ai_polish":
                bp.mutation.operation = "reharmonize"
                result = await asyncio.to_thread(engine_router.mutate_locked, score, bp, req.engine)
                score = result.score
            else:
                result, = await asyncio.to_thread(engine_router.generate_ranked, bp, 1, req.engine)
                generated = result.score
                if generated.ticks_per_quarter != score.ticks_per_quarter:
                    generated = generated.resample(score.ticks_per_quarter, min_dur=1)
                score = preserve_locked_regions(score, generated, bp)
            engine, seed = result.engine_used, result.seed
    return _persist_child(bp, parent_id, score, engine, seed, score_candidate(score, bp))


def _persist_child(bp, parent_id, score, engine_used, seed, scores) -> TransformResponse:
    storage = get_storage()
    ppq = score.ticks_per_quarter
    total_ticks = bp.global_.num_bars * bp.global_.time_signature.ticks_per_bar(ppq)
    track_events = score_to_track_events(score, bp)
    bp_id = storage.save_blueprint(bp.meta.prompt, bp.to_json_dict())

    rec = storage.save_generation(
        blueprint_id=bp_id,
        parent_generation_id=parent_id,
        engine_used=engine_used,
        seed=seed,
        ppq=ppq,
        total_ticks=total_ticks,
        midi_bytes_writer=score.dump_midi,
        scores_dict=scores.model_dump(),
        tracks_list=[te.model_dump() for te in track_events],
    )
    candidate = CandidateResult(
        generation_id=rec.id,
        parent_generation_id=parent_id,
        engine_used=engine_used,
        seed=seed,
        ppq=ppq,
        total_ticks=total_ticks,
        scores=scores,
        midi_url=f"/v1/generations/{rec.id}/midi",
        tracks=track_events,
    )
    return TransformResponse(blueprint_id=bp_id, blueprint=bp, candidate=candidate)


@router.get("/generations/{generation_id}/midi")
async def download_midi(generation_id: str) -> Response:
    storage = get_storage()
    rec = storage.get_generation(generation_id)
    if rec is None or not storage.midi_exists(rec):
        raise HTTPException(status_code=404, detail=f"Generation '{generation_id}' not found.")
    local_path = storage.get_local_midi_path(rec)
    if local_path is not None:
        return FileResponse(
            path=str(local_path),
            media_type="audio/midi",
            filename=f"appmo_{generation_id}.mid",
        )
    return Response(
        content=storage.read_midi_bytes(rec),
        media_type="audio/midi",
        headers={
            "Content-Disposition": f'attachment; filename="appmo_{generation_id}.mid"'
        },
    )


@router.get("/generations/{generation_id}/stem-pack")
async def download_stem_pack(generation_id: str) -> Response:
    """Export harmonically locked Vertical Layering stem pack (.zip) for FMOD/Wwise."""
    storage = get_storage()
    rec = storage.get_generation(generation_id)
    if rec is None or not storage.midi_exists(rec):
        raise HTTPException(status_code=404, detail=f"Generation '{generation_id}' not found.")

    score = Score.from_midi(storage.read_midi_bytes(rec))
    bp_rec = storage.get_blueprint(rec.blueprint_id)
    bp = Blueprint.model_validate_json(bp_rec.blueprint_json) if bp_rec is not None else None
    tracks_meta = json.loads(rec.tracks_json) if rec.tracks_json else None

    zip_bytes = await asyncio.to_thread(
        build_stem_pack_zip,
        generation_id=rec.id,
        score=score,
        blueprint=bp,
        tracks_meta=tracks_meta,
    )
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="appmo_{rec.id}_stem_pack.zip"'
        },
    )


@router.post("/accompany", response_model=AccompanyResponse)
async def accompany_uploaded_midi(
    file: Annotated[UploadFile, File(...)],
    prompt: Annotated[str, Form()] = "accompaniment for uploaded user melody",
    key_root: Annotated[KeyRoot | None, Form()] = None,
    mode: Annotated[ModeName | None, Form()] = None,
    harmonic_spice: Annotated[float, Form()] = 0.65,
    seamless_loop: Annotated[bool, Form()] = True,
    seed: Annotated[int, Form()] = 42091,
) -> AccompanyResponse:
    """Lock an uploaded user MIDI melody 100% intact and generate accompaniment tracks."""
    midi_bytes = await file.read()
    if not midi_bytes:
        raise HTTPException(status_code=422, detail="Uploaded MIDI file is empty.")

    try:
        parent_score, bp = await asyncio.to_thread(
            prepare_accompaniment_inputs,
            midi_bytes,
            prompt=prompt,
            key_root=key_root,
            mode=mode,
            harmonic_spice=harmonic_spice,
            seamless_loop=seamless_loop,
            seed=seed,
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid MIDI file: {exc}") from exc

    async with gpu_semaphore:
        accompanied = await asyncio.to_thread(
            engine_router.mutate_locked,
            parent_score,
            bp,
            "auto",
        )

    storage = get_storage()
    ppq = parent_score.ticks_per_quarter or 480
    total_ticks = bp.global_.num_bars * bp.global_.time_signature.ticks_per_bar(ppq)
    track_events = score_to_track_events(accompanied.score, bp)
    bp_id = storage.save_blueprint(bp.meta.prompt, bp.to_json_dict())

    rec = storage.save_generation(
        blueprint_id=bp_id,
        parent_generation_id=None,
        engine_used=accompanied.engine_used,
        seed=accompanied.seed,
        ppq=ppq,
        total_ticks=total_ticks,
        midi_bytes_writer=accompanied.score.dump_midi,
        scores_dict=accompanied.scores.model_dump(),
        tracks_list=[te.model_dump() for te in track_events],
    )
    cand = CandidateResult(
        generation_id=rec.id,
        parent_generation_id=None,
        engine_used=accompanied.engine_used,
        seed=accompanied.seed,
        ppq=ppq,
        total_ticks=total_ticks,
        scores=accompanied.scores,
        midi_url=f"/v1/generations/{rec.id}/midi",
        tracks=track_events,
    )
    return AccompanyResponse(blueprint_id=bp_id, blueprint=bp, candidate=cand)


@router.get("/generations/{generation_id}/lineage")
async def get_generation_lineage(generation_id: str) -> dict:
    storage = get_storage()
    chain = storage.get_lineage(generation_id)
    if not chain:
        raise HTTPException(status_code=404, detail=f"Generation '{generation_id}' not found.")
    return {
        "generation_id": generation_id,
        "depth": len(chain),
        "lineage": [
            {
                "generation_id": rec.id,
                "parent_generation_id": rec.parent_generation_id,
                "engine_used": rec.engine_used,
                "seed": rec.seed,
                "scores": json.loads(rec.scores_json),
                "midi_url": f"/v1/generations/{rec.id}/midi",
            }
            for rec in chain
        ],
    }


@router.get("/jobs/{job_id}")
async def get_job_status(job_id: str) -> dict:
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    latest = job.events[-1] if job.events else {"stage": "queued", "progress": 0.0, "detail": "Queued"}
    return {
        "job_id": job.job_id,
        "stage": latest["stage"],
        "progress": latest["progress"],
        "detail": latest["detail"],
        "done": job.done,
        "error": job.error,
        "result": job.result.model_dump(mode="json") if job.result is not None else None,
    }


@router.get("/jobs/{job_id}/events")
async def stream_job_events(job_id: str) -> EventSourceResponse:
    job = _jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    async def event_generator() -> AsyncGenerator[dict, None]:
        idx = 0
        while True:
            async with job.condition:
                while idx >= len(job.events) and not job.done:
                    await job.condition.wait()
                batch = job.events[idx:]
                is_done = job.done
                idx = len(job.events)
            for ev in batch:
                yield {"event": ev["stage"], "data": json.dumps(ev)}
            if is_done and idx >= len(job.events):
                break

    return EventSourceResponse(event_generator())


class EngineConfigUpdate(BaseModel):
    midirwkv_weights_path: str | None = None
    midigpt_checkpoint: str | None = None


def _engine_status_payload() -> dict:
    rwkv = engine_router.engines.get("midirwkv")
    gpt = engine_router.engines.get("midigpt")
    return {
        "engines": {name: eng.is_available() for name, eng in engine_router.engines.items()},
        "config": {
            "midirwkv_weights_path": rwkv._resolve_weights_path()
            if isinstance(rwkv, MidiRwkvEngine)
            else None,
            "midigpt_checkpoint": gpt.checkpoint if isinstance(gpt, MidiGptEngine) else None,
            "hf_token_configured": bool(gpt._resolve_hf_token())
            if isinstance(gpt, MidiGptEngine)
            else False,
        },
        "gpu": probe_gpu_status().to_dict(),
    }


@router.get("/engines")
async def list_engines() -> dict:
    """Inspect active symbolic/neural engine availability, runtime config, and GPU telemetry."""
    return _engine_status_payload()


@router.patch("/engines/config")
async def update_engine_config(req: EngineConfigUpdate) -> dict:
    """Configure neural engine weights path or checkpoint at runtime without editing .env."""
    fields_set = req.model_fields_set
    if "midirwkv_weights_path" in fields_set:
        rwkv = engine_router.engines.get("midirwkv")
        if isinstance(rwkv, MidiRwkvEngine):
            path_val = (req.midirwkv_weights_path or "").strip()
            if path_val and not Path(path_val).is_file():
                raise HTTPException(
                    status_code=400,
                    detail=f"MIDI-RWKV weights file not found: '{path_val}'",
                )
            rwkv.set_weights_path(path_val or None)

    if "midigpt_checkpoint" in fields_set and req.midigpt_checkpoint:
        gpt = engine_router.engines.get("midigpt")
        if isinstance(gpt, MidiGptEngine):
            gpt.set_checkpoint(req.midigpt_checkpoint)

    return _engine_status_payload()
