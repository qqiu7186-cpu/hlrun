import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from policy import create_policy  # noqa: E402


class GenericPolicyContractTest(unittest.TestCase):
    def test_discrete_action_space(self):
        p = create_policy({})
        p.reset()
        for obs_vals in ([0.1, -0.2, 0.03, 0.1], [-0.5, 0.2, -0.1, -0.3]):
            obs = {"obs": obs_vals, "action_space": {"type": "discrete", "n": 2}, "step": 3}
            a = p.act(obs)
            self.assertIsInstance(a, int)
            self.assertIn(a, (0, 1))

    def test_box_action_space(self):
        p = create_policy({})
        p.reset()
        obs = {"obs": [0.5, -0.4], "action_space": {"type": "box", "low": [-2.0, -1.0], "high": [2.0, 3.0]}, "step": 1}
        a = p.act(obs)
        self.assertIsInstance(a, list)
        self.assertEqual(len(a), 2)
        self.assertTrue(-2.0 <= a[0] <= 2.0)
        self.assertTrue(-1.0 <= a[1] <= 3.0)

    def test_candidate_actions_fallback(self):
        p = create_policy({})
        p.reset()
        obs = {"actions": [{"type": "hold"}, {"type": "go"}]}
        a = p.act(obs)
        self.assertTrue(0 <= a < len(obs["actions"]))


if __name__ == "__main__":
    unittest.main()
