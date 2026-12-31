# 相关原型调研与源码级核查（2026-12-31 快照）

本文是 HLRun 立项前的真实仓库核查报告。所有 GitHub 地址、目录结构、许可证和实验口径都通过 **仓库克隆 / raw 源码 / GitHub 元数据 / 包仓库元数据** 核对过，而不是凭训练记忆转述。Star 数与提交时间为 **2026-12-31（UTC+8）** 的快照。

TL;DR（给准备做开源选型的读者）：

1. **HL 的官方实验仓库并不是“现成的自动 LLM 代码进化框架”**，而是评测脚本、接口契约、prompt/skill 模板、只追加实验账本和存档核验工具；真正的代码改写器是外部 Coding Agent 会话（Codex CLI / Astra），由 operator 分目录隔离运行。
2. **最贴近“代码策略进化 + 工程沙盒”的可复用开源项目**是 **ShinkaEvolve**（Apache-2.0，SQLite 程序档案、Docker/Podman 强隔离后端、public/private 指标、API 预算）和 **OpenEvolve**（Apache-2.0，社区最大、MAP-Elites 岛屿、artifacts 反馈、级联评估，但默认 `isolation="none"`）。
3. **AutoSim（SakanaAI/AutoSim）确实存在且六条基本描述大体属实**，Apache-2.0，但它的任务是“从物理系统观测数据写仿真器/预测程序（programmatic regression）”，强隔离依赖 **Linux + bubblewrap**；在 macOS 上候选只有弱化的 CPython audit-hook，Coding Agent 本身也没有 OS 沙箱。
4. **许可证和归属雷区很多**：翁家翌两篇主仓库根目录无 LICENSE；`HyperAgents` 在 `facebookresearch` 组织下且是 **CC BY-NC-SA 4.0（非商用）**；`AgentEvolver`（`modelscope`）本质是 **PPO/GRPO 更新模型权重** 的 RL 训练框架，不是纯代码策略进化；Sakana `AI-Scientist` / `v2` 已改为带用途限制的自定义许可证。
5. **大量原型在“防奖励篡改”上有根本缺口**：AIDE 用 LLM 从候选 stdout 猜指标；DGM 往容器里传宿主 API 密钥且容器未断网/无资源限额；ShinkaEvolve 的 `wrap_eval` 默认同进程 `importlib` 加载候选模块（存在 import 时 monkeypatch 评分器的残余风险）；Shinka 官方 2048 示例和 EoH 示例暴露了固定单种子/少种子、提示词直接告诉 RAM 字节、步数上限不一致等过拟合陷阱。

---

## 1. 翁家翌（Trinkle23897）HL 两篇文章与官方仓库

