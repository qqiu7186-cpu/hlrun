# 通用启发式学习训练平台实录报告

本报告记录 HLRun 演进为**领域无关的通用 Heuristic Learning（HL）训练平台**后的架构落地情况，以及两场**完全由真实 LLM Coding Agent 驱动（非内置剧本 DemoAgent）**的跨领域训练实验结果。

---

## 一、为什么它是“通用训练平台”而不是“几个演示环境的组合”

### 1. 平台核心与环境彻底解耦
- **统一声明式任务规范 `TaskSpec`**（`src/hlrun/task_spec.py`，存入 `manifest.json` 的 `task_spec` 字段）：通过一份 JSON 就能声明任务的环境入口、领域背景提示词（`domain_prompt`）、适应度指标（`score_mean`、`success_rate` 或任意 `kpi_<业务指标>`）、优化方向（`maximize` / `minimize`）、单局达标回报阈值（`success_min_return`）、硬约束（`constraints`）、相对最小提升阈值（`min_improvement_pct`）与 KPI 显示标签（`kpi_labels`）。
- **三种接入通道全部走同一套训练闭环**（证据包 → Coding Agent 提案 → 变更白名单预检 → 单测 + 不可变契约测试 → dev 门禁 → 隐藏留出集门禁 → Git 谱系或回滚）：
  - 内置场景（`breakout` / `ant` / `dispatch`）；
  - **Gymnasium 生态通用适配器**（`gym:<EnvID>`，`src/hlrun/envs/gym_adapter.py`）：支持任意 `Discrete` / `Box` 动作空间，观测自动展平为 `obs['obs']` 并附带 `action_space` 描述；越界动作自动计入 `illegal_actions` 并安全裁剪；`score_mean` 即单局累计回报；隐藏留出集自动在隔离的未见种子上评估。
  - **外部自定义 Python 插件**（`path/file.py:ClassName`）：基类 `Environment` 补齐了通用默认实现（`is_valid_action`、`sample_synthetic_observation`、`trajectory_meta`、`extract_frame`、`render`、`close`），**用户最小只需写 `reset` 和 `step`**；构造参数用 `inspect.signature` 自动过滤注入，支持同目录兄弟模块导入，Docker 沙盒自动只读挂载插件文件。
- **跨解释器沙盒隔离**：主平台 Python 环境保持零第三方依赖；MuJoCo 任务在 `.venv-3d` 运行，Gymnasium 任务自动定位并在 `.venv-gym` 运行（支持 `HLRUN_GYM_PYTHON` 或 `task_spec.python_executable` 覆盖）。
- **门禁数学泛化**：内部统一计算 `fitness`（恒为越大越好，`minimize` 任务自动取负适应度，账本新增 `fitness` 列持久化）。门禁支持绝对阈值与相对提升比例阈值组合（`max(min_mean_delta, |parent_fit| * min_improvement_pct)`）、复杂度软惩罚与 `std_penalty`，父代选择策略支持 `best` / `score_child_prop` / `tournament` / `random`。
- **修复了一处真实安全/泛化漏洞**：原 `_evaluate_sealed_holdout` 没有把 `constraints` 传给 `evaluate_policy`，导致隐藏留出集硬约束形同虚设。修复后，隐藏留出集硬约束真实生效（曾成功拦下一项 dev 准时率达标、但旺季准时率低于 35% 的排产候选）。
- **通用时序回放**：默认轨迹 `view_kind: "metrics"` 在 Web 控制台和独立 HTML 中自动渲染上下双面板折线图（上方累计指标、下方可切换状态维度）并带真实数值刻度与游标实时读数，接入任何新环境**不需要写任何前端画面代码**。
- **Web 与 CLI 通用化**：新建实验页新增 Gymnasium 页签（任意环境 ID、`success_min_return`、`domain_prompt`、优化方向、适应度指标名、相对提升阈值），后端新增 `GET /api/task-presets` 与 `/api/template?env=generic`，CLI 新增 `--task-spec` 与 `hlrun task presets`。
- 使用指南见 [`docs/UNIVERSAL_TASKS.md`](./UNIVERSAL_TASKS.md)。

---

## 二、通用生态实战：真实 LLM 演化 Gymnasium `CartPole-v1`（实验 `gym-cartpole-hl`）

- **任务定义**：通过 `examples/task_spec_cartpole.json` 声明，`env="gym:CartPole-v1"`、模板 `generic_policy`、`success_min_return=475`、`min_improvement_pct=1%`、硬约束 `illegal_actions <= 0`，领域知识全部通过 `domain_prompt` 注入。**平台核心代码没有任何 CartPole 专用分支。**
- **Coding Agent**：独立的 Codex 类 LLM 子代理会话，通过 `ExternalSessionAgent` 文件桥接自主连续执行 3 轮。
- **种子**：dev `1..10`（Agent 可见），隐藏留出 `3000..3009`（Agent 全程未访问）。

| 轮次 | 提案签名 | 类型 | 平台结果 | Dev 均分 / 成功率 |
|---|---|---|---|---|
| 基线 | `v1`（线性基线只按 `x` 阈值切换） | baseline | accepted `v1` | **9.5** / 0%（全部 `early_termination`） |
| 第 1 轮 | `lqr_full_state_angle_feedback` | structural | **accepted `v2`** | **500.0（满分）** / **100%** |
| 第 2 轮 | `probe_lqr_basin_perturbation_grid` | probe | 探针记录（`probe-r0003`），保留满分策略 | 探针 4,680 步扰动测量结论回传下一轮 |
| 第 3 轮 | `consolidate_lqr_physics_and_probe_memory` | memory | 纯 `memory.md` 记忆沉淀，保留 `v2` | **500.0** / **100%** |

