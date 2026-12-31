# 路线图与当前完成度

HLRun 的第一原则：**先把一个 Breakout 实验做深**（能稳定运行、准确评估、定位失败、改代码、存版本、自动回滚），而不是一开始宣称“什么环境都能跑”。

## 第一阶段：最小可运行闭环 —— ✅ 已完成

- [x] 标准 `Environment` 接口（`reset(seed)` / `step(action)` / `render()` / `close()`）与自写纯 Python Breakout 物理环境（含碰撞、墙面反弹、偏角出射、最大步数钉死、调试中间变量、PNG 渲染）
- [x] 模块化启发式策略模板（`policy.py` / `state_detector.py` / `controller.py` / `config.yaml` / `tests/`）
- [x] 命令行 `hlrun`（完全覆盖 `experiment create`、`experiment run latest`、`agent improve latest`、`compare v1 v2`）
- [x] 固定种子与可复现物理；`experiment.json` + 每回合日志 + JSON 轨迹 + 交互式 HTML 回放 + PNG 末帧图
- [x] 独立 Git 策略仓库，版本打 tag（`v1`, `v2`...），失败自动 `reset/clean` 回滚

## 第二阶段：自动化评估与证据闭环 —— ✅ 已完成（超出原第一阶段预期）

- [x] 多回合并行批量运行；`dev` / `holdout` / `audit` 不相交种子分层，Agent 证据物理不接触 holdout
- [x] 仓库单测 + 平台不可变契约测试 + AST 防作弊源码审计；`changed_files` 声明与实际 git diff 一致性校验
- [x] 失败分类（`missed_ball`、`timeout`、`policy_error`、`unit_test_failed`、沙盒错误）与 Top-N 代表性回放证据包（长度受控）
- [x] 多维指标（mean/std/worst/best/success_rate/timeout_rate/非法动作/方向翻转/策略耗时/复杂度）与 `compare`
- [x] 隐藏 holdout 晋升门禁、自动回滚、不可变 `trials.jsonl` + SQLite WAL 账本
- [x] `local`（rlimit + 进程组超时）与 `docker`（断网、只读根、drop ALL caps、cgroup）双沙盒，Docker 已实测完整进化
- [x] 零依赖 HTML 看板（`hlrun report latest --serve`）与 `summary.csv` 自动重建

## 第三阶段：多分支并行与持续维护 —— ✅ 核心已提前落地，🚧 部分增强进行中

- [x] `--branches N` 并行候选方案（基于 Git worktree 隔离，同一组 dev 种子竞争后择优）——比原计划提前实现
- [x] `score_child_prop` / `random` / `best` 父代选择策略，支持从非最新分支继续探索且保留真实 Git 谱系 DAG
- [x] 正式 `refactor` 优化任务类型与复杂度门禁（行为保持且降低复杂度才准入门禁）
- [x] 累计环境步数预算（含 probe/holdout 步数）、API 美元预算记录与检查、提案签名去重与停滞保护（`stalledSearch`）
- [ ] 岛屿模型（islands）与定期跨岛迁移（借鉴 OpenEvolve / ShinkaEvolve）
- [ ] 统计置信度驱动的提前停止（在 dev 回合上按置信区间提前截断明显劣化候选）
- [ ] 多环境联合适应度（一次改动需同时在多个 Breakout 变体/难度参数下不退化）

## 第四阶段：环境扩展与机器人控制 —— 🚧 计划中（接口已预留）

- [x] 环境与动作契约泛化（环境自描述 `is_valid_action` / `action_contract_text` / `sample_synthetic_observation` / `extract_frame`，支持离散与连续力矩动作）与跨解释器沙盒执行（`local_python` / `python_executable` 独立解释器运行 MuJoCo 环境）
- [x] 首个 3D 具身连续控制环境：MuJoCo 4.2 Ant 四足（8 维连续力矩），内置 dev 域随机化与**隐藏物理域偏移 holdout 门禁**（更滑地面摩擦与更重躯干分布，且物理参数不出现在观测中）、摔倒防作弊罚分、可拖拽旋转视角的浏览器 3D 骨骼回放与并排对比
- [ ] Gymnasium 适配器（`gym:CartPole-v1`、`gym:HalfCheetah-v5` 等），参考 LBG `hl_benchmark` 的 dev/holdout/audit 划分
- [ ] EnvPool / MuJoCo 批量并行适配器（用于大规模并行 rollout 与域随机化，锁定 OS/NumPy/OpenBLAS 版本）
- [ ] 更多具身物理随机化维度（外力推扰、执行器时延/噪声、地面坡度与不平地形）与动作变化率（slew-rate）惩罚
- [ ] Linux `bubblewrap` Agent 宿主沙箱后端：在允许 Agent 访问模型 API 网络的同时，从 mount namespace 层面彻底隐藏 `sealed_holdout/` 与其他实验目录（消除宿主机 Agent 越权 `..` 读取的残余风险）
- [x] 交互式 Web 控制台（React + TypeScript）与本地任务调度器：任务配置、队列并发与同一实验串行保护、SSE 实时运行监控、取消与恢复、版本并排 diff、单/双版本 Canvas 同步回放与事件跳帧、手动回滚 champion（注：实时推送采用单向只读的 SSE，比 WebSocket 更轻量且零第三方后端依赖）
