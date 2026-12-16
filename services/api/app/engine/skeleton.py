from __future__ import annotations

import random
import re
from dataclasses import dataclass

from symusic import Note, Score, Tempo, TimeSignature, Track

from app.schemas.blueprint import Blueprint, KeyRoot, ModeName, TrackSpec

NOTE_TO_PC: dict[str, int] = {
    "C": 0, "C#": 1, "Db": 1,
    "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "E#": 5,
    "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8,
    "A": 9, "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11, "B#": 0,
}

MODE_INTERVALS: dict[ModeName, tuple[int, ...]] = {
    "major_pentatonic": (0, 2, 4, 7, 9),
    "minor_pentatonic": (0, 3, 5, 7, 10),
    "blues": (0, 3, 5, 6, 7, 10),
    "phrygian_dominant": (0, 1, 4, 5, 7, 8, 10),
    "lydian_dominant": (0, 2, 4, 6, 7, 9, 10),
    "locrian": (0, 1, 3, 5, 6, 8, 10),
    "melodic_minor": (0, 2, 3, 5, 7, 9, 11),
    "whole_tone": (0, 2, 4, 6, 8, 10),
    "diminished": (0, 2, 3, 5, 6, 8, 9, 11),
    "altered": (0, 1, 3, 4, 6, 8, 10),
    "ionian": (0, 2, 4, 5, 7, 9, 11),
    "dorian": (0, 2, 3, 5, 7, 9, 10),
    "phrygian": (0, 1, 3, 5, 7, 8, 10),
    "lydian": (0, 2, 4, 6, 7, 9, 11),
    "mixolydian": (0, 2, 4, 5, 7, 9, 10),
    "aeolian": (0, 2, 3, 5, 7, 8, 10),
    "harmonic_minor": (0, 2, 3, 5, 7, 8, 11),
}

# General MIDI Percussion Map
GM_KICK = 36
GM_RIM = 37
GM_SNARE = 38
GM_CLAP = 39
GM_CLOSED_HAT = 42
GM_OPEN_HAT = 46
GM_RIDE = 51
GM_SHAKER = 70

CHORD_REGEX = re.compile(r"^([A-G][#b]?)(.*?)(?:/([A-G][#b]?))?$")


@dataclass(frozen=True)
class ParsedChord:
    symbol: str
    root_pc: int
    bass_pc: int
    intervals: tuple[int, ...]
    pitch_classes: frozenset[int]


@dataclass(frozen=True)
class BarChordSpan:
    bar_index: int
    start_tick: int
    end_tick: int
    chord: ParsedChord
    tension: float
    is_turnaround: bool


def get_scale_pcs(key_root: KeyRoot, mode: ModeName) -> frozenset[int]:
    root = NOTE_TO_PC[key_root]
    return frozenset((root + iv) % 12 for iv in MODE_INTERVALS[mode])


def parse_chord_symbol(symbol: str) -> ParsedChord:
    """Parse jazz/indie chord symbols like Dm9, G13, Bbmaj7#11, A7alt, F#m7b5, Dm9/G."""
    cleaned = symbol.strip()
    m = CHORD_REGEX.match(cleaned)
    if not m:
        # Safe fallback: C major triad
        return ParsedChord(cleaned, 0, 0, (0, 4, 7), frozenset({0, 4, 7}))

    root_str, qual, slash_str = m.group(1), m.group(2), m.group(3)
    root_pc = NOTE_TO_PC[root_str]
    bass_pc = NOTE_TO_PC[slash_str] if slash_str else root_pc
    q = qual.strip()

    # Determine core triad
    if q.startswith("dim") or "°" in q:
        ivs = [0, 3, 6]
    elif q.startswith(("aug", "+")):
        ivs = [0, 4, 8]
    elif "sus2" in q:
        ivs = [0, 2, 7]
    elif "sus4" in q or q == "sus":
        ivs = [0, 5, 7]
    elif (q.startswith("m") and not q.startswith("maj")) or q.startswith("-"):
        ivs = [0, 3, 7]
    else:
        ivs = [0, 4, 7]

    # Alterations on 5th
    if "b5" in q or "-5" in q:
        if 7 in ivs:
            ivs[ivs.index(7)] = 6
    elif ("#5" in q or "+5" in q) and 7 in ivs:
        ivs[ivs.index(7)] = 8

    # Seventh
    if "maj7" in q or "maj9" in q or "maj11" in q or "maj13" in q or "Δ" in q:
        ivs.append(11)
    elif "dim7" in q or "°7" in q or ("6" in q and "13" not in q):
        ivs.append(9)
    elif any(tok in q for tok in ("7", "9", "11", "13")) and "add" not in q:
        ivs.append(10)

    # Extensions & color tones
    if "7alt" in q or "alt" in q:
        # Altered dominant: root, 3, b7, b9/#9, b13
        ivs = [0, 4, 10, 13, 20]
    else:
        if "b9" in q:
            ivs.append(13)
        elif "#9" in q:
            ivs.append(15)
        elif "9" in q or "add9" in q or "11" in q or "13" in q:
            ivs.append(14)

        if "#11" in q:
            ivs.append(18)
        elif "11" in q or "add11" in q:
            ivs.append(17)

        if "b13" in q:
            ivs.append(20)
        elif "13" in q:
            ivs.append(21)

    dedup = tuple(dict.fromkeys(ivs))
    pcs = frozenset((root_pc + iv) % 12 for iv in dedup) | {bass_pc}
    return ParsedChord(cleaned, root_pc, bass_pc, dedup, pcs)


