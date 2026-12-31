# HLRun — 通用启发式学习（Heuristic Learning）训练平台

> 一个**领域无关的通用启发式学习训练平台**：用声明式 `task_spec`、Gymnasium 生态（`gym:<EnvID>`）或自定义 Python 环境插件接入任意任务，让 Coding Agent 在安全、可复现、可回滚的环境中持续修改、测试和进化**纯代码策略系统（Heuristic System）**——学习发生在代码、测试、日志、记忆和 Git 历史里，而不是神经网络权重里。

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Python >= 3.11](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/)
![Runtime Dependencies: 0](https://img.shields.io/badge/Runtime%20Dependencies-0-brightgreen)
[![CI Tests](https://img.shields.io/badge/CI-unittest%20%2B%20offline%20demo-blue)](#测试)

> **这是一个完整的平台，不只是一个 CLI**：内置交互式 Web 控制台（React + TypeScript）、后台任务队列与并发调度、SSE 实时运行推送、版本谱系对比和并排失败回放查看器。前端已预构建并打包进 Python wheel，**安装后一条 `hlrun web` 即可启动整个平台，无需 Node 环境**。
>
> **开箱即用与生产落地**：内置 **工业排产调度（`dispatch`，零依赖业务场景）**、2D Breakout 和 3D MuJoCo 四足（`ant`）三大环境，并支持**接入任意自定义 Python 环境文件**（`path/to/env.py:ClassName`）；内置 **OpenAI 兼容模型 API 直连**（DeepSeek / OpenAI / 通义 / Ollama / vLLM）、**业务硬约束一票否决门禁**（含隐藏域偏移留出校验）与 Docker 一键部署。

![HLRun Web 控制台总览（2D + 3D 双环境）](docs/screenshots/10-overview-3d.png)

| 3D 四足启发式进化曲线 | 3D 机器人并排回放（可拖拽旋转视角） |
|---|---|
| ![3D Ant 进化曲线](docs/screenshots/11-ant-3d-overview.png) | ![3D 四足并排回放](docs/screenshots/12-ant-3d-replay-compare.png) |

### 界面预览（真实无头 Chrome 截图）

| 任务配置与运行监控（SSE 实时进度与日志） | 版本曲线、Champion 指标与失败分类 |
|---|---|
| ![实时任务监控](docs/screenshots/03-monitor-live.png) | ![实验概览与版本](docs/screenshots/04-experiment-overview.png) |
| **新旧版本逐种子与代码 Diff 对比** | **同一 seed 双版本并排同步回放** |
| ![版本对比](docs/screenshots/06-compare.png) | ![并排回放](docs/screenshots/08-replay-compare.png) |

> **真实 HL 实验实录（非硬编码剧本）**：[`docs/REAL_HL_EXPERIMENT.md`](docs/REAL_HL_EXPERIMENT.md) —— 由独立的真实 LLM Coding Agent 会话通过 `session` 桥接连续迭代 Breakout：自主发现轨迹预测与破循环击球，后又自行用 BFS 证明部分种子首球物理极限并主动选择 `refactor` 压缩代码复杂度；全新 50 个未见种子通关率从 **8% 提升到 84%**、超时率 **36% → 0%**。

**[English quick summary](#english-quick-start)** ｜ [原型源码级调研](docs/PROTOTYPES.md) ｜ [架构与契约](docs/ARCHITECTURE.md) ｜ [安全模型](docs/SECURITY.md) ｜ [通用任务规范](docs/UNIVERSAL_TASKS.md) ｜ [落地与接入手册](docs/DEPLOYMENT.md) ｜ [Agent 接入指南](docs/AGENT_INTEGRATION.md) ｜ [路线图](docs/ROADMAP.md)

---

## 它是什么，又不是什么

> **概念出处**：Heuristic Learning（HL）是 **翁家翌（Jiayi Weng / [Trinkle23897](https://github.com/Trinkle23897)）** 在 **[《Learning Beyond Gradients》](https://trinkle23897.github.io/learning-beyond-gradients/)**（2026-05，官方仓库 [`learning-beyond-gradients`](https://github.com/Trinkle23897/learning-beyond-gradients)）中正式提出的概念，续篇为 **[《Beating Neural Nets with Code》](https://trinkle23897.github.io/beating-neural-nets/)**。

他在原文中的定义（直引）：

> - HL 的主体由程序代码构成；
> - 它和今天常见的 Deep RL 实践共享状态、动作、反馈、更新的闭环；但更新对象从神经网络参数换成了软件结构；
> - 它的反馈由 coding agent 消化，可以来自环境 reward、testcase、日志、视频、回放、人类反馈；
> - 它的更新不走反向传播；coding agent 直接修改 policy、状态检测器、测试、配置或者 **memory**；
> - HL 是学习和更新的过程；被 HL 长期维护的对象称之为 **Heuristic System（HS）**；
> - HS 超过一个孤立的 `policy.py`：它至少包含程序策略、状态表示、反馈入口、实验记录、回放或测试、**memory**，以及由 coding agent 执行的更新机制。

**一句话区分清楚**：
- **HL 不是神经网络训练**（不跑反向传播、不更新权重，PPO/SAC 那套不在本平台的“学习”定义里）；
- **HL 也不是单纯的超参数数值搜索**（只靠随机搜索/网格搜索调几个常数而不让 coding agent 读证据改结构，并不是 HL）；
- **HL 的更新主体是真实的 LLM Coding Agent**：由它阅读测试失败、日志、回放、轨迹等反馈，自主决定先 `probe` 探测环境还是修改策略代码/状态检测器/规则/控制器/测试/`memory.md`，平台负责沙盒执行、门禁准入与版本谱系。

为了严格对齐这一概念，HLRun 的 Agent 模式分为三类，**请勿混用概念**：

| Agent 模式 | 用途与性质 | 对应命令 |
|---|---|---|
| **`session`（外部 Coding Agent 会话桥）** | **最贴近翁家翌 LBG 原始运行方式**。平台给外部 LLM Coding Agent 会话下发独立工作目录 + `TASK.md` + `evidence.json`，外部会话自己读证据、写探针或改策略代码与 `memory.md` 后写 `proposal.json`；平台接手沙盒测试、评分、隐藏 holdout 门禁与 Git 版本管理 | `hlrun agent improve latest --agent session --session-dir ./bridge --max-iterations 6`（另开终端或会话里运行任意 Coding Agent 处理 `./bridge/round_*` 目录，或用你自己编排的 Agent 脚本处理） |
| **`command`（无头 Coding Agent CLI）** | 平台通过 stdin 给外部 Coding Agent CLI（如 `claude -p`、`codex exec -`）喂压缩证据 prompt，Agent 在隔离 worktree 直接改文件并返回结构化提案。更新主体同样是真实 Coding Agent | `hlrun agent improve latest --command "claude -p" --max-iterations 5` |
| **`demo`（离线流水线自检夹具）** | **预设代码片段的自动播放脚本（smoke fixture）**，用来在没有 LLM API Key 时零成本检验“沙盒→单测/契约审计→dev/留出评分→门禁晋升或回滚→复杂度简化→账本与回放”整条流水线本身是否工作正常。**它的剧本和参数是预先写死的，不代表真实的 HL 学习过程**。 | `hlrun agent improve latest --agent demo` |

Heuristic Learning 不是把参数拿去训练，而是让 Coding Agent 反复执行一个工程闭环：

```text
运行策略 → 收集指标/日志/回放 → 定位主要失败模式 → 提出可证伪假设并修改代码与回归测试
    ↑                                                          ↓
自动回滚或打新版本 tag  ←  测试门禁 + 固定dev种子 + 隐藏留出集门禁  ←  沙盒隔离重跑
```

持续维护的对象也不是孤立的 `policy.py`，而是一个完整的 **Heuristic System Git 仓库**：

```text
policy/
├── policy.py            # 入口：create_policy(config) -> .act(observation)
├── state_detector.py    # 显式状态表示与检测器（观测 -> 结构化状态、缓存）
├── controller.py        # 规则、状态机、预测规划与控制逻辑
├── config.yaml          # 阈值与增益参数（扁平 YAML 子集，零依赖解析）
├── memory.md            # HS 跨轮显式记忆：事实、已验证机制、已证伪假设（由 Agent 维护与压缩）
└── tests/               # test_*.py 回归测试 + probe_*.py 沙盒探针脚本（平台另跑不可变契约测试）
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

## 扩展到 3D 物理世界的具身智能（Heuristic Learning for Embodied Control）

**可以，而且 3D 运动控制正是启发式学习最擅长的领域之一**——LBG 官方的 MuJoCo Ant / HalfCheetah、以及 EnvPool 1.4 原生收录的 11 个 MuJoCo 规则策略都证明了这一点。HLRun 平台已经把底层接口从 `{-1,0,1}` 离散动作泛化为环境自描述契约，新增了第二个内置环境 **MuJoCo Ant（四足，8 维连续关节力矩控制）**。

### 为什么 3D 具身任务和 2D Breakout 不一样，平台做了什么对应设计

| 维度 | 2D Breakout（离散） | 3D MuJoCo Ant（具身连续控制）与平台机制 |
|---|---|---|
| **动作空间** | 整数 `{-1, 0, 1}`（左/停/右） | 长度 8 的连续浮点力矩列表（按 `actuator_joint_names` 顺序，范围 `[-1, 1]`）；`policy.reset()` 同样不接收环境 seed |
| **失败分类** | `missed_ball`（漏球）、`timeout`（超时） | `fallen`（躯干摔倒倾覆）、`insufficient_progress`（存活但未达 6.5m 目标距离），成功为 `target_reached` |
| **奖励作弊 / 物理投机** | 改评分器、背种子 | **物理不可观测参数隐藏**：策略观测里不暴露当前摩擦系数或域偏移标志；**摔倒罚分 -250**（我们实测发现“向前扑飞出 3 米再倒地”按纯位移反而得分高，加入摔倒罚分消除了“扑倒冲刺”激励） |
| **防过拟合机制** | 隐藏随机种子 holdout | **域随机化（dev 每次随机地面摩擦 0.85–1.15、躯干质量 0.92–1.08）+ 隐藏物理域偏移 holdout**：留出评估自动叠加更滑地面（额外 ×0.6–0.85 摩擦）与更重躯干（×1.05–1.2 质量），且同样不回流给 Agent |
| **跨解释器沙盒** | 系统默认 Python 零依赖运行 | MuJoCo 安装在独立 `.venv-3d`（Python 3.12），平台主进程无需安装 mujoco/numpy，自动在沙盒子进程里调用 `.venv-3d/bin/python` |
| **3D 证据回放** | 2D Canvas 球/挡板/砖块轨迹 | 真实 MuJoCo 胶囊几何 3D 线段导出 → 浏览器 Canvas 透视投影（无 WebGL/GPU 依赖），支持**鼠标拖拽旋转相机、缩放、地面网格与行走轨迹尾迹**，也可双版本同步对比 |

### 安装 3D 环境支持（可选，一行命令）

Breakout 默认环境仍然零第三方依赖；想跑 3D MuJoCo Ant 时安装隔离的 Python 3.12 环境即可：

```bash
# 方式 A：用 Makefile（推荐，自动用 uv 在 .venv-3d 安装 mujoco + numpy）
make setup-3d

# 方式 B：如果你主 Python 就是 3.11+ 且有 mujoco，直接装可选 extra 也行：
# pip install -e ".[mujoco]"

# 然后像普通实验一样创建 ant 实验（CLI 或 Web 页面选「3D 四足具身」）
hlrun experiment create --env ant --seeds 1..10 --name my-ant
hlrun agent improve latest --max-iterations 5
```

在 Web 控制台「新建实验任务」里点击 **「3D 四足具身（MuJoCo Ant）」** 即可直接创建并离线进化。若要在 Docker 强隔离沙盒中跑 3D，可用 `docker/Dockerfile.mujoco` 构建一个预装 mujoco/numpy 的镜像，并在新建实验时指定该镜像名。

### 3D 自检夹具（AntDemoAgent）的流水线验证结果（MuJoCo 4.2 真实物理评分，验证沙盒与跨解释器执行）

| 阶段 | 策略变化（代码与参数） | Dev 均分 | Dev 成功 / 摔倒 | 隐藏域偏移 Holdout 均分 | Holdout 成功率 |
|---|---|---:|---|---:|---:|
| 初始基线 `v1` | 四腿同相小幅度原地弹跳 | **48.8** | 0%（10 局推进不足） | **100.7** | 0% |
| 阶段 1 `v2` | 引入四腿相位时钟 + 腿间相位偏移（前后交替步态），附相位差单元测试 | **307.2** | 0%（0 摔倒） | **323.5** | 0% |
| 阶段 2 未采纳 | 只调参数提高步频与增益试图提速（单测全过） | **-89.6** | 0%（**9 局摔倒 `fallen`**） | 拒绝不跑 | — |
| 阶段 3 `v3` | 拒绝后读到死胡同，改代码加入 hip 二阶 cos 谐波解耦项 + 逐腿非对称系数 | **830.4** | **90%（0 摔倒）** | **803.6** | **80%（0 摔倒）** |

整条 3D 闭环从网页提交到跑出 `v3` 实测约 **5.5 秒**（单回合 2500 次物理子步积分只需约 0.045 秒）。

### 对“具身智能 HL 能力边界”的诚实说明

- **很擅长的场景**：有清晰物理结构的周期运动控制（四足/双足步态相位生成、倒立摆/平衡车、机械臂关节空间轨迹与 PD 阻抗调节、状态机 + 反射恢复）。因为它把“摔倒方向、足端滑移、步态失相”变成了可读代码和可回放轨迹，修改 hypothesis 非常直接。
- **不能直接照搬 LBG 数字到真机**：LBG 的灵巧手转笔 89.2% 是**仿真内**“释放时看一次带噪读数 + 8 姿势开环循环”，尚未验证真机 sim-to-real。在仿真器里进化的代码也可能利用特定接触求解器特性（仿真器黑客）。
- **从仿真走向真机或高维灵巧操作时需要补齐**：
  1. 更系统的 **domain randomization**（质心偏移、执行器时延、传感器延迟/噪声、连杆摩擦与磨损、外力推扰）+ **物理参数留出集**（HLRun 已内置第一版摩擦/质量偏移留出框架，可继续加推扰与质量分布维度）；
  2. **动作平滑与能耗惩罚**（限制关节力矩变化率 slew rate，惩罚瞬时冲击，避免控制器输出高频抖动指令）；
  3. 高维灵巧手操作若纯手写 `if-else` 收敛太慢，建议采用**混合路线**：让 Coding Agent 进化控制结构与状态机，同时把相位系数/刚度/落点参数交给小规模 CMA-ES 或局部网格搜索（LBG 的标量调参 `search.py` 与纯代码结构改进分离的思路正好对应这一点）；
  4. 大吞吐并行 rollout 若上 MuJoCo GPU 批量仿真或 EnvPool，可直接在 `Environment` 接口下实现向量化后端（当前 Ant 单进程 CPU 子进程隔离已经足够秒级迭代）。

### 控制台界面规范（浅色专业仪表盘）

界面按用户提供的 FinTrack / 后台仪表盘“去 AI 味”规范与 `no-slop-ui` 规则统一为浅色设计系统：
- **两层底色**：页面与侧边栏极浅灰 `#f8f9fa`，内容卡片纯白 `#ffffff`；唯一品牌色钴蓝 `#0066cc`（无紫、无紫蓝渐变、无毛玻璃、无装饰渐变）。
- **网格与形状**：侧边栏固定 `248px` 直角、卡片统一 `8px` 圆角、按钮/输入框 `6px`、标签为 `4px` 小圆角低饱和状态色（无满屏胶囊徽章）；卡片阴影不超过 `0 2px 8px rgba(0,0,0,0.06)`。
- **去模板化布局**：内部控制台不放营销 Hero 横幅和眉标，采用“标题 + 面包屑 + Export/Share”的任务型顶栏；核心指标合并为一条分隔指标条（主数字加重，差值小标签紧贴数值）；实验总览采用可搜索筛选的明细表格而非卡片墙；Diff、日志与代码查看器统一为 GitHub Light 配色；回放画布也采用浅色底。
- **可访问性与自测**：全部 7 个主要路由已通过 `impeccable` 63 条规则的确定性扫描（0 findings，包含对比度 ≥ 4.5:1、字号、标题层级与无嵌套卡片检查）。

---

## 生产落地：接入你自己的业务与模型 API

如果你的目标不是看演示，而是把 HL 用到自己的产线、排产、库存、调度或仿真控制上，直接按这四步走（详见 **[落地与生产部署手册 `docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)**）：

1. **包装你的业务系统为 `Environment`**：继承 `hlrun.envs.Environment` 实现 `reset / step / is_valid_action` 和 `episode_kpis()`（业务 KPI 会自动进入实验报告与约束门禁）。可以直接选内置的 `dispatch`（异构机台排产，含换线成本与旺季订单潮）或 `examples/custom_env_plugin.py`（库存补货插件）上手，也可以传任意 `自定义文件.py:类名`。
2. **用声明式 `task_spec` 定义任意任务目标（含最小化方向与 Gymnasium 直连）**：详见 **[通用任务规范手册 `docs/UNIVERSAL_TASKS.md`](docs/UNIVERSAL_TASKS.md)**。支持 `gym:<EnvID>` 直接接入所有 Gymnasium 离散/Box 环境、`direction: "minimize"` 最小化成本/误差任务、`fitness_metric: "kpi_xxx"` 直接优化业务 KPI、`domain_prompt` 注入领域知识、按相对比例提升阈值 `min_improvement_pct` 门禁，以及所有非图形化环境的**通用时序折线回放**（无需写前端代码）。
3. **设置业务硬约束 `constraints`**：例如 `{"kpi_on_time_rate": ">=0.50", "illegal_actions": "<=0"}`。候选策略只要违反任意一条，**即使总分变高也一票否决回滚**；隐藏留出集（如旺季高峰负载域偏移）同样校验约束，专门拦截“在 dev 好看、上了高峰就崩”的过拟合规则。
4. **接模型 API 全自动跑（`--agent api`）**：内置 `OpenAICompatAgent` 兼容 DeepSeek、OpenAI、通义、Ollama、vLLM，平台代模型写文件并自动核对 git diff，单测或源码审计失败自动回喂模型自修复，自动记录 token 成本和美元预算（`--max-api-cost-usd` 超限熔断）。API 密钥只走环境变量或后台内存，**绝不写入磁盘账本**。
5. **Docker 部署平台**：`docker compose up -d --build`（或 `docker build -f docker/Dockerfile.platform`），挂载持久数据卷后即可在团队内网访问 Web 控制台。

最快体验“接真实模型 API 跑一次排产优化”：

```bash
export DEEPSEEK_API_KEY="sk-你的密钥"

hlrun experiment create --env dispatch --seeds 1..10 --name prod-dispatch \
  --constraints '{"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"}'

hlrun agent improve prod-dispatch --agent api \
  --api-model deepseek-chat --api-base-url https://api.deepseek.com/v1 --api-key-env DEEPSEEK_API_KEY \
  --max-iterations 8
```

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

### 离线自检夹具（DemoAgent）的流水线验证结果（预设代码片段，用于检验平台门禁本身）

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
| `hlrun experiment create --env ENV [--constraints JSON] [--seeds 1,2,3]` | 创建实验（ENV 支持 `breakout` / `ant` / `dispatch` / `文件.py:类名`），设置硬约束与基线 `v1` |
| `hlrun experiment run latest [--ref v2] [--split dev\|smoke\|holdout\|audit]` | 独立评估某个已提交版本（操作员显式查 holdout 时走封存记录） |
| `hlrun experiment list` / `hlrun experiment status [ID]` | 列出实验 / 查看完整版本与提案账本 |
| `hlrun agent improve [ID\|latest] --agent api [--api-model deepseek-chat]` | **OpenAI 兼容模型 API 自动演化**（自动写文件、单测自修复、成本记账） |
| `hlrun agent improve [ID\|latest] --command "claude -p" [--max-iterations 5] [--branches 1]` | 通过无头 Coding Agent CLI 演化（stdin 喂证据，CLI 改代码） |
| `hlrun agent improve [ID\|latest] --agent session --session-dir DIR` | 通过外部 Coding Agent 会话桥演化（平台写任务与证据，外部会话写代码） |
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
