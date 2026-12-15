from __future__ import annotations

import random

from symusic import Note, Score

from app.engine.base import RawGeneration, SymbolicEngine
from app.engine.skeleton import build_skeleton_score
from app.schemas.blueprint import Blueprint


def _mutate_rhythm_score(parent_score: Score, blueprint: Blueprint, seed: int) -> Score:
    """Keep existing note pitches on target tracks while altering groove/syncopation."""
    rng = random.Random(seed)
    ppq = parent_score.ticks_per_quarter or 480
    ts = blueprint.global_.time_signature
    tpp = ts.ticks_per_pulse(ppq)
    tpb = ts.ticks_per_bar(ppq)
    total_ticks = blueprint.global_.num_bars * tpb
    half_pulse = max(60, tpp // 2)

    mutated = parent_score.copy()
    target_tracks = set(blueprint.mutation.target_tracks)
    target_bars = set(blueprint.mutation.target_bars)
    locked_ids = {t.id for t in blueprint.tracks if t.locked}

    for tr in mutated.tracks:
        if tr.name in locked_ids or (target_tracks and tr.name not in target_tracks):
            continue
        new_notes: list[Note] = []
        for n in tr.notes:
            bar_idx = (int(n.time) // tpb) + 1
            if target_bars and bar_idx not in target_bars:
                new_notes.append(n.copy())
                continue
            # Shift onset by -1, 0, or +1 half-pulse (syncopation) while preserving pitch
            shift = rng.choice([-half_pulse, 0, half_pulse])
            new_start = max(0, min(total_ticks - half_pulse, int(n.time) + shift))
            dur_scale = rng.choice([0.75, 1.0, 1.25])
            new_dur = max(half_pulse // 2, min(total_ticks - new_start, int(n.duration * dur_scale)))
            new_notes.append(
                Note(time=new_start, duration=new_dur, pitch=int(n.pitch), velocity=int(n.velocity))
            )
        new_notes.sort(key=lambda x: (x.time, x.pitch))
        tr.notes.clear()
        for nn in new_notes:
            tr.notes.append(nn)
    return mutated


class HybridSkeletonEngine(SymbolicEngine):
    """Always-available theory-anchored engine supporting all meters & extended chords.

    Used both as the deterministic/stochastic anchor for odd meters (5/4, 7/8) and
    as the zero-token fallback when neural weights (MIDI-GPT / MIDI-RWKV) are not loaded.
    """

    name = "hybrid_skeleton"

    def is_available(self) -> bool:
        return True

    def supports_blueprint(self, blueprint: Blueprint) -> bool:
        return True

    def generate(self, blueprint: Blueprint, num_candidates: int = 3) -> list[RawGeneration]:
        base_seed = blueprint.meta.seed
        oversample = max(num_candidates, num_candidates + 2)
        results: list[RawGeneration] = []
        for idx in range(oversample):
            seed = base_seed + idx * 1009
            score = build_skeleton_score(blueprint, seed=seed, ppq=480)
            results.append(RawGeneration(score=score, seed=seed, engine_used=self.name))
        return results

    def mutate(self, parent_score: Score, blueprint: Blueprint) -> RawGeneration:
        mut_seed = (
            blueprint.mutation.seed
            if blueprint.mutation.seed is not None
            else blueprint.meta.seed + 31337
        )
        op = blueprint.mutation.operation

        if op == "mutate_rhythm":
            score = _mutate_rhythm_score(parent_score, blueprint, seed=mut_seed)
            return RawGeneration(score=score, seed=mut_seed, engine_used=self.name)

        if op == "reharmonize":
            # Re-generate harmonic foundation (chords + bass) against updated Blueprint chords
            # while keeping melody & drums untouched in preserve_locked_regions.
            bp_reharm = blueprint.model_copy(deep=True)
            for tr in bp_reharm.tracks:
                if tr.id in ("melody", "drums"):
                    tr.locked = True
            score = build_skeleton_score(
                bp_reharm, seed=mut_seed, ppq=parent_score.ticks_per_quarter or 480
            )
            return RawGeneration(score=score, seed=mut_seed, engine_used=self.name)

        score = build_skeleton_score(
            blueprint, seed=mut_seed, ppq=parent_score.ticks_per_quarter or 480
        )
        return RawGeneration(score=score, seed=mut_seed, engine_used=self.name)

