# HLRun 宣传片：分镜脚本、旁白全文与发布配文

## 成片规格
- **文件**：`promo/hlrun_promo.mp4`（另有纯人声旁白试听音频 `promo/hlrun_voiceover.mp3`）
- **时长 / 画面**：76.48 秒 · 1920×1080（Full HD） · 30fps · H.264 High Profile（yuv420p，faststart 流式播放优化）
- **音频**：AAC-LC 立体声 44.1kHz · 微软神经男声旁白（`zh-CN-YunxiNeural` 云希，语速 +8%，按语音 RMS 响度归一化）+ 合成背景音乐与转场提示音 · 旁白时自动压低背景音乐（侧链闪避混音）
- **视觉风格**：沿用 HLRun 控制台浅色专业仪表盘设计系统（`#f8f9fa` 底、`#ffffff` 卡片、`#0066cc` 品牌蓝、清晰排版、真实截图与真实物理轨迹数据驱动）
- **封面图**：`promo/hlrun_cover.png`（1920×1080）
- **视频附带的下载/观看地址**：<https://github.com/qqiu7186-cpu/hlrun/releases/download/v0.1.0/hlrun_promo.mp4>

## 分镜与旁白对照表

| 场景 | 时间区间 | 画面内容 | 旁白原文 |
|---|---|---|---|
| S1 片头钩子 | 00:00 – 00:09 | 品牌字标入场，大字标题「不训练权重，只进化代码」，对比条「✗ 反向传播调权重 → ✓ 改写代码与规则」，三张核心特性卡片滑入 | AI 写代码不稀奇，能让它越改越强才是真本事。不训练权重，只进化代码，这就是启发式学习。 |
| S2 什么是 HL | 00:09 – 00:19 | 四节点 HL 循环动画（沙盒评估 → 证据包 → Coding Agent → 多重门禁）与蓝色流动脉冲、拒回滚提示；右侧 Heuristic System 文件树与真实控制律 diff 代码 | 更新的不是模型参数，而是策略代码、测试和跨轮记忆。Coding Agent 消化证据改代码，平台用沙盒与门禁把关。 |
| S3 通用平台 | 00:19 – 00:30 | `task_spec.json` 逐行语法高亮显现，高亮 `minimize` 与 `constraints` 行；右侧 Gymnasium、自定义 Python 插件、内置场景三张接入卡片与连线箭头 | 它是通用训练平台。一份任务配置，就能接入 Gymnasium、自定义业务插件和内置场景。支持最小化成本，也有业务硬约束。 |
| S4 CartPole 实测 | 00:30 – 00:42 | **由实验账本真实轨迹帧驱动**：左侧 `v1` 基线约 9 步红杆超界倒杆循环播放，右侧 `v2` 全状态反馈稳住直到 500 步满分；底部 KPI 计数条与 `memory.md` 物理规律摘录 | 真刀真枪跑给你看。在 Gymnasium 倒立摆上，基线十步就倒杆。Agent 第一轮自己写出全状态反馈，直接满分五百分，隐藏留出集也是满分！ |
| S5 排产实测 | 00:42 – 00:55 | 版本谱系（含 2 次被拒回滚的真实门禁记录）+ 常规 50 种子与旺季 30 全新种子的准时率双柱状增长对比、净收益由负转正数字 | 工业排产五轮演化，全新常规种子准时率接近百分之九十八。在从未见过的旺季种子里，基线准时率不到百分之二十四，它做到百分之九十五点五。 |
| S6 Web 控制台 | 00:55 – 01:05 | 浏览器窗口框内平滑切换 3 张干净的真实平台截图（演化曲线概览、3D 双版本骨骼回放、排产概览）与底部五项工程能力标签 | 它是完整的网页控制台：实时监控、版本对比、三维回放，API 密钥绝不落盘，还能 Docker 一键部署。 |
| S7 开源 CTA | 01:05 – 01:12 | 「让好代码，自己长出来。」主标题 + GitHub 仓库地址与 clone 命令框 + 直达仓库的**二维码** | 核心零第三方依赖，Apache 2.0 开源。现在就去 GitHub，让好代码自己长出来。 |

## 发布文案（按平台直接复制）

### 一、B站 / 视频号 / YouTube（推荐主标题 + 详细带时间轴描述）

