"""Add Accompaniment for User-Uploaded MIDI (V1 / Phase 3).

Parses an uploaded SMF `.mid` file via `symusic`, extracts its lead/melody track,
infers per-bar modal chords compatible with the uploaded notes, and constructs a
Blueprint v1.1 with the user's melody locked 100% intact so the hybrid engine
generates harmonically aligned chords, bass, and drums around it.
"""

from __future__ import annotations

import math

from symusic import Score, Tempo, TimeSignature, Track

from app.engine.skeleton import MODE_INTERVALS, NOTE_TO_PC, parse_chord_symbol
from app.schemas.blueprint import (
    BarSpec,
    Blueprint,
    ChordEvent,
    GlobalSpec,
    KeyRoot,
    MetaSpec,
    ModeName,
    MutationSpec,
    TimeSignatureSpec,
    TrackSpec,
)

PC_TO_NAME: tuple[KeyRoot, ...] = (
    "C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"
)

DEFAULT_GROUPINGS: dict[tuple[int, int], list[int]] = {
    (4, 4): [4],
    (3, 4): [3],
    (6, 8): [3, 3],
    (5, 4): [3, 2],
    (7, 8): [2, 2, 3],
    (5, 8): [3, 2],
    (9, 8): [3, 3, 3],
}


def _default_grouping(num: int, den: int) -> list[int]:
    if (num, den) in DEFAULT_GROUPINGS:
        return list(DEFAULT_GROUPINGS[(num, den)])
    if num <= 4:
        return [num]
    # Split odd/compound meters into groups of 2 and 3
    groups: list[int] = []
    rem = num
    while rem > 0:
        if rem == 3 or rem == 5:
            groups.append(3)
            rem -= 3
        elif rem >= 2:
            groups.append(2)
            rem -= 2
        else:
            groups[-1] += 1
            rem = 0
    return groups


def _detect_key_and_mode(pitches: list[int]) -> tuple[KeyRoot, ModeName]:
    if not pitches:
        return "D", "dorian"
    pc_counts = [0] * 12
    for p in pitches:
        pc_counts[p % 12] += 1

    best_score = -1
    best_pair: tuple[KeyRoot, ModeName] = ("D", "dorian")
    candidate_modes: tuple[ModeName, ...] = (
        "dorian",
        "aeolian",
        "ionian",
        "lydian",
        "mixolydian",
        "phrygian",
        "harmonic_minor",
    )
    for root_pc, root_name in enumerate(PC_TO_NAME):
        for mode in candidate_modes:
            scale_pcs = {(root_pc + iv) % 12 for iv in MODE_INTERVALS[mode]}
            in_scale = sum(pc_counts[pc] for pc in scale_pcs)
            # Slight tonic preference
            score = in_scale * 10 + pc_counts[root_pc] * 2
            if score > best_score:
                best_score = score
                best_pair = (root_name, mode)
    return best_pair


def _build_modal_chord_pool(key_root: KeyRoot, mode: ModeName, spice: float) -> list[tuple[str, set[int]]]:
    root_pc = NOTE_TO_PC[key_root]
    intervals = MODE_INTERVALS[mode]
    scale_pcs = [(root_pc + iv) % 12 for iv in intervals]
    pool: list[tuple[str, set[int]]] = []

    for deg in range(7):
        chord_root_pc = scale_pcs[deg]
        chord_root_name = PC_TO_NAME[chord_root_pc]
        third_iv = (scale_pcs[(deg + 2) % 7] - chord_root_pc) % 12
        fifth_iv = (scale_pcs[(deg + 4) % 7] - chord_root_pc) % 12
        seventh_iv = (scale_pcs[(deg + 6) % 7] - chord_root_pc) % 12

        if third_iv == 3 and fifth_iv == 6:
            qual = "m7b5" if spice >= 0.4 else "dim"
        elif third_iv == 3:
            qual = "m9" if spice >= 0.65 else ("m7" if spice >= 0.35 else "m")
        elif third_iv == 4 and seventh_iv == 11:
            qual = "maj9" if spice >= 0.65 else ("maj7" if spice >= 0.35 else "")
        elif third_iv == 4 and seventh_iv == 10:
            qual = "9" if spice >= 0.65 else ("7" if spice >= 0.35 else "")
        else:
            qual = "sus4"

        symbol = f"{chord_root_name}{qual}"
        parsed = parse_chord_symbol(symbol)
        pool.append((symbol, parsed.pitch_classes))
    return pool


def _infer_bar_chord(
    bar_pitches: list[int],
    chord_pool: list[tuple[str, set[int]]],
    fallback_idx: int,
) -> str:
    if not bar_pitches:
        return chord_pool[fallback_idx % len(chord_pool)][0]
    bar_pcs = [p % 12 for p in bar_pitches]
    best_sym = chord_pool[0][0]
    best_overlap = -1
    for sym, pcs in chord_pool:
        overlap = sum(1 for pc in bar_pcs if pc in pcs)
        if overlap > best_overlap:
            best_overlap = overlap
            best_sym = sym
    return best_sym


