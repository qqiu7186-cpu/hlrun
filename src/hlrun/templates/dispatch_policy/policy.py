"""Dispatch policy entry point: returns integer action index from observation['actions']."""

from controller import build_controller
from state_detector import DispatchStateDetector


class HeuristicDispatchPolicy:
    def __init__(self, config: dict):
        self.detector = DispatchStateDetector()
        self.controller = build_controller(config)

    def reset(self) -> None:
        self.controller.reset()

    def act(self, observation: dict) -> int:
        actions = observation.get("actions") or [{"type": "hold"}]
        state = self.detector.extract(observation)
        idx = int(self.controller.select(state))
        if idx < 0 or idx >= len(actions):
            # Safe fallback to 'hold' (last element) on out-of-range indices
            return max(0, len(actions) - 1)
        return idx


def create_policy(config: dict) -> HeuristicDispatchPolicy:
    return HeuristicDispatchPolicy(config)
