from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

KeyRoot = Literal[
    "C", "C#", "Db", "D", "D#", "Eb", "E", "F", "F#", "Gb", "G", "G#", "Ab", "A", "A#", "Bb", "B"
]
ModeName = Literal[
    "major_pentatonic",
    "minor_pentatonic",
    "blues",
    "phrygian_dominant",
    "lydian_dominant",
    "locrian",
    "melodic_minor",
    "whole_tone",
    "diminished",
    "altered",
    "ionian",
    "dorian",
    "phrygian",
    "lydian",
    "mixolydian",
    "aeolian",
    "harmonic_minor",
]
LayerName = Literal["calm", "exploration", "combat"]
TrackRole = Literal["pad_chords", "bass", "lead_motif", "percussion", "keys", "arp"]
CadenceHint = Literal["loop_turnaround", "half_cadence", "deceptive", "plagal", "authentic"]
MutationOperation = Literal["infill_bars", "regenerate_track", "reharmonize", "mutate_rhythm"]


class MetaSpec(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)
    seed: int = Field(default=42, ge=0, le=2**31 - 1)
    tags: list[str] = Field(default_factory=list)


class TimeSignatureSpec(BaseModel):
    numerator: int = Field(..., ge=2, le=16)
    denominator: Literal[2, 4, 8, 16] = 4
    grouping: list[int] = Field(..., min_length=1)
    pulse_unit: Literal["denominator"] = "denominator"

    @model_validator(mode="after")
    def validate_grouping(self) -> TimeSignatureSpec:
        if any(g < 1 for g in self.grouping):
            raise ValueError("Each grouping value must be >= 1.")
        if sum(self.grouping) != self.numerator:
            raise ValueError(
                f"sum(grouping)={sum(self.grouping)} must equal numerator={self.numerator}."
            )
        return self

    def ticks_per_pulse(self, ppq: int = 480) -> int:
        """Ticks per denominator pulse (e.g., quarter=ppq, eighth=ppq//2)."""
        return (ppq * 4) // self.denominator

    def ticks_per_bar(self, ppq: int = 480) -> int:
        return self.numerator * self.ticks_per_pulse(ppq)


class GlobalSpec(BaseModel):
    tempo_bpm: float = Field(default=110.0, ge=40.0, le=240.0)
    time_signature: TimeSignatureSpec
    key_root: KeyRoot = "D"
    mode: ModeName = "dorian"
    num_bars: int = Field(default=8, ge=1, le=32)
    seamless_loop: bool = True
    harmonic_spice: float = Field(default=0.65, ge=0.0, le=1.0)
    swing: float = Field(default=0.0, ge=0.0, le=0.5)


class ChordEvent(BaseModel):
    beat: float = Field(..., ge=1.0)
    symbol: str = Field(..., min_length=1, max_length=24)


class BarSpec(BaseModel):
    bar_index: int = Field(..., ge=1)
    section: str = Field(default="motif_a", min_length=1, max_length=64)
    chords: list[ChordEvent] = Field(..., min_length=1)
    tension: float = Field(default=0.5, ge=0.0, le=1.0)
    cadence_hint: CadenceHint | None = None

    @model_validator(mode="after")
    def sort_and_dedup_chords(self) -> BarSpec:
        beats = [c.beat for c in self.chords]
        if len(beats) != len(set(beats)):
            raise ValueError(f"Duplicate chord beat positions in bar {self.bar_index}.")
        self.chords = sorted(self.chords, key=lambda c: c.beat)
        return self


class TrackSpec(BaseModel):
    id: str = Field(..., min_length=1, max_length=32)
    role: TrackRole
    active_layers: list[LayerName] = Field(..., min_length=1)
    gm_program: int | None = Field(default=None, ge=0, le=127)
    is_drum: bool = False
    pitch_range: list[int] = Field(default_factory=lambda: [48, 72], min_length=2, max_length=2)
    density: float = Field(default=0.5, ge=0.0, le=1.0)
    polyphony: int = Field(default=1, ge=1, le=8)
    locked: bool = False

    @model_validator(mode="after")
    def validate_track(self) -> TrackSpec:
        if len(self.pitch_range) != 2:
            raise ValueError(
                f"Track '{self.id}' pitch_range must have exactly 2 elements [low, high], got {self.pitch_range}."
            )
        low, high = self.pitch_range[0], self.pitch_range[1]
        if not (0 <= low < high <= 127):
            raise ValueError(
                f"Track '{self.id}' pitch_range must satisfy 0 <= low < high <= 127, got {self.pitch_range}."
            )
        if self.is_drum and self.gm_program is not None:
            raise ValueError(f"Drum track '{self.id}' must have gm_program=None.")
        if not self.is_drum and self.gm_program is None:
            raise ValueError(f"Non-drum track '{self.id}' must specify gm_program (0..127).")
        # Deduplicate while preserving canonical intensity order
        order: list[LayerName] = ["calm", "exploration", "combat"]
        self.active_layers = [layer for layer in order if layer in set(self.active_layers)]
        return self


class MutationSpec(BaseModel):
    parent_generation_id: str | None = None
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    operation: MutationOperation | None = None
    target_tracks: list[str] = Field(default_factory=list)
    target_bars: list[int] = Field(default_factory=list)
    preserve_harmony: bool = True
    temperature: float = Field(default=1.05, ge=0.1, le=2.0)


class Blueprint(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    schema_version: Literal["1.1"] = "1.1"
    meta: MetaSpec
    global_: GlobalSpec = Field(..., alias="global")
    bars: list[BarSpec] = Field(..., min_length=1)
    tracks: list[TrackSpec] = Field(..., min_length=1)
    mutation: MutationSpec = Field(default_factory=MutationSpec)

    @model_validator(mode="after")
    def validate_cross_fields(self) -> Blueprint:
        num_bars = self.global_.num_bars
        expected_indices = list(range(1, num_bars + 1))
        actual_indices = [b.bar_index for b in self.bars]
        if actual_indices != expected_indices:
            raise ValueError(
                f"bars must be contiguous 1..{num_bars} in order; got {actual_indices}."
            )

        max_beat_exclusive = float(self.global_.time_signature.numerator + 1)
        for bar in self.bars:
            for chord in bar.chords:
                if not (1.0 <= chord.beat < max_beat_exclusive):
                    raise ValueError(
                        f"Chord '{chord.symbol}' in bar {bar.bar_index} has beat={chord.beat}, "
                        f"expected 1.0 <= beat < {max_beat_exclusive} (denominator pulses)."
                    )

        track_ids = [t.id for t in self.tracks]
        if len(track_ids) != len(set(track_ids)):
            raise ValueError(f"Duplicate track IDs found: {track_ids}.")

        track_id_set = set(track_ids)
        for tid in self.mutation.target_tracks:
            if tid not in track_id_set:
                raise ValueError(f"mutation.target_tracks contains unknown track '{tid}'.")

        for bidx in self.mutation.target_bars:
            if not (1 <= bidx <= num_bars):
                raise ValueError(
                    f"mutation.target_bars contains out-of-range bar {bidx} (valid: 1..{num_bars})."
                )

        return self

    def to_json_dict(self) -> dict:
        return self.model_dump(by_alias=True)
