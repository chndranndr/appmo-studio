from __future__ import annotations

import random

from symusic import Note, Score, Track

from app.engine.skeleton import (
    BarChordSpan,
    build_chord_timeline,
    get_scale_pcs,
    parse_chord_symbol,
)
from app.schemas.blueprint import Blueprint, TrackSpec
from app.schemas.generation import CandidateScores, NoteEvent, TrackEvents


def _find_span(tick: int, spans: list[BarChordSpan]) -> BarChordSpan:
    for span in spans:
        if span.start_tick <= tick < span.end_tick:
            return span
    return spans[-1]


def sanitize_and_humanize(
    score: Score,
    blueprint: Blueprint,
    seed: int,
    apply_humanize: bool = True,
    strict_harmony: bool = False,
) -> Score:
    """Enforce harmonic guard, zero overlapping/stuck notes, loop bounds, and humanization."""
    rng = random.Random(seed + 7919)
    ppq = score.ticks_per_quarter or 480
    ts = blueprint.global_.time_signature
    total_ticks = blueprint.global_.num_bars * ts.ticks_per_bar(ppq)
    spans = build_chord_timeline(blueprint, ppq=ppq)
    scale_pcs = get_scale_pcs(blueprint.global_.key_root, blueprint.global_.mode)
    track_map: dict[str, TrackSpec] = {t.id: t for t in blueprint.tracks}
    short_passing_threshold = ts.ticks_per_pulse(ppq) // 2
    tpp = ts.ticks_per_pulse(ppq)
    subdiv = max(1, tpp // 2)
    swing_amount = float(blueprint.global_.swing)
    swing_shift = round(swing_amount * subdiv * 0.5) if swing_amount > 0.0 else 0

    cleaned = score.copy()
    for tr in cleaned.tracks:
        spec = track_map.get(tr.name)
        is_drum = tr.is_drum or (spec.is_drum if spec else False)
        low, high = spec.pitch_range if spec else (0, 127)

        # 1. Loop boundary clamp + harmonic soft-snapping + swing + subtle humanization
        valid_notes: list[Note] = []
        for n in tr.notes:
            start = int(n.time)
            dur = int(n.duration)
            if start >= total_ticks or dur <= 0:
                continue

            pitch = int(n.pitch)
            vel = int(n.velocity)

            # Apply deterministic groove swing to off-beat subdivisions
            if swing_shift > 0 and start > 0:
                pos_in_pulse = start % tpp
                if abs(pos_in_pulse - subdiv) <= max(1, subdiv // 4):
                    start = min(total_ticks - 1, start + swing_shift)

            if apply_humanize:
                jitter = rng.randint(-6, 6) if not is_drum else rng.randint(-4, 4)
                # Keep bar 1 beat 1 tight for clean DAW looping
                if start > 0:
                    start = max(0, min(total_ticks - 1, start + jitter))
                vel = max(20, min(124, vel + rng.randint(-5, 5)))

            if not is_drum:
                pitch = max(low, min(high, pitch))
                span = _find_span(start, spans)
                allowed_pcs = scale_pcs | span.chord.pitch_classes
                if (pitch % 12) not in allowed_pcs and (strict_harmony or dur > short_passing_threshold):
                    # Snap to nearest allowed pitch within track pitch_range
                    candidates = [p for p in range(low, high + 1) if (p % 12) in allowed_pcs]
                    if candidates:
                        pitch = min(candidates, key=lambda p: abs(p - pitch))

            # Clamp duration strictly inside seamless loop boundary
            if start + dur > total_ticks:
                dur = total_ticks - start
            if dur <= 0:
                continue

            valid_notes.append(Note(time=start, duration=dur, pitch=pitch, velocity=vel))

        # 2. Eliminate overlapping notes on the same pitch (prevents stuck notes in DAWs)
        tr.notes = resolve_overlaps(valid_notes)

    return cleaned


def resolve_overlaps(valid_notes: list[Note]) -> list[Note]:
    valid_notes.sort(key=lambda x: (x.pitch, x.time, x.duration))
    resolved: list[Note] = []
    for note in valid_notes:
        if resolved and resolved[-1].pitch == note.pitch:
            prev = resolved[-1]
            if prev.time == note.time:
                # Keep the longer/louder one
                if note.duration > prev.duration:
                    resolved[-1] = note
                continue
            if prev.time + prev.duration > note.time:
                new_dur = note.time - prev.time
                if new_dur > 0:
                    resolved[-1] = Note(
                        time=prev.time,
                        duration=new_dur,
                        pitch=prev.pitch,
                        velocity=prev.velocity,
                    )
                else:
                    resolved[-1] = note
                    continue
        resolved.append(note)

    resolved.sort(key=lambda x: (x.time, x.pitch))
    return resolved


def preserve_locked_regions(
    parent_score: Score,
    mutated_score: Score,
    blueprint: Blueprint,
) -> Score:
    """Guarantee 100% exact note preservation on locked tracks & unselected bars."""
    ppq = parent_score.ticks_per_quarter or 480
    tpb = blueprint.global_.time_signature.ticks_per_bar(ppq)
    target_bars = set(blueprint.mutation.target_bars)
    target_tracks = set(blueprint.mutation.target_tracks)

    parent_tracks = {tr.name: tr for tr in parent_score.tracks}
    mutated_tracks = {tr.name: tr for tr in mutated_score.tracks}

    result = parent_score.copy()
    result.tracks.clear()

    for spec in blueprint.tracks:
        p_tr = parent_tracks.get(spec.id)
        m_tr = mutated_tracks.get(spec.id)

        is_locked = spec.locked or (target_tracks and spec.id not in target_tracks)
        if is_locked or m_tr is None:
            if p_tr is not None:
                result.tracks.append(p_tr.copy())
            continue

        merged = Track(name=spec.id, program=spec.gm_program or 0, is_drum=spec.is_drum)
        # Keep parent notes outside target_bars
        if p_tr is not None and target_bars:
            for n in p_tr.notes:
                bar_idx = (int(n.time) // tpb) + 1
                if bar_idx not in target_bars:
                    merged.notes.append(n.copy())
        # Add mutated notes inside target_bars (or all bars if target_bars is empty)
        for n in m_tr.notes:
            bar_idx = (int(n.time) // tpb) + 1
            if not target_bars or bar_idx in target_bars:
                merged.notes.append(n.copy())

        merged.notes.sort(key=lambda x: (x.time, x.pitch))
        result.tracks.append(merged)

    return result


def score_candidate(score: Score, blueprint: Blueprint) -> CandidateScores:
    """Compute InferAlign-inspired harmonic consistency (R_h), anti-cliche, and loop smoothness."""
    ppq = score.ticks_per_quarter or 480
    ts = blueprint.global_.time_signature
    total_ticks = blueprint.global_.num_bars * ts.ticks_per_bar(ppq)
    spans = build_chord_timeline(blueprint, ppq=ppq)
    scale_pcs = get_scale_pcs(blueprint.global_.key_root, blueprint.global_.mode)

    tpp = ts.ticks_per_pulse(ppq)
    total_pitched = 0
    in_harmony = 0
    boundary_violations = 0
    color_tone_hits = 0
    syncopated_hits = 0
    melodic_intervals: set[int] = set()
    used_pcs: set[int] = set()

    for tr in score.tracks:
        prev_pitch: int | None = None
        for n in tr.notes:
            start_t = int(n.time)
            if start_t + int(n.duration) > total_ticks:
                boundary_violations += 1
            if tr.is_drum:
                continue
            total_pitched += 1
            pc = int(n.pitch) % 12
            used_pcs.add(pc)
            span = _find_span(start_t, spans)
            allowed = scale_pcs | span.chord.pitch_classes
            if pc in allowed:
                in_harmony += 1
            # Reward color/extension tones (non-root/non-fifth chord/scale tones)
            root_pc = span.chord.root_pc
            if pc not in {root_pc, (root_pc + 7) % 12} and pc in allowed:
                color_tone_hits += 1
            # Reward off-beat syncopation
            if tpp > 0 and (start_t % tpp) >= (tpp // 3):
                syncopated_hits += 1
            if prev_pitch is not None:
                melodic_intervals.add(abs(int(n.pitch) - prev_pitch) % 12)
            prev_pitch = int(n.pitch)

    harmonic_consistency = (in_harmony / total_pitched) if total_pitched > 0 else 1.0

    # Blueprint-level anti-cliche score (55% weight)
    chord_symbols = [ce.symbol for b in blueprint.bars for ce in b.chords]
    unique_ratio = len(set(chord_symbols)) / max(1, len(chord_symbols))
    extended_count = sum(
        1 for sym in chord_symbols if len(parse_chord_symbol(sym).intervals) >= 4
    )
    extended_ratio = extended_count / max(1, len(chord_symbols))
    mode_bonus = 0.15 if blueprint.global_.mode != "ionian" else 0.0
    odd_meter_bonus = 0.15 if (ts.numerator, ts.denominator) not in {(4, 4), (3, 4)} else 0.0
    blueprint_novelty = min(
        1.0, 0.35 + 0.3 * unique_ratio + 0.2 * extended_ratio + mode_bonus + odd_meter_bonus
    )

    # Candidate-level realization novelty (45% weight — differentiates candidates!)
    if total_pitched > 0:
        color_ratio = color_tone_hits / total_pitched
        syncopation_ratio = syncopated_hits / total_pitched
        interval_diversity = min(1.0, len(melodic_intervals) / 8.0)
        pc_richness = min(1.0, len(used_pcs) / 7.0)
        candidate_novelty = min(
            1.0,
            0.35 * color_ratio
            + 0.25 * syncopation_ratio
            + 0.20 * interval_diversity
            + 0.20 * pc_richness,
        )
    else:
        candidate_novelty = 0.0

    anti_cliche = min(1.0, 0.55 * blueprint_novelty + 0.45 * candidate_novelty)

    # Loop smoothness: reward zero boundary violations + turnaround hint if seamless_loop
    last_bar = blueprint.bars[-1]
    turnaround_bonus = 0.15 if (blueprint.global_.seamless_loop and last_bar.cadence_hint == "loop_turnaround") else 0.05
    loop_smoothness = max(0.0, min(1.0, 0.85 + turnaround_bonus - 0.1 * boundary_violations))

    return CandidateScores(
        harmonic_consistency=round(harmonic_consistency, 4),
        anti_cliche_score=round(anti_cliche, 4),
        loop_smoothness=round(loop_smoothness, 4),
    )


def score_to_track_events(score: Score, blueprint: Blueprint) -> list[TrackEvents]:
    """Serialize symusic.Score into TrackEvents JSON for Canvas PianoRoll & SpessaSynth."""
    spec_map = {t.id: t for t in blueprint.tracks}
    tracks_out: list[TrackEvents] = []
    for tr in score.tracks:
        spec = spec_map.get(tr.name)
        notes_out = [
            NoteEvent(
                pitch=int(n.pitch),
                start_tick=int(n.time),
                duration_tick=int(n.duration),
                velocity=max(1, min(127, int(n.velocity))),
            )
            for n in tr.notes
        ]
        tracks_out.append(
            TrackEvents(
                track_id=tr.name,
                gm_program=None if tr.is_drum else int(tr.program),
                is_drum=bool(tr.is_drum),
                active_layers=spec.active_layers if spec else ["calm", "exploration", "combat"],
                notes=notes_out,
            )
        )
    return tracks_out
