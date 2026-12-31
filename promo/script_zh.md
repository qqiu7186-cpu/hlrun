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

## 发布配文（可直接复制到 B站 / 小红书 / 视频号 / X）

### 标题候选
1. 不训练权重，只进化代码｜让 Coding Agent 自己改出满分倒立摆和 95.5% 排产准时率
2. 翁家翌说的 Heuristic Learning，我做成了一个能接任意环境的通用训练平台
3. 不用反向传播，LLM 直接改 Python 规则：CartPole 满分 500、排产准时率 23.7%→95.5%

### 正文描述
不跑反向传播、不更新神经网络权重，让 Coding Agent 直接修改策略代码、测试和 `memory.md`——这就是翁家翌在《Learning Beyond Gradients》里提出的 Heuristic Learning。

我们把这套理念做成了一个**领域无关的通用训练平台 HLRun**（核心零第三方依赖，Apache-2.0 开源）：
- 一份 `task_spec.json` 就能接入 Gymnasium（`gym:<EnvID>`）、自定义 Python 环境插件或内置场景；
- 支持最大化得分，也支持最小化成本/误差（`direction: "minimize"`），业务硬约束在 dev 和隐藏留出集双重校验；
- 内置模型 API 直连（DeepSeek / OpenAI / 通义 / Ollama）、外部 Coding Agent 会话桥和 CLI Agent，密钥绝不写盘；
- 真实的 LLM 实验结果：Gymnasium CartPole 从 9.5 分演化到 500 分满分（留出集同样满分），工业排产 5 轮演化在从未见过的旺季种子上把准时率从 23.69% 提升到 95.54%。

仓库地址：https://github.com/qqiu7186-cpu/hlrun

话题标签：`#强化学习` `#AI编程` `#CodingAgent` `#HeuristicLearning` `#开源` `#Gymnasium` `#启发式学习` `#独立开发`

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
