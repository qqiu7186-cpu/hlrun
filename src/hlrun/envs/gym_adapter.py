"""Generic Gymnasium environment adapter (`--env gym:<EnvID>`).

Works for ANY Gymnasium single-agent environment with Discrete or Box action
spaces (and Discrete/Box/MultiDiscrete observations flattened to floats). Gymnasium
is imported lazily so the platform's main Python stays dependency-free — episode
workers simply run under an interpreter that has gymnasium installed.
"""

from __future__ import annotations

import math
from typing import Any

from .base import Environment
from ..rendering import Canvas


def _flatten_obs(obs: Any) -> list[float]:
    if hasattr(obs, "tolist"):
        obs = obs.tolist()
    if isinstance(obs, (list, tuple)):
        out: list[float] = []
        for item in obs:
            out.extend(_flatten_obs(item))
        return out
    if isinstance(obs, dict):
        out = []
        for k in sorted(obs.keys()):
            out.extend(_flatten_obs(obs[k]))
        return out
    try:
        return [float(obs)]
    except (TypeError, ValueError):
        return [0.0]


def _np_list(x) -> list[float]:
    """Flatten numeric sequences without requiring numpy in the caller's Python."""
    if hasattr(x, "tolist") and not isinstance(x, (list, tuple)):
        x = x.tolist()
    if isinstance(x, (list, tuple)):
        out: list[float] = []
        for item in x:
            out.extend(_np_list(item))
        return out
    return [float(x)]


