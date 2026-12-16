"""Deterministic edits on independent symusic score and Blueprint copies."""

from __future__ import annotations

from symusic import Score, TimeSignature

from app.engine.postprocess import resolve_overlaps, sanitize_and_humanize
from app.engine.skeleton import CHORD_REGEX, MODE_INTERVALS, NOTE_TO_PC, parse_chord_symbol
from app.schemas.blueprint import Blueprint, KeyRoot, ModeName, TimeSignatureSpec

NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]


def _offset(pc, delta, old_root, old, new):
    if old == new:
        return delta
    relative = (pc - old_root) % 12
    # Map degrees for equal cardinality, nearest interval for unequal scales.
    if len(old) == len(new) and relative in old:
        return delta + new[old.index(relative)] - relative
    return delta + min(((iv - relative + 6) % 12 - 6 for iv in new), key=abs)


def transpose_chord_symbol(symbol, semitone_delta, old_root_pc, old_scale, new_root_pc, new_scale):
    match = CHORD_REGEX.fullmatch(symbol.strip())
    if not match:
        return symbol
    chord = parse_chord_symbol(symbol)

    def remap(pc):
        return (pc + _offset(pc, semitone_delta, old_root_pc, old_scale, new_scale)) % 12

    root = remap(chord.root_pc)
    quality = match[2]
    if old_scale != new_scale:
        tones = {(new_root_pc + iv - root) % 12 for iv in new_scale}
        if 3 in tones and 7 not in tones and 6 in tones:
            quality = "dim"
        elif 3 in tones and 4 not in tones:
            quality = "m"
        elif 4 in tones and 8 in tones and 7 not in tones:
            quality = "aug"
        else:
            quality = ""
    slash = "/" + NAMES[remap(chord.bass_pc)] if match[3] else ""
    return NAMES[root] + quality + slash


def transform_key_and_mode(
    score: Score,
    blueprint: Blueprint,
    target_key_root: KeyRoot | None = None,
    target_mode: ModeName | None = None,
) -> tuple[Score, Blueprint]:
    result, bp = score.copy(), blueprint.model_copy(deep=True)
    g = bp.global_
    old_root, old = NOTE_TO_PC[g.key_root], MODE_INTERVALS[g.mode]
    g.key_root, g.mode = target_key_root or g.key_root, target_mode or g.mode
    root, new = NOTE_TO_PC[g.key_root], MODE_INTERVALS[g.mode]
    delta = (root - old_root + 6) % 12 - 6
    if not delta and old == new:
        return result, bp
    offsets = [_offset(pc, delta, old_root, old, new) for pc in range(12)]
    specs = {t.id: t for t in bp.tracks}
    for track in result.tracks:
        spec = specs.get(track.name)
        if track.is_drum or (spec and spec.is_drum):
            continue
        low, high = spec.pitch_range if spec else (0, 127)
        for note in track.notes:
            pitch = note.pitch + offsets[note.pitch % 12]
            options = range(low + (pitch - low) % 12, high + 1, 12)
            note.pitch = min(
                options, key=lambda p: abs(p - pitch), default=max(low, min(high, pitch))
            )
        track.notes = resolve_overlaps(list(track.notes))
    for bar in bp.bars:
        for chord in bar.chords:
            chord.symbol = transpose_chord_symbol(chord.symbol, delta, old_root, old, root, new)
    return result, bp


def reflow_time_signature(
    score: Score, blueprint: Blueprint, target_ts: TimeSignatureSpec
) -> tuple[Score, Blueprint]:
    result, bp = score.copy(), blueprint.model_copy(deep=True)
    old = bp.global_.time_signature
    ppq = score.ticks_per_quarter
    before, after = old.ticks_per_bar(ppq), target_ts.ticks_per_bar(ppq)
    bp.global_.time_signature = target_ts
    for bar in bp.bars:
        beats = {}
        for chord in bar.chords:
            beat = min(
                target_ts.numerator, 1 + int((chord.beat - 1) * target_ts.numerator / old.numerator)
            )
            beats.setdefault(beat, chord.model_copy(update={"beat": float(beat)}))
        bar.chords = list(beats.values())
    for track in result.tracks:
        for note in track.notes:
            bar, pos = divmod(note.time, before)
            # Compress only the last destination pulse and overflow into that pulse.
            tail = after - target_ts.ticks_per_pulse(ppq)
            if before > after and pos >= tail:
                pos = tail + (pos - tail) * (after - tail) // (before - tail)
            note.time = bar * after + pos
            note.duration = min(note.duration, after - pos)
    result.time_signatures = [TimeSignature(0, target_ts.numerator, target_ts.denominator)]
    # Existing notes have already received swing.
    clean_bp = bp.model_copy(deep=True)
    clean_bp.global_.swing = 0
    return sanitize_and_humanize(result, clean_bp, bp.meta.seed, apply_humanize=False), bp