**主推标题**：不训练权重，只进化代码！让 Coding Agent 把倒立摆改到满分、排产准时率干到 95.5%

**备选标题**：
- 翁家翌说的 Heuristic Learning，我做成了能接任意环境的通用训练平台
- 不用反向传播！LLM 直接改 Python 代码，倒立摆 9.5 分干到满分 500
- 不给 AI 训权重，只让它改代码：5 轮迭代把旺季排产准时率从 23.7% 拉到 95.5%
- AI 写代码不稀奇，让它自己读日志改规则、越改越强才是本事

**详细描述**：
AI 会写代码不稀奇，能让它读实验数据、看失败回放、越改越强才是真本事。

这个开源项目 **HLRun** 实现的是翁家翌（Jiayi Weng / Trinkle23897）在《Learning Beyond Gradients》里提出的 **Heuristic Learning（启发式学习）**：
不跑反向传播、不更新神经网络权重，更新对象是纯代码构成的 Heuristic System（策略规则、状态检测器、回归测试、配置和跨轮记忆 `memory.md`），由真实的 Coding Agent 消化证据后直接修改，平台负责沙盒隔离、测试门禁、隐藏留出集和版本回滚。

它不是某个小游戏的脚本演示，而是一个**通用训练平台**：写一份 `task_spec.json`，就能接入 Gymnasium、你自己的业务 Python 插件或内置场景；既能最大化收益，也能最小化成本，业务硬约束一票否决。

视频里两场实验全部由独立的真实 LLM 子代理驱动（不是写死的预设剧本）：
• Gymnasium CartPole 倒立摆：平台核心零 CartPole 代码，基线均分 9.5 分约 9 步倒杆，Agent 第 1 轮自己推导出全状态反馈控制律拿到 500 分满分，隐藏留出集也是 500 满分；随后第 2 轮主动做吸引域探针实验、第 3 轮整理物理规律进 memory.md。
• 工业排产 5 轮演化：两轮候选未达门槛被门禁严格拒绝回滚；最终冠军在从未见过的 50 个常规种子上准时率从 49.08% 升到 97.76%，在 30 个全新旺季超负载种子上从 23.69% 升到 95.54%，交付成功率 0%→100%。

⏱ 时间轴：
00:00 不训练权重，只进化代码
00:09 Heuristic Learning 到底是什么闭环
00:19 通用任务规范 task_spec：Gymnasium / 自定义插件 / 硬约束
00:30 真实 LLM 实测：CartPole 从 9.5 到满分 500
00:46 业务实测：工业排产 5 轮演化与旺季泛化
01:05 Web 控制台与工程安全
01:12 开源地址与快速开始

仓库（Apache-2.0 开源）：https://github.com/qqiu7186-cpu/hlrun
下载本片 MP4：https://github.com/qqiu7186-cpu/hlrun/releases/download/v0.1.0/hlrun_promo.mp4

#强化学习 #AI编程 #CodingAgent #HeuristicLearning #开源 #Gymnasium #人工智能 #独立开发

---

### 二、小红书 / 视频号短文案

**标题**：不训练 AI 权重，只让它改代码🤯 倒立摆直接干到满分！

**正文**：
最近把翁家翌那篇《Learning Beyond Gradients》做成了真正能用的训练平台🛠

以前我们训模型靠反向传播调神经网络参数，而这个叫 **Heuristic Learning（启发式学习）** 的思路是：
✅ 更新对象是纯 Python 代码 + 测试 + 一个 memory.md 记忆本
✅ 让 Coding Agent 自己读实验数据、看回放、找失败原因，然后亲手改规则
✅ 改得好就晋升新版本，改砸了就自动回滚记进“错题本”

我做的是一个**通用训练平台**（不是写死剧本）：
🔹 一份 JSON 配置就能接 Gymnasium、你自己的业务仿真插件
🔹 能最大化收益，也能最小化成本/误差，业务红线一票否决

拉真实大模型跑了两场，结果挺震撼👇
1️⃣ Gymnasium 倒立摆：基线不到 10 步就倒，AI 第 1 轮自己写出全状态反馈控制律，直接 500 分满分，没见过的新种子也是满分！后面两轮它自己做探针实验、自己写物理笔记进记忆本。
2️⃣ 工厂排产：跑了 5 轮，在从来没见过的旺季超负载订单里，准时交付率从基线的 23.7% 拉到了 95.5%，净收益从巨亏 3.5 万变成盈利 1.9 万。

