# HLRun — 启发式学习（Heuristic Learning）智能体策略进化沙盒

> 让 Coding Agent 在安全、可复现、可回滚的环境中，持续修改、测试和进化一个**纯代码策略系统（Heuristic System）**——学习发生在代码、测试、日志和 Git 历史里，而不是模型权重里。

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python >= 3.11](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/)
![Runtime Dependencies: 0](https://img.shields.io/badge/Runtime%20Dependencies-0-brightgreen)
[![CI Tests](https://img.shields.io/badge/CI-unittest%20%2B%20offline%20demo-blue)](#测试)

> **这是一个完整的平台，不只是一个 CLI**：内置交互式 Web 控制台（React + TypeScript）、后台任务队列与并发调度、SSE 实时运行推送、版本谱系对比和并排失败回放查看器。前端已预构建并打包进 Python wheel，**安装后一条 `hlrun web` 即可启动整个平台，无需 Node 环境**。

![HLRun Web 控制台总览](docs/screenshots/01-overview.png)

### 界面预览（真实无头 Chrome 截图）

| 任务配置与运行监控（SSE 实时进度与日志） | 版本曲线、Champion 指标与失败分类 |
|---|---|
| ![实时任务监控](docs/screenshots/03-monitor-live.png) | ![实验概览与版本](docs/screenshots/04-experiment-overview.png) |
| **新旧版本逐种子与代码 Diff 对比** | **同一 seed 双版本并排同步回放** |
| ![版本对比](docs/screenshots/06-compare.png) | ![并排回放](docs/screenshots/08-replay-compare.png) |

**[English quick summary](#english-quick-start)** ｜ [原型源码级调研](docs/PROTOTYPES.md) ｜ [架构与契约](docs/ARCHITECTURE.md) ｜ [安全模型](docs/SECURITY.md) ｜ [Agent 接入指南](docs/AGENT_INTEGRATION.md) ｜ [路线图](docs/ROADMAP.md)

---

## 它是什么，又不是什么

HLRun 面向**启发式学习（Heuristic Learning, HL）**：不训练神经网络权重，而是让 Coding Agent 反复执行一个工程闭环：

```text
运行策略 → 收集指标/日志/回放 → 定位主要失败模式 → 提出可证伪假设并修改代码与回归测试
    ↑                                                          ↓
自动回滚或打新版本 tag  ←  测试门禁 + 固定dev种子 + 隐藏留出集门禁  ←  沙盒隔离重跑
```

持续维护的对象也不是孤立的 `policy.py`，而是一个完整的 **Heuristic System Git 仓库**：

```text
policy/
├── policy.py            # 入口：create_policy(config) -> .act(observation)
├── state_detector.py    # 观测 -> 结构化状态特征
├── controller.py        # 控制律、运动学预测、模式切换
├── config.yaml          # 阈值与增益参数（扁平 YAML 子集，零依赖解析）
└── tests/               # 随策略一起演进的回归测试（平台另跑不可变契约测试）
```

### 为什么不直接用现成的 AutoEvolve / 进化框架？

我们在立项前对 20 多个相关开源原型做了源码级核查（完整结果见 **[docs/PROTOTYPES.md](docs/PROTOTYPES.md)**，2026-12-31 快照）：

- **HL 官方仓库**（翁家翌 [learning-beyond-gradients](https://github.com/Trinkle23897/learning-beyond-gradients) 与 [beating-neural-nets](https://github.com/Trinkle23897/beating-neural-nets)）提供了评测脚本、prompt 模板和 `trials.jsonl` 实验纪律，但**真正的代码改写靠外部人工编排的 Agent 会话，根目录也没有 LICENSE**；仓内没有可直接启动的自动 LLM 进化与回滚平台。
- **OpenEvolve**（Apache-2.0，生态最大）默认 `isolation="none"`、进程池也不是沙箱、不替你管隐藏留出集；**ShinkaEvolve**（Apache-2.0）有最完整的容器隔离和 SQLite 档案，但依赖较重，默认同进程加载候选模块（存在 monkeypatch 评分器的残余风险），默认本地执行也并非沙箱。
- **DGM** 容器未断网、未设资源限额且把宿主 API 密钥传进容器；**HyperAgents** 许可证是 **CC BY-NC-SA 4.0（非商用）**；**AIDE** 用 LLM 从候选 stdout 猜分数；**AgentEvolver** 本质是 PPO/GRPO **更新模型权重**的 RL 框架。
- **AutoSim**（Apache-2.0）在信任边界、准入与选择分离、SQLite 谱系上非常成熟，但目标是“从数据反推物理仿真器”，强隔离依赖 Linux + bubblewrap，macOS 上候选和 Agent 都是弱化保护。

**HLRun 的定位**：把这些原型里验证过的最佳纪律（固定 dev/holdout/audit 种子分层、probe 步数计入总预算、不可变账本、失败后必须留档、刷新 best 后做简化重构、Agent 只看聚合与精选证据）和**默认安全的进程/容器隔离、Git 多文件版本 DAG、多方案并行竞争**固化成一个 **零第三方运行时依赖、离线即可跑通完整演示** 的开源工具。

---

## 核心特性

- **纯代码启发式，零权重训练**：内置纯 Python 自写 Breakout 环境与确定性物理规则，零第三方运行时依赖。
- **两级隔离沙盒**：
  - `local`：`python -I` 独立进程 + `RLIMIT_CPU/AS/FSIZE/NOFILE` + 独立进程组硬超时清理 + 每回合私有目录拷贝；
  - `docker`：`--network none` 断网、`--read-only` 只读根、`--cap-drop ALL`、`no-new-privileges`、CPU/内存/PID cgroup 配额、策略只读挂载、**不向评测容器透传任何宿主密钥**。
- **多道防作弊与防过拟合防线**：
  - 路径白名单 + 声明 `changed_files` 与实际 git 变更一致性审查（禁止改 `scoring.py`、环境目录、隐藏文件与符号链接）；
  - 平台只读契约测试 + AST 静态源码审计（禁止策略模块 `open()`、`os`、网络、子进程、`eval/exec` 等）；
  - **策略 `reset()` 不接收环境 seed**（从机制上阻止背种子表）；
  - `dev` / `holdout` / `audit` 不相交种子分层；留出分数放进独立封存表和 `0700` 目录，**绝不回流 Agent 证据**；只有 dev 门禁最优候选才做一次隐藏留出晋升检查。
- **多方案并行分支**：`--branches N` 用 Git worktree 为不同假设开独立分支，在同一组固定 dev seeds 上公平竞争后择优晋升（对应“并行跑方案 A/B/C 选最稳定者”）。
- **准入与冠军指针分离**：Git DAG 保留真实父子 commit 与 `vN` tag；`champion` 分支只在目标函数不劣于当前最佳时推进；支持 `best` / `score_child_prop` / `random` 父代采样。
- **正式的重构任务与防代码膨胀**：内置标准库 AST 圈复杂度、最大嵌套深度、LOC 指标；`change_type="refactor"` 要求行为分数保持且复杂度下降才准入（测试文件 LOC 不计入惩罚，鼓励补测试）。
- **不可变审计账本**：`trials.jsonl` 只追加（拒绝、测试失败、超时、回滚全部永久留档）+ SQLite WAL 物化索引；`summary.csv`、`report.md`、交互式 `report.html`（含曲线、diff、回放链接）随时可重建。
- **证据压缩而非日志轰炸**：每次只给 Agent Top 3 失败类别（数量与占比）、最差回合、少量代表性 HTML 回放和 PNG 截图路径、相对 `v1` 的受控 diff、死胡同（含上次测试报错摘要）和最近 5KB 安全账本片段。
- **预算与停滞保护**：累计环境步数预算（probe/评估/holdout 全计入）、API 美元成本预算（兼容 Claude Code `total_cost_usd` envelope）、提案签名去重和连续无效提案的 `stalledSearch` 熔断。

---

## 60 秒启动完整平台（无需 API Key、无需 Docker）

环境要求：Python ≥ 3.11、Git。

```bash
git clone <this-repo-url> hlrun && cd hlrun
python3 -m venv .venv && source .venv/bin/activate
pip install -e .            # 仓库已预置构建好的前端静态资源，pip 会直接打包它们
# 完全离线或空 venv 无 setuptools 时，也可以零安装直接运行：
#   export PYTHONPATH=src
#   python3 -m hlrun doctor
# （下文所有 `hlrun ...` 命令等价替换为 `python3 -m hlrun ...`）

# 启动 Web 平台：浏览器自动打开 http://127.0.0.1:8787/
hlrun web

# 若只想在后台无界面启动，可加 --no-browser --port 8787
```

在 Web 控制台里你可以：

1. 点 **「新建实验任务」**：选种子分层、门禁阈值、沙盒类型（local / docker）、预算和 Agent（离线 DemoAgent 或 `claude -p` / `codex exec -`），甚至可以直接在网页里编辑初始策略模板代码；点击创建后自动跳入运行监控页。
2. 在 **「运行与任务监控」** 里通过 SSE 实时观察每个分支的提案、测试、逐个 seed 得分和门禁决定；随时点 **「取消」**（平台会在 ~0.2s 内强杀策略/Agent 进程组和 Docker 容器并回滚到 `champion`）或 **「恢复 / 续跑」**（服务重启中断的任务也会自动标记为可恢复）。
3. 在 **「概览与版本」/「版本对比 Diff」** 里看 champion 曲线、被拒绝回滚的红点、Agent 修改假设、测试通过率和并排高亮 `git diff`，还能手动把 `champion` 指针回滚到任意历史采纳版本。
4. 在 **「失败回放查看器」** 里选失败 seed 播放、拖进度、点物理事件跳帧，或开启 **「新旧版本同步对比回放」** 把 `v1` 和 `v3` 放在同一条时间轴上并排比较挡板行为。

### CLI 离线快速跑通（与 Web 平台共用同一个状态账本）

```bash
# 1. 环境自检
hlrun doctor

# 2. 创建 Breakout 实验（基线自动打 tag v1；dev 1..10，holdout 1000..1009，audit 2000..2009）
hlrun experiment create \
  --env breakout \
  --seeds 1..10 \
  --name quickstart

# 3. 运行内置确定性 DemoAgent（离线演示“改进 → 拒绝回滚 → 降复杂度重构”）
hlrun agent improve latest --max-iterations 5 --agent demo

# 4. 版本对比与看板
hlrun compare v1 v2
hlrun report latest --serve --port 8765   # 打开 http://127.0.0.1:8765/report.html
```

也支持经典命令行工作流（默认不指定 `--policy` 时使用内置模板；也可 `--policy ./heuristic_system` 指向你自己的策略目录）：

```bash
hlrun experiment create --env breakout --policy ./src/hlrun/templates/default_policy --seeds 1,2,3,4,5
hlrun experiment run latest
hlrun agent improve latest --max-iterations 5
hlrun compare v1 v2
```

### 我们实测到的真实结果（非硬编码）

内置物理环境和 DemoAgent 在本机（Python 3.14，10 个 dev 种子、10 个独立留出种子）跑出的真实轨迹如下：

| 阶段 | 版本 / 结果 | Dev 均分 | 漏球次数（10 局中） | 封存 Holdout 均分 | Holdout std / 成功率 | 门禁决定 |
|---|---|---:|---:|---:|---|---|
| 初始追踪当前球位 | `v1`（基线） | **239.0** | 6 | **323.0** | 114.2 / 20% | 基线入库 |
| 假设 1：墙面反射落点混合预测 | `v2` | **309.0**（+70） | **3** | **424.0** | **33.7 / 60%** | ✅ 测试、dev、隐藏留出全过后晋升 |
| 假设 2：激进隧道侧偏（测试能过但过拟合） | 未打 tag（run 留档） | **18.0** | 10 | 不执行/拒绝 | — | ❌ dev 大跌，自动回滚，写入死胡同 |
| 维护任务：删冗余分支、集中参数到 config | `v3` | **309.0**（持平） | 3 | **424.0** | 33.7 / 60% | ✅ 分数不降且复杂度 **15.96 → 14.72**，晋升 |

如果第 1 轮就开 `--branches 3`，三个分支的真实 dev 均分为 **309.0（混合落点预测） / 273.0（纯落点预测） / 229.0（纯调死区）**，平台自动把冠军给最优分支，其余分支完整留档并标记 `outcompeted_by_better_branch`。

---

## 接入真实的 Coding Agent（Claude Code / Codex / Gemini / 自建 Agent）

无需绑定具体模型，统一走 `AgentClient` 或 CLI `--command`（prompt 经 stdin 传入，Agent 直接在隔离 worktree 编辑文件，然后返回结构化 JSON 提案）：

```bash
# 创建实验时可用 --max-api-cost-usd 设累计美元预算（按账本累计值跨轮持久化）
hlrun experiment create --name real-agent --max-api-cost-usd 20

# Claude Code（真实 Agent 调用会消耗你的模型额度；按需设置 --max-iterations 与预算）
hlrun agent improve latest \
  --command "claude -p --output-format json --permission-mode acceptEdits" \
  --max-iterations 5

# Codex CLI
hlrun agent improve latest --command "codex exec -" --max-iterations 5

# 测试平台自带的“外部脚本进程适配”示例
hlrun agent improve latest --command "python3 $(pwd)/examples/custom_agent.py" --max-iterations 2
```

详见 [docs/AGENT_INTEGRATION.md](docs/AGENT_INTEGRATION.md)。

并行跑 3 个不同方向的候选（真实模型建议给 `DemoAgent` 之外的自定义 Agent 传 `branch_index` 分工，平台 prompt 已自动加入分支编号提示）：

```bash
hlrun agent improve latest --branches 3 --max-iterations 3
```

---

## 使用 Docker 强隔离沙盒

标准环境下一条命令拉取官方镜像并自检：

```bash
docker pull python:3.12-slim
hlrun doctor --sandbox docker --image python:3.12-slim

# 创建时用 Docker 沙盒，或 improve/run 时用 --sandbox docker 临时覆盖
hlrun experiment create --seeds 1..10 --sandbox docker --image python:3.12-slim --name docker-exp
hlrun agent improve latest --max-iterations 3 --sandbox docker
```

如果目标机器 Docker Hub 拉取被代理卡住，也可以基于本地任意 Debian 镜像离线构建一个仅含官方 Python 解释器的镜像并通过 `--image` 指定（`SandboxConfig.python_bin` 默认为 `python`）。本项目开发过程中就在 Docker Hub 拉取受限的本机上，用 Python 3.12 Linux 独立构建包装进本地 Debian 镜像完成了完整 Docker 后端 2 轮进化测试，并实测容器内访问外网返回 `Network is unreachable`。

**本地沙盒与 Docker 沙盒的安全边界差异**请务必阅读 [docs/SECURITY.md](docs/SECURITY.md)：本地模式不是内核级网络/文件系统隔离；运行不可信代码请优先用 Docker，并在 Linux 上对外部 Coding Agent 宿主进程再做 mount namespace 隔离以保护 `sealed_holdout/`。

---

## CLI 一览

| 命令 | 作用 |
|---|---|
| `hlrun doctor [--sandbox docker]` | 检查 Python、Git、Docker daemon 和镜像是否就绪 |
| `hlrun experiment create [--policy DIR] [--seeds 1,2,3] [--name NAME]` | 初始化策略 Git 仓库、跑基线、打 `v1` tag 并封存基线 holdout |
| `hlrun experiment run latest [--ref v2] [--split dev\|smoke\|holdout\|audit]` | 独立评估某个已提交版本（操作员显式查 holdout 时走封存记录） |
| `hlrun experiment list` / `hlrun experiment status [ID]` | 列出实验 / 查看完整版本与提案账本 |
| `hlrun agent improve [ID\|latest] [--max-iterations 5] [--branches 1]` | 执行证据→提案→预检→测试→dev→隐藏留出的进化闭环 |
| `hlrun compare v1 v2 [-e ID] [--show-diff]` | 指标差值、复杂度差值、git diff 与两组回放路径对比 |
| `hlrun report [ID\|latest] [--serve]` | 重建 `summary.csv`、`report.md`、静态 `report.html` |
| `hlrun web [--host 127.0.0.1] [--port 8787] [--max-concurrent-jobs 2]` | **启动完整 Web 平台**（交互式控制台、REST API、SSE、后台任务队列与并发调度） |

全局参数 `--root <dir>` 指定实验状态目录（默认当前目录 `.hlrun/`，已加入 `.gitignore`），`--json` 输出 JSON。

## 产物目录结构

每次实验保存在 `<root>/experiments/<experiment_id>/`：

```text
<experiment_id>/
├── manifest.json             # 环境参数、钉死的 max_steps、platform_fingerprint、种子划分、预算与门禁阈值
├── policy/                   # Heuristic System Git 仓库（v1、v2... tag，champion 分支）
├── ledger.sqlite             # SQLite WAL 物化账本（runs / lineage / holdout_runs / meta）
├── trials.jsonl              # 只追加事件账本（永不删改失败记录）
├── summary.csv               # 每次从账本重建的汇总表
├── report.md / report.html   # 人类可读报告与交互式演化看板
├── runs/<run_id>/
│   ├── experiment.json       # 完整指标、失败原因、commit、replays/logs 路径、逐回合明细
│   ├── policy_snapshot/      # 该次评估的精确代码快照（未采纳候选也永久可复现）
│   ├── proposal.json         # Agent 的结构化诊断/假设/预期指标（候选）
│   ├── decision.json         # 门禁决定与原因（不含留出分数）
│   ├── logs/                 # 每回合 stdout / stderr
│   ├── replays/seed_*.html   # 纯前端 Canvas 交互回放（无需外部资源）
│   ├── raw/seed_*/final.png  # 回合末帧 PNG（可被视觉模型直接查看）
│   └── tests/                # 单测与平台契约测试输出
├── iterations/iter_*/        # 每轮 evidence.json / evidence.md、agent prompt/输出、decision.json
└── sealed_holdout/           # 0700 权限；留出/审计评测原始产物（与 Agent 可见账本分离）
```

`experiment.json` 核心字段示例：

```json
{
  "run_id": "r0002",
  "commit": "c3c2f214...",
  "environment": "breakout",
  "seeds": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
  "score_mean": 309.0,
  "score_std": 199.747,
  "score_worst": 0,
  "success_rate": 0.5,
  "timeout_rate": 0.2,
  "illegal_actions": 0,
  "failure_reasons": {"missed_ball": 3, "timeout": 2},
  "tests_passed": true,
  "replay": ".../replays/seed_1.html"
}
```

---

## Web 平台 API 与前端开发

平台后端由纯标准库 `ThreadingHTTPServer` 提供（与零运行时依赖原则一致），默认只绑定本机 `127.0.0.1`：

- `GET /api/overview`、`GET /api/experiments`、`GET /api/experiments/{id}`：总览、实验列表与详情（含运行记录、谱系和仅操作员可见的留出指标）。
- `POST /api/experiments`：提交“创建实验 + 进化”后台任务（支持 `policy_files` 自定义初始代码、门禁阈值、种子与预算）；同步做参数校验（重叠种子、语法错误、越权路径返回 400）。
- `POST /api/experiments/{id}/improve`、`POST .../evaluate`、`POST .../rollback`：提交继续进化、手动评估或手动回滚 champion。
- `GET /api/jobs`、`GET /api/jobs/{id}`、`POST /api/jobs/{id}/cancel`、`POST .../resume`：任务队列查询、取消与恢复。
- `GET /api/events`：SSE 全局实时事件流（提案、测试、seed 得分、门禁决定与任务状态变更）。
- `GET /api/experiments/{id}/compare?from=v1&to=v2`、`.../versions/{ref}`、`.../runs/{rid}/episodes/{seed}/trajectory`：对比、版本详情（含 diff 与源码文件）和原生回放轨迹 JSON。

前端源码在 `web/`（React 19 + TypeScript + Vite + lucide-react），只有修改前端界面时才需要 Node ≥20：

```bash
# 修改 web/src 后重新构建，产物直接输出到 src/hlrun/web_static/
cd web && npm ci && npm run build

# 开发模式（Vite 热更新，代理 /api 到 127.0.0.1:8787）
npm run dev

# 真实无头 Chrome 浏览器端到端测试（自动截图到 docs/screenshots/）
# 需先在一个终端运行：hlrun web --no-browser
npm run test:e2e
```

> 提交 PR 时请一并提交更新后的 `src/hlrun/web_static/` 产物（CI 会检查已提交产物与源码构建结果一致），这样 `pip install` 的用户无需 Node 也能使用最新控制台。

## 测试

```bash
python3 -m unittest discover -s tests -v

# 有可用 Python Docker 镜像时，额外开启 Docker 沙盒测试
HLRUN_DOCKER_TESTS=1 HLRUN_DOCKER_IMAGE=python:3.12-slim \
  python3 -m unittest discover -s tests -v
```

测试覆盖环境确定性、非法动作、PNG 渲染、死循环超时归零、路径白名单、AST 防作弊审计、禁止改评分器、禁止读宿主环境变量、3 分支并行优选、留出证据零泄漏、自动回滚、停滞熔断、外部命令 Agent 端到端适配等。

---

## 路线图与参与贡献

- 当前已完整实现原计划的**第一阶段 + 第二阶段**，并提前落地了**第三阶段的多分支并行竞争与重构任务**。下一步重点是 Gymnasium/EnvPool 适配器、MuJoCo 连续控制、Linux bubblewrap Agent 宿主沙箱和岛屿迁移。详见 [docs/ROADMAP.md](docs/ROADMAP.md)。
- 欢迎 issue 与 PR：请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md) 中的许可证清洁与信任边界规则。
- 本项目代码以 **[Apache License 2.0](LICENSE)** 开源，归属与第三方原型说明见 [NOTICE](NOTICE)。HLRun 为独立净室实现，未搬运任何无 LICENSE 或非商用许可仓库的源码。

---

## English Quick Start

**HLRun** is an open-source sandbox where coding agents evolve **pure-Python heuristic systems** (policy code, state detectors, controllers, config and regression tests) instead of training neural network weights.

- Zero third-party runtime dependencies (Python ≥3.11 + Git).
- Local subprocess sandbox (rlimits, process-group timeout) and hardened Docker sandbox (`--network none`, read-only root, dropped capabilities, cgroup limits, no host secrets).
- Host-side scoring, immutable contract tests, AST source guardrails, file-diff allowlists, and policies never receive the environment seed.
- Disjoint `dev` / `holdout` / `audit` seed splits with sealed holdout promotion gates never exposed to agent prompts.
- Append-only `trials.jsonl` + SQLite WAL index, Git DAG lineage with version tags and automatic rollback, parallel `--branches` competition, complexity-penalized `refactor` tasks, and offline interactive HTML replays.

```bash
pip install -e .
hlrun web   # open http://127.0.0.1:8787/ for the full interactive platform (or run headless with --no-browser)
```

CLI-only flow:

```bash
hlrun doctor
hlrun experiment create --env breakout --seeds 1..10 --name demo
hlrun agent improve latest --max-iterations 5   # deterministic offline DemoAgent
hlrun compare v1 v2
hlrun report latest --serve --port 8765
```

To plug in a real coding agent CLI (prompt piped on stdin, structured JSON proposal on stdout):

```bash
hlrun agent improve latest --command "claude -p --output-format json --permission-mode acceptEdits" --max-iterations 3
```

See [docs/PROTOTYPES.md](docs/PROTOTYPES.md) for a source-verified survey of related prototypes (AutoSim, ShinkaEvolve, OpenEvolve, DGM, HyperAgents, AIDE, EoH, LBG/BNN, EnvPool and others), including license caveats and anti-cheating pitfalls.
