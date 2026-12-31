"""Baseline shop-floor rule: First-In-First-Out (earliest arrival job_id first)."""


def build_controller(config: dict):
    return FifoDispatchRule(config)


class FifoDispatchRule:
    def __init__(self, config: dict):
        self.config = dict(config)

    def reset(self) -> None:
        pass

    def select(self, state: dict) -> int:
        actions = state["actions"]
        # Pick earliest arrived job (smallest job_id); if none available, 'hold' (last action).
        best_idx = len(actions) - 1
        best_job = float("inf")
        found_any_job = False
        for i, a in enumerate(actions):
            if a.get("type") == "dispatch":
                jid = a.get("job_id")
                if jid is None:
                    continue
                found_any_job = True
                if jid < best_job:
                    best_job = jid
                    best_idx = i
        if not found_any_job and actions:
            # Generic actions without job_id (e.g. discrete quantity options): pick middle candidate as baseline
            best_idx = len(actions) // 2
        if 0 <= best_idx < len(actions):
            return best_idx
        return max(0, len(actions) - 1)