def prepare_accompaniment_inputs(
    midi_bytes: bytes,
    *,
    prompt: str = "accompaniment for uploaded user melody",
    key_root: KeyRoot | None = None,
    mode: ModeName | None = None,
    harmonic_spice: float = 0.65,
    seamless_loop: bool = True,
    seed: int = 42091,
) -> tuple[Score, Blueprint]:
    """Parse uploaded MIDI bytes and build a locked-melody parent Score + Blueprint v1.1."""
    raw = Score.from_midi(midi_bytes)
    ppq = 480
    if raw.ticks_per_quarter and raw.ticks_per_quarter != ppq:
        raw = raw.resample(tpq=ppq)

    # Extract tempo and time signature
    tempo_bpm = 110.0
    if raw.tempos:
        tempo_bpm = max(40.0, min(240.0, round(float(raw.tempos[0].qpm), 2)))

    num, den = 4, 4
    if raw.time_signatures:
        cand_num = int(raw.time_signatures[0].numerator)
        cand_den = int(raw.time_signatures[0].denominator)
        if 2 <= cand_num <= 16 and cand_den in (2, 4, 8, 16):
            num, den = cand_num, cand_den

    ts_spec = TimeSignatureSpec(
        numerator=num,
        denominator=den,  # type: ignore[arg-type]
        grouping=_default_grouping(num, den),
    )
    tpb = ts_spec.ticks_per_bar(ppq)

    # Pick the primary pitched track (highest note count among non-drum tracks)
    pitched_tracks = [tr for tr in raw.tracks if not tr.is_drum and len(tr.notes) > 0]
    if not pitched_tracks:
        raise ValueError("Uploaded MIDI contains no pitched notes to accompany.")
    lead_src = max(pitched_tracks, key=lambda tr: len(tr.notes))

    max_end = max(int(n.time) + int(n.duration) for n in lead_src.notes)
    inferred_bars = max(1, min(32, math.ceil(max_end / tpb)))
    total_ticks = inferred_bars * tpb

    pitches = [int(n.pitch) for n in lead_src.notes]
    detected_root, detected_mode = _detect_key_and_mode(pitches)
    final_root: KeyRoot = key_root or detected_root
    final_mode: ModeName = mode or detected_mode

    chord_pool = _build_modal_chord_pool(final_root, final_mode, harmonic_spice)
    bars: list[BarSpec] = []
    for bar_idx in range(1, inferred_bars + 1):
        bar_start = (bar_idx - 1) * tpb
        bar_end = bar_start + tpb
        bar_pitches = [
            int(n.pitch)
            for n in lead_src.notes
            if bar_start <= int(n.time) < bar_end
        ]
        chord_sym = _infer_bar_chord(bar_pitches, chord_pool, fallback_idx=bar_idx - 1)
        bars.append(
            BarSpec(
                bar_index=bar_idx,
                section="user_melody",
                chords=[ChordEvent(beat=1.0, symbol=chord_sym)],
                tension=round(0.35 + 0.45 * (bar_idx / max(1, inferred_bars)), 2),
                cadence_hint="loop_turnaround" if (seamless_loop and bar_idx == inferred_bars) else None,
            )
        )

    low_pitch = max(24, min(pitches) - 2)
    high_pitch = min(108, max(pitches) + 2)
    if high_pitch <= low_pitch:
        high_pitch = min(127, low_pitch + 12)

    lead_program = int(lead_src.program) if 0 <= int(lead_src.program) <= 127 else 4

    tracks = [
        TrackSpec(
            id="chords",
            role="pad_chords",
            active_layers=["calm", "exploration", "combat"],
            gm_program=88,
            is_drum=False,
            pitch_range=(48, 72),
            density=0.35,
            polyphony=4,
            locked=False,
        ),
        TrackSpec(
            id="bass",
            role="bass",
            active_layers=["exploration", "combat"],
            gm_program=33,
            is_drum=False,
            pitch_range=(28, 52),
            density=0.45,
            polyphony=1,
            locked=False,
        ),
        TrackSpec(
            id="melody",
            role="lead_motif",
            active_layers=["calm", "exploration", "combat"],
            gm_program=lead_program,
            is_drum=False,
            pitch_range=(low_pitch, high_pitch),
            density=0.6,
            polyphony=2,
            locked=True,  # Strictly lock uploaded user melody
        ),
        TrackSpec(
            id="drums",
            role="percussion",
            active_layers=["combat"],
            gm_program=None,
            is_drum=True,
            pitch_range=(36, 60),
            density=0.55,
            polyphony=3,
            locked=False,
        ),
    ]

    blueprint = Blueprint(
        meta=MetaSpec(prompt=prompt, seed=seed, tags=["accompaniment", "user-midi"]),
        global_=GlobalSpec(
            tempo_bpm=tempo_bpm,
            time_signature=ts_spec,
            key_root=final_root,
            mode=final_mode,
            num_bars=inferred_bars,
            seamless_loop=seamless_loop,
            harmonic_spice=harmonic_spice,
            swing=0.05,
        ),
        bars=bars,
        tracks=tracks,
        mutation=MutationSpec(
            operation="regenerate_track",
            target_tracks=["chords", "bass", "drums"],
            target_bars=[],
            preserve_harmony=True,
            seed=seed,
        ),
    )

    # Build clean parent score containing the exact user melody track (clamped only to loop end if needed)
    parent = Score(ppq)
    parent.tempos.append(Tempo(time=0, qpm=tempo_bpm))
    parent.time_signatures.append(TimeSignature(time=0, numerator=num, denominator=den))

    melody_track = Track(name="melody", program=lead_program, is_drum=False)
    for n in lead_src.notes:
        if int(n.time) < total_ticks and int(n.duration) > 0:
            melody_track.notes.append(n.copy())
    melody_track.notes.sort(key=lambda x: (x.time, x.pitch))
    parent.tracks.append(melody_track)

    return parent, blueprint
