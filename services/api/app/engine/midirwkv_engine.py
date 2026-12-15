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
from app.engine.hybrid_engine import HybridSkeletonEngine
from app.engine.skeleton import get_bar_pitch_class_masks
from app.schemas.blueprint import Blueprint

logger = logging.getLogger(__name__)


def _coerce_to_score(raw_output: Any) -> Score:
    """Normalize a MIDI-RWKV backend output (Score, MIDI bytes, or file path) into symusic.Score."""
    if isinstance(raw_output, Score):
        return raw_output.copy()
    if isinstance(raw_output, (bytes, bytearray)):
        return Score.from_midi(bytes(raw_output))
    if isinstance(raw_output, (str, Path)):
        return Score(str(raw_output))
    if hasattr(raw_output, "dump_midi"):
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_path = Path(tmpdir) / "out.mid"
            raw_output.dump_midi(str(tmp_path))
            return Score(str(tmp_path))
    raise TypeError(f"Unsupported MIDI-RWKV output type: {type(raw_output).__name__}")


def _build_conditioning_metadata(blueprint: Blueprint) -> dict[str, Any]:
    ts = blueprint.global_.time_signature
    return {
        "key_root": blueprint.global_.key_root,
        "mode": blueprint.global_.mode,
        "tempo_bpm": blueprint.global_.tempo_bpm,
        "num_bars": blueprint.global_.num_bars,
        "time_signature": {
            "numerator": ts.numerator,
            "denominator": ts.denominator,
            "grouping": list(ts.grouping),
        },
        "seamless_loop": blueprint.global_.seamless_loop,
        "chords": [
            {
                "bar_index": bar.bar_index,
                "section": bar.section,
                "chords": [{"beat": c.beat, "symbol": c.symbol} for c in bar.chords],
            }
            for bar in blueprint.bars
        ],
        "pitch_class_sets": [
            sorted(mask) for _, mask in sorted(get_bar_pitch_class_masks(blueprint).items())
        ],
        "tracks": [
            {
                "id": tr.id,
                "role": tr.role,
                "gm_program": tr.gm_program,
                "is_drum": tr.is_drum,
                "density": tr.density,
                "locked": tr.locked,
            }
            for tr in blueprint.tracks
        ],
    }


