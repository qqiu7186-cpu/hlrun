"""Baseline locomotion controller: uniform in-phase hip/ankle bounce (weak)."""

import math


def _csv4(cfg: dict, key: str, default: str) -> list[float]:
    vals = [float(x) for x in str(cfg.get(key, default)).split(",")]
    return (vals + [0.0] * 4)[:4]


class PeriodicTorqueController:
    """PD torque tracking of sinusoidal joint references in [-1, 1] actuator space."""

    def __init__(self, config: dict):
        self.w = float(config.get("stride_freq", 0.18))
        self.kp = float(config.get("gain_kp", 3.0))
        self.kd = float(config.get("gain_kd", 0.8))
        self.hip_bias = float(config.get("hip_bias", 0.0))
        self.ankle_bias = float(config.get("ankle_bias", 0.0))
        self.ankle_nominal = _csv4(config, "ankle_nominal", "1.0,-1.0,-1.0,1.0")
        self.hs = _csv4(config, "leg_hs", "0.12,0.12,0.12,0.12")
        self.ankle_as = _csv4(config, "leg_as", "0.08,0.08,0.08,0.08")
        self.ankle_ac = _csv4(config, "leg_ac", "0.0,0.0,0.0,0.0")
        self.mode = str(config.get("controller_mode", "idle_bounce"))
        self.phase = 0.0

    def reset(self) -> None:
        self.phase = 0.0

    def act(self, state: dict) -> dict[str, float]:
        self.phase += self.w
        out: dict[str, float] = {}
        for i, leg in enumerate((1, 2, 3, 4)):
            # Baseline drives all legs in phase; phase offsets are only used in gait mode.
            ph = self.phase if self.mode == "idle_bounce" else self.phase
            h_target = self.hip_bias + self.hs[i] * math.sin(ph)
            a_target = self.ankle_nominal[i] + self.ankle_bias + self.ankle_ac[i] * math.cos(ph) + self.ankle_as[i] * math.sin(ph)
            out[f"hip_{leg}"] = self.kp * (h_target - state["hip_pos"][i]) - self.kd * state["hip_vel"][i]
            out[f"ankle_{leg}"] = self.kp * (a_target - state["ankle_pos"][i]) - self.kd * state["ankle_vel"][i]
        return out


def build_controller(config: dict):
    return PeriodicTorqueController(config)
