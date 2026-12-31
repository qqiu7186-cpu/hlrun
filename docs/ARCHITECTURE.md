# HLRun 架构与数据契约

## 1. 六层结构

```text
┌──────────────────────────────────────────────────────────┐
│  Web 实验控制台  web/ (React + TypeScript, web_static)    │
│  任务配置 · 运行监控 · 版本对比与 diff · 并排回放 · 证据   │
│  + CLI 与静态报告 (cli.py, report.py)                     │
└───────────────────────────┬──────────────────────────────┘
                            │ REST JSON / SSE (webapi/app.py)
┌───────────────────────────▼──────────────────────────────┐
│  实验编排与任务调度层  JobManager (jobs.py)                │
│  有界并发 · 同实验 FIFO 串行 · 取消与断点恢复 · 持久化事件 │
│  进化编排 ExperimentManager (orchestrator.py)             │
│  多分支 worktree · 级联门禁 · 预算/停滞保护 · champion 指针 │
└───────────────────────────┬──────────────────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────┐
│  沙盒执行层  sandbox.py + worker.py                       │
│  local: 子进程 + rlimit + 进程组超时                       │
│  docker: 断网 · 只读根 · drop ALL caps · cgroup 限额       │
└──────────────┬────────────────────────────┬──────────────┘
               │                            │
┌──────────────▼──────────────┐  ┌──────────▼───────────────┐
│ 仿真环境层 envs/             │  │ 评估与证据层              │
│ Environment.reset/step/...   │  │ evaluation.py · evidence │
│ Breakout 物理与计分          │  │ contract_checks.py       │
└─────────────────────────────┘  └──────────────────────────┘
               ▲                            │
               │                            ▼
┌──────────────┴───────────────────────────────────────────┐
│  Coding Agent 进化层  agent.py                            │
│  AgentClient(ABC) · CommandAgentClient · DemoAgent        │
└───────────────────────────┬──────────────────────────────┘
                            │
┌───────────────────────────▼──────────────────────────────┐
│  Heuristic System 版本与账本层                            │
│  versioning.py (Git DAG/tags/diff 白名单) + ledger.py     │
│  (trials.jsonl 只追加账本 + SQLite WAL 物化视图 + 封存表) │
└──────────────────────────────────────────────────────────┘
```

## 2. 三种身份与权限

| 身份 | 能做什么 | 不能做什么（由谁强制） |
|---|---|---|
| **策略程序**（`policy.py` 等） | 读取单帧 `observation: dict`，返回 `int` ∈ `{-1,0,1}` | 不能改环境/评分；不接收环境 seed；静态审计禁文件/网络/子进程；独立沙盒子进程执行 |
| **Coding Agent** | 在独立 Git worktree 修改白名单文件并声明结构化 `proposal` | 不能改 `scoring.py`/`environment/**`/隐藏点文件；声明 `changed_files` 必须与 `git status` 一致；preflight 校验文件大小（≤128 KiB）与语法；留出分数对 Agent 隐藏 |
| **实验控制器**（`hlrun`） | 运行测试、算分、执行门禁、打 Git tag、回滚、维护账本 | 环境和评分代码不在策略仓库内；策略快照只读挂载进 Docker，控制器根据宿主计分写账本 |

## 3. Heuristic System 目录契约

```text
policy/  (一个独立 git 仓库)
├── policy.py            # create_policy(config) -> policy (必须有 policy.act(obs))
├── state_detector.py    # 观测 -> 结构化状态
├── controller.py        # 控制律 / 预测 / 规则模式
├── config.yaml          # 扁平 key: value 参数（零依赖解析器）
└── tests/               # 策略仓库自带的回归测试（Agent 可编辑、可新增）
```

额外新建根目录 `*.py` 模块也是允许的，鼓励把复杂规则拆成可单测的小模块。`.md`、隐藏文件、`.git` 和平台同名敏感文件不允许改动。如果策略仓库没有 `tests/`，平台跳过仓库单测但仍强制执行平台只读契约测试。

## 4. 环境接口（Gym 风格扩展）

`src/hlrun/envs/base.py`：