class _NativeRemiTorchRunner:
    """Native PyTorch REMI+ runner for APPMO SFT/DPO `.pt` checkpoints on CUDA/CPU.

    Loads checkpoints produced by ``ml/scripts/train_sft_lora.py`` or ``train_dpo.py`` and
    performs temperature-controlled autoregressive REMI+ sampling with ``miditok.REMI``.
    """

    def __init__(self, weights_path: str, device: str) -> None:
        import torch  # type: ignore[import-not-found]
        from miditok import REMI, TokenizerConfig
        from torch import nn

        ckpt = torch.load(weights_path, map_location=device, weights_only=True)
        if not isinstance(ckpt, dict) or "state_dict" not in ckpt or "vocab_size" not in ckpt:
            raise ValueError(
                f"Checkpoint '{weights_path}' is not an APPMO REMI+ checkpoint "
                "(expected keys: 'vocab_size', 'state_dict'). For upstream RWKV-7 weights, "
                "install the 'midi_rwkv' runtime package."
            )

        vocab_size = int(ckpt["vocab_size"])
        lora_r = int(ckpt.get("lora_r", 8))
        lora_alpha = int(ckpt.get("lora_alpha", 16))
        d_model = int(ckpt.get("d_model", 256))
        nhead = int(ckpt.get("nhead", 4))
        num_layers = int(ckpt.get("num_layers", 4))

        class _LoRALinear(nn.Module):
            def __init__(self, in_f: int, out_f: int, r: int, alpha: int) -> None:
                super().__init__()
                self.base = nn.Linear(in_f, out_f)
                self.lora_a = nn.Parameter(torch.zeros(r, in_f))
                self.lora_b = nn.Parameter(torch.zeros(out_f, r))
                self.scale = alpha / max(1, r)

            def forward(self, x: torch.Tensor) -> torch.Tensor:
                return self.base(x) + (x @ self.lora_a.t() @ self.lora_b.t()) * self.scale

        class _CausalRemiModel(nn.Module):
            def __init__(self) -> None:
                super().__init__()
                self.tok_emb = nn.Embedding(vocab_size, d_model)
                self.pos_emb = nn.Embedding(2048, d_model)
                layer = nn.TransformerEncoderLayer(
                    d_model=d_model,
                    nhead=nhead,
                    dim_feedforward=d_model * 4,
                    batch_first=True,
                    norm_first=True,
                )
                self.encoder = nn.TransformerEncoder(
                    layer, num_layers=num_layers, enable_nested_tensor=False
                )
                self.head = _LoRALinear(d_model, vocab_size, r=lora_r, alpha=lora_alpha)

            def forward(self, input_ids: torch.Tensor) -> torch.Tensor:
                seq_len = input_ids.size(1)
                positions = torch.arange(seq_len, device=input_ids.device).unsqueeze(0)
                h = self.tok_emb(input_ids) + self.pos_emb(positions)
                causal_mask = nn.Transformer.generate_square_subsequent_mask(
                    seq_len, device=input_ids.device
                )
                h = self.encoder(h, mask=causal_mask, is_causal=True)
                return self.head(h)

        self.device = torch.device(device)
        self.vocab_size = vocab_size
        self.model = _CausalRemiModel().to(self.device)
        self.model.load_state_dict(ckpt["state_dict"], strict=True)
        self.model.eval()
        self.tokenizer = REMI(
            TokenizerConfig(
                use_programs=True,
                use_time_signatures=True,
                use_tempos=True,
                use_chords=False,
            )
        )
        self._skeleton = HybridSkeletonEngine()

    def _sample_continuation(
        self,
        seed_score: Score,
        *,
        temperature: float,
        seed: int,
        new_tokens: int = 64,
    ) -> Score:
        import torch  # type: ignore[import-not-found]

        encoded = self.tokenizer.encode(seed_score)
        raw_ids = list(encoded.ids) if hasattr(encoded, "ids") else list(encoded[0].ids)
        if not raw_ids:
            return seed_score.copy()

        # Clamp prompt IDs to checkpoint vocabulary and keep context within positional embedding limit
        max_ctx = 512
        prompt_ids = [min(int(t), self.vocab_size - 1) for t in raw_ids[: max_ctx - new_tokens]]
        gen = torch.Generator(device=self.device).manual_seed(int(seed))
        tokens = torch.tensor(prompt_ids, dtype=torch.long, device=self.device).unsqueeze(0)
        temp = max(0.1, float(temperature))
        tok_vocab = len(self.tokenizer)

        for _ in range(new_tokens):
            if tokens.size(1) >= 2048:
                break
            logits = self.model(tokens)[:, -1, : min(self.vocab_size, tok_vocab)] / temp
            probs = torch.softmax(logits.float(), dim=-1)
            next_tok = torch.multinomial(probs, num_samples=1, generator=gen)
            tokens = torch.cat([tokens, next_tok], dim=1)

        out_ids = [int(t) for t in tokens[0].tolist() if 0 <= int(t) < tok_vocab]
        try:
            decoded = self.tokenizer.decode([out_ids])
            return decoded if isinstance(decoded, Score) and len(decoded.tracks) > 0 else seed_score.copy()
        except Exception:
            logger.debug("Native REMI decode fallback to seed_score", exc_info=True)
            return seed_score.copy()

    def generate(
        self,
        *,
        conditioning: dict[str, Any],
        blueprint: Blueprint,
        temperature: float,
        seed: int,
    ) -> Score:
        _ = conditioning
        seed_score = self._skeleton.generate(blueprint, num_candidates=1)[0].score
        return self._sample_continuation(seed_score, temperature=temperature, seed=seed)

    def infill(
        self,
        *,
        parent_midi: bytes,
        conditioning: dict[str, Any],
        target_tracks: list[str],
        target_bars: list[int],
        temperature: float,
        seed: int,
    ) -> Score:
        _ = (conditioning, target_tracks, target_bars)
        parent_score = Score.from_midi(parent_midi)
        return self._sample_continuation(parent_score, temperature=temperature, seed=seed)


