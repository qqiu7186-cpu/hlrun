# 通用启发式学习训练平台：任务规范（TaskSpec）与多环境接入指南

HLRun 是一个**领域无关的 Heuristic Learning（HL）训练平台**：训练的对象是**代码形式的 Heuristic System（HS：策略规则、状态检测器、控制器、配置、测试与显式记忆 `memory.md`）**，由 Coding Agent 消化实验证据后修改，不训练神经网络权重，也不依赖固定游戏或固定业务场景。

本文档说明如何在不修改平台源码的前提下，把一个**全新的领域/环境/优化任务**接入平台训练。

---

## 1. 三种任务接入方式

| 接入方式 | `env` 写法 | 适合场景 |
|---|---|---|
| **声明式任务规范 JSON** | `task_spec.json` 里的 `"env": "..."` | 任何任务的标准接入方式（推荐，可版本化存档与复现） |
| **Gymnasium 生态直连** | `gym:CartPole-v1`、`gym:MountainCar-v0`、`gym:HalfCheetah-v5` 等 | 所有 Gymnasium 离散（`Discrete`）或连续（`Box`）动作空间的单智能体环境 |
| **自定义 Python 环境插件** | `examples/custom_env_plugin.py:InventoryReplenishmentEnv`（`文件路径:类名`） | 自有业务仿真、离散事件模拟器、工业产线、组合优化评估器等 |
| **内置场景** | `breakout`、`ant`、`dispatch` | 开箱即用的 2D、MuJoCo 3D、排产业务基线 |

所有环境实现同一套契约：插件代码存放在**策略 Git 仓库之外**，Coding Agent 只能修改策略仓库里的文件，无法修改环境动力学、评分函数或隐藏留出种子。

---

## 2. 用 `task_spec.json` 声明一个训练任务

### 2.1 完整字段参考

```json
{
  "env": "gym:CartPole-v1",
  "task_name": "CartPole 倒立摆平衡训练",
  "template": "generic_policy",
  "fitness_metric": "score_mean",
  "direction": "maximize",
  "success_min_return": 475.0,
  "min_improvement_pct": 0.01,
  "min_mean_delta": null,
  "max_worst_regression": null,
  "max_holdout_regression": null,
  "constraints": { "illegal_actions": "<=0" },
  "kpi_labels": { "episode_return": "单局累计回报" },
  "env_params": { "max_steps": 500 },
  "python_executable": "",
  "domain_prompt": "这里写领域动力学/业务规则/物理量纲说明，原样注入 Agent 的 Prompt 与证据包……"
}
```

| 字段 | 默认值 | 说明 |
|---|---|---|
| `env` | `"breakout"` | 环境标识：`breakout` / `ant` / `dispatch` / `gym:<EnvID>` / `文件.py:类名` |
| `task_name` | 自动生成 | 人类可读任务名 |
| `template` | 内置或通用模板 | `generic_policy`（通用线性反馈基线，自动适配离散/Box/候选动作列表）、`dispatch_policy`、`default_policy`、`ant_policy`，或任意自定义初始策略目录绝对路径 |
| `domain_prompt` | `""` | **领域知识与提示**：告诉 LLM 状态各维含义、物理/业务约束、目标含义。完整写入 `evidence.domain_context` 和 API/session Prompt |
| `fitness_metric` | `"score_mean"` | 决定适应度的指标名：`score_mean`、`success_rate`，或任意业务 KPI（写成 `kpi_<指标名>`，例如 `kpi_holding_cost`、`kpi_on_time_rate`） |
| `direction` | `"maximize"` | `"maximize"` 越大越好，或 `"minimize"` 最小化成本/能耗/误差。平台内部统一换算为 **fitness 越大越好**（minimize 时 `fitness = -指标值`） |
| `success_min_return` | `null` | 单局累计回报 `score` ≥ 此阈值时判为 `success=True`（对 Gymnasium 环境尤其有用） |
| `min_improvement_pct` | 通用任务 `0.005`（0.5%）；内置场景 `null` | **相对最小提升比例**（如 `0.01` 表示至少提升父代适应度绝对值的 1%）。解决不同领域分值量级差异巨大、固定阈值失效的问题 |
| `min_mean_delta` | 通用任务 `null` | **绝对最小提升量**。若同时配置了 `min_mean_delta` 与 `min_improvement_pct`，取两者要求的较大值作为门槛 |
| `complexity_penalty` | `0.0` | 复杂度软惩罚系数（从目标函数中扣掉 `coeff * complexity_score`），引导更简洁的启发式规则 |
| `max_worst_regression` | 内置场景按历史值，通用任务 `null` | 最差单局分允许回退容差；设为 `null` 时不强制单局最差分下限（探索早期很有用） |
| `max_holdout_regression` | 内置场景按历史值，通用任务 `null` | 隐藏留出集适应度允许最大跌幅；设为 `null` 时不卡数值跌幅，但**硬约束在留出集上始终强制校验** |
| `constraints` | `{}` | 硬约束字典，格式 `{"指标名": ">=阈值" / "<=阈值"}`。支持 `score_mean`、`success_rate`、`illegal_actions` 以及 `kpi_<业务指标>`，例如 `{"kpi_fill_rate": ">=0.8"}`。dev 违反一票否决回滚；隐藏留出集违反同样拒绝晋升（且只回传通过/失败，不泄露留出数值） |
| `kpi_labels` | `{}` | Web 界面 KPI 中文显示名映射，前端会自动叠加到业务 KPI 标签上 |
| `env_params` | `{}` | 传给环境 `__init__` 的额外关键字参数（平台用 `inspect.signature` 自动过滤环境类不接受的参数）。`success_min_return` 也会自动注入 |
| `python_executable` | `""` | local 沙盒专用解释器路径（例如独立 venv 的 `bin/python`）；留空时平台对 `ant` 自动找 `.venv-3d`、对 `gym:` 自动找 `.venv-gym` |

