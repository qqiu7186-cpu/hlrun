"""State detector for job-shop dispatch observations."""


class DispatchStateDetector:
    def extract(self, observation: dict) -> dict:
        machines = observation.get("machines", [])
        idle_count = sum(1 for m in machines if m.get("idle", False))
        return {
            "now": int(observation.get("now", 0)),
            "horizon": int(observation.get("horizon", 240)),
            "queue_len": int(observation.get("queue_len", 0)),
            "completed": int(observation.get("completed", 0)),
            "on_time_rate": float(observation.get("on_time_rate_so_far", 1.0)),
            "idle_machines": idle_count,
            "congestion": float(observation.get("queue_len", 0)) / max(1, idle_count),
            "actions": list(observation.get("actions", [])),
        }
