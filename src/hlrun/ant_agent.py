"""Deterministic offline DemoAgent curriculum for 3D MuJoCo Ant locomotion.

Every hypothesis below is pure controller code/parameters evaluated by real
MuJoCo physics — no score is ever hardcoded by the platform.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .agent import AgentCancelled, AgentClient, NoMoreProposals, StructuredChange

STAGE1_CFG = """# Coordinated bound/gait phase offsets learned from failure analysis.
controller_mode: phased_gait
stride_freq: 0.25
gain_kp: 2.0
gain_kd: 0.2
hip_bias: 0.13
ankle_bias: -0.07
ankle_nominal: 1.0,-1.0,-1.0,1.0
leg_hs: 0.46,0.46,0.66,0.32
leg_hc: 0.0,0.0,0.0,0.0
leg_as: 0.21,0.21,0.14,0.34
leg_ac: 0.38,0.38,-0.39,0.22
leg_phi: 0.0,-0.52,3.14,2.65
"""

OVERDRIVE_CFG = """# Hypothesis: higher stride frequency and gain pushes walking speed faster.
controller_mode: phased_gait
stride_freq: 0.43
gain_kp: 14.0
gain_kd: 0.8
hip_bias: 0.13
ankle_bias: -0.07
ankle_nominal: 1.0,-1.0,-1.0,1.0
leg_hs: 0.621,0.621,0.891,0.432
leg_hc: 0.0,0.0,0.0,0.0
leg_as: 0.2835,0.2835,0.189,0.459
leg_ac: 0.38,0.38,-0.39,0.22
leg_phi: 0.0,-0.52,3.14,2.65
"""

REFINED_CFG = """# Decoupled per-leg Fourier hip waveform (sin + cos harmonic terms) and refined phases.
controller_mode: phased_gait
stride_freq: 0.252808
gain_kp: 2.0
gain_kd: 0.2
hip_bias: 0.134084
ankle_bias: -0.07232
ankle_nominal: 1.0,-1.0,-1.0,1.0
leg_hs: 0.456801,0.506068,0.661473,0.322025
leg_hc: 0.013076,-0.143231,-0.015465,0.029621
leg_as: 0.378064,0.304262,0.391219,0.221258
leg_ac: 0.210904,0.305821,0.143202,0.343706
leg_phi: -0.240905,-0.522077,3.198885,2.645406
"""

PHASED_CONTROLLER = '''"""Phased 4-leg PD torque gait controller with per-leg phase offsets."""

import math


def _csv4(cfg: dict, key: str, default: str) -> list[float]:
    vals = [float(x) for x in str(cfg.get(key, default)).split(",")]
    return (vals + [0.0] * 4)[:4]


class PeriodicTorqueController:
    def __init__(self, config: dict):
        self.w = float(config.get("stride_freq", 0.25))
        self.kp = float(config.get("gain_kp", 2.0))
        self.kd = float(config.get("gain_kd", 0.2))
        self.hip_bias = float(config.get("hip_bias", 0.0))
        self.ankle_bias = float(config.get("ankle_bias", 0.0))
        self.ankle_nominal = _csv4(config, "ankle_nominal", "1.0,-1.0,-1.0,1.0")
        self.hs = _csv4(config, "leg_hs", "0.4,0.4,0.4,0.4")
        self.ankle_as = _csv4(config, "leg_as", "0.2,0.2,0.2,0.2")
        self.ankle_ac = _csv4(config, "leg_ac", "0.2,0.2,0.2,0.2")
        self.phase_offsets = _csv4(config, "leg_phi", "0.0,0.0,0.0,0.0")
        self.phase = 0.0

    def reset(self) -> None:
        self.phase = 0.0

    def hip_target(self, i: int, ph: float) -> float:
        return self.hip_bias + self.hs[i] * math.sin(ph)

    def act(self, state: dict) -> dict[str, float]:
        self.phase += self.w
        out: dict[str, float] = {}
        for i, leg in enumerate((1, 2, 3, 4)):
            ph = self.phase + self.phase_offsets[i]
            h_target = self.hip_target(i, ph)
            a_target = self.ankle_nominal[i] + self.ankle_bias + self.ankle_ac[i] * math.cos(ph) + self.ankle_as[i] * math.sin(ph)
            out[f"hip_{leg}"] = self.kp * (h_target - state["hip_pos"][i]) - self.kd * state["hip_vel"][i]
            out[f"ankle_{leg}"] = self.kp * (a_target - state["ankle_pos"][i]) - self.kd * state["ankle_vel"][i]
        return out


def build_controller(config: dict):
    return PeriodicTorqueController(config)
'''

REFINED_CONTROLLER = PHASED_CONTROLLER.replace(
    "        return self.hip_bias + self.hs[i] * math.sin(ph)",
    "        return self.hip_bias + self.hs[i] * math.sin(ph) + self.hc[i] * math.cos(ph)",
).replace(
    '        self.ankle_as = _csv4(config, "leg_as", "0.2,0.2,0.2,0.2")',
    '        self.hc = _csv4(config, "leg_hc", "0.0,0.0,0.0,0.0")\n        self.ankle_as = _csv4(config, "leg_as", "0.2,0.2,0.2,0.2")',
)

GAIT_TEST = '''import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import build_controller


def state():
    return {
        "hip_pos": [0.0, 0.0, 0.0, 0.0], "ankle_pos": [1.0, -1.0, -1.0, 1.0],
        "hip_vel": [0.0] * 4, "ankle_vel": [0.0] * 4,
        "torso_z": 0.55, "up_z": 1.0, "distance_m": 0.0,
    }


class GaitControllerTest(unittest.TestCase):
    def test_phase_offsets_differentiate_legs(self):
        c = build_controller({"controller_mode": "phased_gait", "stride_freq": 0.25, "leg_phi": "0,-0.52,3.14,2.65"})
        c.reset()
        out = c.act(state())
        self.assertNotEqual(round(out["hip_1"], 4), round(out["hip_3"], 4))

    def test_returns_all_joints(self):
        c = build_controller({})
        c.reset()
        out = c.act(state())
        self.assertEqual(len(out), 8)
'''


class AntDemoAgent:
    def propose(self, evidence: dict[str, Any], repo_path: Path, branch_index: int = 0) -> StructuredChange:
        controller_path = repo_path / "controller.py"
        config_path = repo_path / "config.yaml"
        test_path = repo_path / "tests" / "test_gait.py"
        controller = controller_path.read_text(encoding="utf-8")
        config = config_path.read_text(encoding="utf-8")
        dead_sigs = {d.get("signature") for d in evidence.get("dead_ends_do_not_repeat", [])}

        # Stage 1: baseline is idle_bounce without phased offsets.
        if "phase_offsets" not in controller:
            if branch_index == 1:
                # Simpler uniform bound gait candidate (parallel competition alternative)
                cfg = STAGE1_CFG.replace("leg_hs: 0.46,0.46,0.66,0.32", "leg_hs: 0.45,0.45,0.45,0.45").replace("leg_ac: 0.38,0.38,-0.39,0.22", "leg_ac: 0.25,0.25,0.25,0.25").replace("leg_as: 0.21,0.21,0.14,0.34", "leg_as: 0.30,0.30,0.30,0.30")
                controller_path.write_text(PHASED_CONTROLLER, encoding="utf-8")
                config_path.write_text(cfg, encoding="utf-8")
                test_path.write_text(GAIT_TEST, encoding="utf-8")
                return StructuredChange(
                    diagnosis="Baseline bounces all legs synchronously; insufficient_progress dominates failures. Simple uniform bound phase offsets test coordinated gait.",
                    hypothesis="Driving front and rear leg pairs with uniform amplitudes in anti-phase produces forward locomotion, though leg geometry asymmetry may limit distance.",
                    change_type="structural", signature="uniform_bound_gait",
                    changed_files=["controller.py", "config.yaml", "tests/test_gait.py"],
                    expected_metric="Forward distance score rises from near 0 to positive meters-scale values",
                )
            controller_path.write_text(PHASED_CONTROLLER, encoding="utf-8")
            config_path.write_text(STAGE1_CFG, encoding="utf-8")
            test_path.write_text(GAIT_TEST, encoding="utf-8")
            return StructuredChange(
                diagnosis="Baseline applies identical phase to all four legs (insufficient_progress 10/10). Symmetric front/rear alternation with per-leg phase offsets is absent.",
                hypothesis="Introducing a 0.25 rad/step clock with per-leg phase offsets (~0, -0.52, 3.14, 2.65) and compliant PD gains forms a coordinated quadruped bound gait without tipping over.",
                change_type="structural", signature="phased_bound_gait",
                changed_files=["controller.py", "config.yaml", "tests/test_gait.py"],
                expected_metric="Net forward distance score rises well above baseline while avoiding fallen terminations",
            )

        # Stage 2: high-frequency overdrive (expected by hypothesis to speed up; physics shows it falls).
        if "ant_stride_overdrive" not in dead_sigs and "stride_freq: 0.43" not in config:
            # Only propose overdrive once; if it was already rejected we move to refinement below.
            config_path.write_text(OVERDRIVE_CFG, encoding="utf-8")
            return StructuredChange(
                diagnosis="Phased gait walks forward cleanly without falls, so stride speed may be limited by oscillation frequency and PD stiffness.",
                hypothesis="Raising stride frequency from 0.25 to 0.43 rad/step with stiffer kp=14 tracking will increase step cadence and boost forward distance.",
                change_type="scalar", signature="ant_stride_overdrive",
                changed_files=["config.yaml"],
                expected_metric="Higher forward distance and more target_reached episodes",
            )

        # Stage 3: per-leg hip cosine harmonics + refined amplitudes/phases.
        if "self.hc" not in controller:
            controller_path.write_text(REFINED_CONTROLLER, encoding="utf-8")
            config_path.write_text(REFINED_CFG, encoding="utf-8")
            return StructuredChange(
                diagnosis="The high-frequency overdrive hypothesis caused 9/10 fallen terminations and is in dead-end memory. Current gait uses only pure sin hip waves, which cannot express swing/stance asymmetry between leg groups.",
                hypothesis="Adding a second hip harmonic cos coefficient (hc) to decouple leg phasing and tuning per-leg amplitudes produces balanced push-off timing that reaches target_distance across unseen physics.",
                change_type="structural", signature="harmonic_coupled_gait",
                changed_files=["controller.py", "config.yaml"],
                expected_metric="Significantly higher net distance score and target_reached success rate on dev seeds without falling",
            )

        raise NoMoreProposals("AntDemoAgent curriculum complete: stable harmonic-coupled locomotion achieved.")