### 2.2 门禁数学

设父代 run 的适应度为 `fit_p`（已经按 `direction` 归一化为越大越好），候选策略在 dev 种子上的适应度为 `fit_c`：

1. **源码与单测门禁**：变更白名单预检 → `tests/test_*.py` 单测 → 平台不可变 `contract_checks`（AST 源码安全审计 + 120 个合成观测上的动作合法性）。
2. **dev 适应度门禁**（非 `refactor` 分支）：`fit_c >= fit_p + max(min_mean_delta, abs(fit_p) * min_improvement_pct)`。
3. **dev 硬约束门禁**：`constraint_violations` 必须为空。
4. **隐藏留出集门禁**：在 Agent 永不可见的留出种子上独立评估；校验留出集硬约束必须全部通过（防“dev 达标、旺季/域偏移崩掉”的规则蒙混过关），并按配置检查留出跌幅。
5. **版本谱系**：通过则提交 Git、打 `vN` tag、更新 `champion`；拒绝则完整回滚，拒绝原因写进下一轮证据包的 `dead_ends_do_not_repeat`。

父代选择策略（`parent_strategy`）支持：`best`（当前冠军链式演化）、`score_child_prop`（分数×子代惩罚探索）、`tournament`（锦标赛抽样历史准入版本）、`random`。

---

## 3. 接入 Gymnasium 生态（`gym:<EnvID>`）

### 3.1 准备独立 Gymnasium 解释器
主平台保持零运行时依赖，Gymnasium 在独立 venv 中运行：
```bash
uv venv --python 3.12 .venv-gym
uv pip install --python .venv-gym/bin/python gymnasium
# 如果环境需要 Box2D 或 MuJoCo 物理扩展，装进同一个 .venv-gym 即可：
# uv pip install --python .venv-gym/bin/python swig && uv pip install --python .venv-gym/bin/python "gymnasium[box2d]"
```
平台在 local 沙盒下自动按顺序查找 `HLRUN_GYM_PYTHON` 环境变量、当前目录 `.venv-gym/bin/python`、仓库根目录 `.venv-gym/bin/python`，并在创建实验前预检 `import gymnasium` 可用。

### 3.2 观测与动作映射（无需写任何适配代码）
- **观测**：Gymnasium 原始观测（一维或高维数组、标量等）自动展平为 `observation['obs']`（浮点数列表）。同时提供 `observation['step']`、`observation['episode_return']`、`observation['last_reward']` 和 `observation['action_space']`。
- **离散动作 `Discrete(n)`**：`observation['action_space'] = {"type": "discrete", "n": n}`，策略 `act` 返回 `0..n-1` 整数。
- **连续动作 `Box(low, high)`**：`observation['action_space'] = {"type": "box", "low": [...], "high": [...], "dim": D}`，策略 `act` 返回长度 `D` 的浮点列表。越界或非有限动作会被计入 `illegal_actions` 并安全裁剪后喂给环境——因此你可以直接用约束 `{"illegal_actions": "<=0"}` 要求策略输出严格合法动作。
- **计分与成功判定**：`score_mean` 就是 Gymnasium 熟悉的**单局累计奖励均值**（episode return）。配置 `success_min_return`（例如 CartPole 的 `475`）后，单局回报达标记 `success=True`；未达满分时限而提前结束的回合终止原因标为 `early_termination`（会进入 `top_failure_classes` 供 Agent 分析）。
- **通用回放**：Gymnasium 轨迹以 `view_kind: "metrics"` 保存，Web 控制台回放页和独立 `seed_N.html` 自动绘制回报与各状态维随步数变化的折线图、游标与实时读数，支持点击画布任意时刻跳转——**平台无需为任何新 Gym 环境写前端画面代码**。

