"""3D embodied locomotion environment: MuJoCo Ant quadruped continuous torque control.

Scoring and physics rules live on the platform side. Domain randomization is used
during dev episodes, while hidden holdout/audit episodes apply an additional
domain shift (lower friction, heavier torso, noisier initial state) that policies
cannot observe directly.
"""

from __future__ import annotations

import math
import random
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from ..rendering import Canvas
from .base import Environment

ASSET_XML = Path(__file__).resolve().parents[1] / "assets" / "mujoco" / "ant.xml"


class AntEnv(Environment):
    name = "ant"
    max_steps = 400
    target_distance = 6.5
    frame_skip = 5
    min_torso_height = 0.28
    min_up_axis = 0.35

    def __init__(self, max_steps: int | None = None, domain_shift: bool = False):
        if max_steps is not None:
            self.max_steps = int(max_steps)
        self.domain_shift = bool(domain_shift)
        try:
            import mujoco
            import numpy as np
        except ImportError as exc:
            raise ImportError(
                "3D MuJoCo Ant requires the optional 'mujoco' and 'numpy' packages. "
                "Install with: uv venv --python 3.12 .venv-3d && "
                "uv pip install --python .venv-3d/bin/python mujoco numpy"
            ) from exc
        self._mujoco = mujoco
        self._np = np
        self.model = mujoco.MjModel.from_xml_path(str(ASSET_XML))
        self.data = mujoco.MjData(self.model)
        self._base_friction = self.model.geom_friction.copy()
        self._base_mass = self.model.body_mass.copy()

        root = ET.parse(ASSET_XML).getroot()
        numeric = root.find("custom/numeric[@name='init_qpos']")
        self._init_qpos = np.array([float(x) for x in numeric.attrib["data"].split()], dtype=float)

        # Explicit joint-name -> actuator/qpos/qvel mappings (actuator order != joint order in Ant!)
        self.hip_q = {}
        self.ankle_q = {}
        self.hip_d = {}
        self.ankle_d = {}
        self.hip_act = {}
        self.ankle_act = {}
        self.actuator_joint_names = []
        for a in range(self.model.nu):
            j = int(self.model.actuator_trnid[a][0])
            jname = mujoco.mj_id2name(self.model, mujoco.mjtObj.mjOBJ_JOINT, j)
            self.actuator_joint_names.append(jname)
            qadr = int(self.model.jnt_qposadr[j])
            dadr = int(self.model.jnt_dofadr[j])
            self.actuator_joint_names  # keep explicit order for observations
            if jname.startswith("hip_"):
                leg = int(jname.split("_")[1])
                self.hip_q[leg] = qadr
                self.hip_d[leg] = dadr
                self.hip_act[leg] = a
            elif jname.startswith("ankle_"):
                leg = int(jname.split("_")[1])
                self.ankle_q[leg] = qadr
                self.ankle_d[leg] = dadr
                self.ankle_act[leg] = a
        self._ankle_init = {leg: float(self._init_qpos[self.ankle_q[leg]]) for leg in (1, 2, 3, 4)}
        self._capsule_geoms = [
            g for g in range(self.model.ngeom)
            if int(self.model.geom_type[g]) == 3  # mjGEOM_CAPSULE
        ]
        self._closed = False
        self._reset_counters()
        self.rng = np.random.default_rng(0)

    def _reset_counters(self) -> None:
        self.step_count = 0
        self.score = 0
        self.illegal_actions = 0
        self.direction_flips = 0
        self._prev_sign = 0
        self._last_dist = 0.0
        self.termination_reason: str | None = None
        self.done = True
        self.start_x = 0.0

    def is_valid_action(self, action: Any) -> bool:
        if isinstance(action, bool) or isinstance(action, (int, float, str)):
            return False
        try:
            vals = list(action)
        except TypeError:
            return False
        if len(vals) != 8:
            return False
        for v in vals:
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                return False
            if not math.isfinite(float(v)) or abs(float(v)) > 1.0 + 1e-9:
                return False
        return True

    def action_contract_text(self) -> str:
        return "act(observation: dict) -> list[float] of length 8 (torque controls in [-1, 1], actuator_joint_names order)"

    def sample_synthetic_observation(self, rng: random.Random, index: int = 0) -> dict[str, Any]:
        joints = {}
        for leg in (1, 2, 3, 4):
            joints[f"hip_{leg}"] = rng.uniform(-0.5, 0.5)
            joints[f"ankle_{leg}"] = rng.uniform(-1.25, 1.25)
        joints_vel = {k: rng.uniform(-4, 4) for k in joints}
        qdot = [rng.uniform(-6, 6) for _ in range(14)]
        return {
            "torso_x": rng.uniform(-3, 3),
            "torso_y": rng.uniform(-3, 3),
            "torso_z": rng.uniform(0.25, 0.85),
            "up_z": rng.uniform(-0.2, 1.0),
            "distance_m": round(rng.uniform(-3, 8), 4),
            "quat": [1.0, 0.0, 0.0, 0.0],
            "joint_pos": joints,
            "joint_vel": joints_vel,
            "qvel": qdot,
            "actuator_joint_names": self.actuator_joint_names,
            "target_distance_m": self.target_distance,
            "step": index,
        }

    def reset(self, seed: int) -> dict[str, Any]:
        np = self._np
        self.rng = np.random.default_rng(int(seed))
        self.model.geom_friction[:] = self._base_friction
        self.model.body_mass[:] = self._base_mass

        # Domain randomization draw order (fixed for reproducibility)
        fric = float(self.rng.uniform(0.85, 1.15))
        mass = float(self.rng.uniform(0.92, 1.08))
        if self.domain_shift:
            fric *= float(self.rng.uniform(0.6, 0.85))
            mass *= float(self.rng.uniform(1.05, 1.2))
        self.model.geom_friction[0, 0] = self._base_friction[0, 0] * fric
        self.model.body_mass[1] = self._base_mass[1] * mass

        self._mujoco.mj_resetData(self.model, self.data)
        q = self._init_qpos.copy()
        q[7:] += self.rng.uniform(-0.08, 0.08, 8)
        self.data.qpos[:] = q
        self.data.qvel[:] = self.rng.normal(0.0, 0.15 if self.domain_shift else 0.08, 14)
        self._mujoco.mj_forward(self.model, self.data)

        self._reset_counters()
        self.done = False
        self.start_x = float(self.data.qpos[0])
        return self._observation()

    def _observation(self) -> dict[str, Any]:
        q = self.data.qpos
        qw, qx, qy, qz = (float(v) for v in q[3:7])
        up_z = 1.0 - 2.0 * (qx * qx + qy * qy)
        joints = {
            f"hip_{leg}": round(float(q[self.hip_q[leg]]), 5)
            for leg in (1, 2, 3, 4)
        }
        for leg in (1, 2, 3, 4):
            joints[f"ankle_{leg}"] = round(float(q[self.ankle_q[leg]]), 5)
        joint_vel = {f"{kind}_{leg}": round(float(self.data.qvel[self.hip_d[leg] if kind == "hip" else self.ankle_d[leg]]), 5) for leg in (1, 2, 3, 4) for kind in ("hip", "ankle")}
        return {
            "torso_x": round(float(q[0]), 4),
            "torso_y": round(float(q[1]), 4),
            "torso_z": round(float(q[2]), 4),
            "up_z": round(up_z, 5),
            "distance_m": round(float(q[0]) - self.start_x, 4),
            "quat": [round(v, 5) for v in (qw, qx, qy, qz)],
            "joint_pos": joints,
            "joint_vel": joint_vel,
            "qvel": [round(float(v), 5) for v in self.data.qvel],
            "actuator_joint_names": self.actuator_joint_names,
            "target_distance_m": self.target_distance,
            "step": self.step_count,
        }

    def step(self, action: Any) -> dict[str, Any]:
        if self.done:
            raise RuntimeError("Episode is done; call reset() before stepping again")
        valid = self.is_valid_action(action)
        if not valid:
            self.illegal_actions += 1
            ctrl = self._np.zeros(8)
        else:
            ctrl = self._np.clip(self._np.asarray([float(v) for v in action], dtype=float), -1.0, 1.0)
        mean_torque = float(self._np.mean(ctrl))
        sign = 1 if mean_torque > 0.05 else (-1 if mean_torque < -0.05 else 0)
        if sign and self._prev_sign and sign != self._prev_sign:
            self.direction_flips += 1
        if sign:
            self._prev_sign = sign

        self.data.ctrl[:] = ctrl
        for _ in range(self.frame_skip):
            self._mujoco.mj_step(self.model, self.data)
        self.step_count += 1

        obs = self._observation()
        dist = float(self.data.qpos[0]) - self.start_x
        self.score = int(round(dist * 100))
        reward = float((dist - float(obs.get("_prev_dist", 0.0))) * 10.0) if "_prev_dist" in obs else 0.0
        # reward is cumulative progress delta since previous step; compute cleanly:
        prev_dist = getattr(self, "_last_dist", 0.0)
        reward = round((dist - prev_dist) * 10.0, 4)
        self._last_dist = dist

        up_z = float(obs["up_z"])
        torso_z = float(obs["torso_z"])
        terminated = False
        truncated = False
        if (
            torso_z < self.min_torso_height
            or up_z < self.min_up_axis
            or not all(math.isfinite(v) for v in self.data.qpos)
        ):
            self.done = True
            terminated = True
            self.termination_reason = "fallen"
            # Penalize falling forward ("slamming for distance") so crashing never beats stable walking.
            self.score -= 250
        elif dist >= self.target_distance:
            self.done = True
            terminated = True
            self.termination_reason = "target_reached"
            self.score += 200
        elif self.step_count >= self.max_steps:
            self.done = True
            truncated = True
            self.termination_reason = "insufficient_progress"

        info = {
            "distance_m": round(dist, 4),
            "torso_z": round(torso_z, 4),
            "up_z": round(up_z, 5),
            "remaining_to_target_m": round(max(0.0, self.target_distance - dist), 4),
            "friction_tan0": round(float(self.model.geom_friction[0, 0] / self._base_friction[0, 0]), 4),
            "illegal_actions": self.illegal_actions,
            "direction_flips": self.direction_flips,
        }
        return {
            "observation": self._observation(),
            "reward": reward,
            "terminated": terminated,
            "truncated": truncated,
            "action_valid": valid,
            "success": self.termination_reason == "target_reached",
            "termination_reason": self.termination_reason,
            "info": info,
        }

    def trajectory_meta(self) -> dict[str, Any]:
        return {
            "view_kind": "3d",
            "width": 400,
            "height": 300,
            "model_name": "MuJoCo Ant (8-DOF torque control)",
            "target_distance": self.target_distance,
        }

    def extract_frame(self, observation: dict[str, Any]) -> dict[str, Any]:
        np = self._np
        segs = []
        for g in self._capsule_geoms:
            center = self.data.geom_xpos[g]
            half_len = float(self.model.geom_size[g][1])
            # Local z-axis column of world rotation matrix (3x3 row-major)
            ax = self.data.geom_xmat[g]
            ux, uy, uz = float(ax[2]), float(ax[5]), float(ax[8])
            p0 = [round(float(center[k] - half_len * (ux, uy, uz)[k]), 3) for k in range(3)]
            p1 = [round(float(center[k] + half_len * (ux, uy, uz)[k]), 3) for k in range(3)]
            segs.append([p0[0], p0[1], p0[2], p1[0], p1[1], p1[2]])
        pos = self.data.xpos[1]  # torso body position
        return {
            "step": self.step_count,
            "torso": [round(float(pos[0]), 3), round(float(pos[1]), 3), round(float(pos[2]), 3)],
            "segs": segs,
            "score": self.score,
            "dist": round(float(self.data.qpos[0]) - self.start_x, 3),
        }

    def render(self) -> bytes:
        # Lightweight 2D projection of the 3D skeleton without needing OpenGL context
        c = Canvas(400, 300, background=(11, 19, 36))
        cx, cy, _ = float(self.data.xpos[1][0]), float(self.data.xpos[1][1]), 0.0
        # Top-down projection centered on torso
        for s in self.extract_frame({})["segs"]:
            for t in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0):
                x = s[0] * (1 - t) + s[3] * t
                y = s[1] * (1 - t) + s[4] * t
                px = int(200 + (x - cx) * 95)
                py = int(150 + (y - cy) * 95)
                if 0 <= px < 400 and 0 <= py < 300:
                    c.rect(px, py, 3, 3, (56, 189, 248))
        c.circle(200, 150, 8, (236, 240, 241))
        return c.to_png()

    def close(self) -> None:
        self._closed = True
