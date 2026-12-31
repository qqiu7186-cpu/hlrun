import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from policy import create_policy  # noqa: E402


class PolicySmokeTest(unittest.TestCase):
    def setUp(self):
        self.policy = create_policy({"controller_mode": "track", "deadband": 2.0})

    def _obs(self, ball_x, paddle_x=171.0):
        return {
            "ball_x": ball_x,
            "ball_y": 150.0,
            "ball_vx": 2.0,
            "ball_vy": 3.0,
            "paddle_x": paddle_x,
            "paddle_center": paddle_x + 29.0,
            "paddle_width": 58.0,
            "paddle_y": 278.0,
            "width": 400.0,
            "bricks_remaining": 40,
        }

    def test_action_space(self):
        for bx in (0, 50, 200, 350, 400):
            self.assertIn(self.policy.act(self._obs(bx)), (-1, 0, 1))

    def test_moves_toward_ball(self):
        self.assertEqual(self.policy.act(self._obs(30)), -1)
        self.assertEqual(self.policy.act(self._obs(370)), 1)


if __name__ == "__main__":
    unittest.main()
