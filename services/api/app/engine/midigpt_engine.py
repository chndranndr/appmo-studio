from __future__ import annotations

import importlib.util
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from symusic import Score

from app.config import settings
from app.engine.base import RawGeneration, SymbolicEngine
from app.engine.gpu_runtime import gpu_inference_context, probe_gpu_status
from app.engine.skeleton import get_bar_pitch_class_masks
from app.schemas.blueprint import Blueprint

logger = logging.getLogger(__name__)


def _coerce_to_score(raw_output: Any) -> Score:
    """Normalize a MIDI-GPT output (midigpt.Score, symusic.Score, bytes, or path) into symusic.Score."""
    if isinstance(raw_output, Score):
        return raw_output.copy()
    if isinstance(raw_output, (bytes, bytearray)):
        return Score.from_midi(bytes(raw_output))
    if isinstance(raw_output, (str, Path)):
        return Score(str(raw_output))
    if hasattr(raw_output, "to_midi"):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir) / "midigpt_out.mid"
            raw_output.to_midi(str(tmp_path))
            return Score(str(tmp_path))
    if hasattr(raw_output, "dump_midi"):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir) / "midigpt_out.mid"
            raw_output.dump_midi(str(tmp_path))
            return Score(str(tmp_path))
    raise TypeError(f"Unsupported MIDI-GPT output type: {type(raw_output).__name__}")


def _build_track_specs(blueprint: Blueprint) -> list[dict[str, Any]]:
    return [
        {
            "id": tr.id,
            "role": tr.role,
            "gm_program": tr.gm_program,
            "is_drum": tr.is_drum,
            "density": tr.density,
            "polyphony": tr.polyphony,
            "locked": tr.locked,
        }
        for tr in blueprint.tracks
    ]


def _build_empty_midigpt_score(blueprint: Blueprint) -> Any:
    """Build an empty multi-track midigpt.Score skeleton matching the Blueprint's tracks & bars."""
    import midigpt  # type: ignore[import-not-found]

    num_bars = blueprint.global_.num_bars
    ts = blueprint.global_.time_signature
    tempo_us = round(60_000_000 / max(blueprint.global_.tempo_bpm, 20.0))
    tracks = []
    for tr in blueprint.tracks:
        bars = [
            midigpt.Bar(
                notes=[],
                ts_numerator=ts.numerator,
                ts_denominator=ts.denominator,
                beat_length=float(ts.numerator * (4.0 / ts.denominator)),
            )
            for _ in range(num_bars)
        ]
        tracks.append(
            midigpt.Track(
                bars=bars,
                instrument=0 if tr.is_drum else int(tr.gm_program or 0),
                track_type="drum" if tr.is_drum else "melodic",
            )
        )
    return midigpt.Score(tracks=tracks, resolution=480, tempo=tempo_us)


def _run_midigpt_session(
    engine: Any,
    seed_score: Any,
    *,
    track_prompts: list[Any],
    num_bars: int,
    temperature: float,
    seed: int,
    bars_per_step: int = 1,
    novelty_check: bool = True,
) -> Score:
    """Execute a real midigpt.inference.SamplingSession and convert output to symusic.Score."""
    from midigpt.inference import GenerationRequest, InferenceConfig  # type: ignore[import-not-found]

    model_dim = 4 if num_bars <= 4 else 8
    cfg = InferenceConfig(
        temperature=float(temperature),
        temperature_escalation=1.15,
        seed=int(seed),
        model_dim=model_dim,
        bars_per_step=max(1, min(int(bars_per_step), model_dim)),
        max_attempts=5,
        silence_check=True,
        novelty_check=novelty_check,
    )
    req = GenerationRequest(tracks=track_prompts, config=cfg)
    session = engine.session(seed_score, req)
    result = session.run()
    return _coerce_to_score(result)


