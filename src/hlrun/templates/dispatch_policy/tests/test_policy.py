import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from policy import create_policy  # noqa: E402


def sample_obs():
    return {
        "now": 10, "horizon": 240, "queue_len": 2, "completed": 0,
        "on_time_rate_so_far": 1.0,
        "machines": [{"machine": 0, "idle": True, "last_type": 0, "busy_remaining": 0}],
        "actions": [
            {"type": "dispatch", "machine": 0, "job_id": 2, "job_type": 0, "priority": 1, "due_in": 30, "duration_est": 8, "changeover": 3},
            {"type": "dispatch", "machine": 0, "job_id": 1, "job_type": 1, "priority": 2, "due_in": 25, "duration_est": 9, "changeover": 0},
            {"type": "hold"},
        ],
        "score": 0, "step": 0,
    }


class PolicyContractTest(unittest.TestCase):
    def test_policy_returns_valid_action_index(self):
        p = create_policy({"rule_mode": "fifo"})
        p.reset()
        obs = sample_obs()
        act = p.act(obs)
        self.assertIsInstance(act, int)
        self.assertFalse(isinstance(act, bool))
        self.assertTrue(0 <= act < len(obs["actions"]))

    def test_hold_only_fallback(self):
        p = create_policy({})
        p.reset()
        obs = sample_obs()
        obs["actions"] = [{"type": "hold"}]
        self.assertEqual(p.act(obs), 0)

    def test_policy_bounds_controller_output(self):
        p = create_policy({})
        p.reset()
        obs = sample_obs()
        # Safety: even if internal controller returns garbage, policy must not emit illegal index
        class BadController:
            def select(self, s):
                return 99999
        if hasattr(p, "controller") and hasattr(p.controller, "select"):
            p.controller = BadController()
            self.assertEqual(p.act(obs), len(obs["actions"]) - 1)


if __name__ == "__main__":
    unittest.main()
