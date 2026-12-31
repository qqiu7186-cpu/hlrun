"""Convert raw environment observations into structured controller state."""


class StateDetector:
    def extract(self, observation: dict) -> dict:
        return {
            "ball_x": float(observation["ball_x"]),
            "ball_y": float(observation["ball_y"]),
            "ball_vx": float(observation["ball_vx"]),
            "ball_vy": float(observation["ball_vy"]),
            "paddle_x": float(observation["paddle_x"]),
            "paddle_center": float(observation["paddle_center"]),
            "paddle_width": float(observation["paddle_width"]),
            "paddle_y": float(observation["paddle_y"]),
            "width": float(observation["width"]),
            "bricks_remaining": int(observation["bricks_remaining"]),
        }