| 项目 | 准确信息 | 许可证与活跃度（快照） |
|---|---|---|
| **Learning Beyond Gradients (LBG)** — 首次系统提出 Heuristic Learning | 文章：[trinkle23897.github.io/learning-beyond-gradients](https://trinkle23897.github.io/learning-beyond-gradients/)（2026-05-07）<br>仓库：[Trinkle23897/learning-beyond-gradients](https://github.com/Trinkle23897/learning-beyond-gradients) | **根目录无 `LICENSE`**（个别脚本如 `atari/breakout/heuristic_breakout.py` 自带 Apache-2.0 文件头）。约 689★；最近 push 2026-12-28。 |
| **Beating Neural Nets with Code (BNN)** — 续篇 | 文章：[trinkle23897.github.io/beating-neural-nets](https://trinkle23897.github.io/beating-neural-nets/)（2026-12-24）<br>仓库：[Trinkle23897/beating-neural-nets](https://github.com/Trinkle23897/beating-neural-nets) | **根目录无 `LICENSE`**（`unitree/licenses` 下 BSD-3-Clause 是机器人资产许可，不是全仓代码许可）。约 401★；最近 push 2026-12-31。 |

### 1.1 仓库里到底有什么

- **LBG 仓库**：Atari（Breakout、Pong、Montezuma、Atari57）、MuJoCo（Ant、HalfCheetah）、VizDoom，以及子项目 `heuristic_learning/`（Python 包 `hl_benchmark`）。**围棋、ImageNet、灵巧手转笔都在续篇 BNN 仓库里，不在 LBG**。
- **`heuristic_learning/`（`hl_benchmark`）**：一个刻意做得很小的可审计控制基准（CartPole、MountainCar、Acrobot、LunarLander、BipedalWalker），依赖 `gymnasium[box2d]`、`numpy`、`pandas`、`pytest`、`matplotlib`。核心纪律值得直接借鉴（见 1.3）。
- **BNN 的 Atari 策略本体不在 BNN 手写 104 份文件里**，而是随 **EnvPool 1.4.0** 发布：[envpool/atari/heuristic.py](https://github.com/sail-sg/envpool/blob/v1.4.0/envpool/atari/heuristic.py)（Apache-2.0，含 104 个游戏类）。BNN 的 `env/atari.py` 只调用这些策略类的 `start()` 闭包，在普通 Gymnasium + `ale_py` 环境里评测（不读 `info["ram"]`，离散策略看 4 帧堆叠 84×84 灰度图）。

### 1.2 必须知道的成绩口径纠偏

- **Breakout 864 不是“统一协议下碾压所有深度 RL 的稳定均值”**：LBG 仓库里有 `score864` 单次渲染视频；但在 BNN 汇总表 `results/atari57.csv` 中，`lbg_native_best` 对照列的 Breakout 是 **435**，而 EnvPool 像素策略 `heuristic_noop_mean` 为 **864**（31 种 NOOP 开局）。部分 opening 种子在调参时使用过；与 Agent57 对比的表内仍有多项明显落后（例如 Assault：启发式 22,990 vs Agent57 67,213；ChopperCommand：41,042 vs 999,900）。作者也在 `REPRODUCE.md` 和 EnvPool 文档主动披露了这些限制。Montezuma 的 389,348 在 400k 帧上限 + 25% sticky actions 协议下变为 **15,973**，高度依赖评测协议。
- **围棋目标是 90%，独立测试实测是 75%**：围棋策略本体是约 **2,000 行 C++17 + MCTS/rollout + 约 34.9 MiB 自弈拟合表**，Python 只负责裁判和编排。每轮 agent 只拿到 3 个对手总胜率 JSON。300 轮后独立 held-out（每对手 512 局）：Pachi 500 胜率 **75.0%**（初始目标 90%），GNU Go 10 为 **54.49%**，KataGo S65M（1 visit）仅 **12.5%**。
- **ImageNet 66% 不是“纯手写 Python 规则”**：采用 Fisher vectors（992 个训练学到的模式）+ 岭回归闭式解 + Top-25 重排，模型文件约 **62 MiB**，用全部 128 万训练图无梯度拟合参数；推理依赖 **CUDA PyTorch + Triton**（不用神经网络结构与 autograd，但用 GPU 张量算子）。续篇里 4 个额外视觉对照任务目前仍低于同数据从头训练的 CNN。
- **Unitree 转笔 89.2% 是仿真开环播放，不是真机视觉闭环**：Dex5-S 右手、手腕固定；只在释放瞬间读一次 6 维带噪相机读数，之后按内嵌 **8 个姿势每 120ms 循环** 开环播放。89.2% 对应 GPU MuJoCo Warp 的 1,024 次落笔（CPU `eval.py` 默认是另一组 128 种子）；也不是 Unitree 官方做的 HL 实验。注意它跟 **Eureka**（进化 reward code 再训练 Shadow Hand 神经网络策略）完全是两条路线。

### 1.3 HL 原实验最值得借鉴的“实验纪律”

直接读 `learning-beyond-gradients` 的以下文件（我们阅读了原文，未复制代码进 HLRun）：

- `heuristic_learning/README.md`、`docs/iteration_notes.md`、`hl_benchmark/ledger.py`、`hl_benchmark/search.py`：
  - 固定种子分层：**dev `0..19`、holdout `1000..1049`、audit `2000..2049`**；`search.py` 的 `ensure_search_split_allowed` 直接拒绝在 holdout/audit 上调参。
  - 区分 **结构性改进**（detectors / guards / modes / state machine）与 **标量参数搜索**（`mean - std_penalty * std`）。
  - `results/trials.jsonl` **只追加、永不删失败条目**；记录 `git_commit`、`diff_identifier`（diff 的 SHA-256）、`environment_steps`、`wall_clock_seconds`、`tests_run`、`pass_fail`、`change_summary`、`failure_analysis`、`next_hypothesis`、`change_type` 等。这也是 HLRun `Ledger` 账本 schema 的设计来源。
- `atari/atari57/atari57_prompt_template.txt` 与 `atari/breakout/heuristic_breakout_trials.jsonl`（真实 81 条迭代账本）：
  - 真实 Breakout 迭代里，**前期大量 trial 是 probe（`score_mean: null`）**：打印 reset 图、连通域找球/挡板、相关分析 RAM 字节、测动作方向；真正的策略 trial 充满失败假设（387 → 19 → 9 → 92 → 31），以及 `max_episode_steps` 与 agent 请求步数不一致导致的隐性截断 bug（`pre-patch cap bug`）。
  - 所有 probe/debug/trial 的 **env steps 都计入 `cumulative_env_steps` 总预算**；每任务独立临时目录防止互相覆盖；**每次刷新 best 后进入代码简化阶段**，重评掉分则回滚。
  - Breakout 的 387 / 507 / 864 等数字来自真实实验（如 `no_tunnel_offset`、`stuckbreaker`、`fastlead`），而不是拍脑袋编造的示例值。

**对 HLRun 的直接结论**：翁家翌的实验证明“Coding Agent 改透明策略代码”可行，但现有仓库缺的就是一个把 **probe 预算、隐藏留出集、隔离沙盒、自动门禁回滚、谱系分支与证据压缩** 固化成代码的通用平台——这正是 HLRun 要做的工程层。

---

## 2. Tianshou 与 EnvPool：环境层怎么选

- **Tianshou**（[thu-ml/tianshou](https://github.com/thu-ml/tianshou)，MIT，约 11.1k★，v2.1.0 维护活跃）：v2 的 `Policy` 继承 `torch.nn.Module`，由 `Collector` 传 `Batch` 并调用 `forward()`；非神经策略虽可适配（官方有 `random.py` 示例），但要写 `nn.Module` + `Batch` 样板，还强制拉入 PyTorch、numba、tensorboard 等重依赖。它的 `envpool` extra 仍锁 `>=0.8.2,<0.9.0` 且排除 macOS，与 HL/BNN 用的 EnvPool 1.1.1 / 1.4.0 不一致。**翁家翌自己的 HL/BNN 脚本都没走 Tianshou，而是直接用 Gymnasium/EnvPool 跑循环。**
- **EnvPool**（当前官方组织是 [sail-sg/envpool](https://github.com/sail-sg/envpool)，Apache-2.0，约 1.6k★；旧地址 `envpool-dev/envpool` 已 404）：v1.4.0 原生提供纯 NumPy 启发式接口 `Heuristic` / `StatefulHeuristic`（`__call__(obs_batch, step)`、`.start()` 单局闭包、`rollout(...)`）以及 104 个 Atari、11 个 MuJoCo、若干 Box2D 规则策略，很适合非神经策略。但要注意：
  - 它是 C++ pybind11 原生扩展，PyPI 包要求 Python ≥3.12；
  - 1.4.0 会连带 4 个资产包，5 个 wheel 合计下载约 **445–465 MB**，并不轻量；
  - 浮点平台差异会改变轨迹分叉（作者实测 OpenCV 在 Linux/macOS 对灰度值 161.5 取整不同，导致某 Atari 分数差近 5 万分；NumPy AVX-512 也会影响 MuJoCo 轨迹），跨平台复现需锁 OS/库版本/CPU 特性。

**HLRun 的选择**：第一版坚持零第三方运行时依赖、纯 Python 自写可控物理规则 + Gym 风格 `Environment` 接口，先把证据/门禁/版本/沙盒闭环做深；后续通过 `Environment` 适配器接 Gymnasium（含 ALE）或 EnvPool，而不是为了纯 Python 启发式策略去背 Tianshou 的 PyTorch 包袱。

---

## 3. AutoSim：原描述六条核查与架构细节

仓库：[SakanaAI/AutoSim](https://github.com/SakanaAI/AutoSim)（官网论文：[arXiv:2612.11280](https://arxiv.org/abs/2612.11280)，包名 `@sakana-ai/autosim`）。

- **真实性**：创建于 2026-11-25，快照 178★，最新 release `0.2.1`（2026-12-22），**Apache-2.0**，TypeScript 控制面（Node ≥22.13，`node:sqlite`）+ Python 数据面。
- **六条原描述核对**：写数值仿真源码（✅ 准确说是 programmatic regression，agent 写 `rollout(...)`/`predict(x)` 并可附 `fit()`，可同时改方程、边界条件、数值方法和参数）、SQLite 存候选程序树与 `lineage` 边（✅）、隔离子进程跑留出验证（✅，区分 train / **隐藏 val 每轮打分** / **只在搜索末尾测一次的 test**）、npm CLI 分发（✅ scoped 包 `@sakana-ai/autosim`，不是裸 `autosim`）、`autosim setup`（✅，另有 `autosim doctor`）、Apache-2.0（✅）。
- **最值得借鉴的设计（`docs/design.md`）**：
  - **准入（admission）与上报版本选择（selection）分离**：进入知识库和最终选哪个上 test 是两件事；
  - **可信父进程 vs 不可信子进程**：父进程独占 targets 打分；Agent 看到的是剥离了 `test*`/`ood*` 字段的**过滤版 KB 副本**，`journal` 上下文只取最后 **8,000 字符**；
  - **Preflight 预检**：候选源码大小 ≤128 KiB，`proposal.json` 剥掉未知键、有界修复；Agent 自己写 `proposal.json`，外部 shim 合并有限注释。
- **必须注意的限制**：
  - 强隔离只有 **Linux + bubblewrap（bwrap）** 才有内核级保证（`--network=none`、只读文件系统、隐藏数据根目录、bwrap mount namespace 隐藏 val/test/其他 bundle）。macOS 无 bwrap 时 Python 候选只套 CPython audit-hook（C 扩展/`ctypes` 可绕过），**Coding Agent 本身以用户权限运行、无 OS 沙箱**，官方文档明确要求 macOS 上用户自担风险。
  - 成本实测 README 自报每轮约 **0.7M–1.8M tokens**（每个 iteration 最多 3 次 agent 调用），生产使用要控制预算与模型档位。

---

## 4. 通用代码进化与自进化 Agent 原型横向核查

### 4.1 一张总表

| 项目（准确组织） | License | 代码进化（非权重） | 版本组织 | 默认执行隔离 | 框架级隐藏留出集 | 对 HLRun 的价值 |
|---|---|---|---|---|---|---|
| [SakanaAI/ShinkaEvolve](https://github.com/SakanaAI/ShinkaEvolve) (1.65k★) | Apache-2.0 | ✅ Python/LLM diff/full/cross 补丁 + `EVOLVE-BLOCK` | SQLite `programs.sqlite` + `archive` + `parent_id` 多岛 | 默认 `local` 子进程；可选 `local_container`（很强） | △ 支持 `private` 指标不回 LLM；数据集划分自配 | **工程参考首选**：容器加固、预算持久化、public/private 指标 |
| [algorithmicsuperintelligence/openevolve](https://github.com/algorithmicsuperintelligence/openevolve) (8.17k★，旧 `codelion` 已跳转) | Apache-2.0 | ✅ AlphaEvolve 复现 + MAP-Elites + 岛屿迁移 + LLM ensemble | 内存库 + JSON 文件 checkpoint + `evolution_trace.py`（非 SQLite） | 默认 `isolation="none"`；`"process"` 也只是进程池 | ❌ 需自己在 `evaluate()` 写 | 社区生态最大；**artifacts 失败反馈**与**级联阈值**值得借鉴 |
| [SakanaAI/AutoSim](https://github.com/SakanaAI/AutoSim) (178★) | Apache-2.0 | ✅ 演化物理仿真/预测源码 | SQLite 谱系树 + append-only journal | Linux bwrap 强；macOS 弱 | ✅ 隐藏 val 每轮 + 末尾一次 test | 信任边界、准入/选择分离、过滤 KB 副本 |
| [jennyzzt/dgm](https://github.com/jennyzzt/dgm) (2.66k★) | Apache-2.0 | ✅ 修改 coding agent 自身源码（不更新权重） | 节点目录 + `model_patch.diff` 链 + JSONL archive | Docker 容器，但未断网/无限额/透传 API 密钥 | △ 宿主 harness 打分，但诊断上下文会看 `test_patch` | 谱系 diff 重放与档案思想可借鉴；**不宜直接当稳定底座**（外层脚本有已知小 bug） |
| [facebookresearch/HyperAgents](https://github.com/facebookresearch/HyperAgents) (3.02k★) | **CC BY-NC-SA 4.0（非商用）** | ✅ MetaAgent 与 TaskAgent 同库，可改自身 meta 机制 | `gen_*` 目录 + patch 文件 + `archive.jsonl` | Docker `host` network、rw 挂载 | ✅ 主动从证据目录删除 val/test 结果 | 防篡改还原 `domains/`、证据目录剔除 val/test 的思路好；**因许可证不能复制代码** |
| [google-deepmind/alphaevolve](https://github.com/google-deepmind/alphaevolve) (`src/` 最小实现，148★) | Apache-2.0 | ✅ 极简本地演化循环 | 内存 `GreedyDatabase`，`Program` 连 `parent_id` 都没有，`LocalLogger` 不存代码 | `DockerEvaluator` 临时容器（值得单看） | ❌ 自配 `evaluate` | 只看它的 `evaluator_client.py` Docker 封装；**不能当版本库底座** |
| [inter-science/codeevolve](https://github.com/inter-science/codeevolve) (164★) | Apache-2.0 | ✅ 岛 GA + MAP-Elites + 代码/prompt 双进化 | 内存库 + pickle checkpoint（非 SQLite） | 子进程 + `psutil` 树级 RSS/CPU/超时监控（非容器） | △ 自配 | 模块清晰的二开参考 |
| [google-deepmind/funsearch](https://github.com/google-deepmind/funsearch) (1.17k★) | 代码 Apache-2.0（其余 CC-BY-4.0） | ✅ 开山之作，但只含单线程参考管线 | islands 程序库（参考实现） | ❌ README 明确不含沙箱、不含 LLM | ❌ | 理解岛屿/聚类采样原理即可，停更于 2024-02 |
| [WecoAI/aideml](https://github.com/WecoAI/aideml) (AIDE，1.67k★) | MIT | ✅ 单文件 ML 解法树搜索 draft/debug/improve | `Journal` 树（节点存完整 code 快照） | `multiprocessing.Process` 子进程，**所有节点共享工作目录且不清磁盘** | ❌ **LLM 从 stdout 猜 metric** | `Journal` 树、首尾截断日志（5100→首尾各2500）、非 buggy 节点摘要；**自报指标是绝对反例** |
| [ShengranHu/ADAS](https://github.com/ShengranHu/ADAS) (1.68k★) | Apache-2.0 | ✅ 演化 `def forward(...)` agent 工作流代码 | 追加 JSON archive（非原子写，无 parent 指针） | ❌ 宿主直接 `exec(forward_str)` | ✅ test 不回流搜索档案 | 简单档案 + 两轮 reflexion 提示；工程防护极弱 |
| [FeiLiu36/EoH](https://github.com/FeiLiu36/EoH) (388★，ICML 2024 Oral) | MIT | ✅ 函数级启发式演化（e1/e2/m1/m2 算子） | 种群快照 JSON（非谱系树） | `joblib` 多进程评估（超时自管） | ❌ 固定少种子（ALE 示例固定 10 种子） | **有现成 Atari Breakout/Pong 例子**，依赖轻；存档实测 `ale_breakout` 基线 47.1 分 → EoH 最佳 61.2 分（固定 10 种子、5000 步截断） |
| [Optima-CityU/llm4ad](https://github.com/Optima-CityU/llm4ad) (819★) | BSD-2-Clause | ✅ 集成 EoH/HSEvo/MLES 等平台 | 平台内档案 | 多进程 + 独立进程 wall timeout | △ 视任务而定（部分示例 instance_set 只有 1 个种子） | 找现成控制类 LLM 任务适配器时参考 |
| [MineDojo/Voyager](https://github.com/MineDojo/Voyager) (7.4k★，MIT) | MIT | △ 生成 JS 技能库，非分数驱动进化 | 技能库（Chroma 向量 top-k 检索） | 交给 Mineflayer bridge（非通用 OS 沙箱） | N/A | 技能描述检索 top-k + 每轮固定 2 条消息上下文 + 验证成功才入库 |
| [modelscope/AgentEvolver](https://github.com/modelscope/AgentEvolver) (1.61k★) | Apache-2.0 | ❌ **PPO/GRPO 更新 LLM 权重**（verl + Ray + vLLM） | 模型 checkpoint | FastAPI/Ray 实例 actor（非 OS 安全沙箱） | N/A | 不要当非权重进化底座；仅任务生成去重、Self-Context-Clip 经验摘要值得借鉴 |
| [SakanaAI/AI-Scientist](https://github.com/SakanaAI/AI-Scientist) (15.2k★) / [v2](https://github.com/SakanaAI/AI-Scientist-v2) (7.68k★) / [v3](https://github.com/SakanaAI/AI-Scientist-v3) (929★) | v1/v2 **自定义限制许可**；v3 Apache-2.0 | △ 面向 ML 实验与论文生成 | v2 内存树 JSON；v3 规范档案目录 | v1/v2 本机子进程（README 要求自己套 Docker）；v3 默认 Docker | v1/v2 不强制；v3 有 sealed final evaluation | v3 的 Docker coding agent + 封存终测 + 不可变 task 快照值得参考；勿把 v1/v2 当开源宽松底座 |
| [eureka-research/Eureka](https://github.com/eureka-research/Eureka) (3.2k★，MIT) | MIT | △ 进化的是 **reward 函数代码**，再用 RL 训神经网络策略 | reward 代码迭代 | IsaacGym Preview 4 重栈 | 自配 | 名字像 HL，但路线不同；不能当“直接进化非神经策略”的证据 |
| [code_as_policies](https://github.com/google-research/google-research/tree/master/code_as_policies) / [SakanaAI/treequest](https://github.com/SakanaAI/treequest) | Apache-2.0 | ❌ CaP 无分数进化循环；treequest 是推理期 AB-MCTS 树搜索库 | N/A | N/A | N/A | 名称相近但不是同类平台 |

### 4.2 源码级安全教训（为什么 HLRun 没有直接套其中某一个）

1. **DGM**（`self_improve_step.py`、`utils/docker_utils.py`、`DGM_outer.py`）：
   - Docker 运行参数未设 `--network=none`、`--read-only`、`--cap-drop` 或 CPU/内存限额，且把宿主 OpenAI/Anthropic/AWS 密钥通过 `env_vars` 传进容器；
   - `DGM_outer.py` 存在字面 bug（如 `'score_child_prop' 'best'` 相邻字符串拼成一个键、`sorted(...)` 没 `reverse` 却取前 N 选最低分、`list == 0` 比较）；
   - 诊断 prompt 把 `test_patch` 塞进模型上下文（只看答案就改策略的作弊通道）。
   - HLRun 的做法：容器 `--network none --read-only --cap-drop ALL --security-opt=no-new-privileges --pids-limit/--memory/--cpus` 全带上，**评测容器绝不传任何宿主环境变量**；只凭宿主重算分数门禁，诊断证据不含留出真值。
2. **ShinkaEvolve**：
   - `shinka/launch/local_container.py` 是调研中**最严谨的通用评测容器封装**：`--read-only --cap-drop=ALL --security-opt=no-new-privileges`、默认 `--network=none`、启动前 probe 容器验证 cgroup 限额确实生效、回收文件时拒绝符号链接/管道并限制文件数/总字节。
   - 但它的 `shinka/core/wrap_eval.py` 用 `importlib` 在**评测器同一个 Python 进程**里加载候选模块——恶意或粗心候选可以在 import 时 monkeypatch 评分函数。其 `examples/game_2048` 还有 `max_steps=None`（与 prompt 宣称 2000 步不符）和 `evaluate.py` 固定 `seed=42, num_experiment_runs=1` 的单种子过拟合问题。
   - HLRun 的做法：候选策略**永远在独立子进程/容器 worker 中运行**，父进程只通过文件/JSON 读取每步轨迹与结果，并由宿主 `evaluation.py` 重新汇总指标——从进程边界上消除 import 时 monkeypatch 评分器的可能；`max_steps` 由环境侧钉死并写进 `manifest.json` 和 `platform_fingerprint`；强制多 seed 且 dev 与 holdout 不相交。
3. **OpenEvolve**：
   - 默认 `evaluator.isolation = "none"`，即使设为 `"process"`，`evaluation_process.py` docstring 也写明 *"This is no sandbox: a program still has the files, the network and the environment of the user."*
   - 值得借鉴的是 `evaluator.py` 的 **artifacts side-channel**（把超时/失败 stderr、结构化诊断反馈给下一轮 prompt）与 **cascade_stages**（先轻量筛选再全量评估）。另外 OpenEvolve ALE-Bench 示例 README 记录了框架自身超时杀不掉卡死评测的 issue，所以示例自己在 evaluate 内用子解释器 + 进程组 SIGKILL。
   - HLRun 的做法：自带本地与 Docker 两级隔离执行；预检 → 单测/平台契约 →（可选 smoke）→ dev 全量 → 隐藏 holdout 门禁的级联流水线；死循环策略由 `RLIMIT_CPU`（`SIGXCPU`）和进程组墙钟超时双重兜底。
4. **AIDE / ADAS**：
   - AIDE 从候选程序 stdout 让 LLM 抽指标；ADAS 在宿主进程直接 `exec` 被演化代码。两者都不能防主动或意外作弊。
   - HLRun 只接收策略输出的离散动作，分数由宿主环境物理与计分逻辑独立计算；平台契约检查住在策略仓库之外，并在只读沙盒里运行；外加 AST 静态源码审计禁止 `os`、`pathlib`、`open()`、`subprocess`、`socket`、`ctypes` 等访问宿主文件或密钥。

---

## 5. 结论：HLRun 相对现有原型的差异化定位

| 维度 | 现有主流选择 | HLRun |
|---|---|---|
| 进化对象 | 单文件代码片段 / `EVOLVE-BLOCK` / agent 自身 | **多文件 Heuristic System**（`policy.py` + `state_detector.py` + `controller.py` + `config.yaml` + `tests/`）完整 Git 仓库 |
| 离线可验证性 | 通常必须配 LLM API 与大量 token | 零运行时第三方依赖；内置确定性 `DemoAgent` 无 API key 即可跑通“采纳→拒绝回滚→降复杂度重构→收敛” |
| 隔离默认值 | OpenEvolve 默认 `none`，Shinka 默认 `local`，AutoSim 看 OS | Docker 后端默认全断网、只读根、drop ALL caps、cgroup/内存/CPU 限额；本地后端也有 CPU/AS/FSIZE 限制 + 进程组清理 |
| 留出集防泄漏 | 多数框架只靠 prompt 叮嘱 | `dev/holdout/audit` 硬隔离；留出结果写独立封存表与 `0700` 目录，不进 `trials.jsonl`/`evidence.json`；`reset()` 不传给策略环境 seed |
| 准入 vs 冠军指针 | 常把最新或单次最高分混用 | 明确区分 **提案准入（门禁）**、**champion 指针（综合目标）** 和 **Git DAG 谱系（所有 tag 可追溯）**；支持 `--branches N` 并行多方案竞争与 `score_child_prop` 父代采样 |
| 防代码膨胀 | Shinka 有 `radon` 复杂度分析，多数无 | 内置零依赖 AST 圈复杂度/嵌套/LOC 指标，把 `change_type="refactor"` 作为正式优化任务（分数不降且复杂度下降才准入门禁） |
| 成本与停滞保护 | Shinka 有美元预算；AutoSim 有 stall guard | 同时跟踪**累计环境步数预算**（含 probe/holdout 步数）与可插拔 **API 美元预算**、连续未进入评估的 **停滞保护（stalledSearch）**、提案签名去重与死胡同反馈 |

下一步如果你想直接集成第三方重型生态，优先考虑：
- 想按单函数/片段演化 + 多岛 + 美元预算：参考 **ShinkaEvolve**；
- 想复用最大开源社区与 LLM ensemble：参考 **OpenEvolve**，但必须在外层补容器沙箱和留出隔离（HLRun 的 AgentClient + Docker 层恰好可以充当这层外部裁判）；
- 做物理系统方程发现：直接用 **AutoSim**（Linux + bwrap 环境）。