class GymnasiumEnv(Environment):
    name = "gymnasium"

    def __init__(
        self,
        env_id: str,
        max_steps: int | None = None,
        domain_shift: bool = False,
        success_min_return: float | None = None,
        seed_offset: int = 0,
    ):
        import gymnasium as gym  # lazy import: executed inside sandbox interpreter

        self.env_id = env_id
        self.domain_shift = bool(domain_shift)
        self.success_min_return = None if success_min_return is None else float(success_min_return)
        self.seed_offset = int(seed_offset or 0)
        self._gym = gym
        self.env = gym.make(env_id)
        self.action_space = self.env.action_space
        self.observation_space = self.env.observation_space

        self._is_discrete_act = isinstance(self.action_space, gym.spaces.Discrete)
        self._is_box_act = isinstance(self.action_space, gym.spaces.Box)
        if not (self._is_discrete_act or self._is_box_act):
            raise ValueError(
                f"GymnasiumEnv supports Discrete or Box action spaces; {env_id} has {type(self.action_space).__name__}"
            )

        spec_limit = getattr(self.env, "spec", None)
        env_limit = getattr(spec_limit, "max_episode_steps", None)
        self.max_steps = int(max_steps or env_limit or 1000)
        self.step_count = 0
        self.score = 0.0
        self.last_reward = 0.0
        self.illegal_actions = 0
        self.done = False
        self.termination_reason: str | None = None
        self._last_obs: dict[str, Any] = {}
        self._action_contract = self._build_contract()

    def _space_summary(self) -> dict[str, Any]:
        if self._is_discrete_act:
            return {"type": "discrete", "n": int(self.action_space.n)}
        return {
            "type": "box",
            "low": [round(float(v), 5) for v in _np_list(self.action_space.low)],
            "high": [round(float(v), 5) for v in _np_list(self.action_space.high)],
            "dim": int(self.action_space.shape[0]) if self.action_space.shape else int(self.action_space.size),
        }

    def _build_contract(self) -> str:
        sp = self._space_summary()
        if sp["type"] == "discrete":
            act_desc = f"返回整数动作 a in {{0..{sp['n'] - 1}}}（Discrete({sp['n']})）"
        else:
            act_desc = f"返回长度 {sp['dim']} 的浮点数列表（Box，范围见 observation['action_space']['low']/['high']）"
        obs_dim = int(getattr(self.observation_space, "size", 1) or 1)
        return (
            f"Gymnasium 环境 {self.env_id}：observation['obs'] 为扁平化浮点向量（长度约 {obs_dim}），"
            f"同时提供 observation['action_space']={sp}、observation['step']、observation['episode_return']。act(observation) {act_desc}。"
        )

    def action_contract_text(self) -> str:
        return self._action_contract

    def is_valid_action(self, action: Any) -> bool:
        if self._is_discrete_act:
            return isinstance(action, int) and not isinstance(action, bool) and 0 <= action < int(self.action_space.n)
        if not isinstance(action, (list, tuple)) and not hasattr(action, "tolist"):
            return False
        vals = _flatten_obs(action)
        expected = int(self.action_space.size)
        if len(vals) != expected:
            return False
        lows = _np_list(self.action_space.low)
        highs = _np_list(self.action_space.high)
        for v, lo, hi in zip(vals, lows, highs):
            if not math.isfinite(v) or v < lo - 1e-4 or v > hi + 1e-4:
                return False
        return True

    def _safe_action(self, action: Any) -> Any:
        if self.is_valid_action(action):
            if self._is_discrete_act:
                return int(action)
            vals = _np_list(action)
            try:
                import numpy as np
                return np.array(vals, dtype=self.action_space.dtype).reshape(self.action_space.shape)
            except ImportError:
                return vals
        self.illegal_actions += 1
        if self._is_discrete_act:
            return 0
        vals = _np_list(action) if isinstance(action, (list, tuple)) or hasattr(action, "tolist") else []
        expected = int(self.action_space.size)
        vals = (vals + [0.0] * expected)[:expected]
        lows = _np_list(self.action_space.low)
        highs = _np_list(self.action_space.high)
        clipped = [min(max(v, lows[i]), highs[i]) for i, v in enumerate(vals)]
        try:
            import numpy as np
            return np.array(clipped, dtype=float).reshape(self.action_space.shape).astype(self.action_space.dtype)
        except ImportError:
            return clipped

    def _make_obs_dict(self, raw_obs: Any, info: dict[str, Any] | None = None) -> dict[str, Any]:
        flat = [round(v, 6) for v in _flatten_obs(raw_obs)]
        return {
            "obs": flat,
            "step": self.step_count,
            "score": round(self.score, 4),
            "episode_return": round(self.score, 4),
            "last_reward": round(self.last_reward, 4),
            "action_space": self._space_summary(),
        }

    def reset(self, seed: int) -> dict[str, Any]:
        raw, info = self.env.reset(seed=int(seed) + self.seed_offset)
        self.step_count = 0
        self.score = 0.0
        self.last_reward = 0.0
        self.illegal_actions = 0
        self.done = False
        self.termination_reason = None
        self._last_obs = self._make_obs_dict(raw, info)
        return self._last_obs

    def step(self, action: Any) -> dict[str, Any]:
        if self.done:
            raise RuntimeError("Episode is done; call reset(seed) before stepping again")
        safe = self._safe_action(action)
        raw_obs, reward, terminated, truncated, info = self.env.step(safe)
        self.step_count += 1
        self.last_reward = float(reward)
        self.score += float(reward)
        time_limit = bool(truncated) or self.step_count >= self.max_steps
        is_term = bool(terminated)

        if is_term or time_limit:
            self.done = True
            self.terminated = is_term
            self.truncated = time_limit and not is_term
            if self.success_min_return is not None and self.score >= self.success_min_return - 1e-9:
                self.success = True
                self.termination_reason = "target_return_reached" if is_term else "time_limit_success"
            elif is_term:
                self.success = False
                self.termination_reason = "early_termination"
            else:
                # Reached time/horizon limit without early termination
                self.success = True if self.success_min_return is None else False
                self.termination_reason = "time_limit" if self.success else "return_below_target"
        else:
            self.terminated = False
            self.truncated = False
            self.success = False
            self.termination_reason = None

        self._last_obs = self._make_obs_dict(raw_obs, info)
        return {
            "observation": self._last_obs,
            "reward": float(reward),
            "terminated": self.terminated,
            "truncated": self.truncated,
            "done": self.done,
            "success": self.success,
            "termination_reason": self.termination_reason,
            "info": {k: v for k, v in info.items() if isinstance(v, (int, float, str, bool, type(None)))},
        }

    def episode_kpis(self) -> dict[str, float]:
        return {
            "episode_return": round(self.score, 4),
            "mean_reward": round(self.score / max(1, self.step_count), 4),
        }

    def sample_synthetic_observation(self, rng, index: int = 0) -> dict[str, Any]:
        # Use real observation bounds when Box so synthetic vectors resemble domain scale
        low = getattr(self.observation_space, "low", None)
        high = getattr(self.observation_space, "high", None)
        size = int(getattr(self.observation_space, "size", 4) or 4)
        obs_vec = []
        for i in range(min(size, 64)):
            if low is not None and high is not None and i < len(low.flatten()):
                lo, hi = float(low.flatten()[i]), float(high.flatten()[i])
                if abs(hi - lo) < 1e6:
                    obs_vec.append(round(rng.uniform(lo, hi), 5))
                    continue
            obs_vec.append(round(rng.uniform(-1.0, 1.0), 5))
        return {
            "obs": obs_vec,
            "step": index % max(1, self.max_steps),
            "score": round(rng.uniform(0, 300), 2),
            "episode_return": round(rng.uniform(0, 300), 2),
            "last_reward": 1.0,
            "action_space": self._space_summary(),
        }

    def trajectory_meta(self) -> dict[str, Any]:
        return {
            "view_kind": "metrics",
            "width": 640,
            "height": 360,
            "env_id": self.env_id,
            "series_keys": ["score", "last_reward"] + [f"s{i}" for i in range(4)],
        }

    def extract_frame(self, observation: dict[str, Any]) -> dict[str, Any]:
        obs_vec = observation.get("obs") or []
        frame: dict[str, Any] = {
            "step": int(observation.get("step", 0)),
            "score": round(float(self.score), 3),
            "last_reward": round(float(self.last_reward), 4),
        }
        for i, v in enumerate(obs_vec[:6]):
            frame[f"s{i}"] = round(float(v), 5)
        return frame

    def render(self) -> bytes:
        # Dependency-free summary canvas (no display / OpenGL context required in headless sandboxes)
        c = Canvas(480, 320)
        c.rect(0, 0, 480, 320, (248, 249, 250))
        c.rect(20, 40, 440, 200, (255, 255, 255))
        obs = (self._last_obs or {}).get("obs") or []
        import math as _m
        max_abs = max([1.0] + [abs(v) for v in obs[:8]])
        n = max(1, min(len(obs), 8))
        bar_w = min(44, int(380 / n))
        for i in range(n):
            ratio = max(-1.0, min(1.0, obs[i] / max_abs))
            h = int(abs(ratio) * 75)
            x = 40 + i * (bar_w + 8)
            if ratio >= 0:
                c.rect(x, 140 - h, bar_w, max(2, h), (0, 102, 204))
            else:
                c.rect(x, 140, bar_w, max(2, h), (224, 82, 82))
        c.rect(30, 258, min(420, int(min(500.0, abs(self.score)) / 500.0 * 420)), 18, (40, 167, 69))
        return c.to_png()

    def close(self) -> None:
        self.env.close()
