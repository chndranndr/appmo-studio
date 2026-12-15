from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from symusic import Score

from app.schemas.blueprint import Blueprint


@dataclass
class RawGeneration:
    score: Score
    seed: int
    engine_used: str


class SymbolicEngine(ABC):
    """Pluggable Stage 2 symbolic music generation & infilling interface."""

    name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if this engine's dependencies/weights are ready to run."""

    @abstractmethod
    def supports_blueprint(self, blueprint: Blueprint) -> bool:
        """Return True if this engine natively supports the blueprint's meter/structure."""

    @abstractmethod
    def generate(self, blueprint: Blueprint, num_candidates: int = 3) -> list[RawGeneration]:
        """Generate raw multi-track symusic.Score candidates from a Blueprint."""

    @abstractmethod
    def mutate(self, parent_score: Score, blueprint: Blueprint) -> RawGeneration:
        """Regenerate targeted bars/tracks while preserving locked regions."""
