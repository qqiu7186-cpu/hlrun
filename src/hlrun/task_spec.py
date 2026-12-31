"""Universal, domain-agnostic task specification for Heuristic Learning training.

A TaskSpec is a plain JSON-serializable dict stored in `manifest["task_spec"]`.
It decouples HLRun's orchestration and gates from any specific game or business
domain. Users can define new tasks via JSON / Web API without touching platform code:

  {
    "task_name": "cartpole_balance",
    "env": "gym:CartPole-v1",              # or breakout/ant/dispatch or /path/file.py:Class
    "domain_prompt": "Domain physics, rules and context for the Coding Agent...",
    "fitness_metric": "score_mean",        # score_mean | success_rate | kpi_<name> | any summary key
    "direction": "maximize",               # "maximize" or "minimize"
    "success_min_return": 475,             # optional: episode score >= threshold means success
    "constraints": {"kpi_episode_return": ">=450"},
    "kpi_labels": {"episode_return": "单局回报"},
    "min_improvement_pct": 0.005,          # relative minimum gain (0.5% of parent fitness)
    "complexity_penalty": 0.0,             # soft penalty per unit complexity_score
    "env_params": {"max_steps": 500},      # extra kwargs for Environment constructor
    "template": "generic_policy",          # built-in template name or absolute template path
    "python_executable": ""                # optional interpreter override for local sandbox
  }

Existing experiments without `manifest["task_spec"]` keep their exact legacy behavior.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

SRC_ROOT = Path(__file__).resolve().parents[1]


def default_task_spec(env_name: str) -> dict[str, Any]:
    """Default spec per built-in env (preserving historical gate thresholds)."""
    if env_name == "breakout":
        return {
            "task_name": "breakout",
            "domain_prompt": "",
            "fitness_metric": "score_mean",
            "direction": "maximize",
            "min_improvement_pct": None,
            "complexity_penalty": 0.0,
            "template": "default_policy",
        }
    if env_name in ("ant", "mujoco_ant"):
        return {
            "task_name": "mujoco_ant",
            "domain_prompt": "",
            "fitness_metric": "score_mean",
            "direction": "maximize",
            "min_improvement_pct": None,
            "complexity_penalty": 0.0,
            "template": "ant_policy",
        }
    if env_name == "dispatch":
        return {
            "task_name": "dispatch",
            "domain_prompt": (
                "4 台异构机台（机器 0 速度 1.25x，其余 1.0x），工单有不同型号（换型产生 changeover 准备时间）、"
                "交期 due_in 和优先级 priority。候选动作在 observation['actions'] 列表中，策略返回该列表的整数索引。"
                "隐藏留出集为更高负载的旺季工况，需避免只在平稳负载有效的极端规则。"
            ),
            "fitness_metric": "score_mean",
            "direction": "maximize",
            "min_improvement_pct": None,
            "complexity_penalty": 0.0,
            "template": "dispatch_policy",
        }
    # General tasks (custom plugins, gym: environments, unknown)
    return {
        "task_name": env_name[:64],
        "domain_prompt": "",
        "fitness_metric": "score_mean",
        "direction": "maximize",
        "min_improvement_pct": 0.005,  # 0.5% relative improvement by default for unknown-scale domains
        "complexity_penalty": 0.0,
        "template": ("dispatch_policy" if ":" in env_name else "generic_policy"),
    }


def normalize_task_spec(
    raw: dict[str, Any] | None,
    env_name: str,
    constraints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    base = default_task_spec(env_name)
    if raw:
        for k, v in raw.items():
            if v is not None:
                base[k] = v
    if constraints is not None:
        base["constraints"] = constraints
    base.setdefault("constraints", {})
    direction = str(base.get("direction", "maximize")).lower()
    if direction not in ("maximize", "minimize"):
        raise ValueError(f"task_spec.direction must be 'maximize' or 'minimize' (got {direction!r})")
    base["direction"] = direction
    if base.get("min_improvement_pct") is not None:
        base["min_improvement_pct"] = float(base["min_improvement_pct"])
        if base["min_improvement_pct"] < 0:
            raise ValueError("task_spec.min_improvement_pct must be >= 0")
    base["complexity_penalty"] = float(base.get("complexity_penalty") or 0.0)
    base["fitness_metric"] = str(base.get("fitness_metric") or "score_mean")
    base["domain_prompt"] = str(base.get("domain_prompt") or "")
    base["kpi_labels"] = dict(base.get("kpi_labels") or {})
    base["env_params"] = dict(base.get("env_params") or {})
    return base


def compute_fitness(metrics: dict[str, Any] | None, spec: dict[str, Any] | None) -> float | None:
    """Scalar fitness where LARGER is always better (minimize metrics are negated)."""
    if not metrics:
        return None
    spec = spec or {}
    metric_name = str(spec.get("fitness_metric") or "score_mean")
    value: Any = None
    if metric_name.startswith("kpi_"):
        value = (metrics.get("kpis") or {}).get(metric_name[4:])
    if value is None:
        value = metrics.get(metric_name)
    if value is None and metric_name != "score_mean":
        value = (metrics.get("kpis") or {}).get(metric_name)
    if value is None:
        return None
    try:
        fval = float(value)
    except (TypeError, ValueError):
        return None
    if spec.get("direction", "maximize") == "minimize":
        fval = -fval
    return fval


def template_dir_for_spec(spec: dict[str, Any], src_root: Path = SRC_ROOT) -> Path:
    tpl = str(spec.get("template") or "generic_policy")
    if tpl in ("default_policy", "ant_policy", "dispatch_policy", "generic_policy"):
        return src_root / "hlrun" / "templates" / tpl
    p = Path(tpl).expanduser()
    if not (p / "policy.py").is_file():
        raise FileNotFoundError(f"Task template directory has no policy.py: {p}")
    return p.resolve()


def resolve_python_executable_for_env(env_name: str, repo_root: Path, requested: str = "") -> str:
    """Auto-locate the interpreter with required extras (mujoco / gymnasium) for local sandbox."""
    import os

    if requested:
        return requested
    candidates: list[Path] = []
    if env_name in ("ant", "mujoco_ant"):
        if os.environ.get("HLRUN_MUJOCO_PYTHON"):
            candidates.append(Path(os.environ["HLRUN_MUJOCO_PYTHON"]))
        candidates.extend([
            Path.cwd() / ".venv-3d" / "bin" / "python",
            repo_root / ".venv-3d" / "bin" / "python",
            SRC_ROOT.parent / ".venv-3d" / "bin" / "python",
        ])
    elif env_name.startswith("gym:"):
        if os.environ.get("HLRUN_GYM_PYTHON"):
            candidates.append(Path(os.environ["HLRUN_GYM_PYTHON"]))
        candidates.extend([
            Path.cwd() / ".venv-gym" / "bin" / "python",
            repo_root / ".venv-gym" / "bin" / "python",
            SRC_ROOT.parent / ".venv-gym" / "bin" / "python",
        ])
    for c in candidates:
        if c.exists():
            return str(Path(os.path.abspath(str(c))))
    return ""


PRESET_TASKS: list[dict[str, Any]] = [
    {
        "label": "工业排产调度（内置业务场景）",
        "task_spec": {
            "env": "dispatch", "task_name": "动态工单排产", "template": "dispatch_policy",
            "domain_prompt": default_task_spec("dispatch")["domain_prompt"],
            "constraints": {"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"},
            "direction": "maximize", "fitness_metric": "score_mean", "min_mean_delta": 500.0,
        },
    },
    {
        "label": "Gymnasium 经典控制：CartPole-v1 小车倒立摆",
        "task_spec": {
            "env": "gym:CartPole-v1", "task_name": "CartPole 倒立摆平衡", "template": "generic_policy",
            "fitness_metric": "score_mean", "direction": "maximize", "success_min_return": 475.0,
            "min_improvement_pct": 0.0, "max_worst_regression": None, "max_holdout_regression": None,
            "constraints": {"illegal_actions": "<=0"},
            "kpi_labels": {"episode_return": "单局累计回报", "mean_reward": "平均每步奖励"},
            "env_params": {"max_steps": 500},
            "domain_prompt": (
                "Gymnasium 经典控制环境 CartPole-v1：一根杆子铰接在小车上。每步返回奖励 +1，总回报即存活步数（满分 500）。"
                "观测 obs['obs'] 是长度 4 的向量：[小车位置 x (阈值 ±2.4m), 小车速度 v, 杆子角度 theta (阈值 ±12°≈±0.2095 rad), 角速度 omega]。"
                "action_space 为 {'type':'discrete','n':2}：动作 0 向左推车，动作 1 向右推车。失败（terminated）原因 early_termination 通常意味着"
                "角度或位置超出边界；time_limit 表示存活满 500 步未倒下。目标是设计状态反馈控制器使杆平衡并同时收敛小车位置。"
            ),
        },
    },
    {
        "label": "Gymnasium 经典控制：MountainCar-v0 爬山车",
        "task_spec": {
            "env": "gym:MountainCar-v0", "task_name": "MountainCar 势能积累", "template": "generic_policy",
            "fitness_metric": "score_mean", "direction": "maximize", "success_min_return": -110.0,
            "min_improvement_pct": 0.005, "max_worst_regression": None, "max_holdout_regression": None,
            "constraints": {"illegal_actions": "<=0"},
            "env_params": {"max_steps": 200},
            "domain_prompt": (
                "Gymnasium MountainCar-v0：小车必须在山谷间来回摆动积累势能冲上右侧山顶（位置达到 0.5）。"
                "obs['obs'] 长度 2：[position in -1.2..0.6, velocity in -0.07..0.07]，初始位置约 -0.5。动作离散 n=3：0=左加速，1=不推，2=右加速。"
                "每步奖励 -1，越早到达山顶单局总回报越高（越接近 0 越好）。"
            ),
        },
    },
]
