"""Pure control-intent rule: u = weights · obs + bias.

Returns a scalar control signal (or list of signals) in physical/feedback units.
`policy.py` handles conversion into the environment's exact action contract.
"""


def _parse_floats(val, default=None):
    if isinstance(val, (list, tuple)):
        return [float(v) for v in val]
    if isinstance(val, (int, float)):
        return [float(val)]
    out = []
    for part in str(val or "").split(","):
        part = part.strip()
        if part:
            try:
                out.append(float(part))
            except ValueError:
                pass
    return out or list(default or [])


def build_controller(config: dict):
    return LinearFeedbackController(config)


class LinearFeedbackController:
    def __init__(self, config: dict):
        self.weights = _parse_floats(config.get("weights", "1.0"), [1.0])
        self.bias = float(config.get("bias", 0.0) or 0.0)

    def reset(self) -> None:
        pass

    def select(self, state: dict, observation: dict | None = None):
        obs = state["obs"]
        return self.bias + sum(w * (obs[i] if i < len(obs) else 0.0) for i, w in enumerate(self.weights))