核心代码零第三方依赖，Apache-2.0 开源，网页控制台 `hlrun web` 一条命令就能跑起来～

🔗 仓库：github.com/qqiu7186-cpu/hlrun
觉得思路有意思欢迎点个 Star 支持一下⭐️

#AI编程 #强化学习 #大模型 #开源项目 #程序员 #CodingAgent #Gymnasium #启发式学习 #独立开发

---

### 三、X / Twitter 文案

**中文单条（直接可发）**：
不训练权重，只进化代码。

基于翁家翌的 Heuristic Learning 做了一个通用训练平台 HLRun：Coding Agent 直接改策略代码、测试和 memory.md，平台管沙盒、硬约束门禁与回滚。

真实 LLM 实测：
• Gymnasium CartPole：9.5 → 500 满分（留出集也满分）
• 工业排产 5 轮：全新旺季种子准时率 23.7% → 95.5%

Apache-2.0 开源：
https://github.com/qqiu7186-cpu/hlrun

**英文单条（≤280 chars）**：
No gradient updates. Just code evolution.

HLRun is a general-purpose Heuristic Learning platform: coding agents evolve policies, tests & memory.md while sandbox gates handle rollbacks.

Real LLM runs:
• CartPole: 9.5 → 500/500 (held-out too)
• Dispatch: peak on-time 23.7% → 95.5%

https://github.com/qqiu7186-cpu/hlrun

**英文 Thread 版（3 条）**：
1/ What if AI learned to control systems by writing better code — not by updating weights?

We built HLRun, an open-source general training platform for Heuristic Learning (Jiayi Weng's LBG). Coding agents edit policies, state detectors, tests and memory.md. Platform runs sandboxed eval + gates.

https://github.com/qqiu7186-cpu/hlrun

2/ It's domain-agnostic: declare a task_spec.json (domain_prompt, fitness metric, minimize/maximize, hard constraints) and plug in any Gymnasium env (`gym:<ID>`) or a minimal Python `reset/step` plugin.

Non-graphical envs get automatic time-series replays — zero frontend code per env.

3/ Verified real-LLM results (no scripted demo fixtures):
• CartPole-v1: 9.5 baseline → 500.0 champion, 500.0 on sealed holdout. Agent then ran an autonomous probe round + memory consolidation.
• Industrial dispatch: on unseen peak-season seeds, on-time delivery went 23.7% → 95.5% (0% → 100% episode success).

Apache-2.0, zero core runtime deps.

---

### 四、知乎 / 掘金 / 公众号导语（2 选 1）

**标题 A**：不更新神经网络权重：我用 Coding Agent 做了一个通用的启发式学习训练平台
**标题 B**：从倒立摆到工厂排产：让大模型直接改代码，效果能有多离谱？

**导语摘要（约 100 字，可直接用作专栏摘要/视频简介）**：
区别于强化学习调权重和随机搜超参，Heuristic Learning 让 Coding Agent 直接维护代码策略与显式记忆。本文介绍开源通用训练平台 HLRun 的架构、沙盒门禁设计，以及真实 LLM 在 CartPole 倒立摆（500 满分）与旺季排产（准时率 23.7%→95.5%）上的实测结果。

---

## 如何复现生成视频

1. 生成中文语音（macOS `say`）并更新 `timeline.json`（如需改文案重新运行合成步骤）；
2. 生成混音音轨（需 numpy）：
   ```bash
   python3 -m pip install numpy
   python3 promo/make_audio.py
   ```
3. 确保已安装 `web` 前端依赖（`cd web && npm ci`）并在 `PATH` 上有带 `libx264` 的 `ffmpeg`（或设 `FFMPEG_PATH`）：
   ```bash
   cd web && npm ci && cd ..
   FFMPEG_PATH=/path/to/ffmpeg node promo/render_video.mjs
   ```
   脚本通过无头 Chrome 并行 3 路渲染无损 PNG 帧直送 ffmpeg 管道，约 1 分钟即可输出带混音音轨的 MP4 与封面图。
