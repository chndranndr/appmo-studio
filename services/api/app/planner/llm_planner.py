from __future__ import annotations

import logging
import random
from typing import Literal

from pydantic import BaseModel, Field

from app.config import settings
from app.engine.skeleton import MODE_INTERVALS, NOTE_TO_PC
from app.planner.anti_cliche import (
    PC_TO_NAME,
    AntiClicheReport,
    apply_harmonic_upgrade,
    evaluate_blueprint_cliche,
)
from app.schemas.blueprint import (
    BarSpec,
    Blueprint,
    ChordEvent,
    GlobalSpec,
    KeyRoot,
    MetaSpec,
    ModeName,
    TimeSignatureSpec,
    TrackSpec,
)

logger = logging.getLogger(__name__)


class PlanRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=1000)
    key_root: KeyRoot = "D"
    mode: ModeName = "dorian"
    numerator: int = Field(default=7, ge=2, le=16)
    denominator: Literal[2, 4, 8, 16] = 8
    grouping: list[int] | None = None
    tempo_bpm: float = Field(default=108.0, ge=40.0, le=240.0)
    num_bars: int = Field(default=8, ge=4, le=16)
    harmonic_spice: float = Field(default=0.75, ge=0.0, le=1.0)
    seamless_loop: bool = True
    swing: float = Field(default=0.08, ge=0.0, le=0.5)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)


class PlanResponse(BaseModel):
    blueprint: Blueprint
    anti_cliche: AntiClicheReport
    planner_source: Literal["openai", "ollama", "theory_fallback"]


def default_grouping_for(numerator: int, denominator: int) -> list[int]:
    presets: dict[tuple[int, int], list[int]] = {
        (4, 4): [4],
        (3, 4): [3],
        (6, 8): [3, 3],
        (5, 4): [3, 2],
        (5, 8): [3, 2],
        (7, 8): [2, 2, 3],
        (7, 4): [2, 2, 3],
        (9, 8): [2, 2, 2, 3],
    }
    if (numerator, denominator) in presets:
        return presets[(numerator, denominator)]
    # Generic grouping in 2s and 3s
    groups: list[int] = []
    rem = numerator
    while rem > 0:
        if rem == 3:
            groups.append(3)
            rem = 0
        elif rem == 2:
            groups.append(2)
            rem = 0
        elif rem == 1:
            groups[-1] += 1
            rem = 0
        else:
            groups.append(2)
            rem -= 2
    return groups


def _default_tracks(prompt: str) -> list[TrackSpec]:
    p = prompt.lower()
    is_chiptune = any(w in p for w in ("chiptune", "8-bit", "retro", "pixel", "nes"))
    is_piano = any(w in p for w in ("piano", "felt", "ambient", "forest", "melancholic"))

    pad_prog = 81 if is_chiptune else (0 if is_piano else 88)
    lead_prog = 80 if is_chiptune else (4 if is_piano else 11)
    bass_prog = 38 if is_chiptune else 33

    return [
        TrackSpec(
            id="chords",
            role="pad_chords",
            active_layers=["calm", "exploration", "combat"],
            gm_program=pad_prog,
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
            gm_program=bass_prog,
            is_drum=False,
            pitch_range=(28, 52),
            density=0.45,
            polyphony=1,
            locked=False,
        ),
        TrackSpec(
            id="melody",
            role="lead_motif",
            active_layers=["exploration", "combat"],
            gm_program=lead_prog,
            is_drum=False,
            pitch_range=(62, 86),
            density=0.55,
            polyphony=1,
            locked=False,
        ),
        TrackSpec(
            id="drums",
            role="percussion",
            active_layers=["combat"],
            gm_program=None,
            is_drum=True,
            pitch_range=(36, 60),
            density=0.62,
            polyphony=3,
            locked=False,
        ),
    ]


