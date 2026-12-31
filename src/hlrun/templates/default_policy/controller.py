"""Baseline controller: chase the ball's current horizontal position."""


class TrackBallController:
    def __init__(self, config: dict):
        self.deadband = float(config.get("deadband", 3.0))

    def reset(self) -> None:
        self._last_direction = 0

    def target_x(self, state: dict) -> float:
        return state["ball_x"]

    def act(self, state: dict) -> int:
        error = self.target_x(state) - state["paddle_center"]
        if error > self.deadband:
            return 1
        if error < -self.deadband:
            return -1
        return 0


def build_controller(config: dict):
    return TrackBallController(config)
