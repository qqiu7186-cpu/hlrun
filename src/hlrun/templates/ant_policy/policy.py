"""MuJoCo Ant policy entry point. Returns 8 torques in actuator_joint_names order."""

from controller import build_controller
from state_detector import StateDetector


class HeuristicPolicy:
    def __init__(self, config: dict):
        self.detector = StateDetector()
        self.controller = build_controller(config)

    def reset(self) -> None:
        self.controller.reset()

    def act(self, observation: dict) -> list[float]:
        state = self.detector.extract(observation)
        torques = self.controller.act(state)
        action = []
        for name in observation["actuator_joint_names"]:
            v = float(torques.get(name, 0.0))
            action.append(max(-1.0, min(1.0, v)))
        return action


def create_policy(config: dict) -> HeuristicPolicy:
    return HeuristicPolicy(config)
