"""Universal heuristic policy entry point for Gymnasium / custom environments.

Architecture separation (clean HS boundary):
  - `controller.py` computes a pure numeric control intent (scalar or vector) from
    extracted state features. The LLM can freely rewrite control laws there.
  - `policy.py` (this file) owns the ACTION CONTRACT boundary: it maps intent to
    whatever the environment's `action_space` / `actions` requires and guarantees
    bounds/clamping so runtime actions are always legal.
"""

import math

from controller import build_controller
from state_detector import StateDetector


class GenericHeuristicPolicy:
    def __init__(self, config: dict):
        self.detector = StateDetector()
        self.controller = build_controller(config)

    def reset(self) -> None:
        self.controller.reset()

    def act(self, observation: dict):
        state = self.detector.extract(observation)
        intent = self.controller.select(state, observation)
        return self._to_valid_action(intent, observation)

    @staticmethod
    def _to_valid_action(intent, observation: dict):
        sp = observation.get("action_space") or {}
        stype = sp.get("type")
        if stype == "discrete":
            n = max(1, int(sp.get("n", 2)))
            if isinstance(intent, (list, tuple)):
                u_val = float(intent[0]) if intent else 0.0
            elif isinstance(intent, bool):
                u_val = 1.0 if intent else 0.0
            else:
                u_val = float(intent)
            if n == 2:
                act = 1 if u_val >= 0.0 else 0
            else:
                act = int(round((math.tanh(u_val) + 1.0) * 0.5 * (n - 1)))
            return max(0, min(n - 1, act))

        if stype == "box":
            lows = sp.get("low") or []
            highs = sp.get("high") or []
            if isinstance(intent, (int, float)):
                u_list = [float(intent)]
            elif isinstance(intent, (list, tuple)):
                u_list = [float(x) for x in intent]
            else:
                u_list = [0.0]
            out = []
            for i, lo in enumerate(lows):
                hi = highs[i] if i < len(highs) else lo + 1.0
                u_i = u_list[i] if i < len(u_list) else u_list[-1]
                if u_i < lo or u_i > hi:
                    # Intent outside physical range: squash smoothly into [lo, hi]
                    mid = 0.5 * (lo + hi)
                    half = max(1e-9, 0.5 * (hi - lo))
                    val = mid + half * math.tanh((u_i - mid) / half)
                else:
                    val = u_i
                out.append(float(max(lo, min(hi, val))))
            return out

        # Candidate-list convention (observation['actions']) or plain discrete fallback
        actions = observation.get("actions")
        if isinstance(actions, list) and actions:
            try:
                idx = int(intent) if isinstance(intent, (int, float)) else len(actions) // 2
            except (TypeError, ValueError):
                idx = len(actions) // 2
            return max(0, min(len(actions) - 1, idx))
        if isinstance(intent, (int, float)):
            return max(0, int(round(intent)))
        return 0


def create_policy(config: dict) -> GenericHeuristicPolicy:
    return GenericHeuristicPolicy(config)
