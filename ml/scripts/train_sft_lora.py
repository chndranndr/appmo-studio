"""Commercial-Safe SFT LoRA Fine-Tuning Script (Phase 3 / V1).

Reads `ml/configs/lora_rtx4060.yaml` and tokenized REMI+ commercial data from
`ml/data/commercial/`, enforces `audit_license.py` before training, and runs
memory-bounded `bf16` LoRA fine-tuning (or `--dry-run` validation).
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import yaml


def _load_audit_module():
    audit_path = Path(__file__).parent / "audit_license.py"
    spec = importlib.util.spec_from_file_location("audit_license", audit_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {audit_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate_and_prepare_sft(
    *,
    config_path: Path,
    dataset_jsonl: Path,
    output_dir: Path,
    repo_root: Path,
    split: str = "commercial",
) -> dict:
    if split != "commercial":
        raise ValueError(
            f"Commercial weight training refuses split='{split}'. Only split='commercial' is permitted."
        )

    audit_mod = _load_audit_module()
    audit_report = audit_mod.audit_repository(repo_root, commercial_manifest=dataset_jsonl)
    if not audit_report["passed"]:
        raise RuntimeError(f"License audit failed: {audit_report['violations']}")

    cfg = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not dataset_jsonl.exists():
        raise FileNotFoundError(f"Tokenized commercial dataset not found: {dataset_jsonl}")

    sample_count = 0
    max_tokens_seen = 0
    for line in dataset_jsonl.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        toks = row.get("tokens") or row.get("token_ids") or []
        max_tokens_seen = max(max_tokens_seen, len(toks))
        sample_count += 1

    if sample_count == 0:
        raise ValueError(f"Commercial dataset '{dataset_jsonl}' has 0 samples.")

    output_dir.mkdir(parents=True, exist_ok=True)
    plan = {
        "mode": "sft_lora_commercial",
        "split": split,
        "license_audit_passed": True,
        "config": str(config_path),
        "dataset": str(dataset_jsonl),
        "sample_count": sample_count,
        "max_tokens_seen": max_tokens_seen,
        "precision": cfg["hardware"]["precision"],
        "max_vram_gb": cfg["hardware"]["max_vram_gb"],
        "lora_r": cfg["lora"]["r"],
        "max_steps": cfg["training"]["max_steps"],
        "output_dir": str(output_dir),
    }
    return plan


def run_sft_lora_training(
    *,
    cfg: dict,
    dataset_jsonl: Path,
    output_dir: Path,
    max_steps_override: int | None = None,
) -> dict:
    """Run causal REMI+ next-token SFT training with low-rank LoRA adapters."""
    import torch
    import torch.nn.functional as F
    from torch import nn

    class LoRALinear(nn.Module):
        def __init__(self, in_features: int, out_features: int, r: int, alpha: int) -> None:
            super().__init__()
            self.base = nn.Linear(in_features, out_features)
            for p in self.base.parameters():
                p.requires_grad = False
            self.lora_a = nn.Parameter(torch.randn(r, in_features) * 0.02)
            self.lora_b = nn.Parameter(torch.zeros(out_features, r))
            self.scale = alpha / max(1, r)

        def forward(self, x: torch.Tensor) -> torch.Tensor:
            return self.base(x) + (x @ self.lora_a.t() @ self.lora_b.t()) * self.scale

    class CausalRemiLoRAModel(nn.Module):
        def __init__(
            self, vocab_size: int, d_model: int, nhead: int, num_layers: int, r: int, alpha: int
        ) -> None:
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
            self.encoder = nn.TransformerEncoder(layer, num_layers=num_layers)
            self.head = LoRALinear(d_model, vocab_size, r=r, alpha=alpha)

        def forward(self, input_ids: torch.Tensor) -> torch.Tensor:
            seq_len = input_ids.size(1)
            positions = torch.arange(seq_len, device=input_ids.device).unsqueeze(0)
            h = self.tok_emb(input_ids) + self.pos_emb(positions)
            causal_mask = nn.Transformer.generate_square_subsequent_mask(seq_len, device=input_ids.device)
            h = self.encoder(h, mask=causal_mask, is_causal=True)
            return self.head(h)

    sequences: list[list[int]] = []
    max_seq_len = int(cfg["training"].get("max_seq_len", 1536))
    max_token_id = 511
    for line in dataset_jsonl.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        row = json.loads(line)
        toks = [int(t) for t in (row.get("tokens") or row.get("token_ids") or [])][:max_seq_len]
        if len(toks) >= 2:
            sequences.append(toks)
            max_token_id = max(max_token_id, max(toks))

    vocab_size = max_token_id + 1
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_bf16 = device.type == "cuda" and cfg["hardware"].get("precision") == "bf16"

    model = CausalRemiLoRAModel(
        vocab_size=vocab_size,
        d_model=256,
        nhead=4,
        num_layers=4,
        r=int(cfg["lora"]["r"]),
        alpha=int(cfg["lora"]["lora_alpha"]),
    ).to(device)

    trainable = [p for p in model.parameters() if p.requires_grad]
    lr = float(cfg["training"].get("learning_rate", 2e-4))
    grad_accum = max(1, int(cfg["training"].get("gradient_accumulation_steps", 1)))
    max_steps = max_steps_override or int(cfg["training"].get("max_steps", 100))
    optimizer = torch.optim.AdamW(trainable, lr=lr)

    model.train()
    losses: list[float] = []
    optimizer.zero_grad(set_to_none=True)

    for step in range(1, max_steps + 1):
        seq = sequences[(step - 1) % len(sequences)]
        inp = torch.tensor(seq[:-1], dtype=torch.long, device=device).unsqueeze(0)
        tgt = torch.tensor(seq[1:], dtype=torch.long, device=device).unsqueeze(0)

        with torch.autocast(device_type=device.type, dtype=torch.bfloat16, enabled=use_bf16):
            logits = model(inp)
            loss = F.cross_entropy(logits.reshape(-1, vocab_size), tgt.reshape(-1))
            scaled_loss = loss / grad_accum

        scaled_loss.backward()
        if step % grad_accum == 0 or step == max_steps:
            torch.nn.utils.clip_grad_norm_(trainable, 1.0)
            optimizer.step()
            optimizer.zero_grad(set_to_none=True)
        losses.append(float(loss.item()))

    ckpt_path = output_dir / "sft_lora_checkpoint.pt"
    torch.save(
        {
            "vocab_size": vocab_size,
            "lora_r": int(cfg["lora"]["r"]),
            "lora_alpha": int(cfg["lora"]["lora_alpha"]),
            "state_dict": model.state_dict(),
        },
        ckpt_path,
    )
    summary = {
        "status": "training_completed",
        "device": str(device),
        "bf16_enabled": use_bf16,
        "steps_completed": max_steps,
        "vocab_size": vocab_size,
        "initial_loss": round(losses[0], 4),
        "final_loss": round(losses[-1], 4),
        "checkpoint": str(ckpt_path),
    }
    (output_dir / "sft_training_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="APPMO commercial SFT LoRA trainer.")
    parser.add_argument("--config", type=Path, default=Path("ml/configs/lora_rtx4060.yaml"))
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("ml/checkpoints/sft_commercial"))
    parser.add_argument("--repo-root", type=Path, default=Path("."))
    parser.add_argument("--split", type=str, default="commercial")
    parser.add_argument("--max-steps", type=int, default=None, help="Optional override for training steps.")
    parser.add_argument("--dry-run", action="store_true", help="Validate config, data, and license without GPU training.")
    args = parser.parse_args()

    plan = validate_and_prepare_sft(
        config_path=args.config,
        dataset_jsonl=args.dataset,
        output_dir=args.output_dir,
        repo_root=args.repo_root.resolve(),
        split=args.split,
    )
    if args.dry_run:
        plan["status"] = "dry_run_ok"
        (args.output_dir / "sft_dry_run_plan.json").write_text(
            json.dumps(plan, indent=2), encoding="utf-8"
        )
        print(json.dumps(plan, indent=2))
        return

    try:
        import torch  # noqa: F401
    except ImportError:
        print(
            "PyTorch CUDA runtime is not installed in this environment. "
            "Install `uv sync --extra cuda` on an RTX 4060 / 24GB cloud GPU or run with --dry-run.",
            file=sys.stderr,
        )
        sys.exit(2)

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    summary = run_sft_lora_training(
        cfg=cfg,
        dataset_jsonl=args.dataset,
        output_dir=args.output_dir,
        max_steps_override=args.max_steps,
    )
    print(json.dumps({**plan, **summary}, indent=2))


if __name__ == "__main__":
    main()
