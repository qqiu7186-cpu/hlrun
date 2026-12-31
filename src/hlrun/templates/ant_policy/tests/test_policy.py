import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from policy import create_policy  # noqa: E402


def make_obs(step=0):
    jp = {f"{k}_{leg}": 0.1 * leg for leg in (1, 2, 3, 4) for k in ("hip", "ankle")}
    jv = {k: 0.0 for k in jp}
    names = ["hip_4", "ankle_4", "hip_1", "ankle_1", "hip_2", "ankle_2", "hip_3", "ankle_3"]
    return {
        "joint_pos": jp, "joint_vel": jv, "actuator_joint_names": names,
        "torso_z": 0.55, "up_z": 1.0, "distance_m": 0.0, "step": step,
    }


class AntPolicySmokeTest(unittest.TestCase):
    def test_torque_shape_and_bounds(self):
        pol = create_policy({"controller_mode": "idle_bounce", "stride_freq": 0.2})
        pol.reset()
        for s in range(20):
            act = pol.act(make_obs(s))
            self.assertEqual(len(act), 8)
            for v in act:
                self.assertIsInstance(v, float)
                self.assertTrue(-1.0 <= v <= 1.0)

    def test_reset_resets_phase(self):
        pol = create_policy({"stride_freq": 0.2})
        pol.reset()
        a1 = pol.act(make_obs())
        for s in range(5):
            pol.act(make_obs(s))
        pol.reset()
        self.assertEqual(a1, pol.act(make_obs()))


if __name__ == "__main__":
    unittest.main()