### 3.3 命令行运行示例
```bash
# 查看内置任务规范预设（含 CartPole 与 MountainCar 完整领域提示）
hlrun task presets

# 用声明式 JSON 创建实验并评估基线
hlrun experiment create --task-spec examples/task_spec_cartpole.json --name my-cartpole

# 接 OpenAI 兼容 API 直接自动演化 5 轮
export DEEPSEEK_API_KEY="你的密钥"
hlrun agent improve my-cartpole --agent api --api-model deepseek-chat \
  --api-base-url https://api.deepseek.com/v1 --max-iterations 5

# 或者用外部 Coding Agent 会话桥演化
hlrun agent improve my-cartpole --agent session
```
在 Web 控制台「新建实验」里也有专门的 **Gymnasium 环境** 页签，可直接填写任意 `gym:...` ID、领域提示词、优化方向、适应度指标与达标阈值。

---

## 4. 接入自定义 Python 环境插件（最小只需 `reset` 和 `step`）

平台 `hlrun.envs.Environment` 基类已经为所有钩子提供了领域无关默认实现，因此你的自定义环境**最少只需要写 `__init__`、`reset(seed)` 和 `step(action)`**：

```python
from hlrun.envs import Environment

class MyTaskEnv(Environment):
    def __init__(self, max_steps=None, domain_shift=False, difficulty=1.0):
        self.limit = max_steps or 200
        # domain_shift=True 时开启更严苛工况（隐藏留出集会自动传入 domain_shift=True）

    def reset(self, seed):
        # 固定随机种子初始化，返回 dict 观测（数值/列表字段均可）
        return {"obs": [0.0, 0.0, 0.0, 0.0], "step": 0, "score": 0.0}

    def step(self, action):
        # 推进物理/业务一步，返回统一结构：
        return {
            "observation": {"obs": [0.1, -0.2, 0.05, 0.3], "step": 1, "score": 12.5},
            "reward": 1.0,
            "terminated": False,   # 环境物理/任务终止（如撞毁、倒杆、达成终局）
            "truncated": False,    # 时间/步数上限截断
            "success": False,      # 本局是否成功（False 时 termination_reason 会进入失败分类）
            "termination_reason": None,
            "info": {},
        }
```

基类默认提供的便利行为：
- **`is_valid_action`**：若实例设置了 `self.action_space = {"type": "discrete", "n": k}` 或 `{"type": "box", "low": [...], "high": [...]}` 自动按空间校验；否则默认接受整数。复杂规则可覆写。
- **`render()`**：默认生成浅色数值条 PNG 末帧截图（无需 pygame/OpenGL）；也可自定义返回 PNG bytes。
- **`close()`**：默认空操作。
- **`sample_synthetic_observation(rng, index)`**：默认生成随机 `obs` 向量与 `action_space`；若你的策略读取特定字段名，覆写此方法返回贴近真实分布的合成观测供 120 次契约测试使用。
- **`episode_kpis()`**：返回业务 KPI 字典（如 `{"holding_cost": ..., "fill_rate": ...}`），自动求均值写进 `experiment.json`、账本和证据包 `business_kpis`，可用于 `kpi_xxx` 适应度或 `constraints`。
- **`trajectory_meta()` / `extract_frame()`**：默认返回 `view_kind: "metrics"` 和观测数值字典，自动驱动 Web 与 HTML 的通用时序折线回放。若你有图形化 2D 界面需求，可覆写 `extract_frame` 并参照 Breakout 输出图形字段。

`examples/custom_env_plugin.py`（库存补货插件）与 `examples/task_spec_inventory_min_cost.json`（以最小化库存成本为适应度）是一对完整可跑的示例：
```bash
hlrun experiment create --task-spec examples/task_spec_inventory_min_cost.json --name inventory-min-cost
```