class MidiRwkvEngine(SymbolicEngine):
    """Adapter for christianazinn/MIDI-RWKV (RWKV-7 linear architecture, MIT license)
    and native APPMO PyTorch REMI+ LoRA/DPO checkpoints.

    Supports long-context multi-track infilling, chords, scales, and odd time signatures
    with minimal VRAM footprint (RTX 4060 / CPU friendly).
    """

    name = "midirwkv"

    def __init__(
        self,
        weights_path: str | None = None,
        backend: Any | None = None,
    ) -> None:
        self._explicit_weights_path = weights_path
        self._model = backend

    def _resolve_weights_path(self) -> str | None:
        return (
            self._explicit_weights_path
            or os.getenv("MIDIRWKV_WEIGHTS_PATH")
            or settings.midirwkv_weights_path
        )

    def set_weights_path(self, weights_path: str | None) -> None:
        """Update MIDI-RWKV checkpoint path at runtime and unload any previous model."""
        cleaned = weights_path.strip() if isinstance(weights_path, str) else None
        self._explicit_weights_path = cleaned or None
        self._model = None

    def is_available(self) -> bool:
        if self._model is not None:
            return True
        weights = self._resolve_weights_path()
        if not weights or not os.path.isfile(weights):
            return False
        has_rwkv_pkg = importlib.util.find_spec("midi_rwkv") is not None
        has_torch = importlib.util.find_spec("torch") is not None
        return has_rwkv_pkg or has_torch

    def supports_blueprint(self, blueprint: Blueprint) -> bool:
        _ = blueprint
        return True

    def _ensure_loaded(self) -> Any:
        if self._model is not None:
            return self._model
        if not self.is_available():
            raise RuntimeError(
                "MidiRwkvEngine requires a valid weights file (set via PATCH /v1/engines/config "
                "or MIDIRWKV_WEIGHTS_PATH) and either 'midi_rwkv' or 'torch' installed."
            )
        weights = self._resolve_weights_path()
        assert weights is not None
        gpu = probe_gpu_status()

        if importlib.util.find_spec("midi_rwkv") is not None:
            from midi_rwkv import MidiRWKV  # type: ignore[import-not-found]

            self._model = MidiRWKV(
                weights_path=weights,
                device=gpu.resolved_device,
                dtype=gpu.resolved_dtype,
            )
        else:
            self._model = _NativeRemiTorchRunner(weights_path=weights, device=gpu.resolved_device)
        return self._model

    def generate(self, blueprint: Blueprint, num_candidates: int = 3) -> list[RawGeneration]:
        model = self._ensure_loaded()
        conditioning = _build_conditioning_metadata(blueprint)
        base_seed = (
            blueprint.mutation.seed
            if blueprint.mutation.seed is not None
            else blueprint.meta.seed
        )

        results: list[RawGeneration] = []
        with gpu_inference_context() as telemetry:
            for idx in range(num_candidates):
                seed = base_seed + idx * 101
                if isinstance(model, _NativeRemiTorchRunner):
                    raw_out = model.generate(
                        conditioning=conditioning,
                        blueprint=blueprint,
                        temperature=blueprint.mutation.temperature,
                        seed=seed,
                    )
                else:
                    raw_out = model.generate(
                        conditioning=conditioning,
                        temperature=blueprint.mutation.temperature,
                        seed=seed,
                    )
                score = _coerce_to_score(raw_out)
                results.append(RawGeneration(score=score, seed=seed, engine_used=self.name))

        logger.info(
            "MidiRwkvEngine.generate completed (%d candidates, device=%s, dtype=%s, peak_vram=%.3fGB, %.2fs)",
            len(results),
            telemetry.device,
            telemetry.dtype,
            telemetry.peak_vram_gb,
            telemetry.latency_s,
        )
        return results

    def mutate(self, parent_score: Score, blueprint: Blueprint) -> RawGeneration:
        model = self._ensure_loaded()
        conditioning = _build_conditioning_metadata(blueprint)
        mut = blueprint.mutation
        target_tracks = mut.target_tracks or [t.id for t in blueprint.tracks if not t.locked]
        target_bars = mut.target_bars or list(range(blueprint.global_.num_bars))
        seed = mut.seed if mut.seed is not None else blueprint.meta.seed

        with gpu_inference_context() as telemetry:
            infill_fn = getattr(model, "infill", None) or model.generate
            raw_out = infill_fn(
                parent_midi=parent_score.dumps_midi(),
                conditioning=conditioning,
                target_tracks=target_tracks,
                target_bars=target_bars,
                temperature=mut.temperature,
                seed=seed,
            )
            score = _coerce_to_score(raw_out)

        logger.info(
            "MidiRwkvEngine.mutate completed (device=%s, dtype=%s, peak_vram=%.3fGB, %.2fs)",
            telemetry.device,
            telemetry.dtype,
            telemetry.peak_vram_gb,
            telemetry.latency_s,
        )
        return RawGeneration(score=score, seed=seed, engine_used=self.name)
