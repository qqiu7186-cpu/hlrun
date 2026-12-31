from __future__ import annotations

import random
from abc import ABC, abstractmethod
from typing import Any


class Environment(ABC):
    """Gym-style environment interface returning rich diagnostic transitions.

    Subclasses customize discrete or continuous action contracts and trajectory
    extraction without coupling the platform's orchestrator to one game.
    """

    name: str
    max_steps: int = 1000

    @abstractmethod
    def reset(self, seed: int) -> dict[str, Any]: ...

    @abstractmethod
    def step(self, action: Any) -> dict[str, Any]: ...

    @abstractmethod
    def render(self) -> bytes: ...

    @abstractmethod
    def close(self) -> None: ...

    def is_valid_action(self, action: Any) -> bool:
        return isinstance(action, int) and not isinstance(action, bool) and action in (-1, 0, 1)

    def action_contract_text(self) -> str:
        return "act(observation: dict) -> int in {-1, 0, 1}"

    def sample_synthetic_observation(self, rng: random.Random, index: int = 0) -> dict[str, Any]:
        return {
            "ball_x": rng.uniform(-20, 420),
            "ball_y": rng.uniform(0, 300),
            "ball_vx": rng.uniform(-8, 8),
            "ball_vy": rng.uniform(-8, 8),
            "paddle_x": 100.0,
            "paddle_center": 129.0,
            "paddle_width": 58,
            "paddle_y": 278,
            "width": 400,
            "height": 300,
            "bricks": [],
            "bricks_remaining": 12,
            "score": 0,
            "step": index,
        }

    def episode_kpis(self) -> dict[str, float]:
        """Extra business KPIs returned per episode (merged into experiment.json and evidence)."""
        return {}

    def trajectory_meta(self) -> dict[str, Any]:
        return {
            "view_kind": "2d",
            "width": getattr(self, "width", 400),
            "height": getattr(self, "height", 300),
        }

    def extract_frame(self, observation: dict[str, Any]) -> dict[str, Any]:
        return {
            "step": observation.get("step", 0),
            "ball": [observation.get("ball_x", 0), observation.get("ball_y", 0)],
            "paddle": observation.get("paddle_x", 0),
            "score": observation.get("score", 0),
        }