class MidiGptEngine(SymbolicEngine):
    """Adapter for Metacreation-Lab/MIDI-GPT (4/4 expressive multi-track & bar/track infilling).

    Uses the official ``midigpt`` package (``InferenceEngine.from_pretrained`` + ``SamplingSession``).
    Pre-trained weights are 4/4-oriented; odd meters are automatically routed away by
    ``supports_blueprint()``.
    """

    name = "midigpt"

    def __init__(
        self,
        checkpoint: str | None = None,
        hf_token: str | None = None,
        backend: Any | None = None,
    ) -> None:
        self.checkpoint = checkpoint or settings.midigpt_checkpoint
        self._explicit_hf_token = hf_token
        self._engine = backend

    def _resolve_hf_token(self) -> str | None:
        return self._explicit_hf_token or os.getenv("HF_TOKEN") or settings.hf_token

    def set_checkpoint(self, checkpoint: str) -> None:
        """Update MIDI-GPT checkpoint name at runtime and unload any previous instance."""
        cleaned = checkpoint.strip()
        if cleaned:
            self.checkpoint = cleaned
            self._engine = None

    def is_available(self) -> bool:
        if self._engine is not None:
            return True
        has_pkg = importlib.util.find_spec("midigpt") is not None
        has_token = bool(self._resolve_hf_token())
        return has_pkg and has_token

    def supports_blueprint(self, blueprint: Blueprint) -> bool:
        ts = blueprint.global_.time_signature
        # Pre-trained MIDI-GPT checkpoints are 4/4-oriented
        return ts.numerator == 4 and ts.denominator == 4

    def _ensure_loaded(self) -> Any:
        if self._engine is not None:
            return self._engine
        if not self.is_available():
            raise RuntimeError(
                "MidiGptEngine requires the 'midigpt' package and HF_TOKEN for gated weights."
            )
        os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
        from midigpt.inference import InferenceEngine  # type: ignore[import-not-found]

        token = self._resolve_hf_token()
        gpu = probe_gpu_status()
        self._engine = InferenceEngine.from_pretrained(
            self.checkpoint,
            device=gpu.resolved_device,
            token=token,
        )
        return self._engine

    def generate(self, blueprint: Blueprint, num_candidates: int = 3) -> list[RawGeneration]:
        if not self.supports_blueprint(blueprint):
            raise ValueError(
                "MidiGptEngine only supports 4/4 time signatures; route odd meters to midirwkv/hybrid."
            )
        engine = self._ensure_loaded()
        pc_masks = get_bar_pitch_class_masks(blueprint)
        ordered_pc_sets = [sorted(mask) for _, mask in sorted(pc_masks.items())]
        track_specs = _build_track_specs(blueprint)
        base_seed = (
            blueprint.mutation.seed
            if blueprint.mutation.seed is not None
            else blueprint.meta.seed
        )
        all_bars = list(range(blueprint.global_.num_bars))

        results: list[RawGeneration] = []
        with gpu_inference_context() as telemetry:
            if hasattr(engine, "session"):
                from midigpt.inference import TrackPrompt  # type: ignore[import-not-found]

                for idx in range(num_candidates):
                    seed = base_seed + idx * 101
                    seed_score = _build_empty_midigpt_score(blueprint)
                    prompts = [
                        TrackPrompt(id=t_idx, bars=all_bars, autoregressive=True)
                        for t_idx in range(len(blueprint.tracks))
                    ]
                    score = _run_midigpt_session(
                        engine,
                        seed_score,
                        track_prompts=prompts,
                        num_bars=blueprint.global_.num_bars,
                        temperature=blueprint.mutation.temperature,
                        seed=seed,
                    )
                    results.append(RawGeneration(score=score, seed=seed, engine_used=self.name))
            else:
                # Injectable / custom backend path
                for idx in range(num_candidates):
                    seed = base_seed + idx * 101
                    raw_out = engine.generate(
                        num_bars=blueprint.global_.num_bars,
                        tempo_bpm=blueprint.global_.tempo_bpm,
                        tracks=track_specs,
                        pitch_class_sets=ordered_pc_sets,
                        temperature=blueprint.mutation.temperature,
                        seed=seed,
                    )
                    score = _coerce_to_score(raw_out)
                    results.append(RawGeneration(score=score, seed=seed, engine_used=self.name))

        logger.info(
            "MidiGptEngine.generate completed (%d candidates, device=%s, dtype=%s, peak_vram=%.3fGB, %.2fs)",
            len(results),
            telemetry.device,
            telemetry.dtype,
            telemetry.peak_vram_gb,
            telemetry.latency_s,
        )
        return results

    def mutate(self, parent_score: Score, blueprint: Blueprint) -> RawGeneration:
        if not self.supports_blueprint(blueprint):
            raise ValueError(
                "MidiGptEngine only supports 4/4 time signatures; route odd meters to midirwkv/hybrid."
            )
        engine = self._ensure_loaded()
        pc_masks = get_bar_pitch_class_masks(blueprint)
        ordered_pc_sets = [sorted(mask) for _, mask in sorted(pc_masks.items())]
        track_specs = _build_track_specs(blueprint)

        mut = blueprint.mutation
        target_tracks = mut.target_tracks or [t.id for t in blueprint.tracks if not t.locked]
        target_bars = mut.target_bars or list(range(blueprint.global_.num_bars))
        seed = mut.seed if mut.seed is not None else blueprint.meta.seed

        with gpu_inference_context() as telemetry:
            if hasattr(engine, "session"):
                import midigpt  # type: ignore[import-not-found]
                from midigpt.inference import TrackPrompt  # type: ignore[import-not-found]

                mg_score = midigpt.Score.from_bytes(parent_score.dumps_midi())
                target_set = set(target_tracks)
                prompts = [
                    TrackPrompt(
                        id=t_idx,
                        bars=list(target_bars),
                        autoregressive=False,
                    )
                    for t_idx, tr in enumerate(blueprint.tracks)
                    if tr.id in target_set and t_idx < len(mg_score.tracks)
                ]
                if not prompts and len(mg_score.tracks) > 0:
                    prompts = [TrackPrompt(id=0, bars=list(target_bars), autoregressive=False)]
                score = _run_midigpt_session(
                    engine,
                    mg_score,
                    track_prompts=prompts,
                    num_bars=blueprint.global_.num_bars,
                    temperature=mut.temperature,
                    seed=seed,
                    bars_per_step=len(target_bars),
                    novelty_check=False,
                )
            else:
                infill_fn = getattr(engine, "infill", None) or engine.generate
                raw_out = infill_fn(
                    parent_midi=parent_score.dumps_midi(),
                    num_bars=blueprint.global_.num_bars,
                    tempo_bpm=blueprint.global_.tempo_bpm,
                    tracks=track_specs,
                    target_tracks=target_tracks,
                    target_bars=target_bars,
                    pitch_class_sets=ordered_pc_sets,
                    temperature=mut.temperature,
                    seed=seed,
                )
                score = _coerce_to_score(raw_out)

        logger.info(
            "MidiGptEngine.mutate completed (device=%s, dtype=%s, peak_vram=%.3fGB, %.2fs)",
            telemetry.device,
            telemetry.dtype,
            telemetry.peak_vram_gb,
            telemetry.latency_s,
        )
        return RawGeneration(score=score, seed=seed, engine_used=self.name)
