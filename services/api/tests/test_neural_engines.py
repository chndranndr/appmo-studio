from __future__ import annotations

from fastapi.testclient import TestClient

from app.engine.gpu_runtime import gpu_inference_context, probe_gpu_status
from app.engine.hybrid_engine import HybridSkeletonEngine
from app.engine.midigpt_engine import MidiGptEngine
from app.engine.midirwkv_engine import MidiRwkvEngine
from app.engine.router import EngineRouter
from app.main import app
from app.planner.llm_planner import PlanRequest, plan_blueprint


class _FakeMidiGptBackend:
    def __init__(self, blueprint) -> None:
        self._bp = blueprint
        self._hybrid = HybridSkeletonEngine()
        self.generate_calls: list[dict] = []
        self.infill_calls: list[dict] = []

    def generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        return self._hybrid.generate(self._bp, num_candidates=1)[0].score.dumps_midi()

    def infill(self, **kwargs):
        self.infill_calls.append(kwargs)
        return self._hybrid.generate(self._bp, num_candidates=1)[0].score.dumps_midi()


class _FakeMidiRwkvBackend:
    def __init__(self, blueprint) -> None:
        self._bp = blueprint
        self._hybrid = HybridSkeletonEngine()
        self.generate_calls: list[dict] = []
        self.infill_calls: list[dict] = []

    def generate(self, **kwargs):
        self.generate_calls.append(kwargs)
        return self._hybrid.generate(self._bp, num_candidates=1)[0].score

    def infill(self, **kwargs):
        self.infill_calls.append(kwargs)
        return self._hybrid.generate(self._bp, num_candidates=1)[0].score


class _FailingBackend:
    def generate(self, **kwargs):
        _ = kwargs
        raise RuntimeError("Simulated CUDA OOM")

    def infill(self, **kwargs):
        _ = kwargs
        raise RuntimeError("Simulated CUDA OOM")


def test_gpu_runtime_probe_and_context() -> None:
    status = probe_gpu_status()
    assert status.resolved_device in {"cuda", "cpu"}
    assert status.resolved_dtype in {"bfloat16", "float16", "float32"}
    assert status.max_vram_gb > 0

    with gpu_inference_context() as telemetry:
        assert telemetry.device in {"cuda", "cpu"}
    assert telemetry.latency_s >= 0.0
    assert telemetry.within_vram_budget is True


def test_midigpt_engine_4_4_generate_and_mutate() -> None:
    bp_44 = plan_blueprint(
        PlanRequest(prompt="indie synthwave loop", numerator=4, denominator=4, grouping=[4], num_bars=4)
    ).blueprint
    bp_78 = plan_blueprint(
        PlanRequest(prompt="forest ruin", numerator=7, denominator=8, grouping=[2, 2, 3], num_bars=4)
    ).blueprint

    backend = _FakeMidiGptBackend(bp_44)
    eng = MidiGptEngine(backend=backend)
    assert eng.is_available() is True
    assert eng.supports_blueprint(bp_44) is True
    assert eng.supports_blueprint(bp_78) is False

    cands = eng.generate(bp_44, num_candidates=2)
    assert len(cands) == 2
    assert all(c.engine_used == "midigpt" for c in cands)
    assert len(backend.generate_calls) == 2
    assert len(backend.generate_calls[0]["pitch_class_sets"]) == 4

    mut = eng.mutate(cands[0].score, bp_44)
    assert mut.engine_used == "midigpt"
    assert len(backend.infill_calls) == 1
    assert backend.infill_calls[0]["parent_midi"].startswith(b"MThd")


def test_midirwkv_engine_odd_meter_generate_and_mutate() -> None:
    bp_78 = plan_blueprint(
        PlanRequest(prompt="7/8 mysterious ruin", numerator=7, denominator=8, grouping=[2, 2, 3], num_bars=4)
    ).blueprint

    backend = _FakeMidiRwkvBackend(bp_78)
    eng = MidiRwkvEngine(backend=backend)
    assert eng.is_available() is True
    assert eng.supports_blueprint(bp_78) is True

    cands = eng.generate(bp_78, num_candidates=2)
    assert len(cands) == 2
    assert all(c.engine_used == "midirwkv" for c in cands)
    assert backend.generate_calls[0]["conditioning"]["time_signature"]["numerator"] == 7

    mut = eng.mutate(cands[0].score, bp_78)
    assert mut.engine_used == "midirwkv"
    assert len(backend.infill_calls) == 1


def test_engine_router_auto_priority_and_fallback() -> None:
    bp_78 = plan_blueprint(
        PlanRequest(prompt="7/8 dark fantasy", numerator=7, denominator=8, grouping=[2, 2, 3], num_bars=4)
    ).blueprint

    router = EngineRouter()
    router.engines["midirwkv"] = MidiRwkvEngine(backend=_FailingBackend())

    # Auto mode selects midirwkv, catches its runtime error, and falls back to hybrid cleanly
    ranked = router.generate_ranked(bp_78, num_candidates=2, preference="auto")
    assert len(ranked) == 2
    assert all(c.engine_used == "hybrid_skeleton" for c in ranked)