def _build_theory_fallback_blueprint(req: PlanRequest, seed: int) -> Blueprint:
    """Deterministic music-theory planner when OpenAI API key is absent or unavailable."""
    rng = random.Random(seed)
    grouping = req.grouping or default_grouping_for(req.numerator, req.denominator)
    ts = TimeSignatureSpec(
        numerator=req.numerator,
        denominator=req.denominator,
        grouping=grouping,
        pulse_unit="denominator",
    )

    root_pc = NOTE_TO_PC[req.key_root]
    mode_ivs = MODE_INTERVALS[req.mode]
    spicy = req.harmonic_spice >= 0.5

    def chord_on_degree(deg_idx: int, force_color: str | None = None) -> str:
        iv = mode_ivs[deg_idx % len(mode_ivs)]
        third_iv = (mode_ivs[(deg_idx + 2) % len(mode_ivs)] - iv) % 12
        fifth_iv = (mode_ivs[(deg_idx + 4) % len(mode_ivs)] - iv) % 12
        sev_iv = (mode_ivs[(deg_idx + 6) % len(mode_ivs)] - iv) % 12
        name = PC_TO_NAME[(root_pc + iv) % 12]
        if force_color:
            return f"{name}{force_color}"
        if fifth_iv == 6:
            return f"{name}m7b5"
        if third_iv == 3:
            return f"{name}m9" if spicy else f"{name}m7"
        if sev_iv == 11:
            return f"{name}maj7#11" if (spicy and deg_idx in (3, 5)) else (f"{name}maj9" if spicy else f"{name}maj7")
        return f"{name}13" if spicy else f"{name}7"

    # Non-cliché modal progressions (0-indexed scale degrees)
    progressions = [
        [(0, 3), (2, 1), (0, 6), (5, 4)],
        [(0, 6), (3, 4), (1, 5), (3, 4)],
        [(0, 1), (5, 3), (2, 6), (5, 4)],
    ]
    prog = rng.choice(progressions)

    # Secondary chord beat aligns with the last group downbeat
    second_beat = float(1 + sum(grouping[:-1])) if len(grouping) > 1 else float(max(2, (req.numerator // 2) + 1))
    if second_beat >= req.numerator + 1:
        second_beat = 1.0

    bars: list[BarSpec] = []
    for i in range(req.num_bars):
        d1, d2 = prog[i % len(prog)]
        c1 = chord_on_degree(d1)
        c2 = chord_on_degree(d2)
        is_last = i == req.num_bars - 1
        cadence = None
        if is_last and req.seamless_loop:
            # Borrowed bVI or bVII into altered dominant turnaround
            pre_pc = (root_pc + 8) % 12 if spicy else (root_pc + 10) % 12
            dom_pc = (root_pc + 7) % 12
            c1 = f"{PC_TO_NAME[pre_pc]}maj7#11" if spicy else f"{PC_TO_NAME[pre_pc]}maj7"
            c2 = f"{PC_TO_NAME[dom_pc]}7alt" if spicy else f"{PC_TO_NAME[dom_pc]}7sus4"
            cadence = "loop_turnaround"
        elif i == (req.num_bars // 2) - 1:
            cadence = "half_cadence"

        chords = [ChordEvent(beat=1.0, symbol=c1)]
        if second_beat > 1.0:
            chords.append(ChordEvent(beat=second_beat, symbol=c2))

        tension = round(0.32 + 0.52 * (i / max(1, req.num_bars - 1)), 2)
        bars.append(
            BarSpec(
                bar_index=i + 1,
                section="motif_a" if i < req.num_bars // 2 else "motif_b",
                chords=chords,
                tension=min(0.95, tension),
                cadence_hint=cadence,
            )
        )

    tags = [w.strip(",.!?").lower() for w in req.prompt.split() if len(w.strip(",.!?")) > 3][:4]
    return Blueprint(
        schema_version="1.1",
        meta=MetaSpec(prompt=req.prompt, seed=seed, tags=tags or ["indie", req.mode]),
        global_=GlobalSpec(
            tempo_bpm=req.tempo_bpm,
            time_signature=ts,
            key_root=req.key_root,
            mode=req.mode,
            num_bars=req.num_bars,
            seamless_loop=req.seamless_loop,
            harmonic_spice=req.harmonic_spice,
            swing=req.swing,
        ),
        bars=bars,
        tracks=_default_tracks(req.prompt),
    )


def _build_planner_prompts(
    req: PlanRequest, seed: int, avoid_patterns: list[str] | None = None
) -> tuple[str, str]:
    grouping = req.grouping or default_grouping_for(req.numerator, req.denominator)
    avoid_clause = ""
    if avoid_patterns:
        avoid_clause = (
            f"\nCRITICAL: Avoid these cliché progressions completely: {', '.join(avoid_patterns)}. "
            "Use modal interchange, chromatic mediants, or extended jazz/indie harmony instead."
        )

    system_prompt = (
        "You are an expert indie music producer, jazz/modal harmony arranger, and indie game composer. "
        "Translate the user's musical prompt and constraints into a strictly valid APPMO Studio Blueprint v1.1 JSON.\n"
        "Rules:\n"
        f"1. bars MUST have exactly {req.num_bars} contiguous entries with bar_index 1..{req.num_bars}.\n"
        f"2. global.time_signature MUST be {req.numerator}/{req.denominator} with grouping {grouping} and pulse_unit='denominator'.\n"
        f"3. Every chord beat MUST satisfy 1.0 <= beat < {req.numerator + 1}.0 (1-indexed denominator pulses).\n"
        f"4. Include exactly 4 tracks with ids: 'chords' (role='pad_chords'), 'bass' (role='bass'), "
        "'melody' (role='lead_motif'), and 'drums' (role='percussion', is_drum=true, gm_program=null).\n"
        "5. Use cumulative active_layers: chords=['calm','exploration','combat'], bass=['exploration','combat'], "
        "melody=['exploration','combat'], drums=['combat'].\n"
        f"6. Harmonic spice is {req.harmonic_spice:.2f} (0=diatonic triads, 1=rich extended chords like maj9, m9, maj7#11, 13, 7alt, modal interchange).\n"
        f"7. If seamless_loop={req.seamless_loop}, set cadence_hint='loop_turnaround' on the final bar with a smooth harmonic turnaround back to bar 1."
        f"{avoid_clause}"
    )

    user_prompt = (
        f"Prompt: {req.prompt}\n"
        f"Key/Mode: {req.key_root} {req.mode}\n"
        f"Tempo: {req.tempo_bpm} BPM | Meter: {req.numerator}/{req.denominator} (grouping {grouping})\n"
        f"Bars: {req.num_bars} | Harmonic Spice: {req.harmonic_spice} | Seamless Loop: {req.seamless_loop} | Seed: {seed}"
    )
    return system_prompt, user_prompt


def _call_openai_planner(req: PlanRequest, seed: int, avoid_patterns: list[str] | None = None) -> Blueprint:
    """Call OpenAI Chat Completions with Native Structured Outputs directly into Blueprint v1.1."""
    from openai import OpenAI

    client_kwargs: dict = {"api_key": settings.openai_api_key}
    if settings.openai_base_url:
        client_kwargs["base_url"] = settings.openai_base_url
    client = OpenAI(**client_kwargs)

    system_prompt, user_prompt = _build_planner_prompts(req, seed=seed, avoid_patterns=avoid_patterns)
    completion = client.beta.chat.completions.parse(
        model=settings.openai_model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format=Blueprint,
        temperature=0.85,
    )
    parsed = completion.choices[0].message.parsed
    if parsed is None:
        raise ValueError("OpenAI Structured Output returned empty Blueprint.")
    parsed.meta.seed = seed
    parsed.meta.prompt = req.prompt
    return parsed


def _call_ollama_planner(req: PlanRequest, seed: int, avoid_patterns: list[str] | None = None) -> Blueprint:
    """Optional local Ollama 3B-4B quantized planner using JSON Schema structured output."""
    import httpx

    system_prompt, user_prompt = _build_planner_prompts(req, seed=seed, avoid_patterns=avoid_patterns)
    url = f"{settings.ollama_base_url.rstrip('/')}/api/chat"
    resp = httpx.post(
        url,
        json={
            "model": settings.ollama_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "format": Blueprint.model_json_schema(),
            "stream": False,
            "options": {"temperature": 0.8},
        },
        timeout=45.0,
    )
    resp.raise_for_status()
    content = resp.json().get("message", {}).get("content", "")
    if not content:
        raise ValueError("Ollama planner returned empty content.")
    parsed = Blueprint.model_validate_json(content)
    parsed.meta.seed = seed
    parsed.meta.prompt = req.prompt
    return parsed


def plan_blueprint(req: PlanRequest) -> PlanResponse:
    """Run Stage 1 Blueprint Planner (OpenAI / Ollama Structured Outputs -> Anti-Cliché -> Fallback)."""
    seed = req.seed if req.seed is not None else random.randint(1000, 999_999)
    provider = settings.llm_provider.lower()
    use_openai = provider == "openai" and bool(settings.openai_api_key)
    use_ollama = provider == "ollama"

    planner_source: Literal["openai", "ollama", "theory_fallback"] = "theory_fallback"
    blueprint: Blueprint

    if use_openai or use_ollama:
        caller = _call_openai_planner if use_openai else _call_ollama_planner
        target_source: Literal["openai", "ollama"] = "openai" if use_openai else "ollama"
        try:
            blueprint = caller(req, seed=seed)
            planner_source = target_source
            report = evaluate_blueprint_cliche(blueprint)
            if report.is_cliche and req.harmonic_spice >= 0.5:
                logger.info("Anti-cliché triggered retry for patterns: %s", report.matched_patterns)
                blueprint = caller(
                    req,
                    seed=seed,
                    avoid_patterns=report.matched_patterns or ["plain triads"],
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("%s planner failed (%s); falling back to theory planner.", target_source, exc)
            blueprint = _build_theory_fallback_blueprint(req, seed=seed)
            planner_source = "theory_fallback"
    else:
        blueprint = _build_theory_fallback_blueprint(req, seed=seed)

    report = evaluate_blueprint_cliche(blueprint)
    if report.is_cliche and req.harmonic_spice >= 0.5:
        blueprint = apply_harmonic_upgrade(blueprint)
        report = evaluate_blueprint_cliche(blueprint)
        report.applied_upgrade = True

    return PlanResponse(
        blueprint=blueprint,
        anti_cliche=report,
        planner_source=planner_source,
    )
