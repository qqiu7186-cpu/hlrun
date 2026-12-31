"""Generic feature extractor for vector-observation environments."""


class StateDetector:
    def extract(self, observation: dict) -> dict:
        vec = observation.get("obs")
        if vec is None:
            vec = []
        if isinstance(vec, (int, float)):
            vec = [float(vec)]
        return {
            "obs": [float(v) for v in vec],
            "step": int(observation.get("step", 0)),
            "score": float(observation.get("score", observation.get("episode_return", 0.0))),
            "episode_return": float(observation.get("episode_return", observation.get("score", 0.0))),
            "last_reward": float(observation.get("last_reward", 0.0)),
            "action_space": observation.get("action_space") or {},
            "actions": observation.get("actions"),
        }