def test_health_exposes_gpu_telemetry() -> None:
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "gpu" in body
    assert "cuda_available" in body["gpu"]
    assert "resolved_device" in body["gpu"]


def test_runtime_engine_config_endpoints(tmp_path) -> None:
    client = TestClient(app)
    fake_weights = tmp_path / "midi_rwkv_test.pth"
    fake_weights.write_bytes(b"weights")

    # Missing file should return 400
    bad = client.patch(
        "/v1/engines/config",
        json={"midirwkv_weights_path": str(tmp_path / "does_not_exist.pth")},
    )
    assert bad.status_code == 400

    # Valid file updates runtime path without .env
    ok = client.patch(
        "/v1/engines/config",
        json={
            "midirwkv_weights_path": str(fake_weights),
            "midigpt_checkpoint": "expressive_large",
        },
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["config"]["midirwkv_weights_path"] == str(fake_weights)
    assert data["config"]["midigpt_checkpoint"] == "expressive_large"

    # GET /v1/engines reflects the updated runtime config
    fetched = client.get("/v1/engines")
    assert fetched.status_code == 200
    assert fetched.json()["config"]["midirwkv_weights_path"] == str(fake_weights)

    # Clear runtime path back to default
    cleared = client.patch("/v1/engines/config", json={"midirwkv_weights_path": None})
    assert cleared.status_code == 200


def test_midigpt_real_session_api_adapter() -> None:
    import importlib.util

    if importlib.util.find_spec("midigpt") is None:
        return

    import midigpt  # type: ignore[import-not-found]

    bp_44 = plan_blueprint(
        PlanRequest(prompt="indie synthwave loop", numerator=4, denominator=4, grouping=[4], num_bars=4)
    ).blueprint
    seed_symusic = HybridSkeletonEngine().generate(bp_44, num_candidates=1)[0].score
    sample_mg_score = midigpt.Score.from_bytes(seed_symusic.dumps_midi())

    class _FakeSession:
        def __init__(self, req) -> None:
            self.req = req

        def run(self):
            return sample_mg_score

    class _FakeSessionEngine:
        def __init__(self) -> None:
            self.requests = []

        def session(self, score, request):
            _ = score
            self.requests.append(request)
            return _FakeSession(request)

    fake_eng = _FakeSessionEngine()
    eng = MidiGptEngine(backend=fake_eng)
    cands = eng.generate(bp_44, num_candidates=1)
    assert len(cands) == 1
    assert cands[0].engine_used == "midigpt"
    assert len(fake_eng.requests) == 1
    assert len(fake_eng.requests[0].tracks) == len(bp_44.tracks)

    mut = eng.mutate(cands[0].score, bp_44)
    assert mut.engine_used == "midigpt"
    assert len(fake_eng.requests) == 2


def test_midirwkv_native_torch_checkpoint_inference(tmp_path) -> None:
    import importlib.util

    if importlib.util.find_spec("torch") is None:
        return

    import torch  # type: ignore[import-not-found]
    from torch import nn

    vocab_size = 512
    d_model = 256
    r = 4
    alpha = 8

    class _LoRA(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.base = nn.Linear(d_model, vocab_size)
            self.lora_a = nn.Parameter(torch.randn(r, d_model) * 0.02)
            self.lora_b = nn.Parameter(torch.zeros(vocab_size, r))

    class _Model(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.tok_emb = nn.Embedding(vocab_size, d_model)
            self.pos_emb = nn.Embedding(2048, d_model)
            layer = nn.TransformerEncoderLayer(
                d_model=d_model, nhead=4, dim_feedforward=d_model * 4, batch_first=True, norm_first=True
            )
            self.encoder = nn.TransformerEncoder(layer, num_layers=4, enable_nested_tensor=False)
            self.head = _LoRA()

    ckpt_path = tmp_path / "appmo_remi_lora.pt"
    torch.save(
        {
            "vocab_size": vocab_size,
            "lora_r": r,
            "lora_alpha": alpha,
            "state_dict": _Model().state_dict(),
        },
        ckpt_path,
    )

    bp_78 = plan_blueprint(
        PlanRequest(prompt="7/8 mysterious ruin", numerator=7, denominator=8, grouping=[2, 2, 3], num_bars=4)
    ).blueprint
    eng = MidiRwkvEngine(weights_path=str(ckpt_path))
    assert eng.is_available() is True

    cands = eng.generate(bp_78, num_candidates=1)
    assert len(cands) == 1
    assert cands[0].engine_used == "midirwkv"
    assert len(cands[0].score.tracks) > 0

    mut = eng.mutate(cands[0].score, bp_78)
    assert mut.engine_used == "midirwkv"
    assert len(mut.score.tracks) > 0
