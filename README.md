# HLRun — 通用启发式学习（Heuristic Learning）训练平台

> **把训练对象从“神经网络权重”换成“代码与启发式系统（Heuristic System, HS）”。** HLRun 是一个领域无关的 HL 训练平台：通过声明式任务规范（`task_spec`）、Gymnasium 生态（`gym:<EnvID>`）或自定义 Python 环境插件接入任意任务，让真实的 Coding Agent 在隔离、可复现、可回滚的沙盒里持续修改策略代码、状态检测器、回归测试和显式记忆 `memory.md`。

[![CI](https://github.com/qqiu7186-cpu/hlrun/actions/workflows/ci.yml/badge.svg)](https://github.com/qqiu7186-cpu/hlrun/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python >= 3.11](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/)
![Core Dependencies: 0](https://img.shields.io/badge/Core%20Dependencies-0-brightgreen)

- **零第三方运行时依赖**：平台核心、评估、账本、Web 后端和契约检查全部使用 Python 标准库；MuJoCo、Gymnasium 等重型物理依赖安装在各自独立虚拟环境（`.venv-3d`、`.venv-gym`）中由沙盒子进程调用，主平台进程保持干净。
- **前端预构建随包分发**：内置交互式 Web 控制台（React 19 + TypeScript，浅色专业仪表盘）、后台任务队列与并发调度、SSE 实时进度推送、版本对比与通用回放。`pip install` 后一条 `hlrun web` 即可启动整个平台，**运行无需 Node 环境**。
- **多种 Coding Agent 接入方式**：直连 OpenAI 兼容模型 API（DeepSeek / OpenAI / 通义千问 / Ollama / vLLM），或接入外部 Agent 会话桥（`session`）和无头 Coding Agent CLI（`claude -p`、`codex exec -` 等）。**内置离线 `demo` 自检夹具只用于检验流水线本身，文档明确区分，绝不冒充真实 HL 学习结果。**

| 通用训练平台：Gymnasium `CartPole-v1` 演化到满分 500 | 通用时序回放（双面板折线图，无需定制前端画面） |
|---|---|
| ![Gymnasium CartPole 演化概览](docs/screenshots/16-gym-universal-overview.png) | ![通用时序回放](docs/screenshots/17-gym-metrics-replay.png) |

| 工业排产业务：5 轮真实 LLM 演化净收益跃迁 | 3D MuJoCo Ant：跨解释器沙盒与 3D 骨骼回放 |
|---|---|
| ![排产业务演化曲线](docs/screenshots/18-dispatch-hl-overview.png) | ![3D 四足演化曲线](docs/screenshots/11-ant-3d-overview.png) |

> **▶ 观看宣传片**：[HLRun 通用启发式学习训练平台（76 秒 · 1080p 神经配音版）](https://github.com/qqiu7186-cpu/hlrun/releases/download/v0.1.0/hlrun_promo.mp4) ｜ [封面与分镜脚本](promo/script_zh.md)
>
> **快速导航**：**[English Quick Start & Overview](#english-overview)** ｜ [通用任务规范手册](docs/UNIVERSAL_TASKS.md) ｜ [通用平台与实验实录报告](docs/UNIVERSAL_TRAINING_REPORT.md) ｜ [业务与生产部署手册](docs/DEPLOYMENT.md) ｜ [Agent 接入指南](docs/AGENT_INTEGRATION.md) ｜ [安全模型](docs/SECURITY.md) ｜ [架构与契约](docs/ARCHITECTURE.md) ｜ [贡献指南](CONTRIBUTING.md)

---

## 一、什么是 Heuristic Learning（HL）？

Heuristic Learning（HL）由 **翁家翌（Jiayi Weng / [Trinkle23897](https://github.com/Trinkle23897)）** 在 **[《Learning Beyond Gradients》](https://trinkle23897.github.io/learning-beyond-gradients/)**（续篇 **[《Beating Neural Nets with Code》](https://trinkle23897.github.io/beating-neural-nets/)**）中正式提出。

**一句话区分**：
- **不是神经网络训练**：不跑反向传播、不更新模型权重（PPO/SAC/GRPO 那类更新模型参数的方法不属于这里的“学习”）；
- **不是单纯的数值超参数搜索**：不是靠随机搜索/网格搜索只调几个常数；**更新的主体是 Coding Agent**，由它消化环境奖励、测试失败、日志、回放和人类反馈，直接修改策略代码、状态检测器、控制器、配置、测试以及 **`memory.md`**；
- **被长期维护的对象是一个 Heuristic System（HS）**，而不是孤立的单个文件：

```text
policy/
├── policy.py            # 策略入口：create_policy(config) -> .act(observation)
├── state_detector.py    # 显式状态表示与特征提取（观测 -> 结构化状态）
├── controller.py        # 启发式规则、状态机、预测规划与控制逻辑
├── config.yaml          # 增益与阈值参数（零依赖扁平 YAML 子集解析）
├── memory.md            # HS 跨轮显式记忆：已确认物理/业务规律、有效机制、已证伪假设
└── tests/               # test_*.py 回归测试 + probe_*.py 环境探针脚本（另跑平台不可变契约测试）
```

工程闭环如下，学习沉淀在**代码、测试、记忆与 Git 历史**里：

```text
固定 dev 种子沙盒评估 → 压缩证据包（指标、KPI、失败类别、回放、死胡同、memory）
       ↑                                        ↓
打新 tag 或回滚 champion   ←   测试门禁 + 硬约束 + dev/隐藏留出门禁   ←   Coding Agent 修改代码/探针/测试/memory
```

### 四种 Agent 模式（概念边界清晰）

| 模式 | 说明 | 是否为真实 HL |
|---|---|---|
| `--agent api` | 内置 `OpenAICompatAgent` 直连 OpenAI 兼容 API（DeepSeek / OpenAI / 通义 / Ollama / vLLM）。平台代写文件并核对真实 git diff，单测/源码审计失败自动回喂模型自修复，记录 token 成本并受美元预算熔断保护 | ✅ **是**（真实 LLM 改代码） |
| `--agent session` | 外部 Coding Agent 会话桥（`ExternalSessionAgent`）：平台写 `TASK.md` / `evidence.json` 到独立工作树，外部 Codex / Claude / 自建会话改完代码写 `proposal.json` 与 `DONE`，平台接管测试、门禁与 Git 提交 | ✅ **是**（贴合 LBG 原始人机/会话协作形态） |
| `--agent command` / `--command` | 调用无头 Coding Agent CLI（如 `claude -p --output-format json --permission-mode acceptEdits` 或 `codex exec -`），stdin 传证据、worktree 内直接改文件 | ✅ **是**（真实 CLI Agent 改代码） |
| `--agent demo` | 内置预设代码片段自动播放（演示“改进 → 过拟合被拒 → 降复杂度重构”） | ⚠️ **否**，仅作无 API Key 时的流水线自检夹具 |

---

## 二、60 秒启动完整平台

要求：Python ≥ 3.11、Git。

```bash
git clone https://github.com/qqiu7186-cpu/hlrun.git && cd hlrun
python3 -m venv .venv && source .venv/bin/activate
pip install -e .            # 已预构建前端资源，自动打包；离线可加 --no-build-isolation

# 启动完整 Web 平台（浏览器自动打开 http://127.0.0.1:8787/）
hlrun web
# 无界面后台运行：hlrun web --no-browser --port 8787 --max-concurrent-jobs 2
```

在 Web 控制台里你可以：
1. 在 **「新建实验」** 选环境（工业排产 / Gymnasium / 2D 打砖块 / 3D 四足 / 自定义 Python 插件），填写领域提示词、优化方向（最大化/最小化）、硬约束和业务适应度指标，以及 Coding Agent（API 直连、外部会话桥或 CLI）；
2. 在 **「运行与任务监控」** 通过 SSE 实时看提案、测试、逐种子得分和门禁决策，随时取消（强杀进程组/容器并回滚）或续跑中断任务；
3. 在 **「概览与版本」「版本对比 Diff」** 查看演化曲线、被拒绝回滚的红点、假设说明与高亮 `git diff`，手动回滚 `champion` 指针；
4. 在 **「失败回放查看器」** 同步对比新旧版本回放（2D/3D 画面或任意环境的通用时序折线图），或下载独立离线 HTML 回放。

### 离线 30 秒流水线自检（不需要任何 API Key）

注意 `--root` 和 `--json` 是全局参数，放在子命令**之前**：

```bash
hlrun doctor
hlrun experiment create --env breakout --seeds 1..10 --name quickstart
hlrun agent improve latest --max-iterations 5 --agent demo
hlrun compare v1 v2
hlrun report latest --serve --port 8765   # 浏览器打开 http://127.0.0.1:8765/report.html
```

---

## 三、接入任意新任务（通用训练平台核心用法）

### 1. 声明式 `task_spec`：用 JSON 定义任务目标

完整字段说明见 **[docs/UNIVERSAL_TASKS.md](docs/UNIVERSAL_TASKS.md)**。典型示例：

```json
{
  "env": "gym:CartPole-v1",
  "template": "generic_policy",
  "fitness_metric": "score_mean",
  "direction": "maximize",
  "success_min_return": 475.0,
  "min_improvement_pct": 0.01,
  "constraints": { "illegal_actions": "<=0" },
  "domain_prompt": "CartPole 状态向量 obs=[小车位置, 速度, 角度, 角速度]……"
}
```

如果是业务成本优化任务，直接最小化一个业务 KPI，并用硬约束守住服务底线：
```json
{
  "env": "examples/custom_env_plugin.py:InventoryReplenishmentEnv",
  "template": "dispatch_policy",
  "fitness_metric": "kpi_holding_cost",
  "direction": "minimize",
  "min_improvement_pct": 0.02,
  "constraints": { "kpi_fill_rate": ">=0.75", "illegal_actions": "<=0" },
  "kpi_labels": { "holding_cost": "库存持有成本", "fill_rate": "需求履约率" },
  "domain_prompt": "补货动作 0..4 对应不同补货批量，最小化库存持有成本同时履约率不低于 75%"
}
```

**门禁判定规则**：平台内部统一计算 `fitness`（越大越好，最小化任务自动取负适应度）。非重构候选需在 dev 固定种子上满足 `fitness` 提升达到 `max(min_mean_delta, |parent_fit| * min_improvement_pct)`，且 dev 与**隐藏留出集**上的硬约束全部通过，才打 tag 晋升；否则回滚并把原因写进下一轮死胡同证据。

### 2. 接入 Gymnasium 生态（`gym:<EnvID>`）

支持任意 `Discrete` 或 `Box` 动作空间环境，无需为环境写平台适配代码。Gymnasium 运行在独立虚拟环境 `.venv-gym` 中：

```bash
uv venv --python 3.12 .venv-gym
uv pip install --python .venv-gym/bin/python gymnasium

# 查看内置任务预设（含 CartPole、MountainCar 的完整领域提示）
hlrun task presets

# 用声明式 JSON 创建实验，再用模型 API 自动演化
hlrun experiment create --task-spec examples/task_spec_cartpole.json --name my-cartpole
export DEEPSEEK_API_KEY="你的密钥"
hlrun agent improve my-cartpole --agent api --api-model deepseek-chat \
  --api-base-url https://api.deepseek.com/v1 --max-iterations 5
```

也可以直接按名称创建：`hlrun experiment create --env gym:CartPole-v1 --policy src/hlrun/templates/generic_policy --name cartpole-cli`（通用任务默认相对提升阈值 0.5%，在 Web 新建页或 `task_spec` 中可精细调整）。

观测与动作约定：`observation['obs']` 为展平后的浮点向量，`observation['action_space']` 标明离散 `n` 或连续 `low`/`high`；`score_mean` 即 Gymnasium 熟悉的单局累计回报均值。留出集自动在未见种子上评估泛化，且所有环境默认享受**零前端开发**的通用双面板时序回放。

### 3. 接入自有 Python 环境插件（最小只需 `reset` 和 `step`）

```python
from hlrun.envs import Environment

class MyBusinessEnv(Environment):
    def __init__(self, max_steps=None, domain_shift=False):
        self.limit = max_steps or 200

    def reset(self, seed):
        return {"obs": [0.0, 0.0], "step": 0, "score": 0.0}

    def step(self, action):
        # 返回标准字典：observation / reward / terminated / truncated / success / termination_reason / info
        ...
```

`is_valid_action`、`sample_synthetic_observation`、`render` 末帧图、`trajectory_meta` / `extract_frame` 回放帧、`close` 均已在基类提供通用默认实现（`Environment` 接口含 `episode_kpis()` 可输出任意业务 KPI 进入证据和约束门禁）。使用时传 `--env path/to/my_env.py:MyBusinessEnv`（支持相对路径或绝对路径，相对路径以平台进程启动目录为基准）。

### 4. 接入商业 / 本地模型 API 与 Docker 一键部署

`OpenAICompatAgent` 支持 DeepSeek、OpenAI、通义千问、Ollama、vLLM 等所有 `/chat/completions` 兼容端点。密钥优先从服务器环境变量读取；在 Web 页面临时填入的密钥**只保存在后台进程内存中，绝不写入 `job.json`、账本或实验文件**（有专门的全目录字节扫描测试验证零泄露）。

Docker 一键部署完整平台：
```bash
# 按需传入环境变量 API Key（推荐方式）
DEEPSEEK_API_KEY="你的密钥" docker compose up -d --build
# 持久化数据卷挂在 /data，Web 控制台映射在 http://localhost:8787/
```

详见 **[落地与生产部署手册 docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**。

---

## 四、真实 LLM Heuristic Learning 实验实录（非 Demo 剧本）

以下结果均由独立的真实 LLM Coding Agent 会话（通过 `session` 桥接自主多轮迭代）在 HLRun 平台上跑出，不是预设剧本回放。

### 1. 2D Breakout：全新 50 种子通关率 8% → 84%
完整记录见 **[docs/REAL_HL_EXPERIMENT.md](docs/REAL_HL_EXPERIMENT.md)** 和 `docs/real_hl_unseen_benchmark.json`：
- 独立 LLM 代理迭代谱系：`v1`（均分 239.0，成功率 10%）→ `v2`（360.0，80%）→ 两轮 `refactor`（复杂度 42.06 → 31.44）；
- 50 个全新未见种子（`50000–50049`）独立复测：均分 **221.2 → 378.0**，通关率 **8% → 84%**，超时率 **36% → 0%**；代理甚至自行用 BFS 证明部分种子的首球物理极限并据此改代码。

### 2. Gymnasium `CartPole-v1`：从 9.5 分到满分 500.0（含探针与记忆轮）
平台核心零 CartPole 专用代码，纯靠 `task_spec` 的 `domain_prompt` 和通用 Gymnasium 适配器接入：

| 轮次 | Agent 自主提案 | 类型 | 结果 |
|---|---|---|---|
| 基线 `v1` | 通用模板基线（只按位置符号反馈） | baseline | dev **9.5**、留出 9.3（全部提前倒杆） |
| 第 1 轮 | `lqr_full_state_angle_feedback` | structural | 晋升 `v2`：dev **500.0（100%）**、隐藏留出 **500.0（100%）** |
| 第 2 轮 | 吸引域扰动网格测量 | probe | 探针 4,680 步定量结论回传（不污染主策略） |
| 第 3 轮 | 物理规律与探针结论整理 | memory | 纯 `memory.md` 记忆沉淀，冠军保持 `v2` |

控制律由 Agent 自主推导为 `u = 1.0*x + 1.4*v + 26.0*theta + 4.5*omega`，并在 `memory.md` 记录了 bang-bang 控制下位置反馈符号与极限环耦合的非直觉规律。

### 3. 工业排产调度 `dispatch`：5 轮真实 LLM 迭代与旺季泛化复测
任务包含 4 台异构机台、换线准备成本、工单优先级与交期；隐藏留出集是订单更密、交期更紧的**旺季超负载工况**，硬约束要求准时交付率 ≥ 35%。

| 评估分布（全新未见种子，与 Agent 迭代种子完全不重叠） | 指标 | FIFO 基线 `v1` | 5 轮演化冠军 `v4` |
|---|---|---:|---:|
| 常规负载（50 个新种子） | 净收益均分 | -2,384.9 | **16,395.7** |
| | 准时交付率 / 达标成功率 | 49.08% / 20% | **97.76% / 100%** |
| 旺季峰值（30 个新种子） | 净收益均分 | -35,115.9 | **19,174.2** |
| | 准时交付率 / 达标成功率 | 23.69% / **0%** | **95.54% / 100%** |

完整谱系、被门禁拒绝回滚的轮次记录与复盘见 **[docs/UNIVERSAL_TRAINING_REPORT.md](docs/UNIVERSAL_TRAINING_REPORT.md)** 和 `docs/dispatch_unseen_benchmark.json`。

### 4. 内置 3D MuJoCo Ant 与离线夹具自检（仅用于验证平台机制）
- **3D 具身环境**：MuJoCo 4.2 四足 8 维连续力矩控制（动作空间由环境自描述，摔倒罚分消除“扑倒冲刺”投机），dev 开启摩擦/质量域随机化，隐藏留出自动叠加物理域偏移；沙盒通过 `.venv-3d` 跨解释器运行（安装：`make setup-3d`）。3D 轨迹导出真实胶囊骨骼线段，在 Web Canvas 中可拖拽旋转视角并与基线并排对比。
- **离线夹具自检结果（预设代码片段 `DemoAgent`）**：Breakout `v1`（239.0）→ `v2` 墙面反射混合落点预测（309.0，留出 323.0 → 424.0）→ 中间过拟合侧偏候选（18.0 被拒并回滚）→ `v3` 复杂度简化重构（均分持平 309.0、复杂度下降后晋升）。这组结果**只用来检验“测试 → dev → 隐藏留出 → 回滚 → 重构”门禁流水线本身工作正常**。

---

## 五、为什么不用现成的进化框架？

我们立项前对 20 多个开源原型做了源码级核查（见 **[docs/PROTOTYPES.md](docs/PROTOTYPES.md)**）：
- **HL 官方仓库**（翁家翌 `learning-beyond-gradients` 与 `beating-neural-nets`）提供了评测纪律与实验规范，但没有可直接一键启动的沙盒化自动 LLM 演化与版本回滚平台，根目录无统一开源 LICENSE；
- **OpenEvolve / ShinkaEvolve**：隔离默认较弱或同进程加载候选模块（存在 monkeypatch 评分器残余风险）；
- **DGM** 容器未断网且把宿主 API 密钥传入容器；**HyperAgents** 使用非商用许可证（CC BY-NC-SA 4.0）；**AIDE** 从 stdout 猜分数；**AgentEvolver** 属于反向传播更新模型权重的 RL 框架。

**HLRun 的定位**：把这些原型验证过的最佳纪律（dev/holdout/audit 不相交种子分层、probe 步数计入预算、不可变账本、失败留档、best 后重构降复杂度）与**默认安全的进程/容器隔离、Git DAG 谱系、业务硬约束门禁和通用多环境接入**整合为一个轻量、零核心依赖的通用训练平台。

---

## 六、安全沙盒、防作弊与防过拟合机制

- **两级执行隔离**：
  - `local`：`python -I` 独立子进程 + `RLIMIT_CPU/AS/FSIZE/NOFILE` + 独立进程组超时强杀 + 每回合私有目录拷贝；
  - `docker`：`--network none` 断网、`--read-only` 只读根文件系统、`--cap-drop ALL`、`no-new-privileges`、CPU/内存/PID cgroup 配额、策略与自定义环境插件只读挂载、**不透传任何宿主密钥**。
- **防作弊与奖励篡改**：
  - 环境代码、计分规则、`max_steps` 和隐藏留出种子都在策略仓库之外，Agent 改不到；
  - 变更路径白名单（仅根目录策略模块、`config.yaml`、`memory.md`、`tests/test_*.py` 与 `tests/probe_*.py`）+ 声明 `changed_files` 与实际 git 变更一致性核对；
  - 平台只读 AST 静态源码审计（禁止策略模块 `open()`、`os`、`pathlib`、网络、子进程、`eval/exec` 等）+ 120 个合成观测上的不可变契约测试；
  - **策略 `reset()` 不接收环境 seed**（从机制上防止背种子表），禁止写种子硬编码表。
- **防过拟合门禁**：`dev` / `holdout` / `audit` 种子强制不相交；留出分数写入独立封存表与 `0700` 目录，**绝不回流 Agent 证据包**；业务硬约束在 dev 与隐藏留出集上同时校验。
- **预算与停滞熔断**：累计环境步数预算（含 probe/评估/留出）、API 美元成本预算、签名去重与连续无效提案的 `stalledSearch` 停止。

> ⚠️ **安全边界提醒**：`local` 沙盒不是内核级网络/文件系统隔离。运行不可信代码请优先使用 `docker` 沙盒，并在 Linux 上对外部 Coding Agent 宿主进程再做 mount namespace 隔离以保护 `sealed_holdout/`。详见 **[docs/SECURITY.md](docs/SECURITY.md)**。

---

## 七、CLI 一览与产物目录

| 命令 | 作用 |
|---|---|
| `hlrun doctor [--sandbox docker]` | 检查 Python、Git、Docker daemon 与镜像就绪状态 |
| `hlrun task presets` | 输出内置 `task_spec` 预设 JSON（排产、CartPole、MountainCar） |
| `hlrun experiment create --env ENV [--task-spec JSON文件] [--constraints JSON]` | 创建实验（`breakout` / `ant` / `dispatch` / `gym:<EnvID>` / `文件.py:类名`），跑基线并打 `v1` |
| `hlrun experiment run latest [--ref v2] [--split dev\|holdout]` | 独立评估指定版本（操作员显式查询留出走封存记录） |
| `hlrun experiment list` / `hlrun experiment status [ID]` | 列出实验 / 查看完整版本与提案账本 |
| `hlrun agent improve [ID] --agent api --api-model deepseek-chat --max-iterations 5` | OpenAI 兼容模型 API 自动演化（代写文件、自修复、成本记账） |
| `hlrun agent improve [ID] --command "claude -p" --max-iterations 5` | 无头 Coding Agent CLI 演化 |
| `hlrun agent improve [ID] --agent session [--session-dir DIR]` | 外部 Coding Agent 会话桥演化 |
| `hlrun compare v1 v2 [-e ID] [--show-diff]` | 指标差值、复杂度差值、git diff 与回放路径对比 |
| `hlrun report [ID] [--serve]` | 重建 `summary.csv`、`report.md`、静态 `report.html` |
| `hlrun --root DIR --json <subcommand>` | 全局参数示例：指定实验状态根目录（默认当前目录 `.hlrun/`）与 JSON 输出 |

每次实验保存在 `<root>/experiments/<experiment_id>/`：
- `manifest.json`：钉死的环境参数、`task_spec`、种子分层、门禁阈值与预算；
- `policy/`：Heuristic System Git 仓库（`v1`、`v2`… tag 与 `champion` 分支）；
- `ledger.sqlite`（WAL 索引）与 `trials.jsonl`（只追加日志，拒绝和失败永不删改）；
- `runs/<run_id>/`：该次评估的精确 `policy_snapshot/`、`experiment.json`（含 KPI 与 `fitness`）、`proposal.json`、`decision.json`、日志、`replays/*.html` 与 `final.png`；
- `sealed_holdout/`（`0700`）：与 Agent 可见证据隔离的留出评测原始产物。

### 使用 Docker 强隔离沙盒运行回合评估
```bash
docker pull python:3.12-slim
hlrun doctor --sandbox docker --image python:3.12-slim
hlrun experiment create --env breakout --sandbox docker --image python:3.12-slim --name docker-exp
hlrun agent improve docker-exp --max-iterations 3 --sandbox docker
```
自定义环境文件插件在 Docker 模式下会自动只读挂载进评测容器；Gymnasium / MuJoCo 任务在 Docker 下请使用预装了对应依赖的自定义镜像。

---

## 八、仓库结构、开发测试与贡献

```text
src/hlrun/
├── orchestrator.py      # 训练总控：worktree 多分支竞争、门禁晋升/回滚、探针/记忆分支、预算保护
├── task_spec.py         # 通用声明式任务规范解析、适应度归一化与预设任务
├── openai_agent.py      # OpenAI 兼容模型 API 直连客户端（自修复、diff 核对、token 计费）
├── session_agent.py     # ExternalSessionAgent 外部会话桥
├── agent.py             # AgentClient 接口、CommandAgentClient、DemoAgent 自检夹具
├── contract_checks.py   # AST 源码安全审计 + 120 观测不可变契约测试
├── sandbox.py           # local / docker 隔离执行器与资源限制
├── envs/                # Environment 基类 + breakout / ant / dispatch / gym_adapter
├── evidence.py          # 证据包压缩（dev 指标、KPI、失败回放、死胡同，绝不包含留出数值）
├── ledger.py            # SQLite WAL + trials.jsonl 不可变账本
└── webapi/              # 标准库 HTTP REST + SSE + 后台任务队列 JobManager

web/                     # React 19 + TypeScript + Vite 控制台源码
examples/                # 自定义环境插件与 task_spec JSON 示例
docker/                  # 一体化平台镜像与 MuJoCo 镜像 Dockerfile
docs/                    # 架构、安全、通用任务规范、部署手册与真实实验报告
tests/                   # 36 项 Python 单元与集成测试
```

### 开发与测试
```bash
# 全量 Python 测试（核心测试零第三方依赖；未安装可选依赖的适配器测试会自动跳过）
python -m unittest discover -s tests -v

# 开启 Gymnasium 跨解释器测试：准备 .venv-gym（见上文）后自动运行，或指定 HLRUN_GYM_PYTHON
# 开启 Docker 沙盒测试：
HLRUN_DOCKER_TESTS=1 HLRUN_DOCKER_IMAGE=python:3.12-slim python3 -m unittest discover -s tests -v

# 前端源码修改后重新构建（输出到 src/hlrun/web_static/，CI 会校验已提交构建产物一致）
cd web && npm ci && npm run build
# 真实无头 Chrome 浏览器 E2E 回归测试（需先运行 hlrun web --no-browser）
npm run test:e2e && npm run test:e2e:3d
```

CI 在 GitHub Actions 上覆盖 Python 3.11/3.12/3.13 核心单测与 CLI 冒烟、前端构建产物一致性、3D MuJoCo 跨解释器测试与 Gymnasium CartPole 通用任务闭环测试。

### 路线图与贡献
- 路线图（Linux bubblewrap Agent 宿主沙箱、岛屿模型多岛演化、向量化仿真后端等）见 **[docs/ROADMAP.md](docs/ROADMAP.md)**。
- 欢迎提交 Issue 和 PR：请先阅读 **[CONTRIBUTING.md](CONTRIBUTING.md)** 的信任边界与许可证清洁规则。
- 本项目以 **[Apache License 2.0](LICENSE)** 开源。第三方归属与致谢见 **[NOTICE](NOTICE)**。本项目为独立净室实现，未搬运无 LICENSE 或非商用许可仓库的代码。

---

## English Overview

**HLRun** is a domain-agnostic, open-source training platform for **Heuristic Learning (HL)** — the paradigm articulated by Jiayi Weng (Trinkle23897) in *Learning Beyond Gradients*, where the object being learned and maintained is **code** (a *Heuristic System*: policy logic, state detectors, controllers, configuration, regression tests and explicit `memory.md`), **not neural network weights**.

### Core ideas
- **Coding Agents are the update mechanism.** A real LLM coding agent reads structured evidence (dev metrics, business KPIs, failure classes, trajectory replays, prior rejections, and its own cross-round `memory.md`) and directly edits code and tests. The platform runs sandboxed execution, unit and immutable contract tests, hard-constraint gates, dev/holdout seed gates, and Git DAG version tagging or automatic rollback.
- **Plug in any task without modifying platform code.** Describe your task with a declarative `task_spec` JSON (`domain_prompt`, `fitness_metric` including `kpi_<metric>` metrics, `direction: "maximize" | "minimize"`, `success_min_return`, `constraints`, `min_improvement_pct`). Connect:
  - **Gymnasium**: `--env gym:CartPole-v1` (works for any `Discrete` or `Box` action space environment, running inside an isolated `.venv-gym` interpreter while the core platform stays dependency-free);
  - **Custom Python environments**: `--env path/to/env.py:ClassName` (subclass `hlrun.envs.Environment`; only `reset` and `step` are strictly required — generic defaults for action validation, rendering and trajectory replay are provided);
  - **Built-ins**: `breakout` (2D), `ant` (3D MuJoCo quadruped with physical domain-shift holdout), and `dispatch` (shop-floor scheduling with peak-season demand shift).
- **General time-series replay**: any non-2D/3D environment gets interactive two-panel metric/state trajectory charts in both the web UI and standalone HTML automatically — zero frontend work per environment.
- **Real LLM modes** (distinct from the offline scripted `demo` pipeline smoke fixture):
  - `--agent api`: built-in OpenAI-compatible client (`OpenAICompatAgent`) for DeepSeek, OpenAI, Qwen/DashScope, Ollama or vLLM. The platform writes files on the model's behalf, computes `changed_files` from real git diff, feeds unit-test/source-audit failures back for bounded self-repair, and enforces USD cost budgets. API keys come from environment variables or in-memory runtime secrets and are never persisted to disk.
  - `--agent session` (`ExternalSessionAgent`): file-handshake bridge to any external coding-agent session (e.g. Codex/Claude).
  - `--command`: headless CLI agents such as `claude -p` or `codex exec -`.

### Quick start (zero API key needed for smoke test)

```bash
git clone https://github.com/qqiu7186-cpu/hlrun.git && cd hlrun
python3 -m venv .venv && source .venv/bin/activate
pip install -e .

hlrun web   # open http://127.0.0.1:8787/ (or add --no-browser)

# Offline pipeline smoke check (DemoAgent is an explicit test fixture, NOT real HL):
hlrun doctor
hlrun experiment create --env breakout --seeds 1..10 --name quickstart
hlrun agent improve latest --max-iterations 5 --agent demo
hlrun compare v1 v2
```

Run a real LLM-driven task on Gymnasium CartPole with DeepSeek:

```bash
uv venv --python 3.12 .venv-gym
uv pip install --python .venv-gym/bin/python gymnasium
hlrun experiment create --task-spec examples/task_spec_cartpole.json --name my-cartpole
export DEEPSEEK_API_KEY="your-key"
hlrun agent improve my-cartpole --agent api --api-model deepseek-chat \
  --api-base-url https://api.deepseek.com/v1 --max-iterations 5
```

One-click Docker deployment of the platform itself: `docker compose up -d --build`.

### Verified real-LLM results (see `docs/UNIVERSAL_TRAINING_REPORT.md` and `docs/REAL_HL_EXPERIMENT.md`)
- **Gymnasium `CartPole-v1`** (zero CartPole-specific code in platform core): real LLM agent evolved a baseline scoring **9.5** (0% success) to a full-state feedback rule scoring **500.0 (100%)** on dev and **500.0 (100%)** on sealed unseen holdout seeds — followed by an autonomous basin-of-attraction `probe` round and a `memory.md` consolidation round.
- **Industrial dispatch scheduling**: 5 real LLM rounds moved FIFO baseline from mean **291.1** (49.7% on-time) to **16,355.9** (97.0% on-time). On completely unseen peak-season seeds (`70000–70029`), on-time delivery rose from **23.69% (0% episode success)** to **95.54% (100% success)**.
- **2D Breakout** (real LLM session): on 50 unseen seeds, win rate improved from **8% → 84%** and timeout rate dropped from **36% → 0%**.

### Security & license
Local subprocess sandbox uses `python -I`, rlimits and process-group timeouts; hardened Docker sandbox uses `--network none`, `--read-only`, `--cap-drop ALL` and no host secrets. Policies never receive environment seeds, environment code lives outside the policy repo, holdout seeds/scores never enter agent evidence, and holdout hard constraints are enforced. Licensed under **Apache-2.0**; see [NOTICE](NOTICE) for third-party attributions.
