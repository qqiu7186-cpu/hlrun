# 真实 Coding Agent 启发式学习（HL）实验实录 —— `breakout-hl-real`

本实验在 HLRun 平台上完整记录了由**外部真实 LLM Coding Agent 会话**驱动的 Heuristic Learning 闭环（严格按翁家翌《Learning Beyond Gradients》定义：不训练神经网络、不更新权重，由 Coding Agent 消化证据并直接修改策略代码、状态检测器、测试与 `memory.md`）。

- **实验 ID**：`breakout-hl-real`（在 Web 平台控制台中可直接打开查看每轮 diff、测试与回放）
- **更新主体**：独立的真实 Coding Agent 子代理（独立上下文，自主读取证据与失败轨迹、运行受控物理验证、编辑 HS 代码）
- **交接机制**：平台的 `ExternalSessionAgent` 文件桥接（每轮生成独立 Git worktree、`TASK.md` 和 `evidence.json`，等待外部会话写入 `proposal.json` 与 `DONE`，随后由平台沙盒独立执行单测、契约审计、dev 评估与隐藏留出集门禁）
- **防过拟合边界**：dev 种子 `1–10`；平台隐藏 holdout 种子 `1000–1009`；平台 audit 种子 `2000–2009`。自第 2 轮起明确禁止 Agent 使用 `1000–2009` 区间做本地测试；额外的泛化复测种子 `50000–50049` 在所有迭代完成后才首次运行，所有迭代过程中 Agent 和平台门禁都未曾见过。
- **DemoAgent（硬编码剧本）在本实验中参与次数**：**0**。所有改动代码 100% 来自外部 Coding Agent 会话。

## 一、平台门禁账本中的版本谱系

| 版本 | Git commit | 类型 | Dev 均分 | Dev 成功率 | Dev 失败原因 | 代码复杂度 | 平台隐藏 Holdout 均分（仅操作员可见） |
|---|---|---|---:|---:|---|---:|---|
| `v1` | `4f531f43` | baseline | 239.0 | 10% | {'missed_ball': 6, 'timeout': 3} | 10.0 | 323.0（成功率 20%） |
| `v2` | `363509c8` | structural | 360.0 | 80% | {'missed_ball': 2} | 42.06 | 450.0（成功率 100%） |
| `v3` | `ac7bd849` | refactor | 360.0 | 80% | {'missed_ball': 2} | 34.66 | 450.0（成功率 100%） |
| `v4` | `448b97b5` | refactor | 360.0 | 80% | {'missed_ball': 2} | 31.44 | 450.0（成功率 100%） |

## 二、Coding Agent 各轮自主提交的诊断与假设（账本原文）

### v2 · `predictive_landing_brick_sim_aim_v1`（`structural`，commit `363509c8`）

- **诊断**：基线 TrackBallController 只追踪当前 ball_x，而首球及砖区反弹后的 |ball_vx| 常达 3.4–5.2（球拍速度 4.6），横向追球永远滞后导致 missed_ball（基线 dev 6 次失败，seed 1/3 第 32/33 步即 0 分漏球）；同时正对球心回球使水平速度趋近 0，在已清空砖列形成纵向死循环导致 timeout（基线 dev 3 次超时，seed 4/5/6 卡在 32–37 块砖、得分 320–370 于 3600 步超时）。另经逐帧验证 seed 1、seed 3 的首球即使从第 0 步全程向左球拍仍差约 6px 以上（理论可达最近中心距落点 >34px 重叠容差），属物理不可接首球，因此 score_worst=0 无法消除但其余 8 个 dev 种子均可清砖。

- **假设**：用包含墙面反射与剩余砖块碰撞的前向轨迹模拟预测球首次到达球拍平面的精确落点，替代追当前位置可消除横向滞后漏球；同时通过控制球落点在拍面的非零偏移（瞄准剩余砖块水平质心，min_off=0.25、off_max=0.55、catch_half=22）维持回球水平动量并射向未清空砖区，可消除纵向循环超时；对砖区上方/上升段的预站位向场地中心折中（pre_blend=0.7）配合 110 步未消砖的抗卡死目标轮换，可降低混沌撞砖变向造成的跨场不及并进一步防止收尾超时。

- **预期指标**：dev score_mean 从 239.0 提升至约 360（+120），success_rate 从 0.10 提升至 0.80，timeout_rate 从 0.30 降至 0.0，missed_ball 失败仅剩物理不可接的 seed 1/3（2 次），score_worst 保持 0（不退化），direction_flips_mean 约 45–55；留出集得分显著高于基线且无超时退化。

- **改动文件**：`config.yaml`, `controller.py`, `memory.md`, `policy.py`, `state_detector.py`, `tests/test_policy.py`

### v3 · `predictive_controller_modular_refactor`（`refactor`，commit `ac7bd849`）

- **诊断**：当前 champion v2 在 dev 上 8 个可接首球种子已全部取得单局满分 450，仅剩 seed 1 和 seed 3 各得 0 分（missed_ball: 2），dev score_mean=360.0、score_std=189.737、score_worst=0。本轮用精确穷举 BFS（逐步枚举所有可达 paddle_x 状态集合并按环境精确碰撞条件判定）严格证明 seed 1、seed 3 首球在任意动作序列下都物理不可接（球首达拍平面时超出球拍最大左移范围，撞左墙返回时已低于碰撞带下沿）。因此在 dev 上任何策略 score_mean 理论上限恒为 360.0，在 min_mean_delta=3.0 门禁下普通 structural/scalar 修改必然被回滚；而 v2 代码复杂度分达 42.06（loc=228, cc=55, max_nesting_depth=5），存在进一步模块化降复杂度空间。

