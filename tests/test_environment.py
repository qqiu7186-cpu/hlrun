from __future__ import annotations

import unittest

from hlrun.envs import BreakoutEnv


class BreakoutEnvTest(unittest.TestCase):
    def test_reset_and_rollout_deterministic_per_seed(self):
        def rollout(seed: int, policy):
            env = BreakoutEnv()
            obs = env.reset(seed)
            trace = []
            while True:
                r = env.step(policy(obs))
                obs = r["observation"]
                trace.append((obs["ball_x"], obs["ball_y"], env.score, r["termination_reason"]))
                if r["terminated"] or r["truncated"]:
                    env.close()
                    return trace

        a = rollout(7, lambda o: 1 if o["ball_x"] > o["paddle_center"] else -1)
        b = rollout(7, lambda o: 1 if o["ball_x"] > o["paddle_center"] else -1)
        c = rollout(8, lambda o: 1 if o["ball_x"] > o["paddle_center"] else -1)
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_step_contract_and_illegal_actions(self):
        env = BreakoutEnv(max_steps=500)
        env.reset(3)
        r = env.step("right")  # invalid action type
        self.assertFalse(r["action_valid"])
        self.assertEqual(env.illegal_actions, 1)
        for key in ("observation", "reward", "terminated", "truncated", "action_valid", "termination_reason", "info"):
            self.assertIn(key, r)
        self.assertIn("bricks_remaining", r["info"])
        self.assertTrue(r["info"]["direction_flips"] >= 0)
        # Booleans must not pass as ints 1/0.
        r2 = env.step(True)
        self.assertFalse(r2["action_valid"])

    def test_max_steps_timeout_and_render_png(self):
        env = BreakoutEnv(max_steps=15)
        env.reset(11)
        done = False
        for _ in range(15):
            r = env.step(0)
            done = r["terminated"] or r["truncated"]
            if done:
                break
        self.assertTrue(done)
        self.assertEqual(r["termination_reason"], "timeout")
        self.assertTrue(r["truncated"])
        png = env.render()
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        env.close()


if __name__ == "__main__":
    unittest.main()
