from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from miditok import REMI, TokenizerConfig
from symusic import Score

from app.schemas.generation import FeedbackRequest, FeedbackResponse
from app.storage.db import get_storage

router = APIRouter(prefix="/v1", tags=["feedback"])


def _build_remi_tokenizer() -> REMI:
    return REMI(
        TokenizerConfig(
            use_programs=True,
            one_token_stream_for_programs=True,
            use_time_signatures=True,
            use_chords=True,
            num_velocities=16,
        )
    )


def export_dpo_jsonl_lines() -> list[str]:
    """Export logged (blueprint, chosen, rejected) pairs as REMI+ DPO JSONL lines."""
    storage = get_storage()
    tokenizer = _build_remi_tokenizer()
    lines: list[str] = []

    for fb in storage.list_feedback():
        chosen_rec = storage.get_generation(fb.chosen_generation_id)
        if chosen_rec is None or not Path(chosen_rec.midi_path).exists():
            continue
        chosen_tokens = tokenizer(Score(chosen_rec.midi_path)).ids
        rejected_ids: list[str] = json.loads(fb.rejected_generation_ids_json)
        blueprint_dict = json.loads(fb.blueprint_json)

        for rej_id in rejected_ids:
            rej_rec = storage.get_generation(rej_id)
            if rej_rec is None or not Path(rej_rec.midi_path).exists():
                continue
            rej_tokens = tokenizer(Score(rej_rec.midi_path)).ids
            row = {
                "feedback_id": fb.id,
                "event_type": fb.event_type,
                "blueprint": blueprint_dict,
                "chosen_generation_id": chosen_rec.id,
                "rejected_generation_id": rej_rec.id,
                "chosen_tokens": chosen_tokens,
                "rejected_tokens": rej_tokens,
            }
            lines.append(json.dumps(row))
    return lines


@router.post("/feedback", response_model=FeedbackResponse)
async def log_feedback(req: FeedbackRequest) -> FeedbackResponse:
    storage = get_storage()
    fb_id = storage.save_feedback(
        blueprint_dict=req.blueprint.to_json_dict(),
        chosen_generation_id=req.chosen_generation_id,
        rejected_generation_ids=req.rejected_generation_ids,
        event_type=req.event_type,
    )
    return FeedbackResponse(feedback_id=fb_id, logged=True)


@router.get("/feedback/stats")
async def feedback_stats() -> dict:
    storage = get_storage()
    return {"total_preference_pairs": storage.count_feedback()}


@router.get("/feedback/export", response_class=PlainTextResponse)
async def export_dpo_feedback() -> PlainTextResponse:
    lines = export_dpo_jsonl_lines()
    body = "\n".join(lines) + ("\n" if lines else "")
    return PlainTextResponse(
        content=body,
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="appmo_dpo_pairs.jsonl"'},
    )