def build_chord_timeline(blueprint: Blueprint, ppq: int = 480) -> list[BarChordSpan]:
    """Convert Blueprint per-bar chord specs into exact tick spans."""
    ts = blueprint.global_.time_signature
    ticks_per_pulse = ts.ticks_per_pulse(ppq)
    ticks_per_bar = ts.ticks_per_bar(ppq)
    spans: list[BarChordSpan] = []

    for bar in blueprint.bars:
        bar_start = (bar.bar_index - 1) * ticks_per_bar
        bar_end = bar_start + ticks_per_bar
        chords = bar.chords
        for i, ce in enumerate(chords):
            c_start = bar_start + round((ce.beat - 1.0) * ticks_per_pulse)
            if i + 1 < len(chords):
                c_end = bar_start + round((chords[i + 1].beat - 1.0) * ticks_per_pulse)
            else:
                c_end = bar_end
            c_end = max(c_start + ticks_per_pulse // 2, min(c_end, bar_end))
            spans.append(
                BarChordSpan(
                    bar_index=bar.bar_index,
                    start_tick=c_start,
                    end_tick=c_end,
                    chord=parse_chord_symbol(ce.symbol),
                    tension=bar.tension,
                    is_turnaround=(bar.cadence_hint == "loop_turnaround"),
                )
            )
    return spans


def get_bar_pitch_class_masks(blueprint: Blueprint) -> dict[int, frozenset[int]]:
    """Return per-bar harmonic pitch-class sets (for MIDI-GPT prism/expressive conditioning)."""
    scale_pcs = get_scale_pcs(blueprint.global_.key_root, blueprint.global_.mode)
    masks: dict[int, frozenset[int]] = {}
    for bar in blueprint.bars:
        bar_pcs = set(scale_pcs)
        for ce in bar.chords:
            bar_pcs.update(parse_chord_symbol(ce.symbol).pitch_classes)
        masks[bar.bar_index] = frozenset(bar_pcs)
    return masks


def _voice_chord(
    chord: ParsedChord,
    pitch_range: tuple[int, int],
    polyphony: int,
    prev_center: int | None = None,
) -> list[int]:
    """Voice a chord smoothly within pitch_range using voice-leading proximity."""
    low, high = pitch_range
    target_center = prev_center if prev_center is not None else (low + high) // 2

    # Build candidate pitches for each interval class
    voiced: list[int] = []
    # Prioritize root/3rd/7th/color tones
    priority_ivs = list(chord.intervals[: max(polyphony, 4)])
    for iv in priority_ivs:
        pc = (chord.root_pc + iv) % 12
        candidates = [p for p in range(low, high + 1) if p % 12 == pc]
        if not candidates:
            continue
        best = min(candidates, key=lambda p: abs(p - target_center))
        if best not in voiced:
            voiced.append(best)
        if len(voiced) >= polyphony:
            break

    voiced.sort()
    return voiced


def _group_accent_pulses(grouping: list[int]) -> list[int]:
    """Return 0-indexed pulse offsets where each metric group starts (e.g. [2,2,3] -> [0,2,4])."""
    offsets = []
    acc = 0
    for g in grouping:
        offsets.append(acc)
        acc += g
    return offsets


def _build_pad_chords(
    track_spec: TrackSpec,
    spans: list[BarChordSpan],
    rng: random.Random,
    ppq: int,
) -> Track:
    tr = Track(name=track_spec.id, program=track_spec.gm_program or 88, is_drum=False)
    prev_center: int | None = None
    for span in spans:
        notes = _voice_chord(
            span.chord,
            track_spec.pitch_range,
            track_spec.polyphony,
            prev_center=prev_center,
        )
        if notes:
            prev_center = sum(notes) // len(notes)
        dur = max(ppq // 4, span.end_tick - span.start_tick - 12)
        base_vel = int(62 + span.tension * 22)
        for idx, pitch in enumerate(notes):
            vel = max(35, min(115, base_vel + rng.randint(-6, 6) - idx * 2))
            tr.notes.append(Note(time=span.start_tick, duration=dur, pitch=pitch, velocity=vel))
    return tr


def _build_bass(
    track_spec: TrackSpec,
    spans: list[BarChordSpan],
    blueprint: Blueprint,
    rng: random.Random,
    ppq: int,
) -> Track:
    tr = Track(name=track_spec.id, program=track_spec.gm_program or 33, is_drum=False)
    ts = blueprint.global_.time_signature
    tpp = ts.ticks_per_pulse(ppq)
    low, high = track_spec.pitch_range

    def pick_in_range(pc: int) -> int:
        cands = [p for p in range(low, high + 1) if p % 12 == pc]
        if cands:
            return cands[0] if len(cands) == 1 else cands[len(cands) // 2]
        return low + ((pc - low) % 12)

    for idx, span in enumerate(spans):
        root_pitch = pick_in_range(span.chord.bass_pc)
        fifth_pitch = pick_in_range((span.chord.root_pc + 7) % 12)
        span_len = span.end_tick - span.start_tick

        if span_len >= tpp * 2 and rng.random() < (0.45 + track_spec.density * 0.45):
            # Split into root + fifth / approach note for groove
            split = tpp * (2 if span_len >= tpp * 3 else 1)
            d1 = max(tpp // 2, split - 16)
            tr.notes.append(
                Note(time=span.start_tick, duration=d1, pitch=root_pitch, velocity=rng.randint(82, 98))
            )
            next_span = spans[(idx + 1) % len(spans)]
            next_root = pick_in_range(next_span.chord.bass_pc)
            if span.is_turnaround and blueprint.global_.seamless_loop:
                # Chromatic or diatonic approach into bar 1 root
                approach = next_root - 1 if (next_root - 1) >= low else next_root + 2
                second_pitch = approach
            else:
                second_pitch = fifth_pitch if rng.random() < 0.7 else root_pitch
            d2 = max(tpp // 2, span_len - split - 16)
            tr.notes.append(
                Note(
                    time=span.start_tick + split,
                    duration=d2,
                    pitch=second_pitch,
                    velocity=rng.randint(70, 88),
                )
            )
        else:
            tr.notes.append(
                Note(
                    time=span.start_tick,
                    duration=max(tpp // 2, span_len - 16),
                    pitch=root_pitch,
                    velocity=rng.randint(80, 96),
                )
            )
    return tr


def _build_lead_motif(
    track_spec: TrackSpec,
    spans: list[BarChordSpan],
    blueprint: Blueprint,
    rng: random.Random,
    ppq: int,
) -> Track:
    tr = Track(name=track_spec.id, program=track_spec.gm_program or 4, is_drum=False)
    ts = blueprint.global_.time_signature
    tpp = ts.ticks_per_pulse(ppq)
    low, high = track_spec.pitch_range
    scale_pcs = get_scale_pcs(blueprint.global_.key_root, blueprint.global_.mode)
    scale_pitches = [p for p in range(low, high + 1) if p % 12 in scale_pcs]
    if not scale_pitches:
        scale_pitches = list(range(low, high + 1))

    # Build a reusable rhythmic motif per bar in denominator pulses
    accent_pulses = set(_group_accent_pulses(ts.grouping))
    cur_idx = len(scale_pitches) // 2
    motif_steps: list[int] = [rng.choice([-2, -1, 0, 1, 2]) for _ in range(ts.numerator)]

    for span in spans:
        t = span.start_tick
        while t < span.end_tick - tpp // 2:
            pulse_in_bar = ((t % ts.ticks_per_bar(ppq)) // tpp) % ts.numerator
            is_accent = pulse_in_bar in accent_pulses
            prob = track_spec.density * (0.95 if is_accent else 0.55) + span.tension * 0.15
            if rng.random() < prob:
                step = motif_steps[pulse_in_bar] + rng.choice([-1, 0, 0, 1])
                cur_idx = max(0, min(len(scale_pitches) - 1, cur_idx + step))
                pitch = scale_pitches[cur_idx]

                # On strong metric accents, bias toward chord tones
                if is_accent and pitch % 12 not in span.chord.pitch_classes:
                    chord_pitches = [
                        p for p in range(low, high + 1) if p % 12 in span.chord.pitch_classes
                    ]
                    if chord_pitches:
                        pitch = min(chord_pitches, key=lambda p: abs(p - pitch))
                        if pitch in scale_pitches:
                            cur_idx = scale_pitches.index(pitch)

                max_dur = span.end_tick - t
                dur_pulses = rng.choice([1, 1, 2]) if max_dur >= tpp * 2 else 1
                dur = max(tpp // 2, min(dur_pulses * tpp - 14, max_dur - 8))
                vel = int((84 if is_accent else 68) + span.tension * 14 + rng.randint(-6, 6))
                tr.notes.append(
                    Note(time=t, duration=dur, pitch=pitch, velocity=max(35, min(118, vel)))
                )
                t += dur_pulses * tpp
            else:
                t += tpp
    return tr


def _build_drums(
    track_spec: TrackSpec,
    blueprint: Blueprint,
    rng: random.Random,
    ppq: int,
) -> Track:
    tr = Track(name=track_spec.id, program=0, is_drum=True)
    ts = blueprint.global_.time_signature
    tpp = ts.ticks_per_pulse(ppq)
    tpb = ts.ticks_per_bar(ppq)
    accent_offsets = _group_accent_pulses(ts.grouping)
    # Primary snare/rim sits on the middle/last strong group accent
    backbeat_offset = accent_offsets[len(accent_offsets) // 2] if len(accent_offsets) > 1 else ts.numerator // 2
    sub_dur = max(30, tpp // 2)

    for bar in blueprint.bars:
        bar_start = (bar.bar_index - 1) * tpb
        for pulse in range(ts.numerator):
            tick = bar_start + pulse * tpp
            # Kick on downbeat + occasional group starts
            if pulse == 0 or (pulse in accent_offsets and pulse != backbeat_offset and rng.random() < 0.45):
                tr.notes.append(
                    Note(time=tick, duration=sub_dur, pitch=GM_KICK, velocity=rng.randint(92, 112))
                )
            # Snare/rim on backbeat
            if pulse == backbeat_offset:
                drum_pitch = GM_SNARE if bar.tension >= 0.45 else GM_RIM
                tr.notes.append(
                    Note(time=tick, duration=sub_dur, pitch=drum_pitch, velocity=rng.randint(84, 104))
                )
            # Hi-hat / shaker pulse respecting grouping accents
            if rng.random() < (0.55 + track_spec.density * 0.4):
                is_strong = pulse in accent_offsets
                hat_pitch = GM_OPEN_HAT if (pulse == ts.numerator - 1 and bar.tension > 0.7) else GM_CLOSED_HAT
                vel = rng.randint(76, 94) if is_strong else rng.randint(48, 68)
                tr.notes.append(Note(time=tick, duration=sub_dur, pitch=hat_pitch, velocity=vel))
    return tr


def build_skeleton_score(blueprint: Blueprint, seed: int, ppq: int = 480) -> Score:
    """Build a harmonically & metrically accurate multi-track Score from a Blueprint v1.1."""
    rng = random.Random(seed)
    ts = blueprint.global_.time_signature
    score = Score(ppq)
    score.tempos.append(Tempo(time=0, qpm=blueprint.global_.tempo_bpm))
    score.time_signatures.append(
        TimeSignature(time=0, numerator=ts.numerator, denominator=ts.denominator)
    )

    spans = build_chord_timeline(blueprint, ppq=ppq)

    for track_spec in blueprint.tracks:
        if track_spec.is_drum or track_spec.role == "percussion":
            tr = _build_drums(track_spec, blueprint, rng, ppq)
        elif track_spec.role in ("pad_chords", "keys"):
            tr = _build_pad_chords(track_spec, spans, rng, ppq)
        elif track_spec.role == "bass":
            tr = _build_bass(track_spec, spans, blueprint, rng, ppq)
        else:
            tr = _build_lead_motif(track_spec, spans, blueprint, rng, ppq)
        score.tracks.append(tr)

    return score