```python
class Environment(ABC):
    name: str
    def reset(self, seed: int) -> dict: ...
    def step(self, action) -> dict: ...
    def render(self) -> bytes: ...   # PNG bytes
    def close(self) -> None: ...
```

`step(action)` 返回：

```json
{
  "observation": {"ball_x": 123.4, "ball_vx": -2.1, "bricks": []},
  "reward": 0.0,
  "terminated": false,
  "truncated": false,
  "action_valid": true,
  "termination_reason": null,
  "info": {
    "wall_bounce": false, "paddle_bounce": false, "brick_hit": false,
    "bricks_remaining": 37, "direction_flips": 12, "illegal_actions": 0
  }
}
```

终止原因统一为 `cleared`、`missed_ball`、`timeout` 或异常时的 `policy_error`。成功定义为 `cleared`（不是单纯得分高但一直苟活）。

## 5. 级联门禁（Cascade Gate）

每次 `agent improve` 的一轮迭代：

1. **预算检查**：累计环境步数（含基线、holdout、smoke、probe）或 API 美元成本达到预算即停止。
2. **父代选择**：默认 `best`（当前 champion），也支持 `score_child_prop`（分高且子代数量少者优先，参考 DGM/HyperAgents 思想但修正实现）与 `random`。
3. **并行提案**：`--branches N` 为每个候选建独立 `git worktree`（detached 在同一父代 commit 上），并发运行 Agent 并记录每次提案的 `cost_usd`。
4. **Preflight（零环境步）**：无改动、改动文件超白名单、文件数超限（默认 10）、单文件超 128 KiB、符号链接、声明 `changed_files` 与实际不符、Python 语法错误 → 直接拒绝并回滚，不消耗回合评估预算。
5. **测试门禁**：先跑策略仓库 `tests/` 单测，再跑**平台只读契约测试**（AST 源码审计 + 120 条边界合成观测动作合法性）。失败则记录截断 stderr 到死胡同反馈，不进入计分评估。
6. **可选 Smoke 门禁**（`--smoke-seeds N`，默认关闭）：用前 N 个 dev 种子先剔除崩盘候选（低于父代同种子均分 50%）。
7. **Dev 全量评估**：对存活分支在完全相同的固定 dev seeds 上并行评估，计算 mean/std/worst/success_rate/timeout_rate/非法动作/方向翻转/策略决策耗时/复杂度。
8. **Dev 准入判定**：
   - 普通结构/标量改动：必须 `score_worst` 回退不超过 `max_worst_regression`（默认 0），且 `score_mean >= parent_mean + min_mean_delta`（默认 +2）。
   - `refactor` 改动：允许 `score_mean` 在 `refactor_tolerance`（默认 1.0）内微幅波动，但**必须严格降低 `complexity_score`**。
9. **封存留出门禁（仅对本轮最优 dev 候选跑一次）**：候选在 `holdout_seeds` 上评测，与父代已封存的 holdout 均值比较，跌幅超过 `max_holdout_regression`（默认 25 分）则拒绝。留出分数只写入 `sealed_holdout/` 与 SQLite `holdout_runs` 表，**不写入下一轮证据或 `decision.json`**。
10. **提交与指针更新**：
    - 被准入候选在父代 commit 的 detached HEAD 上提交成 commit、打版本 tag `vN`，因此 **Git DAG 本身保存真实父子谱系**；
    - 如果它的 dev 目标函数（`score_mean - std_penalty * score_std`）不低于当前 champion，才推进 `champion` 分支与 `meta.best_run_id`；
    - 所有未被采纳的候选文件树以 `policy_snapshot/` 形式完整保存在各自 `runs/<run_id>/` 下，随时可对比或恢复。
11. **停滞保护**：如果连续 `stall_abort_after`（默认 4）轮没有任何候选到达 dev 评估（全部卡在 agent 调用失败/preflight/测试），以 `stalledSearch` 终止，避免无限烧 token。任一候选到达 dev 评估即清零计数。

## 6. 账本：不可变审计与快速查询分离

