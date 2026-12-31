"""Entry point loaded by the sandbox worker."""

from controller import build_controller
from state_detector import StateDetector


class HeuristicPolicy:
    def __init__(self, config: dict):
        self.config = dict(config)
        self.detector = StateDetector()
        self.controller = build_controller(self.config)

    def reset(self) -> None:
        # Environment seed is intentionally NOT passed to policies: policies
        # must react to observations, never memorize per-seed action tables.
        self.controller.reset()

    def act(self, observation: dict) -> int:
        state = self.detector.extract(observation)
        action = int(self.controller.act(state))
        if action not in (-1, 0, 1):
            return 0
        return action


def create_policy(config: dict) -> HeuristicPolicy:
    return HeuristicPolicy(config)
