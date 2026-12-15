from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass
from typing import Any

from app.config import settings

logger = logging.getLogger(__name__)


@dataclass
class GpuStatus:
    torch_installed: bool
    cuda_available: bool
    device_name: str | None
    total_vram_gb: float | None
    bf16_supported: bool
    resolved_device: str
    resolved_dtype: str
    max_vram_gb: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class InferenceTelemetry:
    device: str
    dtype: str
    latency_s: float = 0.0
    peak_vram_gb: float = 0.0
    max_vram_gb: float = 6.5
    within_vram_budget: bool = True


def _import_torch() -> Any | None:
    try:
        import torch  # type: ignore[import-not-found]

        return torch
    except ImportError:
        return None


def probe_gpu_status(
    requested_device: str | None = None,
    requested_dtype: str | None = None,
    max_vram_gb: float | None = None,
) -> GpuStatus:
    """Inspect local PyTorch/CUDA capabilities without failing if torch is absent."""
    req_dev = (requested_device or settings.device).lower()
    req_dtype = (requested_dtype or settings.dtype).lower()
    vram_budget = float(max_vram_gb if max_vram_gb is not None else settings.max_vram_gb)

    torch = _import_torch()
    if torch is None:
        return GpuStatus(
            torch_installed=False,
            cuda_available=False,
            device_name=None,
            total_vram_gb=None,
            bf16_supported=False,
            resolved_device="cpu",
            resolved_dtype="float32",
            max_vram_gb=vram_budget,
        )

    cuda_ok = bool(torch.cuda.is_available())
    if not cuda_ok or req_dev == "cpu":
        return GpuStatus(
            torch_installed=True,
            cuda_available=cuda_ok,
            device_name=torch.cuda.get_device_name(0) if cuda_ok else None,
            total_vram_gb=round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2)
            if cuda_ok
            else None,
            bf16_supported=bool(cuda_ok and torch.cuda.is_bf16_supported()),
            resolved_device="cpu",
            resolved_dtype="float32",
            max_vram_gb=vram_budget,
        )

    props = torch.cuda.get_device_properties(0)
    total_gb = round(props.total_memory / (1024**3), 2)
    bf16_ok = bool(torch.cuda.is_bf16_supported())
    if req_dtype in {"bfloat16", "bf16"} and bf16_ok:
        resolved_dtype = "bfloat16"
    elif req_dtype in {"float16", "fp16", "bfloat16", "bf16"}:
        resolved_dtype = "float16"
    else:
        resolved_dtype = "float32"

    return GpuStatus(
        torch_installed=True,
        cuda_available=True,
        device_name=props.name,
        total_vram_gb=total_gb,
        bf16_supported=bf16_ok,
        resolved_device="cuda",
        resolved_dtype=resolved_dtype,
        max_vram_gb=vram_budget,
    )


@contextmanager
def gpu_inference_context(
    requested_device: str | None = None,
    requested_dtype: str | None = None,
    max_vram_gb: float | None = None,
) -> Iterator[InferenceTelemetry]:
    """Enforce torch.inference_mode(), bf16 autocast, VRAM telemetry, and cache cleanup."""
    status = probe_gpu_status(
        requested_device=requested_device,
        requested_dtype=requested_dtype,
        max_vram_gb=max_vram_gb,
    )
    telemetry = InferenceTelemetry(
        device=status.resolved_device,
        dtype=status.resolved_dtype,
        max_vram_gb=status.max_vram_gb,
    )
    torch = _import_torch()

    start = time.perf_counter()
    with ExitStack() as stack:
        if torch is not None:
            stack.enter_context(torch.inference_mode())
            if status.resolved_device == "cuda":
                torch.cuda.reset_peak_memory_stats()
                if status.resolved_dtype == "bfloat16":
                    stack.enter_context(
                        torch.autocast(device_type="cuda", dtype=torch.bfloat16)
                    )
                elif status.resolved_dtype == "float16":
                    stack.enter_context(
                        torch.autocast(device_type="cuda", dtype=torch.float16)
                    )
        try:
            yield telemetry
        finally:
            if torch is not None and status.resolved_device == "cuda":
                torch.cuda.synchronize()
                peak_bytes = torch.cuda.max_memory_allocated()
                telemetry.peak_vram_gb = round(peak_bytes / (1024**3), 4)
                telemetry.within_vram_budget = telemetry.peak_vram_gb <= telemetry.max_vram_gb
                if not telemetry.within_vram_budget:
                    logger.warning(
                        "GPU peak VRAM %.3f GB exceeded budget %.2f GB",
                        telemetry.peak_vram_gb,
                        telemetry.max_vram_gb,
                    )
                torch.cuda.empty_cache()
            telemetry.latency_s = round(time.perf_counter() - start, 4)