- **`trials.jsonl`（只追加事件流）**：只包含两类事件：
  - `{"event": "trial", ...}`：包含 `pass_fail`（即使拒绝也记）、`score_stats`、`seed_range` 语义（`evaluation` 字段内）、`environment_steps`、`wall_clock_seconds`、`change_summary`、`failure_analysis`、`next_hypothesis`、`change_type`、`diff_identifier` 等。
  - `{"event": "decision", ...}`：记录门禁采纳/拒绝决定、版本 tag、commit。
  - **绝不修改或删除旧行**；不提供会误删失败历史的路径。
- **`ledger.sqlite`（WAL 模式，可重建物化视图）**：加速按 tag/commit/run_id 查询、统计死胡同、画图表。
- **`holdout_runs` 表 + `sealed_holdout/` 目录（0700）**：封存留出与审计集分数，与 Agent 可见证据物理分离。
- **`summary.csv` 与 `report.md/html`**：每次都从账本重新生成（派生产物，永不手工改）。

## 7. 平台控制平面：任务队列、REST API 与 SSE

代码位于 `src/hlrun/webapi/`（后端）和 `web/`（React + TypeScript 前端，构建产物输出到 `src/hlrun/web_static/` 随 wheel 分发）。

### JobManager 调度保证

1. **有界并发 + 每实验串行**：`max_concurrent` 限制全局同时执行的 job 数（默认 2）；`exp_key` 保证指向同一实验的多个任务（包括以 `latest` 提交的任务，提交时先解析成具体 `experiment_id` 再入队）严格串行，不共享同一 Git 工作树。
2. **异步非阻塞提交**：`POST /api/experiments` 或 `/improve` 立即返回 `202` 和 `job_id`；调度循环（100ms 轮询）按 FIFO 取出可执行任务交给独立 worker 线程执行。实验内部的回合评估仍通过子进程/容器并行。
3. **实时进度与 SSE**：`orchestrator.improve`、`evaluate_policy` 与 `SandboxExecutor` 支持 `progress_callback` 和 `cancel_event`。每次提案、预检、单测、seed 完成和门禁决定都会：
   - 追加写入 `platform_jobs/<job_id>/events.jsonl`（带单调递增 `seq`）；
   - 更新 `job.json` 中的 `progress`、`log_lines`、`decisions`；
   - 推送给所有订阅了 `GET /api/events` 的浏览器 `EventSource`。前端对高频 `seed_completed` 做 250ms 节流渲染，对 `job_status` 变更做零延迟立即刷新。
4. **取消与恢复**：
   - `SandboxExecutor._execute` 每 0.2s 轮询 `cancel_event`，置位后立即向子进程组发送 `SIGKILL`（Docker 后端额外执行 `docker rm -f`）；
   - `CommandAgentClient` 通过 `Popen` + 后台 `communicate` 线程运行外部 Coding Agent，同样支持取消时杀死整个 Agent 进程组；
   - 取消发生在 dev 评估途中时，不会进行版本晋升或污染 `dead_ends`（这些行状态记为 `cancelled`、`rejection_reason=None`），主仓库最终 `finally` 切回 `champion` 并清理全部临时 worktree。
5. **中断恢复**：平台进程重启时，磁盘上仍处于 `queued/running/cancelling` 的任务会被标记为 `interrupted`、`resumable=true`；点击「恢复 / 续跑」会在当前实验已有的 `champion` 和账本基础上创建一个新的 `improve`/`evaluate` 任务（保留原命令、分支数等参数）。

## 8. 复杂度指标

`complexity.py` 用标准库 `ast` 计算所有非 `tests/` 的策略 `.py` 文件：

- `loc`：非空非注释行；
- `cyclomatic_complexity`：1 + 分支/循环/异常/布尔运算决策点数量；
- `max_nesting_depth`：最大控制流嵌套深度；
- `complexity_score = 0.5 * CC + 2.0 * max_nesting + 0.02 * LOC`。

测试文件 LOC 单独统计（`test_loc`），**不计入 `complexity_score`**，避免 Agent 因为想补回归测试而被复杂度门禁惩罚。