- **隐藏留出集**：`v2` 在未见的留出种子上同样取得 **500.0 分、成功率 100%**（基线留出均分为 9.3）。
- **Agent 自主推导出的控制律与物理规律**（写入 `controller.py` / `config.yaml` 和 `memory.md`）：
  - 控制律 `u = 1.0*x + 1.4*v + 26.0*theta + 4.5*omega`（权重比角度主导，右倾右推恢复力矩）；
  - 它通过第 2 轮探针实验测量并记录了非直觉规律：bang-bang 控制下负的小车位置权重会激发位置—角度耦合正反馈导致超界，而小幅正系数反而形成有界微幅极限环（常态位移约 0.32m）。
  - 发现分数封顶 500 无法继续靠得分晋升时，主动切换到平台原生 `probe` 分支做吸引域扰动测量，再将结论沉淀到 `memory.md`——完整体现了翁家翌所定义的“Coding Agent 维护 HS（含测试、探针与显式记忆）”的 HL 形态。

![Gymnasium CartPole 演化概览](screenshots/16-gym-universal-overview.png)
![通用时序回放（双面板折线图与状态维度切换）](screenshots/17-gym-metrics-replay.png)

---

## 三、业务场景实战：真实 LLM 演化工业排产 `dispatch`（实验 `prod-dispatch-hl`）

- **任务**：动态异构机台派工排产（含换线成本、交期、优先级），隐藏留出集为**订单更密、交期更紧的旺季工况**；硬约束 `kpi_on_time_rate >= 0.35`、`illegal_actions <= 0`。
- **Coding Agent**：独立 LLM 子代理会话自主连续跑满 5 轮（自己写代码、跑本地探针与测试、维护 `memory.md`）。

### 版本谱系（平台正式门禁结果）
| 版本 | 轮次签名 | 门禁结果 | Dev10 均分 | Dev 准时率 | 平均延期 | 换线次数 |
|---|---|---|---:|---:|---:|---:|
| `v1` | 初始 FIFO 基线 | accepted | 291.1 | 49.73% | 7.77 | 60.1 |
| `v2` | `atcs_workdur_urgency_setup_tardiness_v1` | accepted | 15,254.9 | 93.51% | 0.74 | 29.0 |
| `v3` | `value_weight_atcs_with_zero_hold_gate` | accepted | 15,818.3 | **97.85%** | 0.08 | — |
| — | `family_coverage_diversity_atcs` | **rejected**（+357.4 < 500 门槛） | 16,175.7 | 96.66% | — | — |
| — | `soon_free_machine_regret_atcs` | **rejected**（+245.5 < 500 门槛） | 16,063.8 | 97.21% | — | — |
| `v4` | `horizon_dominance_throughput_atcs` | **accepted（最终 Champion）** | **16,355.9** | **97.02%** | ~0.08 | 显著降低 |

第 3、4 轮候选分数高于 `v3`，但因未满足 `min_mean_delta=500` 提升门槛被平台严格拒绝回滚，Agent 随后在 `memory.md` 中分析了原因并调整搜索方法，在第 5 轮用“期末完工支配 + 高吞吐短单 ATCS + 负分准入控制（hold）”结构突破门禁晋升 `v4`。

### 独立全新种子泛化复测（Agent 从未接触过的种子区间）
对最终 `v4` 与 FIFO 基线 `v1` 在 50 个全新常规负载种子（`60000–60049`）和 30 个全新旺季峰值种子（`70000–70029`）上独立评估，原始数据存于 `docs/dispatch_unseen_benchmark.json`：

| 评估分布 | 指标 | FIFO `v1` | LLM 演化 `v4` | 提升 |
|---|---|---:|---:|---|
| **常规全新种子**（50 局） | 净收益均分 | -2,384.9 | **16,395.7** | 由负转正，净增 18,780 |
| | 准时交付率 | 49.08% | **97.76%** | +48.68 个百分点 |
| | 交付达标成功率 | 20% | **100%** | 40/50 → 50/50 零逾期超标 |
| | 平均延期 tick | 9.83 | **0.07** | 降低 99.3% |
| **旺季峰值全新种子**（30 局） | 净收益均分 | -35,115.9 | **19,174.2** | 由巨亏转为高盈利 |
| | 准时交付率 | 23.69% | **95.54%** | +71.85 个百分点 |
| | 交付达标成功率 | 0%（30 局全失败） | **100%**（30 局全达标） | 0% → 100% |

这说明学到的不是“背 dev 种子表”，而是在**完全未见的旺季超负载工况下依然稳健泛化的排产规则系统**。

---

## 四、测试与质量验证

- Python 全量单元与集成测试：**36 项测试全部通过**（含真实 Gymnasium CartPole 沙盒闭环、最小化 KPI 方向门禁、最小 `reset/step` 环境插件、Box 连续动作边界保护、OpenAI 兼容 API Mock 自修复与密钥零落盘扫描、硬约束否决、3D MuJoCo 沙盒测试）。
- 浏览器端 2D 与 3D E2E 自动化回归测试全部通过（0 未捕获页面异常）。
- `impeccable` 设计规范检测：总览、新建实验、实验详情、通用回放、任务队列全部主要路由均 **rc=0（0 findings）**，浅色规范保持一致。
