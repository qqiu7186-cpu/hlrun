from __future__ import annotations

import random
from abc import ABC, abstractmethod
from typing import Any


class Environment(ABC):
    """Universal environment interface for Heuristic Learning training.

    Minimal custom environments ONLY need to implement `reset(seed)` and
    `step(action)` (plus optionally `close()`). Every other method has a
    sensible, domain-agnostic default so any task can plug in immediately:
      - `is_valid_action`: checks Discrete n / Box bounds if `self.action_space`
        is defined, else int actions.
      - `action_contract_text`: human/agent readable contract description.
      - `sample_synthetic_observation`: used by immutable contract checks to probe
        120 diverse states (override when your policy needs specific field names).
      - `episode_kpis`: business/domain KPIs merged into evidence and gate checks.
      - `trajectory_meta` / `extract_frame`: generic time-series replay by default
        (override for custom 2D/3D rendering).
    """

    name: str = "custom_env"
    max_steps: int = 1000

    @abstractmethod
    def reset(self, seed: int) -> dict[str, Any]: ...

    @abstractmethod
    def step(self, action: Any) -> dict[str, Any]: ...

    def close(self) -> None:
        pass

    def is_valid_action(self, action: Any) -> bool:
        sp = getattr(self, "action_space", None)
        if isinstance(sp, dict):
            if sp.get("type") == "discrete":
                n = int(sp.get("n", 2))
                return isinstance(action, int) and not isinstance(action, bool) and 0 <= action < n
            if sp.get("type") == "box":
                if not isinstance(action, (list, tuple)) or len(action) != len(sp.get("low", [])):
                    return False
                return all(
                    isinstance(v, (int, float)) and not isinstance(v, bool)
                    and float(lo) - 1e-4 <= float(v) <= float(hi) + 1e-4
                    for v, lo, hi in zip(action, sp.get("low", []), sp.get("high", []))
                )
        return isinstance(action, int) and not isinstance(action, bool)

    def action_contract_text(self) -> str:
        sp = getattr(self, "action_space", None)
        if isinstance(sp, dict) and sp.get("type") == "discrete":
            return f"act(observation: dict) -> int in 0..{int(sp.get('n', 2)) - 1}"
        if isinstance(sp, dict) and sp.get("type") == "box":
            return f"act(observation: dict) -> list[float] of length {len(sp.get('low', []))} within [low, high]"
        return "act(observation: dict) -> valid action (integer or structured value accepted by is_valid_action)"

    def sample_synthetic_observation(self, rng: random.Random, index: int = 0) -> dict[str, Any]:
        sp = getattr(self, "action_space", None)
        return {
            "obs": [round(rng.uniform(-1.0, 1.0), 5) for _ in range(8)],
            "step": index,
            "score": round(rng.uniform(0.0, 100.0), 2),
            "action_space": sp if isinstance(sp, dict) else {"type": "discrete", "n": 2},
        }

    def episode_kpis(self) -> dict[str, float]:
        """Extra domain KPIs per episode (merged into experiment.json, evidence and constraints)."""
        return {}

    def trajectory_meta(self) -> dict[str, Any]:
        return {"view_kind": "metrics", "width": 640, "height": 360}

    def extract_frame(self, observation: dict[str, Any]) -> dict[str, Any]:
        frame: dict[str, Any] = {"step": observation.get("step", 0)}
        for k, v in observation.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and k != "step":
                frame[k] = round(float(v), 5)
            if len(frame) >= 8:
                break
        vec = observation.get("obs")
        if isinstance(vec, (list, tuple)):
            for i, val in enumerate(vec[:4]):
                if isinstance(val, (int, float)):
                    frame[f"s{i}"] = round(float(val), 5)
        return frame

    def render(self) -> bytes:
        """Default headless PNG summary for custom environments (override for custom graphics)."""
        from ..rendering import Canvas

        c = Canvas(480, 320)
        c.rect(0, 0, 480, 320, (248, 249, 250))
        frame = {}
        try:
            frame = self.extract_frame({})
        except Exception:
            frame = {}
        bars = [(k, v) for k, v in frame.items() if k != "step" and isinstance(v, (int, float))][:6]
        max_abs = max([1.0] + [abs(v) for _, v in bars])
        for i, (_k, v) in enumerate(bars):
            w = int(min(1.0, abs(v) / max_abs) * 380)
            c.rect(40, 30 + i * 42, max(2, w), 26, (0, 102, 204) if v >= 0 else (224, 82, 82))
        return c.to_png()
