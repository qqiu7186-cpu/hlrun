from __future__ import annotations

import math
import random
from typing import Any

from ..rendering import Canvas
from .base import Environment


class BreakoutEnv(Environment):
    """Deterministic single-ball Breakout with diagnostic step metadata.

    Action is an integer in {-1, 0, 1} (left, hold, right). The environment owns
    physics and scoring; policies only receive observations and return actions.
    """

    name = "breakout"
    width = 400
    height = 300
    paddle_width = 58
    paddle_height = 10
    paddle_y = 278
    max_paddle_speed = 4.6
    ball_radius = 5
    max_steps = 3600
    brick_rows = 5
    brick_cols = 8
    brick_w = 44
    brick_h = 14

    def __init__(self, max_steps: int | None = None):
        if max_steps is not None:
            self.max_steps = int(max_steps)
        self.rng = random.Random()
        self.seed = 0
        self.step_count = 0
        self.score = 0
        self.paddle_x = (self.width - self.paddle_width) / 2
        self.ball_x = self.width / 2
        self.ball_y = 170.0
        self.ball_vx = 0.0
        self.ball_vy = 4.5
        self.bricks: list[dict[str, float | int]] = []
        self.done = True
        self.termination_reason: str | None = None
        self.direction_flips = 0
        self.illegal_actions = 0
        self._prev_move = 0
        self._closed = False

    def _make_bricks(self) -> list[dict[str, float | int]]:
        total_w = self.brick_cols * self.brick_w + (self.brick_cols - 1) * 4
        left = (self.width - total_w) / 2
        bricks = []
        for row in range(self.brick_rows):
            for col in range(self.brick_cols):
                bricks.append(
                    {
                        "x": left + col * (self.brick_w + 4),
                        "y": 30 + row * 19,
                        "w": self.brick_w,
                        "h": self.brick_h,
                        "row": row,
                    }
                )
        return bricks

    def reset(self, seed: int) -> dict[str, Any]:
        self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.step_count = 0
        self.score = 0
        self.paddle_x = (self.width - self.paddle_width) / 2
        self.ball_x = self.rng.uniform(90, self.width - 90)
        self.ball_y = 178.0
        speed = 5.6
        # Launch downward with a wide range of horizontal speeds, including
        # angles that make pure position-chasing react too late.
        vx = self.rng.choice([-1, 1]) * self.rng.uniform(3.4, 5.2)
        self.ball_vx = vx
        self.ball_vy = math.sqrt(max(4.0, speed * speed - vx * vx))
        self.bricks = self._make_bricks()
        self._initial_bricks = [dict(b) for b in self.bricks]
        self.done = False
        self.termination_reason = None
        self.direction_flips = 0
        self.illegal_actions = 0
        self._prev_move = 0
        return self._observation()

    def _observation(self) -> dict[str, Any]:
        return {
            "ball_x": round(self.ball_x, 3),
            "ball_y": round(self.ball_y, 3),
            "ball_vx": round(self.ball_vx, 4),
            "ball_vy": round(self.ball_vy, 4),
            "paddle_x": round(self.paddle_x, 3),
            "paddle_y": self.paddle_y,
            "paddle_width": self.paddle_width,
            "paddle_center": round(self.paddle_x + self.paddle_width / 2, 3),
            "width": self.width,
            "height": self.height,
            "bricks": list(self.bricks),
            "bricks_remaining": len(self.bricks),
            "score": self.score,
            "step": self.step_count,
        }

    def _move_paddle(self, move: int) -> None:
        self.paddle_x += move * self.max_paddle_speed
        self.paddle_x = max(0.0, min(self.width - self.paddle_width, self.paddle_x))

    def _bounce_paddle(self) -> None:
        center = self.paddle_x + self.paddle_width / 2
        offset = max(-1.0, min(1.0, (self.ball_x - center) / (self.paddle_width / 2)))
        speed = min(7.2, math.hypot(self.ball_vx, self.ball_vy) * 1.01)
        angle = offset * 1.12  # up to ~64 degrees off vertical
        self.ball_vx = speed * math.sin(angle)
        self.ball_vy = -abs(speed * math.cos(angle))
        self.ball_y = self.paddle_y - self.ball_radius - 0.01

    def _hit_brick(self) -> bool:
        r = self.ball_radius
        for idx, brick in enumerate(self.bricks):
            bx, by, bw, bh = brick["x"], brick["y"], brick["w"], brick["h"]
            nearest_x = max(bx, min(self.ball_x, bx + bw))
            nearest_y = max(by, min(self.ball_y, by + bh))
            if (self.ball_x - nearest_x) ** 2 + (self.ball_y - nearest_y) ** 2 <= r * r:
                overlap_left = self.ball_x + r - bx
                overlap_right = bx + bw - (self.ball_x - r)
                overlap_top = self.ball_y + r - by
                overlap_bottom = by + bh - (self.ball_y - r)
                min_x_overlap = min(overlap_left, overlap_right)
                min_y_overlap = min(overlap_top, overlap_bottom)
                if min_x_overlap < min_y_overlap:
                    self.ball_vx = -self.ball_vx
                else:
                    self.ball_vy = -self.ball_vy
                # Impact offset imparts realistic horizontal spread so rallies do not
                # collapse into infinite vertical 1-column loops.
                impact_offset = (self.ball_x - (bx + bw / 2)) / (bw / 2)
                self.ball_vx += impact_offset * 1.7
                speed = max(4.8, min(7.2, math.hypot(self.ball_vx, self.ball_vy)))
                norm = math.hypot(self.ball_vx, self.ball_vy) or 1.0
                self.ball_vx = self.ball_vx / norm * speed
                self.ball_vy = math.copysign(max(2.0, abs(self.ball_vy) / norm * speed), self.ball_vy)
                if abs(self.ball_vx) < 1.1:
                    self.ball_vx = 1.1 if self.ball_vx >= 0 else -1.1
                self.bricks.pop(idx)
                self.score += 10
                return True
        return False

    def step(self, action: Any) -> dict[str, Any]:
        if self.done:
            raise RuntimeError("Episode is done; call reset() before stepping again")
        action_valid = isinstance(action, int) and not isinstance(action, bool) and action in (-1, 0, 1)
        if not action_valid:
            self.illegal_actions += 1
            move = 0
        else:
            move = int(action)

        if move != 0 and self._prev_move != 0 and move != self._prev_move:
            self.direction_flips += 1
        if move != 0:
            self._prev_move = move

        self.step_count += 1
        self._move_paddle(move)
        self.ball_x += self.ball_vx
        self.ball_y += self.ball_vy

        wall_bounce = False
        if self.ball_x - self.ball_radius < 0:
            self.ball_x = self.ball_radius
            self.ball_vx = abs(self.ball_vx)
            wall_bounce = True
        elif self.ball_x + self.ball_radius > self.width:
            self.ball_x = self.width - self.ball_radius
            self.ball_vx = -abs(self.ball_vx)
            wall_bounce = True
        if self.ball_y - self.ball_radius < 0:
            self.ball_y = self.ball_radius
            self.ball_vy = abs(self.ball_vy)
            wall_bounce = True

        paddle_bounce = False
        if (
            self.ball_vy > 0
            and self.ball_y + self.ball_radius >= self.paddle_y
            and self.ball_y - self.ball_radius <= self.paddle_y + self.paddle_height
            and self.ball_x + self.ball_radius >= self.paddle_x
            and self.ball_x - self.ball_radius <= self.paddle_x + self.paddle_width
        ):
            self._bounce_paddle()
            paddle_bounce = True

        brick_hit = self._hit_brick()
        reward = 10.0 if brick_hit else 0.0
        truncated = False
        terminated = False

        if not self.bricks:
            self.done = True
            terminated = True
            self.termination_reason = "cleared"
            self.score += 50
            reward += 50.0
        elif self.ball_y - self.ball_radius > self.height:
            self.done = True
            terminated = True
            self.termination_reason = "missed_ball"
        elif self.step_count >= self.max_steps:
            self.done = True
            truncated = True
            self.termination_reason = "timeout"

        info = {
            "wall_bounce": wall_bounce,
            "paddle_bounce": paddle_bounce,
            "brick_hit": brick_hit,
            "paddle_x": round(self.paddle_x, 3),
            "ball_x": round(self.ball_x, 3),
            "ball_y": round(self.ball_y, 3),
            "ball_vx": round(self.ball_vx, 4),
            "ball_vy": round(self.ball_vy, 4),
            "bricks_remaining": len(self.bricks),
            "direction_flips": self.direction_flips,
            "illegal_actions": self.illegal_actions,
        }
        return {
            "observation": self._observation(),
            "reward": reward,
            "terminated": terminated,
            "truncated": truncated,
            "action_valid": action_valid,
            "success": self.termination_reason == "cleared",
            "termination_reason": self.termination_reason,
            "info": info,
        }

    def render(self) -> bytes:
        canvas = Canvas(self.width, self.height)
        palette = [(231, 76, 60), (230, 126, 34), (241, 196, 15), (46, 204, 113), (52, 152, 219)]
        for brick in self.bricks:
            canvas.rect(brick["x"], brick["y"], brick["w"] - 2, brick["h"] - 2, palette[int(brick["row"]) % len(palette)])
        canvas.rect(self.paddle_x, self.paddle_y, self.paddle_width, self.paddle_height, (236, 240, 241))
        canvas.circle(self.ball_x, self.ball_y, self.ball_radius, (255, 255, 255))
        canvas.rect(0, self.paddle_y + self.paddle_height + 8, self.width, 2, (60, 70, 90))
        return canvas.to_png()

    def is_valid_action(self, action: Any) -> bool:
        return isinstance(action, int) and not isinstance(action, bool) and action in (-1, 0, 1)

    def sample_synthetic_observation(self, rng, index: int = 0) -> dict[str, Any]:
        paddle_x = rng.uniform(0, 342)
        return {
            "ball_x": rng.uniform(-20, 420),
            "ball_y": rng.uniform(0, 300),
            "ball_vx": rng.uniform(-8, 8),
            "ball_vy": rng.uniform(-8, 8),
            "paddle_x": paddle_x,
            "paddle_center": paddle_x + 29,
            "paddle_width": 58,
            "paddle_y": 278,
            "width": 400,
            "height": 300,
            "bricks": [],
            "bricks_remaining": 0 if index % 3 == 0 else 12,
            "score": 0,
            "step": index,
        }

    def trajectory_meta(self) -> dict[str, Any]:
        return {
            "view_kind": "2d",
            "width": self.width,
            "height": self.height,
            "paddle_width": self.paddle_width,
            "paddle_height": self.paddle_height,
            "paddle_y": self.paddle_y,
            "ball_radius": self.ball_radius,
            "initial_bricks": [dict(b) for b in self._initial_bricks],
        }

    def extract_frame(self, observation: dict[str, Any]) -> dict[str, Any]:
        alive = {(b["x"], b["y"]) for b in observation["bricks"]}
        return {
            "step": self.step_count,
            "ball": [round(self.ball_x, 2), round(self.ball_y, 2)],
            "paddle": round(self.paddle_x, 2),
            "score": self.score,
            "bricks": [
                i for i, b in enumerate(self._initial_bricks)
                if (b["x"], b["y"]) in alive
            ],
        }

    def close(self) -> None:
        self._closed = True
