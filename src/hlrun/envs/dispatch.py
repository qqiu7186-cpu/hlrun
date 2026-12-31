"""Dynamic job-shop dispatching environment (zero-dependency industrial scenario).

Models heterogeneous parallel machines with family setup times, stochastic job
arrivals, priority weights and due dates. Policies pick an index into a candidate
action list (`valid` action index masking) for each decision point.

Dev episodes randomize workload parameters; hidden holdout/audit episodes apply a
demand surge shift (higher arrival rate, tighter due dates, more rush jobs) to test
whether evolved dispatching rules survive peak season conditions.
"""

from __future__ import annotations

import math
import random
from typing import Any

from ..rendering import Canvas
from .base import Environment


class DispatchEnv(Environment):
    name = "dispatch"
    max_steps = 500  # upper bound on policy decision steps (safety cap)
    horizon = 240    # simulation time horizon (integer ticks)
    num_machines = 4
    setup_ticks = 3
    target_on_time_rate = 0.60
    family_names = {0: "A", 1: "B", 2: "C"}
    priority_value = {1: 100, 2: 180, 3: 320}
    priority_weight = {1: 1, 2: 2, 3: 4}

    def __init__(self, max_steps: int | None = None, domain_shift: bool = False):
        if max_steps is not None:
            self.max_steps = int(max_steps)
        self.domain_shift = bool(domain_shift)
        # Machine 0 is a fast CNC-like machine (1.25x), others standard speed
        self.machine_speeds = [1.25, 1.0, 1.0, 1.0][: self.num_machines]
        self.dev_interval_range = (1.85, 2.15)
        self.dev_tightness_range = (1.08, 1.24)
        self.hold_interval_range = (1.40, 1.65)
        self.hold_tightness_range = (0.92, 1.06)
        self._rng = random.Random(0)
        self._arrivals: list[dict[str, Any]] = []
        self._arr_idx = 0
        self._reset_state()

    def _reset_state(self) -> None:
        self.now = 0
        self.step_count = 0
        self.machines = [
            {"id": m, "speed": self.machine_speeds[m], "busy_until": 0, "last_type": None, "current": None}
            for m in range(self.num_machines)
        ]
        self.waiting: list[dict[str, Any]] = []
        self.completed = 0
        self.on_time_count = 0
        self.total_tardiness = 0
        self.revenue = 0
        self.setup_cost = 0
        self.setups = 0
        self.illegal_actions = 0
        self.direction_flips = 0
        self._illegal_penalty = 0
        self.score = 0
        self._tard_cost = 0
        self._prev_step_score = 0
        self.done = True
        self.termination_reason: str | None = None
        self._actions: list[dict[str, Any]] = []

    def is_valid_action(self, action: Any) -> bool:
        return (
            isinstance(action, int)
            and not isinstance(action, bool)
            and 0 <= action < len(self._actions)
        )

    def action_contract_text(self) -> str:
        return (
            "act(observation: dict) -> int: index into observation['actions'] "
            "(0 <= index < len(observation['actions']); each item describes one candidate dispatch or 'hold')"
        )

    def sample_synthetic_observation(self, rng: random.Random, index: int = 0) -> dict[str, Any]:
        n_m = 4
        n_j = rng.randint(2, 8)
        actions = []
        for m in range(n_m):
            actions.append({
                "type": "dispatch", "machine": m, "job_id": 100 + m,
                "job_type": rng.randint(0, 2), "priority": rng.randint(1, 3),
                "due_in": rng.randint(-5, 40), "duration_est": rng.randint(4, 14),
                "changeover": rng.choice([0, 3]),
            })
        actions.append({"type": "hold"})
        self._actions = actions
        queue = [
            {"job_id": 100 + i, "type": rng.randint(0, 2), "work": rng.randint(5, 12), "priority": rng.randint(1, 3), "due_in": rng.randint(-10, 50), "age": rng.randint(0, 20)}
            for i in range(n_j)
        ]
        return {
            "now": rng.randint(0, 230),
            "horizon": self.horizon,
            "queue_len": n_j,
            "arrived": 30 + index,
            "completed": 25,
            "on_time_rate_so_far": round(rng.uniform(0.2, 0.95), 3),
            "setups_so_far": rng.randint(0, 10),
            "machines": [
                {"machine": m, "idle": m % 2 == 0, "last_type": rng.choice([None, 0, 1, 2]), "busy_remaining": rng.choice([0, 0, 4, 9])}
                for m in range(n_m)
            ],
            "queue": queue,
            "actions": actions,
            "score": rng.randint(-200, 8000),
            "step": index,
        }

    def reset(self, seed: int) -> dict[str, Any]:
        self._rng = random.Random(int(seed))
        self._reset_state()
        self.done = False

        # Workload parameters (dev randomization vs hidden holdout demand surge)
        interval_mean = self._rng.uniform(*self.dev_interval_range)
        tightness = self._rng.uniform(*self.dev_tightness_range)
        rush_share = self._rng.uniform(0.14, 0.22)
        if self.domain_shift:
            interval_mean = self._rng.uniform(*self.hold_interval_range)
            tightness = self._rng.uniform(*self.hold_tightness_range)
            rush_share = self._rng.uniform(0.24, 0.34)

        t = 0.0
        arrivals: list[dict[str, Any]] = []
        jid = 1
        while t < self.horizon:
            t += self._rng.expovariate(1.0 / interval_mean)
            if t >= self.horizon:
                break
            # Shorten remaining horizon so arrivals stay within horizon window cleanly
            arr_tick = int(t)
            work = self._rng.randint(5, 12)
            is_rush = self._rng.random() < rush_share
            prio = 3 if is_rush else self._rng.choices([1, 2], weights=[0.65, 0.35])[0]
            slack_window = max(10.0, (work * 2.6 + 6.0) * tightness * (0.78 if is_rush else 1.0))
            due = arr_tick + int(round(slack_window))
            jtype = self._rng.randint(0, 2)
            arrivals.append({
                "id": jid, "arrival": arr_tick, "work": work, "type": jtype,
                "priority": prio, "due": due,
            })
            jid += 1
        self._arrivals = arrivals
        self._arr_idx = 0
        self._ingest_arrivals_until(self.now)
        self._settle_completed_at(self.now)
        self._build_actions()
        self._update_score()
        return self._observation()

    def _ingest_arrivals_until(self, t: int) -> None:
        while self._arr_idx < len(self._arrivals) and self._arrivals[self._arr_idx]["arrival"] <= t:
            self.waiting.append(dict(self._arrivals[self._arr_idx]))
            self._arr_idx += 1

    def _settle_completed_at(self, t: int) -> None:
        for m in self.machines:
            cur = m["current"]
            if cur is not None and cur["finish_time"] <= t:
                tard = max(0, cur["finish_time"] - cur["due"])
                self.completed += 1
                if tard == 0:
                    self.on_time_count += 1
                self.total_tardiness += tard
                self.revenue += self.priority_value[cur["priority"]]
                self._tard_cost = getattr(self, "_tard_cost", 0) + tard * (8 * self.priority_weight[cur["priority"]])
                m["current"] = None

    def _est_duration(self, machine_id: int, work: int, jtype: int) -> int:
        m = self.machines[machine_id]
        changeover = self.setup_ticks if (m["last_type"] is not None and m["last_type"] != jtype) else 0
        return changeover + int(math.ceil(work / m["speed"]))

    def _build_actions(self) -> None:
        idle_machines = [m["id"] for m in self.machines if m["current"] is None]
        actions: list[dict[str, Any]] = []
        if self.waiting and idle_machines and self.now < self.horizon:
            # Candidate shortlist of representative jobs (keeps action list readable for policies & LLMs):
            # earliest-due 4 + highest-priority/weight 4 + shortest-work 4, deduplicated.
            pool: list[dict[str, Any]] = []
            seen_ids = set()

            def add_jobs(items):
                for j in items:
                    if j["id"] not in seen_ids and len(pool) < 14:
                        seen_ids.add(j["id"])
                        pool.append(j)

            add_jobs(sorted(self.waiting, key=lambda j: (j["due"], j["id"]))[:4])
            add_jobs(sorted(self.waiting, key=lambda j: (-j["priority"], j["due"], j["id"]))[:4])
            add_jobs(sorted(self.waiting, key=lambda j: (j["work"], j["due"], j["id"]))[:4])

            for m_id in idle_machines:
                for j in pool:
                    d_est = self._est_duration(m_id, j["work"], j["type"])
                    co = self.setup_ticks if (self.machines[m_id]["last_type"] is not None and self.machines[m_id]["last_type"] != j["type"]) else 0
                    actions.append({
                        "type": "dispatch",
                        "machine": m_id,
                        "job_id": j["id"],
                        "job_type": j["type"],
                        "priority": j["priority"],
                        "due_in": j["due"] - self.now,
                        "duration_est": d_est,
                        "changeover": co,
                    })
        actions.append({"type": "hold"})
        self._actions = actions

    def _update_score(self) -> None:
        tard_cost = getattr(self, "_tard_cost", 0)
        # Small ongoing lateness charge for jobs already past due and still unfinished (keeps pressure realistic)
        ongoing_late = sum(max(0, self.now - j["due"]) * 0.2 * self.priority_weight[j["priority"]] for j in self.waiting)
        self.score = int(round(self.revenue - tard_cost - self.setup_cost - self._illegal_penalty - ongoing_late * 2))

    def _observation(self) -> dict[str, Any]:
        queue_sorted = sorted(self.waiting, key=lambda j: (j["due"], j["id"]))[:16]
        q_summary = [
            {
                "job_id": j["id"], "type": j["type"], "work": j["work"], "priority": j["priority"],
                "due_in": j["due"] - self.now, "age": self.now - j["arrival"],
            }
            for j in queue_sorted
        ]
        m_summary = [
            {
                "machine": m["id"], "idle": m["current"] is None, "last_type": m["last_type"],
                "busy_remaining": max(0, m["busy_until"] - self.now),
            }
            for m in self.machines
        ]
        ot = (self.on_time_count / self.completed) if self.completed else 1.0
        return {
            "now": self.now,
            "horizon": self.horizon,
            "queue_len": len(self.waiting),
            "arrived": self._arr_idx,
            "completed": self.completed,
            "on_time_rate_so_far": round(ot, 4),
            "setups_so_far": self.setups,
            "machines": m_summary,
            "queue": q_summary,
            "actions": [dict(a) for a in self._actions],
            "score": self.score,
            "step": self.step_count,
        }

    def _advance_to_next_decision(self, min_ticks: int = 0) -> None:
        t_start = self.now
        """Advance simulation clock to next dispatch point, completion, arrival or horizon."""
        while True:
            # Settle any completions or arrivals at current clock first
            self._settle_completed_at(self.now)
            self._ingest_arrivals_until(self.now)
            idle_exists = any(m["current"] is None for m in self.machines)
            remaining_arrivals = self._arr_idx < len(self._arrivals)
            all_done = not remaining_arrivals and not self.waiting and all(m["current"] is None for m in self.machines)

            if self.now >= self.horizon or all_done:
                self.done = True
                break
            if idle_exists and self.waiting and (self.now - t_start) >= min_ticks:
                return

            next_times = []
            for m in self.machines:
                if m["current"] is not None:
                    next_times.append(m["busy_until"])
            if remaining_arrivals:
                next_times.append(self._arrivals[self._arr_idx]["arrival"])
            if not next_times:
                next_t = self.horizon
            else:
                next_t = min(next_times)
            self.now = min(self.horizon, max(self.now + 1, next_t))

    def step(self, action: Any) -> dict[str, Any]:
        if self.done:
            raise RuntimeError("Episode is done; call reset() before stepping again")
        valid = self.is_valid_action(action)
        self.step_count += 1
        if not valid:
            self.illegal_actions += 1
            self._illegal_penalty += 150
            chosen = {"type": "hold"}
        else:
            chosen = self._actions[int(action)]

        if chosen["type"] == "dispatch":
            m_id = chosen["machine"]
            j_id = chosen["job_id"]
            m = self.machines[m_id]
            job = next((j for j in self.waiting if j["id"] == j_id), None)
            if m["current"] is None and job is not None:
                self.waiting.remove(job)
                co = self.setup_ticks if (m["last_type"] is not None and m["last_type"] != job["type"]) else 0
                if co > 0:
                    self.setups += 1
                    self.setup_cost += 12
                dur = self._est_duration(m_id, job["work"], job["type"])
                m["last_type"] = job["type"]
                m["current"] = {
                    "job_id": job["id"], "due": job["due"], "priority": job["priority"],
                    "start": self.now, "finish_time": self.now + dur,
                }
                m["busy_until"] = self.now + dur

        self._advance_to_next_decision(min_ticks=2 if chosen["type"] == "hold" else 0)
        self._build_actions()
        if self.step_count >= self.max_steps:
            self.done = True

        if self.done:
            if self.illegal_actions > 0:
                self.termination_reason = "illegal_actions"
            else:
                on_time_rate = (self.on_time_count / self.completed) if self.completed else 0.0
                self.termination_reason = "target_met" if on_time_rate >= self.target_on_time_rate else "deadline_misses"
            # Unfinished work penalty at end so leaving profitable orders unfinished hurts
            unfinished = list(self.waiting)
            for m in self.machines:
                if m["current"] is not None:
                    unfinished.append(m["current"])
            leftover_pen = sum(self.priority_value.get(u.get("priority", 1), 100) for u in unfinished) * 0.45
            tard_cost = getattr(self, "_tard_cost", 0)
            self.score = int(round(self.revenue - tard_cost - self.setup_cost - self._illegal_penalty - leftover_pen))

        success = (self.termination_reason == "target_met") and self.illegal_actions == 0
        info = {
            "on_time_rate": round((self.on_time_count / self.completed) if self.completed else 0.0, 4),
            "completed": self.completed,
            "queue_len": len(self.waiting),
            "setups": self.setups,
            "illegal_actions": self.illegal_actions,
        }
        prev_s = self._prev_step_score
        self._prev_step_score = self.score
        return {
            "observation": self._observation(),
            "reward": float(self.score - prev_s),
            "terminated": self.done,
            "truncated": False,
            "action_valid": valid,
            "success": success,
            "termination_reason": self.termination_reason,
            "info": info,
        }

    def episode_kpis(self) -> dict[str, float]:
        on_time = (self.on_time_count / self.completed) if self.completed else 0.0
        avg_tard = (self.total_tardiness / self.completed) if self.completed else 0.0
        return {
            "on_time_rate": round(on_time, 4),
            "avg_tardiness": round(avg_tard, 3),
            "completed_jobs": float(self.completed),
            "setups": float(self.setups),
            "setup_cost": float(self.setup_cost),
            "illegal_actions": float(self.illegal_actions),
        }

    def trajectory_meta(self) -> dict[str, Any]:
        return {
            "view_kind": "metrics",
            "width": 520,
            "height": 360,
            "model_name": "Dynamic Job-Shop Dispatch (4 machines, setup & due dates)",
            "target_on_time_rate": self.target_on_time_rate,
        }

    def extract_frame(self, observation: dict[str, Any]) -> dict[str, Any]:
        return {
            "step": self.step_count,
            "now": self.now,
            "score": self.score,
            "on_time_rate": observation.get("on_time_rate_so_far", 1.0),
            "queue_len": observation.get("queue_len", 0),
        }

    def render(self) -> bytes:
        c = Canvas(400, 240, background=(248, 249, 250))
        colors = [(230, 81, 81), (52, 152, 219), (46, 204, 113)]
        for i, m in enumerate(self.machines):
            y = 40 + i * 44
            c.rect(20, y, 360, 26, (232, 236, 240))
            cur = m["current"]
            if cur is not None:
                frac = max(0.0, min(1.0, (self.now - cur["start"]) / max(1, cur["finish_time"] - cur["start"])))
                c.rect(20, y, int(360 * frac), 26, colors[0])
            else:
                c.rect(20, y, 30, 26, (120, 180, 130))
        return c.to_png()

    def close(self) -> None:
        pass
