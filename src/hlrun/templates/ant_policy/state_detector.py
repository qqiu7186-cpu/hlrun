"""Extract structured proprioceptive state from raw MuJoCo Ant observation."""


class StateDetector:
    def extract(self, observation: dict) -> dict:
        jp = observation["joint_pos"]
        jv = observation["joint_vel"]
        return {
            "hip_pos": [float(jp[f"hip_{leg}"]) for leg in (1, 2, 3, 4)],
            "ankle_pos": [float(jp[f"ankle_{leg}"]) for leg in (1, 2, 3, 4)],
            "hip_vel": [float(jv[f"hip_{leg}"]) for leg in (1, 2, 3, 4)],
            "ankle_vel": [float(jv[f"ankle_{leg}"]) for leg in (1, 2, 3, 4)],
            "torso_z": float(observation["torso_z"]),
            "up_z": float(observation["up_z"]),
            "distance_m": float(observation["distance_m"]),
        }
