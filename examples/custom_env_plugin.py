"""示例：用户自带业务环境插件 —— 零售仓库库存补货控制（纯 Python 零依赖）。

你可以把它当成接入自有业务系统的模板：只要继承 `hlrun.envs.Environment` 并实现：
- `reset(seed) -> dict` / `step(action) -> dict` / `close()`
- `is_valid_action(action) -> bool`（以及动作契约文字 `action_contract_text()`）
- 可选 `episode_kpis()` 返回自定义业务指标（会自动进入平台门禁与实验报告）
- 可选 `sample_synthetic_observation(rng, index)`（平台在计分前用 120 个合成观测测试策略鲁棒性）

然后在 `hlrun` 中用 `file.py:ClassName` 直接指定即可：
  hlrun experiment create \
    --env /Users/qyz/xysxx/examples/custom_env_plugin.py:InventoryReplenishmentEnv \
    --policy src/hlrun/templates/dispatch_policy \
    --seeds 1..10 --constraints '{"kpi_fill_rate": ">=0.7"}'
（默认策略模板使用 observation['actions'] 的动作索引接口，因此无需改模板也能直接开局！）
"""

from __future__ import annotations

import random
from typing import Any

from hlrun.envs import Environment
from hlrun.rendering import Canvas


class InventoryReplenishmentEnv(Environment):
    name = "inventory_replenishment"
    max_steps = 120
    reorder_options = (0, 20, 50, 100, 160)

    def __init__(self, max_steps: int | None = None, domain_shift: bool = False):
        if max_steps is not None:
            self.max_steps = int(max_steps)
        self.domain_shift = bool(domain_shift)

    def is_valid_action(self, action: Any) -> bool:
        return isinstance(action, int) and not isinstance(action, bool) and 0 <= action < len(self.reorder_options)

    def action_contract_text(self) -> str:
        return "act(observation: dict) -> int: index into observation['actions'] (0=补货0件, 1=20件, 2=50件, 3=100件, 4=160件)"

    def sample_synthetic_observation(self, rng: random.Random, index: int = 0) -> dict[str, Any]:
        obs = self.reset(seed=1000 + index)
        # Perturb stock and pipeline to stress extreme values
        obs["stock"] = rng.randint(0, 300)
        obs["backlog"] = rng.randint(0, 120)
        obs["in_transit"] = rng.randint(0, 200)
        return obs

    def reset(self, seed: int) -> dict[str, Any]:
        self.rng = random.Random(int(seed))
        self.stock = 140
        self.backlog = 0
        self.pipeline: list[tuple[int, int]] = []  # (arrival_day, qty)
        self.day = 0
        self.step_count = 0
        self.done = False
        self.termination_reason = None
        self.score = 1000
        self.holding_cost = 0
        self.stockout_units = 0
        self.fulfilled_units = 0
        self.orders_placed = 0
        self.illegal_actions = 0
        self._actions = [{"type": "reorder", "qty": q, "label": f"补货 {q} 件"} for q in self.reorder_options]
        self._holding_rate = self.rng.uniform(0.8, 1.2)
        return self._obs()

    def _obs(self) -> dict[str, Any]:
        in_transit = sum(q for _, q in self.pipeline)
        return {
            "stock": self.stock,
            "backlog": self.backlog,
            "in_transit": in_transit,
            "inventory_position": self.stock + in_transit - self.backlog,
            "holding_cost_so_far": round(self.holding_cost, 1),
            "stockout_units_so_far": self.stockout_units,
            "lead_time_hint_days": 4 if self.domain_shift else 3,
            "actions": list(self._actions),
            "score": round(self.score),
            "step": self.day,
        }

    def step(self, action: Any) -> dict[str, Any]:
        if self.done:
            raise RuntimeError("Episode is done")
        valid = self.is_valid_action(action)
        if not valid:
            self.illegal_actions += 1
            qty = 0
        else:
            qty = self.reorder_options[action]
        # Supplier lead time: 3 days in dev (with demand noise), longer 4-5 days & peak demand in holdout shift
        lead = self.rng.choice([3, 3, 4]) if not self.domain_shift else self.rng.choice([4, 5, 5])
        if qty > 0:
            self.orders_placed += 1
            self.pipeline.append((self.day + lead, qty))
        self.day += 1
        self.step_count += 1
        # Receive arrivals
        arrived = [q for d, q in self.pipeline if d <= self.day]
        self.pipeline = [(d, q) for d, q in self.pipeline if d > self.day]
        self.stock += sum(arrived)
        # Demand (higher demand burst in holdout)
        base_demand = self.rng.randint(18, 36) if not self.domain_shift else self.rng.randint(26, 46)
        demand = base_demand
        net = self.stock - (demand + self.backlog)
        if net >= 0:
            self.fulfilled_units += demand + self.backlog
            self.stock = net
            self.backlog = 0
        else:
            filled = max(0, self.stock)
            self.fulfilled_units += filled
            self.stockout_units += (-net)
            self.backlog = -net
            self.stock = 0
        # Backlog penalty accumulates
        self.holding_cost += self.stock * 0.6 + self.backlog * 6.0
        self.score = int(round(1000 + self.fulfilled_units * 4 - self.holding_cost - self.stockout_units * 12))
        if self.day >= self.max_steps:
            self.done = True
            fill_rate = self.fulfilled_units / max(1, self.fulfilled_units + self.stockout_units)
            self.termination_reason = "service_ok" if (fill_rate >= 0.85 and self.illegal_actions == 0) else "stockouts"
        return {
            "observation": self._obs(),
            "reward": 0.0,
            "terminated": self.done,
            "truncated": False,
            "action_valid": valid,
            "success": self.termination_reason == "service_ok",
            "termination_reason": self.termination_reason,
            "info": {"fill_rate": self.fulfilled_units / max(1, self.fulfilled_units + self.stockout_units)},
        }

    def episode_kpis(self) -> dict[str, float]:
        total = self.fulfilled_units + self.stockout_units
        return {
            "fill_rate": round(self.fulfilled_units / max(1, total), 4),
            "stockout_units": float(self.stockout_units),
            "holding_cost": round(self.holding_cost, 1),
            "illegal_actions": float(self.illegal_actions),
        }

    def trajectory_meta(self) -> dict[str, Any]:
        return {"view_kind": "metrics", "width": 520, "height": 360, "model_name": "Inventory Replenishment"}

    def extract_frame(self, observation: dict[str, Any]) -> dict[str, Any]:
        return {"step": self.day, "score": self.score, "on_time_rate": self.stock / 300.0, "queue_len": self.backlog}

    def render(self) -> bytes:
        c = Canvas(400, 200)
        c.rect(30, 40, min(340, self.stock), 40, (52, 152, 219))
        c.rect(30, 100, min(340, self.backlog * 2), 30, (220, 60, 60))
        return c.to_png()

    def close(self) -> None:
        pass
