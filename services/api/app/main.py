from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.engine.gpu_runtime import probe_gpu_status
from app.routes import feedback, generate
from app.storage.db import get_storage


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    get_storage()
    yield


app = FastAPI(
    title="APPMO Studio API",
    version="1.1.0",
    description="Two-stage generative symbolic music (Text-to-MIDI) backend.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_private_network=True,
)

app.include_router(generate.router)
app.include_router(feedback.router)


@app.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "version": "1.1.0",
        "planner": {
            "provider": settings.llm_provider,
            "model": settings.openai_model,
            "openai_configured": bool(settings.openai_api_key),
        },
        "engines": {
            name: eng.is_available() for name, eng in generate.engine_router.engines.items()
        },
        "gpu": probe_gpu_status().to_dict(),
    }