- **假设**：在严格保持预测与控制浮点运算和状态更新完全等价的前提下，将墙面/天花板反射、砖块碰撞搜索与速度重算、抗卡死偏移与目标中心计算拆分为低嵌套纯函数，并移除未参与控制的状态记录（paddle_dy/_prev_action），可以把 complexity_score 从 42.06 降到约 34.7（满足 refactor 门禁的严格下降要求），同时保证 dev score_mean 精确保持 360.0、隐藏 holdout 分数与父代逐位相同（holdout 回退=0），并补强行为回归测试与首球极限证明记录。

- **预期指标**：complexity_score 从 42.06 降至约 34.66（max_nesting_depth 5→3，loc 228→208）；dev score_mean 保持 360.0（在 refactor_tolerance=1.0 内），success_rate 保持 0.80，timeout_rate 保持 0.0，score_worst 保持 0；隐藏 holdout 回退为 0。

- **改动文件**：`controller.py`, `memory.md`, `state_detector.py`, `tests/test_policy.py`

### v4 · `compact_equivalent_hs_refactor_v4`（`refactor`，commit `448b97b5`）

- **诊断**：v3 在 dev 已达到理论分数上限（8 个可接首球种子全满分 450，seed 1/3 首球经穷举 BFS 证明物理不可接，score_mean=360.0），普通 structural/scalar 受 min_mean_delta=3.0 门禁约束无法提分晋升；v3 复杂度分为 34.66（cc=49, loc=208, max_nesting=3），代码中仍存在可无损精简的冗余结构（独立 _parse_brick 分支函数、控制器未读取的 paddle_x/height/step 特征键、policy.act 对已保证合法动作的二次判断、_last_nb is None or ... 复合条件等）。

- **假设**：用多子句列表推导替代独立砖块解析函数、去除未被控制器读取的状态字典键、移除 policy.act 冗余合法性兜底（controller.act 已恒返回 -1/0/1 整数）并以 _last_nb 初值 inf 消除首帧特判 BoolOp、复用 _clamp 后，complexity_score 可从 34.66 降至约 31.44 且所有浮点运算与控制输出保持逐位等价（dev 维持 360.0、隐藏 holdout 分数回退严格为 0），同时把 memory.md 压缩为单一精炼准确的 HS 状态说明。

- **预期指标**：complexity_score 从 34.66 降至 31.44（cc 49→43，loc 208→197）；dev score_mean 保持 360.0、success_rate 保持 0.80、timeout_rate 保持 0.0；隐藏 holdout 分数与父代一致（回退为 0）。

- **改动文件**：`controller.py`, `memory.md`, `policy.py`, `state_detector.py`


## 三、跨轮 `memory.md` 演化摘要

- 初始 `memory.md`：记录初始系统为仅追踪 `ball_x` 的 TrackBallController，预留“已确认事实 / 有效机制 / 已证伪假设”结构。
- 第 1 轮后：Agent 写入首球墙反弹与剩余砖块碰撞的落点模拟事实，记录 `min_off=0.15` 会引发纵向超时、小死区会诱发抖振等已证伪参数结论，并记录 `anti_stall_steps` 机制。
- 第 2 轮后：Agent 通过 BFS 穷举证明 **seed 1 和 seed 3 的初始首球对任意动作序列都不可接**（即使第 0 步起全程最优移动也无法在碰撞带内重叠），因此 dev 10 种子中 8 个已满分 450、理论上限恒为 `360.0`；据此主动转入 `refactor` 门禁压缩代码。它还在 `memory.md` 中留下了 `anti_stall` 取模轮换的遗留观察。
- 第 3 轮后：Agent 进一步精简代码同时把 `memory.md` 压缩为精炼的当前 HS 结构与极限结论说明，消除了过时探索草稿（体现 HL 的“压缩历史、降低耦合复杂度”）。

## 四、事后全新未见种子泛化复测（seeds 50000–50049，50 局，从未暴露给 Agent）

原始数据保存在 `docs/real_hl_unseen_benchmark.json`。

| 版本 | 全新 50 种子均分 | 标准差 | 通关率 | 超时率 | 失败原因分布 |
|---|---:|---:|---:|---:|---|
| `v1`（基线，commit `4f531f43`） | 221.2 | 152.872 | 8% | 36% | {'missed_ball': 28, 'timeout': 18} |
| `v2`（LLM 第 1 轮结构改进，commit `363509c8`） | 378.0 | 166.648 | 84% | 0% | {'missed_ball': 8} |
| `v4`（LLM 第 2/3 轮重构收敛，commit `448b97b5`） | 378.0 | 166.648 | 84% | 0% | {'missed_ball': 8} |

## 五、如何复现并接入你自己的真实 Coding Agent

- **方式 A（会话桥，最贴近 LBG 原实验）**：
  ```bash
  hlrun agent improve breakout-hl-real --agent session --session-dir ./my_hl_bridge --max-iterations 5
  ```
  平台会在 `./my_hl_bridge/round_001_b0/` 下写好 `TASK.md`、`evidence.json` 和 `ready.json` 并阻塞等待。把 `TASK.md` 交给任何 Coding Agent（Claude Code、Codex、DeepSeek 子代理等）在 `ready.json` 指定的 `repo_path` 工作树中修改代码，然后按 `TASK.md` 要求写 `proposal.json` 并 `touch DONE`。
- **方式 B（无头 CLI Agent 自动循环）**：如果本机安装并登录了 Claude Code 或 Codex CLI：
  ```bash
  hlrun agent improve breakout-hl-real --command "claude -p" --max-iterations 5
  # 或
  hlrun agent improve breakout-hl-real --command "codex exec -" --max-iterations 5
  ```
