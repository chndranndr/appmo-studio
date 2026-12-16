from __future__ import annotations

import logging
from dataclasses import dataclass

from symusic import Score

from app.engine.base import SymbolicEngine
from app.engine.hybrid_engine import HybridSkeletonEngine
from app.engine.midigpt_engine import MidiGptEngine
from app.engine.midirwkv_engine import MidiRwkvEngine
from app.engine.postprocess import (
    preserve_locked_regions,
    sanitize_and_humanize,
    score_candidate,
)
from app.schemas.blueprint import Blueprint
from app.schemas.generation import CandidateScores

logger = logging.getLogger(__name__)


@dataclass
class RankedCandidate:
    score: Score
    seed: int
    engine_used: str
    scores: CandidateScores


class EngineRouter:
    """Selects the best available SymbolicEngine and applies postprocess + InferAlign reranking."""

    def __init__(self) -> None:
        self.engines: dict[str, SymbolicEngine] = {
            "midirwkv": MidiRwkvEngine(),
            "midigpt": MidiGptEngine(),
            "hybrid": HybridSkeletonEngine(),
        }

    def select_engine(self, blueprint: Blueprint, preference: str = "auto") -> SymbolicEngine:
        if preference != "auto" and preference in self.engines:
            eng = self.engines[preference]
            if eng.is_available() and eng.supports_blueprint(blueprint):
                return eng

        # Auto priority: MIDI-RWKV (MIT + odd meter) -> MIDI-GPT (4/4 only) -> HybridSkeleton
        for key in ("midirwkv", "midigpt", "hybrid"):
            eng = self.engines[key]
            if eng.is_available() and eng.supports_blueprint(blueprint):
                return eng
        return self.engines["hybrid"]

    def generate_ranked(
        self,
        blueprint: Blueprint,
        num_candidates: int = 3,
        preference: str = "auto",
    ) -> list[RankedCandidate]:
        engine = self.select_engine(blueprint, preference=preference)
        try:
            raw_list = engine.generate(blueprint, num_candidates=num_candidates)
        except Exception:
            if preference != "auto" or engine.name == "hybrid":
                raise
            logger.exception(
                "Engine '%s' failed during generate; falling back to hybrid.", engine.name
            )
            raw_list = self.engines["hybrid"].generate(blueprint, num_candidates=num_candidates)

        ranked: list[RankedCandidate] = []
        for raw in raw_list:
            # GenerationRecord and the SPA use a fixed 480 PPQ timeline.
            score = raw.score
            if score.ticks_per_quarter != 480:
                score = score.resample(480, min_dur=1)
            clean = sanitize_and_humanize(
                score, blueprint, seed=raw.seed, apply_humanize=True,
                strict_harmony=raw.engine_used == "midigpt",
            )
            scores = score_candidate(clean, blueprint)
            ranked.append(
                RankedCandidate(
                    score=clean,
                    seed=raw.seed,
                    engine_used=raw.engine_used,
                    scores=scores,
                )
            )

        ranked.sort(
            key=lambda c: (
                c.scores.harmonic_consistency * 0.55
                + c.scores.loop_smoothness * 0.25
                + c.scores.anti_cliche_score * 0.20
            ),
            reverse=True,
        )
        return ranked[:num_candidates]

    def mutate_locked(
        self,
        parent_score: Score,
        blueprint: Blueprint,
        preference: str = "auto",
    ) -> RankedCandidate:
        engine = self.select_engine(blueprint, preference=preference)
        effective_bp = blueprint.model_copy(deep=True)
        if effective_bp.mutation.operation == "reharmonize":
            for tr in effective_bp.tracks:
                if tr.id in ("melody", "drums"):
                    tr.locked = True
            effective_bp.mutation.target_tracks = [
                t.id for t in effective_bp.tracks if not t.locked
            ]

        try:
            raw = engine.mutate(parent_score, effective_bp)
        except Exception:
            if preference != "auto" or engine.name == "hybrid":
                raise
            logger.exception(
                "Engine '%s' failed during mutate; falling back to hybrid.", engine.name
            )
            raw = self.engines["hybrid"].mutate(parent_score, effective_bp)
        score = raw.score
        if score.ticks_per_quarter != parent_score.ticks_per_quarter:
            score = score.resample(parent_score.ticks_per_quarter, min_dur=1)
        clean_mut = sanitize_and_humanize(score, effective_bp, seed=raw.seed, apply_humanize=True)
        merged = preserve_locked_regions(parent_score, clean_mut, effective_bp)
        scores = score_candidate(merged, effective_bp)
        return RankedCandidate(
            score=merged,
            seed=raw.seed,
            engine_used=raw.engine_used,
            scores=scores,
        )
