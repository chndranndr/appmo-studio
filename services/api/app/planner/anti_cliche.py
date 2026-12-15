from __future__ import annotations

from pydantic import BaseModel, Field

from app.engine.skeleton import NOTE_TO_PC, parse_chord_symbol
from app.schemas.blueprint import Blueprint

# Classic overused pop root-degree patterns (in semitones relative to key_root)
CLICHE_PATTERNS: dict[str, tuple[int, ...]] = {
    "I-V-vi-IV (Axis of Awesome)": (0, 7, 9, 5),
    "vi-IV-I-V (Pop Minor Loop)": (9, 5, 0, 7),
    "I-vi-IV-V (50s Doo-Wop)": (0, 9, 5, 7),
    "I-IV-V-I (Flat Cadence)": (0, 5, 7, 0),
    "i-VI-III-VII (Epic Trailer Pop)": (0, 8, 3, 10),
}

PC_TO_NAME = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]


class AntiClicheReport(BaseModel):
    is_cliche: bool
    matched_patterns: list[str] = Field(default_factory=list)
    novelty_score: float = Field(..., ge=0.0, le=1.0)
    plain_triad_ratio: float = Field(..., ge=0.0, le=1.0)
    applied_upgrade: bool = False


def evaluate_blueprint_cliche(blueprint: Blueprint) -> AntiClicheReport:
    """Detect cliché chord progressions and plain-triad flatness in a Blueprint."""
    key_pc = NOTE_TO_PC[blueprint.global_.key_root]
    bar_roots: list[int] = []
    all_symbols: list[str] = []

    for bar in blueprint.bars:
        first_chord = parse_chord_symbol(bar.chords[0].symbol)
        bar_roots.append((first_chord.root_pc - key_pc) % 12)
        for ce in bar.chords:
            all_symbols.append(ce.symbol)

    matched: list[str] = []
    for name, pattern in CLICHE_PATTERNS.items():
        plen = len(pattern)
        for i in range(max(0, len(bar_roots) - plen + 1)):
            if tuple(bar_roots[i : i + plen]) == pattern:
                matched.append(name)
                break

    plain_triads = sum(1 for sym in all_symbols if len(parse_chord_symbol(sym).intervals) <= 3)
    plain_ratio = plain_triads / max(1, len(all_symbols))
    unique_ratio = len(set(all_symbols)) / max(1, len(all_symbols))

    mode_bonus = 0.15 if blueprint.global_.mode != "ionian" else 0.0
    penalty = 0.35 * len(matched) + 0.25 * plain_ratio
    novelty = max(0.0, min(1.0, 0.55 + 0.3 * unique_ratio + mode_bonus - penalty))

    is_cliche = bool(matched) or (
        blueprint.global_.harmonic_spice >= 0.55 and plain_ratio > 0.6
    )
    return AntiClicheReport(
        is_cliche=is_cliche,
        matched_patterns=matched,
        novelty_score=round(novelty, 4),
        plain_triad_ratio=round(plain_ratio, 4),
        applied_upgrade=False,
    )


def apply_harmonic_upgrade(blueprint: Blueprint) -> Blueprint:
    """Upgrade cliché/flat progressions via extended color tones & modal interchange."""
    updated = blueprint.model_copy(deep=True)
    key_pc = NOTE_TO_PC[updated.global_.key_root]

    for idx, bar in enumerate(updated.bars):
        for c_idx, ce in enumerate(bar.chords):
            parsed = parse_chord_symbol(ce.symbol)
            if len(parsed.intervals) <= 3:
                root_name = PC_TO_NAME[parsed.root_pc]
                if 3 in parsed.intervals:
                    ce.symbol = f"{root_name}m9"
                elif 4 in parsed.intervals:
                    ce.symbol = f"{root_name}maj9" if idx % 2 == 0 else f"{root_name}add11"

            # Add borrowed bVIImaj7#11 or tritone/alt turnaround on final bar
            if (
                updated.global_.seamless_loop
                and idx == len(updated.bars) - 1
                and c_idx == len(bar.chords) - 1
            ):
                dom_pc = (key_pc + 7) % 12
                ce.symbol = f"{PC_TO_NAME[dom_pc]}7alt"
                bar.cadence_hint = "loop_turnaround"

    return updated
